from types import SimpleNamespace
from unittest.mock import patch

import pytest

from plugins_func.register import Action
from plugins_func.functions.random_joke import random_joke


def conn(config):
    return SimpleNamespace(config=config)


@pytest.mark.asyncio
async def test_random_joke_returns_configured_joke():
    result = await random_joke(conn({"plugins": {"random_joke": {
        "jokes": ["预置笑话"], "llm_probability": 0,
    }}}))

    assert result.action == Action.RESPONSE
    assert result.response == "预置笑话"


@pytest.mark.asyncio
async def test_random_joke_ignores_legacy_query_argument():
    result = await random_joke(conn({"plugins": {"random_joke": {
        "jokes": ["预置笑话"], "llm_probability": 0,
    }}}), query="讲个笑话")

    assert result.action == Action.RESPONSE
    assert result.response == "预置笑话"


@pytest.mark.asyncio
async def test_random_joke_can_request_llm_generation():
    config = {"plugins": {"random_joke": {
        "jokes": ["预置笑话"], "llm_probability": 100,
    }}}
    with patch("plugins_func.functions.random_joke.random.random", return_value=0.5):
        result = await random_joke(conn(config))

    assert result.action == Action.REQLLM
    assert "原创" in result.result


@pytest.mark.asyncio
async def test_random_joke_generates_when_no_presets_exist():
    result = await random_joke(conn({"plugins": {"random_joke": {"jokes": []}}}))

    assert result.action == Action.REQLLM
