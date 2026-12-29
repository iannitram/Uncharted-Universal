# Uncharted 2 — 20 W AMD Phoenix Handheld Acceptance (`#77`)

See [../handheld-acceptance.md](../handheld-acceptance.md) for the `playthrough.jsonl` schema (`assertions`, `avg_fps`, `save_roundtrip_ok`) and M1–M5 criteria.

## Target Profile

- Device: AMD Phoenix handheld, 20 W APU limit, SteamOS Game Mode
- Refresh targets: 30 Hz (steady 30 FPS) and 60 Hz (57–60 FPS)
- Hardware verification status: `needs-owner-device`

## Blocker Resolution Checklist

- [ ] `#63` — Verified no fatal progression stop on handheld profile
- [ ] `#64` — Verified frame pacing and no view-blocking rendering artifacts
- [ ] `#109` — Verified chapter streaming transitions complete cleanly without stalls
- [ ] Chapter 21 progresses cleanly without streaming assertion abort (`SPEC.md` M2)
- [ ] Chapter 22 Monastery sniper/tower gate-hold verification (`#430`)
- [ ] 30-minute soak records `avg_fps` within target band at 20 W

## Chapter & Save-Reload Checklist

- [ ] Chapters 1–5 complete, `save_reload` verified
- [ ] Chapters 6–12 complete, `save_reload` verified
- [ ] Chapters 13–20 (including train sequence) complete, `save_reload` verified
- [ ] Chapters 21–26 + credits complete, `save_reload` verified
- [ ] `playthrough.jsonl` attached to release verification notes (redacted, zero game data)
