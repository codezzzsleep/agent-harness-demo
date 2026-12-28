from collections.abc import Callable

from . import calculator, search, todo, weather
from .registry import ToolRegistry


def build_tools(*, confirm: Callable[[str], bool] | None = None) -> ToolRegistry:
    registry = ToolRegistry()
    calculator.register(registry)
    search.register(registry, confirm)
    weather.register(registry)
    todo.register(registry)
    return registry
