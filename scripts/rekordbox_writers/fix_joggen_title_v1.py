"""ONE-OFF (2026-10-07): corrects the title/artist of the single real track already sent to Rekordbox before the
WAV-tag title fix existed (Agustin Buttini - Joggen, ContentID 173541066) - both in Rekordbox (DjmdContent.Title/
ArtistID) and in the Registry (metadata.title). Dry-run by default, prints the exact before/after; --apply does the
real write, with the same safety protocol as send_to_rekordbox_v1.py (Rekordbox+Agent closed, hash-verified backup
of master.db + masterPlaylists6.xml, one commit, pre/post-commit readback, PRAGMA integrity_check).

Never generalized into a batch/automatic tool on purpose - this is a single, explicitly-approved correction for
one real track, not a new feature.
"""
from __future__ import annotations

import argparse
import json
import shutil
import sys
from datetime import datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "scripts" / "rekordbox_writers"))

import rekordbox_sync as sync  # noqa: E402
import wav_info_tags as wit  # noqa: E402
from src.track_registry import DEFAULT_REGISTRY_PATH, TrackRegistry  # noqa: E402

REGISTRY_TRACK_ID = "0dd3ba26-0226-476b-959e-e76742c1a5bd"
CONTENT_ID = "173541066"
OUT_ROOT = ROOT / "output" / "fix_joggen_title_v1"


class FixError(RuntimeError):
    pass


def plan(registry: TrackRegistry, session, tables) -> dict:
    entry = registry.get_track(REGISTRY_TRACK_ID)
    if entry is None:
        raise FixError(f"{REGISTRY_TRACK_ID} no existe en el Registro")
    content = session.query(tables.DjmdContent).filter_by(ID=CONTENT_ID).one_or_none()
    if content is None:
        raise FixError(f"ContentID {CONTENT_ID} no existe en Rekordbox")
    tags = wit.read_wav_info_tags(entry.path.current_audio_path)
    new_title = tags.get("INAM") or entry.metadata.title
    new_artist = tags.get("IART") or entry.metadata.artist
    current_artist = None
    if content.ArtistID:
        a = session.query(tables.DjmdArtist).filter_by(ID=content.ArtistID).one_or_none()
        current_artist = a.Name if a else None
    return {
        "rekordbox": {
            "content_id": CONTENT_ID,
            "title": {"before": content.Title, "after": new_title},
            "artist": {"before": current_artist, "after": new_artist},
        },
        "registry": {
            "registry_track_id": REGISTRY_TRACK_ID,
            "metadata_title": {"before": entry.metadata.title, "after": new_title},
        },
        "source": {"wav_path": entry.path.current_audio_path, "wav_tags_read": tags},
    }


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--apply", action="store_true")
    parser.add_argument("--db-path", type=Path, default=None)
    parser.add_argument("--registry-path", type=Path, default=DEFAULT_REGISTRY_PATH)
    args = parser.parse_args(argv)
    sys.stdout.reconfigure(encoding="utf-8")
    db_path = sync.db_path_or_default(args.db_path)

    registry = TrackRegistry.load(args.registry_path)
    Rekordbox6Database, tables, rekordbox_pid = sync._db_modules()
    db = Rekordbox6Database(path=db_path, db_dir=db_path.parent)
    try:
        the_plan = plan(registry, db.session, tables)
    finally:
        sync._release_db(db)

    if not args.apply:
        print(json.dumps({"mode": "dry-run", **the_plan}, ensure_ascii=False, indent=2))
        return 0

    if rekordbox_pid():
        raise FixError("BLOCKED_REKORDBOX_OPEN: cerrá Rekordbox (y su Agent) primero - nada se escribió")

    stamp = datetime.now().strftime("%Y%m%d_%H%M%S")
    sha_before = sync.sha256(db_path)
    backup = db_path.with_name(f"master.db.pha_fix_joggen_{stamp}.bak")
    shutil.copy2(db_path, backup)
    if sync.sha256(backup) != sha_before:
        raise FixError("BACKUP_HASH_MISMATCH - nada se escribió")
    xml = db_path.with_name("masterPlaylists6.xml")
    xml_backup = None
    if xml.is_file():
        xml_sha = sync.sha256(xml)
        xml_backup = xml.with_name(f"masterPlaylists6.xml.pha_fix_joggen_{stamp}.bak")
        shutil.copy2(xml, xml_backup)
        if sync.sha256(xml_backup) != xml_sha:
            raise FixError("XML_BACKUP_HASH_MISMATCH - nada se escribió")

    new_title = the_plan["rekordbox"]["title"]["after"]
    new_artist = the_plan["rekordbox"]["artist"]["after"]
    db = Rekordbox6Database(path=db_path, db_dir=db_path.parent)
    try:
        content = db.session.query(tables.DjmdContent).filter_by(ID=CONTENT_ID).one()
        content.Title = new_title
        if new_artist:
            artist_row = db.get_artist(Name=new_artist).one_or_none()
            if artist_row is None:
                artist_row = db.add_artist(name=new_artist)
            content.ArtistID = artist_row.ID
        db.session.flush()
        if rekordbox_pid():
            raise FixError("BLOCKED_REKORDBOX_OPEN_BEFORE_COMMIT - se revierte")
        db.commit()
    except BaseException:
        db.rollback()
        raise
    finally:
        sync._release_db(db)

    db = Rekordbox6Database(path=db_path, db_dir=db_path.parent)
    try:
        c = db.session.query(tables.DjmdContent).filter_by(ID=CONTENT_ID).one()
        a = db.session.query(tables.DjmdArtist).filter_by(ID=c.ArtistID).one_or_none() if c.ArtistID else None
        sql = __import__("sqlalchemy").text
        integrity = db.session.execute(sql("PRAGMA integrity_check")).scalar()
        readback_ok = c.Title == new_title and (a.Name if a else None) == new_artist
    finally:
        sync._release_db(db)

    sha_after = sync.sha256(db_path)
    passed = readback_ok and integrity == "ok" and sha_after != sha_before

    out_dir = OUT_ROOT / stamp
    out_dir.mkdir(parents=True, exist_ok=True)
    report = {"mode": "apply", **the_plan, "backup": str(backup), "xml_backup": str(xml_backup) if xml_backup else None,
              "db_sha256_before": sha_before, "db_sha256_after": sha_after, "integrity": integrity, "passed": passed}
    (out_dir / "report.json").write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")
    restore = [f'Copy-Item -LiteralPath "{backup}" -Destination "{db_path}" -Force']
    if xml_backup:
        restore.append(f'Copy-Item -LiteralPath "{xml_backup}" -Destination "{xml}" -Force')
    (out_dir / "RESTORE.txt").write_text("Close Rekordbox first, then in PowerShell:\n" + "\n".join(restore) + "\n", encoding="utf-8")

    if not passed:
        print(json.dumps(report, ensure_ascii=False, indent=2))
        return 1

    registry.set_metadata_title(REGISTRY_TRACK_ID, new_title)
    print(json.dumps(report, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    sys.exit(main())
