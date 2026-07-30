from __future__ import annotations

import stat
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "shared" / "scripts"))

from radeon_issue.interactive import (  # noqa: E402
    INTERACTIVE_SESSION_FILENAME,
    InteractiveSession,
)
from radeon_issue.state import RunState, atomic_write_json  # noqa: E402


class InteractiveSessionTests(unittest.TestCase):
    def setUp(self) -> None:
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)

    def make_session(
        self,
        name: str = "run",
        *,
        phase: str = "locate",
    ) -> tuple[RunState, InteractiveSession]:
        state = RunState.create(
            "owner/repo",
            run_dir=self.root / name,
            config={"execute": False},
        )
        session = InteractiveSession.create(
            state,
            issue={
                "number": 321,
                "url": "https://github.com/owner/repo/issues/321",
            },
            phase=phase,
            session_id=f"session-{name}",
        )
        return state, session

    def assert_history_prefix(
        self,
        before: list[dict[str, object]],
        after: dict[str, object],
    ) -> None:
        history = after["history"]
        self.assertIsInstance(history, list)
        self.assertEqual(before, history[: len(before)])
        self.assertEqual(len(before) + 1, len(history))

    def test_create_open_and_atomic_persistence(self) -> None:
        state, session = self.make_session()

        self.assertEqual(state.path / INTERACTIVE_SESSION_FILENAME, session.path)
        self.assertTrue(session.path.is_file())
        self.assertEqual(0o600, stat.S_IMODE(session.path.stat().st_mode))
        self.assertFalse(list(state.path.glob(f".{INTERACTIVE_SESSION_FILENAME}.*.tmp")))

        payload = session.data
        self.assertEqual("interactive-session.v1", payload["schema_version"])
        self.assertEqual("session-run", payload["session_id"])
        self.assertEqual(str(state.path), payload["run_dir"])
        self.assertEqual("owner/repo", payload["repo"])
        self.assertEqual(321, payload["issue"]["number"])
        self.assertEqual("interactive", payload["mode"])
        self.assertEqual(
            {"phase": "locate", "status": "awaiting_input"},
            payload["cursor"],
        )
        self.assertIsNone(payload["stage_gate"])
        self.assertEqual([], payload["pending_user_input"]["edits"])
        self.assertEqual([], payload["execution_policy"]["stages"])
        self.assertEqual(["created"], [item["event"] for item in payload["history"]])

        reopened = InteractiveSession.open(session.path)
        self.assertEqual(payload, reopened.data)
        with self.assertRaises(FileExistsError):
            InteractiveSession.create(state, issue=321)

    def test_review_transitions_rewind_and_append_only_history(self) -> None:
        state, session = self.make_session()
        history = session.data["history"]

        running = session.mark_running()
        self.assert_history_prefix(history, running)
        self.assertEqual("running", running["cursor"]["status"])
        history = running["history"]

        state.phase_start("locate")
        state.phase_finish("locate", status="done")
        paused = session.set_gate(
            "locate",
            {
                "artifact_refs": ["phases/03-locate/location-plan.v1.json"],
                "evidence_refs": ["state.json"],
                "required_decisions": ["approve_location"],
            },
        )
        self.assert_history_prefix(history, paused)
        self.assertEqual("paused_for_review", paused["cursor"]["status"])
        self.assertEqual("locate", paused["stage_gate"]["phase"])
        history = paused["history"]

        supplemented = session.record_supplement(
            {"priority_paths": ["src/kernel.py"], "symbols": ["launch_kernel"]},
            note="Use the traceback symbol first.",
        )
        self.assert_history_prefix(history, supplemented)
        self.assertEqual("awaiting_input", supplemented["cursor"]["status"])
        self.assertEqual(
            ["src/kernel.py"],
            supplemented["pending_user_input"]["supplements"]["priority_paths"],
        )
        history = supplemented["history"]

        rerunning = session.mark_running()
        self.assert_history_prefix(history, rerunning)
        history = rerunning["history"]
        paused = session.set_gate("locate", summary="Updated location candidates")
        self.assert_history_prefix(history, paused)
        history = paused["history"]

        edited = session.record_edit(
            {
                "path": "src/kernel.py",
                "old_string": "return launch(x)",
                "new_string": "return launch(x, safe=True)",
                "rationale": "Use the guarded launch path.",
            }
        )
        self.assert_history_prefix(history, edited)
        self.assertEqual("applying_user_edits", edited["cursor"]["status"])
        self.assertEqual(
            "src/kernel.py",
            edited["pending_user_input"]["edits"][0]["path"],
        )
        history = edited["history"]

        rerunning = session.mark_running()
        self.assert_history_prefix(history, rerunning)
        history = rerunning["history"]
        paused = session.set_gate("locate", summary="User edit incorporated")
        self.assert_history_prefix(history, paused)
        history = paused["history"]

        approved = session.approve("Location is sufficiently grounded.")
        self.assert_history_prefix(history, approved)
        self.assertEqual(
            {"phase": "reproduce", "status": "awaiting_input"},
            approved["cursor"],
        )
        self.assertEqual(
            "approved", approved["pending_user_input"]["approval"]
        )
        history = approved["history"]

        armed = session.arm(
            stages=["reproduce", "implement"],
            backend="docker",
            publish=True,
            timeout=900,
        )
        self.assert_history_prefix(history, armed)
        self.assertEqual(
            ["reproduce", "implement"], armed["execution_policy"]["stages"]
        )
        self.assertEqual("docker", armed["execution_policy"]["backend"])
        self.assertTrue(armed["execution_policy"]["publish"])
        history = armed["history"]

        running = session.mark_running()
        self.assert_history_prefix(history, running)
        state.phase_start("reproduce")
        state.phase_finish("reproduce", status="done")
        paused = session.set_gate("reproduce", summary="Baseline reproduced")
        rejected = session.reject("Collect a second baseline sample.")
        self.assertEqual("blocked", rejected["cursor"]["status"])
        self.assertEqual(
            "rejected", rejected["pending_user_input"]["approval"]
        )

        before_rewind = rejected["history"]
        rewound = session.rewind("locate", reason="Revisit the suspected call site.")
        self.assert_history_prefix(before_rewind, rewound)
        self.assertEqual(
            {"phase": "locate", "status": "awaiting_input"},
            rewound["cursor"],
        )
        self.assertIsNone(rewound["stage_gate"])
        self.assertEqual("pending", state.progress["phases"]["locate"]["status"])
        self.assertEqual("pending", state.progress["phases"]["reproduce"]["status"])
        self.assertEqual(
            [
                "created",
                "running",
                "shown",
                "supplemented",
                "running",
                "shown",
                "edited",
                "running",
                "shown",
                "approved",
                "armed",
                "running",
                "shown",
                "rejected",
                "rewound",
            ],
            [item["event"] for item in rewound["history"]],
        )
        self.assertEqual(rewound, InteractiveSession.open(state).data)

    def test_done_and_aborted_are_terminal(self) -> None:
        _, completed = self.make_session("completed", phase="publish")
        completed.mark_running()
        done = completed.mark_done(summary={"draft_pr": 17})
        self.assertEqual("done", done["cursor"]["status"])
        self.assertEqual("done", done["history"][-1]["event"])
        persisted = completed.path.read_bytes()
        with self.assertRaisesRegex(ValueError, "cannot modify a done"):
            completed.abort("too late")
        self.assertEqual(persisted, completed.path.read_bytes())

        _, aborted = self.make_session("aborted")
        stopped = aborted.abort("User cancelled.")
        self.assertEqual("aborted", stopped["cursor"]["status"])
        self.assertEqual("User cancelled.", stopped["history"][-1]["reason"])
        persisted = aborted.path.read_bytes()
        with self.assertRaisesRegex(ValueError, "cannot modify an aborted"):
            aborted.arm(stages=["reproduce"])
        self.assertEqual(persisted, aborted.path.read_bytes())

    def test_invalid_phase_and_status_do_not_rewrite_session(self) -> None:
        _, session = self.make_session()
        original = session.path.read_bytes()

        with self.assertRaisesRegex(ValueError, "unknown interactive phase"):
            session.set_gate("not-a-phase")
        self.assertEqual(original, session.path.read_bytes())

        with self.assertRaisesRegex(ValueError, "invalid interactive status"):
            session.set_gate("locate", status="waiting")
        self.assertEqual(original, session.path.read_bytes())

        with self.assertRaisesRegex(ValueError, "unknown interactive phase"):
            session.mark_running("not-a-phase")
        self.assertEqual(original, session.path.read_bytes())

        corrupt = session.data
        corrupt["cursor"]["status"] = "not-valid"
        atomic_write_json(session.path, corrupt)
        with self.assertRaisesRegex(ValueError, "invalid interactive status"):
            InteractiveSession.open(session.run_state)

    def test_edit_shape_rejects_shell_patch_and_unsafe_paths(self) -> None:
        _, session = self.make_session()
        invalid_edits: list[object] = [
            "*** Begin Patch\n*** Update File: src/kernel.py",
            {"path": "src/kernel.py", "old_string": "old"},
            {
                "path": "/tmp/kernel.py",
                "old_string": "old",
                "new_string": "new",
            },
            {
                "path": "../kernel.py",
                "old_string": "old",
                "new_string": "new",
            },
            {
                "path": ".git/config",
                "old_string": "old",
                "new_string": "new",
            },
            {
                "path": "src/kernel.py",
                "old_string": "",
                "new_string": "new",
            },
            {
                "path": "src/kernel.py",
                "old_string": "old",
                "new_string": "new",
                "command": "patch -p1",
            },
        ]
        original = session.path.read_bytes()
        for edit in invalid_edits:
            with self.subTest(edit=edit):
                with self.assertRaises(ValueError):
                    session.record_edit(edit)  # type: ignore[arg-type]
                self.assertEqual(original, session.path.read_bytes())

        recorded = session.record_edit(
            [
                {
                    "path": "src/kernel.py",
                    "old_string": "unsafe_call()",
                    "new_string": "safe_call()",
                },
                {
                    "path": "tests/test_kernel.py",
                    "old_string": "assert old_result",
                    "new_string": "assert safe_result",
                    "rationale": "Keep the regression assertion explicit.",
                },
            ]
        )
        self.assertEqual("applying_user_edits", recorded["cursor"]["status"])
        self.assertEqual(2, len(recorded["pending_user_input"]["edits"]))
        history = recorded["history"]
        persisted = session.path.read_bytes()
        with self.assertRaisesRegex(ValueError, "one path"):
            session.record_edit(
                {
                    "path": "src/kernel.py",
                    "old_string": "safe_call()",
                    "new_string": "safer_call()",
                }
            )
        self.assertEqual(persisted, session.path.read_bytes())
        self.assertEqual(history, InteractiveSession.open(session.run_dir).data["history"])


if __name__ == "__main__":
    unittest.main()
