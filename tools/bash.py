import os
import shutil
import subprocess
from pathlib import Path
from tempfile import TemporaryFile
from typing import Annotated

from pydantic import Field


def bash_path():
    if os.name == 'nt' and (git := shutil.which('git')):
        candidate = Path(git).parents[1] / 'bin' / 'bash.exe'
        if candidate.is_file():
            return str(candidate)
    return shutil.which('bash')


def register(registry, root, confirm):
    @registry.tool
    def bash(command: Annotated[str, Field(min_length=1, max_length=4096)]):
        """Run an approved noninteractive Bash command from the workspace (15s timeout)."""
        shell = bash_path()
        if not shell:
            return {'error': 'bash_not_found'}
        if not confirm or not confirm(f'unsandboxed Bash in {str(root)!r}: {command!r}'):
            return {'error': 'permission_denied'}
        env = {k: v for k, v in os.environ.items() if k.upper() in {
            'PATH', 'SYSTEMROOT', 'TEMP', 'TMP', 'HOME', 'USERPROFILE', 'LANG', 'WINDIR'}}
        try:
            with TemporaryFile() as output:
                result = subprocess.run(
                    [shell, '--noprofile', '--norc', '-c', command], cwd=root, env=env,
                    stdin=subprocess.DEVNULL, stdout=output, stderr=subprocess.STDOUT, timeout=15,
                )
                output.seek(0)
                data = output.read(8193)
            response = {'exit_code': result.returncode, 'output': data[:8192].decode('utf-8', 'replace'),
                        'truncated': len(data) > 8192}
            if result.returncode:
                response['error'] = 'command_failed'
            return response
        except subprocess.TimeoutExpired:
            return {'error': 'timeout'}
        except OSError:
            return {'error': 'bash_failed'}
