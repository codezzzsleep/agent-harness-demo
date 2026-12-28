import json


def call(key, name, **args):
    return {"id": key, "type": "function",
            "function": {"name": name, "arguments": json.dumps(args)}}
