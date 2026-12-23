# SPDX-License-Identifier: GPL-2.0-only
# Teaching guide — What it does: Audits Wave 76 Wave 5 repo invariants for continue-screen, M21, APK drift, l10n, updater, and Android pkg.
# How it fits: Read-only stdlib checker covering issues 832, 940, 915, 882, 872, 855, and 854 for CI and local verification.
# What to read next: tests/test_wave76_mods_docs_m21_apk_drift_l10n_m19_and_android_pkg.py.
"""Wave 76 Wave 5 repository invariant auditor."""

from __future__ import annotations

import argparse
import json
from pathlib import Path
from typing import Any

WAVE = 76
ISSUES = (832, 940, 915, 882, 872, 855, 854)
LOCALES = ("de", "es", "fr", "it", "ja", "pt", "zh-CN")

TOKEN_RULES: tuple[tuple[int, str, tuple[str, ...]], ...] = (
    (832, "docs/continue-screen.md", (
        "# The Continue screen brief: Uncharted 1, 2 and 3", "## Save card fields",
        "## Actions", "## Controller path, all states", "<data>/input.ini",
        "mouse_raw", "mouse_aim_sensitivity", "BB_SAVEDATA_DIRS",
    )),
    (832, "app/ui/app.slint", ("FocusButton", "GameStrip", "SavesRow", "Prompt")),
    (940, "crates/runtime/src/display.rs", ("ResizeMonitor", "uncharted_runtime_safe_area", "uncharted_runtime_display_fov")),
    (940, "crates/core/src/aspect.rs", ("pub fn render_size(",)),
    (940, "crates/core/src/render_size.rs", ("pub fn to_byte_write(", "Error::RenderSize")),
    (915, "android/apk/src/game.rs", ("pub const fn key(",)),
    (915, "android/apk/AndroidManifest.xml.in", ("<manifest", 'package="@PACKAGE_NAME@"', "<application", "<activity")),
    (915, "crates/core/src/games.rs", ("pub fn key(", "Uncharted")),
    (882, "app/src/lang.rs", ("LC_MESSAGES/uncharted-app.po",)),
    (872, "crates/core/src/update.rs", ("pub struct Updated", "pub fn update(", "backup::backup_saves(", "saves::is_synced(")),
    (872, "crates/cli/src/commands/hub.rs", ("pub fn hub(", "update")),
    (872, "app/src/main.rs", ("hub",)),
    (855, "android/test_save_relay_bridge.cpp", ("int main(", "#include <cassert>")),
    (855, "android/test_save_relay_real.cpp", ("int main(", "#include <cassert>")),
    (855, "android/test_wave17_driver_loader.cpp", ("int main(", "#include <cassert>")),
    (855, "android/driver_loader.h", ("BbAndroidVulkanCaps",)),
    (855, "android/driver_loader.cpp", ("driver_loader.h",)),
    (855, "android/save_relay_bridge.h", ("SaveRelayHttpSink",)),
    (855, "android/save_relay_bridge.cpp", ("save_relay",)),
    (854, "android/scripts/build_apks.sh", ("aapt2", "zipalign", "apksigner")),
    (854, "crates/core/src/hub_android.rs", ("pub fn sha256_file(", "pub fn is_valid_apk_path(")),
)


def _add(findings: list[dict[str, Any]], issue: int, sev: str, rel: str, msg: str) -> None:
    findings.append({"issue": issue, "severity": sev, "path": rel, "message": msg})


def _read(root: Path, rel: str, issue: int, findings: list[dict[str, Any]], req: bool = True) -> str | None:
    p = root / rel
    if not p.is_file():
        if req:
            _add(findings, issue, "error", rel, f"Missing required file: {rel}")
        return None
    try:
        return p.read_text(encoding="utf-8")
    except (OSError, UnicodeDecodeError) as exc:
        _add(findings, issue, "error", rel, f"Read error: {exc}")
        return None


def _req(text: str, tokens: tuple[str, ...], issue: int, rel: str, findings: list[dict[str, Any]]) -> None:
    for tok in tokens:
        if tok not in text:
            _add(findings, issue, "error", rel, f"Missing token: {tok!r}")


def audit_repo(root: Path) -> dict[str, Any]:
    """Run all Wave 76 Wave 5 invariant checks against *root*."""
    root = Path(root)
    findings: list[dict[str, Any]] = []
    cache: dict[str, str | None] = {}

    def get(rel: str, issue: int, req: bool = True) -> str | None:
        if rel not in cache:
            cache[rel] = _read(root, rel, issue, findings, req)
        return cache[rel]

    for issue, rel, tokens in TOKEN_RULES:
        text = get(rel, issue)
        if text is not None:
            _req(text, tokens, issue, rel, findings)

    tr_tok = "@" + "tr("
    ui = cache.get("app/ui/app.slint")
    if ui is not None and ui.count(tr_tok) < 10:
        _add(findings, 882, "error", "app/ui/app.slint", f"Expected >= 10 {tr_tok} calls, got {ui.count(tr_tok)}")

    for loc in LOCALES:
        po_rel = f"app/lang/{loc}/LC_MESSAGES/uncharted-app.po"
        po = get(po_rel, 882)
        if po is not None and po.count("msgid ") < 5:
            _add(findings, 882, "error", po_rel, "Expected >= 5 'msgid ' entries")

    runner_rel = "android/scripts/run_host_cpp_tests.sh"
    runner = get(runner_rel, 855, False)
    if runner is not None:
        _req(runner, ("test_save_relay_bridge.cpp",), 855, runner_rel, findings)

    err_n = sum(1 for f in findings if f["severity"] == "error")
    warn_n = sum(1 for f in findings if f["severity"] == "warning")
    by_issue = {str(i): sum(1 for f in findings if f["issue"] == i) for i in ISSUES}
    return {
        "wave": WAVE, "issues": list(ISSUES), "total_findings": len(findings),
        "error_count": err_n, "warning_count": warn_n, "ok": err_n == 0,
        "clean": not findings, "by_issue": by_issue, "findings": findings,
    }


run_audit = audit_repo


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description="Wave 76 Wave 5 auditor")
    ap.add_argument("--root", "--repo-root", dest="root", default=".")
    ap.add_argument("--json", action="store_true")
    ap.add_argument("--strict", action="store_true")
    args = ap.parse_args(argv)
    rep = audit_repo(Path(args.root))
    if args.json:
        print(json.dumps(rep, indent=2))
    else:
        print(f"Wave {WAVE} ({'OK' if rep['ok'] else 'FAIL'}): {rep['error_count']} errors, {rep['warning_count']} warnings")
        for f in rep["findings"]:
            print(f"  [{f['severity']}] #{f['issue']} {f['path']}: {f['message']}")
    return 1 if rep["error_count"] > 0 or (args.strict and not rep["clean"]) else 0


if __name__ == "__main__":
    raise SystemExit(main())
