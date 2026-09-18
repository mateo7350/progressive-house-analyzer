# Rekordbox Desktop waveform source decisions

These choices apply to the compact production waveform and are independent of
the analyzer's scientific metrics.

| Display mode | Production source/render | Status |
| --- | --- | --- |
| BLUE | PWV4-derived blue reconstruction validated against Rekordbox Desktop | Adopted |
| RGB | PWV4 RGB preview renderer | Adopted |
| 3BAND | PWV6 preview renderer while source/composition research continues | Under investigation |

The production BLUE renderer does not use PWAV or PWV3. It uses the published
PWV4 reconstruction retained in `scripts/render_rekordbox_candidates.py`:

- back height: `max(d2, d3, d4)`;
- front height: `d5`;
- back color in the original 0–127 space:
  `(95-d2, 95-0.5*d2, 95-0.25*d2)`;
- front color: back color plus `32` per channel;
- channels are clipped to `0–127`, mapped to `0–255`, and rounded;
- front is drawn over back from a lower baseline in a 128-pixel natural raster.

PWAV and PWV3 remain preserved in the extracted reference asset as known ANLZ
preview/detail formats for research. They are not selected by production BLUE.
