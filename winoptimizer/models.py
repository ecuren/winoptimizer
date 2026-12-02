"""Core data models for WinOptimizer."""

from __future__ import annotations

from dataclasses import asdict, dataclass, field
from typing import Any, Optional


@dataclass
class VolumeInfo:
    drive_letter: str
    label: str
    size_gb: float
    free_gb: float
    free_pct: float


@dataclass
class PhysicalDiskInfo:
    friendly_name: str
    media_type: str
    health_status: str
    operational_status: str
    bus_type: str = ""


@dataclass
class ProcessInfo:
    pid: int
    name: str
    cpu_time_s: float
    ram_mb: float
    responding: bool = True


@dataclass
class StartupAppInfo:
    name: str
    command: str
    location: str


@dataclass
class ServiceInfo:
    name: str
    display_name: str
    start_mode: str
    path_name: str = ""


@dataclass
class TunablesState:
    transparency_enabled: Optional[bool] = None
    visual_fx_setting: Optional[int] = None
    menu_show_delay_ms: Optional[str] = None
    defender_scan_cpu: Optional[int] = None
    diagtrack_status: Optional[str] = None
    wsl_installed: bool = False
    wsl_config_exists: bool = False


@dataclass
class SystemSnapshot:
    timestamp_utc: str
    computer_name: str
    manufacturer: str
    model: str
    is_admin: bool
    is_laptop: bool
    os_caption: str
    os_arch: str
    os_build: str
    cpu_name: str
    cpu_cores: int
    cpu_threads: int
    ram_total_gb: float
    ram_free_gb: float
    last_boot: str
    uptime_hours: float
    power_plan_raw: str
    power_plan_guid: str
    power_plan_name: str
    volumes: list[VolumeInfo] = field(default_factory=list)
    physical_disks: list[PhysicalDiskInfo] = field(default_factory=list)
    top_processes: list[ProcessInfo] = field(default_factory=list)
    startup_apps: list[StartupAppInfo] = field(default_factory=list)
    non_ms_services: list[ServiceInfo] = field(default_factory=list)
    tunables: TunablesState = field(default_factory=TunablesState)

    @property
    def ram_used_gb(self) -> float:
        return round(max(0.0, self.ram_total_gb - self.ram_free_gb), 1)

    @property
    def ram_used_pct(self) -> float:
        if self.ram_total_gb <= 0:
            return 0.0
        return round((self.ram_used_gb / self.ram_total_gb) * 100.0, 1)

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> "SystemSnapshot":
        return cls(
            timestamp_utc=str(data.get("timestamp_utc", "")),
            computer_name=str(data.get("computer_name", "UNKNOWN")),
            manufacturer=str(data.get("manufacturer", "")),
            model=str(data.get("model", "")),
            is_admin=bool(data.get("is_admin", False)),
            is_laptop=bool(data.get("is_laptop", False)),
            os_caption=str(data.get("os_caption", "")),
            os_arch=str(data.get("os_arch", "")),
            os_build=str(data.get("os_build", "")),
            cpu_name=str(data.get("cpu_name", "")),
            cpu_cores=int(data.get("cpu_cores", 0) or 0),
            cpu_threads=int(data.get("cpu_threads", 0) or 0),
            ram_total_gb=float(data.get("ram_total_gb", 0.0) or 0.0),
            ram_free_gb=float(data.get("ram_free_gb", 0.0) or 0.0),
            last_boot=str(data.get("last_boot", "")),
            uptime_hours=float(data.get("uptime_hours", 0.0) or 0.0),
            power_plan_raw=str(data.get("power_plan_raw", "")),
            power_plan_guid=str(data.get("power_plan_guid", "")),
            power_plan_name=str(data.get("power_plan_name", "")),
            volumes=[VolumeInfo(**v) for v in (data.get("volumes") or [])],
            physical_disks=[PhysicalDiskInfo(**d) for d in (data.get("physical_disks") or [])],
            top_processes=[ProcessInfo(**p) for p in (data.get("top_processes") or [])],
            startup_apps=[StartupAppInfo(**s) for s in (data.get("startup_apps") or [])],
            non_ms_services=[ServiceInfo(**s) for s in (data.get("non_ms_services") or [])],
            tunables=TunablesState(**(data.get("tunables") or {})),
        )


@dataclass
class HardwareProfile:
    tier: str  # "legacy" | "midrange" | "modern"
    form_factor: str  # "laptop" | "desktop"
    rationale: str


@dataclass
class Finding:
    id: str
    category: str  # "storage_health" | "ram_pressure" | "storage_saturation" | "cpu_contention" | "startup_load" | "power_profile" | "oem_bloat" | "ui_overhead"
    severity: str  # "critical" | "high" | "medium" | "low"
    impact_score: int  # 0-100, higher = address first
    title: str
    evidence: str
    recommendation_hint: str


@dataclass
class ChangeItem:
    id: str
    title: str
    category: str
    tier_target: str  # "legacy" | "modern" | "all"
    form_factor_target: str  # "laptop" | "desktop" | "all"
    impact_score: int
    risk_level: str  # "low" | "medium"
    requires_admin: bool
    modifies_registry_or_gpo: bool
    evidence: str
    why: str
    capture_original_ps: str
    apply_ps: str
    undo_ps: str
    verify_ps: str = ""
    manual_only: bool = False  # True when agent should advise rather than auto-run (e.g., hardware failure)

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


@dataclass
class OptimizationPlan:
    snapshot_timestamp: str
    computer_name: str
    hardware_profile: HardwareProfile
    findings: list[Finding]
    changes: list[ChangeItem]
    warnings: list[str] = field(default_factory=list)

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


@dataclass
class ChangeRecord:
    record_id: str
    timestamp_utc: str
    computer_name: str
    change_id: str
    title: str
    status: str  # "applied" | "reverted" | "failed" | "dry_run"
    restore_point_status: str
    original_state: str
    apply_ps: str
    undo_ps: str
    apply_output: str = ""
    revert_timestamp_utc: str = ""
    revert_output: str = ""
    user_feedback: str = ""  # "helped" | "no_effect" | "reverted" | "adjusted"
    feedback_notes: str = ""
    before_metrics: dict[str, Any] = field(default_factory=dict)
    after_metrics: dict[str, Any] = field(default_factory=dict)

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> "ChangeRecord":
        return cls(**data)
