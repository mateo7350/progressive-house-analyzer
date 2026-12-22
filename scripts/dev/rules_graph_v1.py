"""Static, name-based call graph used by the active-rules registry checks (scripts/product/active_rules_v1.py).

It parses the Python sources (never imports them, so no librosa/Rekordbox needed) and answers: starting from these real
entry points, which function NAMES can be called? A call is matched by its simple name (`f(...)` or `x.f(...)`), so it
over-approximates (two functions sharing a name both count as reachable) - it can miss nothing a plain call reaches, it
cannot see a function passed around as a value or called by getattr. A rule that must be reachable is registered with a
direct caller, which is checked separately and exactly."""
from __future__ import annotations

import ast
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
SCAN = ("scripts/product", "scripts/rekordbox_writers", "scripts/dev", "src")


def source_files() -> list[Path]:
    return sorted(p for d in SCAN for p in (ROOT / d).rglob("*.py") if "__pycache__" not in p.parts)


def _called_names(node: ast.AST) -> set[str]:
    out = set()
    for n in ast.walk(node):
        if isinstance(n, ast.Call):
            f = n.func
            if isinstance(f, ast.Name):
                out.add(f.id)
            elif isinstance(f, ast.Attribute):
                out.add(f.attr)
    return out


def definitions(files: list[Path] | None = None) -> dict[str, dict]:
    """{'module:function': {'calls': set(names), 'line': n}} for top-level functions (and module-level code as '<module>')."""
    defs = {}
    for p in files or source_files():
        tree = ast.parse(p.read_text(encoding="utf-8"))
        mod, dev = p.stem, "scripts/dev" in p.as_posix()
        for node in tree.body:
            if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
                defs[f"{mod}:{node.name}"] = {"calls": _called_names(node), "line": node.lineno, "dev": dev}
        top = [n for n in tree.body if not isinstance(n, (ast.FunctionDef, ast.ClassDef, ast.AsyncFunctionDef))]
        defs[f"{mod}:<module>"] = {"calls": set().union(*[_called_names(n) for n in top]) if top else set(), "line": 1, "dev": dev}
        for node in tree.body:
            if isinstance(node, ast.ClassDef):
                defs[f"{mod}:{node.name}"] = {"calls": _called_names(node), "line": node.lineno, "dev": dev}
    return defs


def reachable_names(entries: list[str], defs: dict[str, dict]) -> set[str]:
    """Function names that can be called starting at `entries` ('module:function'). Entry names themselves included."""
    by_name: dict[str, list[str]] = {}
    for key in defs:
        if defs[key]["dev"] and key not in entries:
            continue  # a one-off script never makes a function "reachable" from the app
        by_name.setdefault(key.split(":", 1)[1], []).append(key)
    seen_keys, names = set(), set()
    stack = [e for e in entries if e in defs]
    missing = [e for e in entries if e not in defs]
    if missing:
        raise KeyError(f"entry points not found: {missing}")
    while stack:
        key = stack.pop()
        if key in seen_keys:
            continue
        seen_keys.add(key)
        names.add(key.split(":", 1)[1])
        for called in defs[key]["calls"]:
            names.add(called)
            stack.extend(k for k in by_name.get(called, []) if k not in seen_keys)
    return names


def direct_callers(function_name: str, defs: dict[str, dict]) -> list[str]:
    return sorted(k for k, v in defs.items() if function_name in v["calls"] and k.split(":", 1)[1] != function_name)
