# Clip Coverage Audit

Find coverage gaps, repeated scenes, and selected-but-excluded clips in a fictional edit plan. This tool checks annotated time ranges, not video files. It never opens media, selects a remedy, recommends driving actions, or decides whether a clip is safe to hand off.

```sh
python coverage_audit.py demo.json
python -m unittest -v
```

The supplied example intentionally exits 1 (BLOCK): four selected clips sum to **14 seconds**, but after excluding a forbidden clip and merging overlaps, only **9 seconds** of the 12-second requested range are covered. Two admitted clips share a scene key; the exact missing interval is `[6000,9000)` ms. Replace `selected_ids` with `["opening","safe-alternative","closing"]` to reproduce PASS.

## Contract

Python 3.10+, standard library only. Give the CLI one UTF-8 JSON file of at most 2,000,000 bytes. See [demo.json](demo.json) for every required field. Unknown fields, duplicate JSON keys, malformed ranges, non-Boolean eligibility and duplicate or unrecognized IDs in handoff arrays are rejected.

- `duration_ms` is a positive integer up to seven days in milliseconds. `version` is integer 1. All ranges use one prealigned source timeline and half-open integer bounds `[start_ms,end_ms)`, with `0 <= start_ms < end_ms <= duration_ms`. Adjacent ranges touch without an uncovered millisecond.
- `clips` is an array of at most 20,000 rows. Required fields are `id`, `scene_key`, `start_ms`, `end_ms` and Boolean `eligible`. Clip IDs are unique; repeated scene keys are intentional input.
- `selected_ids` is the proposed set. `forbidden_ids` is a separate handoff exclusion set of known clip IDs; it overrides eligibility. A selected ineligible or forbidden clip is reported but contributes no coverage. Unknown IDs are input errors rather than silently omitted; preproject policy-denied metadata before exposing a plan.
- `requirements` contains 1–1,000 windows with unique `id`, `start_ms` and `end_ms`. Each is audited independently by intersecting it with the union of admitted selected clip intervals. Nested or overlapping requirements are allowed. Do not add their gap durations together and call the result a unique timeline gap.

An opaque ID is 1–64 ASCII letters, digits, periods, underscores or hyphens, starting with a letter or digit. The JSON output reports the merged `coverage`, unique `covered_ms`, `excluded_selected`, `repeated_scenes` and per-requirement covered milliseconds and exact uncovered `gaps`. Reports retain at most the first 40,000 gap fragments across requirements ordered by ID; counts and milliseconds remain exact and truncation is explicit. The report never claims two scenes are visually identical; it flags repeated declared keys, even when their ranges do not overlap. Unselected and excluded clips do not count as repeated scenes.

Exit 0 means PASS. Exit 1 means BLOCK because of selected exclusions, repeated scene keys or a coverage gap. Exit 2 means invalid/unreadable input and no JSON on stdout. Python callers can use `audit(payload)`, which raises `ValueError` for malformed input. A simple summed-duration baseline in the tests misses exclusions and double-counts overlap; this is a reproducible teaching comparison, not a benchmark against video editors.

This project does not detect scene boundaries or sensitive material, establish authorization, align clocks, process footage, or prove a finished edit matches its plan. It relies on trusted annotations and handoff decisions. Only synthetic metadata is provided. MIT · walker512 · independent project, not a contest entry.
