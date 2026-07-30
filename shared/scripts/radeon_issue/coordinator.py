"""End-to-End coordination over a portable Reviewer report."""

from __future__ import annotations

import json
from collections.abc import Iterable, Mapping
from pathlib import Path
from typing import Any

from .gpu_requirements import classify_gpu_requirements
from .contracts import validate_contract
from .screening import validate_review_report
from .state import RunState, atomic_write_json, atomic_write_text, read_json, utc_now


def build_local_eligibility(
    review_report: Mapping[str, Any],
    hardware: Any,
) -> dict[str, Any]:
    validate_review_report(review_report)
    records: list[dict[str, Any]] = []
    counts = {
        "ready_to_reproduce": 0,
        "plan_only": 0,
        "blocked_environment": 0,
    }
    for review_record in review_report["records"]:
        issue = dict(review_record["issue"])
        requirements = classify_gpu_requirements(issue, hardware)
        decision = str(review_record["decision"]["status"])
        difficulty = str(review_record["difficulty"]["level"])
        local = requirements["locally_reproducible"]
        if decision == "dropped":
            status = "blocked_environment"
            reason = "reviewer dropped this issue before local execution"
        elif difficulty == "hard" or local["verdict"] is not True:
            status = "plan_only"
            reason = (
                "hard issue requires advisory decomposition"
                if difficulty == "hard"
                else str(local["reason"])
            )
        else:
            status = "ready_to_reproduce"
            reason = str(local["reason"])
        counts[status] += 1
        records.append(
            {
                "record_id": review_record["record_id"],
                "repo": issue["repo"],
                "number": issue["number"],
                "review_decision": decision,
                "difficulty": difficulty,
                "status": status,
                "reason": reason,
                "gpu_requirements": requirements,
                "review_record": review_record,
            }
        )
    return {
        "schema_version": "local-eligibility.v1",
        "generated_at": utc_now(),
        "review_report_ref": None,
        "local_hardware": hardware.to_dict()
        if hasattr(hardware, "to_dict")
        else dict(hardware or {}),
        "summary": counts,
        "records": records,
    }


class EndToEndCoordinator:
    """Persist eligibility, user selection, child runs, and advisory plans."""

    def __init__(
        self,
        state: RunState,
        review_report: Mapping[str, Any],
        hardware: Any,
    ) -> None:
        if state.mode != "end_to_end":
            raise ValueError("EndToEndCoordinator requires an end_to_end RunState")
        validate_review_report(review_report)
        self.state = state
        self.review_report = dict(review_report)
        self.hardware = hardware

    def compute_eligibility(self, *, review_ref: str | None = None) -> dict[str, Any]:
        self.state.phase_start("eligibility")
        payload = build_local_eligibility(self.review_report, self.hardware)
        payload["review_report_ref"] = review_ref
        validate_contract(payload)
        path = self.state.phase_dir("eligibility") / "local-eligibility.v1.json"
        atomic_write_json(path, payload)
        self.state.record_artifact("local_eligibility", path)
        self.state.phase_finish(
            "eligibility",
            status="done",
            outputs={"local_eligibility": str(path)},
            metrics=payload["summary"],
        )
        return payload

    def select(self, record_ids: Iterable[str]) -> dict[str, Any]:
        eligibility = self._eligibility()
        requested = list(dict.fromkeys(str(value) for value in record_ids if str(value)))
        available = {row["record_id"]: row for row in eligibility["records"]}
        missing = [record_id for record_id in requested if record_id not in available]
        if missing:
            raise ValueError("unknown review record(s): " + ", ".join(missing))
        selected = [available[record_id] for record_id in requested]
        payload = {
            "schema_version": "solve-selection.v1",
            "selected_at": utc_now(),
            "record_ids": requested,
            "records": selected,
        }
        validate_contract(payload)
        self.state.phase_start("selection")
        path = self.state.phase_dir("selection") / "selection.v1.json"
        atomic_write_json(path, payload)
        self.state.record_artifact("solve_selection", path)
        self.state.phase_finish(
            "selection",
            status="done",
            outputs={"selection": str(path)},
            metrics={"selected": len(selected)},
        )
        return payload

    def prepare(
        self,
        *,
        implement_client: Any | None = None,
        child_parent: Path | None = None,
    ) -> dict[str, Any]:
        selection = read_json(self._artifact("solve_selection"))
        self.state.phase_start("solve")
        children: list[dict[str, Any]] = []
        advisories: list[dict[str, Any]] = []
        for row in selection["records"]:
            review_record = row["review_record"]
            issue = review_record["issue"]
            if row["status"] == "ready_to_reproduce":
                child = RunState.create(
                    issue["repo"],
                    mode="issue",
                    parent=child_parent or (self.state.path / "children"),
                    config={
                        "issue_number": issue["number"],
                        "target_arch": self._target_arch(),
                        "parent_solve_run": str(self.state.path),
                        "review_record_id": row["record_id"],
                    },
                )
                child.set_value("selected_issue", issue)
                child.set_value("review_record", review_record)
                child.set_value("gpu_requirements", row["gpu_requirements"])
                child.merge_config(
                    {
                        "task_id": (
                            f"gh-{str(issue['repo']).split('/', 1)[1].casefold()}-"
                            f"{issue['number']}"
                        )
                    }
                )
                for phase in ("preflight", "scan", "screen"):
                    child.phase_finish(
                        phase,
                        status="skipped",
                        outputs={"source": "review-report.v1"},
                    )
                children.append(
                    {
                        "record_id": row["record_id"],
                        "run_dir": str(child.path),
                        "status": "awaiting_execution",
                    }
                )
                continue
            advisory = self._advisory(row, implement_client)
            validate_contract(advisory)
            path = (
                self.state.phase_dir("solve")
                / "advisories"
                / f"{_safe_id(row['record_id'])}.json"
            )
            atomic_write_json(path, advisory)
            advisories.append(
                {
                    "record_id": row["record_id"],
                    "advisory_ref": str(path),
                    "status": "unverified",
                }
            )
        payload = {
            "schema_version": "solve-batch.v1",
            "created_at": utc_now(),
            "children": children,
            "advisories": advisories,
        }
        validate_contract(payload)
        path = self.state.phase_dir("solve") / "solve-batch.v1.json"
        atomic_write_json(path, payload)
        self.state.record_artifact("solve_batch", path)
        self.state.phase_finish(
            "solve",
            status="done",
            outputs={"solve_batch": str(path)},
            metrics={
                "children": len(children),
                "advisories": len(advisories),
            },
        )
        return payload

    def write_report(self) -> Path:
        eligibility = self._eligibility()
        batch = read_json(self._artifact("solve_batch"))
        lines = [
            "# End-to-End Selection Report",
            "",
            f"- Generated: `{utc_now()}`",
            f"- Ready child runs: {len(batch['children'])}",
            f"- Unverified advisory plans: {len(batch['advisories'])}",
            "",
            "## Local eligibility",
            "",
            "| Issue | Difficulty | Status | Reason |",
            "|---|---|---|---|",
        ]
        for row in eligibility["records"]:
            lines.append(
                f"| {row['record_id']} | {row['difficulty']} | "
                f"{row['status']} | {_markdown(row['reason'])} |"
            )
        path = self.state.path / "report" / "solve-report.md"
        atomic_write_text(path, "\n".join(lines) + "\n")
        self.state.phase_start("report")
        self.state.record_artifact("solve_report", path)
        self.state.phase_finish(
            "report",
            status="done",
            outputs={"report": str(path)},
            metrics={
                "records": len(eligibility["records"]),
                "selected": len(batch["children"]) + len(batch["advisories"]),
            },
        )
        return path

    def _advisory(self, row: Mapping[str, Any], client: Any | None) -> dict[str, Any]:
        issue = row["review_record"]["issue"]
        if client is None:
            proposal = {
                "root_cause_hypothesis": "requires repository and target-hardware investigation",
                "approaches": [],
                "risks": [row["reason"]],
                "next_steps": [
                    "reproduce on matching hardware",
                    "localize the code path before applying a patch",
                ],
            }
        else:
            response = client.call_json(
                system=(
                    "Provide an advisory, unverified solution outline for one ROCm "
                    "issue. Do not emit edits and do not claim the issue is fixed. "
                    "Return root_cause_hypothesis, approaches, risks, and next_steps."
                ),
                user=json.dumps(
                    {
                        "review_record": row["review_record"],
                        "gpu_requirements": row["gpu_requirements"],
                        "reason_plan_only": row["reason"],
                    },
                    ensure_ascii=False,
                ),
                temperature=0.2,
            )
            if not isinstance(response, dict):
                raise ValueError("advisory model must return one JSON object")
            proposal = response
        return {
            "schema_version": "advisory-plan.v1",
            "record_id": row["record_id"],
            "repo": issue["repo"],
            "issue_number": issue["number"],
            "evidence_status": "unverified",
            "patch_allowed": False,
            "publish_allowed": False,
            "reason": row["reason"],
            "proposal": proposal,
            "created_at": utc_now(),
        }

    def _target_arch(self) -> str | None:
        architectures = getattr(self.hardware, "architectures", ())
        return str(architectures[0]) if architectures else None

    def _eligibility(self) -> dict[str, Any]:
        return read_json(self._artifact("local_eligibility"))

    def _artifact(self, name: str) -> Path:
        value = (self.state.data.get("artifacts") or {}).get(name)
        if not value:
            raise ValueError(f"required coordinator artifact is missing: {name}")
        return Path(str(value))


def _safe_id(value: str) -> str:
    return "".join(character if character.isalnum() or character in "._-" else "__" for character in value)


def _markdown(value: Any) -> str:
    return str(value).replace("|", "\\|").replace("\n", " ")


__all__ = ["EndToEndCoordinator", "build_local_eligibility"]
