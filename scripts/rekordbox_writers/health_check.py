"""Health check of the PHA <-> Rekordbox setup (read-only; it NEVER deletes, repairs or installs anything).

Runs from the Settings screen (review_api.py health) or by hand:
    .venv-rekordbox-audit\\Scripts\\python.exe scripts\\rekordbox_writers\\health_check.py

Every check returns a plain-Spanish message and, when something is wrong, what to do about it.
status: ok | warn (works, but look at it) | fail (writing to Rekordbox will not work until fixed).
"""
from __future__ import annotations

import importlib
import json
import os
import shutil
import subprocess
import sys
from datetime import datetime
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "product"))
from texts_v1 import TXT  # noqa: E402

sys.path.insert(0, str(Path(__file__).resolve().parent))
ROOT = Path(__file__).resolve().parents[2]
BACKUP_WARN_COUNT = 20
BACKUP_WARN_BYTES = 1024 ** 3  # 1 GB
BACKUP_MARGIN_BYTES = 200 * 1024 ** 2
MB = 1024 * 1024


def _check(cid: str, label: str, status: str, message: str, fix: str = "") -> dict:
    return {"id": cid, "label": label, "status": status, "message": message, "fix": fix}


def default_db_path() -> Path:
    return Path(os.environ.get("APPDATA", ".")) / "Pioneer" / "rekordbox" / "master.db"


def _running_processes():
    import psutil
    for proc in psutil.process_iter():
        try:
            yield proc.pid, proc.name()
        except (psutil.AccessDenied, psutil.NoSuchProcess):
            continue


def run_checks(*, root: Path = ROOT, db_path: Path | None = None, processes=None, disk_usage=shutil.disk_usage, which=shutil.which,
               run=subprocess.run, import_module=importlib.import_module) -> dict:
    db_path = Path(db_path) if db_path else default_db_path()
    checks: list[dict] = []

    # 1. Python environments (only checks that the interpreters exist; never touches their contents)
    audit_py = Path(root) / ".venv-rekordbox-audit" / "Scripts" / "python.exe"
    main_py = Path(root) / ".venv" / "Scripts" / "python.exe"
    checks.append(_check("venv_rekordbox", TXT.health_check.entorno_de_python_para_rekordbox, "ok" if audit_py.is_file() else "fail",
                         "Encontrado (.venv-rekordbox-audit)." if audit_py.is_file() else "No encuentro .venv-rekordbox-audit.",
                         "" if audit_py.is_file() else TXT.health_check.la_app_no_puede_leer))
    checks.append(_check("venv_main", "Entorno principal de Python (.venv)", "ok" if main_py.is_file() else "warn",
                         "Encontrado." if main_py.is_file() else TXT.health_check.no_encuentro_venv_solo_hace,
                         "" if main_py.is_file() else TXT.health_check.para_analizar_temas_nuevos_pedi))

    # 2. libraries
    try:
        mod = import_module("pyrekordbox")
        checks.append(_check("pyrekordbox", "Lector de Rekordbox (pyrekordbox)", "ok", f"Disponible (versión {getattr(mod, '__version__', '?')})."))
    except ImportError:
        checks.append(_check("pyrekordbox", "Lector de Rekordbox (pyrekordbox)", "fail", TXT.health_check.pyrekordbox_no_esta_disponible_en,
                             TXT.health_check.abri_la_app_con_iniciar))
    try:
        import_module("numpy")
        checks.append(_check("numpy", "Cálculo numérico (numpy)", "ok", "Disponible."))
    except ImportError:
        checks.append(_check("numpy", "Cálculo numérico (numpy)", "warn", TXT.health_check.numpy_no_esta_disponible_no,
                             TXT.health_check.abri_la_app_con_iniciar_2))

    # 3. ffmpeg (mp3 / flac support for the audible-start detection)
    exe = which("ffmpeg")
    ffmpeg_ok = False
    if exe:
        try:
            ffmpeg_ok = run([exe, "-version"], capture_output=True, timeout=20).returncode == 0
        except (OSError, subprocess.SubprocessError):
            ffmpeg_ok = False
    checks.append(_check("ffmpeg", "ffmpeg (para leer mp3)", "ok" if ffmpeg_ok else "warn",
                         "Listo." if ffmpeg_ok else TXT.health_check.no_encuentro_ffmpeg_no_puedo,
                         "" if ffmpeg_ok else TXT.health_check.instala_ffmpeg_y_agregalo_al))

    # 4. master.db
    db_ok, size = False, 0
    try:
        size = db_path.stat().st_size
        with db_path.open("rb") as fh:
            fh.read(16)
        db_ok = size > 0
    except OSError:
        db_ok = False
    checks.append(_check("master_db", TXT.health_check.base_de_datos_de_rekordbox, "ok" if db_ok else "fail",
                         f"Encontrada: {db_path} ({size / MB:.0f} MB)." if db_ok else f"No puedo leer {db_path}.",
                         "" if db_ok else TXT.health_check.abri_rekordbox_al_menos_una))

    # 5. Rekordbox and its Agent closed
    from rekordbox_sync import find_rekordbox_process
    try:
        hit = find_rekordbox_process((processes or _running_processes)())
        proc_error = None
    except ImportError as exc:  # psutil missing
        hit, proc_error = None, str(exc)
    if proc_error:
        checks.append(_check("rekordbox_closed", "Rekordbox cerrado", "warn", TXT.health_check.no_pude_revisar_si_rekordbox, TXT.health_check.cerra_rekordbox_a_mano_antes))
    elif hit:
        checks.append(_check("rekordbox_closed", "Rekordbox cerrado", "warn", TXT.health_check.hay_un_proceso_de_rekordbox(hit[1]),
                             TXT.health_check.cerra_rekordbox_y_su_agent))
    else:
        checks.append(_check("rekordbox_closed", "Rekordbox cerrado", "ok", "Rekordbox y su Agent están cerrados."))

    # 6. free space for a backup (one full copy of master.db + margin)
    if db_ok:
        try:
            free = disk_usage(db_path.parent).free
            need = size + BACKUP_MARGIN_BYTES
            good = free >= need
            checks.append(_check("disk_space", TXT.health_check.espacio_para_la_copia_de, "ok" if good else "fail",
                                 TXT.health_check.hay_gb_libres_una_copia(free / 1024 ** 3, need / MB) if good
                                 else TXT.health_check.quedan_mb_libres_y_una(free / MB, need / MB),
                                 "" if good else TXT.health_check.libera_espacio_en_el_disco))
        except OSError:
            checks.append(_check("disk_space", TXT.health_check.espacio_para_la_copia_de, "warn", TXT.health_check.no_pude_medir_el_espacio, TXT.health_check.revisa_que_el_disco_tenga))

    # 7. accumulated backups: LIST ONLY, never deleted
    backups = {"count": 0, "total_mb": 0.0, "files": []}
    if db_ok:
        files = sorted(db_path.parent.glob("master.db*.bak"), key=lambda p: p.stat().st_mtime)
        backups["count"] = len(files)
        backups["total_mb"] = round(sum(p.stat().st_size for p in files) / MB, 1)
        backups["files"] = [{"name": p.name, "mb": round(p.stat().st_size / MB, 1), "modified": datetime.fromtimestamp(p.stat().st_mtime).strftime("%Y-%m-%d %H:%M")} for p in files]
        many = len(files) > BACKUP_WARN_COUNT or sum(p.stat().st_size for p in files) > BACKUP_WARN_BYTES
        checks.append(_check("backups", "Copias de seguridad acumuladas", "warn" if many else "ok",
                             TXT.health_check.hay_copias_bak_que_ocupan(backups['count'], backups['total_mb']),
                             (TXT.health_check.nunca_las_borro_sola_cuando
                              if many else "Nunca las borro sola.")))

    # 8. saved decisions (information)
    dec_dir = Path(root) / "data" / "human_decisions"
    n_dec = len(list(dec_dir.glob("*.json"))) if dec_dir.is_dir() else 0
    checks.append(_check("decisions", "Respuestas guardadas", "ok", TXT.health_check.hay_respuestas_tuyas_de_temas(n_dec)))

    blockers = {"venv_rekordbox", "pyrekordbox", "master_db", "disk_space"}
    fails = [c for c in checks if c["status"] == "fail"]
    ready = not fails and not any(c["id"] == "rekordbox_closed" and c["status"] != "ok" for c in checks)
    return {"ok": not fails, "ready_to_write": ready, "generated_at": datetime.now().isoformat(timespec="seconds"), "checks": checks, "backups": backups,
            "summary": ("Todo listo para escribir." if ready else TXT.health_check.hay_cosas_para_arreglar_antes + "; ".join(c["label"] for c in checks if c["status"] != "ok" and (c["status"] == "fail" or c["id"] in blockers | {"rekordbox_closed"})) + ".")}


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")
    print(json.dumps(run_checks(), ensure_ascii=False, indent=1))
