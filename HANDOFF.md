# Uncharted-Universal Handoff (2026-12-15)

## Hard Rules (Must Follow)
1. **No game data:** Never commit game data, dumps, extracted assets, keys, firmware, or offsets.
2. **Privacy:** Never write the owner's personal first or last name anywhere; always write `"the owner"`.
3. **Branch safety:** Never push to `main`, merge, force-push someone else's branch, or delete branches.
4. **Protected files:** Do not edit `SPEC.md` or `.github/workflows/`; never add secrets.
5. **Licensing:** Preserve `GPL-2.0-only` licence headers.

---

## Where We Are

**Repository:** `https://github.com/iannitram/Uncharted-Universal` (`main` @ `963ad6d6b4fc1b8b9658302cc1e691619a7ec9c4`)

All **11 `gemini/*` branches** from the 2026-12-15 audit and Wave 1 build have been committed, reviewed by Carbon (`VERDICT: PASS`), and pushed to GitHub. **No Pull Requests have been opened yet.**

### 1. Audit, Maps, Teaching Comments & Problem Register (`gemini/audit-2026-12-15`)
- **Pushed SHA:** `66e54c6b8fb10c5b014d9255ee398d018bc5c414` (Carbon `VERDICT: PASS d6b62e1c385bb22354e47493bee779e4b3a379fe`)
- **Phase 1 — Audit:** `docs/audits/2026-12-15-gemini-audit.md` (203 verified `file:line` citations).
- **Phase 2 — Code Map & Roadmap:** `docs/code-map.md` (473 rows) + `ROADMAP.md` (262 lines).
- **Phase 3 — Teaching Comments:** `471` source/test headers + `25/25` `Why:` comments + `9/9` vendored entry headers (comments-only).
- **Phase 4 — Problem Register:** `docs/audits/2026-12-15-problems.md` (`P-01`–`P-23`; Part A newly filed `#1024`–`#1032`, Part B open `#634`–`#1023`).

### 2. Wave 1 Build Branches (10 Branches — All Pushed, Carbon `VERDICT: PASS`, No PRs Yet)

| Branch | Pushed SHA | Commits | Issues | Summary |
| :--- | :--- | :--- | :--- | :--- |
| `gemini/696-cli-setup-hub-and-apprun` | `4f75a427e47334afa97a521d2f726acfd7835bce` | `487026c`, `0d8a4a7` | `#696`–`#699`, `#861`, `#907`, `#1030` | CLI arg handling, setup `Ctx`/`UUHUB1`, default hub feature, port 47210, AppRun forwarding |
| `gemini/700-core-easy-fixes` | `e8c6710ee99c6fd5f5ef6da006b656e3f0ff4437` | `e21b7ae`, `b48ab2b` | `#700`–`#706`, `#710` | Dump/hub/language/settings/link/patches/playtest/trophies |
| `gemini/707-prepare-fixes` | `e63bd550b313dc95c81161ac6ca54f8787e4aacf` | `a0d75de`, `7d3130b` | `#707`, `#869` | ELF header bounds, stale outputs, `CUSA02826`, Uncharted resource scan |
| `gemini/716-runtime-easy-fixes` | `8770a9b58d6d650c085d5018b1a2e974f78ed178` | `efbb946`, `8bb7fef` | `#716`, `#717`, `#719`, `#724`, `#727` | Display movie slots, fiber claim order, sleep timer, PlayGo, `utc_offset` |
| `gemini/1024-hermetic-apprun-tests` | `94a0c10798549c8b93b83ed4549c51893ca4afe4` | `76a8451`, `a8e5d7c` | `#1024` | Hermetic `getconf` + glibc 2.36 refusal test |
| `gemini/1025-cpu-patch-before-red-zone` | `0d0b8a2dd9541459b5552738505217cdd9ba70a9` | `2cff781`, `93d28fb` | `#1025` | `cpu_patch_image` before `red_zone_patch` |
| `gemini/1026-benchmark-quit-codes` | `f4aa52379e6d2746006de38b25c7e974074d6c87` | `cafa0ca`, `a58f8c8` | `#1026` | Skip benchmark crash hook on clean `0` and LoadExec `101` quit |
| `gemini/1027-about-screen-patches` | `bea82c952c7d5d710e9527d69c187e92bdae3189` | `7fe421c`, `b2a956a` | `#1027` | Load prepared game patches for About screen |
| `gemini/1028-live-frame-timing-and-dref-asserts` | `d290bf3202055a79d91086d50fdd0116666edf3f` | `712feba`, `a262c0a` | `#1028`, `#634` | Live `SetFrameTiming` updates + `-UNDEBUG` on `image-sample-dref-grad-test` |
| `gemini/1029-dirent64-offset-19` | `3ce3103ce90f01e48ca223a4d0938c41eaaaa35f` | `8c9818f`, `229818f` | `#1029` | Read `getdents64` `d_name` at kernel offset 19 |

---

## What's Left

### Immediate Next Steps
1. **Open PRs & Post Reviews:** Open Pull Requests against `main`, apply labels, and post Carbon review verdicts for all 11 pushed `gemini/*` branches.
2. **Blocked `2026-12-15` Issue:** `#1031` (`StereoAnaglyph` red/cyan composition — blocked on `#784`).

### Remaining Open 1.0 Issues (per `ROADMAP.md` & `docs/audits/2026-12-15-problems.md`)
- **Stage 0 / CI & Verification:** `#821`, `#833`, `#849`, `#859`, `#860`, `#885`, `#887`, `#889`–`#892`, `#898`, `#903`, `#904`, `#908`, `#909`, `#913`.
- **Stage 1 / Core Wiring:** `#862`, `#865`–`#868`, `#870`–`#872`.
- **Stage 2 / Launcher & Packaging:** `#639`, `#641`, `#642`, `#664`, `#669`–`#672`, `#674`, `#675`, `#685`, `#686`, `#688`–`#690`, `#703`, `#780`, `#803`, `#856`, `#857`, `#864`, `#882`, `#896`, `#902`.
- **Stage 3 / Runtime & M20/M21:** `#619` (`src/` deletion), `#784`, `#863`, `#876`, `#877`, `#879`–`#881`, `#883`, `#897`, `#899`, `#910`–`#912`, plus `needs-owner-device` checks on `#432`–`#436`, `#438`, `#439`.
- **Stage 4 / Hubs:** `#905` (end-to-end hub `shaders/` + `shader_preload`).
- **Stage 5 / SteamOS & Campaign:** `#63`, `#64`, `#77`, `#78`, `#108`, `#109`, `#111`, `#112`, `#128`–`#130`, `#140`, `#144`, `#153`–`#155`, `#160`, `#165`, `#168`–`#170`, `#175`, `#592`, `#667`, `#668`, `5.01`, `5.02`.
- **Stage 6 / Windows:** `6.02` (1h/game playthroughs) + remaining UI/launcher fixes.
- **Stage 8 / Apple 1.0:** `#396`, `#408` (Route A Metal sparse-arena/renderer), `#409` (iOS `.ipa` + Mac app), `#410`, `#441`, `#523`, `#858`, `#873`, `#874`, etc.
- **Stage 9 / Save-Relay 1.0:** `#163`, `#251`, `#252`, `#440`, `9.02` (cross-device round-trip).

### 1.x / Post-1.0 & Owner Approvals
- **1.x / After 1.0:** Stage 7 Android (`#250`, `#536`, `#620`, `#851`–`#855`, `#895`, `#1032` Android `SharedTokenProvider`/Keystore/`Relay.pushSaves`), `8.08`–`8.10`, `#158`, `#167`.
- **Owner Approvals Needed:** SPEC M11/M12/M15/M16/M17/M18 re-approval, plus `needs-owner-device` physical device tests.
