import asyncio
import json
from concurrent.futures import ThreadPoolExecutor
from threading import Event
from types import SimpleNamespace
from unittest.mock import AsyncMock, Mock

import pytest

from core.handle import intentHandler
from core.handle.receiveAudioHandle import startToChat
from core.providers.tools.device_mcp.mcp_handler import MCPClient, call_mcp_tool, handle_mcp_message
from core.providers.tools.unified_tool_handler import UnifiedToolHandler
from core.providers.tts.dto.dto import SentenceType
from core.utils.vision_stream import get_vision_sessions
from ksz_guide import integration
from ksz_guide.device_volume import device_control_hint, device_volume_hint, infer_volume_command, volume_command
from ksz_guide.intent_embedding import EmbeddingIntentClassifier, normalize_intent_text
from test_guide_announcement import assistant_text, conn as chat_conn


@pytest.mark.asyncio
@pytest.mark.parametrize("text", ["我应该怎么调亮度？", "音量怎么调？", "这台设备如何切换深色模式？"])
async def test_explicit_device_how_to_goes_to_chat(text):
    conn = SimpleNamespace()
    route = json.loads(await integration.classify_embedding_intent(conn, text))
    assert route["function_call"]["name"] == "continue_chat"
    assert conn.ksz_route == "direct_answer"


@pytest.mark.asyncio
async def test_direct_mcp_brightness_call_is_clamped_before_sending(monkeypatch):
    client = MCPClient()
    await client.set_ready(True)
    await client.add_tool({"name": "self.screen.set_brightness"})

    async def send(connection, payload):
        assert payload["params"]["name"] == "self.screen.set_brightness"
        assert payload["params"]["arguments"] == {"brightness": 10}
        client.call_results[payload["id"]].set_result({"content": [{"text": "ok"}]})

    monkeypatch.setattr("core.providers.tools.device_mcp.mcp_handler.send_mcp_message", send)
    value = {"brightness": 2}
    result = await call_mcp_tool(None, client, "self_screen_set_brightness", value)
    assert result == "ok" and value == {"brightness": 2}
    with pytest.raises(ValueError):
        await call_mcp_tool(None, client, "self_screen_set_brightness", {"brightness": True})


@pytest.mark.parametrize("text", [
    "不要提高音量", "不要把音量调到最大", "搜索音量调节教程", "音量越大越好吗",
    "把亮度调到最高", "音量调到5.5%", "大一点", "你好",
])
def test_volume_command_leaves_other_utterances_to_normal_routing(text):
    assert volume_command(text) is None


@pytest.mark.parametrize("text,expected", [
    ("，现在音量是多少？", "现在音量是多少"),
    ("  音量调到 50% 。 ", "音量调到50%"),
    ("搜索一下，APEC 的最新消息？", "搜索一下APEC的最新消息"),
])
def test_intent_normalization_only_removes_edge_noise(text, expected):
    assert normalize_intent_text(text) == expected


@pytest.mark.parametrize("text,expected", [
    ("，现在音量是多少？", {}),
    ("再音量是多少？", {}),
    ("调到50%。", {"volume": 50}),
    ("音量调到最大，调到100%。", {"volume": 100}),
    ("声音太小了", {"delta": 10}),
    ("声音有点小", {"delta": 10}),
    ("音量有点大", {"delta": -10}),
    ("音量，调高二十", {"delta": 20}),
    ("音量调到5,5%", None),
    ("声量调低一点", {"delta": -10}),
    ("音量调高到50%", {"volume": 50}),
])
def test_volume_parser_normalizes_asr_variants(text, expected):
    assert infer_volume_command(text) == expected


@pytest.mark.parametrize("text,expected", [
    ("调到50%", True),
    ("调到最大", True),
    ("音量怎么调", True),
    ("质量提高10%", False),
    ("不要把音量调到最大", False),
    ("搜索音量调节教程", False),
    ("调高亮度", False),
])
def test_volume_hint_does_not_capture_unrelated_requests(text, expected):
    assert device_volume_hint(text) is expected


@pytest.mark.parametrize("text,expected", [
    ("音量怎么调", True),
    ("屏幕亮度调到30%", True),
    ("搜索音量调节教程", False),
    ("介绍一下音量", False),
    ("这个设备有什么功能", False),
])
def test_device_control_hint_only_catches_control_requests(text, expected):
    assert device_control_hint(text) is expected


@pytest.mark.asyncio
async def test_device_embedding_requires_volume_domain(monkeypatch):
    classifier = EmbeddingIntentClassifier({"base_url": "https://embedding.test"})
    monkeypatch.setattr(classifier, "_device_references_ready", AsyncMock(return_value={
        "volume": [[1.0, 0.0]], "other": [[0.0, 1.0]],
    }))
    monkeypatch.setattr(classifier, "_embed", AsyncMock(return_value=[[1.0, 0.0]]))

    assert await classifier.classify_device_volume("调到50%") == {"volume": 50}


@pytest.mark.asyncio
async def test_device_hint_falls_back_without_global_search(monkeypatch):
    classifier = SimpleNamespace(
        configured=True,
        classify_device_volume=AsyncMock(return_value=None),
        classify=AsyncMock(side_effect=AssertionError("volume must not reach search classifier")),
    )
    monkeypatch.setattr(integration, "_embedding_classifier", lambda conn: classifier)
    monkeypatch.setattr(integration, "runtime_for", lambda conn: None)
    conn = SimpleNamespace(
        device_id="device-a", logger=Mock(), device_attributes={"language": "zh-CN"},
        func_handler=SimpleNamespace(get_functions=lambda: []),
    )

    result = json.loads(await integration.classify_embedding_intent(conn, "音量怎么调"))

    assert result["function_call"] == {"name": "device_retry", "arguments": {}}


@pytest.mark.asyncio
async def test_device_retry_does_not_call_llm(chat_conn, monkeypatch):
    send_stt = AsyncMock()
    speak = Mock()
    monkeypatch.setattr(intentHandler, "send_stt_message", send_stt)
    monkeypatch.setattr(intentHandler, "speak_txt", speak)

    handled = await intentHandler.process_intent_result(
        chat_conn,
        json.dumps({"function_call": {"name": "device_retry", "arguments": {}}}),
        "音量怎么调",
    )

    assert handled is True
    send_stt.assert_awaited_once_with(chat_conn, "音量怎么调")
    speak.assert_called_once()
    chat_conn.llm.response.assert_not_called()
    chat_conn.llm.response_with_functions.assert_not_called()


@pytest.mark.asyncio
@pytest.mark.parametrize("text,expected_volume,reply", [
    ("这个设备的音量是多少？", None, "当前音量是百分之95。"),
    ("现在的音量是多少？", None, "当前音量是百分之95。"),
    ("提高音量。", 100, "音量已调到百分之100。"),
    ("把声音调小一点。", 85, "音量已调到百分之85。"),
    ("调低音量1点。", 94, "音量已调到百分之94。"),
    ("你好，把音量调到百分之五十。", 50, "音量已调到百分之50。"),
    ("音量调到最大。", 100, "音量已调到百分之100。"),
    ("音量调到最小。", 0, "音量已调到百分之0。"),
    ("调到最大", 100, "音量已调到百分之100。"),
    ("调到最小", 0, "音量已调到百分之0。"),
    ("音量调到最大，调到100%。", 100, "音量已调到百分之100。"),
    ("音量调到静音。", 0, "音量已调到百分之0。"),
    ("请静音。", 0, "音量已调到百分之0。"),
    ("音量调到60。", 60, "音量已调到百分之60。"),
    ("音量调到65。", 65, "暂时无法确认设备音量，请再试一次。"),
    ("把音量调到110。", None, "音量范围是 0 到 100。"),
])
async def test_voice_volume_uses_device_mcp(chat_conn, monkeypatch, text, expected_volume, reply):
    status = "self.get_device_status"
    setter = "self.audio_speaker.set_volume"
    replies = {
        status: {"audio_speaker": {"volume": 95}},
        setter: {60: {"success": True}, 65: {"success": False}}.get(expected_volume, True),
    }
    requests = await voice_device_requests(chat_conn, monkeypatch, text, replies)

    expected_requests = []
    if "volume" not in volume_command(text):
        expected_requests.append((status, {}))
    if expected_volume is not None:
        expected_requests.append((setter, {"volume": expected_volume}))
    assert requests == expected_requests
    assert assistant_text(chat_conn) == [reply]


async def voice_device_requests(chat_conn, monkeypatch, text, replies, *, stream_vision=False):
    monkeypatch.setattr(
        integration, "_embedding_classifier", Mock(side_effect=AssertionError("device command reached embedding")),
    )
    monkeypatch.setattr(intentHandler, "enqueue_tool_report", Mock())
    monkeypatch.setattr(intentHandler, "send_stt_message", AsyncMock())
    chat_conn.config = {
        "enable_wakeup_words_response_cache": False, "tool_call_timeout": 1,
        "Intent": {"embedding": {"functions": []}}, "selected_module": {"Intent": "embedding"},
    }
    chat_conn.cmd_exit = []
    chat_conn.loop = asyncio.get_running_loop()
    chat_conn.intent_type = "embedding"
    chat_conn.need_bind = False
    chat_conn.max_output_size = 0
    chat_conn.client_is_speaking = False
    chat_conn.features["mcp"] = True
    chat_conn.features["vision_stream"] = stream_vision
    chat_conn.stop_event = Event()
    chat_conn.tts.tts_one_sentence = Mock()
    chat_conn.mcp_client = MCPClient()
    await chat_conn.mcp_client.set_ready(True)
    for tool in replies:
        await chat_conn.mcp_client.add_tool({"name": tool, "description": "", "inputSchema": {}})
    chat_conn.func_handler = UnifiedToolHandler(chat_conn)
    requests = []

    async def send(message):
        message = json.loads(message)
        if message["type"] != "mcp":
            return
        payload = message["payload"]
        assert payload["method"] == "tools/call"
        params = payload["params"]
        requests.append((params["name"], params["arguments"]))
        result = replies[params["name"]]
        if stream_vision and result["success"]:
            sessions = get_vision_sessions(chat_conn)
            request = sessions.claim_mcp(params["_meta"]["vision_request_id"])
            assert sessions.emit(request, result["response"])
            sessions.finish(request)
            result = {**result, "delivery": "streamed"}
        await handle_mcp_message(chat_conn, chat_conn.mcp_client, {
            "id": payload["id"],
            "result": {"content": [{"type": "text", "text": json.dumps(result)}]},
        })

    chat_conn.websocket = SimpleNamespace(send=send)
    with ThreadPoolExecutor(max_workers=1) as executor:
        chat_conn.executor = executor
        await startToChat(chat_conn, text)
        await asyncio.wrap_future(executor.submit(lambda: None))

    chat_conn.llm.response.assert_not_called()
    chat_conn.llm.response_with_functions.assert_not_called()
    return requests


@pytest.mark.asyncio
@pytest.mark.parametrize("text,read_status,brightness,reply", [
    ("现在屏幕亮度是多少？", True, None, "当前屏幕亮度是百分之95。"),
    ("你好，能不能，帮我把屏幕亮度调整到百分之五十。", False, 50, "屏幕亮度已调到百分之50。"),
    ("把亮度调高到30%", False, 30, "屏幕亮度已调到百分之30。"),
    ("调高亮度", True, 100, "屏幕亮度已调到百分之100。"),
    ("把屏幕调暗一点", True, 85, "屏幕亮度已调到百分之85。"),
    ("屏幕太亮了", True, 85, "屏幕亮度已调到百分之85。"),
    ("把亮度调到最高", False, 100, "屏幕亮度已调到百分之100。"),
    ("把亮度调到最低", False, 10, "屏幕亮度已调到百分之10。"),
    ("屏幕亮度调到5%", False, 10, "屏幕亮度已调到百分之10。"),
    ("屏幕亮度调到110%", False, None, "屏幕亮度范围是 10 到 100。"),
])
async def test_voice_brightness_uses_device_mcp(chat_conn, monkeypatch, text, read_status, brightness, reply):
    status = "self.get_device_status"
    setter = "self.screen.set_brightness"
    requests = await voice_device_requests(
        chat_conn, monkeypatch, text, {status: {"screen": {"brightness": 95}}, setter: True},
    )

    expected_requests = [(status, {})] if read_status else []
    if brightness is not None:
        expected_requests.append((setter, {"brightness": brightness}))
    assert requests == expected_requests
    assert assistant_text(chat_conn) == [reply]


@pytest.mark.asyncio
@pytest.mark.parametrize("setter_reply", [None, False])
async def test_voice_brightness_requires_a_successful_device_reply(chat_conn, monkeypatch, setter_reply):
    setter = "self.screen.set_brightness"
    replies = {} if setter_reply is None else {setter: setter_reply}
    requests = await voice_device_requests(chat_conn, monkeypatch, "亮度调到50%", replies)

    assert requests == ([(setter, {"brightness": 50})] if replies else [])
    assert assistant_text(chat_conn) == ["暂时无法确认屏幕亮度，请再试一次。"]


@pytest.mark.asyncio
async def test_voice_brightness_delta_never_goes_below_ten(chat_conn, monkeypatch):
    status = "self.get_device_status"
    setter = "self.screen.set_brightness"
    requests = await voice_device_requests(
        chat_conn, monkeypatch, "把屏幕调暗一点",
        {status: {"screen": {"brightness": 15}}, setter: True},
    )

    assert requests == [(status, {}), (setter, {"brightness": 10})]


@pytest.mark.asyncio
@pytest.mark.parametrize("text,tool,arguments,device_reply,spoken_reply", [
    ("把屏幕主题切换成深色模式", "self.screen.set_theme", {"theme": "dark"}, True, "屏幕主题已切换。"),
    ("屏幕主题换成浅色", "self.screen.set_theme", {"theme": "light"}, False, "暂时无法确认屏幕主题，请再试一次。"),
    (
        "请拍照，识别眼前的展品。", "self.camera.take_photo", {"question": "请拍照，识别眼前的展品。"},
        {"success": True, "response": "眼前是一件青铜器。"}, "眼前是一件青铜器。",
    ),
])
async def test_voice_theme_and_photo_use_the_advertised_mcp_tool(
    chat_conn, monkeypatch, text, tool, arguments, device_reply, spoken_reply,
):
    requests = await voice_device_requests(chat_conn, monkeypatch, text, {tool: device_reply})

    assert requests == [(tool, arguments)]
    assert assistant_text(chat_conn) == [spoken_reply]


@pytest.mark.asyncio
@pytest.mark.parametrize("captured", [True, False])
async def test_voice_photo_closes_the_streaming_tts_turn(chat_conn, monkeypatch, captured):
    text = "请拍照，识别眼前的展品。"
    reply = "眼前是一件青铜器。" if captured else "视觉服务暂时不可用，请稍后再试。"
    await voice_device_requests(chat_conn, monkeypatch, text, {
        "self.camera.take_photo": {"success": captured, "response": reply},
    }, stream_vision=True)

    queued = list(chat_conn.tts.tts_text_queue.queue)
    middle = [SentenceType.MIDDLE] if captured else []
    assert [message.sentence_type for message in queued] == [SentenceType.FIRST, *middle, SentenceType.LAST]
    assert assistant_text(chat_conn) == [reply]


@pytest.mark.asyncio
async def test_photo_embedding_uses_question_parameter(monkeypatch):
    classifier = EmbeddingIntentClassifier({"base_url": "https://embedding.test"})
    monkeypatch.setattr(classifier, "_references_ready", AsyncMock(return_value={"take_photo": [1.0, 0.0]}))
    monkeypatch.setattr(classifier, "_embed", AsyncMock(return_value=[[1.0, 0.0]]))
    text = "看看眼前的展品"
    result = await classifier.classify(text, {"self_camera_take_photo"})
    assert result["function_call"] == {"name": "self_camera_take_photo", "arguments": {"question": text}}


@pytest.mark.asyncio
@pytest.mark.parametrize("text", ["把屏幕关掉", "不要调高亮度"])
async def test_device_controls_without_a_direct_match_fall_back(chat_conn, monkeypatch, text):
    monkeypatch.setattr(integration, "_embedding_classifier", lambda conn: None)
    chat_conn.intent_type = "embedding"
    chat_conn.cmd_exit = []
    chat_conn.config = {"enable_wakeup_words_response_cache": False}

    assert not await intentHandler.handle_user_intent(chat_conn, text)
    assert chat_conn.ksz_embedding_use_tools is True


@pytest.mark.asyncio
@pytest.mark.parametrize("text", [
    "拍照教程", "拍照看看，不要拍了", "我应该按住哪个色哪个按钮跟你说话？",
    "我应该按着哪个按钮跟你说话？", "我应该按着哪个按钮拍照？", "拍照键在哪里？",
])
async def test_photo_and_button_inquiries_bypass_embedding_tools(chat_conn, monkeypatch, text):
    monkeypatch.setattr(integration, "_embedding_classifier", Mock(side_effect=AssertionError("reached embedding")))
    chat_conn.intent_type = "embedding"
    chat_conn.cmd_exit = []
    chat_conn.config = {"enable_wakeup_words_response_cache": False}

    assert not await intentHandler.handle_user_intent(chat_conn, text)
    assert chat_conn.ksz_embedding_use_tools is False


@pytest.mark.asyncio
async def test_battery_query_uses_device_status(chat_conn, monkeypatch):
    monkeypatch.setattr(integration, "_embedding_classifier", Mock(side_effect=AssertionError("status reached embedding")))

    result = json.loads(await integration.classify_embedding_intent(chat_conn, "设备电量还剩多少？"))

    assert result["function_call"] == {"name": "self_get_device_status", "arguments": {}}
