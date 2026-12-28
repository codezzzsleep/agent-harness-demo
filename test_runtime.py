import json
import unittest
from unittest.mock import Mock, patch

from openai.types.chat import ChatCompletion

from model import ModelReply, OpenAICompatibleModel
from runtime import AgentSession, MAX_TOOL_ROUNDS


def call(key, name, **args):
    return {"id": key, "type": "function",
            "function": {"name": name, "arguments": json.dumps(args)}}


class LoopTests(unittest.TestCase):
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
