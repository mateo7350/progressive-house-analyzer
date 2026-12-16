"""UX audit inventory, Python side (2026-12-16). Read-only: prints and writes output/ux_audit/dead_py.json.

Reachability starts at the scripts the app (frontend/devserver, frontend/server) names, then follows imports and any
"<script>.py" string (subprocess calls). Unused functions = top-level names nothing else in the product refers to."""
from __future__ import annotations

import ast
import json
import re
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
SCRIPTS = ROOT / "scripts"
SKIP = {"research_archive", "frozen_evidence", "__pycache__"}


def main() -> int:
    modules = {p.stem: p for p in list(SCRIPTS.rglob("*.py")) + list((ROOT / "src").rglob("*.py")) if not SKIP & set(p.parts)}
    trees = {n: ast.parse(p.read_text(encoding="utf-8-sig")) for n, p in modules.items()}
    server = "\n".join(p.read_text(encoding="utf-8") for d in ("devserver", "server")
                       for p in (ROOT / "frontend" / d).glob("*.ts"))
    roots = {m.group(1) for m in re.finditer(r"([A-Za-z0-9_]+)\.py\b", server) if m.group(1) in modules}

    def uses(name: str) -> set[str]:
        out: set[str] = set()
        for node in ast.walk(trees[name]):
            if isinstance(node, ast.Import):
                out |= {a.name.split(".")[-1] for a in node.names}
            elif isinstance(node, ast.ImportFrom):
                out |= {(node.module or "").split(".")[-1]} | {a.name for a in node.names}
            elif isinstance(node, ast.Constant) and isinstance(node.value, str) and node.value.endswith(".py"):
                out.add(Path(node.value).stem)
        return out & modules.keys()

    reached: set[str] = set()
    stack = list(roots)
    while stack:
        n = stack.pop()
        if n not in reached:
            reached.add(n)
            stack += uses(n)

    tests = {p.name: p.read_text(encoding="utf-8-sig") for p in (ROOT / "tests").glob("test_*.py")}
    tested_modules = {n for n in modules if any(re.search(rf"\b{n}\b", t) for t in tests.values())}
    off_path = [{"module": n, "file": str(p.relative_to(ROOT)).replace("\\", "/"), "usedByTests": n in tested_modules,
                 "lines": len(p.read_text(encoding="utf-8-sig").splitlines()),
                 "doc": (ast.get_docstring(trees[n]) or "").split("\n")[0][:110]}
                for n, p in sorted(modules.items()) if n not in reached]

    # every name referred to anywhere in the product (definitions themselves are not references)
    refs: dict[str, int] = {}
    for n in modules:
        for node in ast.walk(trees[n]):
            word = node.id if isinstance(node, ast.Name) else node.attr if isinstance(node, ast.Attribute) else None
            if isinstance(node, ast.ImportFrom):
                for a in node.names:
                    refs[a.name] = refs.get(a.name, 0) + 1
            if word:
                refs[word] = refs.get(word, 0) + 1
    unused = []
    for n in sorted(reached):
        for node in trees[n].body:
            if isinstance(node, (ast.FunctionDef, ast.ClassDef)) and node.name != "main" and not refs.get(node.name):
                unused.append({"module": n, "name": node.name, "line": node.lineno,
                               "usedByTests": any(re.search(rf"\b{node.name}\b", t) for t in tests.values())})

    api = (SCRIPTS / "rekordbox_writers" / "review_api.py").read_text(encoding="utf-8")
    commands = re.findall(r'"([a-z0-9-]+)": cmd_', api.split("COMMANDS = {", 1)[1].split("}", 1)[0])
    uncalled = [c for c in commands if not re.search(rf"['\"]{c}['\"]", server)]

    result = {"reached": sorted(reached), "modulesOffTheAppPath": off_path, "unusedFunctions": unused,
              "reviewApiCommands": commands, "reviewApiCommandsNoServerNames": uncalled}
    out = ROOT / "output" / "ux_audit"
    out.mkdir(parents=True, exist_ok=True)
    (out / "dead_py.json").write_text(json.dumps(result, ensure_ascii=False, indent=1), encoding="utf-8")
    print(f"reached {len(reached)} of {len(modules)} modules")
    for m in off_path:
        print(f"  off  {m['file']} ({m['lines']}) {'[tests]' if m['usedByTests'] else ''} {m['doc']}")
    print("unused functions:", [(u["module"], u["name"], "tests" if u["usedByTests"] else "-") for u in unused])
    print("review_api commands the server never names:", uncalled)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
