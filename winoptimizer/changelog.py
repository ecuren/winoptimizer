"""Persistent JSON + Markdown change log, feedback tracking, and session summary."""

from __future__ import annotations

import json
import uuid
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Optional

from winoptimizer.models import ChangeItem, ChangeRecord

PROJECT_ROOT = Path(__file__).resolve().parent.parent
DEFAULT_DATA_DIR = PROJECT_ROOT / "data"


class ChangeLogStore:
    """Stores every change, original value, restore point status, feedback, and revert history."""

    def __init__(self, data_dir: Optional[Path] = None) -> None:
        self.data_dir = Path(data_dir) if data_dir else DEFAULT_DATA_DIR
        self.data_dir.mkdir(parents=True, exist_ok=True)
        self.json_path = self.data_dir / "changelog.json"
        self.md_path = self.data_dir / "changelog.md"

    def load_records(self) -> list[ChangeRecord]:
        if not self.json_path.exists():
            return []
        raw = json.loads(self.json_path.read_text(encoding="utf-8"))
        return [ChangeRecord.from_dict(item) for item in raw]

    def _save_records(self, records: list[ChangeRecord]) -> None:
        self.json_path.write_text(
            json.dumps([r.to_dict() for r in records], indent=2),
            encoding="utf-8",
        )
        self.md_path.write_text(self._render_markdown(records), encoding="utf-8")

    def add_record(
        self,
        computer_name: str,
        change: ChangeItem,
        status: str,
        restore_point_status: str,
        original_state: str,
        apply_output: str,
        before_metrics: Optional[dict[str, Any]] = None,
    ) -> ChangeRecord:
        records = self.load_records()
        record = ChangeRecord(
            record_id=f"chg_{datetime.now(timezone.utc).strftime('%Y%m%d_%H%M%S')}_{uuid.uuid4().hex[:6]}",
            timestamp_utc=datetime.now(timezone.utc).isoformat(),
            computer_name=computer_name,
            change_id=change.id,
            title=change.title,
            status=status,
            restore_point_status=restore_point_status,
            original_state=original_state,
            apply_ps=change.apply_ps,
            undo_ps=change.undo_ps,
            apply_output=apply_output,
            before_metrics=before_metrics or {},
        )
        records.append(record)
        self._save_records(records)
        return record

    def get_record(self, record_id: str) -> Optional[ChangeRecord]:
        for rec in self.load_records():
            if rec.record_id == record_id or rec.change_id == record_id:
                return rec
        return None

    def get_latest_applied(self, change_id: Optional[str] = None) -> Optional[ChangeRecord]:
        records = self.load_records()
        for rec in reversed(records):
            if rec.status == "applied":
                if change_id is None or rec.change_id == change_id or rec.record_id == change_id:
                    return rec
        return None

    def update_feedback(
        self,
        record_id: str,
        user_feedback: str,
        feedback_notes: str = "",
        after_metrics: Optional[dict[str, Any]] = None,
    ) -> Optional[ChangeRecord]:
        records = self.load_records()
        updated: Optional[ChangeRecord] = None
        for rec in records:
            if rec.record_id == record_id:
                rec.user_feedback = user_feedback
                rec.feedback_notes = feedback_notes
                if after_metrics is not None:
                    rec.after_metrics = after_metrics
                updated = rec
                break
        if updated:
            self._save_records(records)
        return updated

    def mark_reverted(
        self,
        record_id: str,
        revert_output: str,
        feedback_notes: str = "",
    ) -> Optional[ChangeRecord]:
        records = self.load_records()
        updated: Optional[ChangeRecord] = None
        for rec in records:
            if rec.record_id == record_id:
                rec.status = "reverted"
                rec.revert_timestamp_utc = datetime.now(timezone.utc).isoformat()
                rec.revert_output = revert_output
                rec.user_feedback = "reverted"
                if feedback_notes:
                    rec.feedback_notes = feedback_notes
                updated = rec
                break
        if updated:
            self._save_records(records)
        return updated

    def _render_markdown(self, records: list[ChangeRecord]) -> str:
        lines = [
            "# WinOptimizer Change Log",
            "",
            "Every change is logged with its Restore Point status, original value, exact Apply/Undo PowerShell, and user feedback.",
            "",
        ]
        if not records:
            lines.append("_No changes recorded yet._")
            return "\n".join(lines)

        for r in records:
            lines.append(f"## `{r.record_id}` — {r.title}")
            lines.append(f"- **Timestamp (UTC):** {r.timestamp_utc}")
            lines.append(f"- **Machine:** {r.computer_name}")
            lines.append(f"- **Change ID:** `{r.change_id}`")
            lines.append(f"- **Status:** `{r.status}`")
            lines.append(f"- **Restore Point:** {r.restore_point_status}")
            lines.append(f"- **Original State:** `{r.original_state}`")
            if r.apply_output:
                lines.append(f"- **Apply Output:** `{r.apply_output.replace(chr(10), ' | ')}`")
            if r.user_feedback:
                lines.append(f"- **User Feedback:** `{r.user_feedback}`" + (f" — {r.feedback_notes}" if r.feedback_notes else ""))
            if r.revert_timestamp_utc:
                lines.append(f"- **Reverted At (UTC):** {r.revert_timestamp_utc}")
                lines.append(f"- **Revert Output:** `{r.revert_output.replace(chr(10), ' | ')}`")
            lines.append("- **Undo PowerShell:**")
            lines.append("```powershell")
            lines.append(r.undo_ps)
            lines.append("```")
            lines.append("")
        return "\n".join(lines)

    def format_summary(self) -> str:
        """Render the concise end-of-session summary required by Phase 2 step 6."""
        records = self.load_records()
        if not records:
            return "=== SESSION SUMMARY ===\nNo changes have been applied yet."

        kept = [r for r in records if r.status == "applied"]
        reverted = [r for r in records if r.status == "reverted"]
        failed = [r for r in records if r.status == "failed"]

        lines = [
            "==================================================================",
            "WINOPTIMIZER — SESSION SUMMARY",
            "==================================================================",
            f"Total logged actions : {len(records)} (Kept: {len(kept)} | Reverted: {len(reverted)} | Failed: {len(failed)})",
        ]

        if kept:
            lines.append("\nKept changes:")
            for r in kept:
                fb = f" [feedback: {r.user_feedback}]" if r.user_feedback else ""
                lines.append(f"  + {r.title} ({r.record_id}){fb}")
                if r.before_metrics and r.after_metrics:
                    b_ram = r.before_metrics.get("ram_free_gb")
                    a_ram = r.after_metrics.get("ram_free_gb")
                    if b_ram is not None and a_ram is not None:
                        lines.append(f"    Before/After Free RAM: {b_ram} GB -> {a_ram} GB")

        if reverted:
            lines.append("\nReverted changes:")
            for r in reverted:
                reason = f" — Reason: {r.feedback_notes}" if r.feedback_notes else ""
                lines.append(f"  - {r.title} ({r.record_id}) [restored original: {r.original_state}]{reason}")

        if failed:
            lines.append("\nFailed / blocked changes:")
            for r in failed:
                lines.append(f"  ! {r.title} ({r.record_id}): {r.apply_output}")

        lines.append(f"\nFull audit log saved to: {self.md_path}")
        return "\n".join(lines)
