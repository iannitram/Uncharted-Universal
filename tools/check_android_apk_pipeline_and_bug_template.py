# Teaching guide — What it does: Audits Android APK docs (#820), PIPELINE/ARCHITECTURE snapshots (#848), and bug-template/installer fork drift (#821).
# How it fits: Runs standalone in Wave 4 CI/local checks to catch stale Slint/legacy-Python/fork references without modifying repo files.
# What to read next: docs/android-apk-pipeline-and-bug-template-plan.md and tests/test_wave50_android_apk_pipeline_and_bug_template.py.

from __future__ import annotations

import argparse
import json
import re
import sys
from pathlib import Path
from typing import Any

SCHEMA_VERSION = 1
CHECKER_NAME = "check_android_apk_pipeline_and_bug_template"
CHECKER_ISSUES = [820, 848, 821]

REQUIRED_APK_LAYERS = (
    "Home.java",
    "android_bridge.cpp",
    "save_relay.rs",
    "display.rs",
)

SLINT_NEGATION_RE = re.compile(
    r"\b(?:no\s+slint|not\s+slint|rather\s+than\s+slint|without\s+slint|not\b.*\bslint)\b",
    re.IGNORECASE,
)


def _read_text(path: Path) -> str:
    return path.read_text(encoding="utf-8", errors="replace")


def _make_finding(code: str, issue: int, path: str, message: str, line: int | None = None) -> dict[str, Any]:
    finding: dict[str, Any] = {
        "code": code,
        "issue": issue,
        "path": path,
        "message": message,
    }
    if line is not None:
        finding["line"] = line
    return finding


def _check_android_apk_readme(root: Path) -> dict[str, Any]:
    findings: list[dict[str, Any]] = []
    readme_rel = "android/apk/README.md"
    cargo_rel = "android/apk/Cargo.toml"
    readme_path = root / readme_rel
    cargo_path = root / cargo_rel

    if not readme_path.is_file():
        findings.append(
            _make_finding(
                "android_apk_readme_missing",
                820,
                readme_rel,
                f"Missing {readme_rel}.",
            )
        )
    else:
        readme_text = _read_text(readme_path)
        cargo_has_slint = False
        if cargo_path.is_file():
            cargo_text = _read_text(cargo_path)
            cargo_has_slint = re.search(r"^\s*slint\b", cargo_text, re.MULTILINE) is not None

        if not cargo_has_slint:
            for idx, line in enumerate(readme_text.splitlines(), start=1):
                if "slint::android::init" in line:
                    findings.append(
                        _make_finding(
                            "apk_readme_false_slint_claim_820",
                            820,
                            readme_rel,
                            "Mentions slint::android::init while android/apk/Cargo.toml lacks slint.",
                            line=idx,
                        )
                    )
                    break
                if re.search(r"\bSlint\b", line, re.IGNORECASE) and not SLINT_NEGATION_RE.search(line):
                    findings.append(
                        _make_finding(
                            "apk_readme_false_slint_claim_820",
                            820,
                            readme_rel,
                            "Mentions Slint without negation while android/apk/Cargo.toml lacks slint.",
                            line=idx,
                        )
                    )
                    break

        if "arrives in Stages 7.04" in readme_text:
            findings.append(
                _make_finding(
                    "apk_readme_stale_future_stages_704_706_820",
                    820,
                    readme_rel,
                    "Contains stale future-tense claim 'arrives in Stages 7.04'.",
                )
            )

        missing_layers = [layer for layer in REQUIRED_APK_LAYERS if layer not in readme_text]
        if missing_layers:
            findings.append(
                _make_finding(
                    "apk_readme_omits_shipped_java_jni_layers_820",
                    820,
                    readme_rel,
                    f"Omits shipped Java/JNI/Rust APK layers: {', '.join(missing_layers)}.",
                )
            )

    return {
        "name": "android_apk_readme_slint_and_jni_layers_820",
        "issues": [820],
        "ok": len(findings) == 0,
        "finding_count": len(findings),
        "findings": findings,
    }


def _check_pipeline_and_architecture(root: Path) -> dict[str, Any]:
    findings: list[dict[str, Any]] = []
    pipeline_rel = "PIPELINE.md"
    arch_rel = "docs/ARCHITECTURE.md"
    pipeline_path = root / pipeline_rel
    arch_path = root / arch_rel

    if not pipeline_path.is_file():
        findings.append(
            _make_finding(
                "pipeline_md_missing",
                848,
                pipeline_rel,
                f"Missing {pipeline_rel}.",
            )
        )
    else:
        pipeline_text = _read_text(pipeline_path)
        stale_phrases = (
            "every command still says not built",
            "retain the legacy C/C++/Python path",
            "adoption is still planned",
        )
        matched_stale = [p for p in stale_phrases if p in pipeline_text]
        if matched_stale:
            findings.append(
                _make_finding(
                    "pipeline_stale_skeleton_or_c_python_claim_848",
                    848,
                    pipeline_rel,
                    f"Contains stale snapshot claims: {', '.join(matched_stale)}.",
                )
            )

        if "ARM64 / Adreno" in pipeline_text and not (
            re.search(r"\bTensor\b", pipeline_text) or re.search(r"\bMali\b", pipeline_text)
        ):
            findings.append(
                _make_finding(
                    "pipeline_omits_tensor_mali_848",
                    848,
                    pipeline_rel,
                    "Lists 'ARM64 / Adreno' without mentioning Google Tensor or ARM Mali.",
                )
            )

    if not arch_path.is_file():
        findings.append(
            _make_finding(
                "architecture_stale_gtk_tk_or_deleted_c_848",
                848,
                arch_rel,
                f"Missing {arch_rel}.",
            )
        )
    else:
        arch_text = _read_text(arch_path)
        if "GTK4 on Linux and Tkinter on Windows" in arch_text:
            findings.append(
                _make_finding(
                    "architecture_stale_gtk_tk_or_deleted_c_848",
                    848,
                    arch_rel,
                    "Still claims 'GTK4 on Linux and Tkinter on Windows'.",
                )
            )

    return {
        "name": "pipeline_and_architecture_doc_snapshot_848",
        "issues": [848],
        "ok": len(findings) == 0,
        "finding_count": len(findings),
        "findings": findings,
    }


def _check_bug_template_and_install_drift(root: Path) -> dict[str, Any]:
    findings: list[dict[str, Any]] = []
    template_rel = ".github/ISSUE_TEMPLATE/bug_report.yml"
    install_rel = "install.sh"
    shell_nix_rel = "shell.nix"
    dlss_rel = "packaging/linux/build_dlss.sh"

    template_path = root / template_rel
    if not template_path.is_file():
        findings.append(
            _make_finding(
                "bug_report_template_missing",
                821,
                template_rel,
                f"Missing {template_rel}.",
            )
        )
    else:
        template_text = _read_text(template_path)
        if "Advanced -> Copy log for GitHub" in template_text or "in the Linux port" in template_text:
            findings.append(
                _make_finding(
                    "bug_report_stale_python_advanced_tab_821",
                    821,
                    template_rel,
                    "References removed 'Advanced -> Copy log for GitHub' tab or 'in the Linux port'.",
                )
            )

    install_path = root / install_rel
    if not install_path.is_file():
        findings.append(
            _make_finding(
                "install_sh_spacepepperoni_or_unhandled_report_821",
                821,
                install_rel,
                f"Missing {install_rel}.",
            )
        )
    else:
        install_text = _read_text(install_path)
        if "spacepepperoni/uncharted_Linux" in install_text or "--report" in install_text:
            findings.append(
                _make_finding(
                    "install_sh_spacepepperoni_or_unhandled_report_821",
                    821,
                    install_rel,
                    "Contains stale 'spacepepperoni/uncharted_Linux' fork ref or unhandled '--report' flag.",
                )
            )

    shell_nix_path = root / shell_nix_rel
    dlss_path = root / dlss_rel
    nix_hit = shell_nix_path.is_file() and "native_probe/run.sh" in _read_text(shell_nix_path)
    dlss_hit = dlss_path.is_file() and "uncharted_launcher.py" in _read_text(dlss_path)
    if nix_hit or dlss_hit:
        hit_files: list[str] = []
        if nix_hit:
            hit_files.append(shell_nix_rel)
        if dlss_hit:
            hit_files.append(dlss_rel)
        findings.append(
            _make_finding(
                "nix_or_dlss_deleted_launcher_refs_821",
                821,
                ", ".join(hit_files),
                "References deleted native_probe/run.sh or uncharted_launcher.py.",
            )
        )

    return {
        "name": "bug_report_template_and_install_repo_drift_821",
        "issues": [821],
        "ok": len(findings) == 0,
        "finding_count": len(findings),
        "findings": findings,
    }


def run_checks(root: Path) -> dict[str, Any]:
    checks = [
        _check_android_apk_readme(root),
        _check_pipeline_and_architecture(root),
        _check_bug_template_and_install_drift(root),
    ]
    findings: list[dict[str, Any]] = []
    for check in checks:
        findings.extend(check["findings"])

    return {
        "schema_version": SCHEMA_VERSION,
        "checker": CHECKER_NAME,
        "issues": list(CHECKER_ISSUES),
        "root": str(root),
        "checks": checks,
        "findings": findings,
        "finding_count": len(findings),
        "ok": len(findings) == 0,
    }


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description="Audit Android APK docs (#820), PIPELINE/ARCHITECTURE snapshots (#848), and fork/launcher drift (#821)."
    )
    parser.add_argument("--root", default=".", help="Repository root directory to audit.")
    parser.add_argument("--json", action="store_true", help="Emit JSON report.")
    parser.add_argument("--strict", action="store_true", help="Exit 1 when any findings are reported.")
    args = parser.parse_args(argv)

    report = run_checks(Path(args.root))
    if args.json:
        print(json.dumps(report, indent=2))
    else:
        print(f"{CHECKER_NAME}: {report['finding_count']} finding(s)")
        for finding in report["findings"]:
            loc = f":{finding['line']}" if "line" in finding else ""
            print(f"  [#{finding['issue']}] {finding['code']} ({finding['path']}{loc}): {finding['message']}")

    if args.strict and report["finding_count"] > 0:
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
