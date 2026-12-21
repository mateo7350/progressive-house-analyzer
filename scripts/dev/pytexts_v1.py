"""The words the Python side shows a person (messages, labels, questions), found in the source and moved to ONE catalog.

    python scripts/dev/pytexts_v1.py                  # what is still outside the catalog, per file
    python scripts/dev/pytexts_v1.py --apply          # move them: rewrite the sources + scripts/product/texts_v1.py

The catalog is ``scripts/product/texts_v1.py`` (``TXT.<file>.<text>``; a sentence with values is a function of them). The
rule is the same as the screens' (frontend/tools/text-scan.cjs): a Spanish sentence is never a literal in the code. The
files of the plan fingerprint (track_fingerprint_v1.HARM_CODE_FILES) are NOT touched: editing one makes every stored plan
"desactualizado" (it needs a restamp and mate's OK) - they are listed under PENDING in the test and here.
"""
from __future__ import annotations

import ast
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
CATALOG = ROOT / "scripts" / "product" / "texts_v1.py"
PLAN_CATALOG = ROOT / "scripts" / "product" / "plan_texts_v1.py"  # the words that end up INSIDE a stored plan: part of the plan fingerprint
sys.path.insert(0, str(ROOT / "scripts" / "product"))

SCAN_DIRS = ("scripts/product", "scripts/rekordbox_writers")
# never text for a person: this module, one-off tools, research, tests
SKIP_FILES = re.compile(r"(^|/)(texts_v1|plan_texts_v1|pha_data_paths_v1|.*_poc.*|run_.*|fix_.*|backfill_.*|migrate_.*|merge_.*|restamp_.*|"
                        r"export_.*|blind_test_v1|hmm_resolve_v1|loop_repetition_grouping_v1|prepare_memory_cue_library_frozen_v1|build_v1_integrated_vm_poc|track_fingerprint_v1)\.py$")

SENT = re.compile(r"[A-Za-zÁÉÍÓÚáéíóúñÑ]{3,}\S* \S*[A-Za-zÁÉÍÓÚáéíóúñÑ]{2,} \S*[A-Za-zÁÉÍÓÚáéíóúñÑ]{2,}")
SPANISH = re.compile(r"\b(el|la|los|las|de|que|no|se|un|una|para|con|por|en|tema|temas|cue|cues|falta|hay|sin|ya|del|al|es|está|pude|"
                     r"podés|elegí|revisá|abrí|cerrá|tu|vos|más|y|o)\b", re.I)
DEV_CALLS = ("print", "logging.", "log.", "logger.", "parser.", "ap.", "sub.", "warnings.")


def pending_files() -> list[str]:
    """Files that carry the plan fingerprint: their words wait for mate's OK (a restamp of every stored plan)."""
    import track_fingerprint_v1 as tf
    return [f for f in tf.HARM_CODE_FILES if f.endswith(".py")]


def files() -> list[Path]:
    out = []
    for d in SCAN_DIRS:
        for p in sorted((ROOT / d).glob("*.py")):
            rel = p.relative_to(ROOT).as_posix()
            if SKIP_FILES.search(rel) or p.name.startswith("test_"):
                continue
            out.append(p)
    return out


def catalog_of(path: Path) -> tuple[Path, str]:
    """A file of the plan fingerprint keeps its words in plan_texts_v1 (also fingerprinted); every other file in texts_v1."""
    return (PLAN_CATALOG, "PTXT") if path.relative_to(ROOT).as_posix() in set(pending_files()) else (CATALOG, "TXT")


def _doc_ids(tree: ast.AST) -> set[int]:
    ids = set()
    for n in ast.walk(tree):
        if isinstance(n, (ast.Module, ast.FunctionDef, ast.ClassDef, ast.AsyncFunctionDef)) and n.body \
                and isinstance(n.body[0], ast.Expr) and isinstance(n.body[0].value, ast.Constant):
            ids.add(id(n.body[0].value))
    return ids


def scan(path: Path, source: str | None = None) -> list[dict]:
    """Every Spanish sentence in one file that is not a docstring, a log line or a comparison."""
    src = source if source is not None else path.read_text(encoding="utf-8")
    tree = ast.parse(src)
    docs = _doc_ids(tree)
    parent = {id(c): n for n in ast.walk(tree) for c in ast.iter_child_nodes(n)}
    found = []
    for n in ast.walk(tree):
        if isinstance(n, ast.Constant) and isinstance(n.value, str):
            if id(n) in docs or isinstance(parent.get(id(n)), (ast.JoinedStr, ast.FormattedValue)):
                continue
            text = n.value
        elif isinstance(n, ast.JoinedStr):
            if isinstance(parent.get(id(n)), (ast.JoinedStr, ast.FormattedValue)):
                continue
            text = "".join(v.value if isinstance(v, ast.Constant) else "{}" for v in n.values)
        else:
            continue
        if not SENT.search(text) or len(SPANISH.findall(text)) < 2:
            continue
        p = parent.get(id(n))
        if isinstance(p, ast.Compare) or (isinstance(p, ast.Subscript) and p.slice is n):
            continue
        if isinstance(p, ast.Dict) and n in p.keys:
            continue
        dev = False
        q = p
        while q is not None and not isinstance(q, ast.stmt):
            if isinstance(q, ast.Call):
                fn = ast.unparse(q.func)
                if fn.startswith(DEV_CALLS) or fn.endswith("add_argument"):
                    dev = True
            q = parent.get(id(q))
        if dev:
            continue
        found.append({"node": n, "line": n.lineno, "text": text})
    return found


# ---------------------------------------------------------------- the catalog
def _slug(text: str, taken: set[str]) -> str:
    import unicodedata
    plain = unicodedata.normalize("NFD", text).encode("ascii", "ignore").decode()
    words = re.sub(r"[^A-Za-z0-9 ]+", " ", plain).split()[:5]
    key = "_".join(w.lower() for w in words) or "texto"
    if key[0].isdigit():
        key = "t_" + key
    base, i = key[:40], 2
    key = base
    while key in taken:
        key = f"{base}_{i}"
        i += 1
    return key


def _fstring_template(node: ast.JoinedStr) -> tuple[str, list[str], list[str]]:
    """(template body with {name} holes, parameter names, the source of each value)."""
    used: set[str] = set()
    body, params, args = "", [], []
    for v in node.values:
        if isinstance(v, ast.Constant):
            body += v.value.replace("{", "{{").replace("}", "}}")
            continue
        e = v.value
        base = (e.id if isinstance(e, ast.Name) else e.attr if isinstance(e, ast.Attribute)
                else e.func.id if isinstance(e, ast.Call) and isinstance(e.func, ast.Name) else "valor")
        base = re.sub(r"\W", "", base) or "valor"
        if base[0].isdigit() or base in {"def", "class", "lambda", "from", "import", "in", "is", "not", "or", "and", "if", "else", "for", "while", "return"}:
            base += "_"
        name, i = base, 2
        while name in used:
            name = f"{base}{i}"
            i += 1
        used.add(name)
        spec = ""
        if v.format_spec is not None:
            spec = ":" + "".join(x.value for x in v.format_spec.values if isinstance(x, ast.Constant))
        conv = {-1: "", 115: "!s", 114: "!r", 97: "!a"}[v.conversion]
        body += "{" + name + conv + spec + "}"
        params.append(name)
        args.append(ast.unparse(e))
    return body, params, args


def _q(s: str) -> str:
    return '"' + s.replace("\\", "\\\\").replace('"', '\\"').replace("\n", "\\n") + '"'


def load_catalog(catalog: Path = CATALOG) -> dict[str, dict[str, str]]:
    groups: dict[str, dict[str, str]] = {}
    if not catalog.exists():
        return groups
    tree = ast.parse(catalog.read_text(encoding="utf-8"))
    for n in tree.body:
        if isinstance(n, ast.Assign) and isinstance(n.targets[0], ast.Name) and n.targets[0].id == "_GROUPS":
            for k, v in zip(n.value.keys, n.value.values):
                groups[k.value] = {ek.value: ast.get_source_segment(catalog.read_text(encoding="utf-8"), ev) for ek, ev in zip(v.keys, v.values)}
    return groups


def write_catalog(groups: dict[str, dict[str, str]], catalog: Path = CATALOG, name: str = "TXT") -> None:
    lines = ['"""The words the Python side shows a person (generated by scripts/dev/pytexts_v1.py, then edited by hand: THIS FILE IS THE SOURCE).',
             "",
             f"``{name}.<file>.<text>``; a sentence with values in it is a function of them. A message is changed HERE, never in the code that",
             "raises it. tests/test_loose_texts_py_v1.py fails when a Spanish sentence is a literal anywhere else.",
             '"""',
             "from types import SimpleNamespace",
             "",
             "_GROUPS = {"]
    for g, entries in groups.items():
        if not entries:
            continue
        lines.append(f'    "{g}": {{')
        for k, src in entries.items():
            lines.append(f'        "{k}": {src},')
        lines.append("    },")
    lines += ["}", "", "", f"{name} = SimpleNamespace(**{{g: SimpleNamespace(**e) for g, e in _GROUPS.items()}})", ""]
    catalog.write_text("\n".join(lines), encoding="utf-8", newline="\n")


def _offsets(src: str):
    lines = src.splitlines(keepends=True)
    starts, pos = [], 0
    for ln in lines:
        starts.append(pos)
        pos += len(ln.encode("utf-8"))
    raw = src.encode("utf-8")
    return starts, raw


def convert(path: Path, groups: dict[str, dict[str, str]], name: str = "TXT", module: str = "texts_v1") -> tuple[str, int]:
    src = path.read_text(encoding="utf-8")
    eol = "\r\n" if "\r\n" in src else "\n"
    total = 0
    for _ in range(8):
        hits = scan(path, src)
        if not hits:
            break
        starts, raw = _offsets(src)
        edits = []
        for h in hits:
            n = h["node"]
            a = starts[n.lineno - 1] + n.col_offset
            b = starts[n.end_lineno - 1] + n.end_col_offset
            if any(a < e[1] and b > e[0] for e in edits):
                continue
            # a sentence whose values are themselves sentences waits for the next round
            if isinstance(n, ast.JoinedStr) and any(isinstance(v, ast.FormattedValue) and any(
                    isinstance(x, (ast.Constant, ast.JoinedStr)) and isinstance(getattr(x, "value", None), str) and SENT.search(x.value) and len(SPANISH.findall(x.value)) >= 2
                    for x in ast.walk(v.value)) for v in n.values):
                continue
            group = path.stem
            entries = groups.setdefault(group, {})
            if isinstance(n, ast.Constant):
                body = _q(n.value)
                ref_args = None
                entry = body
            else:
                body, params, ref_args = _fstring_template(n)
                entry = f"lambda {', '.join(params)}: f{_q(body)}" if params else f"f{_q(body)}"
                if not params:
                    ref_args = None
                    entry = _q(body.replace("{{", "{").replace("}}", "}"))
            key = next((k for k, v in entries.items() if v == entry), None)
            if key is None:
                key = _slug(h["text"].replace("{}", " "), set(entries))
                entries[key] = entry
            ref = f"{name}.{group}.{key}" + (f"({', '.join(ref_args)})" if ref_args is not None else "")
            edits.append((a, b, ref))
        if not edits:
            break
        for a, b, ref in sorted(edits, reverse=True):
            raw = raw[:a] + ref.encode("utf-8") + raw[b:]
        src = raw.decode("utf-8")
        total += len(edits)
    if total and f"from {module} import {name}" not in src:
        tree = ast.parse(src)
        last = 0
        for n in tree.body:
            if isinstance(n, (ast.Import, ast.ImportFrom)):
                last = n.end_lineno
        lines = src.splitlines(keepends=True)
        add = []
        if path.parent.name == "rekordbox_writers":
            add.append(f'sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "product")){eol}')
        add.append(f"from {module} import {name}  # noqa: E402{eol}")
        lines[last:last] = add
        src = "".join(lines)
    return src, total


def main(argv: list[str]) -> int:
    apply = "--apply" in argv
    catalogs = {CATALOG: load_catalog(CATALOG), PLAN_CATALOG: load_catalog(PLAN_CATALOG)}
    moved = 0
    for p in files():
        hits = scan(p)
        if not apply:
            if hits:
                print(f"{len(hits):4d}  {p.relative_to(ROOT).as_posix()}")
                if "--list" in argv:
                    for h in hits:
                        print(f"        {h['line']}: {h['text'][:110]!r}")
            moved += len(hits)
            continue
        cat, name = catalog_of(p)
        src, n = convert(p, catalogs[cat], name, cat.stem)
        if n:
            ast.parse(src)  # never write a file that does not parse
            p.write_text(src, encoding="utf-8", newline="")
            moved += n
            print(f"{n:4d}  {p.relative_to(ROOT).as_posix()}")
    if apply:
        for cat, name in ((CATALOG, "TXT"), (PLAN_CATALOG, "PTXT")):
            if catalogs[cat]:
                write_catalog(catalogs[cat], cat, name)
    print(f"{moved} texts {'moved to' if apply else 'outside'} the catalogs")
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
