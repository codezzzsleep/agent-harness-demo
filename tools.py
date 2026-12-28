import inspect
import math
import operator
from collections.abc import Callable
from pathlib import Path
from typing import Annotated, Literal

from pydantic import ConfigDict, Field, ValidationError, create_model

from workspace import register_workspace


class ToolRegistry:
    def __init__(self):
        self._tools = {}

    def tool(self, fn):
        name = fn.__name__
        if name in self._tools:
            raise ValueError(f"Duplicate tool: {name}")
        description = inspect.getdoc(fn)
        if not description:
            raise ValueError(f"Missing description for {name}")
        fields = {}
        for param in inspect.signature(fn, eval_str=True).parameters.values():
            if param.kind not in (param.POSITIONAL_OR_KEYWORD, param.KEYWORD_ONLY):
                raise TypeError(f"Unsupported parameter: {param.name}")
            if param.annotation is param.empty:
                raise TypeError(f"Missing type for {param.name}")
            default = ... if param.default is param.empty else param.default
            fields[param.name] = (param.annotation, default)
        args = create_model(
            f"{name}Args",
            __config__=ConfigDict(extra="forbid", strict=True, allow_inf_nan=False),
            **fields,
        )
        self._tools[name] = (fn, description, args)
        return fn

    def specs(self) -> list[dict]:
        return [
            {"type": "function", "function": {
                "name": name, "description": description,
                "parameters": args.model_json_schema(),
            }}
            for name, (_, description, args) in self._tools.items()
        ]

    def execute(self, name: str, arguments: str) -> dict:
        if name not in self._tools:
            return {"error": "unknown_tool"}
        fn, _, args = self._tools[name]
        try:
            values = args.model_validate_json(arguments)
        except ValidationError as exc:
            details = exc.errors(include_input=False, include_url=False, include_context=False)
            return {"error": "invalid_arguments", "details": details}
        return fn(**dict(values))


OPS = {"+": operator.add, "-": operator.sub, "*": operator.mul, "/": operator.truediv}
FORECASTS = {"guangzhou": "rain", "hangzhou": "sunny", "广州": "rain", "杭州": "sunny"}


def build_tools(*, confirm: Callable[[str], bool] | None = None) -> ToolRegistry:
    registry = ToolRegistry()
    register_workspace(registry, Path.cwd(), confirm)
    todos = {}

    @registry.tool
    def calculator(a: float, b: float, op: Literal["+", "-", "*", "/"]):
        """Calculate a op b using basic arithmetic."""
        if op == "/" and b == 0:
            return {"error": "division_by_zero"}
        result = OPS[op](a, b)
        return {"value": result} if math.isfinite(result) else {"error": "overflow"}

    @registry.tool
    def weather(city: Annotated[str, Field(min_length=1, max_length=80)]):
        """Get simulated weather for Guangzhou or Hangzhou. Label it as mock data."""
        forecast = FORECASTS.get(city.strip().lower())
        if not forecast:
            return {"mock": True, "error": "unknown_city"}
        return {"mock": True, "city": city, "forecast": forecast}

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

    return registry
