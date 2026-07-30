from __future__ import annotations

import argparse
import io
import json
import os
import stat
import sys
import tempfile
import unittest
from contextlib import redirect_stdout
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "shared" / "scripts"))

from radeon_issue import cli  # noqa: E402
from radeon_issue.config import (  # noqa: E402
    ConfigError,
    apply_bootstrap_profiles,
    load_bootstrap,
    load_config,
    load_secrets,
)


def payload() -> dict:
    return {
        "schema_version": "radeon-bootstrap.v1",
        "profiles": {
            "implement": {
                "backend": "direct",
                "endpoint": "https://implement.example/v1",
                "model": "coder",
                "family": "coding",
                "api_key": "implement-secret",
            },
            "validate": {
                "backend": "direct",
                "endpoint": "https://validate.example/v1",
                "model": "judge",
                "family": "review",
                "api_key": "validate-secret",
            },
        },
        "github": {
            "expected_login": "alice",
            "token": "github-secret",
            "repositories": ["owner/repo"],
        },
    }


class FakeGitHub:
    def auth_user(self) -> str:
        return "alice"

    def repository_permissions(self, repo: str) -> dict[str, bool]:
        self.repo = repo
        return {
            "admin": False,
            "push": True,
            "maintain": False,
            "triage": True,
            "pull": True,
        }


class BootstrapTests(unittest.TestCase):
    def setUp(self) -> None:
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.previous = os.environ.get("RADEON_ISSUE_CONFIG_HOME")
        os.environ["RADEON_ISSUE_CONFIG_HOME"] = str(
            Path(self.temp.name) / "config-home"
        )
        self.source = Path(self.temp.name) / "bootstrap.json"
        self.source.write_text(json.dumps(payload()), encoding="utf-8")
        self.source.chmod(0o600)

    def tearDown(self) -> None:
        if self.previous is None:
            os.environ.pop("RADEON_ISSUE_CONFIG_HOME", None)
        else:
            os.environ["RADEON_ISSUE_CONFIG_HOME"] = self.previous

    def test_bootstrap_requires_private_permissions(self) -> None:
        self.source.chmod(0o644)
        with self.assertRaises(ConfigError):
            load_bootstrap(self.source)

    def test_direct_profiles_import_without_secrets_in_config(self) -> None:
        loaded = load_bootstrap(self.source)
        summary = apply_bootstrap_profiles(loaded)
        config = load_config()
        secrets = load_secrets()
        self.assertEqual("coder", config["implement_model"])
        self.assertEqual("judge", config["validate_model"])
        self.assertEqual(
            "implement-secret", secrets["RADEON_ISSUE_IMPLEMENT_API_KEY"]
        )
        config_text = Path(summary["config"]).read_text(encoding="utf-8")
        self.assertNotIn("implement-secret", config_text)
        self.assertNotIn("validate-secret", config_text)
        self.assertEqual(
            0o600, stat.S_IMODE(Path(summary["secrets"]).stat().st_mode)
        )

    def test_invalid_role_separation_is_not_persisted(self) -> None:
        invalid = payload()
        invalid["profiles"]["validate"].update(
            {
                "endpoint": "https://implement.example/v1",
                "model": "coder",
                "family": "coding",
                "api_key": "implement-secret",
            }
        )
        with self.assertRaises(ConfigError):
            apply_bootstrap_profiles(invalid)
        self.assertEqual({}, load_config())

    def test_bootstrap_logs_no_secret_and_records_permissions(self) -> None:
        args = argparse.Namespace(file=self.source)
        completed = mock.Mock(returncode=0)
        output = io.StringIO()
        with mock.patch.object(
            cli.subprocess, "run", return_value=completed
        ), mock.patch.object(
            cli, "GitHubCLI", return_value=FakeGitHub()
        ), mock.patch.object(
            cli, "_direct_models", return_value=("ok", ["coder", "judge"], None)
        ), redirect_stdout(output):
            self.assertEqual(0, cli.bootstrap_configuration(args))
        rendered = output.getvalue()
        for secret in ("implement-secret", "validate-secret", "github-secret"):
            self.assertNotIn(secret, rendered)
        summary = json.loads(
            (
                Path(os.environ["RADEON_ISSUE_CONFIG_HOME"])
                / "auth-summary.json"
            ).read_text(encoding="utf-8")
        )
        self.assertEqual("alice", summary["github"]["login"])
        self.assertTrue(summary["github"]["repositories"]["owner/repo"]["push"])

    def test_direct_models_detects_regular_openai_catalog(self) -> None:
        class Response:
            def __enter__(self):
                return self

            def __exit__(self, *_args):
                return None

            def read(self):
                return b'{"data":[{"id":"coder"},{"id":"judge"}]}'

        with mock.patch.object(
            cli.urllib.request, "urlopen", return_value=Response()
        ):
            status, models, error = cli._direct_models(
                "https://gateway.example/v1", "secret"
            )
        self.assertEqual("ok", status)
        self.assertEqual(["coder", "judge"], models)
        self.assertIsNone(error)


if __name__ == "__main__":
    unittest.main()
