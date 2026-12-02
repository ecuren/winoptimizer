"""Phase 1: Diagnostic runner and human-readable formatter."""

from __future__ import annotations

import json
import shutil
import subprocess
from pathlib import Path
from typing import Optional

from winoptimizer.models import SystemSnapshot

PROJECT_ROOT = Path(__file__).resolve().parent.parent
DIAGNOSE_JSON_SCRIPT = PROJECT_ROOT / "scripts" / "diagnose_json.ps1"
DIAGNOSE_TEXT_SCRIPT = PROJECT_ROOT / "scripts" / "diagnose.ps1"


def find_powershell_executable() -> str:
    """Return available PowerShell executable, preferring Windows PowerShell 5.1 for CIM/Defender parity."""
    for candidate in ("powershell.exe", "powershell", "pwsh.exe", "pwsh"):
        found = shutil.which(candidate)
        if found:
            return found
    raise RuntimeError("Neither Windows PowerShell nor PowerShell 7 (pwsh) was found on PATH.")


def run_live_diagnostic(timeout_seconds: int = 90) -> SystemSnapshot:
    """Run the read-only PowerShell diagnostic script on the local Windows machine."""
    if not DIAGNOSE_JSON_SCRIPT.exists():
        raise FileNotFoundError(f"Diagnostic script missing: {DIAGNOSE_JSON_SCRIPT}")

    ps_exe = find_powershell_executable()
    cmd = [
        ps_exe,
        "-NoProfile",
        "-ExecutionPolicy",
        "Bypass",
        "-File",
        str(DIAGNOSE_JSON_SCRIPT),
    ]
    proc = subprocess.run(
        cmd,
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
        timeout=timeout_seconds,
    )
    stdout = (proc.stdout or "").strip()
    if proc.returncode != 0 and not stdout:
        raise RuntimeError(f"Diagnostic script failed (exit {proc.returncode}): {proc.stderr.strip()}")

    # Extract JSON object even if PowerShell emitted a banner line
    start = stdout.find("{")
    end = stdout.rfind("}")
    if start == -1 or end == -1 or end <= start:
        raise RuntimeError(
            f"Diagnostic script did not return valid JSON.\nSTDOUT: {stdout[:500]}\nSTDERR: {proc.stderr[:500]}"
        )

    raw_json = stdout[start : end + 1]
    data = json.loads(raw_json)
    return SystemSnapshot.from_dict(data)


def load_snapshot(path: Path) -> SystemSnapshot:
    """Load a previously saved SystemSnapshot JSON file."""
    data = json.loads(path.read_text(encoding="utf-8"))
    return SystemSnapshot.from_dict(data)


def save_snapshot(snapshot: SystemSnapshot, path: Path) -> Path:
    """Persist a SystemSnapshot to JSON."""
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(snapshot.to_dict(), indent=2), encoding="utf-8")
    return path


def format_phase1_report(snapshot: SystemSnapshot) -> str:
    """Render the Phase 1 diagnostic report clearly for the user."""
    lines: list[str] = []
    elevated_tag = "ELEVATED (Administrator)" if snapshot.is_admin else "STANDARD USER (Run as Administrator for full disk/service & Restore Point access)"
    form_tag = "Laptop / Portable" if snapshot.is_laptop else "Desktop / Workstation"

    lines.append("=== 1. SYSTEM SPECS, UPTIME & POWER PLAN ===")
    lines.append(f"Machine    : {snapshot.computer_name} ({snapshot.manufacturer} {snapshot.model}) [{form_tag}]")
    lines.append(f"Privileges : {elevated_tag}")
    lines.append(f"OS         : {snapshot.os_caption} ({snapshot.os_arch}) - Build {snapshot.os_build}")
    lines.append(f"CPU        : {snapshot.cpu_name} ({snapshot.cpu_cores} Cores / {snapshot.cpu_threads} Threads)")
    lines.append(
        f"RAM        : {snapshot.ram_total_gb:.1f} GB Total | {snapshot.ram_used_gb:.1f} GB Used ({snapshot.ram_used_pct:.1f}%) | {snapshot.ram_free_gb:.1f} GB Free"
    )
    lines.append(f"Last Boot  : {snapshot.last_boot} | Uptime: {snapshot.uptime_hours:.1f} hours")
    lines.append(f"Power Plan : {snapshot.power_plan_name} ({snapshot.power_plan_guid})")

    lines.append("\n=== 2. STORAGE CAPACITY & HEALTH ===")
    if snapshot.volumes:
        for v in snapshot.volumes:
            label = f" ({v.label})" if v.label else ""
            lines.append(f"  {v.drive_letter}:{label:<16} {v.size_gb:8.1f} GB total | {v.free_gb:8.1f} GB free ({v.free_pct:5.1f}% free)")
    else:
        lines.append("  No fixed volumes detected.")

    if snapshot.physical_disks:
        lines.append("  Physical Disks:")
        for d in snapshot.physical_disks:
            bus = f" [{d.bus_type}]" if d.bus_type else ""
            lines.append(f"    - {d.friendly_name}{bus}: {d.media_type} | Health={d.health_status} | Status={d.operational_status}")
    else:
        lines.append("  Physical Disks: unavailable (may require Administrator privileges).")

    lines.append("\n=== 3. TOP PROCESSES BY CUMULATIVE CPU TIME (since process start — NOT a live reading) ===")
    for p in snapshot.top_processes[:15]:
        resp = "" if p.responding else " [NOT RESPONDING]"
        lines.append(f"  PID {p.pid:<6} {p.name:<28} CPU_Time={p.cpu_time_s:8.1f}s | RAM={p.ram_mb:7.1f} MB{resp}")

    lines.append(f"\n=== 4. STARTUP APPLICATIONS ({len(snapshot.startup_apps)} found) ===")
    if snapshot.startup_apps:
        for s in snapshot.startup_apps[:20]:
            lines.append(f"  - {s.name} [{s.location}] -> {s.command[:90]}")
        if len(snapshot.startup_apps) > 20:
            lines.append(f"  ... and {len(snapshot.startup_apps) - 20} more.")
    else:
        lines.append("  None reported via Win32_StartupCommand.")

    lines.append(f"\n=== 5. RUNNING NON-MICROSOFT BACKGROUND SERVICES ({len(snapshot.non_ms_services)} found) ===")
    if snapshot.non_ms_services:
        for svc in snapshot.non_ms_services[:20]:
            lines.append(f"  - {svc.name} ({svc.display_name}) [StartMode={svc.start_mode}]")
        if len(snapshot.non_ms_services) > 20:
            lines.append(f"  ... and {len(snapshot.non_ms_services) - 20} more.")
    else:
        lines.append("  None detected.")

    return "\n".join(lines)
