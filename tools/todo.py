from typing import Annotated, Literal

from pydantic import Field

from session import Session, Todo


def register(registry, session: Session):
    @registry.tool
    def todo(
        action: Literal["add", "list", "done"],
        title: Annotated[str, Field(min_length=1, max_length=200, pattern=r"\S")] | None = None,
        id: Annotated[int, Field(gt=0)] | None = None,
    ):
        """Manage this session's todos: add with title, list with no extras, done with id."""
        todos = session.state.todos
        if action == "add" and title is not None and id is None:
            item = Todo(id=len(todos) + 1, title=title.strip())
            with session.edit() as state:
                state.todos.append(item)
            return item.model_dump()
        if action == "list" and title is None and id is None:
            return {"items": [item.model_dump() for item in todos]}
        if action == "done" and id is not None and title is None:
            if id > len(todos):
                return {"error": "todo_not_found"}
            item = todos[id - 1].model_copy(update={"done": True})
            with session.edit() as state:
                state.todos[id - 1] = item
            return item.model_dump()
        return {"error": "invalid_arguments"}
