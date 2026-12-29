# Uncharted 3 — 20 W AMD Phoenix Handheld Acceptance (`#78`)

See [../handheld-acceptance.md](../handheld-acceptance.md) for the `playthrough.jsonl` schema (`assertions`, `avg_fps`, `save_roundtrip_ok`) and M1–M5 criteria.

## Target Profile

- Device: AMD Phoenix handheld, 20 W APU limit, SteamOS Game Mode
- Refresh targets: 30 Hz (steady 30 FPS) and 60 Hz (57–60 FPS)
- Hardware verification status: `needs-owner-device`

## Blocker Resolution Checklist

- [ ] `#64` — Verified frame pacing and no view-blocking corruption
- [ ] `#111` — Verified pre-rendered videos stay in sync with audio (Videodec2 + audio pacing)
- [ ] `#112` — Verified 30-minute soak completes at 20 W with save-reload intact
- [ ] Verified lighting/geometry stability (no flickering or missing shadows/foliage)

## Chapter & Save-Reload Checklist

- [ ] Chapters 1–6 complete, `save_reload` verified
- [ ] Chapters 7–13 complete, `save_reload` verified
- [ ] Chapters 14–18 complete, `save_reload` verified
- [ ] Chapters 19–22 + credits complete, `save_reload` verified
- [ ] `playthrough.jsonl` attached to release verification notes (redacted, zero game data)
