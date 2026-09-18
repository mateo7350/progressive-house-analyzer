# DEAM experimental plan for arousal alignment

## What DEAM is

DEAM (Database for Emotional Analysis in Music) is a public music-emotion dataset created for research on affective computing. It contains music excerpts and full songs with annotations of emotional dimensions, especially valence and arousal.

The official project page states that the dataset includes:

- audio files
- metadata files
- continuous annotations (per-second or around that time resolution)
- song-level annotations
- extracted feature archives in some versions

The key point for this project is that DEAM provides human-assigned arousal labels, which gives us a useful reference for testing whether our audio descriptors correlate with perceived emotional intensity.

## What arousal means here

In music emotion research, arousal usually captures the level of activation or intensity of the signal. In practical terms:

- high arousal: more energetic, active, intense, stimulating
- low arousal: calmer, weaker, more passive or sparse

This is not identical to our internal signal-based energy representation. Our features are objective descriptors of the audio signal, while DEAM arousal is a human rating of the perceived emotional activation.

That makes DEAM useful as a validation layer, but also means we need a careful alignment step between:

- the audio timeline of our engineered features
- the temporal annotation timeline from DEAM

## What information we will use from DEAM

For the first experimental pass, we want:

- audio IDs
- file names or metadata linking each song to its audio
- the arousal annotation files
- the time axis or timestamp column used for continuous ratings
- any song-level arousal score for a quick sanity check

We are specifically interested in the continuous arousal annotations for time alignment, not in the final ML stage yet.

## How the ratings are stored

The official dataset structure is documented in the DEAM download archives and manual. In practical terms, the dataset generally includes:

- a set of audio files
- a metadata file with song identifiers and possibly durations
- annotation files in CSV/TSV-style formats
- continuous ratings stored as time series with labels such as time stamps and arousal values
- whole-song annotation values as a separate summary score

The continuous ratings are the most relevant for our first experiment. They allow us to compare a time-varying arousal curve with a time-varying audio feature curve.

## Temporal frequency of annotations

The exact sampling rate varies by dataset release and annotation procedure, but DEAM is designed around continuous ratings over the full song or excerpt. In practice, the annotations are not frame-perfect audio samples; they are sampled at a lower temporal resolution than the raw waveform.

This is important because our feature extraction runs at a fixed frame hop (for example 512 samples), while the human annotation timeline is usually coarser. We will therefore need a time-alignment step that resamples or aggregates our feature curves to match the DEAM arousal timestamps.

## How audio IDs relate to files

The dataset usually links a song or excerpt to a file by an identifier, and the audio filenames are then matched to annotation rows through metadata or naming conventions. The exact mapping depends on the official release structure, but the general pattern is:

- audio file name corresponds to a song/excerpt ID
- annotation file includes that same ID or a matching file name
- metadata fills in metadata like duration, genre, or additional description

For our first experiment we should not assume a single exact naming convention without checking the downloaded files.

## Legal/local usage

According to the official DEAM distribution, the audio is available under the Creative Commons licensing indicated by the dataset, and the annotations are distributed as part of the official dataset package.

For a local project, we can legally use the dataset files only if:

- we download the official archive from the project website
- we abide by the dataset license and usage terms
- we keep the data inside a local research-only workspace
- we avoid redistributing the full dataset outside the allowed terms

We should not auto-download large media files in this project step. We can prepare the code and docs now, and only download the relevant archives manually when the dataset is needed for the experiment.

## Features we want to compare to arousal

The features already implemented in the analyzer are a good starting set to compare against human arousal perception.

Initial comparison candidates:

| Feature | Why it is interesting for arousal |
| --- | --- |
| intensity | direct proxy for energy and loudness-like dynamics |
| bass_presence | low-end intensity and kick-heavy content often linked to perceived drive |
| percussive_activity | rhythmic transients and drum emphasis |
| spectral_flux | temporal change in spectral content |
| spectral_entropy | spread of spectral energy; may reflect complexity or texture |
| brightness | brighter spectra often feel more active or intense |
| rhythmic_activity | rhythmic drive and pulse-like activity |
| density_proxy | simultaneous activity / complexity proxy |
| drive | experimental electronic-drive dimension |
| baseline_energy_score | baseline comparison against a simple heuristic |

This is not a claim that all of them are direct arousal measurements. It is a research-oriented list for testing which dimensions correlate most strongly with human arousal.

## Important limitation: rhythmic activity vs pulse clarity / regularity

One important gap is the distinction between:

- rhythmic activity: how much transients or beat-like energy exists
- pulse clarity: how clearly the beat is perceived
- rhythmic regularity: whether the tempo is stable and evenly spaced

Those are not the same thing.

For example:

- a track can have strong onsets but poor pulse clarity
- a track can have regular pulses but low amplitude
- a track can have strong rhythmic energy but inconsistent timing

For future work, we should investigate reasonable methods for measuring those separately, such as:

- librosa.onset.onset_strength for transient activity
- librosa.beat.beat_track or beat frames for pulse estimation
- tempo stability / inter-beat interval consistency
- autocorrelation-based beat strength
- pulse clarity measures based on beat-synchronous envelopes or periodicity estimation
- spectral flux as a change indicator

These are valid follow-up ideas, but they are not implemented yet.

## First experiment design

The first experiment should be simple and explicit.

For each DEAM song or excerpt:

1. load the audio
2. extract our feature curves over time using the same hop_length convention
3. load the DEAM arousal annotation time series
4. align both time axes using the same estimated time grid or resampling strategy
5. compare each feature curve against the arousal curve
6. compute basic correlations, such as Pearson correlation, for each feature
7. inspect which features are most aligned with human arousal
8. optionally test a very simple statistical model later, but only after the feature-to-arousal alignment is understood

The experiment should be framed as:

- features are objective descriptors
- arousal is subjective human perception
- correlation is a first empirical comparison

## Why this matters for progressive house

DEAM is a broad musical dataset, not a DJ-set or progressive-house-specific dataset. That means it is useful as a general emotional reference, but it has limitations for our specific research focus.

The main limitations are:

- not all tracks are electronic dance music
- not all tracks have the same structural intensity profile
- some annotations may reflect song-level mood rather than dance-floor energy
- the tempo and rhythmic structure of progressive house may differ from the general music dataset distribution

We should therefore treat DEAM as a useful bridge dataset, not as the final validation dataset for progressive-house-specific energy profiling.

## Practical next step

The next step is not model training. The next step is to download the official DEAM archive locally in a controlled way and inspect the actual files.

We need:

- DEAM audio archive
- DEAM annotation archive
- metadata archive if relevant

Only after checking the actual file names and annotation columns can we write the short temporal-alignment code and run the first real correlation experiment.

## Summary

DEAM is a suitable dataset for testing whether our audio features track human arousal perception over time. It is especially useful because it includes continuous arousal annotations, which are more relevant than static emotional labels.

But we must be careful to separate:

- objective signal features
- subjective human ratings
- alignment and sampling differences
- dataset limitations for progressive house specifically

That is the right foundation for the next experimental step.
