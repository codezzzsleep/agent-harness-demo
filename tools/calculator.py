import math
import operator
from typing import Literal


OPS = {"+": operator.add, "-": operator.sub, "*": operator.mul, "/": operator.truediv}


def register(registry):
    @registry.tool
    def calculator(a: float, b: float, op: Literal["+", "-", "*", "/"]):
        """Calculate a op b using basic arithmetic."""
        if op == "/" and b == 0:
            return {"error": "division_by_zero"}
        result = OPS[op](a, b)
        return {"value": result} if math.isfinite(result) else {"error": "overflow"}
