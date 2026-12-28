from pathlib import Path

from . import bash, find, read, write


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

    read.register(registry, target)
    write.register(registry, target, confirm)
    find.register(registry, root, target, allowed)
    bash.register(registry, root, confirm)
