"""active_rules_v1 (2026-12-22): THE registry of the rules PHA applies (or has built and deliberately not applied).

Every function that decides a colour, raises a flag or a question, or applies a business rule is listed here with who
calls it and the test that covers it. CLAUDE.md's "Reglas activas" table is GENERATED from this file
(scripts/dev/rules_claude_md_v1.py --apply); tests/test_active_rules_v1.py checks it in both directions:

  registry -> code   the function exists; a rule marked APPLIED has a direct caller that really calls it and is reachable
                     from a real entry point (static, name-based call graph); a rule marked NOT_WIRED / NO_SCREEN is
                     NOT reachable (so the day somebody wires one, the test says "change its status", and a document can
                     never claim more - or less - than the code does); its test file exists and names the function.
  code -> registry   every public function of RULE_MODULES, every producer of review flags (`_flag(`) and every
                     `open_*_questions` is a registered rule or a listed helper.

Pure data: it imports nothing from the app, so reading it needs neither librosa nor Rekordbox.

NOTE: the plan computation (build_harm_plan_v1) does not walk this registry. It is in the plans' code fingerprint:
editing it would stale every stored plan until a restamp, which needs mate's OK. The registry describes it from outside.
"""
from __future__ import annotations

from dataclasses import dataclass

APPLIED = "aplicada"
NOT_WIRED = "sin conectar"
NO_SCREEN = "construida, sin pantalla"

FLAG, QUESTION, BUSINESS = "bandera", "pregunta", "regla"


@dataclass(frozen=True)
class Rule:
    name: str
    function: str          # "module:function"
    kind: str              # FLAG | QUESTION | BUSINESS
    status: str            # APPLIED | NOT_WIRED | NO_SCREEN
    called_by: str | None  # "module:function" that calls it directly (None when nobody does)
    test: str | None       # test file that names the function (None only for a NOT_WIRED rule nobody tests directly)
    summary: str


RULES: tuple[Rule, ...] = (
    # ---- colour / harmony
    Rule("Colour of a quadrature", "harmonic_compat_color_v1:decide_color", BUSINESS, APPLIED,
         "build_harm_plan_v1:color_and_vocal", "tests/test_build_harm_plan_v1.py",
         "The one place two band fits become a colour decision."),
    Rule("Arc confidence (ARC_LOW_CONFIDENCE)", "harmonic_compat_color_v1:confidence_tier", BUSINESS, APPLIED,
         "harmonic_compat_color_v1:_fit_arcs", "tests/test_harmonic_compat_color_v1.py",
         "confident / low (forced to Neutral) / none; 0.05 and 0.10 live only there."),
    Rule("Memory cue comment (harmonic arc)", "harmonic_comment_v1:comment_for", BUSINESS, APPLIED,
         "harm_write_v1:_cues_from_projected", "tests/test_harmonic_comment_v1.py",
         "Rekordbox notation of the harmonic arc; Neutro empty; Voz."),
    Rule("Cues within the limit (compression)", "cue_plan_adapter_v1:compress_harm_quadratures", BUSINESS, APPLIED,
         "build_harm_plan_v1:_compress_if_over_limit", "tests/test_cue_plan_adapter_v1.py",
         "Hides the cheapest colour changes when a track needs more than 10 memory cues."),
    Rule("Cue plan: exact cost ties", "cue_plan_v1:plan_cues", BUSINESS, APPLIED,
         "cue_plan_adapter_v1:compress_harm_quadratures", "tests/test_cue_plan_tiebreak_v1.py",
         "Which colour changes stay when over the limit; an exact cost tie goes to the label that appears first, never to set order."),
    # ---- voice
    Rule("Old voice answer vs. detector", "vocal_conflict_policy_v1:legacy_resolution", BUSINESS, APPLIED,
         "build_harm_plan_v1:color_and_vocal", "tests/test_vocal_conflict_policy_v1.py",
         "Final policy for old-era voice answers: keep, ask or replace."),
    Rule("Question about a conflicting old voice answer", "vocal_conflict_policy_v1:policy_a_question", QUESTION, NOT_WIRED,
         None, "tests/test_vocal_conflict_policy_v1.py", "Policy A, prepared and never applied."),
    Rule("Replacement of an old voice answer", "vocal_conflict_policy_v1:policy_b_replacement", BUSINESS, NOT_WIRED,
         None, "tests/test_vocal_conflict_policy_v1.py", "Policy B, prepared and never applied."),
    # ---- sections and hot cues
    Rule("Section marks vote the phrase", "section_marks_v1:phrase_vote", BUSINESS, APPLIED,
         "build_harm_plan_v1:section_phrase_vote", "tests/test_build_harm_plan_v1.py",
         "mate's section marks vote the phrase origin; a dissenter is a question."),
    Rule("Section hot cues (pads A-E)", "section_hotcues_v1:plan_pads_on_grid", BUSINESS, APPLIED,
         "harm_write_v1:take_hot_cue_changes", "tests/test_section_hotcues_v1.py",
         "Section marks to hot cues on fixed pads, nearest bar 1, colour of the quadrature."),
    Rule("What a write does to the pads", "section_hotcues_v1:pad_actions", BUSINESS, APPLIED,
         "harm_write_v1:plan_track_hot_cues", "tests/test_section_hotcues_v1.py",
         "Insert / delete / keep / conflicts on pads A-E, by ID + UUID ownership."),
    Rule("PHA hot cue touched by hand", "section_hotcues_v1:hand_changes", FLAG, APPLIED,
         "harm_review_v1:track_entry", "tests/test_section_hotcues_v1.py",
         "A PHA hot cue mate moved or edited in Rekordbox: a manual edit, the track is not written."),
    Rule("Manual hot cue edit", "section_hotcues_v1:manual_edits", FLAG, APPLIED,
         "rekordbox_adapter_v1:detect_manual_edit", "tests/test_section_hotcues_v1.py",
         "Deleted / replaced / moved hot cue counts as a manual edit."),
    # ---- review flags
    Rule("Review flags", "review_flags:compute_flags", FLAG, APPLIED,
         "harm_review_v1:track_entry", "tests/test_context_unreadable_v1.py",
         "Blockers and review codes of a track's plan (GRID_OFFSET, OVER_LIMIT, UNIFIED_PHASE, ...)."),
    # ---- review rules built and wired to nothing (mate decides: wire or delete)
    Rule("Rekordbox grid offset (measured in the plan)", "grid_offset_review_v1:review_track", FLAG, APPLIED,
         "build_harm_plan_v1:grid_offset_review", "tests/test_grid_offset_review_v1.py",
         "Where the real kicks fall against the grid: 'Grilla corrida' (shifted / another problem / ambiguous); MP3 decoder delay put back."),
    Rule("Question: grid shifted, fix it in Rekordbox", "review_questions_v1:open_grid_questions", QUESTION, APPLIED,
         "review_questions_v1:open_dudas_questions", "tests/test_review_questions_v1.py",
         "Kind 'grilla': says where the first beat should be; the only way out is Rekordbox and 'Corregí la grilla'."),
    Rule("Unconfirmed kick anchor", "kick_anchor_review_v1:compute_kick_anchor_unconfirmed", FLAG, NOT_WIRED,
         None, None, "Nothing in the app calls it, and no test covers it directly."),
    Rule("Rhythm jumps (edges)", "rhythm_jump_rule:rhythm_edges", FLAG, NOT_WIRED,
         None, "tests/test_preguntas_v1.py", "Nothing in the app calls it."),
    # ---- built, kept on purpose, wired to nothing (CLAUDE.md "do not wire")
    Rule("Harmonic context resolver (HMM)", "hmm_resolve_v1:resolve", BUSINESS, NOT_WIRED,
         None, "tests/test_hmm_resolve_v1.py", "Blind test inconclusive 2026-10-17: kept, not wired."),
    Rule("Repeated-loop grouping", "loop_repetition_grouping_v1:resolve_type_b_by_loop_evidence", BUSINESS, NOT_WIRED,
         None, None, "Investigated and not worth building: kept, not wired; no direct test."),
    # ---- loops by colour
    Rule("Loop inputs per quadrature", "loop_inputs_v1:quadrature_inputs", BUSINESS, APPLIED,
         "loop_inputs_build_v1:track_inputs", "tests/test_loop_inputs_v1.py",
         "Cause of each green, arcs in doubt, energy, arc under voice (read-only)."),
    Rule("Loop halves rule (prepared, not applied)", "loop_halves_v1:classify", BUSINESS, NO_SCREEN,
         "loop_playlists_halves_v1:judge", "tests/test_loop_halves_v1.py",
         "Opus's proposal: whole quadrature and each half against the loop family with the system's own tie fraction and confidence; calculable next to the family rule, not adopted."),
    Rule("Loop playlists by colour", "loop_playlists_v1:build_playlists_detail", BUSINESS, APPLIED,
         "loop_playlists_api_v1:desired", "tests/test_loop_playlists_v1.py",
         "Binary: family (arc + 2 neighbours), compatible enters / otherwise out with its reason, order by share of the loop colour then date then ID, pins/excludes, sections required."),
    Rule("Loop playlists: missing data never takes a track out", "loop_playlists_api_v1:desired", BUSINESS, APPLIED,
         "review_api:cmd_loop_playlists_write", "tests/test_loop_playlists_api_v1.py",
         "A written track PHA cannot judge (no data, plan blocked, sections to mark) stays where it was; only the rule with current data, or an exclusion by hand, takes it out."),
    Rule("Loop playlists: pins and exclusions by hand", "loop_playlists_decisions_v1:manual_map", BUSINESS, APPLIED,
         "loop_playlists_api_v1:desired", "tests/test_loop_playlists_decisions_v1.py",
         "What mate pinned or excluded always wins over the rule; append-only store, latest decision counts."),
    Rule("Loop playlists: write to Rekordbox", "loop_playlists_write_v1:write", BUSINESS, APPLIED,
         "review_api:cmd_loop_playlists_write", "tests/test_loop_playlists_write_v1.py",
         "Folder + playlists in one verified transaction; owned by ID; a playlist edited or deleted by hand is not touched."),
)

# Public functions of the rule modules that are NOT rules by themselves: where each belongs.
HELPERS: dict[str, str] = {
    "grid_offset_review_v1:review": "judges the measured samples; review_track is the rule",
    "grid_offset_review_v1:regular_run_samples": "the kicks inside regular groove runs",
    "grid_offset_review_v1:decoder_delay_ms": "the encoder delay of the file format, put back before judging",
    "loop_playlists_decisions_v1:store_dir": "where the decisions live",
    "loop_playlists_decisions_v1:loop_key": "reads a playlist key from JSON",
    "loop_playlists_decisions_v1:load": "reads the append-only history",
    "loop_playlists_decisions_v1:decide": "records one decision; manual_map is what the rule takes",
    "loop_playlists_decisions_v1:state_of": "the latest decision for one track in one playlist",
    "loop_playlists_decisions_v1:fingerprint": "moves when a pin / exclusion is added or taken back",
    "loop_playlists_write_v1:state_path": "where PHA remembers the folder and playlists it made",
    "loop_playlists_write_v1:load_state": "reads that memory",
    "loop_playlists_write_v1:save_state": "saves that memory after a verified write",
    "loop_playlists_write_v1:desired_lists": "the lists to keep in Rekordbox, from the rule's result",
    "loop_playlists_write_v1:outdated": "which playlists differ from what was last written",
    "loop_playlists_write_v1:plan_write": "what a write would do, query-only",
    "loop_playlists_api_v1:sections_complete": "the live 4-transitions check",
    "loop_playlists_api_v1:load_tracks": "the loop inputs joined with what is live",
    "loop_playlists_api_v1:ensure_inputs": "makes the loop inputs that are missing or older than their plan",
    "loop_playlists_api_v1:state": "what the screen shows, read-only",
    "loop_playlists_api_v1:changed_by_hand": "what Rekordbox holds against what was written, read-only",
    "loop_playlists_halves_v1:judge": "the halves rule as a judge, see the halves rule above",
    "loop_playlists_v1:ring_dist": "distance on the circle of fifths",
    "loop_playlists_v1:judge_family": "the family rule for one quadrature",
    "loop_playlists_v1:in_family": "part of the family rule",
    "loop_playlists_v1:composition": "what a track is made of, shown with each entry",
    "loop_playlists_v1:evaluate": "the colour-playlist half of build_playlists",
    "loop_playlists_v1:evaluate_sin_armonia": "the «Sin armonía» half of build_playlists",
    "loop_playlists_v1:playlists_to_create": "which loop playlists are worth creating (never an empty Sin armonía)",
    "loop_playlists_v1:mmss": "time label",
    "loop_playlists_v1:arc_label": "name of an arc",
    "loop_playlists_v1:loop_label": "name of a loop playlist",
    "loop_playlists_v1:describe_exclusion": "words for why a track is out (time + cause), also the warning of a pinned one",
    "loop_playlists_v1:build_playlists": "the entries-only view of build_playlists_detail",
    "loop_inputs_v1:ring_dist": "distance on the circle of fifths",
    "loop_halves_v1:ring_dist": "distance on the circle of fifths",
    "loop_halves_v1:family": "an arc and its two neighbours",
    "loop_halves_v1:family_best": "best arc inside the family",
    "loop_halves_v1:fits": "one window matches the family as well as anything and above the confidence",
    "loop_inputs_v1:tied_arcs": "arcs in a near tie",
    "loop_inputs_v1:explain_fit": "why a green is green",
    "vocal_conflict_policy_v1:classify_overlap": "part of the voice policy",
    "vocal_conflict_policy_v1:mmss": "time label",
    "vocal_conflict_policy_v1:policy_a_inherited_vocal": "part of policy A",
    "vocal_conflict_policy_v1:original_answer_dates": "context for a voice question",
    "vocal_conflict_policy_v1:original_date_for": "context for a voice question",
    "vocal_conflict_policy_v1:old_answer_context": "words for a voice question",
    "rhythm_jump_rule:rhythm_threshold": "used by the rhythm bits the analysis computes",
    "rhythm_jump_rule:rhythm_bits": "used by the rhythm bits the analysis computes",
    "review_flags:summarize": "counts the flags compute_flags produced",
    "section_hotcues_v1:memory_color_at": "colour of the quadrature where a pad falls",
    "section_hotcues_v1:plan_pads": "the pad planning plan_pads_on_grid snaps to the grid",
    "section_hotcues_v1:classify_pads": "who owns each pad, used by the three rules above",
}

# Modules whose every public function must be a rule or a helper (code -> registry).
RULE_MODULES = ("loop_playlists_v1", "loop_playlists_decisions_v1", "loop_playlists_write_v1", "loop_playlists_api_v1", "loop_playlists_halves_v1", "loop_halves_v1", "loop_inputs_v1", "section_marks_v1", "vocal_conflict_policy_v1",
                "grid_offset_review_v1", "kick_anchor_review_v1", "rhythm_jump_rule", "review_flags",
                "section_hotcues_v1")

# Real entry points of the app, besides every `review_api.cmd_*`.
ENTRY_POINTS = ("harm_library_batch_v1:process_track", "analyze_new_library_track_v1:<module>")
