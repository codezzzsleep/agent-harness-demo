import inspect

from pydantic import ConfigDict, ValidationError, create_model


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
