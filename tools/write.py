from typing import Annotated

from pydantic import Field


def register(registry, target, confirm):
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
