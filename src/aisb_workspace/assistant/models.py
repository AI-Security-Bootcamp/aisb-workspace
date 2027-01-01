"""The models the participant can choose for the assistant: what their credentials offer.

Claude Code knows which models it can use and the effort levels of each. Behind a gateway
(ANTHROPIC_BASE_URL, for example OpenRouter) it knows only the models named in the
environment, so the gateway is asked for the others.
"""

import logging
import os
import re
from dataclasses import dataclass
from typing import Any

import httpx
from claude_agent_sdk import ClaudeAgentOptions, ClaudeSDKClient, ClaudeSDKError

EFFORTS = ["low", "medium", "high", "xhigh", "max"]
# The families offered (Fable is left out on purpose), in the order they are listed.
FAMILIES = ["opus", "sonnet", "haiku"]
# Older models do not support Claude Code's auto mode, which decides on the assistant's actions.
OLDEST_VERSION = (4, 6)

# "claude-opus-5-5", "anthropic/claude-opus-5.5", "claude-haiku-4-5-20251001"
_MODEL_ID = re.compile(rf"claude-({'|'.join(FAMILIES)})-(\d+)(?:[-.](\d{{1,2}}))?(?:-\d{{8}})?$")

log = logging.getLogger(__name__)


@dataclass(frozen=True)
class Model:
    id: str
    family: str
    version: tuple[int, int]
    efforts: list[str]
    # The short name that also stands for this model ("opus"), if there is one.
    alias: str | None = None

    def as_json(self) -> dict[str, Any]:
        numbers = [str(number) for number in self.version if number]
        version = ".".join(numbers)
        # A gateway may offer it under an id of its own ("anthropic/claude-opus-5.5").
        anthropic_id = "-".join(["claude", self.family, *numbers])
        return {
            "id": self.id,
            "name": f"{self.family.capitalize()} {version}",
            "family": self.family.capitalize(),
            "version": version,
            "efforts": self.efforts,
            "aliases": [anthropic_id, *([self.alias] if self.alias else [])],
        }


async def available_models() -> list[Model]:
    """The models on offer: by family, the newest first."""
    found = [*await _known_to_claude_code(), *await _offered_by_gateway()]
    # Where both name a model, Claude Code's entry counts: it has the alias and the effort levels.
    unique = {(model.family, model.version): model for model in reversed(found)}
    newest_first = sorted(unique.values(), key=lambda model: model.version, reverse=True)
    return sorted(newest_first, key=lambda model: FAMILIES.index(model.family))


def parse_model(model_id: str, efforts: list[str], alias: str | None = None) -> Model | None:
    """The model an id stands for, or None if it is not one we offer."""
    # Claude Code writes "[1m]" after the id of a model with a context window of a million tokens.
    model_id = model_id.removesuffix("[1m]")
    match = _MODEL_ID.search(model_id)
    if match is None:
        return None
    version = (int(match[2]), int(match[3] or 0))
    return Model(model_id, match[1], version, efforts, alias) if version >= OLDEST_VERSION else None


async def _known_to_claude_code() -> list[Model]:
    options = ClaudeAgentOptions(
        setting_sources=[], strict_mcp_config=True, cli_path=os.environ.get("CLAUDE_CLI_PATH") or None
    )
    try:
        async with ClaudeSDKClient(options) as client:
            entries = (await client.get_server_info() or {}).get("models", [])
    except ClaudeSDKError as error:
        log.warning("Claude Code did not list its models: %s", error)
        return []
    models = []
    for entry in entries:
        name = entry["value"]
        if name != "default":  # one of the others, a second time
            alias = name if name in FAMILIES else None
            model_id = entry.get("resolvedModel") or name
            models.append(parse_model(model_id, entry.get("supportedEffortLevels", []), alias))
    return [model for model in models if model]


async def _offered_by_gateway() -> list[Model]:
    gateway = os.environ.get("ANTHROPIC_BASE_URL", "").rstrip("/")
    if not gateway or httpx.URL(gateway).host == "api.anthropic.com":
        return []
    headers = {"anthropic-version": "2023-06-01"}
    if token := os.environ.get("ANTHROPIC_AUTH_TOKEN"):
        headers["Authorization"] = f"Bearer {token}"
    elif key := os.environ.get("ANTHROPIC_API_KEY"):
        headers["x-api-key"] = key
    try:
        async with httpx.AsyncClient(timeout=10) as client:
            reply = await client.get(f"{gateway}/v1/models", params={"limit": 1000}, headers=headers)
        reply.raise_for_status()
        ids = [entry["id"] for entry in reply.json()["data"]]
    except (httpx.HTTPError, ValueError, KeyError, TypeError) as error:
        log.warning("The gateway did not list its models: %s", error)
        return []
    # It does not say which effort levels a model has. Claude Code uses the nearest lower one
    # where a model lacks the level asked for.
    return [model for model_id in ids if (model := parse_model(model_id, EFFORTS))]
