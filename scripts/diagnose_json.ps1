#Requires -Version 5.1
<#
.SYNOPSIS
    WinOptimizer Phase 1 Structured JSON Diagnostic Collector (Read-Only)
.DESCRIPTION
    Collects the exact same 5 diagnostic sections as diagnose.ps1 plus hardware
    form-factor detection (laptop vs desktop) and safe read-only state checks
    (UI transparency, animations, Defender CPU cap, telemetry service) so
    WinOptimizer Phase 2 can generate evidence-backed, hardware-tiered plans.
#>

$ErrorActionPreference = 'SilentlyContinue'

$isAdmin = ([Security.Principal.WindowsPrincipal] [Security.Principal.WindowsIdentity]::GetCurrent()).IsInRole(
    [Security.Principal.WindowsBuiltInRole]::Administrator
)

$os = Get-CimInstance Win32_OperatingSystem
$cpu = Get-CimInstance Win32_Processor | Select-Object -First 1
$cs = Get-CimInstance Win32_ComputerSystem
$battery = Get-CimInstance Win32_Battery
$enclosure = Get-CimInstance Win32_SystemEnclosure | Select-Object -First 1

# Determine laptop vs desktop via battery presence or portable chassis types
# Chassis types: 8=Portable, 9=Laptop, 10=Notebook, 11=Hand Held, 14=Sub Notebook, 30=Tablet, 31=Convertible, 32=Detachable
$portableChassisTypes = @(8, 9, 10, 11, 14, 30, 31, 32)
$hasPortableChassis = $false
if ($enclosure -and $enclosure.ChassisTypes) {
    foreach ($ct in $enclosure.ChassisTypes) {
        if ($portableChassisTypes -contains [int]$ct) {
            $hasPortableChassis = $true
            break
        }
    }
}
$isLaptop = ($null -ne $battery) -or $hasPortableChassis

$uptimeSpan = if ($os.LastBootUpTime) { (Get-Date) - $os.LastBootUpTime } else { [TimeSpan]::Zero }
$powerSchemeRaw = (powercfg /getactivescheme 2>&1 | Out-String).Trim()
$powerGuid = ""
$powerName = $powerSchemeRaw
if ($powerSchemeRaw -match '([0-9a-fA-F]{8}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{12})\s*\(([^)]+)\)') {
    $powerGuid = $Matches[1]
    $powerName = $Matches[2]
}

$volumes = @(Get-Volume | Where-Object { $_.DriveLetter -ne $null } | ForEach-Object {
    $sizeGb = [math]::Round($_.Size / 1GB, 2)
    $freeGb = [math]::Round($_.SizeRemaining / 1GB, 2)
    $freePct = if ($_.Size -gt 0) { [math]::Round(($_.SizeRemaining / $_.Size) * 100, 2) } else { 0 }
    [PSCustomObject]@{
        drive_letter = [string]$_.DriveLetter
        label        = [string]$_.FileSystemLabel
        size_gb      = $sizeGb
        free_gb      = $freeGb
        free_pct     = $freePct
    }
})

$disks = @(Get-PhysicalDisk | ForEach-Object {
    [PSCustomObject]@{
        friendly_name      = [string]$_.FriendlyName
        media_type         = [string]$_.MediaType
        health_status      = [string]$_.HealthStatus
        operational_status = [string]$_.OperationalStatus
        bus_type           = [string]$_.BusType
    }
})

$topProcesses = @(Get-Process | Where-Object { $_.CPU -ne $null } | Sort-Object CPU -Descending | Select-Object -First 15 | ForEach-Object {
    [PSCustomObject]@{
        pid        = [int]$_.Id
        name       = [string]$_.ProcessName
        cpu_time_s = [math]::Round($_.CPU, 1)
        ram_mb     = [math]::Round($_.WorkingSet / 1MB, 1)
        responding = [bool]$_.Responding
    }
})

$startupApps = @(Get-CimInstance -Class Win32_StartupCommand | ForEach-Object {
    [PSCustomObject]@{
        name     = [string]$_.Name
        command  = [string]$_.Command
        location = [string]$_.Location
    }
})

$nonMsServices = @(Get-CimInstance Win32_Service | Where-Object {
    $_.State -eq 'Running' -and
    $_.PathName -notmatch 'Windows\\(system32|SysWOW64|SystemApps)' -and
    $_.PathName -notmatch 'Microsoft'
} | ForEach-Object {
    [PSCustomObject]@{
        name         = [string]$_.Name
        display_name = [string]$_.DisplayName
        start_mode   = [string]$_.StartMode
        path_name    = [string]$_.PathName
    }
})

# Safe read-only checks for common tunable settings
$transparencyEnabled = $null
try {
    $val = Get-ItemPropertyValue -Path 'HKCU:\Software\Microsoft\Windows\CurrentVersion\Themes\Personalize' -Name 'EnableTransparency' -ErrorAction Stop
    $transparencyEnabled = ([int]$val -eq 1)
} catch {}

$visualFxSetting = $null
try {
    $visualFxSetting = [int](Get-ItemPropertyValue -Path 'HKCU:\Software\Microsoft\Windows\CurrentVersion\Explorer\VisualEffects' -Name 'VisualFXSetting' -ErrorAction Stop)
} catch {}

$menuShowDelay = $null
try {
    $menuShowDelay = [string](Get-ItemPropertyValue -Path 'HKCU:\Control Panel\Desktop' -Name 'MenuShowDelay' -ErrorAction Stop)
} catch {}

$defenderScanCpu = $null
try {
    $mp = Get-MpPreference -ErrorAction Stop
    $defenderScanCpu = [int]$mp.ScanAvgCPULoadFactor
} catch {}

$diagTrackStatus = $null
try {
    $svc = Get-Service -Name 'DiagTrack' -ErrorAction Stop
    $diagTrackStatus = [string]$svc.Status
} catch {}

$wslInstalled = $false
$wslConfigExists = Test-Path (Join-Path $env:USERPROFILE '.wslconfig')
if (Get-Command wsl.exe -ErrorAction SilentlyContinue) {
    $wslInstalled = $true
}

$totalRamGb = if ($os.TotalVisibleMemorySize) { [math]::Round($os.TotalVisibleMemorySize / 1MB, 1) } else { 0 }
$freeRamGb = if ($os.FreePhysicalMemory) { [math]::Round($os.FreePhysicalMemory / 1MB, 1) } else { 0 }

$result = [PSCustomObject]@{
    timestamp_utc    = (Get-Date).ToUniversalTime().ToString("o")
    computer_name    = [string]$env:COMPUTERNAME
    manufacturer     = [string]$cs.Manufacturer
    model            = [string]$cs.Model
    is_admin         = [bool]$isAdmin
    is_laptop        = [bool]$isLaptop
    os_caption       = [string]$os.Caption
    os_arch          = [string]$os.OSArchitecture
    os_build         = [string]$os.BuildNumber
    cpu_name         = [string]$cpu.Name
    cpu_cores        = [int]$cpu.NumberOfCores
    cpu_threads      = [int]$cpu.NumberOfLogicalProcessors
    ram_total_gb     = $totalRamGb
    ram_free_gb      = $freeRamGb
    last_boot        = if ($os.LastBootUpTime) { $os.LastBootUpTime.ToString("o") } else { "" }
    uptime_hours     = [math]::Round($uptimeSpan.TotalHours, 1)
    power_plan_raw   = $powerSchemeRaw
    power_plan_guid  = $powerGuid
    power_plan_name  = $powerName
    volumes          = $volumes
    physical_disks   = $disks
    top_processes    = $topProcesses
    startup_apps     = $startupApps
    non_ms_services  = $nonMsServices
    tunables         = [PSCustomObject]@{
        transparency_enabled = $transparencyEnabled
        visual_fx_setting    = $visualFxSetting
        menu_show_delay_ms   = $menuShowDelay
        defender_scan_cpu    = $defenderScanCpu
        diagtrack_status     = $diagTrackStatus
        wsl_installed        = $wslInstalled
        wsl_config_exists    = $wslConfigExists
    }
}

$result | ConvertTo-Json -Depth 6 -Compress
