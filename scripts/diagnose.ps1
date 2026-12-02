#Requires -Version 5.1
<#
.SYNOPSIS
    WinOptimizer Phase 1 Diagnostic Script (Read-Only)
.DESCRIPTION
    Collects system specs, uptime, active power plan, storage capacity & health,
    top 15 processes by cumulative CPU time, startup applications, and running
    non-Microsoft background services. Run elevated (Run as Administrator) for
    complete disk and service visibility.
#>

Write-Host "=== 1. SYSTEM SPECS, UPTIME & POWER PLAN ===" -ForegroundColor Cyan
$os = Get-CimInstance Win32_OperatingSystem
$cpu = Get-CimInstance Win32_Processor
Write-Host "OS: $($os.Caption) ($($os.OSArchitecture)) - Build $($os.BuildNumber)"
Write-Host "CPU: $($cpu.Name) ($($cpu.NumberOfCores) Cores / $($cpu.NumberOfLogicalProcessors) Threads)"
Write-Host "RAM: $([math]::Round($os.TotalVisibleMemorySize/1MB,1)) GB Total / $([math]::Round($os.FreePhysicalMemory/1MB,1)) GB Free"
Write-Host "Last Boot: $($os.LastBootUpTime) | Uptime: $((Get-Date) - $os.LastBootUpTime)"
powercfg /getactivescheme

Write-Host "`n=== 2. STORAGE CAPACITY & HEALTH ===" -ForegroundColor Cyan
Get-Volume | Where-Object {$_.DriveLetter -ne $null} | Select-Object DriveLetter, FileSystemLabel, @{Name="Size(GB)";Expression={[math]::Round($_.Size/1GB,2)}}, @{Name="Free(GB)";Expression={[math]::Round($_.SizeRemaining/1GB,2)}}, @{Name="Free(%)";Expression={if ($_.Size -gt 0) {[math]::Round(($_.SizeRemaining/$_.Size)*100,2)} else {0}}} | Format-Table -AutoSize
Get-PhysicalDisk | Select-Object FriendlyName, MediaType, HealthStatus, OperationalStatus | Format-Table -AutoSize

Write-Host "`n=== 3. TOP 15 BY CUMULATIVE CPU TIME (since each process started - NOT a live reading) ===" -ForegroundColor Cyan
Get-Process | Where-Object {$_.CPU -ne $null} | Sort-Object CPU -Descending | Select-Object -First 15 -Property Id, ProcessName, @{Name="CPU_Time(s)";Expression={[math]::Round($_.CPU,1)}}, @{Name="RAM(MB)";Expression={[math]::Round($_.WorkingSet/1MB,1)}}, Responding | Format-Table -AutoSize

Write-Host "`n=== 4. STARTUP APPLICATIONS ===" -ForegroundColor Cyan
Get-CimInstance -Class Win32_StartupCommand | Select-Object Name, Command, Location | Format-Table -AutoSize -Wrap

Write-Host "`n=== 5. RUNNING NON-MICROSOFT BACKGROUND SERVICES ===" -ForegroundColor Cyan
Get-CimInstance Win32_Service | Where-Object {$_.State -eq 'Running' -and $_.PathName -notmatch 'Windows\\(system32|SysWOW64|SystemApps)' -and $_.PathName -notmatch 'Microsoft'} | Select-Object Name, DisplayName, StartMode | Format-Table -AutoSize -Wrap
