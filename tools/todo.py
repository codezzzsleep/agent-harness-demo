from typing import Annotated, Literal

from pydantic import Field


def register(registry):
    todos = {}

    @registry.tool
    def todo(
        action: Literal["add", "list", "done"],
        title: Annotated[str, Field(min_length=1, max_length=200, pattern=r"\S")] | None = None,
        id: Annotated[int, Field(gt=0)] | None = None,
    ):
        """Manage this session's todos: add with title, list with no extras, done with id."""
        if action == "add" and title is not None and id is None:
            key = len(todos) + 1
            todos[key] = {"id": key, "title": title.strip(), "done": False}
            return todos[key].copy()
        if action == "list" and title is None and id is None:
            return {"items": [item.copy() for item in todos.values()]}
        if action == "done" and id is not None and title is None:
            if id not in todos:
                return {"error": "todo_not_found"}
            todos[id]["done"] = True
            return todos[id].copy()
        return {"error": "invalid_arguments"}
