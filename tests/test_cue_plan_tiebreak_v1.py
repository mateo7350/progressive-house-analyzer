"""Desempate de cue_plan_v1 (2026-12-21): ante un empate exacto de costo entre etiquetas, una sección unida muestra la
etiqueta que aparece PRIMERO en ella, y el resultado es el mismo en cualquier proceso (nada depende del orden de un set
de strings, que cambia con PYTHONHASHSEED)."""
import json
import os
import subprocess
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts" / "product"))

from cue_budget_v1 import NEUTRAL as N, VOICE as V  # noqa: E402
from cue_plan_v1 import plan_cues  # noqa: E402


def _shown(seq, K):
    """Etiqueta mostrada por cada sección, de izquierda a derecha."""
    return [lab for _, _, lab in plan_cues(seq, K)["sections"]]


class FirstAppearingWins(unittest.TestCase):
    """K=1 fuerza una sola sección: las etiquetas empatadas compiten por representarla."""

    def test_arc_three_then_four(self):
        # N,3,N,4: mostrar 3 o mostrar 4 cuesta lo mismo (2.0); gana el 3, que aparece primero
        self.assertEqual(_shown([N, 3, N, 4], 1), [3])

    def test_arc_four_then_three(self):
        self.assertEqual(_shown([N, 4, N, 3], 1), [4])

    def test_tie_between_neutral_and_a_color_goes_to_the_first_one(self):
        # mostrar el color sobre cuatro Neutro (4 x 0.5) cuesta lo mismo que mostrar Neutro sobre el color (2.0)
        self.assertEqual(_shown([3, N, N, N, N], 1), [3])
        self.assertEqual(_shown([N, N, N, N, 3], 1), [N])

    def test_every_order_gives_the_same_answer_every_time(self):
        for seq in ([N, 3, N, 4], [N, 4, N, 3], [3, N, N, N, N], [N, N, N, N, 3]):
            first = _shown(seq, 1)
            for _ in range(20):
                self.assertEqual(_shown(seq, 1), first)

    def test_voice_never_loses_its_cuadratura_to_a_tie(self):
        seq = [1, 1, V, 3, V, 4, 4, 0, 0]
        for i, j, lab in plan_cues(seq, 5)["sections"]:
            if any(seq[t] == V for t in range(i, j)):
                self.assertEqual(lab, V)


class SameResultInEveryProcess(unittest.TestCase):
    def test_hash_seeds_do_not_change_the_plan(self):
        code = ("import json,sys;sys.path.insert(0,r'%s');from cue_plan_v1 import plan_cues;"
                "from cue_budget_v1 import NEUTRAL as N,VOICE as V;"
                "seq=[0,0,N,3,N,4,1,1,N,2,N,5,5,N,3,N,4,V,V,N,1,N,2,0,0,N,4,N,3];"
                "print(json.dumps(plan_cues(seq,6)['sections']))") % (ROOT / "scripts" / "product")
        outs = set()
        for seed in range(8):
            r = subprocess.run([sys.executable, "-c", code], capture_output=True, text=True,
                               env={**os.environ, "PYTHONHASHSEED": str(seed)})
            self.assertEqual(r.returncode, 0, r.stderr)
            outs.add(r.stdout.strip())
        self.assertEqual(len(outs), 1, outs)

    def test_random_sequences_give_one_plan_across_hash_seeds(self):
        # 60 secuencias con arcos, Neutro y voz mezclados (los empates abundan): el mismo resultado en 5 procesos
        code = ("import json,random,sys,hashlib;sys.path.insert(0,r'%s');from cue_plan_v1 import plan_cues;"
                "from cue_budget_v1 import NEUTRAL as N,VOICE as V;rng=random.Random(2026);h=hashlib.sha256();"
                "[h.update(json.dumps(plan_cues(seq,K)).encode()) for seq,K in "
                "[([rng.choice([0,1,2,3,4,5,N,N,V]) for _ in range(rng.randint(12,32))],rng.randint(4,10)) for _ in range(60)]];"
                "print(h.hexdigest())") % (ROOT / "scripts" / "product")
        outs = set()
        for seed in range(5):
            r = subprocess.run([sys.executable, "-c", code], capture_output=True, text=True,
                               env={**os.environ, "PYTHONHASHSEED": str(seed)})
            self.assertEqual(r.returncode, 0, r.stderr)
            outs.add(r.stdout.strip())
        self.assertEqual(len(outs), 1, outs)


if __name__ == "__main__":
    unittest.main()
