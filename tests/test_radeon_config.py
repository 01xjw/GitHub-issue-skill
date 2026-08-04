from __future__ import annotations

import json
import os
import stat
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "shared" / "scripts"))

from radeon_issue.config import (  # noqa: E402
    ConfigError,
    configure_opencode_profile,
    configure_profile,
    contains_secret,
    load_config,
    load_secrets,
    opencode_config_home,
    opencode_data_home,
    redact_text,
    render_runtime_registry,
    validate_separation,
)


class ConfigTests(unittest.TestCase):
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

    def configure_valid(self) -> tuple[dict, dict]:
        configure_profile(
            "implement",
            endpoint="https://implement.example/v1/",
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
        return load_config(), load_secrets()

    def test_separate_profiles_and_secure_secret_permissions(self) -> None:
        config, secrets = self.configure_valid()
        self.assertEqual([], validate_separation(config, secrets))
        secret_path = Path(self.temp.name) / "secrets.env"
        self.assertEqual(0o600, stat.S_IMODE(secret_path.stat().st_mode))

    def test_each_identity_dimension_must_differ(self) -> None:
        base_config, secrets = self.configure_valid()
        cases = (
            ("validate_endpoint", base_config["implement_endpoint"]),
            ("validate_model", base_config["implement_model"]),
            ("validate_family", base_config["implement_family"]),
        )
        for field, value in cases:
            with self.subTest(field=field):
                changed = dict(base_config)
                changed[field] = value
                self.assertTrue(validate_separation(changed, secrets))
        same_keys = dict(secrets)
        same_keys[base_config["validate_api_key_env"]] = same_keys[
            base_config["implement_api_key_env"]
        ]
        self.assertTrue(validate_separation(base_config, same_keys))

    def test_invalid_second_profile_is_not_persisted(self) -> None:
        configure_profile(
            "implement",
            endpoint="https://one.example/v1",
            model="same-model",
            family="same-family",
            api_key="same-secret",
        )
        with self.assertRaises(ConfigError):
            configure_profile(
                "validate",
                endpoint="https://one.example/v1",
                model="same-model",
                family="same-family",
                api_key="same-secret",
            )
        self.assertNotIn("validate_endpoint", load_config())

    def test_runtime_registry_and_redaction_never_contain_keys(self) -> None:
        config, secrets = self.configure_valid()
        output = Path(self.temp.name) / "agents.runtime.yaml"
        render_runtime_registry(config, output)
        text = output.read_text(encoding="utf-8")
        self.assertFalse(contains_secret(text, secrets))
        self.assertIn("RADEON_ISSUE_IMPLEMENT_API_KEY", text)
        self.assertIn("RADEON_ISSUE_VALIDATE_API_KEY", text)
        rendered = redact_text(
            "before implement-secret after validate-secret", secrets
        )
        self.assertNotIn("implement-secret", rendered)
        self.assertNotIn("validate-secret", rendered)

    def test_opencode_roles_require_different_providers_and_auth_stores(self) -> None:
        configure_opencode_profile(
            "implement", model="minimax/coding-model", family="minimax"
        )
        for role in ("implement", "validate"):
            auth = opencode_data_home(role) / "opencode" / "auth.json"
            auth.parent.mkdir(parents=True, exist_ok=True)
            auth.write_text('{"provider":"configured"}\n', encoding="utf-8")
        configure_opencode_profile(
            "validate", model="deepseek/reasoner", family="deepseek"
        )
        config = load_config()
        self.assertEqual([], validate_separation(config, {}))

        config["validate_model"] = "minimax/other"
        config["validate_family"] = "other"
        self.assertTrue(validate_separation(config, {}))

    def test_unlisted_opencode_model_is_registered_in_isolated_config(self) -> None:
        configure_opencode_profile(
            "implement",
            model="deepseek/deepseek-v4-pro",
            family="deepseek-v4",
            register_model=True,
        )

        role_config = json.loads(
            (
                opencode_config_home("implement")
                / "opencode"
                / "opencode.json"
            ).read_text(encoding="utf-8")
        )

        self.assertEqual(
            "deepseek-v4-pro",
            role_config["provider"]["deepseek"]["models"]["deepseek-v4-pro"][
                "name"
            ],
        )
        self.assertEqual("deny", role_config["permission"]["bash"])


if __name__ == "__main__":
    unittest.main()
