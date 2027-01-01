"""Which models are offered: what Claude Code and a gateway report, without the unsuitable ones."""

import httpx
import pytest

from aisb_workspace.assistant import models
from aisb_workspace.assistant.models import EFFORTS, Model, available_models, parse_model


@pytest.mark.parametrize(
    ("model_id", "family", "version"),
    [
        ("claude-opus-5-5", "opus", (5, 5)),
        ("anthropic/claude-sonnet-5[1m]", "sonnet", (5, 0)),
        ("anthropic/claude-haiku-5.5", "haiku", (5, 5)),
        ("claude-opus-4-6-20260205", "opus", (4, 6)),
    ],
)
def test_a_model_is_recognised_by_its_id(model_id, family, version):
    model = parse_model(model_id, EFFORTS)
    assert model is not None and (model.family, model.version) == (family, version)


@pytest.mark.parametrize(
    "model_id",
    [
        "claude-fable-5-2",  # left out on purpose
        "claude-haiku-4-5-20251001",  # no auto mode
        "claude-opus-4-20250514",
        "anthropic/claude-opus-5.5:batch",
        "anthropic/~anthropic/claude-opus-latest[1m]",
        "anthropic/openai/gpt-6.2-astra[1m]",
    ],
)
def test_other_models_are_not_offered(model_id):
    assert parse_model(model_id, EFFORTS) is None


async def test_the_gateways_models_add_to_those_claude_code_knows(monkeypatch):
    known = Model("anthropic/claude-opus-5.5", "opus", (5, 5), ["low", "high"], "opus")

    async def known_to_claude_code():
        return [known]

    def gateway(request: httpx.Request) -> httpx.Response:
        assert str(request.url).startswith("https://gateway.example/api/v1/models")
        assert request.headers["authorization"] == "Bearer key"
        ids = ["claude-sonnet-5[1m]", "claude-opus-5.5[1m]", "claude-opus-4.8", "claude-opus-5.6"]
        return httpx.Response(200, json={"data": [{"id": f"anthropic/{id}"} for id in ids]})

    use_gateway(monkeypatch, gateway)
    monkeypatch.setattr(models, "_known_to_claude_code", known_to_claude_code)

    found = await available_models()

    names = [model.as_json()["name"] for model in found]
    assert names == ["Opus 5.6", "Opus 5.5", "Opus 4.8", "Sonnet 5"]
    assert found[1] == known
    assert found[1].as_json()["aliases"] == ["claude-opus-5-5", "opus"]


async def test_a_gateway_that_lists_no_models_is_no_problem(monkeypatch):
    use_gateway(monkeypatch, lambda request: httpx.Response(404))
    assert await models._offered_by_gateway() == []


def use_gateway(monkeypatch, answer) -> None:
    client = httpx.AsyncClient
    monkeypatch.setenv("ANTHROPIC_BASE_URL", "https://gateway.example/api/")
    monkeypatch.setenv("ANTHROPIC_AUTH_TOKEN", "key")
    monkeypatch.setattr(
        models.httpx,
        "AsyncClient",
        lambda **options: client(transport=httpx.MockTransport(answer), **options),
    )
