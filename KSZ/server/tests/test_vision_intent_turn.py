import asyncio
import json
import queue
import threading
import time
from concurrent.futures import ThreadPoolExecutor
from types import SimpleNamespace
from unittest.mock import AsyncMock, Mock

import pytest

from core.handle import intentHandler
from core.providers.tts.dto.dto import ContentType, SentenceType, TTSMessageDTO
from core.utils.vision_stream import get_vision_sessions
from plugins_func.register import Action, ActionResponse


def run_camera_intent(monkeypatch, streaming, outcome):
    async def run():
        messages = queue.Queue()
        before_result = []
        conn = SimpleNamespace(
            sentence_id="camera-turn", session_id="camera-session", client_abort=False,
            features={"vision_stream": streaming}, config={}, intent_type="embedding",
            logger=Mock(), dialogue=Mock(), tool_feedback=Mock(),
            stop_event=threading.Event(), loop=asyncio.get_running_loop(),
            tts=SimpleNamespace(tts_text_queue=messages, store_tts_text=Mock()),
        )

        def queue_text(text, sentence_id):
            messages.put(TTSMessageDTO(
                sentence_id, SentenceType.MIDDLE, ContentType.TEXT, content_detail=text,
            ))

        conn.tts.tts_complete_sentence = Mock(side_effect=lambda _, text, sentence_id: queue_text(text, sentence_id))
        conn.tts.tts_one_sentence = Mock(side_effect=lambda _, kind, *, content_detail, sentence_id: queue_text(content_detail, sentence_id))

        async def camera(_, call):
            before_result.extend(messages.queue)
            if outcome == "legacy":
                return ActionResponse(Action.RESPONSE, response="看到了绿色的图像。")
            if outcome == "failure":
                raise RuntimeError("camera unavailable")
            sessions = get_vision_sessions(conn)
            request = sessions.begin_mcp(conn.sentence_id, time.monotonic() + 120)
            if outcome == "abort":
                conn.client_abort = True
            elif outcome == "superseded":
                conn.sentence_id = "new-turn"
            sessions.emit(request, "看到了绿色的图像。")
            sessions.finish(request)
            return ActionResponse(Action.NONE)

        conn.func_handler = SimpleNamespace(handle_llm_function_call=camera)
        guide = SimpleNamespace(search_tool_disabled=lambda *_: False, ONLINE_SEARCH_TOOLS=())
        monkeypatch.setattr(intentHandler, "guide", guide)
        monkeypatch.setattr(intentHandler, "send_stt_message", AsyncMock())
        monkeypatch.setattr(intentHandler, "enqueue_tool_report", Mock())

        with ThreadPoolExecutor(max_workers=1) as executor:
            pending = []

            def submit(function):
                future = executor.submit(function)
                pending.append(future)
                return future

            conn.executor = SimpleNamespace(submit=submit)
            handled = await intentHandler.process_intent_result(conn, json.dumps({
                "function_call": {"name": "self_camera_take_photo", "arguments": {}},
            }), "拍照识别当前图像。")
            assert handled is True
            await asyncio.wait_for(asyncio.wrap_future(pending[0]), 5)
        return conn, list(messages.queue), before_result

    return asyncio.run(run())


@pytest.mark.parametrize("streaming,outcome", [
    (True, "stream"), (True, "legacy"), (False, "legacy"), (True, "failure"),
])
def test_camera_intent_opens_and_closes_one_tts_turn(monkeypatch, streaming, outcome):
    conn, messages, before_result = run_camera_intent(monkeypatch, streaming, outcome)

    assert [message.sentence_type for message in before_result] == ([SentenceType.FIRST] if streaming else [])
    assert [message.sentence_type for message in messages] == [
        SentenceType.FIRST, SentenceType.MIDDLE, SentenceType.LAST,
    ]
    assert all(message.sentence_id == "camera-turn" for message in messages)
    assert bool(conn.tts.tts_complete_sentence.call_count) is (outcome == "stream")
    if outcome != "failure":
        assert messages[1].content_detail == "看到了绿色的图像。"


@pytest.mark.parametrize("outcome", ["abort", "superseded"])
def test_cancelled_camera_intent_does_not_speak_or_finish_a_new_turn(monkeypatch, outcome):
    conn, messages, _ = run_camera_intent(monkeypatch, True, outcome)

    assert [message.sentence_type for message in messages] == [SentenceType.FIRST]
    conn.tts.tts_complete_sentence.assert_not_called()
    conn.tts.tts_one_sentence.assert_not_called()
