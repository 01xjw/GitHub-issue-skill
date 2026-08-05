from __future__ import annotations

import os
import sys
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest import mock

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "shared" / "scripts"))

from radeon_issue.cli import (  # noqa: E402
    confirm_execution,
    configure_github,
    configure_opencode,
    execution_warnings,
    role_diagnostics,
    secret_diagnostic,
    setup,
    tool_diagnostics,
)
from radeon_issue.config import (  # noqa: E402
    configure_opencode_profile,
    configure_profile,
    load_config,
    load_secrets,
    opencode_data_home,
    required_executables,
    role_configured,
)

DIRECT_CONFIG = {
    "implement_backend": "direct",
    "implement_endpoint": "https://implement.example/v1",
    "implement_model": "coder-1",
    "implement_family": "coder",
    "implement_api_key_env": "RADEON_ISSUE_IMPLEMENT_API_KEY",
    "validate_backend": "direct",
    "validate_endpoint": "https://validate.example/v1",
    "validate_model": "judge-2",
    "validate_family": "judge",
    "validate_api_key_env": "RADEON_ISSUE_VALIDATE_API_KEY",
}
DIRECT_SECRETS = {
    "RADEON_ISSUE_IMPLEMENT_API_KEY": "implement-secret",
    "RADEON_ISSUE_VALIDATE_API_KEY": "validate-secret",
}


def missing(*absent: str):
    """A ``shutil.which`` stand-in where the named executables are unavailable."""

    def which(name: str) -> str | None:
        return None if name in absent else f"/usr/bin/{name}"

    return which


class ToolRequirementTests(unittest.TestCase):
    def test_direct_backend_does_not_require_opencode(self) -> None:
        self.assertEqual(("git", "gh"), required_executables(DIRECT_CONFIG))
        results = {
            item.name: item
            for item in tool_diagnostics(DIRECT_CONFIG, which=missing("opencode"))
        }
        self.assertEqual("skip", results["opencode"].status)
        self.assertNotIn(
            "fail", [item.status for item in results.values()],
            "a direct-API install must not be reported as broken",
        )

    def test_opencode_backend_requires_opencode(self) -> None:
        config = dict(DIRECT_CONFIG, implement_backend="opencode")
        self.assertIn("opencode", required_executables(config))
        results = {
            item.name: item
            for item in tool_diagnostics(config, which=missing("opencode"))
        }
        self.assertEqual("fail", results["opencode"].status)
        self.assertTrue(results["opencode"].fix, "a failure must state the remedy")

    def test_missing_required_tool_reports_a_remedy(self) -> None:
        results = {
            item.name: item
            for item in tool_diagnostics(DIRECT_CONFIG, which=missing("gh"))
        }
        self.assertEqual("fail", results["gh"].status)
        self.assertIn("cli.github.com", results["gh"].fix)


class DiagnosticTests(unittest.TestCase):
    def setUp(self) -> None:
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.previous = os.environ.get("RADEON_ISSUE_CONFIG_HOME")
        os.environ["RADEON_ISSUE_CONFIG_HOME"] = self.temp.name

    def tearDown(self) -> None:
        if self.previous is None:
            os.environ.pop("RADEON_ISSUE_CONFIG_HOME", None)
        else:
            os.environ["RADEON_ISSUE_CONFIG_HOME"] = self.previous

    def test_unconfigured_roles_each_report_their_own_command(self) -> None:
        results = {item.name: item for item in role_diagnostics({}, {})}
        for profile in ("implement", "validate"):
            item = results[f"{profile}-role"]
            self.assertEqual("fail", item.status)
            self.assertIn(profile, item.fix)
        self.assertEqual(
            "skip",
            results["role-isolation"].status,
            "isolation cannot be judged before both roles exist",
        )

    def test_configured_roles_report_backend_and_isolation(self) -> None:
        configure_profile(
            "implement",
            endpoint="https://implement.example/v1",
            model="coder-1",
            family="coder",
            api_key="implement-secret",
        )
        configure_profile(
            "validate",
            endpoint="https://validate.example/v1",
            model="judge-2",
            family="judge",
            api_key="validate-secret",
        )
        config, secrets = load_config(), load_secrets()
        results = {item.name: item for item in role_diagnostics(config, secrets)}
        self.assertEqual("ok", results["implement-role"].status)
        self.assertIn("direct", results["implement-role"].detail)
        self.assertIn("coder-1", results["implement-role"].detail)
        self.assertEqual("ok", results["role-isolation"].status)

    def test_shared_family_is_reported_as_an_isolation_failure(self) -> None:
        config = dict(DIRECT_CONFIG, validate_family="coder")
        results = {item.name: item for item in role_diagnostics(config, DIRECT_SECRETS)}
        self.assertEqual("ok", results["implement-role"].status)
        self.assertEqual("fail", results["role-isolation"].status)
        self.assertTrue(results["role-isolation"].fix)

    def test_secret_permissions_are_skipped_for_opencode_only_setups(self) -> None:
        for role in ("implement", "validate"):
            auth = opencode_data_home(role) / "opencode" / "auth.json"
            auth.parent.mkdir(parents=True, exist_ok=True)
            auth.write_text('{"provider":"configured"}\n', encoding="utf-8")
        configure_opencode_profile(
            "implement", model="minimax/coding-model", family="minimax"
        )
        configure_opencode_profile(
            "validate", model="deepseek/reasoner", family="deepseek"
        )
        self.assertEqual("skip", secret_diagnostic(load_config()).status)

    def test_missing_direct_secrets_file_is_a_failure_with_a_remedy(self) -> None:
        result = secret_diagnostic(DIRECT_CONFIG)
        self.assertEqual("fail", result.status)
        self.assertTrue(result.fix)

    def test_role_configured_tracks_one_role_at_a_time(self) -> None:
        configure_profile(
            "implement",
            endpoint="https://implement.example/v1",
            model="coder-1",
            family="coder",
            api_key="implement-secret",
        )
        config, secrets = load_config(), load_secrets()
        self.assertTrue(role_configured(config, secrets, "implement"))
        self.assertFalse(role_configured(config, secrets, "validate"))


class SetupFlowTests(unittest.TestCase):
    @mock.patch("radeon_issue.cli.doctor", return_value=0)
    @mock.patch("radeon_issue.cli.configure_opencode")
    @mock.patch("radeon_issue.cli.role_configured", return_value=False)
    @mock.patch("radeon_issue.cli._safe_secrets", return_value={})
    @mock.patch("radeon_issue.cli.load_config", return_value={})
    @mock.patch("radeon_issue.cli.GitHubCLI")
    @mock.patch("radeon_issue.cli.shutil.which", return_value="/usr/bin/tool")
    @mock.patch("radeon_issue.cli.sys.stdin.isatty", return_value=True)
    def test_reviewer_setup_still_configures_both_roles(
        self,
        _isatty: mock.Mock,
        _which: mock.Mock,
        github_cli: mock.Mock,
        _load_config: mock.Mock,
        _safe_secrets: mock.Mock,
        _role_configured: mock.Mock,
        configure_opencode: mock.Mock,
        doctor: mock.Mock,
    ) -> None:
        github_cli.return_value.auth_user.return_value = "octocat"

        result = setup(SimpleNamespace(mode="reviewer", backend="opencode"))

        self.assertEqual(0, result)
        self.assertEqual(
            ["implement", "validate"],
            [call.args[0].role for call in configure_opencode.call_args_list],
        )
        doctor.assert_called_once_with("setup")


class GitHubConfigurationTests(unittest.TestCase):
    @mock.patch("radeon_issue.cli.GitHubCLI")
    @mock.patch("radeon_issue.cli.subprocess.run")
    @mock.patch("radeon_issue.cli.shutil.which")
    def test_web_login_uses_the_users_host_browser(
        self,
        which: mock.Mock,
        run: mock.Mock,
        github_cli: mock.Mock,
    ) -> None:
        which.side_effect = {
            "gh": "/usr/bin/gh",
            "echo": "/usr/bin/echo",
        }.get
        run.return_value = SimpleNamespace(returncode=0)
        github_cli.return_value.auth_user.return_value = "octocat"

        with mock.patch("builtins.print") as output:
            result = configure_github(SimpleNamespace(token_stdin=False))

        self.assertEqual(0, result)
        command = run.call_args.args[0]
        self.assertIn("--web", command)
        self.assertEqual("/usr/bin/echo", run.call_args.kwargs["env"]["GH_BROWSER"])
        rendered = "\n".join(str(call.args[0]) for call in output.call_args_list)
        self.assertIn("https://github.com/login/device", rendered)
        self.assertIn("your own host", rendered)

    @mock.patch("radeon_issue.cli._ask_yes", return_value=True)
    @mock.patch("radeon_issue.cli.sys.stdin.isatty", return_value=True)
    @mock.patch("radeon_issue.cli.GitHubCLI")
    @mock.patch("radeon_issue.cli.subprocess.run")
    @mock.patch("radeon_issue.cli.shutil.which")
    def test_web_login_can_request_a_new_device_code_after_network_failure(
        self,
        which: mock.Mock,
        run: mock.Mock,
        github_cli: mock.Mock,
        _isatty: mock.Mock,
        ask_yes: mock.Mock,
    ) -> None:
        which.side_effect = {
            "gh": "/usr/bin/gh",
            "echo": "/usr/bin/echo",
        }.get
        run.side_effect = [
            SimpleNamespace(returncode=1),
            SimpleNamespace(returncode=0),
        ]
        github_cli.return_value.auth_user.return_value = "octocat"

        result = configure_github(SimpleNamespace(token_stdin=False))

        self.assertEqual(0, result)
        self.assertEqual(2, run.call_count)
        ask_yes.assert_called_once()


class OpenCodeConfigurationTests(unittest.TestCase):
    def setUp(self) -> None:
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.previous = os.environ.get("RADEON_ISSUE_CONFIG_HOME")
        os.environ["RADEON_ISSUE_CONFIG_HOME"] = self.temp.name

    def tearDown(self) -> None:
        if self.previous is None:
            os.environ.pop("RADEON_ISSUE_CONFIG_HOME", None)
        else:
            os.environ["RADEON_ISSUE_CONFIG_HOME"] = self.previous

    @mock.patch("radeon_issue.cli.subprocess.run")
    @mock.patch("radeon_issue.cli.shutil.which", return_value="/usr/bin/opencode")
    def test_unlisted_model_is_registered_and_refreshed(
        self,
        _which: mock.Mock,
        run: mock.Mock,
    ) -> None:
        run.side_effect = [
            SimpleNamespace(returncode=0),
            SimpleNamespace(returncode=0, stdout=""),
            SimpleNamespace(
                returncode=0,
                stdout="deepseek/deepseek-chat\n",
            ),
            SimpleNamespace(
                returncode=0,
                stdout=(
                    "deepseek/deepseek-chat\n"
                    "deepseek/deepseek-v4-pro\n"
                ),
            ),
        ]

        result = configure_opencode(
            SimpleNamespace(
                role="implement",
                model="deepseek/deepseek-v4-pro",
                family="deepseek-v4",
                skip_login=False,
            )
        )

        self.assertEqual(0, result)
        self.assertEqual(
            "deepseek/deepseek-v4-pro",
            load_config()["implement_model"],
        )
        self.assertEqual(4, run.call_count)

    @mock.patch("radeon_issue.cli.sys.stdin.isatty", return_value=True)
    @mock.patch("radeon_issue.cli.subprocess.run")
    @mock.patch("radeon_issue.cli.shutil.which", return_value="/usr/bin/opencode")
    def test_models_are_filtered_by_authenticated_provider_and_selected_by_number(
        self,
        _which: mock.Mock,
        run: mock.Mock,
        _isatty: mock.Mock,
    ) -> None:
        auth = opencode_data_home("implement") / "opencode" / "auth.json"
        auth.parent.mkdir(parents=True, exist_ok=True)
        auth.write_text(
            '{"deepseek":{"type":"api","key":"secret"}}\n',
            encoding="utf-8",
        )
        catalog = (
            "opencode/big-pickle\n"
            "deepseek/deepseek-chat\n"
            "deepseek/deepseek-reasoner\n"
        )
        run.side_effect = [
            SimpleNamespace(returncode=0, stdout=""),
            SimpleNamespace(returncode=0, stdout=catalog),
            SimpleNamespace(returncode=0, stdout=catalog),
        ]

        with (
            mock.patch("builtins.input", side_effect=["2", ""]),
            mock.patch("builtins.print") as output,
        ):
            result = configure_opencode(
                SimpleNamespace(
                    role="implement",
                    model=None,
                    family=None,
                    skip_login=True,
                )
            )

        self.assertEqual(0, result)
        config = load_config()
        self.assertEqual("deepseek/deepseek-reasoner", config["implement_model"])
        self.assertEqual("deepseek", config["implement_family"])
        rendered = "\n".join(str(call.args[0]) for call in output.call_args_list)
        self.assertIn("deepseek/deepseek-chat", rendered)
        self.assertNotIn("opencode/big-pickle", rendered)


class ExecutionConfirmationTests(unittest.TestCase):
    def test_dry_run_has_nothing_to_warn_about(self) -> None:
        execution = {"execute": False, "backend": "local", "publish": False}
        self.assertEqual([], execution_warnings(execution))
        self.assertTrue(confirm_execution(execution))

    def test_local_execution_is_described_in_plain_language(self) -> None:
        warnings = execution_warnings(
            {"execute": True, "backend": "local", "publish": False}
        )
        self.assertEqual(1, len(warnings))
        self.assertIn("on this host", warnings[0])

    def test_publishing_is_warned_about_separately(self) -> None:
        warnings = execution_warnings(
            {"execute": True, "backend": "local", "publish": True}
        )
        self.assertEqual(2, len(warnings))
        self.assertIn("Draft PR", warnings[1])

    def test_assume_yes_skips_the_prompt(self) -> None:
        execution = {"execute": True, "backend": "local", "publish": True}
        self.assertTrue(confirm_execution(execution, assume_yes=True))

    def test_non_interactive_callers_are_never_prompted(self) -> None:
        """Scripted and CI runs must keep behaving exactly as their flags say."""
        execution = {"execute": True, "backend": "local", "publish": True}
        self.assertFalse(sys.stdin.isatty(), "precondition for this test")
        self.assertTrue(confirm_execution(execution))


if __name__ == "__main__":
    unittest.main()
