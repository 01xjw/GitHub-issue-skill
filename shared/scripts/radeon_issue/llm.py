"""Small OpenAI-compatible clients with hard implement/validate separation."""

from __future__ import annotations

import json
import re
import urllib.error
import urllib.request
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Callable

from .config import redact_text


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


def build_clients(
    config: dict[str, Any],
    secrets: dict[str, str],
    run_dir: Path,
    *,
    transports: dict[str, Transport] | None = None,
) -> tuple[RoleClient, RoleClient]:
    transports = transports or {}
    clients = []
    for role in ("implement", "validate"):
        env_name = str(config[f"{role}_api_key_env"])
        clients.append(
            RoleClient(
                role=role,
                endpoint=str(config[f"{role}_endpoint"]),
                model=str(config[f"{role}_model"]),
                family=str(config[f"{role}_family"]),
                api_key=secrets[env_name],
                trace_dir=run_dir / "llm-traces" / role,
                transport=transports.get(role, _default_transport),
            )
        )
    return clients[0], clients[1]
