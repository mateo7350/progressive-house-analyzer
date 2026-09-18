"""Read-only DB6 playlist resolver for RHYTHMIC_ENERGY V1 explicit-path runs."""
from __future__ import annotations

import argparse
import hashlib
import json
import os
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from src.rekordbox_db6_readonly import RekordboxDb6ReadOnly, default_master_db


DEFAULT_PLAYLIST = "PHA - Rating Validation"


def sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for block in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(block)
    return digest.hexdigest()


def rekordbox_is_open() -> bool:
    if os.name != "nt":
        return False
    result = subprocess.run(["tasklist", "/FI", "IMAGENAME eq rekordbox.exe", "/FO", "CSV", "/NH"],
                            capture_output=True, text=True, check=False)
    return "rekordbox.exe" in result.stdout.lower()


def main() -> None:
    parser = argparse.ArgumentParser(description="Export one Rekordbox playlist as explicit paths; read-only DB6.")
    parser.add_argument("--playlist", default=DEFAULT_PLAYLIST)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--master-db", type=Path, default=default_master_db())
    args = parser.parse_args()
    db_path = args.master_db.resolve()
    if rekordbox_is_open():
        raise RuntimeError("BLOCKED_REKORDBOX_OPEN")
    before_sha = sha256_file(db_path)
    with RekordboxDb6ReadOnly(db_path) as reader:
        result = reader.resolve_named_playlist(args.playlist)
    after_sha = sha256_file(db_path)
    if before_sha != after_sha:
        raise RuntimeError("DB_SHA_CHANGED_DURING_READ_ONLY_OPERATION")
    entries = result.get("entries", [])
    path_counts: dict[str, int] = {}
    for entry in entries:
        if entry.get("status") == "ENTRY_OK":
            path_counts[entry["folder_path"]] = path_counts.get(entry["folder_path"], 0) + 1
    duplicate_paths = sorted(path for path, count in path_counts.items() if count > 1)
    missing = [entry for entry in entries if entry.get("status") != "ENTRY_OK" or not entry.get("path_exists")]
    valid_entries = [entry for entry in entries if entry.get("status") == "ENTRY_OK" and entry.get("path_exists")]
    payload = {"schema_version": "rekordbox_playlist_paths_v1", "read_only": True,
               "database": str(db_path), "database_sha256_before": before_sha,
               "database_sha256_after": after_sha, **result,
               "entries_total": len(entries), "valid_entries": len(valid_entries),
               "missing_or_anomalous_entries": missing, "duplicate_folder_paths": duplicate_paths,
               "entries": valid_entries}
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(json.dumps(payload, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    if result.get("status") != "PLAYLIST_OK" or missing:
        raise RuntimeError("PLAYLIST_RESOLUTION_INCOMPLETE")
    print(json.dumps(payload, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
