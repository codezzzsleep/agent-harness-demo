from pathlib import Path


class Workspace:
    def __init__(self, root: Path):
        self.root = root.resolve()

    def allowed(self, path: Path) -> bool:
        for part in path.relative_to(self.root).parts:
            name = part.lower().rstrip(' .')
            if name in {'.git', '.venv', '__pycache__', 'node_modules'} or name.startswith('.env'):
                return False
        return True

    def target(self, path: str) -> Path | None:
        if Path(path).anchor or '..' in Path(path).parts or ':' in path or '\0' in path:
            return None
        try:
            candidate = self.root / path
            resolved = candidate.resolve()
            if resolved.is_relative_to(self.root) and self.allowed(candidate) and self.allowed(resolved):
                return resolved
        except (OSError, RuntimeError, ValueError):
            return None
