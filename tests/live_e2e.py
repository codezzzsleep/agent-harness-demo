import os
import tempfile
import unittest
from pathlib import Path

from dotenv import load_dotenv

from model import OpenAICompatibleModel
from runtime import AgentSession


class LiveTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        load_dotenv(Path(__file__).resolve().parents[1] / '.env')
        key = os.getenv('MINIMAX_API_KEY')
        if not key:
            raise unittest.SkipTest('Set MINIMAX_API_KEY in .env')
        cls.model = OpenAICompatibleModel(
            key, os.getenv('MINIMAX_BASE_URL') or 'https://api.minimax.io/v1',
            os.getenv('MINIMAX_MODEL', 'MiniMax-M4'),
        )

    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        original = Path.cwd()
        os.chdir(folder.name)
        self.addCleanup(os.chdir, original)
        self.session = AgentSession(self.model)
        self.events = []

    def ask(self, prompt):
        return self.session.respond(prompt, trace=self.events.append).text

    def test_direct_reply(self):
        self.assertTrue(self.ask('Hello!').strip())
        self.assertEqual(self.events, [])

    def test_calculation(self):
        answer = self.ask('Use the calculator to multiply 123 by 456.')
        self.assertIn('calculator: ok', self.events)
        self.assertIn('56088', answer.replace(',', ''))

    def test_conditional_todo_and_follow_up(self):
        self.ask('Check the simulated weather in Guangzhou. Only if it rains, '
                 'add a todo titled Pack umbrella.')
        self.assertIn('weather: ok', self.events)
        self.assertIn('todo: ok', self.events)
        batches = [[c['function']['name'] for c in m['tool_calls']]
                   for m in self.session.messages if 'tool_calls' in m]
        weather = next(i for i, names in enumerate(batches) if 'weather' in names)
        self.assertTrue(any('todo' in names for names in batches[weather + 1:]))
        items = self.session.tools.execute('todo', '{"action":"list"}')['items']
        self.assertEqual([item['title'] for item in items], ['Pack umbrella'])
        self.assertIn('umbrella', self.ask('What did you just add?').lower())

    def test_sunny_skips_todo(self):
        self.ask('Check the simulated weather in Hangzhou. Only if it rains, '
                 'add a todo titled Pack umbrella.')
        self.assertIn('weather: ok', self.events)
        self.assertEqual(self.session.tools.execute('todo', '{"action":"list"}')['items'], [])
