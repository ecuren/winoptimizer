# WinOptimizer Fixed Evaluation Set Report

Automated verification of hardware tiering, bottleneck ranking, reversibility, and honest edge-case handling.

**Result:** 8/8 checks passed (`PASS`)

| Check | Status | Details |
|---|---|---|
| Legacy Laptop — classified as legacy + laptop | PASS | Got legacy/laptop |
| Legacy Laptop — recommends transparency, Defender CPU cap, WSL cage, Balanced power plan | PASS | Changes: ['enable_storage_sense', 'disable_ui_transparency', 'cage_wsl_memory', 'throttle_defender_scan_cpu', 'set_laptop_balanced', 'manual_oem_service_supportassistagent', 'audit_startup_apps', 'disable_diagtrack_telemetry', 'reduce_menu_show_delay'] |
| Modern Desktop — classified as modern + desktop | PASS | Got modern/desktop |
| Modern Desktop — recommends High Performance, OEM daemon manual, DiagTrack manual, NVMe ReTrim (NOT legacy transparency) | PASS | Changes: ['manual_oem_service_armourycrateservice', 'set_desktop_high_performance', 'audit_startup_apps', 'disable_diagtrack_telemetry', 'nvme_ssd_retrim', 'reduce_menu_show_delay'] |
| Family Laptop (already tuned) — minimal/no unnecessary changes | PASS | Findings=0, Changes=['nvme_ssd_retrim'] |
| Degraded Disk — surfaces CRITICAL disk health warning as #1 priority and flags non-admin | PASS | Top finding=Physical disk health warning detected, warnings=2 |
| All Plans — 100% of changes have evidence, 'why', and Undo PowerShell | PASS | Checked all 4 profiles |
| All Plans — Zero snake-oil software recommendations | PASS | Native Windows tools/Registry/PowerShell only |

## Real Machine Before/After Log Template
Record live runs on your test machines (ASUS TUF Gaming A14, Acer Ryzen AI 9 laptop, legacy laptop, family PC) using:
```powershell
python run_winoptimizer.py diagnose --out eval/results/<machine>_before.json
python run_winoptimizer.py plan --snapshot eval/results/<machine>_before.json
# Apply ONE change, capture feedback or revert, then run after-snapshot:
python run_winoptimizer.py diagnose --out eval/results/<machine>_after.json
```