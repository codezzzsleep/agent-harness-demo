from typing import Annotated

from pydantic import Field


def register(registry, target):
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
