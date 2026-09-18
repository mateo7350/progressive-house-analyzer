# Energy model separation

The analyzer now exposes three deliberately different outputs.

## Energy V2 (legacy comparator)

Energy V2 is preserved unchanged. Tempo arousal, pulse clarity, and rhythmic
regularity are global scalars repeated at every frame. The other inputs vary over
time, but are min-max normalized against the current track.

## Local energy curve

`local_energy_curve` means "energy of this moment relative to this track".
It uses only frame-level curves and deliberately excludes global tempo, global pulse
clarity, and global rhythmic regularity:

```text
0.24 * local_normalize(intensity)
+ 0.20 * local_normalize(bass_presence)
+ 0.18 * local_normalize(percussive_activity)
+ 0.16 * local_normalize(drive)
+ 0.10 * local_normalize(spectral_flux)
+ 0.06 * local_normalize(spectral_entropy)
+ 0.06 * local_normalize(density_proxy)
```

This is a within-track relative curve. Its numeric level must not be compared as an
absolute energy scale between tracks.

## Track energy score

`track_energy_score` is an experimental global summary. Unlike local energy, it does
not min-max normalize measurements against the current song. It combines fixed
transformations and level-independent ratios:

```text
0.25 * absolute_intensity
+ 0.15 * tempo_context
+ 0.15 * transient_activity
+ 0.10 * relative_spectral_flux
+ 0.10 * mean_spectral_entropy
+ 0.10 * bass_ratio
+ 0.08 * absolute_percussive_level
+ 0.04 * pulse_clarity
+ 0.03 * rhythmic_regularity
```

Absolute intensity maps the 75th-percentile RMS from -60 to -8 dBFS. Absolute
percussive level maps its 75th-percentile RMS from -70 to -8 dBFS. Transient and
relative-flux terms use fixed saturating transforms. Bass uses its share of total
STFT magnitude with a fixed reference ratio.

These references and weights are heuristic and not calibrated from a multi-track
corpus. The architecture avoids forced 0-1 coverage per song, but the resulting
score is not yet a scientifically absolute or validated cross-track scale.

## Normalization audit

Current `normalize_feature` performs min-max normalization using the minimum and
maximum of the supplied track. It is used directly or indirectly by:

- intensity (RMS)
- bass presence
- percussive activity
- spectral activity and brightness
- density proxy and drive (each input is normalized first)
- baseline Energy V1
- Energy V2 local inputs: flux, entropy, centroid, intensity, bass, percussion, drive
- local energy curve (all seven inputs)

This normalization is appropriate for seeing internal contrast. It destroys
cross-track magnitude information because a quiet track and a loud track can both
span 0-1. Future cross-track calibration should therefore operate on raw or
fixed-reference measurements, as `track_energy_score` begins to do, and must remain
separate from visualization-oriented local normalization.
