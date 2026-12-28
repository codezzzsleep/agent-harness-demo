import json
import subprocess
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import Mock, patch

from tools import ToolRegistry
from tools.bash import bash_path
from tools.workspace import register_workspace


class WorkspaceTests(unittest.TestCase):
    def setUp(self):
        tmp = TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.tools = ToolRegistry()
        self.confirm = Mock(return_value=True)
        register_workspace(self.tools, self.root, self.confirm)

    def run_tool(self, name, **args):
        return self.tools.execute(name, json.dumps(args))

    def test_files(self):
        path = 'src/demo.txt'
        self.run_tool('write', path=path, content='abcd')
        self.assertEqual(self.run_tool('read', path=path, offset=1, limit=2),
                         {'content': 'bc', 'truncated': True})
        (self.root / '.env').touch()
        self.assertEqual(self.run_tool('find')['files'], [path])
        self.assertEqual(self.run_tool('find', pattern='*.py')['files'], [])
        self.confirm.return_value = False
        self.assertEqual(self.run_tool('write', path=path, content='x')['error'], 'permission_denied')
        self.assertEqual(self.run_tool('read', path=path)['content'], 'abcd')

    def test_denied_paths(self):
        for path in ['../outside', '.env', '.git/config', str(self.root.resolve())]:
            self.assertEqual(self.run_tool('read', path=path)['error'], 'path_denied')
            self.assertEqual(self.run_tool('write', path=path, content='')['error'], 'path_denied')
        self.confirm.assert_not_called()

    @unittest.skipUnless(bash_path(), 'Bash unavailable')
    def test_bash(self):
        result = self.run_tool('bash', command='printf hello')
        self.assertEqual(result, {'output': 'hello', 'truncated': False, 'exit_code': 0})
        self.assertEqual(self.run_tool('bash', command='exit 3')['exit_code'], 3)

    @patch('tools.bash.bash_path', return_value='bash')
    @patch('tools.bash.subprocess.run', side_effect=subprocess.TimeoutExpired('bash', 15))
    def test_confirmation_and_timeout(self, run, shell):
        self.confirm.return_value = False
        self.assertEqual(self.run_tool('bash', command='pwd')['error'], 'permission_denied')
        run.assert_not_called()
        self.confirm.return_value = True
        self.assertEqual(self.run_tool('bash', command='pwd')['error'], 'timeout')
