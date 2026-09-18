# Track Energy V3 experimental

Track Energy V3 is the cross-track version of the project's fixed Track Energy model. It exists because validation showed that the legacy score confused absolute mastering level with DJ energy.

## Difference from the legacy score

The legacy Track Energy Score analyzes the original decoded signal. Its `absolute_intensity` and `absolute_percussive_level` components are therefore sensitive to file level and mastering.

V3 performs one additional preprocessing step:

1. Measure integrated loudness using ITU-R BS.1770.
2. Apply a single gain in memory toward -14 LUFS.
3. Prevent sample-peak clipping by capping gain when necessary.
4. Run the exact legacy components, transformations, and weights on the normalized copy.

No normalized audio file is written and the caller's array is not modified.

The -14 LUFS target is a common analysis reference, not a definition of musical energy. With a purely linear gain and no peak cap, choosing another common target would shift all tracks consistently; the purpose is to remove between-master level differences.

## Formula and weights

V3 deliberately retains the current Track Energy weights unchanged. They remain literature-informed heuristic weights, not statistically fitted coefficients. The five validation tracks were used only to diagnose behavior, not to optimize parameters.

The legacy score remains available and is not silently replaced:

- `track_energy_score`: original-level analysis, sensitive to mastering.
- `track_energy_v3`: loudness-matched analysis intended to reduce that sensitivity.

## Five-track experiment

Matching the five validation tracks to -14 LUFS improved descriptive agreement with the independent human order: Destruction was no longer penalized for its quieter master, while Mars and Overcast no longer benefited as strongly from louder masters. With only five tracks this is not scientific calibration or evidence of generalization.

Disastro and Yield remain practically tied after matching. A tiny mathematical ordering must not be interpreted as strong evidence of a perceptual difference.

## Excluded diagnostic features

`rhythmic_subdivision_occupancy` is not included. It was highly correlated with event density, close to saturation, and sensitive to BPM/resolution choices.

`kick_prominence` is also excluded. High-scoring candidates were plausible, but the measure remained sensitive to onset parameters and did not reliably distinguish kicks from other low-frequency transients.

Neither diagnostic is part of V3. The sole model change is loudness-normalized preprocessing.
