import json
import unittest

from tools import ToolRegistry, build_tools


class RegistryTests(unittest.TestCase):
    def test_specs(self):
        specs = build_tools().specs()
        json.dumps(specs)
        functions = {s['function']['name']: s['function'] for s in specs}
        self.assertEqual(set(functions), {'calculator', 'search', 'weather', 'todo'})
        schema = functions['calculator']['parameters']
        self.assertFalse(schema['additionalProperties'])
        self.assertEqual(schema['properties']['op']['enum'], ['+', '-', '*', '/'])
        self.assertEqual(functions['todo']['parameters']['required'], ['action'])

    def test_custom_tool(self):
        registry = ToolRegistry()

        @registry.tool
        def echo(text: str = 'hi'):
            """Repeat text."""
            return {'text': text}

        self.assertEqual(registry.execute('echo', '{}'), {'text': 'hi'})
        self.assertEqual(registry.specs()[0]['function']['description'], 'Repeat text.')
        with self.assertRaises(ValueError):
            registry.tool(echo)
