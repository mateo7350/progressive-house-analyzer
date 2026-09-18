"""Read-only, non-destructive byte-level audit of PWV6/PWV7/PWVC in the real
.2EX ANLZ files for Running In Circles and Escape Velocity. No assumption
about bit-level meaning is made here - only sizes/counts/headers, which are
already unambiguously defined by pyrekordbox's own (undisputed, struct-only)
PWV6/PWV7/PWVC Construct definitions in anlz/structs.py."""
import os
from pathlib import Path

from pyrekordbox.anlz import AnlzFile

BASE = Path(os.environ["APPDATA"]) / "Pioneer" / "rekordbox" / "share"

TRACKS = {
    "running_in_circles": ("918/6af82-c292-4643-9ec0-c56c2b15283f", 480.0),
    "escape_velocity": ("765/20df4-afd1-45ea-8fe0-e06116ec15e2", 400.0),
}

for name, (sub, duration) in TRACKS.items():
    d = BASE / "PIONEER" / "USBANLZ" / sub
    p2ex = d / "ANLZ0000.2EX"
    print(f"=== {name} (duration={duration}s) ===")
    print(f"  file size: {p2ex.stat().st_size} bytes")
    f = AnlzFile.parse_file(str(p2ex))
    for tag in f.tags:
        c = tag.content
        keys = [k for k in c.keys() if not k.startswith("_")]
        print(f"  --- {tag.type} ---")
        for k in keys:
            v = c[k]
            if k == "entries":
                if isinstance(v, (bytes, bytearray)):
                    print(f"    entries: bytes, len={len(v)}")
                else:
                    print(f"    entries: array, len={len(v)}, sample[0:8]={list(v[:8])}")
            else:
                print(f"    {k}: {v}")
        # derived, purely arithmetic, no semantic assumption
        if "len_entries" in keys:
            n = c["len_entries"]
            print(f"    -> n_entries={n}, n/duration={n/duration:.4f} entries/sec, duration/n={duration/n*1000:.4f} ms/entry" if n else "    -> n_entries=0")
        if "entries" in keys and isinstance(c["entries"], (bytes, bytearray)) and "len_entries" in keys and c["len_entries"]:
            total_bytes = len(c["entries"])
            per_entry = total_bytes / c["len_entries"]
            print(f"    -> bytes_total={total_bytes}, bytes_per_entry(actual)={per_entry}")
