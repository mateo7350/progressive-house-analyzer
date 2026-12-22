"""Barrera permanente (2026-12-21): el cálculo del plan no puede depender del orden de un set de strings (cambia con
PYTHONHASHSEED en cada proceso) ni de un desempate implícito.

Motivo: cue_plan_v1 recorría `set(seq[i:j])` y elegía con `<` estricto; con dos arcos de igual costo ganaba el primero que
el set devolvía, y el mismo tema salía con otro color según la corrida (Abity, 2026-12-21).

Reglas, sobre los módulos que calculan el plan:
  1. Nunca se recorre un set (set(...), frozenset(...), {a, b}, {x for ...}) en un `for` ni en una comprensión: se recorre
     dict.fromkeys(...) / sorted(...) / una lista. Preguntar `x in set(...)` o operar con conjuntos está bien.
  2. min()/max() con `key=` devuelve el primero ante un empate: la clave debe ser una tupla con el desempate escrito, o la
     llamada figura en TIE_SAFE con la razón por la que el orden de entrada ya es determinista."""
import ast
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts" / "product"))

import track_fingerprint_v1 as tf  # noqa: E402

PLAN_MODULES = sorted(tf.HARM_CODE_FILES)  # the fingerprint now covers everything the plan computation reaches

# (archivo, función que lo contiene) -> por qué el empate ya es determinista
TIE_SAFE = {
    ("scripts/product/phase_anchors_v1.py", "_on_grid"): "dos índices consecutivos de un array ordenado; el empate cae en el menor",
    ("scripts/product/harm_library_batch_v1.py", "_cue_consumption"): "min over a list in the plan's cue order (by time): an equal distance falls on the earlier cue, always",
    ("scripts/product/local_marker_v1.py", "entry_at"): "un dict insertado en orden creciente de j: el empate cae en el menor j",
}


def _is_set_expr(node):
    if isinstance(node, (ast.Set, ast.SetComp)):
        return True
    return isinstance(node, ast.Call) and isinstance(node.func, ast.Name) and node.func.id in ("set", "frozenset")


def _functions(tree):
    owner = {}
    for fn in ast.walk(tree):
        if isinstance(fn, (ast.FunctionDef, ast.AsyncFunctionDef)):
            for n in ast.walk(fn):
                owner[id(n)] = fn.name
    return owner


class PlanDeterminismLint(unittest.TestCase):
    def _trees(self):
        for rel in PLAN_MODULES:
            path = ROOT / rel
            if path.is_file():
                yield rel, ast.parse(path.read_text(encoding="utf-8"))

    def test_no_loop_over_a_set(self):
        bad = []
        for rel, tree in self._trees():
            for n in ast.walk(tree):
                iters = [n.iter] if isinstance(n, (ast.For, ast.AsyncFor)) else [g.iter for g in n.generators] if isinstance(n, (ast.ListComp, ast.SetComp, ast.DictComp, ast.GeneratorExp)) else []
                bad += [f"{rel}:{it.lineno}" for it in iters if _is_set_expr(it)]
        self.assertEqual(bad, [], "recorrer un set depende de PYTHONHASHSEED: usá dict.fromkeys(...) o sorted(...)")

    def test_min_max_with_key_name_their_tie_break(self):
        bad = []
        for rel, tree in self._trees():
            owner = _functions(tree)
            for n in ast.walk(tree):
                if isinstance(n, ast.Call) and isinstance(n.func, ast.Name) and n.func.id in ("min", "max"):
                    key = next((k.value for k in n.keywords if k.arg == "key"), None)
                    if key is None:
                        continue
                    tuple_key = isinstance(key, ast.Lambda) and isinstance(key.body, ast.Tuple)
                    if not tuple_key and (rel, owner.get(id(n), "")) not in TIE_SAFE:
                        bad.append(f"{rel}:{n.lineno} ({owner.get(id(n), '<módulo>')})")
        self.assertEqual(bad, [], "min/max con key= devuelve el primero ante un empate: key=lambda x: (..., desempate) o TIE_SAFE")

    def test_the_linted_modules_exist(self):
        self.assertTrue([rel for rel, _ in self._trees()], "ningún módulo del plan encontrado")
        self.assertGreaterEqual(len(list(self._trees())), 10)


if __name__ == "__main__":
    unittest.main()
