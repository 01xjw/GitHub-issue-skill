"""Small OpenAI-compatible clients with hard implement/validate separation."""

from __future__ import annotations

import json
import os
import re
import shutil
import subprocess
import sys
import urllib.error
import urllib.request
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Callable

from .config import (
    opencode_config_home,
    opencode_data_home,
    redact_text,
)


class LLMError(RuntimeError):
    """A role-isolated LLM request or response was invalid."""


Transport = Callable[[str, dict[str, str], bytes, int], bytes]


def _default_transport(
    url: str, headers: dict[str, str], body: bytes, timeout: int
) -> bytes:
    request = urllib.request.Request(url, data=body, headers=headers, method="POST")
    try:
        with urllib.request.urlopen(request, timeout=timeout) as response:
            return response.read()
    except urllib.error.HTTPError as error:
        # Do not include response bodies: gateways sometimes echo credentials.
        raise LLMError(f"LLM endpoint returned HTTP {error.code}") from error
    except urllib.error.URLError as error:
        raise LLMError("LLM endpoint is unreachable") from error


def _chat_url(endpoint: str) -> str:
    endpoint = endpoint.rstrip("/")
    return endpoint if endpoint.endswith("/chat/completions") else endpoint + "/chat/completions"


def _extract_json(text: str) -> Any:
    text = text.strip()
    if text.startswith("```"):
        text = re.sub(r"^```(?:json)?\s*", "", text, count=1, flags=re.I)
        text = re.sub(r"\s*```$", "", text, count=1)
    try:
        return json.loads(text)
    except json.JSONDecodeError as error:
        start_candidates = [position for position in (text.find("{"), text.find("[")) if position >= 0]
        if not start_candidates:
            raise LLMError("LLM response did not contain JSON") from error
        start = min(start_candidates)
        for end in range(len(text), start, -1):
            try:
                return json.loads(text[start:end])
            except json.JSONDecodeError:
                continue
        raise LLMError("LLM response contained malformed JSON") from error


@dataclass(slots=True)
class RoleClient:
    role: str
    endpoint: str
    model: str
    family: str
    api_key: str
    trace_dir: Path
    timeout: int = 180
    transport: Transport = _default_transport

    def call_json(
        self,
        *,
        system: str,
        user: str,
        temperature: float = 0.0,
        max_tokens: int = 8192,
    ) -> Any:
        payload = {
            "model": self.model,
            "messages": [
                {"role": "system", "content": system},
                {"role": "user", "content": user},
            ],
            "temperature": temperature,
            "max_tokens": max_tokens,
        }
        body = json.dumps(payload, ensure_ascii=False).encode("utf-8")
        raw = self.transport(
            _chat_url(self.endpoint),
            {
                "Authorization": f"Bearer {self.api_key}",
                "Content-Type": "application/json",
            },
            body,
            self.timeout,
        )
        try:
            response = json.loads(raw.decode("utf-8"))
            content = response["choices"][0]["message"]["content"]
        except (UnicodeDecodeError, json.JSONDecodeError, KeyError, IndexError, TypeError) as error:
            raise LLMError("LLM endpoint returned an unsupported response shape") from error
        parsed = _extract_json(str(content))
        self._trace(system=system, user=user, response=parsed)
        return parsed

    def _trace(self, *, system: str, user: str, response: Any) -> None:
        self.trace_dir.mkdir(parents=True, exist_ok=True)
        stamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%S_%fZ")
        payload = {
            "schema_version": "radeon-llm-trace.v1",
            "at": datetime.now(timezone.utc).isoformat(),
            "role": self.role,
            "model": self.model,
            "family": self.family,
            "request": {
                "system": redact_text(system, {"key": self.api_key}),
                "user": redact_text(user, {"key": self.api_key}),
            },
            "response": response,
        }
        rendered = json.dumps(payload, ensure_ascii=False, indent=2)
        rendered = redact_text(rendered, {"key": self.api_key})
        (self.trace_dir / f"{stamp}.json").write_text(rendered + "\n", encoding="utf-8")


@dataclass(slots=True)
class OpenCodeRoleClient:
    """Role client backed by an isolated `opencode run` auth/session store."""

    role: str
    model: str
    family: str
    trace_dir: Path
    timeout: int = 300

    def call_json(
        self,
        *,
        system: str,
        user: str,
        temperature: float = 0.0,
        max_tokens: int = 8192,
    ) -> Any:
        if not shutil.which("opencode"):
            raise LLMError("opencode is not installed or not on PATH")
        prompt = (
            f"ROLE: {self.role}\n"
            "Do not use tools, edit files, or run shell commands. Return one JSON "
            "value and no markdown.\n\n"
            f"SYSTEM INSTRUCTIONS:\n{system}\n\n"
            f"REQUEST:\n{user}\n\n"
            f"Sampling guidance: temperature={temperature}, max_tokens={max_tokens}."
        )
        env = dict(os.environ)
        env["XDG_DATA_HOME"] = str(opencode_data_home(self.role))
        env["XDG_CONFIG_HOME"] = str(opencode_config_home(self.role))
        command = [
            "opencode",
            "run",
            "--pure",
            "--format",
            "json",
            "--model",
            self.model,
            "--dir",
            str(self.trace_dir.parent.parent),
            prompt,
        ]
        try:
            process = subprocess.Popen(
                command,
                env=env,
                stdout=subprocess.PIPE,
                stderr=subprocess.PIPE,
                text=True,
                bufsize=1,
            )
        except OSError as error:
            raise LLMError(f"could not start opencode: {error}") from error
        assert process.stdout is not None
        text_parts: list[str] = []
        events: list[dict[str, Any]] = []
        try:
            for raw in process.stdout:
                line = raw.strip()
                if not line:
                    continue
                try:
                    event = json.loads(line)
                except json.JSONDecodeError:
                    continue
                if isinstance(event, dict):
                    events.append(event)
                    if event.get("type") == "text":
                        text = str((event.get("part") or {}).get("text") or "")
                        if text:
                            text_parts.append(text)
                            print(
                                f"[opencode:{self.role}] {text[:240]}",
                                file=sys.stderr,
                                flush=True,
                            )
            returncode = process.wait(timeout=self.timeout)
        except subprocess.TimeoutExpired as error:
            process.kill()
            raise LLMError(f"opencode {self.role} timed out after {self.timeout}s") from error
        stderr = process.stderr.read() if process.stderr else ""
        if returncode != 0:
            raise LLMError(
                f"opencode {self.role} exited {returncode}: {stderr[-500:]}"
            )
        content = "".join(text_parts).strip()
        if not content:
            raise LLMError(f"opencode {self.role} returned no text event")
        parsed = _extract_json(content)
        self._trace(system=system, user=user, response=parsed, events=events)
        return parsed

    def _trace(
        self,
        *,
        system: str,
        user: str,
        response: Any,
        events: list[dict[str, Any]],
    ) -> None:
        self.trace_dir.mkdir(parents=True, exist_ok=True)
        stamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%S_%fZ")
        finish = next(
            (event for event in reversed(events) if event.get("type") == "step_finish"),
            {},
        )
        payload = {
            "schema_version": "radeon-opencode-trace.v1",
            "at": datetime.now(timezone.utc).isoformat(),
            "role": self.role,
            "backend": "opencode",
            "model": self.model,
            "family": self.family,
            "request": {"system": system, "user": user},
            "response": response,
            "session_id": finish.get("sessionID"),
            "tokens": (finish.get("part") or {}).get("tokens"),
        }
        (self.trace_dir / f"{stamp}.json").write_text(
            json.dumps(payload, ensure_ascii=False, indent=2) + "\n",
            encoding="utf-8",
        )


def build_clients(
    config: dict[str, Any],
    secrets: dict[str, str],
    run_dir: Path,
    *,
    transports: dict[str, Transport] | None = None,
) -> tuple[RoleClient | OpenCodeRoleClient, RoleClient | OpenCodeRoleClient]:
    transports = transports or {}
    clients = [
        build_role_client(
            config,
            secrets,
            run_dir,
            role,
            transport=transports.get(role),
        )
        for role in ("implement", "validate")
    ]
    return clients[0], clients[1]


def build_role_client(
    config: dict[str, Any],
    secrets: dict[str, str],
    run_dir: Path,
    role: str,
    *,
    transport: Transport | None = None,
) -> RoleClient | OpenCodeRoleClient:
    """Build one configured role without requiring the other role.

    Reviewer mode deliberately reuses the Implement profile and does not need a
    Validate credential. End-to-End and Interactive still call
    :func:`build_clients`, which preserves the two-role isolation contract.
    """
    if role not in {"implement", "validate"}:
        raise ValueError("role must be implement or validate")
    backend = str(config.get(f"{role}_backend") or "direct")
    if backend == "opencode":
        return OpenCodeRoleClient(
            role=role,
            model=str(config[f"{role}_model"]),
            family=str(config[f"{role}_family"]),
            trace_dir=run_dir / "llm-traces" / role,
        )
    env_name = str(config[f"{role}_api_key_env"])
    return RoleClient(
        role=role,
        endpoint=str(config[f"{role}_endpoint"]),
        model=str(config[f"{role}_model"]),
        family=str(config[f"{role}_family"]),
        api_key=secrets[env_name],
        trace_dir=run_dir / "llm-traces" / role,
        transport=transport or _default_transport,
    )
