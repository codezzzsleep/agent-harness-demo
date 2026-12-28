import fnmatch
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


def register_workspace(registry, root: Path, confirm):
    root = root.resolve()

    def allowed(path):
        for part in path.relative_to(root).parts:
            name = part.lower().rstrip(' .')
            if name in {'.git', '.venv', '__pycache__', 'node_modules'} or name.startswith('.env'):
                return False
        return True

    def target(path):
        if Path(path).anchor or '..' in Path(path).parts or ':' in path or '\0' in path:
            return None
        try:
            candidate = root / path
            resolved = candidate.resolve()
            if resolved.is_relative_to(root) and allowed(candidate) and allowed(resolved):
                return resolved
        except (OSError, RuntimeError, ValueError):
            return None

    @registry.tool
    def read(path: str, offset: Annotated[int, Field(ge=0)] = 0,
             limit: Annotated[int, Field(ge=1, le=16000)] = 8000):
        """Read a relative UTF-8 workspace file. Offset and limit count characters from zero."""
        file = target(path)
        if file is None:
            return {'error': 'path_denied'}
        if not file.is_file():
            return {'error': 'file_not_found'}
        try:
            with file.open(encoding='utf-8') as stream:
                while offset:
                    chunk = stream.read(min(offset, 8192))
                    if not chunk:
                        break
                    offset -= len(chunk)
                text = stream.read(limit + 1)
            return {'content': text[:limit], 'truncated': len(text) > limit}
        except UnicodeDecodeError:
            return {'error': 'not_utf8'}
        except OSError:
            return {'error': 'read_failed'}

    @registry.tool
    def write(path: str, content: Annotated[str, Field(max_length=64000)]):
        """Create or replace a relative UTF-8 workspace file after approval, creating parents."""
        file = target(path)
        if file is None or file.is_dir():
            return {'error': 'path_denied'}
        action = 'overwrite' if file.exists() else 'create'
        if not confirm or not confirm(f'{action} {str(file)!r} with {content!r}'):
            return {'error': 'permission_denied'}
        try:
            file.parent.mkdir(parents=True, exist_ok=True)
            file.write_text(content, encoding='utf-8', newline='')
            return {'path': path, 'characters': len(content)}
        except OSError:
            return {'error': 'write_failed'}

    @registry.tool
    def find(pattern: str = '*', path: str = '.'):
        """Recursively find up to 100 workspace files by filename glob, e.g. *.py, under path."""
        folder = target(path)
        if folder is None:
            return {'error': 'path_denied'}
        if not folder.is_dir():
            return {'error': 'directory_not_found'}
        matches = []
        for current, dirs, files in os.walk(folder):
            base = Path(current)
            dirs[:] = sorted(d for d in dirs if allowed(base / d) and
                             (base / d).resolve() == base / d)
            for name in sorted(fnmatch.filter(files, pattern)):
                item = base / name
                if allowed(item) and not item.is_symlink():
                    if len(matches) == 100:
                        return {'files': matches, 'truncated': True}
                    matches.append(item.relative_to(root).as_posix())
        return {'files': matches, 'truncated': False}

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
