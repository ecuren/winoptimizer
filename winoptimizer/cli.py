"""WinOptimizer CLI — Interactive 3-job agent + subcommands for demos and verification."""

from __future__ import annotations

import argparse
import sys
from pathlib import Path
from typing import Optional

from winoptimizer import __version__
from winoptimizer.changelog import ChangeLogStore, DEFAULT_DATA_DIR
from winoptimizer.diagnostics import (
    format_phase1_report,
    load_snapshot,
    run_live_diagnostic,
    save_snapshot,
)
from winoptimizer.llm import generate_llm_briefing
from winoptimizer.models import ChangeItem, OptimizationPlan, SystemSnapshot
from winoptimizer.planner import build_plan, format_phase2_plan
from winoptimizer.safety import (
    apply_change_command,
    capture_original_state,
    create_restore_point,
    revert_change_command,
)


def _snapshot_metrics(snapshot: SystemSnapshot) -> dict[str, object]:
    return {
        "ram_free_gb": snapshot.ram_free_gb,
        "ram_used_pct": snapshot.ram_used_pct,
        "startup_count": len(snapshot.startup_apps),
        "non_ms_services_count": len(snapshot.non_ms_services),
        "power_plan_name": snapshot.power_plan_name,
    }


def _get_snapshot(snapshot_path: Optional[str], data_dir: Path) -> SystemSnapshot:
    if snapshot_path:
        return load_snapshot(Path(snapshot_path))
    snapshot = run_live_diagnostic()
    save_snapshot(snapshot, data_dir / "latest_snapshot.json")
    return snapshot


def run_interactive_session(
    snapshot_path: Optional[str] = None,
    data_dir: Path = DEFAULT_DATA_DIR,
    dry_run: bool = False,
    use_llm: bool = False,
    allow_without_restore_point: bool = False,
) -> int:
    """Run the full 3-job WinOptimizer interactive session: Diagnose -> Plan -> Apply/Feedback/Revert."""
    store = ChangeLogStore(data_dir)
    print(f"WinOptimizer v{__version__} — Safe, Hardware-Aware Windows 10/11 Optimization Agent")
    print("Job 1: Diagnose first -> Job 2: Prioritized reversible plan -> Job 3: Apply one at a time + Feedback/Revert\n")

    # JOB 1: Diagnose first
    print("[Phase 1] Running read-only Windows diagnostic...")
    snapshot = _get_snapshot(snapshot_path, data_dir)
    print(format_phase1_report(snapshot))

    # JOB 2: Prioritize & plan
    plan = build_plan(snapshot)
    print("\n" + format_phase2_plan(plan))

    if use_llm:
        briefing = generate_llm_briefing(snapshot, plan)
        if briefing:
            print("\n--- LOCAL LLM BRIEFING ---")
            print(briefing)

    actionable = [c for c in plan.changes if not c.manual_only]
    if not actionable:
        print("\nNo automated changes to apply. Review any advisory items above.")
        print("\n" + store.format_summary())
        return 0

    print("\n==================================================================")
    print("PHASE 3 — APPLY ONE CHANGE AT A TIME (WITH RESTORE POINT & FEEDBACK)")
    print("==================================================================")
    proceed = input("Proceed to step-by-step execution? [y/N]: ").strip().lower()
    if proceed not in ("y", "yes"):
        print("No changes applied. You can run any command manually or re-run WinOptimizer anytime.")
        return 0

    # Create System Restore point BEFORE the first change
    print("\n[Safety] Creating Windows System Restore point before first change...")
    rp_ok, rp_status = create_restore_point(dry_run=dry_run)
    print(f"[Safety] Restore Point Status: {rp_status}")

    for idx, change in enumerate(actionable, 1):
        print(f"\n--- Step {idx}/{len(actionable)}: {change.title} ---")
        print(f"ID       : {change.id}")
        print(f"Evidence : {change.evidence}")
        print(f"Why      : {change.why}")
        print(f"Apply PS : {change.apply_ps}")
        print(f"Undo PS  : {change.undo_ps}")

        choice = input("Action? [a]pply / [s]kip / [d]ry-run / [q]uit: ").strip().lower()
        if choice in ("q", "quit"):
            break
        if choice in ("s", "skip", ""):
            print("Skipped.")
            continue

        step_dry = dry_run or choice in ("d", "dry-run")
        orig_state = capture_original_state(change, dry_run=step_dry)
        print(f"[Safety] Recorded original state: {orig_state}")

        ok, output = apply_change_command(
            change,
            dry_run=step_dry,
            allow_without_restore_point=allow_without_restore_point,
            restore_point_ok=rp_ok,
        )
        status = "dry_run" if step_dry else ("applied" if ok else "failed")
        record = store.add_record(
            computer_name=snapshot.computer_name,
            change=change,
            status=status,
            restore_point_status=rp_status,
            original_state=orig_state,
            apply_output=output,
            before_metrics=_snapshot_metrics(snapshot),
        )
        print(f"[Result] status={status} | record_id={record.record_id}")
        print(output)

        if not ok or step_dry:
            continue

        # JOB 3: Mandatory feedback loop after every change
        fb = input(
            "\n[Feedback] Did this help, or do you want it reverted? "
            "[h]elped / [r]evert / [n]o effect / [a]djust note: "
        ).strip().lower()

        if fb in ("r", "revert"):
            reason = input("Optional reason for reverting (Enter to skip): ").strip()
            rev_ok, rev_out = revert_change_command(change.undo_ps, change.verify_ps, dry_run=False)
            store.mark_reverted(record.record_id, rev_out, feedback_notes=reason or "User requested revert")
            print(f"[Reverted] ok={rev_ok}")
            print(rev_out)
        elif fb in ("h", "helped"):
            notes = input("Optional note on what improved (Enter to skip): ").strip()
            store.update_feedback(record.record_id, "helped", feedback_notes=notes)
            print("Logged as helpful. Moving on.")
        elif fb in ("a", "adjust"):
            notes = input("What should be adjusted instead? ").strip()
            store.update_feedback(record.record_id, "adjusted", feedback_notes=notes)
            rev_choice = input("Revert this change right now before adjusting? [Y/n]: ").strip().lower()
            if rev_choice in ("", "y", "yes"):
                rev_ok, rev_out = revert_change_command(change.undo_ps, change.verify_ps, dry_run=False)
                store.mark_reverted(record.record_id, rev_out, feedback_notes=f"Adjusted: {notes}")
                print(f"[Reverted] ok={rev_ok}\n{rev_out}")
        else:
            notes = input("Optional note (Enter to skip): ").strip()
            store.update_feedback(record.record_id, "no_effect", feedback_notes=notes)
            print("Logged as no noticeable effect.")

    print("\n" + store.format_summary())
    return 0


def cmd_diagnose(args: argparse.Namespace) -> int:
    data_dir = Path(args.data_dir)
    snapshot = run_live_diagnostic()
    out_path = Path(args.out) if args.out else (data_dir / "latest_snapshot.json")
    save_snapshot(snapshot, out_path)
    print(format_phase1_report(snapshot))
    print(f"\nSnapshot saved to: {out_path}")
    return 0


def cmd_plan(args: argparse.Namespace) -> int:
    data_dir = Path(args.data_dir)
    snapshot_path = args.snapshot
    if not snapshot_path and (data_dir / "latest_snapshot.json").exists() and not args.fresh:
        snapshot = load_snapshot(data_dir / "latest_snapshot.json")
    else:
        snapshot = _get_snapshot(snapshot_path, data_dir)

    plan = build_plan(snapshot)
    print(format_phase2_plan(plan))
    if args.use_llm:
        briefing = generate_llm_briefing(snapshot, plan)
        if briefing:
            print("\n--- LOCAL LLM BRIEFING ---")
            print(briefing)
    return 0


def cmd_apply(args: argparse.Namespace) -> int:
    data_dir = Path(args.data_dir)
    store = ChangeLogStore(data_dir)
    snapshot_path = args.snapshot
    if not snapshot_path and (data_dir / "latest_snapshot.json").exists():
        snapshot = load_snapshot(data_dir / "latest_snapshot.json")
    else:
        snapshot = _get_snapshot(snapshot_path, data_dir)

    plan = build_plan(snapshot)
    change: Optional[ChangeItem] = next((c for c in plan.changes if c.id == args.change_id), None)
    if change is None:
        available = ", ".join(c.id for c in plan.changes)
        print(f"Error: Change ID '{args.change_id}' not found in current plan. Available: {available}", file=sys.stderr)
        return 2

    rp_ok, rp_status = create_restore_point(dry_run=args.dry_run)
    print(f"[Safety] Restore Point: {rp_status}")

    orig_state = capture_original_state(change, dry_run=args.dry_run)
    print(f"[Safety] Original State: {orig_state}")

    ok, output = apply_change_command(
        change,
        dry_run=args.dry_run,
        allow_without_restore_point=args.allow_without_restore_point,
        restore_point_ok=rp_ok,
    )
    status = "dry_run" if args.dry_run else ("applied" if ok else "failed")
    record = store.add_record(
        computer_name=snapshot.computer_name,
        change=change,
        status=status,
        restore_point_status=rp_status,
        original_state=orig_state,
        apply_output=output,
        before_metrics=_snapshot_metrics(snapshot),
    )
    print(f"[Result] record_id={record.record_id} | status={status}")
    print(output)
    if ok and not args.dry_run:
        print(
            f"\n[Feedback Required] Did '{change.title}' help, or do you want it reverted?\n"
            f"  Record feedback: python run_winoptimizer.py feedback {record.record_id} --result helped\n"
            f"  Revert now     : python run_winoptimizer.py revert {record.record_id}"
        )
    return 0 if ok else 1


def cmd_feedback(args: argparse.Namespace) -> int:
    store = ChangeLogStore(Path(args.data_dir))
    rec = store.update_feedback(args.record_id, args.result, feedback_notes=args.notes or "")
    if not rec:
        print(f"Error: Record '{args.record_id}' not found.", file=sys.stderr)
        return 2
    print(f"Updated feedback for {rec.record_id} ({rec.title}): result={rec.user_feedback}")
    return 0


def cmd_revert(args: argparse.Namespace) -> int:
    store = ChangeLogStore(Path(args.data_dir))
    rec = store.get_latest_applied(args.target) or store.get_record(args.target)
    if not rec:
        print(f"Error: No change record matching '{args.target}' found.", file=sys.stderr)
        return 2

    ok, output = revert_change_command(rec.undo_ps, dry_run=args.dry_run)
    if not args.dry_run and ok:
        store.mark_reverted(rec.record_id, output, feedback_notes=args.reason or "Reverted on user request")
    print(f"[Revert] record_id={rec.record_id} | ok={ok} | original_state={rec.original_state}")
    print(output)
    return 0 if ok else 1


def cmd_log(args: argparse.Namespace) -> int:
    store = ChangeLogStore(Path(args.data_dir))
    if store.md_path.exists():
        print(store.md_path.read_text(encoding="utf-8"))
    else:
        print("No changes logged yet.")
    return 0


def cmd_summary(args: argparse.Namespace) -> int:
    store = ChangeLogStore(Path(args.data_dir))
    print(store.format_summary())
    return 0


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="winoptimizer",
        description="WinOptimizer — Safe, hardware-aware, reversible Windows 10/11 optimization agent.",
    )
    parser.add_argument("--data-dir", default=str(DEFAULT_DATA_DIR), help="Directory for snapshots and change logs.")
    sub = parser.add_subparsers(dest="command")

    p_int = sub.add_parser("interactive", help="Run interactive 3-job session (default when no subcommand given).")
    p_int.add_argument("--snapshot", help="Use an existing diagnostic JSON snapshot instead of running live.")
    p_int.add_argument("--dry-run", action="store_true", help="Preview changes without modifying Windows.")
    p_int.add_argument("--use-llm", action="store_true", help="Add local LLM briefing if WINOPTIMIZER_LLM_URL is set.")
    p_int.add_argument("--allow-without-restore-point", action="store_true", help="Allow admin registry changes even if Restore Point fails.")

    p_diag = sub.add_parser("diagnose", help="Phase 1: Run live read-only Windows diagnostic.")
    p_diag.add_argument("--out", help="Optional path to save snapshot JSON.")

    p_plan = sub.add_parser("plan", help="Phase 2: Generate prioritized, hardware-tiered optimization plan.")
    p_plan.add_argument("--snapshot", help="Path to diagnostic snapshot JSON.")
    p_plan.add_argument("--fresh", action="store_true", help="Run a fresh live diagnostic instead of reusing latest_snapshot.json.")
    p_plan.add_argument("--use-llm", action="store_true", help="Add local LLM briefing if WINOPTIMIZER_LLM_URL is set.")

    p_apply = sub.add_parser("apply", help="Apply ONE change by ID (with Restore Point, original-state capture, and logging).")
    p_apply.add_argument("change_id", help="Change ID from the Phase 2 plan.")
    p_apply.add_argument("--snapshot", help="Path to diagnostic snapshot JSON.")
    p_apply.add_argument("--dry-run", action="store_true", help="Preview apply without modifying Windows.")
    p_apply.add_argument("--allow-without-restore-point", action="store_true", help="Allow admin registry change if Restore Point fails.")

    p_fb = sub.add_parser("feedback", help="Record user feedback for an applied change.")
    p_fb.add_argument("record_id", help="Change record ID (e.g. chg_...).")
    p_fb.add_argument("--result", required=True, choices=["helped", "no_effect", "reverted", "adjusted"])
    p_fb.add_argument("--notes", default="", help="Optional feedback notes.")

    p_rev = sub.add_parser("revert", help="Revert an applied change using its logged Undo PowerShell.")
    p_rev.add_argument("target", help="Record ID (chg_...) or change_id to revert.")
    p_rev.add_argument("--dry-run", action="store_true", help="Preview revert without executing.")
    p_rev.add_argument("--reason", default="", help="Reason for reverting.")

    sub.add_parser("log", help="Display the full Markdown change log.")
    sub.add_parser("summary", help="Display the concise session summary.")

    return parser


def main(argv: Optional[list[str]] = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)

    if args.command is None or args.command == "interactive":
        return run_interactive_session(
            snapshot_path=getattr(args, "snapshot", None),
            data_dir=Path(args.data_dir),
            dry_run=getattr(args, "dry_run", False),
            use_llm=getattr(args, "use_llm", False),
            allow_without_restore_point=getattr(args, "allow_without_restore_point", False),
        )
    if args.command == "diagnose":
        return cmd_diagnose(args)
    if args.command == "plan":
        return cmd_plan(args)
    if args.command == "apply":
        return cmd_apply(args)
    if args.command == "feedback":
        return cmd_feedback(args)
    if args.command == "revert":
        return cmd_revert(args)
    if args.command == "log":
        return cmd_log(args)
    if args.command == "summary":
        return cmd_summary(args)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
