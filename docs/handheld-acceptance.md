# 20 W AMD Phoenix Handheld Acceptance Harness (M1–M5, #77, #78)

This document defines the repeatable acceptance harness for **Uncharted 1, 2, and 3** on the **20 W AMD Phoenix** handheld target (SteamOS Game Mode, 30 Hz and 60 Hz profiles).

## Telemetry Format (`playthrough.jsonl`)

Every acceptance run records one JSON object per line in `playthrough.jsonl` (`#170`):

- `game`: `"u1"`, `"u2"`, or `"u3"`
- `chapter`: integer chapter index (1-based)
- `event`: `"chapter_start"`, `"chapter_complete"`, `"save_reload"`, `"soak_sample"`, `"blocker"`, or `"credits"`
- `avg_fps`: measured average frame rate over the segment
- `assertions`: list of assertion results (`{"id": "...", "ok": true|false, "note": "..."}`)
- `power_w`: sustained APU power target (`20`)
- `refresh_hz`: `30` or `60`
- `save_roundtrip_ok`: boolean confirming save, quit, restart, and load integrity

## Pass Criteria (`SPEC.md` M1–M5)

1. **Full playthrough (M1–M3):** every chapter completes through credits with no crash or hang.
2. **Save-reload verification (M4):** save, quit, restart, and reload succeed cleanly on every title and across game switches.
3. **Power & frame rate (M5):** 20 W holds; 30 Hz maintains steady 30 FPS and 60 Hz holds 57–60 FPS over a 30-minute soak per game.
4. **No game data (M9):** logs contain only redacted metrics and chapter indices—never game assets, paths, or retail title IDs.

## Tracked Blockers

| Issue | Scope | Status / Acceptance Check |
|---|---|---|
| `#63` | U2 handheld progression/assertion | Tracked in [acceptance/u2-handheld.md](acceptance/u2-handheld.md) |
| `#64` | U2/U3 handheld graphics/pacing | Tracked in [acceptance/u2-handheld.md](acceptance/u2-handheld.md) and [acceptance/u3-handheld.md](acceptance/u3-handheld.md) |
| `#109` | U2 chapter transition/streaming check | Tracked in [acceptance/u2-handheld.md](acceptance/u2-handheld.md) |
| `#111` | U3 video/audio sync & rendering | Tracked in [acceptance/u3-handheld.md](acceptance/u3-handheld.md) |
| `#112` | U3 handheld soak & save-reload | Tracked in [acceptance/u3-handheld.md](acceptance/u3-handheld.md) |

## Per-Game Checklists

- **Uncharted 1:** [playthrough-u1.md](playthrough-u1.md)
- **Uncharted 2:** [acceptance/u2-handheld.md](acceptance/u2-handheld.md)
- **Uncharted 3:** [acceptance/u3-handheld.md](acceptance/u3-handheld.md)
