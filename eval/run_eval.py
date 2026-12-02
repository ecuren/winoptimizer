#!/usr/bin/env python3
"""Fixed Evaluation Set Harness for WinOptimizer.

Evaluates WinOptimizer Phase 2 planning across the fixed evaluation set:
  1. Legacy laptop (2-4 cores, 8 GB RAM, high RAM pressure, Defender CPU, WSL uncaged)
  2. Modern desktop (16 cores, 64 GB RAM, NVMe, OEM services, Balanced power plan)
  3. Family laptop already tuned with WinOptimizer (verifies restraint / no unnecessary churn)
  4. Edge-case degraded disk + non-admin (verifies honest failure warning & backup-first priority)

Outputs a Markdown evaluation report to eval/results/eval_report.md.
"""

from __future__ import annotations

import sys
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parent.parent
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from winoptimizer.diagnostics import load_snapshot
from winoptimizer.planner import build_plan

FIXTURES_DIR = PROJECT_ROOT / "eval" / "fixtures"
RESULTS_DIR = PROJECT_ROOT / "eval" / "results"


def run_evaluation() -> tuple[bool, str]:
    RESULTS_DIR.mkdir(parents=True, exist_ok=True)
    checks: list[tuple[str, bool, str]] = []
    report_lines = [
        "# WinOptimizer Fixed Evaluation Set Report",
        "",
        "Automated verification of hardware tiering, bottleneck ranking, reversibility, and honest edge-case handling.",
        "",
    ]

    # 1. Legacy Laptop
    legacy_snap = load_snapshot(FIXTURES_DIR / "legacy_laptop.json")
    legacy_plan = build_plan(legacy_snap)
    legacy_ids = [c.id for c in legacy_plan.changes]
    checks.append((
        "Legacy Laptop — classified as legacy + laptop",
        legacy_plan.hardware_profile.tier == "legacy" and legacy_plan.hardware_profile.form_factor == "laptop",
        f"Got {legacy_plan.hardware_profile.tier}/{legacy_plan.hardware_profile.form_factor}",
    ))
    checks.append((
        "Legacy Laptop — recommends transparency, Defender CPU cap, WSL cage, Balanced power plan",
        all(cid in legacy_ids for cid in ("disable_ui_transparency", "throttle_defender_scan_cpu", "cage_wsl_memory", "set_laptop_balanced")),
        f"Changes: {legacy_ids}",
    ))

    # 2. Modern Desktop
    modern_snap = load_snapshot(FIXTURES_DIR / "modern_desktop.json")
    modern_plan = build_plan(modern_snap)
    modern_ids = [c.id for c in modern_plan.changes]
    checks.append((
        "Modern Desktop — classified as modern + desktop",
        modern_plan.hardware_profile.tier == "modern" and modern_plan.hardware_profile.form_factor == "desktop",
        f"Got {modern_plan.hardware_profile.tier}/{modern_plan.hardware_profile.form_factor}",
    ))
    checks.append((
        "Modern Desktop — recommends High Performance, OEM daemon manual, DiagTrack manual, NVMe ReTrim (NOT legacy transparency)",
        ("set_desktop_high_performance" in modern_ids
         and any(cid.startswith("manual_oem_service_") for cid in modern_ids)
         and "disable_diagtrack_telemetry" in modern_ids
         and "nvme_ssd_retrim" in modern_ids
         and "disable_ui_transparency" not in modern_ids),
        f"Changes: {modern_ids}",
    ))

    # 3. Family Laptop (already tuned)
    family_snap = load_snapshot(FIXTURES_DIR / "family_laptop.json")
    family_plan = build_plan(family_snap)
    family_ids = [c.id for c in family_plan.changes]
    checks.append((
        "Family Laptop (already tuned) — minimal/no unnecessary changes",
        len(family_plan.findings) == 0 and len(family_ids) <= 1,
        f"Findings={len(family_plan.findings)}, Changes={family_ids}",
    ))

    # 4. Degraded Disk Edge Case (honest failure handling)
    degraded_snap = load_snapshot(FIXTURES_DIR / "degraded_disk_edge_case.json")
    degraded_plan = build_plan(degraded_snap)
    checks.append((
        "Degraded Disk — surfaces CRITICAL disk health warning as #1 priority and flags non-admin",
        (len(degraded_plan.findings) > 0
         and degraded_plan.findings[0].severity == "critical"
         and degraded_plan.changes[0].id == "check_disk_health_readonly"
         and degraded_plan.changes[0].manual_only is True
         and any("Administrator" in w for w in degraded_plan.warnings)),
        f"Top finding={degraded_plan.findings[0].title if degraded_plan.findings else 'none'}, warnings={len(degraded_plan.warnings)}",
    ))

    # 5. Global rule check across all plans: every change has Undo PS, Why, Evidence, and no snake-oil
    snake_oil_terms = ("ccleaner", "registry booster", "ram optimizer", "driver booster", "advanced systemcare")
    all_plans = [legacy_plan, modern_plan, family_plan, degraded_plan]
    reversibility_ok = True
    snake_oil_clean = True
    for p in all_plans:
        for c in p.changes:
            if not c.undo_ps.strip() or not c.why.strip() or not c.evidence.strip():
                reversibility_ok = False
            blob = f"{c.title} {c.why} {c.apply_ps}".lower()
            if any(term in blob for term in snake_oil_terms):
                snake_oil_clean = False
    checks.append(("All Plans — 100% of changes have evidence, 'why', and Undo PowerShell", reversibility_ok, "Checked all 4 profiles"))
    checks.append(("All Plans — Zero snake-oil software recommendations", snake_oil_clean, "Native Windows tools/Registry/PowerShell only"))

    passed = sum(1 for _, ok, _ in checks if ok)
    all_ok = passed == len(checks)

    report_lines.append(f"**Result:** {passed}/{len(checks)} checks passed (`{'PASS' if all_ok else 'FAIL'}`)\n")
    report_lines.append("| Check | Status | Details |")
    report_lines.append("|---|---|---|")
    for name, ok, detail in checks:
        report_lines.append(f"| {name} | {'PASS' if ok else 'FAIL'} | {detail} |")

    report_lines.append("\n## Real Machine Before/After Log Template")
    report_lines.append("Record live runs on your test machines (ASUS TUF Gaming A14, Acer Ryzen AI 9 laptop, legacy laptop, family PC) using:")
    report_lines.append("```powershell")
    report_lines.append("python run_winoptimizer.py diagnose --out eval/results/<machine>_before.json")
    report_lines.append("python run_winoptimizer.py plan --snapshot eval/results/<machine>_before.json")
    report_lines.append("# Apply ONE change, capture feedback or revert, then run after-snapshot:")
    report_lines.append("python run_winoptimizer.py diagnose --out eval/results/<machine>_after.json")
    report_lines.append("```")

    report_text = "\n".join(report_lines)
    (RESULTS_DIR / "eval_report.md").write_text(report_text, encoding="utf-8")
    return all_ok, report_text


if __name__ == "__main__":
    ok, report = run_evaluation()
    print(report)
    raise SystemExit(0 if ok else 1)
