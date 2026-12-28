from collections.abc import Callable
from pathlib import Path

from . import bash, calculator, find, read, search, todo, weather, write
from .registry import ToolRegistry
from .workspace import Workspace


def build_tools(*, root: Path | None = None, confirm: Callable[[str], bool] | None = None) -> ToolRegistry:
    registry = ToolRegistry()
    workspace = Workspace(root or Path.cwd())
    read.register(registry, workspace.target)
    write.register(registry, workspace.target, confirm)
    find.register(registry, workspace.root, workspace.target, workspace.allowed)
    bash.register(registry, workspace.root, confirm)
    calculator.register(registry)
    search.register(registry, confirm)
    weather.register(registry)
    todo.register(registry)
    return registry
