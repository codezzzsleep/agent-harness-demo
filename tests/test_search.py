import json
import unittest
from unittest.mock import Mock, patch

import httpx

from model import ModelReply
from runtime import AgentSession
from tests.helpers import call
from tools import build_tools


@patch('tools.search.httpx.post')
class SearchTests(unittest.TestCase):
    def test_denied_and_invalid(self, post):
        tools = build_tools()
        for args, error in [({'query': 'test'}, 'permission_denied'),
                            ({'query': ' '}, 'invalid_arguments'),
                            ({'query': 'test', 'limit': 6}, 'invalid_arguments')]:
            self.assertEqual(tools.execute('search', json.dumps(args))['error'], error)
        post.assert_not_called()

    def test_errors(self, post):
        tools = build_tools(confirm=lambda _: True)
        post.side_effect = [httpx.ReadTimeout('timeout'),
                            httpx.Response(401, request=httpx.Request('POST', 'https://example.org'))]
        for error in ['search_timeout', 'check_TAVILY_API_KEY_in_dotenv']:
            self.assertEqual(tools.execute('search', '{"query":"test"}')['error'], error)

    def test_search_then_todo(self, post):
        post.return_value.json.return_value = {'results': [
            {'title': 'Pathlib', 'url': 'https://example.org', 'content': 'a' * 900}]}
        def complete(messages, tools):
            if messages[-1]['role'] == 'user':
                return ModelReply('', tool_calls=(call('a', 'search', query='pathlib'),))
            result = json.loads(messages[-1]['content'])
            if messages[-1]['tool_call_id'] == 'a':
                hit = result['results'][0]
                self.assertEqual(len(hit['snippet']), 600)
                return ModelReply('', tool_calls=(call('b', 'todo', action='add', title=hit['title']),))
            return ModelReply(result['title'])

        model = Mock()
        model.complete.side_effect = complete
        session = AgentSession(model, confirm=lambda _: True)
        with patch.dict('os.environ', TAVILY_API_KEY='test'):
            self.assertEqual(session.respond('search and save').text, 'Pathlib')
        self.assertEqual(post.call_args.kwargs['headers']['Authorization'], 'Bearer test')
        self.assertEqual(model.complete.call_count, 3)
