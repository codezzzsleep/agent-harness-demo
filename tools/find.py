import fnmatch
import os
from pathlib import Path


def register(registry, root, target, allowed):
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
