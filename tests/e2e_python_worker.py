"""End-to-end checks of the persistent Python worker (option B, step 4) against a real Vite dev server.

MANUAL, slow (~15-25 min) and deliberately NOT named test_*.py, so `unittest discover` never runs it. Run it with
.venv-rekordbox-audit's python (it needs psutil, pyrekordbox and sqlcipher3):

    .venv-rekordbox-audit\\Scripts\\python.exe tests\\e2e_python_worker.py [--work DIR] [--port 5195]

Safety:
- Everything runs on a COPY of the project made in --work (default: %TEMP%\\pha_e2e_python_worker), OUTSIDE the
  real folder: code, data/, the output/ subsets the review reads, frontend/node_modules and .venv-rekordbox-audit.
- Rekordbox is a COPY too: the dev server runs with APPDATA pointed at --work\\appdata, which holds a copy of
  Pioneer\\rekordbox (master.db, playlists, ANLZ share; no backups). Copying refuses to start while the real
  master.db has a -wal/-shm file (i.e. while something has it open); afterwards the copy's hash must equal the real
  one's. Every DB write in here asserts that its target is inside --work.
- Deliberate faults (hang / garbage / crash) are patched ONLY into the copy's review_worker.py, triggered by a flag
  file in --work; the copy's plugin gets a short worker timeout from E2E_WORKER_TIMEOUT_MS.
- PHA_PYTHON_WORKERS=on is set only in the environment of the test server started here.
- Never ports 5173/5174.

Scenarios (one fresh server per group, results in --work\\results.json):
  1 stale data: vocal answer / decision / forgotten track / new analysis / master.db change (checkpointed and
    WAL-only) / a write through the app's own spawn path -> the NEXT request reflects it, served by the worker.
  2 faults: worker killed mid-request, hang (timeout), garbage, 3 crashes -> plan B for the session + console
    warning. Records exactly what the HTTP client (the screen) received.
  3 master.db never held open by the worker: after each of hundreds of requests, and while idle.
  4 concurrency: review-lists and many small requests at once; small ones never wait behind the long one.
  5 memory over a long simulated session; no python.exe left after a normal close and after an abrupt kill.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import os
import shutil
import statistics
import subprocess
import sys
import tempfile
import threading
import time
import urllib.error
import urllib.parse
import urllib.request
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import psutil

REAL = Path(__file__).resolve().parents[1]
REAL_APPDATA = Path(os.environ["APPDATA"])
REAL_RB = REAL_APPDATA / "Pioneer" / "rekordbox"
BASE = "/api/rekordbox-review"
TIMESTAMP_KEYS = {"generatedAt", "generated_at"}
FORBIDDEN_PORTS = {5173, 5174}

OUTPUT_SUBSETS = ["memory_cue_library_preparation_v1/full_frozen_hvr_v1", "memory_cue_projection_v1",
                  "mvp_end_to_end_dryrun_v1", "review_cache"]


def log(*a):
    print(*a, flush=True)


def sha256(path: Path) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as fh:
        for chunk in iter(lambda: fh.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest().upper()


def robocopy(src: Path, dst: Path, *extra: str) -> None:
    r = subprocess.run(["robocopy", str(src), str(dst), "/E", "/NFL", "/NDL", "/NJH", "/NJS", "/NP", *extra], capture_output=True, text=True)
    if r.returncode >= 8:
        raise RuntimeError(f"robocopy {src} failed ({r.returncode}): {r.stdout[-500:]}")


# ---- 0. the isolated copy -------------------------------------------------------------------------------------------

class Env:
    def __init__(self, work: Path, port: int):
        self.work = work
        self.repo = work / "repo"
        self.appdata = work / "appdata"
        self.db = self.appdata / "Pioneer" / "rekordbox" / "master.db"
        self.fault = work / "fault.txt"
        self.held = work / "held_analysis"
        self.port = port
        self.python = self.repo / ".venv-rekordbox-audit" / "Scripts" / "python.exe"

    def inside(self, p: Path) -> bool:
        return str(Path(p).resolve()).lower().startswith(str(self.work.resolve()).lower())


def build_copy(env: Env) -> dict:
    assert not env.inside(REAL) and not str(env.work.resolve()).lower().startswith(str(REAL).lower()), "work dir must be outside the project"
    if env.work.exists():
        shutil.rmtree(env.work)
    env.work.mkdir(parents=True)
    t = time.time()
    for d in ("scripts", "src", "data", ".venv-rekordbox-audit"):
        robocopy(REAL / d, env.repo / d, "/XD", "__pycache__")
    robocopy(REAL / "frontend", env.repo / "frontend", "/XD", "node_modules", ".local", "/XF", ".env.local")
    robocopy(REAL / "frontend" / "node_modules", env.repo / "frontend" / "node_modules")
    for sub in OUTPUT_SUBSETS:
        if (REAL / "output" / sub).exists():
            robocopy(REAL / "output" / sub, env.repo / "output" / sub)
    # Rekordbox: refuse while the real DB is open by anything (a -wal/-shm exists while a connection is open).
    for suffix in ("-wal", "-shm"):
        if (REAL_RB / f"master.db{suffix}").exists():
            raise SystemExit(f"master.db{suffix} exists: something has the real master.db open; not copying now.")
    real_sha = sha256(REAL_RB / "master.db")
    robocopy(REAL_RB, env.appdata / "Pioneer" / "rekordbox", "/XD", "Crashes", "/XF", "*.bak", "*backup*", "master.db-wal", "master.db-shm")
    if (REAL_APPDATA / "Pioneer" / "rekordbox6").exists():
        robocopy(REAL_APPDATA / "Pioneer" / "rekordbox6", env.appdata / "Pioneer" / "rekordbox6")
    copy_sha = sha256(env.db)
    assert copy_sha == real_sha, "master.db copy differs from the real one"
    assert sha256(REAL_RB / "master.db") == real_sha, "the real master.db changed while copying"
    patch_copy(env)
    return {"seconds": round(time.time() - t, 1), "master_db_sha256": real_sha}


def patch_copy(env: Env) -> None:
    """Fault hooks and a short worker timeout - applied to the COPY only."""
    worker = env.repo / "scripts" / "rekordbox_writers" / "review_worker.py"
    src = worker.read_text(encoding="utf-8")
    hook_def = '''
def _e2e_fault():  # E2E TEST COPY ONLY
    p = os.environ.get("E2E_FAULT_FILE")
    try:
        return Path(p).read_text(encoding="utf-8").strip() if p else None
    except OSError:
        return None


def main(argv=None) -> int:'''
    assert src.count("\ndef main(argv=None) -> int:") == 1
    src = src.replace("\ndef main(argv=None) -> int:", hook_def, 1)
    old = '''        result = handle(api, message) if isinstance(message, dict) else \\'''
    new = '''        fault = _e2e_fault() if isinstance(message, dict) and message.get("command") else None
        if fault == "garbage":
            protocol.write("E2E: this line is not JSON\\n")
            protocol.flush()
            continue
        if fault == "hang":
            time.sleep(3600)
        if fault == "crash":
            os._exit(9)
        result = handle(api, message) if isinstance(message, dict) else \\'''
    assert src.count(old) == 1
    worker.write_text(src.replace(old, new, 1), encoding="utf-8")
    plugin = env.repo / "frontend" / "devserver" / "rekordboxReviewPlugin.ts"
    ps = plugin.read_text(encoding="utf-8")
    old = "fallback, watchDirs: WORKER_CODE_DIRS })"
    assert ps.count(old) == 1
    plugin.write_text(ps.replace(old, "fallback, watchDirs: WORKER_CODE_DIRS, timeoutMs: Number(process.env.E2E_WORKER_TIMEOUT_MS) || 30_000 })", 1), encoding="utf-8")
    (env.work / "server.mjs").write_text(f'''
const {{ createServer }} = await import({json.dumps((env.repo / "frontend" / "node_modules" / "vite" / "dist" / "node" / "index.js").as_uri())})
const server = await createServer({{ configFile: {json.dumps(str(env.repo / "frontend" / "vite.config.ts"))}, root: {json.dumps(str(env.repo / "frontend"))},
  server: {{ port: {env.port}, strictPort: true }}, logLevel: 'info' }})
await server.listen()
console.log('E2E_READY')
process.stdin.setEncoding('utf8')
process.stdin.on('data', async (d) => {{
  if (d.includes('close')) {{ await server.close(); console.log('E2E_CLOSED'); process.exit(0) }}
}})
''', encoding="utf-8")


# ---- the test server ------------------------------------------------------------------------------------------------

class Server:
    def __init__(self, env: Env, name: str, timeout_ms: int | None = None):
        assert env.port not in FORBIDDEN_PORTS
        self.env, self.name = env, name
        e = {k: v for k, v in os.environ.items() if k != "PHA_PYTHON_WORKERS"}
        e.update({"APPDATA": str(env.appdata), "PHA_PYTHON_WORKERS": "on", "E2E_FAULT_FILE": str(env.fault)})
        if timeout_ms:
            e["E2E_WORKER_TIMEOUT_MS"] = str(timeout_ms)
        self.logfile = env.work / f"server_{name}.log"
        self.proc = subprocess.Popen(["node", str(env.work / "server.mjs")], cwd=env.repo / "frontend", env=e,
                                     stdin=subprocess.PIPE, stdout=open(self.logfile, "w", encoding="utf-8"), stderr=subprocess.STDOUT)
        self.spawns: set[int] = set()
        self._stop = False
        threading.Thread(target=self._sample_spawns, daemon=True).start()
        end = time.time() + 120
        while "E2E_READY" not in self.log():
            if time.time() > end or self.proc.poll() is not None:
                raise RuntimeError(f"server {name} did not start:\n{self.log()[-2000:]}")
            time.sleep(0.2)

    def log(self) -> str:
        return self.logfile.read_text(encoding="utf-8", errors="replace")

    def _sample_spawns(self):
        """Every review_api.py process started under this server = a request answered by plan B (spawn per request)."""
        while not self._stop:
            try:
                for p in psutil.Process(self.proc.pid).children(recursive=True):
                    try:
                        if any(c.endswith("review_api.py") for c in p.cmdline()) and p.parent() and not any(c.endswith("review_api.py") for c in p.parent().cmdline()):
                            self.spawns.add(p.pid)
                    except psutil.Error:
                        pass
            except psutil.Error:
                return
            time.sleep(0.02)

    def worker(self) -> tuple[int | None, int | None]:
        """(launcher pid, real interpreter pid) of the long-lived worker, or (None, None)."""
        try:
            for p in psutil.Process(self.proc.pid).children(recursive=True):
                try:
                    if any(c.endswith("review_worker.py") for c in p.cmdline()) and p.parent().pid == self.proc.pid:
                        # the real interpreter: the launcher's python child (never e.g. a console host)
                        kids = [k for k in p.children() if k.name().lower().startswith("python")]
                        if not (p.name().lower().startswith("python") and len(kids) <= 1):
                            raise RuntimeError(f"unexpected worker tree: {p.name()} -> {[k.name() for k in p.children()]}")
                        return p.pid, (kids[0].pid if kids else None)
                except psutil.Error:
                    pass
        except psutil.Error:
            pass
        return None, None

    def wait_worker(self, timeout=60) -> tuple[int, int]:
        end = time.time() + timeout
        while True:
            launcher, real = self.worker()
            if launcher and real:
                return launcher, real
            if time.time() > end:
                raise RuntimeError("worker never appeared")
            time.sleep(0.1)

    def call(self, method, route, query=None, body=None, timeout=900):
        url = f"http://localhost:{self.env.port}{BASE}/{route}" + (("?" + urllib.parse.urlencode(query)) if query else "")
        data = json.dumps(body).encode() if body is not None else None
        req = urllib.request.Request(url, data=data, method=method, headers={"Content-Type": "application/json"} if data else {})
        t = time.perf_counter()
        try:
            with urllib.request.urlopen(req, timeout=timeout) as r:
                status, raw = r.status, r.read()
        except urllib.error.HTTPError as e:
            status, raw = e.code, e.read()
        dt = time.perf_counter() - t
        try:
            body_out = json.loads(raw.decode("utf-8"))
        except ValueError:
            body_out = {"_unparseable": raw[:300].decode("utf-8", "replace")}
        return status, body_out, dt

    def all_python(self) -> list[int]:
        """Every python.exe anywhere on the machine that belongs to the COPY (its venv or its scripts)."""
        marker = str(self.env.work).lower()
        out = []
        for p in psutil.process_iter(["name", "exe", "cmdline"]):
            try:
                if (p.info["name"] or "").lower().startswith("python") and (marker in (p.info["exe"] or "").lower() or any(marker in (c or "").lower() for c in (p.info["cmdline"] or []))):
                    out.append(p.pid)
            except psutil.Error:
                pass
        return out

    def close(self, abrupt=False, wait_s=15) -> dict:
        self._stop = True
        before = self.all_python()
        t = time.time()
        if abrupt:
            psutil.Process(self.proc.pid).kill()  # TerminateProcess: no Node exit handler runs
        else:
            self.proc.stdin.write(b"close\n")
            self.proc.stdin.flush()
        self.proc.wait(60)
        while self.all_python() and time.time() - t < wait_s:
            time.sleep(0.1)
        left = self.all_python()
        return {"how": "abrupt kill" if abrupt else "normal close", "python_before": before, "python_left": left,
                "seconds_until_none": None if left else round(time.time() - t, 2)}


def strip(obj):
    if isinstance(obj, dict):
        return {k: strip(v) for k, v in obj.items() if k not in TIMESTAMP_KEYS}
    if isinstance(obj, list):
        return [strip(v) for v in obj]
    return obj


def run_api(env: Env, command: str, payload: dict) -> dict:
    """A change made from ANOTHER process: the copy's review_api.py CLI, as today's spawn path would run it."""
    e = {**os.environ, "APPDATA": str(env.appdata)}
    e.pop("PHA_PYTHON_WORKERS", None)
    r = subprocess.run([str(env.python), str(env.repo / "scripts" / "rekordbox_writers" / "review_api.py"), command],
                       input=json.dumps(payload), capture_output=True, text=True, encoding="utf-8", cwd=env.repo, env=e)
    return json.loads(r.stdout)


# ---- master.db (the COPY) writes ------------------------------------------------------------------------------------

def db_connect(env: Env):
    assert env.inside(env.db) and env.db.resolve() != (REAL_RB / "master.db").resolve()
    from pyrekordbox.db6.database import BLOB
    from pyrekordbox.utils import deobfuscate
    from sqlcipher3 import dbapi2 as sqlcipher
    conn = sqlcipher.connect(str(env.db), isolation_level=None)
    conn.execute(f"PRAGMA key='{deobfuscate(BLOB)}'")
    return conn


def pha_cue(conn, content_id: str):
    import re
    rows = conn.execute("SELECT ID, InMsec, Comment FROM djmdCue WHERE ContentID = ? ORDER BY InMsec", (content_id,)).fetchall()
    rows = [r for r in rows if r[2] and re.fullmatch(r"PHA [01]{3}", r[2])]  # rekordbox_sync.PHA_RE: what preview shows
    return rows[0] if rows else None


# ---- scenarios ------------------------------------------------------------------------------------------------------

def scenario_stale(env: Env, results: dict) -> Server:
    """1. Data changed by another process must show up in the NEXT request, answered by the worker."""
    nla = env.repo / "data" / "new_library_analysis"
    s = Server(env, "S1_stale")
    launcher, real = s.wait_worker()
    out = {"worker_tree": {"launcher": [launcher, psutil.Process(launcher).name()], "real": [real, psutil.Process(real).name()],
                           "launcher_children": [k.name() for k in psutil.Process(launcher).children()]}}
    st, rl, dt = s.call("GET", "review-list")
    assert st == 200 and rl["ok"], rl
    st, vl, _ = s.call("GET", "vocal-list", {"playlist": ""})
    assert st == 200 and vl["ok"]
    keys = {t["key"] for t in rl["tracks"]}
    out["warmup"] = {"review_list_tracks": len(keys), "review_list_s": round(dt, 1), "vocal_questions": len(vl["questions"])}

    def via_worker(fn):
        """Run one request and report whether it was answered by the worker (no review_api.py spawn meanwhile)."""
        before = set(s.spawns)
        r = fn()
        time.sleep(0.1)
        return r, len(s.spawns - before) == 0

    # a) a new vocal answer from another process
    q = next(q for q in vl["questions"] if q["answer"] is None)
    ans = run_api(env, "vocal-answer", {"contentId": q["contentId"], "quadrature": q["quadrature"], "respuesta": "si"})
    (st, vl2, _), by_worker = via_worker(lambda: s.call("GET", "vocal-list", {"playlist": ""}))
    got = next(x for x in vl2["questions"] if x["id"] == q["id"])
    out["vocal_answer_other_process"] = {"question": q["id"], "cli_ok": ans.get("ok"), "next_request_answer": got["answer"],
                                         "reflected": got["answer"] == "si", "served_by_worker": by_worker}

    # b) a new review decision from another process
    tr = next(t for t in rl["tracks"] if t["inRekordbox"] and (t["decision"] is None or t["decision"].get("status") in (None, "pending")))
    dec = run_api(env, "decision", {"action": "save", "key": tr["key"], "decision": {"status": "approved", "phase_offset_beats": 1}})
    (st, rl2, _), by_worker = via_worker(lambda: s.call("GET", "review-list"))
    got = next(t for t in rl2["tracks"] if t["key"] == tr["key"])
    out["decision_other_process"] = {"key": tr["key"], "cli_ok": dec.get("ok"), "next_request_decision": got["decision"],
                                     "reflected": bool(got["decision"]) and got["decision"].get("status") == "approved", "served_by_worker": by_worker}

    # c) a forgotten track (only possible for one that is NOT in Rekordbox)
    gone = next((t for t in rl2["tracks"] if not t["inRekordbox"]), None)
    if gone:
        fg = run_api(env, "forget-track", {"key": gone["key"]})
        (st, rl3, _), by_worker = via_worker(lambda: s.call("GET", "review-list"))
        out["forgotten_other_process"] = {"key": gone["key"], "cli_ok": fg.get("ok"), "cli_error": fg.get("error"),
                                          "still_listed": any(t["key"] == gone["key"] for t in rl3["tracks"]), "served_by_worker": by_worker}
        out["forgotten_other_process"]["reflected"] = not out["forgotten_other_process"]["still_listed"]
    else:
        out["forgotten_other_process"] = {"skipped": "no track outside Rekordbox in the copy"}
        rl3 = rl2

    # d) an analysis leaves and then (new) appears in the analysis folder, with the worker's data already in memory.
    #    Use a folder that really is a review-list track (its folder name is the plan's trackId).
    folders = {p.name for p in nla.iterdir() if p.is_dir()}
    listed = next(t for t in rl3["tracks"] if t["trackId"] in folders and t["inRekordbox"])
    held_name = listed["trackId"]
    env.held.mkdir(exist_ok=True)
    shutil.move(str(nla / held_name), str(env.held / held_name))
    (st, rl_gone, _), by_worker_gone = via_worker(lambda: s.call("GET", "review-list"))
    shutil.move(str(env.held / held_name), str(nla / held_name))
    (st, rl4, _), by_worker = via_worker(lambda: s.call("GET", "review-list"))
    new_keys = {t["key"] for t in rl4["tracks"]} - {t["key"] for t in rl_gone["tracks"]}
    out["new_analysis"] = {"folder": held_name, "key": listed["key"], "tracks_with_it": len(rl3["tracks"]),
                           "tracks_after_removing_folder": len(rl_gone["tracks"]), "removal_reflected": listed["key"] not in {t["key"] for t in rl_gone["tracks"]},
                           "removal_served_by_worker": by_worker_gone, "tracks_after_it_appears": len(rl4["tracks"]),
                           "new_keys": sorted(new_keys), "reflected": new_keys == {listed["key"]}, "served_by_worker": by_worker}

    # e) + f) master.db (copy) changes: checkpointed, then WAL-only
    cand = [t for t in rl4["tracks"] if t["inRekordbox"] and t["contentId"]]
    conn = db_connect(env)
    out["journal_mode"] = conn.execute("PRAGMA journal_mode").fetchone()[0]
    target = next(((t, c) for t in cand for c in [pha_cue(conn, str(t["contentId"]))] if c), None)
    assert target, "no PHA cue found in the copy"
    tr, (cue_id, ms0, comment) = target

    def preview_ms():
        st, pv, _ = s.call("POST", "preview", body={"key": tr["key"]})
        return sorted(c["ms"] for c in pv.get("currentInRekordbox", []) if c.get("comment") == comment)

    base_ms = preview_ms()
    conn.execute("UPDATE djmdCue SET InMsec = InMsec + 7 WHERE ID = ?", (cue_id,))
    conn.close()  # last connection closed -> checkpointed into master.db
    wal_after_close = (env.db.parent / "master.db-wal").exists()
    (after_ms), by_worker = via_worker(preview_ms)
    out["master_db_change_checkpointed"] = {"key": tr["key"], "cue": comment, "before": base_ms, "after": after_ms, "wal_file_left": wal_after_close,
                                            "reflected": after_ms == sorted(m + 7 if m == ms0 else m for m in base_ms), "served_by_worker": by_worker}

    main_sha = sha256(env.db)
    conn = db_connect(env)
    conn.execute("PRAGMA wal_autocheckpoint = 0")
    conn.execute("UPDATE djmdCue SET InMsec = InMsec + 5 WHERE ID = ?", (cue_id,))  # committed (autocommit), stays in -wal
    wal = env.db.parent / "master.db-wal"
    only_in_wal = sha256(env.db) == main_sha and wal.exists() and wal.stat().st_size > 0
    (wal_ms), by_worker = via_worker(preview_ms)
    out["master_db_change_wal_only"] = {"only_in_wal_at_request_time": only_in_wal, "wal_bytes": wal.stat().st_size if wal.exists() else 0,
                                        "after": wal_ms, "reflected": wal_ms == sorted(m + 12 if m == ms0 else m for m in base_ms), "served_by_worker": by_worker}
    conn.execute("UPDATE djmdCue SET InMsec = ? WHERE ID = ?", (ms0, cue_id))  # restore the copy
    conn.close()

    # g) a write through the app's own spawn path (POST vocal-answer) -> the list updates at once
    q2 = next(x for x in vl2["questions"] if x["answer"] is None and x["id"] != q["id"])
    before = set(s.spawns)
    st_w, w, _ = s.call("POST", "vocal-answer", body={"contentId": q2["contentId"], "quadrature": q2["quadrature"], "respuesta": "no"})
    write_spawned = len(s.spawns - before) >= 1
    (st, vl3, _), by_worker = via_worker(lambda: s.call("GET", "vocal-list", {"playlist": ""}))
    got = next(x for x in vl3["questions"] if x["id"] == q2["id"])
    out["write_via_app_then_list"] = {"question": q2["id"], "write_status": st_w, "write_ok": w.get("ok"), "write_went_by_spawn": write_spawned,
                                      "next_request_answer": got["answer"], "reflected": got["answer"] == "no", "served_by_worker": by_worker}
    results["1_stale_data"] = out
    return s


def scenario_closed_db_memory(s: Server, results: dict) -> dict:
    """3 + 5: after every request of a long varied session the worker holds no master.db file; memory over time."""
    st, rl, _ = s.call("GET", "review-list")
    keys = [t["key"] for t in rl["tracks"]]
    st, vl, _ = s.call("GET", "vocal-list", {"playlist": ""})
    qs = vl["questions"][:: max(1, len(vl["questions"]) // 30)][:30]
    plan = []
    for i, k in enumerate(keys):
        plan += [("POST", "preview", None, {"key": k}), ("GET", "delete-preview", {"key": k}, None), ("GET", "waveform-3band", {"key": k}, None)]
        if i % 20 == 0:
            plan += [("GET", "status", None, None), ("GET", "library-list", None, None), ("GET", "vocal-policy", None, None), ("GET", "health", None, None)]
        if i % 60 == 0:
            plan += [("GET", "review-list", None, None), ("GET", "unanalyzed-tracks", None, None), ("GET", "vocal-list", {"playlist": ""}, None)]
    plan += [("GET", "vocal-siblings", {"contentId": q["contentId"], "quadrature": q["quadrature"]}, None) for q in qs]
    names = ("master.db", "master.db-wal", "master.db-shm")
    launcher, real = s.worker()
    held, mem, statuses, refs = [], [], {}, {}
    for n, (method, route, query, body) in enumerate(plan, 1):
        stc, b, _ = s.call(method, route, query, body)
        statuses[stc] = statuses.get(stc, 0) + 1
        if route in ("preview", "delete-preview", "status", "library-list") and (query or body):
            refs[(route, (query or body)["key"])] = strip(b)
        for pid in (launcher, real):
            try:
                f = [o.path for o in psutil.Process(pid).open_files() if Path(o.path).name.lower() in names]
                if f:
                    held.append({"after_request": n, "route": route, "pid": pid, "files": f})
            except psutil.Error:
                pass
        if n % 25 == 0 or n == len(plan):
            mem.append((n, round(psutil.Process(real).memory_info().rss / 2**20)))
    idle_held = []
    for _ in range(20):  # idle: 10 s
        for pid in (launcher, real):
            f = [o.path for o in psutil.Process(pid).open_files() if Path(o.path).name.lower() in names]
            if f:
                idle_held.append(f)
        time.sleep(0.5)
    same_worker = s.worker() == (launcher, real)
    results["3_closed_db"] = {"requests": len(plan), "http_statuses": statuses, "requests_with_db_file_open_afterwards": len(held),
                              "examples": held[:5], "idle_checks": 20, "idle_checks_with_db_file_open": len(idle_held),
                              "same_worker_throughout": same_worker}
    rss = [m for _, m in mem]
    results["5_memory"] = {"samples_every_25_requests_MB": mem, "min_MB": min(rss), "max_MB": max(rss), "last_MB": rss[-1]}
    return refs


def scenario_concurrency(s: Server, refs: dict, results: dict) -> None:
    """4. Small requests never wait behind a long one, and every answer is right."""
    small_refs = list(refs)[:20]

    def job(ref):
        route, key = ref
        return ("POST", "preview", None, {"key": key}, ref) if route == "preview" else ("GET", route, {"key": key}, None, ref)

    def burst(jobs):
        t0 = time.perf_counter()

        def go(j):
            method, route, query, body, ref = j
            st, b, dt = s.call(method, route, query, body)
            return ref, st, b, dt, time.perf_counter() - t0
        with ThreadPoolExecutor(max_workers=len(jobs)) as ex:
            return list(ex.map(go, jobs))

    def wrong(done):
        return [str(ref) for ref, st, b, *_ in done
                if st != 200 or not b.get("ok") or (isinstance(ref, tuple) and ref in refs and strip(b) != refs[ref])]

    def small_times(done):
        ts = [dt for ref, _, _, dt, _ in done if ref != "review-list"]
        return {"n": len(ts), "median_s": round(statistics.median(ts), 2), "max_s": round(max(ts), 2)}

    rl_job = ("GET", "review-list", None, None, "review-list")
    out = {}
    # a) while the worker is busy with a review-list, small requests one after another
    box = {}
    th = threading.Thread(target=lambda: box.update(r=s.call("GET", "review-list")))
    t0 = time.perf_counter()
    th.start()
    time.sleep(0.5)
    seq = []
    for ref in small_refs[:6]:
        m, route, q, b, _ = job(ref)
        st, body, dt = s.call(m, route, q, b)
        seq.append({"request": f"{ref[0]} {ref[1]}", "seconds": round(dt, 2), "review_list_still_running": th.is_alive(),
                    "right_answer": st == 200 and strip(body) == refs[ref]})
    th.join()
    out["a_small_one_by_one_during_review_list"] = {"review_list_seconds": round(time.perf_counter() - t0, 1), "small": seq,
                                                     "review_list_ok": box["r"][0] == 200 and box["r"][1].get("ok")}
    # b) 20 small at once, alone  vs  c) the same 20 small + a review-list at once
    alone = burst([job(r) for r in small_refs])
    mixed = burst([rl_job] + [job(r) for r in small_refs])
    out["b_20_small_at_once_alone"] = {**small_times(alone), "wrong_or_failed": wrong(alone)}
    out["c_same_20_small_plus_review_list"] = {**small_times(mixed), "review_list_s": round(next(dt for ref, _, _, dt, _ in mixed if ref == "review-list"), 1),
                                               "wrong_or_failed": wrong(mixed)}
    # d) heavy: 2 review-lists + 50 small at once (every python start competes for the CPU)
    heavy_jobs = [rl_job, rl_job] + [job(r) for r in list(refs)[:40]] + [("GET", "status", None, None, "status")] * 5 + [("GET", "vocal-policy", None, None, "vocal-policy")] * 5
    heavy = burst(heavy_jobs)
    out["d_2_review_lists_plus_50_small"] = {**small_times(heavy), "review_lists_s": [round(dt, 1) for ref, _, _, dt, _ in heavy if ref == "review-list"],
                                             "wrong_or_failed": wrong(heavy), "compared_with_sequential_answers": sum(1 for ref, *_ in heavy if ref in refs)}
    results["4_concurrency"] = out


def scenario_faults(env: Env, results: dict) -> list:
    """2. Faults end to end. Each on a fresh server (3 failures within 5 minutes would switch plan B on for good)."""
    out, closes = {}, []

    def restart_then_close(s, abrupt):
        """After a failure the next request starts a fresh worker: let it come up, so closing has a tree to clean."""
        s.call("GET", "status")
        s.wait_worker()
        time.sleep(1.5)
        return s.close(abrupt=abrupt)

    def screen(st, b, dt, ref):
        return {"http_status": st, "ok": b.get("ok"), "error": b.get("error"), "message": b.get("message"),
                "same_as_normal_answer": strip(b) == strip(ref) if ref is not None else None, "seconds": round(dt, 1)}

    # a) the worker is killed in the middle of a review-list
    s = Server(env, "S2_kill")
    s.wait_worker()
    st, ref, dt_normal = s.call("GET", "review-list")
    launcher, real = s.worker()
    box = {}
    th = threading.Thread(target=lambda: box.update(r=s.call("GET", "review-list")))
    th.start()
    time.sleep(1.5)
    victim = psutil.Process(real)
    killed = {"pid": real, "name": victim.name(), "MB": round(victim.memory_info().rss / 2**20)}
    victim.kill()
    th.join()
    st, b, dt = box["r"]
    out["killed_mid_request"] = {**screen(st, b, dt, ref), "normal_seconds": round(dt_normal, 1), "killed": killed,
                                 "console": [l for l in s.log().splitlines() if "[python-worker]" in l][-3:]}
    closes.append(restart_then_close(s, abrupt=True))

    # b) hang (timeout shortened to 4 s for the test only)
    s = Server(env, "S3_hang", timeout_ms=4000)
    s.wait_worker()
    st, rl, _ = s.call("GET", "review-list")
    key = rl["tracks"][0]["key"]
    st, ref, dt_normal = s.call("POST", "preview", body={"key": key})
    env.fault.write_text("hang", encoding="utf-8")
    st, b, dt = s.call("POST", "preview", body={"key": key})
    env.fault.unlink()
    out["hang"] = {**screen(st, b, dt, ref), "normal_seconds": round(dt_normal, 2), "timeout_s": 4,
                   "console": [l for l in s.log().splitlines() if "[python-worker]" in l][-3:]}
    closes.append(restart_then_close(s, abrupt=False))

    # c) garbage on the protocol stream
    s = Server(env, "S4_garbage")
    s.wait_worker()
    st, ref, dt_normal = s.call("GET", "library-list")
    env.fault.write_text("garbage", encoding="utf-8")
    st, b, dt = s.call("GET", "library-list")
    env.fault.unlink()
    out["garbage"] = {**screen(st, b, dt, ref), "normal_seconds": round(dt_normal, 2),
                      "console": [l for l in s.log().splitlines() if "[python-worker]" in l][-3:]}
    closes.append(restart_then_close(s, abrupt=True))

    # d) three crashes in a row -> today's mode for the rest of the session + console warning
    s = Server(env, "S5_crashes")
    s.wait_worker()
    st, ref, _ = s.call("GET", "vocal-policy")
    env.fault.write_text("crash", encoding="utf-8")
    answers = []
    for i in range(3):
        s.wait_worker()
        time.sleep(1.0)  # let it finish starting (ready line)
        st, b, dt = s.call("GET", "vocal-policy")
        answers.append(screen(st, b, dt, ref))
        end = time.time() + 10
        while s.worker()[0] and time.time() < end:  # the crashed tree is gone
            time.sleep(0.1)
        if i < 2:
            s.call("GET", "vocal-policy")  # starts the next worker (answered by plan B meanwhile)
    env.fault.unlink()
    after = []
    for _ in range(5):
        st, b, dt = s.call("GET", "vocal-policy")
        after.append(screen(st, b, dt, ref))
    time.sleep(3)
    out["three_crashes"] = {"crash_answers": answers, "answers_after": after, "worker_after": s.worker(),
                            "console": [l for l in s.log().splitlines() if "[python-worker]" in l][-6:]}
    closes.append(s.close())
    results["2_faults"] = out
    return closes


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--work", type=Path, default=Path(tempfile.gettempdir()) / "pha_e2e_python_worker")
    ap.add_argument("--port", type=int, default=5195)
    ap.add_argument("--skip-copy", action="store_true", help="reuse an existing copy in --work")
    args = ap.parse_args()
    env = Env(args.work, args.port)
    results: dict = {}
    real_sha_before = sha256(REAL_RB / "master.db")
    if not args.skip_copy:
        log("copying the project and Rekordbox into", env.work)
        results["0_copy"] = build_copy(env)
    log("scenario 1: stale data")
    s = scenario_stale(env, results)
    log("scenarios 3 + 5: closed master.db, memory")
    refs = scenario_closed_db_memory(s, results)
    log("scenario 4: concurrency")
    scenario_concurrency(s, refs, results)
    closes = [s.close()]
    log("scenario 2: faults")
    closes += scenario_faults(env, results)
    results["5_orphans"] = closes
    results["real_master_db_unchanged"] = sha256(REAL_RB / "master.db") == real_sha_before
    (env.work / "results.json").write_text(json.dumps(results, indent=1, ensure_ascii=False, default=str), encoding="utf-8")
    log(json.dumps(results, indent=1, ensure_ascii=False, default=str))
    return 0


if __name__ == "__main__":
    sys.exit(main())
