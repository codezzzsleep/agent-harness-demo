from collections.abc import Callable
from pathlib import Path

from . import calculator, todo, weather
from .registry import ToolRegistry
from .workspace import register_workspace


def build_tools(*, confirm: Callable[[str], bool] | None = None) -> ToolRegistry:
    registry = ToolRegistry()
    register_workspace(registry, Path.cwd(), confirm)
    calculator.register(registry)
    weather.register(registry)
    todo.register(registry)
    return registry
