"""Ad-hoc read-only ANLZ tag audit for the Mix Trainer real-waveform investigation.
Reads only; does not write or modify any ANLZ file."""
import os
from pathlib import Path

from pyrekordbox.anlz import AnlzFile

BASE = Path(os.environ["APPDATA"]) / "Pioneer" / "rekordbox" / "share"

TRACKS = {
    "running_in_circles": ("918/6af82-c292-4643-9ec0-c56c2b15283f", 360.0),
    "escape_velocity": ("765/20df4-afd1-45ea-8fe0-e06116ec15e2", 340.0),
    "closure": ("1a0/7b62d-cf4f-4e60-a15f-bf324f5c3493", 380.0),
    "coaster": ("0a4/c32ab-6287-48a7-939d-578c8e84450f", 350.0),
}

for name, (sub, approx_duration) in TRACKS.items():
    d = BASE / "PIONEER" / "USBANLZ" / sub
    print(f"=== {name} ===")
    ext_file = AnlzFile.parse_file(str(d / "ANLZ0000.EXT"))
    dat_file = AnlzFile.parse_file(str(d / "ANLZ0000.DAT"))

    pwv3 = ext_file.get_tag("PWV3")
    pwv4 = ext_file.get_tag("PWV4")
    pwv5 = ext_file.get_tag("PWV5")
    pwav = dat_file.get_tag("PWAV")
    pwv2 = dat_file.get_tag("PWV2")

    heights3 = pwv3.get()
    heights4, color4, blues4 = pwv4.get()
    heights5, colors5 = pwv5.get()
    prev_h, prev_w = pwav.get()
    tiny_h, tiny_w = pwv2.get()

    print(f"  PWV3 (detail, mono height):  n={len(heights3[0]) if isinstance(heights3, tuple) else len(heights3)}")
    print(f"  PWV4 (color preview):        n={len(heights4)}  -> ~{len(heights4)/approx_duration:.3f} samples/sec")
    print(f"  PWV5 (color detail):         n={len(heights5)}  -> ~{len(heights5)/approx_duration:.3f} samples/sec")
    print(f"  PWAV (tiny preview):         n={len(prev_h)}")
    print(f"  PWV2 (tiny preview alt):     n={len(tiny_h)}")
    print(f"  PWV5 sample colors[0:5]:     {colors5[:5].tolist()}")
    print(f"  PWV5 sample heights[0:5]:    {heights5[:5].tolist()}")
