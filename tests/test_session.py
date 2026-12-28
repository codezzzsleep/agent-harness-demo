import unittest
from unittest.mock import Mock

from model import ModelReply
from runtime import AgentSession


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
