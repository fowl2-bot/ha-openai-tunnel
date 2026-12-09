"""Bootstrap native-verifier binding validation only; watcher code is release-owned."""
import json


def valid_id(value):
    return isinstance(value, str) and 0 < len(value) <= 256 and value.isascii() and value.isprintable() and not value.startswith("-") and not any(c.isspace() for c in value)


def bindings(raw):
    data = json.loads(raw)
    if not isinstance(data, dict) or not data:
        raise ValueError("provider bindings required")
    seen = set()
    for namespace, row in data.items():
        if not isinstance(row, dict) or set(row) != {"instance", "driver"} or not all(valid_id(v) for v in row.values()):
            raise ValueError("invalid provider bindings")
        pair = (row["instance"], row["driver"])
        if namespace == "junie":
            if pair != ("junie", "acpRegistry"):
                raise ValueError("invalid Junie provider binding")
        elif namespace not in {"codex", "opencode", "antigravity"}:
            raise ValueError("invalid provider bindings")
        if pair in seen:
            raise ValueError("ambiguous provider binding")
        seen.add(pair)
    return json.dumps(data, sort_keys=True)
