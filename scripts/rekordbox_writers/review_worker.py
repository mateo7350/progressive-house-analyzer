"""Long-lived worker for review_api.py's READ-ONLY commands (plan step 2 of option B: persistent Python processes).

The devserver (frontend/devserver/pythonWorker.ts) starts it under .venv-rekordbox-audit and talks JSON Lines on
stdin/stdout: one request per line -> one response per line, matched by "id".

  ready:     {"id": null, "ready": true, "pid": 1234}   first line; pid of the real interpreter
  request:   {"id": 17, "command": "preview", "payload": {...}}
  response:  {"id": 17, "result": {...}}      result = exactly what `review_api.py <command>` prints today
  control:   {"id": 18, "control": "ping"} / {"id": 19, "control": "invalidate"}  ->  {"id": .., "result": {"ok": true}}
  rejected:  {"id": 20, "result": {"ok": false, "error": "COMMAND_NOT_ALLOWED", ...}}  (never executed)

Safety rules:
- WHITELIST: only the read-only commands below run here. Everything that writes Rekordbox (write, delete,
  delete-batch) or PHA data (decision, vocal answers, libraries, forget, saving the vocal policy) is refused and keeps
  its one-process-per-request path. review-list is allowed: its only write, rd.migrate_to_content_id, is an atomic
  create-if-absent that is safe with concurrent callers (see review_decisions.py).
- master.db is opened and closed inside each command (review_api._open_db/_close); nothing read from it is kept
  between requests. The plans cache is keyed on a signature of its input files (review_api.all_plans).
- stdout is reserved for the protocol: file descriptor 1 is pointed at stderr for everything else, so a stray print
  or a library warning can never corrupt a response.
- It exits on stdin EOF (the devserver closed it or died) and when --parent-pid is no longer alive.
"""
from __future__ import annotations

import argparse
import json
import os
import sys
import threading
import time
from pathlib import Path

HERE = Path(__file__).resolve().parent
if str(HERE) not in sys.path:
    sys.path.insert(0, str(HERE))

ALLOWED_COMMANDS = frozenset({
    "status", "health", "library-list", "vocal-policy", "vocal-list", "vocal-siblings", "vocal-audio-info",
    "preview", "delete-preview", "delete-preview-batch", "waveform-3band", "unanalyzed-tracks", "review-list",
    "question-list", "playlist-folders", "playlists",
})


def refusal(command, reason: str) -> dict:
    return {"ok": False, "error": "COMMAND_NOT_ALLOWED",
            "message": f"El proceso permanente solo atiende consultas de lectura ({reason}): {command!r} no se ejecutó."}


def check_allowed(command, payload) -> dict | None:
    """None when the request may run here, else the refusal to send back (the command is never executed)."""
    if command not in ALLOWED_COMMANDS:
        return refusal(command, "comando fuera de la lista blanca")
    if command == "vocal-policy" and isinstance(payload, dict) and payload.get("rule"):
        return refusal(command, "guardar la política de voz es una escritura")
    return None


def handle(api, message: dict) -> dict:
    """One request -> the response object (without the id). Never raises."""
    control = message.get("control")
    if control == "ping":
        return {"ok": True}
    if control == "invalidate":
        api._reset_plans_cache()
        return {"ok": True}
    command, payload = message.get("command"), message.get("payload") or {}
    if not isinstance(payload, dict):
        return {"ok": False, "error": "BAD_REQUEST", "message": "payload inválido."}
    refused = check_allowed(command, payload)
    if refused is not None:
        return refused
    try:
        return api.COMMANDS[command](dict(payload))
    except api.ApiError as exc:  # same shape review_api.main() prints
        return {"ok": False, "error": exc.code, "message": exc.message}
    except Exception as exc:  # noqa: BLE001 - same shape review_api.main() prints
        return {"ok": False, "error": "INTERNAL", "message": f"Error interno: {str(exc)[:300]}"}


def _watch_parent(parent_pid: int, interval: float = 2.0) -> None:
    import psutil
    while True:
        time.sleep(interval)
        if not psutil.pid_exists(parent_pid):
            os._exit(0)


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--parent-pid", type=int, default=None)
    args = parser.parse_args(argv)

    # Reserve the real stdout for protocol lines; everything else (prints, warnings, C-level writes) goes to stderr.
    protocol = os.fdopen(os.dup(1), "w", encoding="utf-8", newline="\n")
    os.dup2(2, 1)
    sys.stdout = sys.stderr
    stdin = os.fdopen(os.dup(0), "rb")

    if args.parent_pid:
        threading.Thread(target=_watch_parent, args=(args.parent_pid,), daemon=True).start()

    import review_api as api  # imported once: this is the whole point of the worker

    # pid = this real interpreter (on Windows a venv's python.exe is only a launcher around it), for the devserver's
    # memory checks and tree shutdown.
    protocol.write(json.dumps({"id": None, "ready": True, "pid": os.getpid()}) + "\n")
    protocol.flush()
    for raw in stdin:
        try:
            message = json.loads(raw.decode("utf-8"))
            request_id = message.get("id")
        except (ValueError, UnicodeDecodeError, AttributeError):
            message, request_id = None, None
        result = handle(api, message) if isinstance(message, dict) else \
            {"ok": False, "error": "BAD_REQUEST", "message": "Pedido ilegible."}
        protocol.write(json.dumps({"id": request_id, "result": result}, ensure_ascii=False, default=str) + "\n")
        protocol.flush()
    return 0


if __name__ == "__main__":
    sys.exit(main())
