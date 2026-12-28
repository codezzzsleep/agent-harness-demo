import json
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import Mock

from context import estimate_tokens
from model import ModelReply, TokenBudget
from runtime import AgentSession
from session import HistorySummary, SessionStore
from tests.helpers import call


class ContextTests(unittest.TestCase):
    def test_short_turns_fit_without_extra_model_calls(self):
        model = Mock()
        model.budget = TokenBudget()
        model.complete.return_value = ModelReply('ok')
        session = AgentSession(model)
        for i in range(50):
            session.respond(str(i))
        self.assertEqual(model.complete.call_count, 50)
        self.assertIsNone(session.session.state.summary)
        self.assertEqual(len(model.complete.call_args.args[0]), 100)

    def test_provider_usage_triggers_compaction_for_even_a_short_prefix(self):
        model = Mock()
        model.budget = TokenBudget(10_000, 2000)
        self.assertEqual(model.budget.input_limit, 7200)
        model.complete.side_effect = [
            ModelReply('answer', prompt_tokens=7100, completion_tokens=95),
            ModelReply('fact from history'), ModelReply('follow-up answer'),
        ]
        session = AgentSession(model)
        session.respond('prompt')
        events = []
        session.respond('follow up', events.append)
        normal, compact, follow_up = model.complete.call_args_list
        self.assertTrue(normal.args[1])
        self.assertEqual(compact.args[1], [])
        self.assertNotIn('follow up', str(compact.args[0]))
        self.assertIn('fact from history', follow_up.args[0][1]['content'])
        self.assertEqual(follow_up.args[0][-1]['content'], 'follow up')
        self.assertIn('summarized 1 older turns', events[0])

    def test_schema_changes_invalidate_provider_counts(self):
        model = Mock()
        model.budget = TokenBudget(4000, 500)
        model.complete.side_effect = [
            ModelReply('answer', prompt_tokens=3500), ModelReply('next answer'),
        ]
        session = AgentSession(model)
        session.respond('start')

        @session.tools.tool
        def another_tool():
            """An additional tool."""
            return {}

        session.respond('next')
        self.assertEqual(model.complete.call_count, 2)
        self.assertIn('answer', str(model.complete.call_args.args[0]))

    def test_large_existing_summary_leaves_room_for_each_new_batch(self):
        model = Mock()
        model.budget = TokenBudget(4096, 1024)
        summaries = []

        def complete(messages, tools):
            if tools:
                return ModelReply('ok')
            summaries.append(messages)
            return ModelReply('项目青竹' + '新' * 1500)

        model.complete.side_effect = complete
        session = AgentSession(model)
        with session.session.edit() as state:
            for i in range(10):
                state.messages.extend([
                    {'role': 'user', 'content': f'记录{i} ' + 'X' * 2200},
                    {'role': 'assistant', 'content': '收到'},
                ])
            state.summary = HistorySummary(end=2, text='项目青竹' + '旧' * 1400)
        session.respond('项目叫什么？')
        self.assertGreater(len(summaries), 1)
        self.assertTrue(all(estimate_tokens(r) <= model.budget.input_limit for r in summaries))
        self.assertNotIn('项目叫什么', str(summaries))
        self.assertIn('旧旧', str(summaries[0]))
        self.assertIn('新新', str(summaries[1]))
        self.assertGreater(session.session.state.summary.end, 2)
        self.assertIn('项目青竹', str(model.complete.call_args.args[0]))

    def test_oversized_active_request_is_not_silently_truncated(self):
        model = Mock()
        model.budget = TokenBudget(4000, 500)
        model.complete.side_effect = [ModelReply('large input noted'), ModelReply('recovered')]
        session = AgentSession(model)
        with self.assertRaisesRegex(ValueError, 'Current turn'):
            session.respond('长' * 5000)
        model.complete.assert_not_called()
        self.assertEqual(session.respond('只问这个').text, 'recovered')
        self.assertEqual(session.messages[1]['content'], '长' * 5000)
        self.assertNotIn('只问这个', str(model.complete.call_args_list[0].args[0]))

    def test_200_turns_keep_the_original_request_and_recall_the_first_fact(self):
        summaries, requests = [], []

        def complete(messages, tools):
            if not tools:
                summaries.append(messages)
                return ModelReply('代号是青竹' if '青竹' in str(messages) else '未知')
            requests.append(messages)
            if messages[-1]['content'] == question:
                return ModelReply('青竹' if '青竹' in str(messages) else '未知')
            return ModelReply('收到', reasoning='private scratch')

        model = Mock()
        model.budget = TokenBudget(3200, 512)
        model.complete.side_effect = complete
        session = AgentSession(model)
        question = '  我们一开始约定的代号是什么？\n请只回答代号。'
        session.respond('项目代号是青竹，请记住。')
        for i in range(1, 200):
            session.respond(f'无关话题 {i}')
        self.assertEqual(session.respond(question).text, '青竹')

        self.assertGreater(len(summaries), 1)
        self.assertLess(len(summaries), 20)
        self.assertNotIn('private scratch', str(summaries))
        self.assertNotIn('我们一开始约定', str(summaries))
        self.assertEqual(str(summaries).count('项目代号是青竹，请记住。'), 1)
        self.assertEqual(len(requests), 201)
        self.assertLessEqual(max(estimate_tokens({'messages': r, 'tools': session.tools.specs()})
                                 for r in requests), model.budget.input_limit)
        self.assertEqual(requests[-1][-1], {'role': 'user', 'content': question})
        self.assertEqual(requests[-1][-3]['content'], '无关话题 199')
        self.assertNotIn('项目代号是青竹，请记住。', str(requests[-1]))
        self.assertEqual(len(session.session.state.messages), 402)

    def test_current_tool_batch_survives_compaction_after_a_large_result(self):
        model = Mock()
        model.budget = TokenBudget(12_000, 512)
        batch = (call('one', 'large'), call('two', 'todo', action='list'))
        model.complete.side_effect = [
            ModelReply('o' * 3200), ModelReply('', tool_calls=batch),
            ModelReply('old summary'), ModelReply('finished'),
        ]
        session = AgentSession(model)

        @session.tools.tool
        def large():
            """Return a large tool result."""
            return {'data': 'x' * 30_000}

        session.respond('old question')
        self.assertEqual(session.respond('current request').text, 'finished')
        summary, normal = model.complete.call_args_list[-2:]
        self.assertEqual(summary.args[1], [])
        self.assertIn('old question', str(summary.args[0]))
        self.assertNotIn('current request', str(summary.args[0]))
        self.assertNotIn('xxxx', str(summary.args[0]))
        self.assertTrue(normal.args[1])
        self.assertEqual(normal.args[0][-4:], session.messages[-5:-1])
        self.assertEqual([m['tool_call_id'] for m in normal.args[0][-2:]], ['one', 'two'])
        self.assertEqual(len(json.loads(normal.args[0][-2]['content'])['data']), 30_000)

    def test_failed_summary_does_not_execute_tools_or_advance_the_checkpoint(self):
        for bad in (TimeoutError(), ModelReply('   '),
                    ModelReply('', tool_calls=(call('x', 'todo', action='add', title='wrong'),))):
            with self.subTest(bad=bad):
                model = Mock()
                model.budget = TokenBudget(10_000, 512)
                model.complete.side_effect = [
                    ModelReply('ok'), bad,
                    ModelReply('', tool_calls=(call('a', 'todo', action='list'),)),
                    ModelReply('empty'), ModelReply('retried summary'), ModelReply('done'),
                ]
                session = AgentSession(model)
                session.respond('z' * 25_000)
                self.assertEqual(session.respond('list').text, 'empty')
                self.assertIsNone(session.session.state.summary)
                self.assertEqual(session.session.state.todos, [])
                self.assertNotIn('zzzz', str(model.complete.call_args.args[0]))
                self.assertEqual(session.respond('next').text, 'done')
                self.assertEqual(session.session.state.summary.text, 'retried summary')
                self.assertEqual(session.session.state.messages[0]['content'], 'z' * 25_000)


class SavedContextTests(unittest.TestCase):
    def setUp(self):
        tmp = TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.store = SessionStore(Path(tmp.name))

    def test_resume_same_todos_different_reasons_and_timeout_after_done(self):
        model = Mock()
        model.budget = TokenBudget(6000, 1000)
        ids = []
        for name in ('小陈', '小李'):
            session = AgentSession(model, store=self.store)
            ids.append(session.session_id)
            model.complete.side_effect = [
                ModelReply('', tool_calls=(call('w', 'weather', city='广州'),)),
                ModelReply('', tool_calls=(
                    call('a', 'todo', action='add', title='给小陈打电话'),
                    call('b', 'todo', action='add', title='给小李打电话'),
                )),
                ModelReply('已记录', reasoning='not for summary'),
                ModelReply('好', prompt_tokens=4490, completion_tokens=10),
            ]
            session.respond(f'查广州天气。下雨就给{name}打电话，另一人也要联系。按小陈、小李顺序记待办。')
            session.respond('现在换个话题')

            def compact(messages, tools):
                if tools:
                    return ModelReply('好')
                source = messages[-1]['content']
                who = '小陈' if '下雨就给小陈' in source else '小李'
                return ModelReply(f'广州下雨，所以联系{who}')

            model.complete.side_effect = compact
            session.respond('说点别的')
            source = model.complete.call_args_list[-2].args[0][-1]['content']
            self.assertIn('rain', source)
            self.assertIn('给小陈打电话', source)
            self.assertIn('给小李打电话', source)
            self.assertNotIn('not for summary', source)
            saved = self.store.load(session.session_id)
            self.assertEqual(saved.summary.end, 7)
            self.assertEqual(saved.messages[saved.summary.end]['content'], '现在换个话题')
            self.assertIn(name, saved.summary.text)

        self.assertEqual(self.store.load(ids[0]).todos, self.store.load(ids[1]).todos)
        for index, session_id in enumerate(ids, 1):
            restored = AgentSession(model, store=self.store, session_id=session_id)

            def act(messages, tools):
                if messages[-1]['role'] == 'tool':
                    raise TimeoutError()
                memory = json.loads(messages[1]['content'].split('\n', 1)[1])
                item = next(t for t in memory['latest_todos'] if t['title'][1:3] in memory['summary'])
                return ModelReply('', tool_calls=(call('d', 'todo', action='done', id=item['id']),))

            model.complete.side_effect = act
            with self.assertRaises(TimeoutError):
                restored.respond('把因为下雨添加的待办完成掉')
            request = model.complete.call_args_list[-2].args[0]
            self.assertNotIn('查广州天气', str(request))
            self.assertEqual(request[2]['content'], '现在换个话题')
            self.assertEqual([t.id for t in self.store.load(session_id).todos if t.done], [index])
            restored.switch(session_id)
            model.complete.side_effect = [ModelReply('完成了')]
            restored.respond('刚才完成了吗？')
            request = model.complete.call_args.args[0]
            self.assertEqual(request[-2]['tool_call_id'], 'd')
            self.assertTrue(json.loads(request[-2]['content'])['done'])
            self.assertEqual(len(self.store.load(session_id).todos), 2)

    def test_load_old_snapshot_and_reject_invalid_summary_boundary(self):
        model = Mock()
        model.complete.return_value = ModelReply('ok')
        session = AgentSession(model, store=self.store)
        session.respond('hello')
        path = self.store.directory / f'{session.session_id}.json'
        saved = json.loads(path.read_text('utf-8'))
        del saved['summary']
        path.write_text(json.dumps(saved), encoding='utf-8')
        self.assertIsNone(self.store.load(session.session_id).summary)
        for end in (0, 1, 2, 999):
            saved['summary'] = {'end': end, 'text': 'old'}
            path.write_text(json.dumps(saved), encoding='utf-8')
            with self.assertRaisesRegex(ValueError, 'Invalid session file'):
                session.switch(session.session_id)
