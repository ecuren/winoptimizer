"""Safety engine: elevation checks, System Restore points, original-state capture, and revert execution."""

from __future__ import annotations

import subprocess
from dataclasses import dataclass
from datetime import datetime, timezone
from typing import Optional

from winoptimizer.diagnostics import find_powershell_executable
from winoptimizer.models import ChangeItem


@dataclass
class PowerShellResult:
    returncode: int
    stdout: str
    stderr: str

    @property
    def ok(self) -> bool:
        return self.returncode == 0

    @property
    def combined_output(self) -> str:
        parts = []
        if self.stdout.strip():
            parts.append(self.stdout.strip())
        if self.stderr.strip():
            parts.append(f"[stderr] {self.stderr.strip()}")
        return "\n".join(parts)


def run_powershell(command: str, timeout_seconds: int = 60) -> PowerShellResult:
    """Execute a PowerShell command string cleanly with -NoProfile and -ExecutionPolicy Bypass."""
    ps_exe = find_powershell_executable()
    proc = subprocess.run(
        [ps_exe, "-NoProfile", "-ExecutionPolicy", "Bypass", "-Command", command],
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
        timeout=timeout_seconds,
    )
    return PowerShellResult(
        returncode=proc.returncode,
        stdout=proc.stdout or "",
        stderr=proc.stderr or "",
    )


def is_running_as_admin() -> bool:
    """Return True if the current process has Windows Administrator privileges."""
    res = run_powershell(
        "([Security.Principal.WindowsPrincipal][Security.Principal.WindowsIdentity]::GetCurrent()).IsInRole([Security.Principal.WindowsBuiltInRole]::Administrator)"
    )
    return res.stdout.strip().lower() == "true"


def create_restore_point(label: str = "WinOptimizer", dry_run: bool = False) -> tuple[bool, str]:
    """Attempt to create a Windows System Restore Point before any Registry/GPO/system change.

    Returns (succeeded, human_readable_status).
    """
    ts = datetime.now(timezone.utc).strftime("%Y%m%d_%H%M%S")
    description = f"{label}_{ts}"

    if dry_run:
        return True, f"DRY_RUN: Would create System Restore point '{description}'"

    if not is_running_as_admin():
        return (
            False,
            "SKIPPED_NOT_ADMIN: System Restore point requires Administrator privileges. "
            "Run from an elevated terminal (Run as Administrator) to create OS-level restore points.",
        )

    ps_cmd = (
        f"try {{ "
        f"Checkpoint-Computer -Description '{description}' -RestorePointType 'MODIFY_SETTINGS' -ErrorAction Stop; "
        f"Write-Output 'RESTORE_POINT_CREATED:{description}' "
        f"}} catch {{ "
        f"Write-Error $_.Exception.Message; exit 1 "
        f"}}"
    )
    res = run_powershell(ps_cmd, timeout_seconds=120)
    if res.ok and "RESTORE_POINT_CREATED" in res.stdout:
        return True, f"CREATED: {description}"

    err_msg = res.stderr.strip() or res.stdout.strip() or "Unknown error"
    # Note: Windows enforces a 24-hour cooldown between Checkpoint-Computer calls unless Frequency is overridden.
    if "frequency" in err_msg.lower() or "already been created" in err_msg.lower():
        return True, f"RECENT_RESTORE_POINT_EXISTS: {err_msg}"

    return False, f"FAILED: {err_msg}"


def capture_original_state(change: ChangeItem, dry_run: bool = False) -> str:
    """Capture and return the exact current value of a setting BEFORE modifying it."""
    if not change.capture_original_ps.strip():
        return "NO_CAPTURE_COMMAND"
    if dry_run:
        res = run_powershell(change.capture_original_ps)
        val = res.stdout.strip() or res.stderr.strip() or "(empty)"
        return f"DRY_RUN_OBSERVED: {val}"

    res = run_powershell(change.capture_original_ps)
    if res.ok:
        return res.stdout.strip() or "(empty)"
    return f"CAPTURE_ERROR (exit {res.returncode}): {res.combined_output}"


def apply_change_command(
    change: ChangeItem,
    dry_run: bool = False,
    allow_without_restore_point: bool = False,
    restore_point_ok: bool = False,
) -> tuple[bool, str]:
    """Apply a single ChangeItem after safety checks."""
    if dry_run:
        return True, f"DRY_RUN: Would execute:\n{change.apply_ps}"

    if change.requires_admin and not is_running_as_admin():
        return (
            False,
            f"BLOCKED_REQUIRES_ADMIN: '{change.title}' requires Administrator privileges. "
            "Re-run WinOptimizer in an elevated PowerShell window (Run as Administrator).",
        )

    if change.modifies_registry_or_gpo and change.requires_admin and not restore_point_ok and not allow_without_restore_point:
        return (
            False,
            f"BLOCKED_NO_RESTORE_POINT: '{change.title}' modifies system Registry/GPO/Defender/Services "
            "and no System Restore point was created. Enable System Protection or pass --allow-without-restore-point only if you have a verified backup.",
        )

    res = run_powershell(change.apply_ps)
    if not res.ok:
        return False, f"APPLY_FAILED (exit {res.returncode}): {res.combined_output}"

    verify_out = ""
    if change.verify_ps.strip():
        v_res = run_powershell(change.verify_ps)
        if v_res.stdout.strip():
            verify_out = f"\nVerified value: {v_res.stdout.strip()}"

    return True, f"{res.combined_output}{verify_out}".strip()


def revert_change_command(undo_ps: str, verify_ps: str = "", dry_run: bool = False) -> tuple[bool, str]:
    """Execute the recorded Undo PowerShell script for a change."""
    if dry_run:
        return True, f"DRY_RUN: Would execute undo:\n{undo_ps}"

    res = run_powershell(undo_ps)
    if not res.ok:
        return False, f"REVERT_FAILED (exit {res.returncode}): {res.combined_output}"

    verify_out = ""
    if verify_ps.strip():
        v_res = run_powershell(verify_ps)
        if v_res.stdout.strip():
            verify_out = f"\nVerified restored value: {v_res.stdout.strip()}"

    return True, f"{res.combined_output}{verify_out}".strip()
