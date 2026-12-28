import json
import unittest
from unittest.mock import Mock

from runtime import AgentSession
from tools import build_tools


class ToolTests(unittest.TestCase):
    def setUp(self):
        self.tools = build_tools()

    def test_specs(self):
        specs = self.tools.specs()
        json.dumps(specs)
        functions = {s['function']['name']: s['function'] for s in specs}
        self.assertEqual(set(functions), {'calculator', 'weather', 'todo',
                                          'read', 'write', 'find', 'bash', 'search'})
        schema = functions['calculator']['parameters']
        self.assertFalse(schema['additionalProperties'])
        self.assertEqual(schema['properties']['op']['enum'], ['+', '-', '*', '/'])
        self.assertEqual(functions['todo']['parameters']['required'], ['action'])

    def test_custom_tool(self):
        @self.tools.tool
        def echo(text: str = 'hi'):
            """Repeat text."""
            return {'text': text}

        self.assertEqual(self.tools.execute('echo', '{}'), {'text': 'hi'})
        self.assertEqual(self.tools.specs()[-1]['function']['description'], 'Repeat text.')
        with self.assertRaises(ValueError):
            self.tools.tool(echo)

    def test_calculator(self):
        for op, expected in zip('+-*/', [8, 4, 12, 3]):
            args = json.dumps(dict(a=6, b=2, op=op))
            self.assertEqual(self.tools.execute('calculator', args), {'value': expected})
        result = self.tools.execute('calculator', '{"a":1,"b":0,"op":"/"}')
        self.assertEqual(result['error'], 'division_by_zero')

    def test_mock_weather(self):
        result = self.tools.execute('weather', '{"city":"广州"}')
        self.assertTrue(result['mock'])
        self.assertEqual(result['forecast'], 'rain')
        self.assertIn('error', self.tools.execute('weather', '{"city":"unknown"}'))

    def test_invalid_calls(self):
        self.assertEqual(self.tools.execute('other', '{}')['error'], 'unknown_tool')
        for name, args in [
            ('calculator', '{"a":true,"b":2,"op":"+"}'),
            ('calculator', '{"a":1,"b":2,"op":"**"}'),
            ('weather', '{"city":"Hangzhou","extra":0}'),
            ('todo', '{'), ('todo', '{"action":"add"}'),
            ('todo', '{"action":"add","title":"  "}'),
            ('todo', '{"action":"list","id":1}'),
        ]:
            with self.subTest(args=args):
                self.assertEqual(self.tools.execute(name, args)['error'], 'invalid_arguments')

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
