"""Unit and integration tests for WinOptimizer rules, planner, safety gates, and changelog."""

from __future__ import annotations

import tempfile
import unittest
from pathlib import Path

from winoptimizer.changelog import ChangeLogStore
from winoptimizer.diagnostics import format_phase1_report, load_snapshot
from winoptimizer.planner import build_plan, classify_hardware, format_phase2_plan
from winoptimizer.safety import apply_change_command

PROJECT_ROOT = Path(__file__).resolve().parent.parent
FIXTURES = PROJECT_ROOT / "eval" / "fixtures"


class TestWinOptimizer(unittest.TestCase):
    def test_legacy_laptop_tier_and_plan(self) -> None:
        snap = load_snapshot(FIXTURES / "legacy_laptop.json")
        hp = classify_hardware(snap)
        self.assertEqual(hp.tier, "legacy")
        self.assertEqual(hp.form_factor, "laptop")

        plan = build_plan(snap)
        change_ids = [c.id for c in plan.changes]
        self.assertIn("disable_ui_transparency", change_ids)
        self.assertIn("throttle_defender_scan_cpu", change_ids)
        self.assertIn("cage_wsl_memory", change_ids)
        self.assertIn("set_laptop_balanced", change_ids)

        # Verify strictly descending impact order
        scores = [c.impact_score for c in plan.changes]
        self.assertEqual(scores, sorted(scores, reverse=True))

    def test_modern_desktop_tier_and_plan(self) -> None:
        snap = load_snapshot(FIXTURES / "modern_desktop.json")
        hp = classify_hardware(snap)
        self.assertEqual(hp.tier, "modern")
        self.assertEqual(hp.form_factor, "desktop")

        plan = build_plan(snap)
        change_ids = [c.id for c in plan.changes]
        self.assertIn("set_desktop_high_performance", change_ids)
        self.assertIn("disable_diagtrack_telemetry", change_ids)
        self.assertIn("nvme_ssd_retrim", change_ids)
        self.assertNotIn("disable_ui_transparency", change_ids)
        self.assertNotIn("throttle_defender_scan_cpu", change_ids)

    def test_degraded_disk_is_top_critical_finding(self) -> None:
        snap = load_snapshot(FIXTURES / "degraded_disk_edge_case.json")
        plan = build_plan(snap)
        self.assertGreater(len(plan.findings), 0)
        self.assertEqual(plan.findings[0].severity, "critical")
        self.assertEqual(plan.changes[0].id, "check_disk_health_readonly")
        self.assertTrue(plan.changes[0].manual_only)

    def test_phase1_and_phase2_formatters(self) -> None:
        snap = load_snapshot(FIXTURES / "legacy_laptop.json")
        p1 = format_phase1_report(snap)
        self.assertIn("NOT a live reading", p1)
        self.assertIn("LEGACY-LAPTOP-01", p1)

        p2 = format_phase2_plan(build_plan(snap))
        self.assertIn("LEGACY (LAPTOP)", p2)
        self.assertIn("Undo PS", p2)

    def test_changelog_apply_feedback_and_revert_lifecycle(self) -> None:
        snap = load_snapshot(FIXTURES / "legacy_laptop.json")
        plan = build_plan(snap)
        target = next(c for c in plan.changes if c.id == "disable_ui_transparency")

        with tempfile.TemporaryDirectory() as tmp:
            store = ChangeLogStore(Path(tmp))
            rec = store.add_record(
                computer_name=snap.computer_name,
                change=target,
                status="applied",
                restore_point_status="CREATED: WinOptimizer_test",
                original_state="1",
                apply_output="UI transparency disabled (EnableTransparency=0).",
                before_metrics={"ram_free_gb": 1.4},
            )
            self.assertEqual(len(store.load_records()), 1)
            self.assertTrue(store.md_path.exists())

            store.update_feedback(rec.record_id, "helped", "Snappier alt-tab")
            loaded = store.get_record(rec.record_id)
            assert loaded is not None
            self.assertEqual(loaded.user_feedback, "helped")

            store.mark_reverted(rec.record_id, "UI transparency restored (EnableTransparency=1).", "User preferred blur")
            reverted = store.get_record(rec.record_id)
            assert reverted is not None
            self.assertEqual(reverted.status, "reverted")
            self.assertEqual(reverted.user_feedback, "reverted")

            summary = store.format_summary()
            self.assertIn("Reverted: 1", summary)
            self.assertIn("User preferred blur", summary)

    def test_dry_run_apply_does_not_mutate(self) -> None:
        snap = load_snapshot(FIXTURES / "legacy_laptop.json")
        plan = build_plan(snap)
        target = plan.changes[0]
        ok, out = apply_change_command(target, dry_run=True)
        self.assertTrue(ok)
        self.assertIn("DRY_RUN", out)

    def test_incomplete_telemetry_refuses_to_guess_tier(self) -> None:
        snap = load_snapshot(FIXTURES / "legacy_laptop.json")
        snap.cpu_cores = 0
        snap.ram_total_gb = 0.0
        snap.ram_free_gb = 0.0
        plan = build_plan(snap)
        self.assertEqual(plan.hardware_profile.tier, "unknown")
        self.assertTrue(any("Incomplete WMI/CIM telemetry" in w for w in plan.warnings))
        self.assertFalse(any(f.id == "finding_ram_pressure" for f in plan.findings))


if __name__ == "__main__":
    unittest.main()
