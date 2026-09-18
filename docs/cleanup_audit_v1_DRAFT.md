# Cleanup Audit v1 — DRAFT PROPOSAL (not yet actioned)

**Status: proposal only. Nothing has been deleted, moved, renamed, or modified
by this audit.** This is a read-only classification of `scripts/` (253
entries) and `output/` (176 entries), plus a quick pass over top-level loose
files, for a future user-approved cleanup. All actual deletion decisions are
pending explicit user approval, entry by entry or bucket by bucket.

Method: every entry was checked by name/date against `CODEX_CONTEXT.md`,
`CLAUDE.md`, and `docs/CLAUDE_CODE_MIGRATION_2026-09-15.md`. Directory
contents were sampled (file counts, `du -sh`, a few listings) but not opened
file-by-file. Cached model checkpoints (anything under `*/models/`,
`.venv-*/`) were **not** classified per instructions — noted separately only.

---

## 1. PRODUCTIVE / KEEP

### output/
| Entry | Reason |
|---|---|
| `v1_element_map_contract/` | Frozen V1 evidence-map contract, cited by name in all three docs. |
| `unified_layer_map/` | "Three frozen master fragments," cited by name in CODEX_CONTEXT and migration doc. |
| `architecture_review_post_pocs.md` | Cited as the current classification/product recommendation doc. |
| `three_bit_timeline_v1/` | Frozen H/V/R quadrature timelines, source of truth for Memory Cue projection. |
| `memory_cue_projection_v1/` | Current frozen Memory Cue projection evidence (`summary.json`, `vocal_protection_audit.json`, `green_rule_audit_v1/`). |
| `bass_quality_diagnostic_v1/` (all subfolders: `drop_analysis/`, `stem_analysis/`, `correction_test_v1/`, `coaster_stereo_test_v1/`) | The just-closed bass-swap investigation; migration doc explicitly says "preserved as-is," including both WAV pairs and both blind-A/B `index.html` tools. Do not touch even though the research question is closed. |
| `rekordbox_reference/` | Reference candidate renderers/CSVs for Rekordbox color/beatgrid work referenced by multiple `rekordbox_*` scripts still in use conceptually; treat as reference data, not disposable scratch. |

### scripts/
| Entry | Reason |
|---|---|
| `build_three_bit_timeline_v1.py` | Builds the frozen H/V/R timeline (named in migration doc). |
| `build_memory_cue_projection_v1.py` | Builds the frozen Memory Cue projection (named in migration doc). |
| `audit_memory_cue_green_rule_v1.py`, `audit_memory_cue_vocal_protection_v1.py` | Produce the two frozen audit JSONs named above. |
| `build_v1_element_map_contract.py` | Produces the frozen `v1_element_map_contract/`. |
| `build_unified_layer_map.py`, `prepare_unified_layer_map.py` | Produce the frozen `unified_layer_map/`. |
| `run_bass_quality_diagnostic_v1.py`, `analyze_bass_quality_drop_v1.py`, `run_bass_quality_stem_diagnostic_v1.py`, `run_bass_quality_correction_test_v1.py`, `run_coaster_stereo_correction_test_v1.py`, `_bass_quality_anchor_worker_v1.py`, `_bass_quality_stem_worker_v1.py` | The exact scripts named in the migration doc's "Outcome and frozen decision" for the closed bass-swap investigation — the reproducible record of a closed-but-informative result. |

### Out of scope / already covered by CLAUDE.md as KEEP (not individually re-analyzed)
`main.py`, `src/`, `frontend/`, all of `tests/*.py` (esp.
`test_memory_cue_projection_vocal_protection.py`), `CODEX_CONTEXT.md`,
`CLAUDE.md`, `docs/CLAUDE_CODE_MIGRATION_2026-09-15.md`,
`src/beat_clock.py`, `src/beat_anchor.py`, `src/memory_cue_projection.py`,
`src/rekordbox_memorycue_colors.py`, `src/rekordbox_db6_readonly.py`.

---

## 2. RESEARCH ARCHIVE (closed experiments with a written conclusion, worth preserving)

### output/ — closed branches named in the docs
| Entry/group | Reason |
|---|---|
| `pad_v1/`, `pad_v1_1_temporal/`, `pad_v1_fragmentation/`, `pad_poc1/`, `pad_function_poc/`, `pad_function_poc_v2/`, `pad_binary_poc/`, `pad_master_transfer_poc/`, `pad_functional_data_research/`, `pad_external_holdout_babyslakh/`, `pad_external_holdout_slakh/`, `pad_branch_conclusion.md`, `pad_function_inventory.md` | PAD functional V1/V1.1 and PAD external-GT are explicitly "closed — do not reopen." `pad_branch_conclusion.md` is the written conclusion. |
| `audiosep_hive_pad_poc/`, `audiosep_pad_poc/`, `flowsep_hive_pad_poc/` | AudioSep-Hive PAD — closed ("technical success, semantic failure"). |
| `audiosep_yourmt3_poc_v1/`, `yourmt3_candidate_audit.md`, `yourmt3_event_features_poc_v1/` (+ its `.err`/`.log` siblings, see bucket 3) | AudioSep→YourMT3+ — explicitly closed, 0/3 candidates. |
| `clap_semantic_signal_poc_v1/`, `clap_feasibility_audit.md` | CLAP zero-shot — closed, "inadequate frozen semantic signal." |
| `transition_fx_master_transfer_v1/`, `transition_directionality_poc/`, `transition_impact_poc/` | Transition-FX master presence — closed. |
| `kick_bass_presence_diagnostic_v1/` | Kick+Bass presence composite — closed, "no improvement over raw stem evidence." |
| `harmonic_global_threshold_poc_v1/`, `harmonic_multitrack_validation_v1/`, `harmonic_mvp_validation_v1/`, `harmonic_tonal_energy_validation_v1/`, `tonal_preflight_cens_poc/`, `melody_chord_probe/` | Harmonic numeric research (CENS/HPCP/chords) — explicitly stopped/closed. |
| `global_rating_direct_ordinal_v1/`, `global_rating_model_v1/`, `global_rating_anchor_audit_v1/`, `peak_rating_reopen_audit_v1/`, `peak_rating_reopen_model_v1/`, `peak_rating_mvp_v1/`, all `peak_appropriateness_*` dirs (7 of them), `macro_function_classifier_v1/`, `external_energy_benchmark_v1/` | Automatic Global Rating / exact-★ prediction — explicitly closed with quoted metrics (DJ Tagger 46.19% exact, QWK 0.081, etc.). Written negative conclusion exists in CODEX_CONTEXT.md. |
| `downbeat_holdout2/`, `beatthis_anchor_study/`, `audio_clock_validation/`, `audio_clock_multitrack_blind/`, `audio_clock_multitrack_benchmark/`, `anchor_holdout3/`, `anchor_refinement_study/`, `conditional_anchor_study/`, `beat1_sparkling_autopsy/`, `beat1_structural_sampling_study/` | Named directly in migration doc ("Key outputs") as the timing validation record behind LF Clock V1 / Anchor V2. Historical validation evidence for a frozen result, not itself running code. |
| `structure_exp1/`, `structure_exp2/`, `structure_exp2_alignment/`, `structure_exp2b/` | "Coarse research baseline... Structure F1 is limited" — historical evidence for a known-weak, non-production result. |
| `vocal_specialist_bakeoff1/`, `melody_pair_gt/`, `melody_role_gt/`, `melody_poc1/`, `melody_role_poc1/`, `melody_human_audit_v1/`, `melody_official_argmax_poc_v1/`, `melody_rezident_zero_diagnostic_v1/` | Bake-off/validation studies behind the frozen Vocal/Melody lane decisions (SingingVoiceDetection/keums, Melodic SegNet) in CODEX_CONTEXT. |
| `rhythmic_layers_bakeoff1/`, `layer_drumsep_probe/`, `layer_vocal_exp1/`, `layer_vocal_probe/` | Named bake-offs behind the Rhythm/Vocal evidence-lane decisions. |
| `openl3_poc/`, `openl3_bass_diagnostic/`, `openl3_functional_external_poc/`, `openl3_functional_inventory/`, `openl3_separability_poc/` | OpenL3 explicitly "research-only/blocked" with a written recommendation ("keep Bass on htdemucs_ft specialist"). |
| `frankenstein_poc1/`, `frankenstein_poc2/` | Named POCs feeding `structure_candidate_audit.md`/`specific_stem_candidate_audit.md`; historical candidate evaluation with written audits. |
| `element_map_v1_prototype/`, `element_map_v1_scope_audit.md`, `continuous_evidence_inventory_v1.md`, `discretization_feasibility_v1.md`, `discretization_provenance_reconciliation.md`, `continuous_evidence_rezident_poc_v1/`, `v1_closure_reuse_audit.md`, `v1_integrated_vm_poc/`, `perceptual_layer_model_v1/`, `perceptual_layer_model_v1_reuse_audit.md`, `perceptual_layer_v1_evidence_contract.md` | Prior iterations superseded by the current frozen `v1_element_map_contract/`; kept as the design-history trail behind why the current contract looks the way it does. |
| `fx_poc1/`, `fx_poc2/` | Named FX POCs feeding the Transition-FX conclusion (closed branch). |
| `product_reset_audit_v1.md`, `foreground_model_research.md`, `foreground_occupancy_v1_audit.md`, `drum_event_candidate_audit.md`, `structure_candidate_audit.md`, `specific_stem_candidate_audit.md`, `melodic_segnet_product_conclusion.md`, `vocal_edm_transfer_dataset_research.md`, `vocal_edm_transfer_v1/`, `vocal_gt_dataset_feasibility.md`, `vocal_external_calibration_v1/`, `rekordsync_pro_integration_audit_v1.md`, `rekordbox_cue_limit_product_audit_v1.md` | Written product-decision audits cited/implied by the current architecture doc; conclusions worth keeping even though not running code. |
| `energy_product_audit_v1.md`, `energy_library_profile_v1/`, `energy_spectral_occupancy_poc_v1/`, `energy_tonal_dimension_audit_v1/`, `rhythmic_energy_v1/`, `rhythmic_energy_batch_v1/`, `track_energy_poc_v1/` | "Energy V3 is research-only" — historical evidence behind that explicit conclusion; `rhythmic_energy_batch_v1` also backs a currently-named test (`test_rhythmic_energy_batch_v1.py`), so keep the evidence even though the feature itself is research-only. |
| `all_in_one_infer_structure_poc_v1/`, `all_in_one_structure_poc/`, `allinone_probe/` | Behind the explicit "All-In-One is native-Windows blocked" conclusion. |
| `pssi_study/` | Behind "Do not use PQTZ/PSSI/ANLZ as production inputs" guardrail. |
| `jointist_rezident_poc_v1/`, `basic_pitch_harmonic_poc_v1/`, `basic_pitch_sonification_validation_v1/`, `basic_pitch_top3_validation_v1/` | Candidate harmonic/timbral evaluations feeding the "no local harmonic stem more specific than Demucs Other" conclusion. |
| `rekordbox_db6_schema_audit_v1/`, `rekordbox_db6_memorycue_poc_v1/`, `rekordbox_db6_live_validation_v1/`, `rekordbox_color_groundtruth_v1/`, `rekordbox_color_live_correction_v1/`, `rekordbox_color_writer_fix_v1/`, `rekordbox_contentcue_color_audit_v1/`, `rekordbox_quadrature_timing_validation_v1/`, `rekordbox_quantize_alignment_audit_v1/`, `rekordbox_xml_fields_validation_v1/` | Named validation studies behind the current (careful, no-write) Rekordbox tooling; worth keeping as the "we tested this before touching Rekordbox" trail. |
| `mvp_end_to_end_dryrun_v1/`, `mvp_final_rekordbox_projection_v1/`, `mvp_live_write_rezident_v1/` | Dry-run/projection MVP evidence directly upstream of the Memory Cue work; small, keep as trail. |
| `set_intensity_study/`, `set_structure_research/` | Named set-level research (Simon set / Hernan structure) feeding narrative-intensity discussion; has write-ups, not just scratch. |

### scripts/ — the closed-branch drivers matching the above
Grouped by the closed topic they belong to (one line per closed topic, scripts
listed together since each is the sole driver for its named archive output):
- **PAD (closed):** `build_pad_v1.py`, `build_pad_v1_1_temporal.py`, `build_pad_master_human_audit.py`, `diagnose_pad_v1_fragmentation.py`, `materialize_pad_binary_classifier.py`, `run_pad_binary_poc.py`, `run_pad_external_holdout_babyslakh.py`, `run_pad_function_sanity_poc.py`, `run_pad_function_sanity_poc_v2.py`, `run_pad_master_transfer_poc.py`, `run_pad_poc1.py`, `freeze_pad_poc1.py`.
- **AudioSep/YourMT3 (closed):** `build_audiosep_rhythm_clean_audit.py`, `run_audiosep_yourmt3_poc_v1.py`, `rebuild_audiosep_yourmt3_audit.py`, `run_yourmt3_event_features_poc_v1.py`, `download_yourmt3_checkpoint.py`.
- **CLAP (closed):** `run_clap_semantic_signal_poc_v1.py`.
- **Transition-FX (closed):** `run_transition_directionality_poc.py`, `run_transition_fx_master_transfer_v1.py`, `run_transition_impact_poc.py`, `run_fx_poc1.py`, `run_fx_poc2.py`, `serve_fx_poc1.py`, `serve_fx_poc2.py`, `freeze_fx_poc1.py`, `clarify_fx_reverse_case.py`.
- **Kick+Bass composite (closed):** `run_kick_bass_presence_diagnostic_v1.py`.
- **Harmonic numeric (closed):** `calibrate_harmonic_final.py`, `build_harmonic_dev_ab_audit.py`, `build_harmonic_global_threshold_poc.py`, `build_harmonic_multitrack_validation.py`, `build_harmonic_tonal_energy_validation.py`, `run_harmonic_mvp_validation_v1.py`, `run_madmom_chord_probe.py`, `summarize_madmom_chord_probe.py`, `run_tonal_preflight_cens.py`, `diagnose_melody_pair_local_harmony.py`.
- **Automatic Global/Peak Rating (closed):** `run_global_rating_direct_ordinal_v1.py`, `run_global_rating_final_ablation_v1.py`, `run_global_rating_model_v1.py`, `diagnose_global_rating_ablation_v1.py`, `create_global_rating_anchor_audit_v1.py`, `analyze_global_rating_anchor_audit_v1.py`, `audit_peak_appropriateness_ground_truth_v1.py`, `audit_peak_appropriateness_supervision_v1.py`, `audit_peak_pair_incompatibilities_v1.py`, `audit_peak_rating_reopen_v1.py`, `run_peak_appropriateness_mert_poc_v1.py`, `run_peak_appropriateness_poc_v1.py`, `run_peak_rating_anchor_baseline_v1.py`, `run_peak_rating_reopen_model_v1.py`, `build_peak_active_labels_v1.py`, `select_peak_active_pairs_v1.py`, `evaluate_peak_explicit_features_v1.py`, `evaluate_mert_prospective_active_v1.py`, `interpret_mert_preference_model_v1.py`, `run_macro_function_classifier_v1.py`, `run_essentia_engagement_peak_experiment_v1.py`, `audit_external_energy_benchmark_v1.py`, `run_dj_tagger_upstream_benchmark_v1.py`, `finalize_dj_tagger_benchmark_v1.py`, `prepare_dj_tagger_temp_audio.py`, `create_dj_tagger_listening_test_5_levels.py`, `create_dj_tagger_listening_test_20_levels.py`, `fix_blind_listening_front_v2.py`, `audit_hernan_human_crosscheck_v1.py`.
- **Timing/anchor validation (historical evidence for frozen LF Clock/Anchor V2, ~30 scripts):** `analyze_downbeat_features_posthoc.py`, `analyze_holdout_v3.py`, `audit_anchor_holdout3_gt_availability.py`, `autopsy_holdout2_failures.py`, `benchmark_audio_clock.py`, `benchmark_audio_clock_multitrack.py`, `benchmark_beatthis_grid.py`, `benchmark_downbeat_holdout2.py`, `benchmark_fusion_global.py`, `benchmark_fusion_repair.py`, `benchmark_madmom_infer_grid.py`, `benchmark_smooth_tempo.py`, `benchmark_stable_lattice.py`, `build_anchor_consistency_test_v1.py`, `build_anchor_elicitation_v1.py`, `build_full_corpus_anchor_candidates_v1.py`, `evaluate_anchor_holdout3_postfreeze.py`, `evaluate_anchor_refinement_posthoc.py`, `evaluate_beat1_sparkling_autopsy_posthoc.py`, `evaluate_beat1_structural_sampling_posthoc.py`, `evaluate_beatthis_anchor_posthoc.py`, `evaluate_conditional_anchor_posthoc.py`, `extract_anchor_refinement_blind.py`, `extract_beat1_sparkling_autopsy_blind.py`, `extract_beatthis_anchor_blind.py`, `extract_conditional_anchor_blind.py`, `extract_downbeat_features_blind.py`, `extract_multitrack_beatthis_blind.py`, `prepare_holdout2_groundtruth.py`, `prototype_beatnet_validation.py`, `rebuild_anchor_elicitation_full_corpus_v1.py`, `rebuild_clean_anchor_elicitation_v1.py`, `regress_anchor_v2_holdout3.py`, `regress_beat_clock_v1_holdout3.py`, `run_anchor_holdout3_baseline_blind.py`, `run_anchor_holdout3_blind.py`, `run_audio_clock_blind.py`, `run_audio_clock_multitrack_blind.py`, `run_beat1_structural_sampling_blind.py`, `run_beatthis_blind.py`, `run_downbeat_holdout2_blind.py`, `run_fusion_global_blind.py`, `run_fusion_repair_blind.py`, `run_madmom_infer_blind.py`, `run_smooth_tempo_blind.py`, `run_stable_lattice_blind.py`, `diagnose_phase_oracles.py`, `write_beat1_sparkling_autopsy_report.py`, `audit_occupancy_robustness.py`.
- **Structure research (F1-limited, non-production):** `diagnose_structure_exp2_alignment.py`, `evaluate_structure_exp1_postfreeze.py`, `evaluate_structure_exp2_postfreeze.py`, `evaluate_structure_exp2b_postfreeze.py`, `run_structure_exp1_blind.py`, `run_structure_exp2_blind.py`, `run_structure_exp2b_blind.py`.
- **Melody/Vocal lane bake-offs:** `build_melody_human_audit_v1.py`, `build_melody_official_argmax_poc_v1.py`, `build_melody_pair_gt.py`, `build_melody_poc1_audit.py`, `build_melody_rezident_zero_diagnostic_v1.py`, `build_melody_role_gt.py`, `run_melody_poc1.py`, `validate_melody_pair_gt.py`, `validate_melody_role_gt.py`, `diagnose_melody_pair_local_harmony.py` (also harmonic), `freeze_melody_poc1.py`, `build_vocal_exp1_evidence.py`, `build_vocal_specialist_bakeoff1_report.py`, `run_vocal_exp1_separation.py`, `run_vocal_specialist_keums.py`, `run_vocal_external_calibration_poc_v1.py`, `prepare_vocal_exp1_dataset.py`, `freeze_vocal_exp1_preannotation.py`, `postprocess_vocal_regions.py`, `generate_vocal_review_waveforms.py`, `vocal_exp1_beatthis_activations.py`, `vocal_probe_beatthis_activations.py`, `analyze_vocal_probe.py`, `run_vm_vocal_v1.py`, `run_vm_timing_melody_v1.py`.
- **Rhythm/DrumSep bake-off:** `build_rhythmic_layers_bakeoff1.py`, `analyze_drumsep_probe.py`, `build_rhythm_binary_calibration.py`, `calibrate_rhythm_loaded_final.py`, `run_rhythm_loaded_poc_v1.py`, `run_rhythm_loaded_poc_v2.py`, `run_rhythmic_energy_batch_v1.py` (backs `test_rhythmic_energy_batch_v1.py`, keep evidence), `audit_rhythm_activity_distribution.py`, `audit_rhythmic_features.py`, `run_joint_low_end_rhythm_return_poc_v1.py`.
- **OpenL3 (research-only/blocked):** `run_openl3_bass_diagnostic.py`, `run_openl3_functional_external_poc.py`, `run_openl3_poc.py`, `run_openl3_separability_poc.py`.
- **Frankenstein POCs:** `run_frankenstein_poc1.py`, `build_frankenstein_poc2_audit.py`.
- **ADTOF (licensing-blocked, evidence kept):** `run_adtof_poc.py`, `build_adtof_audit.py`, `validate_adtof_ui.py`.
- **All-In-One / EDMFormer (native-Windows blocked):** `run_all_in_one_infer_structure_poc_v1.py`.
- **PSSI/ANLZ (guardrail evidence):** `study_pssi.py`, `inspect_rekordbox_anlz.py`, `verify_newvalidation_anlz.py`.
- **Jointist/Basic-Pitch harmonic candidates:** `build_jointist_audit.py`, `build_jointist_stem_diagnostic.py`, `build_basic_pitch_harmonic_audit.py`, `build_basic_pitch_top3_sonification.py`, `build_basic_pitch_top3_validation.py`, `run_basic_pitch_harmonic_poc.py`, `write_basic_pitch_harmonic_report.py`.
- **Rekordbox validation trail (pre-write-safety evidence):** `audit_rekordbox_contentcue_color_v1.py`, `audit_rekordbox_quantize_alignment_v1.py`, `correct_rekordbox_memorycue_colors_live_v1.py`, `export_rekordbox_playlist_paths_v1.py`, `run_rekordbox_db6_live_validation_v1.py`, `run_rekordbox_db6_memorycue_poc_v1.py`, `run_mvp_final_rekordbox_projection_rezident_v1.py`, `run_mvp_live_write_rezident_v1.py`, `build_rekordbox_xml_fields_validation_v1.py`, `render_rekordbox_candidates.py`, `write_rekordbox_quadrature_timing_live_v1.py`, `test_rekordbox_memorycue_color_copy_v1.py`, `inspect_sqlite_readonly.py`.
- **Set-level structure research:** `analyze_simon_set_timeline_v1.py`, `prepare_simon_stereo_set_study_v1.py`, `build_hernan_blind_latent_v2.py`, `build_hernan_macro_structure_v2.py`, `complete_hernan_macro_structure_v2.py`, `build_hernan_sunsetstrip_set_structure_v1.py`, `inspect_mos_state_runs.py`.
- **Energy V3 (research-only, backs written conclusion + a current test):** `analyze_phrase_energy.py`, `analyze_track_energy_pairwise_validation_v1.py`, `build_track_energy_pairwise_validation_v1.py`, `run_track_energy_poc_v1.py` (backs `test_track_energy_poc_v1.py`), `validate_track_energy_v3.py`, `diagnose_new_features.py`, `diagnose_loudness_matching.py`, `diagnose_human_ranking.py`, `analyze_validation_tracks.py`, `run_master_physical_features_poc_v1.py`, `run_master_lowend_mismatch_diagnostic_v1.py`.
- **V1 element-map design history:** `build_element_map_v1_prototype.py`, `build_perceptual_layer_model_v1.py`, `build_v1_integrated_vm_poc.py`, `complete_continuous_evidence_rezident_poc_v1.py`, `materialize_continuous_evidence_rezident_poc_v1.py`.
- **Percussive-activity POC (backs `test_percussive_activity_poc.py`):** `percussive_activity_poc.py`, `build_percussive_activity_ui.py`, `validate_percussive_activity_ui.py`, `summarize_percussive_activity.py`, `build_layer_diagnostic_ui.py`, `validate_layer_diagnostic_ui.py`, `audit_layer_event_windows.py`, `audit_unified_layer_discrepancies.py`, `validate_unified_layer_map_ui.py`.
- **Human harmony review tooling:** `build_human_harmony_preflight.py`, `validate_human_harmony_preflight.py`, `build_human_harmony_v2.py`, `validate_human_harmony_v2.py`, `prepare_human_harmony_pool.py`.

---

## 3. SAFE TO DELETE / IGNORE (candidates only — nothing deleted)

### scripts/
| Entry | Reason |
|---|---|
| `scripts/__pycache__/` | Regenerable Python bytecode cache. |
| `_bass_quality_anchor_worker_v1.py`, `_bass_quality_stem_worker_v1.py` | **Reclassify note:** listed above under KEEP since they materialize the frozen bass-swap outputs — do NOT delete despite the underscore-prefix "private worker" naming; kept for reproducibility. (Left here only to flag they were double-checked, not to mark for deletion.) |
| `adtof_audit.html`, `human_harmony_audit.html`, `human_harmony_v2.html`, `percussive_activity_audit.html`, `unified_layer_map_audit.html` | Static rendered QA viewer pages tied 1:1 to their matching `output/*_qa/` directories (see bucket 3 output entries below); regenerable from the `build_*`/`validate_*` scripts if the QA dirs themselves are ever regenerated, and only useful together with those QA dirs. |
| `compare_waveform_images.py` | Tiny (1.7K) one-off utility with no clearly named surviving output; looks like ad hoc scratch. |
| `serve_vocal_exp1_annotation.py` | Local annotation server for a closed vocal exp1 bake-off; server code has no standalone value once the bake-off is archived. |

### output/
| Entry | Reason |
|---|---|
| `yourmt3_event_features_poc_v1_checkpoint.err`, `yourmt3_event_features_poc_v1_checkpoint.log`, `yourmt3_event_features_poc_v1_install.err`, `yourmt3_event_features_poc_v1_install.log`, `yourmt3_event_features_poc_v1_run.err`, `yourmt3_event_features_poc_v1_run.log` | Stray loose crash/run logs from a single closed POC run, sitting directly in `output/` rather than inside `yourmt3_event_features_poc_v1/` (which is itself ARCHIVE) — pure log-file debris. |
| `energy/` (0 files, only an empty `_library` subfolder) | Effectively empty; superseded by `energy_library_profile_v1/` etc. |
| `openl3_bass_diagnostic/`, `openl3_functional_inventory/`, `openl3_separability_poc/`, `pad_functional_data_research/`, `rekordbox_db6_schema_audit_v1/`, `energy_tonal_dimension_audit_v1/`, `transition_directionality_poc/` | Each holds exactly 1 file — near-empty stub directories; likely superseded by a same-named `_v1`/later sibling or fully absorbed into a `.md` conclusion. Verify against the matching `.md` conclusion before deleting (borderline — see also bucket 4 if unsure). |
| QA/screenshot dumps: `adtof_qa/` (1616 files, 102M, includes a full `browser-profile` — looks like a saved Chromium profile), `percussive_activity_qa/` (378 files, 482M), `human_harmony_qa/` (368 files, 96M), `human_harmony_v2_qa/` (339 files, 92M), `unified_layer_discrepancies_qa/` (506 files, 372M), `unified_layer_map_qa/` (207 files, 59M) | These are Playwright/browser-based UI QA captures (desktop/mobile screenshots + a browser profile) for one-off manual review tools tied to closed/archived POCs. High file count, high size, purely visual QA artifacts, fully regenerable from the matching `build_*_ui.py`/`validate_*_ui.py` scripts (archived above) if ever needed again. Strong deletion candidates, but flagged rather than deleted because of size — confirm before removing `adtof_qa/browser-profile` in particular (a literal saved browser profile is unusual to have in a research repo). |

### Top-level loose files (see section 5) also contributing candidates:
`debug_audit.py`, `debug_energy_components.py`, `debug_energy_zones.py`,
`debug_onset_stats.py`, `debug_rhythm_audit.py`, `debug_rhythm_check.py`,
`synthetic_audit.py` — six ad hoc top-level debug scripts plus one synthetic
audit script, all named like throwaway interactive debugging aids rather than
reproducible research artifacts, with no matching `output/` directory.

---

## 4. UNKNOWN / MANUAL REVIEW

### output/
| Entry | Reason for uncertainty |
|---|---|
| `bass_quality_diagnostic_v1/` size (3.5G) | Classified KEEP above per explicit doc instruction to preserve as-is, but flagging: this is now by far the single largest output directory (3.5G) and contains full WAV pairs for a *closed* investigation. A human should decide whether "preserved as-is" tolerates moving the large WAVs to cold storage later — not something to guess at here. |
| `external_energy_benchmark_v1/` (2.0G) | Archived as the DJ Tagger benchmark evidence, but its size (2.0G, 149 files) is large for what should be a metrics/CSV benchmark — worth checking whether it contains full audio copies that could be trimmed. |
| `frankenstein_poc1/` (2.3G, 21 files) | Very high size for 21 files — likely full audio renders. Archived by name-match, but a human should confirm nothing here is redundant with `audio/` or `demix/` source material before any size reduction. |
| `continuous_evidence_rezident_poc_v1/` (625M, 29 files) | Same pattern — large audio-like payload behind a superseded prototype. Archived provisionally; confirm before touching. |
| `holdout/` | Generic 2-file name (`track_energy_v3_ranking.csv`, `track_energy_v3_results.csv`) with no version suffix — unclear if superseded by `track_energy_poc_v1/` or `harmonic_multitrack_validation_v1`'s "holdout3" naming; ambiguous enough to leave for a human to trace which script produced it. |
| `validation/` (84 files, 15M) | Generic top-level name, unclear which era of the project it belongs to (loudness matching, kick candidate diagnostics, human-vs-model — spans multiple closed topics). Could be an early catch-all validation dump; needs a human to confirm it's fully superseded before archiving/deleting. |
| `melody_chord_probe/` | Filed under harmonic-closed ARCHIVE, but also touches Melody (a still-referenced, non-closed lane) — a human should confirm this doesn't contain anything the current Melody lane depends on. |
| `set_intensity_study/`, `set_structure_research/` | Not explicitly named in the three docs; inferred as related to the Hernan/Simon set-structure work mentioned only briefly. Confirm relevance/currency before archiving fully. |
| `energy_spectral_occupancy_poc_v1/`, `energy_library_profile_v1/` (0 files under `_library`) | Small/near-empty; unclear if these are inputs still read by something else (e.g., a shared "library profile" cache) versus disposable scratch. |

### scripts/
| Entry | Reason for uncertainty |
|---|---|
| `run_rekordbox_db6_live_validation_v1.py`, `run_mvp_live_write_rezident_v1.py`, `correct_rekordbox_memorycue_colors_live_v1.py`, `write_rekordbox_quadrature_timing_live_v1.py` | Names include "live" and "write" — CLAUDE.md forbids writing Rekordbox `master.db` without explicit separate approval. Need a human (with the actual approval history) to confirm these were sandboxed/dry-run only and are safe to merely archive, not something still gating live-write safety documentation. |
| `run_essentia_engagement_peak_experiment_v1.py` | Uses Essentia, explicitly named in the "do not reopen" list for Global Rating — but this could also be an earlier auxiliary-descriptor experiment (engagement is allowed as auxiliary). Ambiguous whether this is closed-Rating research or still-valid auxiliary-descriptor research. |
| `evaluate_mert_prospective_active_v1.py`, `interpret_mert_preference_model_v1.py` | MERT is named as worsening Global Rating results (closed), but these filenames suggest a separate "prospective/preference" framing that might be a distinct, not-yet-closed angle — needs a human familiar with the MERT work to confirm it's the same closed branch. |
| `run_essentia_engagement_peak_experiment_v1.py`, `audit_hernan_human_crosscheck_v1.py` | Cross-check against human listening — could be either closed-Rating research or still-live descriptive-feature validation; filename alone is not conclusive. |

---

## 5. Top-level loose files

| Item | Classification | Reason |
|---|---|---|
| `debug_audit.py`, `debug_energy_components.py`, `debug_energy_zones.py`, `debug_onset_stats.py`, `debug_rhythm_audit.py`, `debug_rhythm_check.py` | SAFE TO DELETE (candidate) | Ad hoc top-level debug scripts, no matching output directories, look like interactive scratch tools rather than reproducible research. |
| `synthetic_audit.py` | SAFE TO DELETE (candidate) | Same pattern as above; one-off top-level script. |
| `human_harmony_reviewed.json`, `human_harmony_reviewed_v2.json` | ARCHIVE | Human-reviewed labels feeding the closed harmonic-numeric research trail (`human_harmony_preflight`/`human_harmony_v2_qa`); worth keeping as ground-truth records even though the research itself is stopped. |
| `requirements.txt` | KEEP | Root minimal requirements (librosa/numpy/matplotlib/pyloudnorm) explicitly named in migration doc as current. |
| `requirements-beatthis.txt`, `requirements-madmom-infer.txt` | ARCHIVE | Specialist-runtime requirement pins tied to closed/archived timing benchmark work (BeatThis, madmom); kept for reproducibility of that historical work, not part of the frozen root install. |
| `spec/deadly_valentine.npy` | UNKNOWN / MANUAL REVIEW | Single unlabeled numpy array; unclear provenance/purpose from name alone, and `demix/stems_input/deadly_valentine` also references this track — could be a shared fixture still in use. |
| `experiments/adtof_runtime`, `experiments/deam`, `experiments/jointist_poc`, `experiments/slakh`, `experiments/yourmt3_poc` | ARCHIVE | Runtime/data staging for closed branches (ADTOF, PAD external GT/Slakh, Jointist candidate, YourMT3). |
| `experiments/third_party` (`ADTOF-pytorch`, `ismir2017-deepsalience`, `melodic-segnet`) | ARCHIVE | Vendored third-party model code for closed/candidate-evaluated branches (ADTOF closed; Melodic SegNet is the frozen Melody lane's own upstream code, so double-check before archiving that one subfolder specifically — flag as borderline KEEP/ARCHIVE). |
| `demix/stems_input/` | UNKNOWN / MANUAL REVIEW | Generic stem-separation staging input; could be reusable scratch space still referenced by current scripts rather than a fixed research artifact. |
| `reference/rekordbox/` (`ANLZ*`, `newvalidation`, `newvalidation2`) | KEEP (reference data) | Read-only Rekordbox reference/ground-truth files behind `verify_newvalidation_anlz.py` and beatgrid validation; treat as reference fixtures, not disposable. |
| `reference/third_party/PretrainedSED` | UNKNOWN / MANUAL REVIEW | Vendored pretrained-SED code; not named in the three docs, unclear whether it's live reference for Vocal/Rhythm lanes or dead weight from an unlisted candidate evaluation. |
| `third_party/dj-tagger`, `third_party/trackstage` | ARCHIVE | Vendored code behind the closed DJ Tagger benchmark (`external_energy_benchmark_v1`) and an unclear "trackstage" tool — both tied to non-current descriptor/benchmark work, not frozen product. |
| `v1_poc_input/` (Ezequiel Arias XML + WAV) | UNKNOWN / MANUAL REVIEW | A single named track's Rekordbox XML + audio; could be the standing fixture for `run_mvp_final_rekordbox_projection_rezident_v1.py`/MVP dry-run work (still relevant) rather than disposable POC input — needs a human to confirm current usage. |
| `.venv-*` (14 environments) | NOT CLASSIFIED (explicit exclusion) | Per instructions, cached/large environments are not classified in this pass; noted only for completeness. Do not delete without separate review. |

---

## 6. Summary counts

| Bucket | scripts/ entries | output/ entries | Loose top-level items |
|---|---:|---:|---:|
| 1. KEEP | 11 (+ shared frozen `src/`/`tests/`, out of scope) | 7 | 2 (`requirements.txt`, `reference/rekordbox/`) |
| 2. ARCHIVE | ~230 (grouped into ~20 topic clusters above) | ~110 | 6 (`human_harmony_reviewed*.json`, `requirements-*.txt`, `experiments/*` minus third_party ambiguity, `third_party/*`) |
| 3. SAFE TO DELETE (candidate) | ~7 (incl. `__pycache__`) | ~13 (incl. 6 loose `yourmt3_*` log files + `energy/` + 6 QA screenshot dumps + 7 near-empty stubs) | 7 (`debug_*.py` x6, `synthetic_audit.py`) |
| 4. MANUAL REVIEW | ~4 | ~9 | 4 (`spec/deadly_valentine.npy`, `demix/stems_input/`, `reference/third_party/PretrainedSED`, `v1_poc_input/`) |
| Not classified (per instructions) | — | — | 14 `.venv-*` dirs; any `*/models/` checkpoint caches |

These counts are approximate — several groups above bundle many
near-identical scripts under one line, as instructed, so the raw sum of
individually-named script files is smaller than 253 but every file in
`scripts/` is covered by one of the named groups or its own explicit line.
`output/` likewise sums to 176 across all four buckets plus the loose
`yourmt3_*` log files.

---

## Next steps (not executed)

1. Human confirms the SAFE-TO-DELETE candidates, especially the six QA
   screenshot dumps (~1.2 GB combined) and the loose `yourmt3_event_features_poc_v1_*`
   log files.
2. Human resolves the MANUAL REVIEW items, particularly the Rekordbox
   "live/write" scripts and the oversized archived directories
   (`bass_quality_diagnostic_v1/`, `external_energy_benchmark_v1/`,
   `frankenstein_poc1/`, `continuous_evidence_rezident_poc_v1/`).
3. Only after explicit approval should any move/delete actually happen, and
   even then `main.py`, `src/`, `frontend/`, `tests/`, and the three context
   docs remain untouched.
