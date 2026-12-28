from collections.abc import Callable

from session import Session

from . import calculator, search, todo, weather
from .registry import ToolRegistry


def build_tools(
    *, confirm: Callable[[str], bool] | None = None, session: Session | None = None
) -> ToolRegistry:
    registry = ToolRegistry()
    calculator.register(registry)
    search.register(registry, confirm)
    weather.register(registry)
    todo.register(registry, session or Session())
    return registry
