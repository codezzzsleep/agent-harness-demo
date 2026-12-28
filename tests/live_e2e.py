import json
import os
import unittest
from pathlib import Path
from unittest.mock import patch

from dotenv import load_dotenv

from cli import load_token_budget
from model import OpenAICompatibleModel, TokenBudget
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
            os.getenv('MINIMAX_MODEL', 'MiniMax-M4'), budget=load_token_budget(),
        )

    def setUp(self):
        self.session = AgentSession(self.model)
        self.events = []

    def ask(self, prompt):
        return self.session.respond(prompt, trace=self.events.append).text

    def weather_result_index(self, city_names, forecast):
        for i, message in enumerate(self.session.messages):
            if message['role'] == 'tool':
                result = json.loads(message['content'])
                if 'forecast' in result:
                    self.assertIn(result['city'].lower(), city_names)
                    self.assertEqual(result['forecast'], forecast)
                    return i
        self.fail('Missing weather result')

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
        weather = self.weather_result_index({'guangzhou', '广州'}, 'rain')
        additions = [i for i, message in enumerate(self.session.messages)
                     for call in message.get('tool_calls', [])
                     if call['function']['name'] == 'todo'
                     and json.loads(call['function']['arguments']).get('action') == 'add']
        self.assertEqual(len(additions), 1)
        self.assertGreater(additions[0], weather)
        items = self.session.tools.execute('todo', '{"action":"list"}')['items']
        self.assertEqual([item['title'] for item in items], ['Pack umbrella'])
        answer = self.ask('What did you just add? Reply only with the exact todo title.')
        self.assertEqual(answer.strip(), 'Pack umbrella')

    def test_sunny_skips_todo(self):
        self.ask('Check the simulated weather in Hangzhou. Only if it rains, '
                 'add a todo titled Pack umbrella.')
        self.assertIn('weather: ok', self.events)
        self.weather_result_index({'hangzhou', '杭州'}, 'sunny')
        self.assertEqual(self.session.tools.execute('todo', '{"action":"list"}')['items'], [])

    def test_recall_after_prompt_compaction(self):
        # Seed a transcript locally so the live test only pays for the summary and follow-up.
        with self.session.session.edit() as state:
            state.messages.extend([
                {'role': 'user', 'content': 'Remember the project codename: Pine-713.'},
                {'role': 'assistant', 'content': 'I will remember that.'},
            ])
            for i in range(10):
                state.messages.extend([
                    {'role': 'user', 'content': f'Check log {i}: ' + 'status ok ' * 90},
                    {'role': 'assistant', 'content': 'No errors.'},
                ])
        output = self.model.budget.max_completion_tokens
        with patch.object(self.model, 'budget', TokenBudget(4096 + output, output)):
            answer = self.ask('What was the project codename? Return only the exact codename.')
        summary = self.session.session.state.summary
        self.assertIsNotNone(summary)
        self.assertIn('Pine-713', summary.text)
        self.assertEqual(answer.strip(), 'Pine-713')
