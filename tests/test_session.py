import json
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import Mock, patch

from model import ModelReply
from runtime import AgentSession
from session import SessionStore
from tests.helpers import call


class SessionTests(unittest.TestCase):
    def test_history_is_session_local(self):
        model = Mock()
        model.complete.return_value = ModelReply('ok')
        a, b = AgentSession(model), AgentSession(model)
        a.respond('first window')
        b.respond('second window')
        a.respond('follow up')
        self.assertEqual([m['content'] for m in a.messages if m['role'] == 'user'],
                         ['first window', 'follow up'])
        self.assertEqual([m['content'] for m in b.messages if m['role'] == 'user'],
                         ['second window'])

    def test_todos_are_session_local(self):
        model = Mock()
        a, b = AgentSession(model), AgentSession(model)
        added = a.tools.execute('todo', '{"action":"add","title":"Report"}')
        self.assertEqual(added['id'], 1)
        a.tools.execute('todo', '{"action":"done","id":1}')
        self.assertFalse(added['done'])
        self.assertTrue(a.tools.execute('todo', '{"action":"list"}')['items'][0]['done'])
        self.assertEqual(b.tools.execute('todo', '{"action":"list"}'), {'items': []})
        missing = b.tools.execute('todo', '{"action":"done","id":1}')
        self.assertEqual(missing['error'], 'todo_not_found')


class SavedSessionTests(unittest.TestCase):
    def setUp(self):
        tmp = TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.directory = Path(tmp.name)
        self.store = SessionStore(self.directory)
        self.model = Mock()

    def test_first_message_names_the_session_even_if_reply_times_out(self):
        session = AgentSession(self.model, store=self.store)
        path = self.directory / f'{session.session_id}.json'
        self.assertEqual(session.title, '新会话')
        self.model.complete.side_effect = [TimeoutError(), ModelReply('ok')]
        with self.assertRaises(TimeoutError):
            session.respond('  你好！请帮我整理  本周进展。\n按日期列出。')
        self.assertEqual(json.loads(path.read_text('utf-8'))['title'], '整理 本周进展')
        session.switch(session.session_id)
        session.respond('换个话题')
        self.assertEqual(self.store.load(session.session_id).title, '整理 本周进展')
        self.assertEqual(self.model.complete.call_count, 2)
        session.switch()
        self.assertEqual(session.title, '新会话')

    def test_long_title_and_legacy_session_without_title(self):
        self.model.complete.return_value = ModelReply('ok')
        session = AgentSession(self.model, store=self.store)
        request = '项目计划' * 20
        session.respond(request)
        self.assertEqual(len(session.title), 32)
        self.assertTrue(session.title.endswith('…'))
        path = self.directory / f'{session.session_id}.json'
        legacy = json.loads(path.read_text('utf-8'))
        del legacy['title']
        path.write_text(json.dumps(legacy), encoding='utf-8')
        restored = self.store.load(session.session_id)
        self.assertEqual(restored.title, session.title)
        self.assertEqual(restored.messages[0]['content'], request)

    def test_two_windows_resume_history_and_todos_after_restart(self):
        self.model.complete.side_effect = [
            ModelReply('', tool_calls=(call('w', 'weather', city='广州'),)),
            ModelReply('', tool_calls=(call('a', 'todo', action='add', title='带伞'),)),
            ModelReply('已记录带伞'),
            ModelReply('', tool_calls=(call('b', 'todo', action='add', title='写周报'),)),
            ModelReply('已记录周报'),
            ModelReply('', tool_calls=(call('d', 'todo', action='done', id=1),)),
            ModelReply('已完成'),
        ]
        a = AgentSession(self.model, store=self.store)
        b = AgentSession(self.model, store=SessionStore(self.directory))
        a.respond('广州下雨就提醒我带伞')
        b.respond('提醒我写周报')
        self.assertNotEqual(a.session_id, b.session_id)
        self.assertEqual({p.name for p in self.directory.iterdir()},
                         {f'{a.session_id}.json', f'{b.session_id}.json'})
        resumed = AgentSession(self.model, store=SessionStore(self.directory),
                               session_id=a.session_id)
        resumed.respond('把刚才那一条完成掉')
        request = self.model.complete.call_args_list[-2].args[0]
        self.assertEqual(request[:-1], a.messages)
        self.assertEqual(request[-1]['content'], '把刚才那一条完成掉')
        self.assertNotIn('周报', str(request))
        self.assertEqual([m['tool_call_id'] for m in request if m['role'] == 'tool'], ['w', 'a'])
        for session_id, title, done in [(a.session_id, '带伞', True), (b.session_id, '写周报', False)]:
            resumed.switch(session_id)
            self.assertEqual(resumed.tools.execute('todo', '{"action":"list"}')['items'],
                             [{'id': 1, 'title': title, 'done': done}])

    def test_checkpoint_before_model_failure(self):
        self.model.complete.side_effect = [
            ModelReply('', tool_calls=(call('t', 'todo', action='add', title='report'),)),
            TimeoutError(),
        ]
        session = AgentSession(self.model, store=self.store)
        with self.assertRaises(TimeoutError):
            session.respond('add report')
        saved = json.loads((self.directory / f'{session.session_id}.json').read_text('utf-8'))
        self.assertEqual(saved['session_id'], session.session_id)
        self.assertEqual(saved['todos'], [{'id': 1, 'title': 'report', 'done': False}])
        self.assertEqual([m['role'] for m in saved['messages']], ['user', 'assistant', 'tool'])
        self.assertEqual(saved['messages'][-1]['tool_call_id'], 't')

    def test_snapshot_excludes_prompt_and_reasoning(self):
        session = AgentSession(self.model, store=self.store)
        self.model.complete.return_value = ModelReply('好', reasoning='scratch')
        session.respond('你好')
        on_disk = (self.directory / f'{session.session_id}.json').read_text('utf-8')
        self.assertNotIn('scratch', on_disk)
        self.assertEqual(json.loads(on_disk)['messages'], [
            {'role': 'user', 'content': '你好'}, {'role': 'assistant', 'content': '好'}])

    def test_ambiguous_short_id_never_switches_to_the_wrong_session(self):
        session = AgentSession(self.model, store=self.store)
        original = session.session_id
        second = original[:8] + ('a' if original[8] != 'a' else 'b') + original[9:]
        data = self.store.load(original).model_dump()
        data['session_id'] = second
        (self.directory / f'{second}.json').write_text(json.dumps(data), encoding='utf-8')
        with self.assertRaisesRegex(ValueError, 'unique'):
            session.switch(original[:8])
        self.assertEqual(session.session_id, original)
        session.switch(second)
        self.assertEqual(session.session_id, second)

    def test_direct_todo_changes_survive_switches(self):
        session = AgentSession(self.model, store=self.store)
        original = session.session_id
        session.tools.execute('todo', '{"action":"add","title":"report"}')
        session.switch()
        self.assertEqual(session.tools.execute('todo', '{"action":"list"}')['items'], [])
        session.switch(original)
        result = session.tools.execute('todo', '{"action":"done","id":1}')
        self.assertEqual(result, {'id': 1, 'title': 'report', 'done': True})
        self.assertTrue(self.store.load(original).todos[0].done)

    def test_stale_window_cannot_overwrite_a_newer_snapshot(self):
        a = AgentSession(self.model, store=self.store)
        b = AgentSession(self.model, store=SessionStore(self.directory), session_id=a.session_id)
        self.model.complete.return_value = ModelReply('ok')
        a.respond('first writer')
        with self.assertRaisesRegex(ValueError, 'changed elsewhere'):
            b.respond('stale writer')
        self.assertEqual(len(b.messages), 1)
        b.switch(a.session_id)
        self.assertEqual(b.messages, a.messages)
        b.respond('resumed')
        self.assertEqual([m['content'] for m in b.messages if m['role'] == 'user'],
                         ['first writer', 'resumed'])

    def test_failed_replace_keeps_previous_file_and_todos(self):
        session = AgentSession(self.model, store=self.store)
        path = self.directory / f'{session.session_id}.json'
        replace = Path.replace

        def fail_on_todo(temp, target):
            if json.loads(temp.read_text('utf-8'))['todos']:
                raise OSError('write failed')
            return replace(temp, target)

        self.model.complete.return_value = ModelReply(
            '', tool_calls=(call('a', 'todo', action='add', title='report'),))
        with patch.object(Path, 'replace', fail_on_todo), self.assertRaisesRegex(OSError, 'write failed'):
            session.respond('add a todo')
        saved = json.loads(path.read_text('utf-8'))
        self.assertEqual(saved['messages'], [{'role': 'user', 'content': 'add a todo'}])
        self.assertEqual(saved['todos'], [])
        self.assertEqual(list(self.directory.iterdir()), [path])
        self.assertEqual([m['role'] for m in session.messages], ['system', 'user'])
        self.assertEqual(session.tools.execute('todo', '{"action":"list"}')['items'], [])

    def test_trace_failure_does_not_lose_a_completed_batch(self):
        session = AgentSession(self.model, store=self.store)
        self.model.complete.return_value = ModelReply('', tool_calls=(
            call('a', 'todo', action='add', title='one'),
            call('b', 'todo', action='list'),
        ))
        with self.assertRaises(OSError):
            session.respond('add and list', trace=Mock(side_effect=OSError('log unavailable')))
        saved = self.store.load(session.session_id)
        self.assertEqual([m['tool_call_id'] for m in saved.messages if m['role'] == 'tool'], ['a', 'b'])
        self.assertEqual(json.loads(saved.messages[-1]['content'])['items'][0]['title'], 'one')
        self.assertEqual(saved.todos[0].title, 'one')

    def test_rejects_missing_or_malformed_fields_and_mismatched_ids(self):
        session = AgentSession(self.model, store=self.store)
        path = self.directory / f'{session.session_id}.json'
        snapshot = json.loads(path.read_text('utf-8'))
        incomplete = {'role': 'assistant', 'tool_calls': [call('z', 'todo', action='list')]}
        for invalid in [dict(snapshot, session_id='a' * 32), dict(snapshot, messages=[{}]),
                        dict(snapshot, messages=[{'role': 'user', 'content': 'list'}, incomplete]),
                        dict(snapshot, messages=[{'role': 'system', 'content': 'stale'}]),
                        {k: v for k, v in snapshot.items() if k != 'todos'}]:
            with self.subTest(data=invalid):
                path.write_text(json.dumps(invalid), encoding='utf-8')
                with self.assertRaises(ValueError):
                    self.store.load(session.session_id)

    def test_failed_resume_keeps_active_session(self):
        session = AgentSession(self.model, store=self.store)
        original = session.session_id
        corrupt = 'a' * 32
        path = self.directory / f'{corrupt}.json'
        path.write_text('{', encoding='utf-8')
        for bad_id in ['../other', '', '0' * 32, corrupt]:
            with self.subTest(bad_id=bad_id), self.assertRaises(ValueError):
                session.switch(bad_id)
            self.assertEqual(session.session_id, original)
        self.assertEqual(path.read_text('utf-8'), '{')
