# Hangar v1 Cross-Platform Achievement Emitter Contract (`Universal-Lib`)

_SPDX-License-Identifier: GPL-2.0-only_

This document defines the cross-platform achievement/trophy emitter contract (**Hangar v1**) used to surface per-game trophies in `uncharted-app` and future universal launchers without embedding game assets or retail identifiers in the repository.

## Event Schema (JSON Lines)

Emitters append one UTF-8 JSON object per unlock event:

```json
{
  "schema": "hangar.achievement.v1",
  "game": "u1",
  "id": "trophy_001",
  "earned_at": "2026-12-28T23:00:00Z",
  "platform": "linux",
  "source": "runtime"
}
```

### Fields

- `schema`: fixed string `"hangar.achievement.v1"`
- `game`: canonical short game ID (`"u1"`, `"u2"`, or `"u3"`)
- `id`: game-local trophy identifier (never a raw retail title ID)
- `earned_at`: RFC 3339 UTC timestamp
- `platform`: `"linux"`, `"windows"`, `"macos"`, or `"android"`
- `source`: `"runtime"` or `"relay_sync"`

## Persistence & Sync Rules

1. **Atomic writes:** persist trophy caches via temp-file + atomic rename (`trophies::write_cache` / `os::write_atomic_file`).
2. **Idempotent merge:** merging events across devices via `save-relay` preserves the earliest `earned_at` timestamp for each `(game, id)` pair.
3. **No game data (M9):** trophy icons and localized titles are extracted locally from the owner's own dump at setup time and are never committed to the repository or release bundles.
