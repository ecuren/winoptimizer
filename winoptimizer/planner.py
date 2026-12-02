"""Phase 2: Hardware tiering, bottleneck ranking, and reversible change catalog.

Strictly enforces the 7 WinOptimizer rules:
1. Diagnose before prescribing (every item cites real snapshot numbers).
2. No snake-oil software — native Windows tools, Registry/GPO, and PowerShell only.
3. Hardware-tiered (Legacy vs Midrange vs Modern; Laptop vs Desktop).
4. Explain the "why" for every change.
5. Copy-paste-safe PowerShell with -ErrorAction SilentlyContinue on non-fatal steps.
6. Every change defines capture_original_ps, apply_ps, undo_ps, and verify_ps.
7. One change at a time, highest impact first, with honest warnings when disk health is degraded.
"""

from __future__ import annotations

import re
from winoptimizer.models import (
    ChangeItem,
    Finding,
    HardwareProfile,
    OptimizationPlan,
    SystemSnapshot,
)

# Known OEM bloatware / updater / telemetry service patterns (conservative, non-essential daemons)
OEM_BLOAT_PATTERNS = [
    (r"asus|armourycrate|rogliveservice|lightingservice", "ASUS OEM background daemon"),
    (r"acer|carecenter|quickaccess|qaagent|accsvc", "Acer OEM background daemon"),
    (r"dell|supportassist|ddvdatacollector|ddvrulesprocessor", "Dell SupportAssist / telemetry daemon"),
    (r"hp[a-z]*analytics|hpsysinfo|hptouchpoint|hpapphelper", "HP telemetry / helper daemon"),
    (r"lenovo|imcontroller|vantage", "Lenovo background helper daemon"),
    (r"mcafee|norton|avast|avg", "Third-party preinstalled AV/bloat daemon"),
    (r"adobe.*update|armsvc|adobegcclient", "Adobe background updater/genuine service"),
    (r"nahimic|a-volute", "OEM audio post-processing daemon"),
]

# Known heavy/non-essential startup app patterns
STARTUP_BLOAT_PATTERNS = [
    r"onedrive",
    r"teams",
    r"spotify",
    r"steam",
    r"epicgames",
    r"discord",
    r"adobe",
    r"ccleaner",
    r"armoury",
    r"mcafee",
    r"cortana",
    r"edgeupdate",
    r"skype",
    r"zoom",
    r"dropbox",
]

BALANCED_GUID = "381b4222-f694-41f0-9685-ff5bb260df2e"
HIGH_PERF_GUID = "8c5e7fda-e8bf-4a96-9a85-a6e23a8c635c"
ULTIMATE_PERF_GUID = "e9a42b02-d5df-448d-aa00-03f14749eb61"
POWER_SAVER_GUID = "a1841308-3541-4fab-bc81-f71556f20b4a"


def classify_hardware(snapshot: SystemSnapshot) -> HardwareProfile:
    """Classify machine into legacy / midrange / modern / unknown and laptop / desktop."""
    form_factor = "laptop" if snapshot.is_laptop else "desktop"
    cores = snapshot.cpu_cores
    ram = snapshot.ram_total_gb

    if cores <= 0 or ram <= 0.0:
        return HardwareProfile(
            tier="unknown",
            form_factor=form_factor,
            rationale=(
                f"Incomplete hardware telemetry (cores={cores}, RAM={ram:.1f} GB): "
                "WMI/CIM queries may be blocked or require an elevated PowerShell session. "
                "Refusing to guess hardware tier (Rule 1: diagnose before prescribing)."
            ),
        )

    if cores <= 4 and ram <= 16.5:
        tier = "legacy"
        rationale = (
            f"Legacy / low-core tier ({cores} cores, {ram:.1f} GB RAM, {form_factor}): "
            "prioritize stripping background polling, UI transparency/animations, Defender scan CPU caps, and WSL/Docker memory limits."
        )
    elif cores >= 6 and ram >= 31.0:
        tier = "modern"
        rationale = (
            f"Modern / high-end tier ({cores} cores, {ram:.1f} GB RAM, {form_factor}): "
            "prioritize removing OEM bloatware daemons, optimizing NVMe/SSD maintenance, trimming telemetry interrupts, and fixing power-profile downclocking."
        )
    else:
        tier = "midrange"
        rationale = (
            f"Midrange tier ({cores} cores, {ram:.1f} GB RAM, {form_factor}): "
            "combines memory-conscious UI/startup hygiene with targeted OEM service and power-plan tuning."
        )

    return HardwareProfile(tier=tier, form_factor=form_factor, rationale=rationale)


def _find_oem_services(snapshot: SystemSnapshot) -> list[tuple[str, str, str]]:
    """Return list of (service_name, display_name, matched_reason) for non-essential OEM daemons."""
    matches: list[tuple[str, str, str]] = []
    for svc in snapshot.non_ms_services:
        haystack = f"{svc.name} {svc.display_name} {svc.path_name}".lower()
        for pattern, reason in OEM_BLOAT_PATTERNS:
            if re.search(pattern, haystack):
                matches.append((svc.name, svc.display_name, reason))
                break
    return matches


def _find_heavy_startups(snapshot: SystemSnapshot) -> list[str]:
    """Return startup app names matching common non-essential autostart patterns."""
    matched: list[str] = []
    for app in snapshot.startup_apps:
        haystack = f"{app.name} {app.command}".lower()
        if any(re.search(pat, haystack) for pat in STARTUP_BLOAT_PATTERNS):
            matched.append(app.name)
    return matched


def build_plan(snapshot: SystemSnapshot) -> OptimizationPlan:
    """Turn Phase 1 diagnostic snapshot into an impact-ranked, reversible Phase 2 plan."""
    profile = classify_hardware(snapshot)
    findings: list[Finding] = []
    changes: list[ChangeItem] = []
    warnings: list[str] = []

    if profile.tier == "unknown":
        warnings.append(
            "Incomplete WMI/CIM telemetry (0 cores / 0 GB RAM reported). Run PowerShell outside any sandbox "
            "and as Administrator so WinOptimizer can classify hardware accurately before prescribing tier-specific changes."
        )

    if not snapshot.is_admin:
        warnings.append(
            "Diagnostic ran without Administrator privileges. System Restore points, Defender settings, "
            "and system-wide service changes require an elevated PowerShell/terminal (Run as Administrator). "
            "User-level (HKCU) reversible optimizations can still be tested safely."
        )

    # ------------------------------------------------------------------
    # 1. STORAGE HEALTH (Critical safety check first — honest failure mode)
    # ------------------------------------------------------------------
    unhealthy_disks = [
        d for d in snapshot.physical_disks
        if d.health_status and d.health_status.lower() != "healthy"
    ]
    if unhealthy_disks:
        disk_desc = "; ".join(
            f"{d.friendly_name} (Health={d.health_status}, Status={d.operational_status})"
            for d in unhealthy_disks
        )
        findings.append(
            Finding(
                id="finding_unhealthy_disk",
                category="storage_health",
                severity="critical",
                impact_score=100,
                title="Physical disk health warning detected",
                evidence=f"PhysicalDisk reported non-Healthy state: {disk_desc}",
                recommendation_hint="Back up important data immediately and run hardware diagnostics before any tuning.",
            )
        )
        warnings.append(
            f"CRITICAL: Unhealthy disk detected ({disk_desc}). Back up data before applying disk or OS optimizations."
        )
        changes.append(
            ChangeItem(
                id="check_disk_health_readonly",
                title="Run read-only SMART / storage reliability check (no writes)",
                category="storage_health",
                tier_target="all",
                form_factor_target="all",
                impact_score=100,
                risk_level="low",
                requires_admin=True,
                modifies_registry_or_gpo=False,
                evidence=f"PhysicalDisk reported: {disk_desc}",
                why="When a drive reports Warning/Unhealthy, software tweaks will not fix hardware degradation and heavy writes can worsen failure. Inspect reliability counters first and back up data.",
                capture_original_ps='Get-PhysicalDisk | Select-Object FriendlyName,HealthStatus,OperationalStatus | ConvertTo-Json -Compress',
                apply_ps='Get-PhysicalDisk | Get-StorageReliabilityCounter -ErrorAction SilentlyContinue | Select-Object DeviceId,Temperature,ReadErrorsUncorrected,WriteErrorsUncorrected,Wear | Format-Table -AutoSize',
                undo_ps='Write-Host "Read-only diagnostic check; no system state was modified."',
                verify_ps='Get-PhysicalDisk | Select-Object FriendlyName,HealthStatus,OperationalStatus | Format-Table -AutoSize',
                manual_only=True,
            )
        )

    # ------------------------------------------------------------------
    # 2. STORAGE SATURATION (Low free space on system or data volumes)
    # ------------------------------------------------------------------
    low_space_vols = [v for v in snapshot.volumes if v.size_gb >= 20 and v.free_pct < 15.0]
    if low_space_vols:
        for v in low_space_vols:
            sev = "high" if v.free_pct < 10.0 else "medium"
            score = 92 if v.free_pct < 10.0 else 75
            findings.append(
                Finding(
                    id=f"finding_low_space_{v.drive_letter}",
                    category="storage_saturation",
                    severity=sev,
                    impact_score=score,
                    title=f"Low free space on drive {v.drive_letter}: ({v.free_pct:.1f}% free)",
                    evidence=f"Drive {v.drive_letter}: has only {v.free_gb:.1f} GB free out of {v.size_gb:.1f} GB ({v.free_pct:.1f}% free).",
                    recommendation_hint="Enable native Windows Storage Sense and clear user temp files.",
                )
            )
        changes.append(
            ChangeItem(
                id="enable_storage_sense",
                title="Enable native Windows Storage Sense (auto temp cleanup)",
                category="storage_saturation",
                tier_target="all",
                form_factor_target="all",
                impact_score=88 if any(v.free_pct < 10.0 for v in low_space_vols) else 72,
                risk_level="low",
                requires_admin=False,
                modifies_registry_or_gpo=True,
                evidence="; ".join(f"{v.drive_letter}: {v.free_gb:.1f} GB free ({v.free_pct:.1f}%)" for v in low_space_vols),
                why="SSDs/NVMe drives lose write speed and Windows paging slows down when free space drops below 15%. Storage Sense is Microsoft's built-in cleanup tool (no third-party cleaners).",
                capture_original_ps=(
                    "$p='HKCU:\\Software\\Microsoft\\Windows\\CurrentVersion\\StorageSense\\Parameters\\StoragePolicy'; "
                    "$v=(Get-ItemProperty -Path $p -Name '01' -ErrorAction SilentlyContinue).'01'; "
                    "if ($null -eq $v) { 'NOT_SET' } else { [string]$v }"
                ),
                apply_ps=(
                    "$p='HKCU:\\Software\\Microsoft\\Windows\\CurrentVersion\\StorageSense\\Parameters\\StoragePolicy'; "
                    "New-Item -Path $p -Force -ErrorAction SilentlyContinue | Out-Null; "
                    "Set-ItemProperty -Path $p -Name '01' -Type DWord -Value 1 -ErrorAction SilentlyContinue; "
                    "Write-Host 'Storage Sense enabled (HKCU StoragePolicy 01=1).'"
                ),
                undo_ps=(
                    "$p='HKCU:\\Software\\Microsoft\\Windows\\CurrentVersion\\StorageSense\\Parameters\\StoragePolicy'; "
                    "Set-ItemProperty -Path $p -Name '01' -Type DWord -Value 0 -ErrorAction SilentlyContinue; "
                    "Write-Host 'Storage Sense reverted (01=0).'"
                ),
                verify_ps=(
                    "(Get-ItemProperty -Path 'HKCU:\\Software\\Microsoft\\Windows\\CurrentVersion\\StorageSense\\Parameters\\StoragePolicy' -Name '01' -ErrorAction SilentlyContinue).'01'"
                ),
            )
        )

    # ------------------------------------------------------------------
    # 3. RAM PRESSURE & UI OVERHEAD (especially Legacy / Midrange)
    # ------------------------------------------------------------------
    ram_pressure_high = snapshot.ram_total_gb > 0 and (snapshot.ram_used_pct >= 75.0 or snapshot.ram_free_gb <= 3.0)
    if ram_pressure_high:
        sev = "high" if snapshot.ram_used_pct >= 85.0 or snapshot.ram_free_gb <= 2.0 else "medium"
        score = 86 if sev == "high" else 74
        top_ram = sorted(snapshot.top_processes, key=lambda p: p.ram_mb, reverse=True)[:3]
        top_ram_str = ", ".join(f"{p.name} ({p.ram_mb:.0f} MB)" for p in top_ram)
        findings.append(
            Finding(
                id="finding_ram_pressure",
                category="ram_pressure",
                severity=sev,
                impact_score=score,
                title=f"High memory usage ({snapshot.ram_used_pct:.1f}% used, {snapshot.ram_free_gb:.1f} GB free)",
                evidence=f"RAM: {snapshot.ram_used_gb:.1f}/{snapshot.ram_total_gb:.1f} GB used ({snapshot.ram_free_gb:.1f} GB free). Largest processes: {top_ram_str}.",
                recommendation_hint="Reduce desktop compositor overhead, trim startup apps, and cap WSL/Docker RAM if installed.",
            )
        )

    # UI Transparency (HKCU — ultra-safe, instant revert, great for legacy/midrange or RAM pressure)
    if snapshot.tunables.transparency_enabled is True and (profile.tier in ("legacy", "midrange") or ram_pressure_high):
        impact = 78 if profile.tier == "legacy" else 62
        findings.append(
            Finding(
                id="finding_ui_transparency",
                category="ui_overhead",
                severity="medium" if profile.tier == "legacy" else "low",
                impact_score=impact,
                title="Windows UI transparency effects are enabled",
                evidence=f"EnableTransparency=1 on {profile.tier} machine ({snapshot.cpu_cores} cores, {snapshot.ram_total_gb:.1f} GB RAM, {snapshot.ram_free_gb:.1f} GB free).",
                recommendation_hint="Disable Acrylic/Mica transparency to cut DWM GPU/RAM overhead.",
            )
        )
        changes.append(
            ChangeItem(
                id="disable_ui_transparency",
                title="Disable Windows UI transparency effects (HKCU)",
                category="ui_overhead",
                tier_target="legacy",
                form_factor_target="all",
                impact_score=impact,
                risk_level="low",
                requires_admin=False,
                modifies_registry_or_gpo=True,
                evidence=f"EnableTransparency=1; RAM {snapshot.ram_used_pct:.1f}% used ({snapshot.ram_free_gb:.1f} GB free).",
                why="Desktop Window Manager (DWM) renders real-time blur/transparency layers on every open window. Disabling it reduces GPU/memory overhead and makes window switching snappier on lower-core or RAM-constrained PCs.",
                capture_original_ps=(
                    "(Get-ItemProperty -Path 'HKCU:\\Software\\Microsoft\\Windows\\CurrentVersion\\Themes\\Personalize' -Name 'EnableTransparency' -ErrorAction SilentlyContinue).EnableTransparency"
                ),
                apply_ps=(
                    "Set-ItemProperty -Path 'HKCU:\\Software\\Microsoft\\Windows\\CurrentVersion\\Themes\\Personalize' -Name 'EnableTransparency' -Type DWord -Value 0 -ErrorAction SilentlyContinue; "
                    "Write-Host 'UI transparency disabled (EnableTransparency=0).'"
                ),
                undo_ps=(
                    "Set-ItemProperty -Path 'HKCU:\\Software\\Microsoft\\Windows\\CurrentVersion\\Themes\\Personalize' -Name 'EnableTransparency' -Type DWord -Value 1 -ErrorAction SilentlyContinue; "
                    "Write-Host 'UI transparency restored (EnableTransparency=1).'"
                ),
                verify_ps=(
                    "(Get-ItemProperty -Path 'HKCU:\\Software\\Microsoft\\Windows\\CurrentVersion\\Themes\\Personalize' -Name 'EnableTransparency' -ErrorAction SilentlyContinue).EnableTransparency"
                ),
            )
        )

    # WSL memory caging (Legacy / Midrange when WSL is installed without .wslconfig)
    if snapshot.tunables.wsl_installed and not snapshot.tunables.wsl_config_exists and profile.tier in ("legacy", "midrange"):
        cap_gb = max(2, int(snapshot.ram_total_gb // 4))
        cap_procs = max(2, snapshot.cpu_cores // 2)
        findings.append(
            Finding(
                id="finding_wsl_uncaged",
                category="ram_pressure",
                severity="medium",
                impact_score=76,
                title="WSL is installed without a .wslconfig memory/CPU cap",
                evidence=f"wsl.exe detected with no %USERPROFILE%\\.wslconfig on a {snapshot.ram_total_gb:.1f} GB RAM / {snapshot.cpu_cores}-core system.",
                recommendation_hint=f"Create .wslconfig capping WSL at {cap_gb}GB RAM and {cap_procs} processors.",
            )
        )
        changes.append(
            ChangeItem(
                id="cage_wsl_memory",
                title=f"Cap WSL/Docker VM memory at {cap_gb} GB and {cap_procs} vCPUs (.wslconfig)",
                category="ram_pressure",
                tier_target="legacy",
                form_factor_target="all",
                impact_score=76,
                risk_level="low",
                requires_admin=False,
                modifies_registry_or_gpo=False,
                evidence=f"WSL installed without .wslconfig on {snapshot.ram_total_gb:.1f} GB RAM machine.",
                why="By default, WSL2's vmmem process can consume up to 50% of host RAM and not release it promptly, starving Windows apps.",
                capture_original_ps=(
                    "$p = Join-Path $env:USERPROFILE '.wslconfig'; "
                    "if (Test-Path $p) { Get-Content $p -Raw } else { 'NOT_PRESENT' }"
                ),
                apply_ps=(
                    "$p = Join-Path $env:USERPROFILE '.wslconfig'; "
                    f"Set-Content -Path $p -Value \"[wsl2]`r`nmemory={cap_gb}GB`r`nprocessors={cap_procs}`r`nautoMemoryReclaim=gradual\" -Encoding UTF8 -ErrorAction SilentlyContinue; "
                    "Write-Host 'Created .wslconfig memory/CPU cap (takes effect after wsl --shutdown).'"
                ),
                undo_ps=(
                    "$p = Join-Path $env:USERPROFILE '.wslconfig'; "
                    "Remove-Item -Path $p -Force -ErrorAction SilentlyContinue; "
                    "Write-Host 'Removed .wslconfig created by WinOptimizer.'"
                ),
                verify_ps="Get-Content (Join-Path $env:USERPROFILE '.wslconfig') -ErrorAction SilentlyContinue",
            )
        )

    # ------------------------------------------------------------------
    # 4. WINDOWS DEFENDER CPU THROTTLE (Legacy / low-core)
    # ------------------------------------------------------------------
    defender_cap = snapshot.tunables.defender_scan_cpu
    if profile.tier == "legacy" and (defender_cap is None or defender_cap > 25):
        findings.append(
            Finding(
                id="finding_defender_cpu_cap",
                category="cpu_contention",
                severity="medium",
                impact_score=74,
                title=f"Windows Defender scan CPU cap is {defender_cap if defender_cap is not None else 'default (50%)'}",
                evidence=f"ScanAvgCPULoadFactor={defender_cap if defender_cap is not None else 'unknown/default 50'} on {snapshot.cpu_cores}-core CPU ({snapshot.cpu_name}).",
                recommendation_hint="Throttle background Defender scans to 20% average CPU (keeps real-time protection 100% active).",
            )
        )
        orig_cap = defender_cap if defender_cap is not None else 50
        changes.append(
            ChangeItem(
                id="throttle_defender_scan_cpu",
                title="Throttle Windows Defender background scan CPU load to 20%",
                category="cpu_contention",
                tier_target="legacy",
                form_factor_target="all",
                impact_score=74,
                risk_level="medium",
                requires_admin=True,
                modifies_registry_or_gpo=True,
                evidence=f"CPU has {snapshot.cpu_cores} cores; ScanAvgCPULoadFactor={orig_cap}%.",
                why="On 2–4 core CPUs, Defender's default 50% scan CPU ceiling causes noticeable UI stutters during scheduled scans. Capping it at 20% keeps full real-time antivirus protection intact while preventing foreground lag.",
                capture_original_ps="(Get-MpPreference -ErrorAction SilentlyContinue).ScanAvgCPULoadFactor",
                apply_ps=(
                    "Set-MpPreference -ScanAvgCPULoadFactor 20 -ErrorAction SilentlyContinue; "
                    "Write-Host 'Defender ScanAvgCPULoadFactor set to 20%.'"
                ),
                undo_ps=(
                    f"Set-MpPreference -ScanAvgCPULoadFactor {orig_cap} -ErrorAction SilentlyContinue; "
                    f"Write-Host 'Defender ScanAvgCPULoadFactor restored to {orig_cap}%.'"
                ),
                verify_ps="(Get-MpPreference -ErrorAction SilentlyContinue).ScanAvgCPULoadFactor",
            )
        )

    # ------------------------------------------------------------------
    # 5. POWER PROFILE TUNING (Laptop vs Desktop)
    # ------------------------------------------------------------------
    active_guid = snapshot.power_plan_guid.lower()
    if profile.form_factor == "desktop" and active_guid in (BALANCED_GUID, POWER_SAVER_GUID):
        findings.append(
            Finding(
                id="finding_desktop_power_plan",
                category="power_profile",
                severity="medium",
                impact_score=72 if profile.tier == "modern" else 65,
                title=f"Desktop is running '{snapshot.power_plan_name}' power plan",
                evidence=f"Desktop chassis ({snapshot.cpu_cores} cores) active power scheme is {snapshot.power_plan_name} ({snapshot.power_plan_guid}).",
                recommendation_hint="Switch desktop to High Performance plan to avoid unnecessary CPU downclocking latency.",
            )
        )
        changes.append(
            ChangeItem(
                id="set_desktop_high_performance",
                title="Switch desktop power plan to High Performance",
                category="power_profile",
                tier_target="modern",
                form_factor_target="desktop",
                impact_score=72 if profile.tier == "modern" else 65,
                risk_level="low",
                requires_admin=False,
                modifies_registry_or_gpo=False,
                evidence=f"Desktop currently uses {snapshot.power_plan_name} ({snapshot.power_plan_guid}).",
                why="Desktops run on wall power and do not benefit from aggressive battery-saving CPU frequency parking. High Performance eliminates downclocking ramp-up latency.",
                capture_original_ps="(powercfg /getactivescheme | Out-String).Trim()",
                apply_ps=(
                    f"powercfg /setactive {HIGH_PERF_GUID} 2>$null; "
                    "if ($LASTEXITCODE -ne 0) { powercfg /duplicatescheme 8c5e7fda-e8bf-4a96-9a85-a6e23a8c635c | Out-Null; powercfg /setactive 8c5e7fda-e8bf-4a96-9a85-a6e23a8c635c }; "
                    "powercfg /getactivescheme"
                ),
                undo_ps=(
                    f"powercfg /setactive {snapshot.power_plan_guid or BALANCED_GUID}; "
                    "powercfg /getactivescheme"
                ),
                verify_ps="(powercfg /getactivescheme | Out-String).Trim()",
            )
        )
    elif profile.form_factor == "laptop" and active_guid in (POWER_SAVER_GUID, HIGH_PERF_GUID, ULTIMATE_PERF_GUID):
        findings.append(
            Finding(
                id="finding_laptop_power_plan",
                category="power_profile",
                severity="medium",
                impact_score=70,
                title=f"Laptop is running '{snapshot.power_plan_name}' instead of tuned Balanced",
                evidence=f"Laptop/portable chassis active power scheme is {snapshot.power_plan_name} ({snapshot.power_plan_guid}).",
                recommendation_hint="Use Windows Balanced plan on laptops to protect thermals and battery life without crippling burst clocks.",
            )
        )
        changes.append(
            ChangeItem(
                id="set_laptop_balanced",
                title="Switch laptop power plan to tuned Balanced",
                category="power_profile",
                tier_target="all",
                form_factor_target="laptop",
                impact_score=70,
                risk_level="low",
                requires_admin=False,
                modifies_registry_or_gpo=False,
                evidence=f"Laptop currently uses {snapshot.power_plan_name} ({snapshot.power_plan_guid}).",
                why="On laptops, High/Ultimate Performance causes constant heat/fan noise and thermal throttling, while Power Saver caps responsiveness. Tuned Balanced allows full turbo boost on demand while keeping thermals in check.",
                capture_original_ps="(powercfg /getactivescheme | Out-String).Trim()",
                apply_ps=f"powercfg /setactive {BALANCED_GUID}; powercfg /getactivescheme",
                undo_ps=f"powercfg /setactive {snapshot.power_plan_guid or BALANCED_GUID}; powercfg /getactivescheme",
                verify_ps="(powercfg /getactivescheme | Out-String).Trim()",
            )
        )

    # ------------------------------------------------------------------
    # 6. STARTUP LOAD
    # ------------------------------------------------------------------
    heavy_startups = _find_heavy_startups(snapshot)
    if len(snapshot.startup_apps) >= 6 or heavy_startups:
        score = 80 if len(snapshot.startup_apps) >= 10 else 66
        sample_names = ", ".join(heavy_startups[:5]) if heavy_startups else ", ".join(s.name for s in snapshot.startup_apps[:5])
        findings.append(
            Finding(
                id="finding_startup_load",
                category="startup_load",
                severity="medium" if score >= 75 else "low",
                impact_score=score,
                title=f"Startup load: {len(snapshot.startup_apps)} startup entries ({len(heavy_startups)} non-essential candidates)",
                evidence=f"Detected {len(snapshot.startup_apps)} Win32_StartupCommand entries including: {sample_names}.",
                recommendation_hint="Audit and disable non-essential startup entries one at a time via Task Manager or HKCU Run.",
            )
        )
        changes.append(
            ChangeItem(
                id="audit_startup_apps",
                title="Export HKCU/HKLM Startup entries backup & list disable candidates",
                category="startup_load",
                tier_target="all",
                form_factor_target="all",
                impact_score=score,
                risk_level="low",
                requires_admin=False,
                modifies_registry_or_gpo=False,
                evidence=f"{len(snapshot.startup_apps)} startup apps found ({sample_names}).",
                why="Every autostart app competes for disk I/O and CPU at login and holds RAM all day. Exporting the startup list first guarantees you know exact commands before disabling any entry.",
                capture_original_ps="Get-CimInstance Win32_StartupCommand | Select-Object Name,Command,Location | ConvertTo-Json -Compress",
                apply_ps=(
                    "Get-CimInstance Win32_StartupCommand -ErrorAction SilentlyContinue | "
                    "Select-Object Name, Location, Command | Format-Table -AutoSize -Wrap"
                ),
                undo_ps='Write-Host "Read-only startup audit; no entries were modified."',
                verify_ps="(Get-CimInstance Win32_StartupCommand -ErrorAction SilentlyContinue).Count",
                manual_only=True,
            )
        )

    # ------------------------------------------------------------------
    # 7. OEM BLOATWARE DAEMONS (especially Modern / High-End)
    # ------------------------------------------------------------------
    oem_services = _find_oem_services(snapshot)
    if oem_services:
        svc_summary = ", ".join(f"{name} ({display})" for name, display, _ in oem_services[:4])
        score = 76 if profile.tier == "modern" else 68
        findings.append(
            Finding(
                id="finding_oem_bloat_services",
                category="oem_bloat",
                severity="medium",
                impact_score=score,
                title=f"Detected {len(oem_services)} running OEM/third-party background daemon(s)",
                evidence=f"Running non-Microsoft services: {svc_summary}.",
                recommendation_hint="Set non-essential OEM telemetry/updater services to Manual startup (never delete) so they can be restored instantly.",
            )
        )
        first_svc_name, first_svc_display, first_reason = oem_services[0]
        safe_svc = first_svc_name.replace("'", "''")
        changes.append(
            ChangeItem(
                id=f"manual_oem_service_{re.sub(r'[^a-zA-Z0-9_]+', '_', first_svc_name.lower())}",
                title=f"Set OEM service '{first_svc_display}' ({first_svc_name}) to Manual startup",
                category="oem_bloat",
                tier_target="modern",
                form_factor_target="all",
                impact_score=score,
                risk_level="medium",
                requires_admin=True,
                modifies_registry_or_gpo=True,
                evidence=f"Service '{first_svc_name}' ({first_reason}) is currently Running.",
                why="OEM helper and updater daemons wake the CPU periodically and inject background interrupts. Setting StartupType to Manual (rather than deleting) prevents auto-launch while remaining 100% reversible.",
                capture_original_ps=f"(Get-CimInstance Win32_Service -Filter \"Name='{safe_svc}'\" -ErrorAction SilentlyContinue).StartMode",
                apply_ps=(
                    f"Stop-Service -Name '{safe_svc}' -Force -ErrorAction SilentlyContinue; "
                    f"Set-Service -Name '{safe_svc}' -StartupType Manual -ErrorAction SilentlyContinue; "
                    f"Write-Host \"Service '{safe_svc}' stopped and set to Manual.\""
                ),
                undo_ps=(
                    f"Set-Service -Name '{safe_svc}' -StartupType Automatic -ErrorAction SilentlyContinue; "
                    f"Start-Service -Name '{safe_svc}' -ErrorAction SilentlyContinue; "
                    f"Write-Host \"Service '{safe_svc}' restored to Automatic and started.\""
                ),
                verify_ps=f"(Get-CimInstance Win32_Service -Filter \"Name='{safe_svc}'\" -ErrorAction SilentlyContinue) | Select-Object Name,State,StartMode",
            )
        )

    # ------------------------------------------------------------------
    # 8. TELEMETRY INTERRUPTS (DiagTrack — Modern / High-End)
    # ------------------------------------------------------------------
    if snapshot.tunables.diagtrack_status and snapshot.tunables.diagtrack_status.lower() == "running":
        score = 64 if profile.tier == "modern" else 52
        findings.append(
            Finding(
                id="finding_telemetry_diagtrack",
                category="cpu_contention",
                severity="low",
                impact_score=score,
                title="Connected User Experiences and Telemetry (DiagTrack) service is running",
                evidence=f"DiagTrack service status = {snapshot.tunables.diagtrack_status}.",
                recommendation_hint="Set DiagTrack to Manual startup to reduce background telemetry wakeups and disk writes.",
            )
        )
        changes.append(
            ChangeItem(
                id="disable_diagtrack_telemetry",
                title="Set Windows Telemetry service (DiagTrack) to Manual startup",
                category="cpu_contention",
                tier_target="modern",
                form_factor_target="all",
                impact_score=score,
                risk_level="low",
                requires_admin=True,
                modifies_registry_or_gpo=True,
                evidence=f"DiagTrack status is currently '{snapshot.tunables.diagtrack_status}'.",
                why="DiagTrack periodically collects and uploads diagnostic telemetry, causing background disk I/O and CPU interrupts. Setting it to Manual is safe and fully reversible.",
                capture_original_ps="(Get-CimInstance Win32_Service -Filter \"Name='DiagTrack'\" -ErrorAction SilentlyContinue).StartMode",
                apply_ps=(
                    "Stop-Service -Name 'DiagTrack' -Force -ErrorAction SilentlyContinue; "
                    "Set-Service -Name 'DiagTrack' -StartupType Manual -ErrorAction SilentlyContinue; "
                    "Write-Host 'DiagTrack stopped and set to Manual.'"
                ),
                undo_ps=(
                    "Set-Service -Name 'DiagTrack' -StartupType Automatic -ErrorAction SilentlyContinue; "
                    "Start-Service -Name 'DiagTrack' -ErrorAction SilentlyContinue; "
                    "Write-Host 'DiagTrack restored to Automatic and started.'"
                ),
                verify_ps="(Get-CimInstance Win32_Service -Filter \"Name='DiagTrack'\" -ErrorAction SilentlyContinue).StartMode",
            )
        )

    # ------------------------------------------------------------------
    # 9. NVMe / SSD TRIM & OPTIMIZATION CHECK (Modern / SSD)
    # ------------------------------------------------------------------
    has_ssd = any(
        (d.media_type or "").lower() == "ssd" or (d.bus_type or "").lower() == "nvme"
        for d in snapshot.physical_disks
    )
    if has_ssd and not unhealthy_disks and profile.tier in ("modern", "midrange"):
        ssd_names = ", ".join(d.friendly_name for d in snapshot.physical_disks if (d.media_type or "").lower() == "ssd" or (d.bus_type or "").lower() == "nvme")
        changes.append(
            ChangeItem(
                id="nvme_ssd_retrim",
                title="Run native Windows SSD/NVMe ReTrim on C: (no defrag)",
                category="storage_saturation",
                tier_target="modern",
                form_factor_target="all",
                impact_score=58,
                risk_level="low",
                requires_admin=True,
                modifies_registry_or_gpo=False,
                evidence=f"Detected healthy SSD/NVMe storage: {ssd_names}.",
                why="Running native Optimize-Volume -ReTrim tells the NVMe/SSD controller which blocks are free, maintaining sustained write speeds without defragmenting flash cells.",
                capture_original_ps="fsutil behavior query DisableDeleteNotify",
                apply_ps="Optimize-Volume -DriveLetter C -ReTrim -Verbose -ErrorAction SilentlyContinue",
                undo_ps='Write-Host "ReTrim is a non-destructive flash maintenance command; no settings were changed."',
                verify_ps="fsutil behavior query DisableDeleteNotify",
            )
        )

    # ------------------------------------------------------------------
    # 10. LOW-RISK UI RESPONSIVENESS TWEAK (HKCU MenuShowDelay — safe, reversible)
    # ------------------------------------------------------------------
    try:
        delay_val = int(snapshot.tunables.menu_show_delay_ms) if snapshot.tunables.menu_show_delay_ms is not None else 400
    except ValueError:
        delay_val = 400

    if delay_val > 100:
        findings.append(
            Finding(
                id="finding_menu_show_delay",
                category="ui_overhead",
                severity="low",
                impact_score=45,
                title=f"Windows menu animation delay is {delay_val} ms (default 400 ms)",
                evidence=f"HKCU\\Control Panel\\Desktop\\MenuShowDelay = {delay_val} ms.",
                recommendation_hint="Reduce MenuShowDelay to 100 ms for snappier classic/context menu response (100% reversible HKCU setting).",
            )
        )
        changes.append(
            ChangeItem(
                id="reduce_menu_show_delay",
                title=f"Reduce Windows MenuShowDelay from {delay_val} ms to 100 ms (HKCU)",
                category="ui_overhead",
                tier_target="all",
                form_factor_target="all",
                impact_score=45,
                risk_level="low",
                requires_admin=False,
                modifies_registry_or_gpo=True,
                evidence=f"Current HKCU\\Control Panel\\Desktop\\MenuShowDelay is {delay_val} ms.",
                why="Windows artificially waits 400 ms before opening hover/sub-menus. Lowering this to 100 ms makes desktop navigation feel noticeably snappier with zero stability risk.",
                capture_original_ps="(Get-ItemProperty -Path 'HKCU:\\Control Panel\\Desktop' -Name 'MenuShowDelay' -ErrorAction SilentlyContinue).MenuShowDelay",
                apply_ps=(
                    "Set-ItemProperty -Path 'HKCU:\\Control Panel\\Desktop' -Name 'MenuShowDelay' -Type String -Value '100' -ErrorAction SilentlyContinue; "
                    "Write-Host 'MenuShowDelay set to 100 ms.'"
                ),
                undo_ps=(
                    f"Set-ItemProperty -Path 'HKCU:\\Control Panel\\Desktop' -Name 'MenuShowDelay' -Type String -Value '{delay_val}' -ErrorAction SilentlyContinue; "
                    f"Write-Host 'MenuShowDelay restored to {delay_val} ms.'"
                ),
                verify_ps="(Get-ItemProperty -Path 'HKCU:\\Control Panel\\Desktop' -Name 'MenuShowDelay' -ErrorAction SilentlyContinue).MenuShowDelay",
            )
        )

    # ------------------------------------------------------------------
    # 11. UPTIME HYGIENE
    # ------------------------------------------------------------------
    if snapshot.uptime_hours >= 168.0:  # > 7 days
        findings.append(
            Finding(
                id="finding_high_uptime",
                category="ram_pressure",
                severity="low",
                impact_score=50,
                title=f"System uptime is {snapshot.uptime_hours:.1f} hours ({snapshot.uptime_hours / 24:.1f} days) without a full reboot",
                evidence=f"Last boot: {snapshot.last_boot} (uptime {snapshot.uptime_hours:.1f} hours).",
                recommendation_hint="Perform a full Restart (not Fast Startup Shutdown) to clear kernel pool and pending Windows Updates.",
            )
        )

    # Sort findings and changes strictly by impact_score descending (highest impact first)
    findings.sort(key=lambda f: f.impact_score, reverse=True)
    changes.sort(key=lambda c: c.impact_score, reverse=True)

    return OptimizationPlan(
        snapshot_timestamp=snapshot.timestamp_utc,
        computer_name=snapshot.computer_name,
        hardware_profile=profile,
        findings=findings,
        changes=changes,
        warnings=warnings,
    )


def format_phase2_plan(plan: OptimizationPlan) -> str:
    """Render the prioritized Phase 2 plan with evidence, 'why', and copy-paste-safe code."""
    lines: list[str] = []
    hp = plan.hardware_profile

    lines.append("==================================================================")
    lines.append(f"PHASE 2 — PRIORITIZED OPTIMIZATION PLAN ({plan.computer_name})")
    lines.append("==================================================================")
    lines.append(f"Hardware Tier : {hp.tier.upper()} ({hp.form_factor.upper()})")
    lines.append(f"Rationale     : {hp.rationale}")

    if plan.warnings:
        lines.append("\n[!] IMPORTANT WARNINGS:")
        for w in plan.warnings:
            lines.append(f"  * {w}")

    lines.append(f"\n--- RANKED FINDINGS ({len(plan.findings)} detected, bottleneck first) ---")
    if not plan.findings:
        lines.append("  No major bottlenecks detected! This system is already in healthy shape.")
    else:
        for idx, f in enumerate(plan.findings, 1):
            lines.append(f"  {idx}. [{f.severity.upper()} | impact={f.impact_score}] {f.title}")
            lines.append(f"     Evidence : {f.evidence}")
            lines.append(f"     Action   : {f.recommendation_hint}")

    lines.append(f"\n--- ORDERED CHANGE LIST ({len(plan.changes)} reversible step(s), apply ONE at a time) ---")
    if not plan.changes:
        lines.append("  No changes recommended at this time.")
    else:
        for idx, c in enumerate(plan.changes, 1):
            admin_str = "Admin required" if c.requires_admin else "Standard user OK"
            reg_str = "Registry/GPO/Service" if c.modifies_registry_or_gpo else "Non-registry"
            mode_str = " [ADVISORY / READ-ONLY]" if c.manual_only else ""
            lines.append(f"\n  [{idx}] {c.title}{mode_str}")
            lines.append(f"      ID       : {c.id}")
            lines.append(f"      Impact   : {c.impact_score}/100 | Risk: {c.risk_level} | {admin_str} | {reg_str}")
            lines.append(f"      Evidence : {c.evidence}")
            lines.append(f"      Why      : {c.why}")
            lines.append(f"      Apply PS : {c.apply_ps}")
            lines.append(f"      Undo PS  : {c.undo_ps}")

    return "\n".join(lines)
