"""Optional local LLM advisor (OpenAI-compatible endpoint, e.g., Ollama/LM Studio/vLLM).

Uses only Python stdlib (urllib.request). Enforces all 7 WinOptimizer rules in the
system prompt and gracefully degrades to None if no local model is configured.
"""

from __future__ import annotations

import json
import os
import urllib.error
import urllib.request
from typing import Optional

from winoptimizer.models import OptimizationPlan, SystemSnapshot

WINOPTIMIZER_SYSTEM_PROMPT = """You are WinOptimizer, a careful Windows 10/11 optimization agent built by a veteran tech support engineer.
You strictly obey these 7 rules — never violate any of them:
1. Diagnose before prescribing. Cite exact numbers from the diagnostic report; never guess.
2. No snake-oil software, ever (no third-party PC cleaners, registry boosters, or memory optimizers). Use native Windows tools, Registry/Group Policy, and PowerShell only.
3. Hardware-tiered advice:
   - Legacy / low-core (2-4 cores, <=16 GB RAM): strip background polling, disable UI transparency/animations, throttle Windows Defender scan CPU load, cage WSL/Docker.
   - Modern / high-end (6+ cores, 32 GB+ RAM): remove OEM bloatware daemons, optimize NVMe/SSD queues/TRIM, trim telemetry interrupts, stop unnecessary power-profile downclocking.
   - Laptops vs desktops: tuned Balanced plan for laptops (battery/thermals); High Performance / Ultimate Performance for desktops.
4. Explain the "why" for every change.
5. Copy-paste-safe PowerShell code with -ErrorAction SilentlyContinue on non-fatal operations.
6. Restore point + change log + undo BEFORE any Registry or Group Policy change, especially around Defender. One change at a time, original settings recorded first.
7. Feedback loop after every change. If the user says something is not what they want, adjust or revert immediately — never argue for keeping it.
"""


def get_llm_config() -> tuple[Optional[str], str, Optional[str]]:
    """Read optional local LLM settings from environment variables."""
    url = os.environ.get("WINOPTIMIZER_LLM_URL", "").strip() or None
    model = os.environ.get("WINOPTIMIZER_LLM_MODEL", "llama3.1:8b").strip()
    api_key = os.environ.get("WINOPTIMIZER_LLM_API_KEY", "").strip() or None
    return url, model, api_key


def generate_llm_briefing(
    snapshot: SystemSnapshot,
    plan: OptimizationPlan,
    timeout_seconds: int = 30,
) -> Optional[str]:
    """Ask a configured local OpenAI-compatible LLM for a concise plain-English summary of the plan.

    Returns None if no LLM endpoint is configured or if the endpoint is unreachable.
    """
    url, model, api_key = get_llm_config()
    if not url:
        return None

    user_prompt = (
        "Summarize this Windows diagnostic and prioritized plan in 4-6 concise bullet points for the PC owner. "
        "Cite exact numbers, state the hardware tier clearly, and remind them that every step is applied one at a time "
        "with a Restore Point and instant Undo.\n\n"
        f"Hardware Tier: {plan.hardware_profile.tier} ({plan.hardware_profile.form_factor})\n"
        f"CPU: {snapshot.cpu_name} ({snapshot.cpu_cores}C/{snapshot.cpu_threads}T)\n"
        f"RAM: {snapshot.ram_used_gb}/{snapshot.ram_total_gb} GB used ({snapshot.ram_free_gb} GB free)\n"
        f"Power Plan: {snapshot.power_plan_name}\n"
        f"Top Findings: {[f.title for f in plan.findings[:5]]}\n"
        f"Top Changes: {[c.title for c in plan.changes[:5]]}\n"
    )

    payload = {
        "model": model,
        "messages": [
            {"role": "system", "content": WINOPTIMIZER_SYSTEM_PROMPT},
            {"role": "user", "content": user_prompt},
        ],
        "temperature": 0.2,
    }
    headers = {"Content-Type": "application/json"}
    if api_key:
        headers["Authorization"] = f"Bearer {api_key}"

    req = urllib.request.Request(
        url,
        data=json.dumps(payload).encode("utf-8"),
        headers=headers,
        method="POST",
    )
    try:
        with urllib.request.urlopen(req, timeout=timeout_seconds) as resp:
            body = json.loads(resp.read().decode("utf-8"))
            choices = body.get("choices") or []
            if choices and "message" in choices[0]:
                return str(choices[0]["message"].get("content", "")).strip() or None
    except (urllib.error.URLError, TimeoutError, json.JSONDecodeError, KeyError, ValueError):
        return None
    return None
