import json
import unittest

from tools import build_tools


class ToolTests(unittest.TestCase):
    def setUp(self):
        self.tools = build_tools()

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
