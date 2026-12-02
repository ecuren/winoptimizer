# WinOptimizer — Safe, Hardware-Aware Windows 10/11 Optimization Agent

WinOptimizer makes a Windows 10/11 PC faster and more reliable without risking it. Built for the **Create AI Agents Championship** with zero third-party Python dependencies (Python 3.10+ stdlib + native Windows PowerShell only).

## The Three Jobs

1. **Diagnose first (`Phase 1`).** Runs a read-only PowerShell diagnostic on the real machine (hardware specs, uptime, power plan, storage capacity & health, top 15 processes by cumulative CPU time, startup apps, and running non-Microsoft background services) before recommending anything.
2. **Recommend a prioritized, reversible plan (`Phase 2`).** Classifies the machine (Legacy / Midrange / Modern × Laptop / Desktop), ranks findings bottleneck-first with exact diagnostic numbers, explains the "why" for every change, and provides copy-paste-safe PowerShell + exact Undo commands. Zero snake-oil software.
3. **Apply safely & learn from feedback (`Phase 3`).** Creates a Windows System Restore point before system changes, records the original setting value first, applies **one change at a time**, logs everything to `data/changelog.json` and `data/changelog.md`, asks *"Did this help, or do you want it reverted?"*, and reverts immediately on request.

## Quick Start

Open PowerShell (recommended: **Run as Administrator** for full disk health, Restore Points, Defender, and service visibility) in this folder:

```powershell
# Interactive 3-job agent session (Diagnose -> Plan -> Apply one at a time -> Feedback/Revert -> Summary)
python run_winoptimizer.py

# Safe dry-run preview of the interactive flow
python run_winoptimizer.py interactive --dry-run
```

### Subcommands (great for demos & scripting)

```powershell
# Phase 1: Run read-only diagnostic and save snapshot
python run_winoptimizer.py diagnose

# Standalone fixed PowerShell diagnostic script (exact brief script)
powershell -ExecutionPolicy Bypass -File scripts/diagnose.ps1

# Phase 2: Generate hardware-tiered, prioritized plan from latest snapshot
python run_winoptimizer.py plan

# Phase 3: Apply ONE change by ID (with Restore Point + original-state capture + logging)
python run_winoptimizer.py apply reduce_menu_show_delay

# Record user feedback
python run_winoptimizer.py feedback <record_id> --result helped --notes "Menus feel snappier"

# Revert immediately on request
python run_winoptimizer.py revert <record_id> --reason "Prefer original timing"

# View full audit log or concise session summary
python run_winoptimizer.py log
python run_winoptimizer.py summary
```

## Optional Local LLM Briefing

WinOptimizer works 100% deterministically offline with zero API keys. To add a plain-English local LLM briefing (Ollama, LM Studio, or any OpenAI-compatible server), set:

```powershell
$env:WINOPTIMIZER_LLM_URL = "http://localhost:11434/v1/chat/completions"
$env:WINOPTIMIZER_LLM_MODEL = "llama3.1:8b"
python run_winoptimizer.py plan --use-llm
```

## Tests & Fixed Evaluation Set

```powershell
# Unit & integration tests
python -m unittest discover -s tests -v

# Fixed evaluation set (Legacy Laptop, Modern Desktop, Tuned Family Laptop, Degraded Disk Edge Case)
python eval/run_eval.py
```

## Project Layout

- `scripts/diagnose.ps1` — Exact fixed Phase 1 read-only PowerShell diagnostic script.
- `scripts/diagnose_json.ps1` — Structured JSON diagnostic collector for Phase 2 analysis.
- `winoptimizer/diagnostics.py` — Phase 1 runner & report formatter.
- `winoptimizer/planner.py` — Phase 2 hardware tiering, bottleneck ranking & reversible change catalog.
- `winoptimizer/safety.py` — Elevation check, System Restore point creation, original-state capture, safe apply & revert.
- `winoptimizer/changelog.py` — Persistent JSON + Markdown audit log and session summary.
- `winoptimizer/llm.py` — Optional local LLM client enforcing all 7 rules.
- `winoptimizer/cli.py` — Interactive 3-job agent loop & CLI subcommands.
- `eval/run_eval.py` & `eval/fixtures/` — Fixed evaluation set and report generator.
- `tests/test_winoptimizer.py` — Automated verification suite.
