import asyncio
import json
from concurrent.futures import ThreadPoolExecutor
from types import SimpleNamespace
from unittest.mock import AsyncMock, Mock, patch

import pytest

from plugins_func.register import Action
from plugins_func.functions.random_joke import random_joke
from test_guide_announcement import conn as chat_conn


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


@pytest.mark.asyncio
@pytest.mark.parametrize("probability, joke", [(0, "预置笑话"), (100, "即兴笑话")])
async def test_spoken_joke_is_available_to_the_next_turn(chat_conn, monkeypatch, probability, joke):
    from core.handle import intentHandler

    chat_conn.config = {"plugins": {"random_joke": {
        "jokes": ["预置笑话"], "llm_probability": probability,
    }}}
    chat_conn.loop = asyncio.get_running_loop()
    chat_conn.intent_type = "embedding"
    chat_conn.tts.tts_one_sentence = Mock()
    chat_conn.llm.response.return_value = iter(["即兴笑话"])

    async def execute(conn, call):
        return await random_joke(conn)

    chat_conn.func_handler.handle_llm_function_call = AsyncMock(side_effect=execute)
    monkeypatch.setattr(intentHandler, "send_stt_message", AsyncMock())
    report = Mock()
    monkeypatch.setattr(intentHandler, "enqueue_tool_report", report)
    with ThreadPoolExecutor(max_workers=1) as executor:
        chat_conn.executor = executor
        intent = json.dumps({"function_call": {"name": "random_joke", "arguments": {}}})
        assert await intentHandler.process_intent_result(chat_conn, intent, "讲个笑话")
        await asyncio.wrap_future(executor.submit(lambda: None))

    messages, _ = chat_conn._prepare_llm_request("刚才讲的是什么？", chat_conn.sentence_id, 0)
    assert messages[-1] == {"role": "assistant", "content": joke}
    assert chat_conn.tts.tts_one_sentence.call_args.kwargs["content_detail"] == joke
    if probability == 0:
        report.assert_called_with(chat_conn, "random_joke", {}, joke, report_tool_call=False)
        chat_conn.llm.response.assert_not_called()
