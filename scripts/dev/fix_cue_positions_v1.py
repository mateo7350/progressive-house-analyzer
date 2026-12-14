"""One-off repair of the cue decisions built from wrong positions (2026-12-12). Dry run unless ``--apply``.

1. Every cue position stored by the 2/11 migration is revoked ("anulada: migración con posición errónea").
2. Every delete whose position could be reconstructed with certainty is recorded as a delete by position that still has to be
   confirmed (the app keeps it, and asks "Mantener mi borrado / Aceptar el cue nuevo").
3. Every earlier cue-conflict answer is revoked: its position came from the broken reader or from the migration.

Nothing is erased: revoked entries stay in the file with their reason. Running it twice changes nothing the second time.

  python scripts/dev/fix_cue_positions_v1.py --data-dir <data> --confirmed <final_edits.json> [--exclude <contentId>] [--apply]
"""
import argparse
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "product"))
import human_decisions_v1 as hd  # noqa: E402

ANNULLED = "anulada: migración con posición errónea"
WRONG_ANSWER = "anulada: la pregunta usaba una posición errónea; se vuelve a preguntar"
MIGRATION_SOURCE = "review_decisions_migration_v1"
REPAIR_SOURCE = "cue_repair_v1"  # what this script records: "Deshacer" only undoes what the person answered on screen


def _load(path: Path) -> dict:
    return json.loads(path.read_text(encoding="utf-8")) if path.is_file() else {}


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--data-dir", required=True, type=Path)
    ap.add_argument("--confirmed", required=True, type=Path)
    ap.add_argument("--apply", action="store_true")
    ap.add_argument("--exclude", action="append", default=[], help="content id left completely untouched")
    args = ap.parse_args()
    store = args.data_dir / "human_decisions"
    confirmed = _load(args.confirmed)
    totals = {"migradas_anuladas": 0, "respuestas_anuladas": 0, "borrados_registrados": 0, "preguntas_esperadas": 0,
              "sin_cue_en_el_plan": 0, "ya_registrados": 0, "temas_sin_certeza": 0, "tarjetas_revisar": 0}

    ids = sorted(({p.stem for p in store.glob("*.json") if ".bak" not in p.name} | set(confirmed)) - set(args.exclude))
    for cid in ids:
        live = [d for d in hd.load(cid, store) if d["kind"] == "cue"]
        for d in live:
            migrated = d.get("source") == MIGRATION_SOURCE
            answer = d.get("tipo") == hd.CUE_CONFLICT_TIPO and str(d.get("answered_at", "")) < "2026-12-12"
            if not (migrated or answer):
                continue
            totals["migradas_anuladas" if migrated else "respuestas_anuladas"] += 1
            if args.apply:
                hd.revoke(cid, d["decision_id"], ANNULLED if migrated else WRONG_ANSWER, store)

        entry = confirmed.get(cid)
        if not entry:
            continue
        deleted = [i for i, o in entry["overrides"].items() if o.get("action") == "delete"]
        if not deleted:
            continue
        if not entry.get("certain"):
            totals["temas_sin_certeza"] += 1
            print(f"{cid}  sin certeza  {len(deleted)} borrado(s)  {entry['name']}")
            if not any(d.get("tipo") == hd.CUE_LISTEN_TIPO for d in hd.load(cid, store)):
                totals["tarjetas_revisar"] += 1
                if args.apply:
                    hd.record(cid, "cue", grid_beat_index=0, seconds=0.0, plan_origin=0, tipo=hd.CUE_LISTEN_TIPO,
                              question="Revisá este tema escuchando", answer="no_se_por_ahora", directory=store,
                              source=REPAIR_SOURCE, extra={"n_deletes": len(deleted)})
            continue
        grid = _load(args.data_dir / "harm_grid_cache" / f"{cid}.json").get("grid") or []
        plan = _load(args.data_dir / "harm_plans" / f"{cid}.json").get("plan") or {}
        cues = [float(c["start_seconds"]) for c in plan.get("projected_cues") or [] if not c.get("is_first_section")]
        already = [float(d["seconds"]) for d in hd.cue_deletes(cid, store)]
        for seconds in sorted(float(entry["times"][i]) for i in deleted):
            if any(abs(seconds - t) <= 1.0 for t in already):
                totals["ya_registrados"] += 1
                continue
            asks = any(abs(seconds - t) <= 8.0 for t in cues)
            totals["borrados_registrados"] += 1
            totals["preguntas_esperadas" if asks else "sin_cue_en_el_plan"] += 1
            print(f"{cid}  {int(seconds) // 60}:{int(seconds) % 60:02d}  {'pregunta' if asks else 'ya no hay cue'}  {entry['name']}")
            if args.apply:
                index = min(range(len(grid)), key=lambda k: abs(grid[k]["time_ms"] - seconds * 1000)) if grid else 0
                hd.record(cid, "cue", grid_beat_index=index, seconds=seconds, plan_origin=0, tipo=hd.CUE_DELETE_TIPO,
                          question="Quitaste este cue en Review", answer="si",
                          grid_fingerprint_value=hd.grid_fingerprint(grid) if grid else None, directory=store,
                          source=REPAIR_SOURCE, extra={"state_bits": None, "needs_confirmation": True, "deleted_on": entry["decided"]})

    print(("APLICADO " if args.apply else "SIMULACIÓN (nada cambió) ") + json.dumps(totals, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    sys.exit(main())
