import re
from collections.abc import Iterator
from contextlib import contextmanager
from pathlib import Path
from uuid import uuid4

from pydantic import BaseModel, ConfigDict, Field, ValidationError, field_validator, model_validator


SESSION_ID = re.compile(r'[0-9a-f]{32}')
UNTITLED = '新会话'
TITLE_LIMIT = 32
MAX_SUMMARY_CHARS = 1600


def make_title(text: str) -> str:
    """Use the first sentence, keeping the original message intact."""
    text = text.strip()
    text = re.sub(r'^(?:你好|您好|hi|hello)[！!,，。\s]+', '', text, flags=re.I) or text
    first = re.split(r'[\n。！？!?]|\.(?=\s|$)', text, maxsplit=1)[0]
    title = ' '.join((first or text).split())
    title = ''.join(c for c in title if c.isprintable())
    title = re.sub(r'^(?:请帮我|麻烦帮我|帮我|请问)[，,\s]*', '', title) or title
    if len(title) > TITLE_LIMIT:
        return title[:TITLE_LIMIT - 1].rstrip() + '…'
    return title or UNTITLED


class Todo(BaseModel):
    model_config = ConfigDict(strict=True, frozen=True, extra='forbid')
    id: int = Field(gt=0)
    title: str = Field(max_length=200, pattern=r'\S')
    done: bool = False


class HistorySummary(BaseModel):
    """Covers messages[:end]. The message at end starts the next turn."""

    model_config = ConfigDict(strict=True, frozen=True, extra='forbid')
    end: int = Field(gt=0)
    text: str = Field(max_length=MAX_SUMMARY_CHARS, pattern=r'\S')


class SessionState(BaseModel):
    model_config = ConfigDict(strict=True, extra='forbid')
    session_id: str = Field(default_factory=lambda: uuid4().hex)
    title: str = Field(default=UNTITLED, min_length=1, max_length=TITLE_LIMIT)
    revision: int = Field(default=0, ge=0)
    messages: list[dict]
    todos: list[Todo]
    summary: HistorySummary | None = None

    @model_validator(mode='after')
    def check_summary(self):
        if self.summary:
            end = self.summary.end
            if end >= len(self.messages) or self.messages[end]['role'] != 'user':
                raise ValueError('Invalid summary boundary')
        return self

    @field_validator('messages')
    @classmethod
    def check_history(cls, messages: list[dict]) -> list[dict]:
        if messages and messages[0].get('role') != 'user':
            raise ValueError('Expected a user message first')
        pending: list[str] = []
        for message in messages:
            role, content = message.get('role'), message.get('content')
            if role not in ('user', 'assistant', 'tool'):
                raise ValueError('Invalid message role')
            if pending and role != 'tool':
                raise ValueError('Missing tool results')
            calls = message.get('tool_calls')
            if calls:
                if role != 'assistant' or not isinstance(calls, list):
                    raise ValueError('Invalid tool calls')
                for call in reversed(calls):
                    if not isinstance(call, dict) or not isinstance(call.get('id'), str):
                        raise ValueError('Invalid tool call ID')
                    fn = call.get('function')
                    if not isinstance(fn, dict) or not all(
                        isinstance(fn.get(k), str) for k in ('name', 'arguments')
                    ):
                        raise ValueError('Invalid tool call')
                    pending.append(call['id'])
            elif not isinstance(content, str):
                raise ValueError('Invalid message content')
            elif role == 'tool':
                if not pending or pending.pop() != message.get('tool_call_id'):
                    raise ValueError('Unexpected tool result')
        if pending:
            raise ValueError('Incomplete tool batch')
        return messages

    @field_validator('todos')
    @classmethod
    def check_ids(cls, items: list[Todo]) -> list[Todo]:
        if any(item.id != i for i, item in enumerate(items, 1)):
            raise ValueError('Invalid todo IDs')
        return items


class SessionStore:
    """One local JSON snapshot per conversation."""

    def __init__(self, directory: Path):
        self.directory = directory
        self.directory.mkdir(parents=True, exist_ok=True)

    def _path(self, session_id: str) -> Path:
        if not SESSION_ID.fullmatch(session_id):
            raise ValueError('Invalid session ID. Use /sessions to see available IDs.')
        return self.directory / f'{session_id}.json'

    def list_ids(self) -> list[str]:
        paths = [p for p in self.directory.glob('*.json')
                 if SESSION_ID.fullmatch(p.stem) and p.is_file()]
        return [p.stem for p in sorted(paths, key=lambda p: p.stat().st_mtime_ns, reverse=True)]

    def load(self, session_id: str) -> SessionState:
        if re.fullmatch(r'[0-9a-f]{8,31}', session_id):
            matches = [key for key in self.list_ids() if key.startswith(session_id)]
            if len(matches) != 1:
                raise ValueError('No unique session match. Use /sessions to see full IDs.')
            session_id = matches[0]
        path = self._path(session_id)
        try:
            state = SessionState.model_validate_json(path.read_bytes())
        except FileNotFoundError:
            raise ValueError(f'Session {session_id} not found.') from None
        except ValidationError:
            raise ValueError(f'Invalid session file: {path.name}') from None
        if state.session_id != session_id or state.revision == 0:
            raise ValueError(f'Invalid session file: {path.name}')
        if 'title' not in state.model_fields_set and state.messages:
            state.title = make_title(state.messages[0]['content'])
        return state

    def save(self, state: SessionState) -> None:
        path = self._path(state.session_id)
        # Exclusive creation serializes writers of this ID only. A failed write
        # leaves the last complete snapshot in place.
        temp = path.with_suffix('.tmp')
        try:
            stream = temp.open('x', encoding='utf-8')
        except FileExistsError:
            raise ValueError(f'Session write already in progress: {temp.name}') from None
        try:
            with stream:
                if state.revision:
                    if self.load(state.session_id).revision != state.revision:
                        raise ValueError(f'Session changed elsewhere. Run /resume {state.session_id}.')
                elif path.exists():
                    raise ValueError('Session ID already exists.')
                snapshot = SessionState(
                    session_id=state.session_id, title=state.title, revision=state.revision + 1,
                    messages=state.messages, todos=state.todos, summary=state.summary,
                )
                stream.write(snapshot.model_dump_json(indent=2, exclude={
                    'messages': {'__all__': {'reasoning_content'}},
                }))
            temp.replace(path)
            state.revision = snapshot.revision
        except BaseException:
            temp.unlink(missing_ok=True)
            raise


class Session:
    """Stage changes until the outermost operation succeeds."""

    def __init__(self, store: SessionStore | None = None, session_id: str | None = None):
        self.store = store
        self._draft: SessionState | None = None
        if session_id is None:
            self._saved = SessionState(messages=[], todos=[])
            if store:
                store.save(self._saved)
        elif store:
            self._saved = store.load(session_id)
        else:
            raise ValueError('Resuming requires a session store.')

    @property
    def state(self) -> SessionState:
        return self._draft or self._saved

    def start_turn(self, text: str) -> None:
        with self.edit() as state:
            if not state.messages:
                state.title = make_title(text)
            state.messages.append({'role': 'user', 'content': text})

    @contextmanager
    def edit(self) -> Iterator[SessionState]:
        # A direct todo edit saves immediately. During an agent tool batch it
        # joins the existing draft so its matching messages are saved with it.
        if self._draft is not None:
            yield self._draft
            return
        self._draft = self._saved.model_copy(update={
            'messages': self._saved.messages.copy(),
            'todos': self._saved.todos.copy(),
        })
        try:
            yield self._draft
            if self.store:
                self.store.save(self._draft)
            self._saved = self._draft
        finally:
            self._draft = None
