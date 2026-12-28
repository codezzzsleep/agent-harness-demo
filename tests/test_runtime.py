import json
import unittest
from unittest.mock import Mock, patch

import httpx
from openai.types.chat import ChatCompletion

from model import ModelReply, OpenAICompatibleModel, TokenBudget
from runtime import AgentSession, MAX_TOOL_ROUNDS
from tests.helpers import call


class LoopTests(unittest.TestCase):
    def test_sdk_usage_summary_and_retry_after_tool_without_replaying_todo(self):
        bodies = []
        replies = iter([
            {'content': 'first'},
            {'content': 'earlier fact'},
            {'content': 'second'},
            {'tool_calls': [call('t', 'todo', action='add', title='report')]},
            None,  # Provider rejected the subsequent inference after the tool ran.
            {'content': 'updated fact'},
            {'content': 'saved'},
        ])

        def handler(request):
            bodies.append(json.loads(request.content))
            message = next(replies)
            if message is None:
                return httpx.Response(400, json={'error': {
                    'message': 'context full', 'type': 'invalid_request_error',
                    'code': 'context_length_exceeded',
                }})
            prompt = 7190 if len(bodies) == 1 else 800
            return httpx.Response(200, json={
                'id': 'test', 'created': 0, 'model': 'test', 'object': 'chat.completion',
                'choices': [{'index': 0, 'message': {'role': 'assistant', **message},
                             'finish_reason': 'tool_calls' if 'tool_calls' in message else 'stop'}],
                'usage': {'prompt_tokens': prompt, 'completion_tokens': 10, 'total_tokens': prompt + 10},
            })

        model = OpenAICompatibleModel('test', 'https://test.invalid/v1', 'test',
                                      budget=TokenBudget(10_000, 2000))
        self.addCleanup(model.client.close)
        with httpx.Client(transport=httpx.MockTransport(handler)) as client:
            model.client = model.client.with_options(http_client=client)
            session = AgentSession(model)
            first = session.respond('first question')
            self.assertEqual((first.prompt_tokens, first.completion_tokens), (7190, 10))
            self.assertEqual(session.respond('next').text, 'second')
            self.assertEqual(session.respond('add report').text, 'saved')

        self.assertEqual([i for i, body in enumerate(bodies) if 'tools' not in body], [1, 5])
        self.assertTrue(all(body['max_completion_tokens'] == 2000 for body in bodies))
        self.assertIn('earlier fact', str(bodies[5]['messages']))
        self.assertNotIn('add report', str(bodies[5]['messages']))
        self.assertEqual(bodies[4]['messages'][-3:], bodies[6]['messages'][-3:])
        self.assertEqual(bodies[6]['messages'][-1]['tool_call_id'], 't')
        self.assertEqual(len(session.session.state.todos), 1)

    @patch("model.OpenAI")
    def test_native_calls_and_feedback(self, client):
        create = client.return_value.chat.completions.create
        calls = [call("a", "weather", city="Guangzhou"), call("b", "todo", action="list")]
        create.side_effect = [
            ChatCompletion(id="test", created=0, model="test", object="chat.completion",
                           choices=[{"index": 0, "finish_reason": reason,
                                     "message": {"role": "assistant", **message}}])
            for reason, message in [("tool_calls", {"tool_calls": calls}),
                                    ("stop", {"content": "Done"})]
        ]
        session = AgentSession(OpenAICompatibleModel("test", "test", "test"))
        events = []
        self.assertEqual(session.respond("weather and todos", events.append).text, "Done")
        self.assertEqual(events, ["weather: ok", "todo: ok"])
        request = create.call_args.kwargs
        self.assertEqual(request["tools"], session.tools.specs())
        assistant, weather, todos = request["messages"][-3:]
        self.assertEqual(assistant["tool_calls"], calls)
        self.assertEqual([weather["tool_call_id"], todos["tool_call_id"]], ["a", "b"])
        self.assertEqual(json.loads(weather["content"])["forecast"], "rain")
        self.assertEqual(json.loads(todos["content"]), {"items": []})

    def test_retry_and_follow_up_after_transport_error(self):
        model = Mock()
        model.complete.side_effect = [
            ModelReply("", tool_calls=(call("a", "todo", action="add"),)),
            ModelReply("", tool_calls=(call("b", "todo", action="add", title="report"),)),
            TimeoutError(), ModelReply("report"),
        ]
        session = AgentSession(model)
        with self.assertRaises(TimeoutError):
            session.respond("add report")
        session.respond("what did you add?")
        history = model.complete.call_args.args[0]
        self.assertEqual(json.loads(history[3]["content"])["error"], "invalid_arguments")
        self.assertEqual(json.loads(history[-2]["content"])["title"], "report")

    def test_limit_stops_execution(self):
        model = Mock()
        model.complete.return_value = ModelReply("", tool_calls=(call("a", "todo", action="list"),))
        session = AgentSession(model)
        events = []
        with self.assertRaisesRegex(RuntimeError, "limit"):
            session.respond("repeat", events.append)
        self.assertEqual(len(events), MAX_TOOL_ROUNDS)
        self.assertEqual(session.messages[-1]["role"], "tool")
