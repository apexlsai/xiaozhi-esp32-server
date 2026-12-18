import asyncio
import json
import threading
from concurrent.futures import ThreadPoolExecutor
from types import SimpleNamespace
from unittest.mock import AsyncMock, Mock

import pytest

from core.handle.sendAudioHandle import _send_sentence_start
from core.providers.tts.dto.dto import ContentType, SentenceType
from core.providers.tools.base import ToolDefinition, ToolType
from core.providers.tools.unified_tool_manager import ToolManager
from ksz_guide import integration
from ksz_guide.feedback import SEARCH_PHRASES, CameraFeedbackScheduler
from ksz_guide.intent_embedding import EmbeddingIntentClassifier, external_museum_query, is_greeting
from ksz_guide.search_parallel import attach_web_search
from plugins_func.register import Action, ActionResponse
from test_guide_announcement import conn as chat_conn, messages, spoken, assistant_text


def test_search_router_does_not_invent_tools():
    original = [{"id": "weather-1", "name": "get_weather", "arguments": "{}"}]
    assert attach_web_search(SimpleNamespace(), original, query="查一下天气") == original
    assert attach_web_search(SimpleNamespace(), [], query="查一下天气") == []


def test_search_router_preserves_model_selected_calls():
    original = [{"id": "web-1", "name": "web_search", "arguments": '{"query":"APEC"}'}]
    assert attach_web_search(SimpleNamespace(), original, query="搜索一下APEC") == original


@pytest.mark.asyncio
@pytest.mark.parametrize("tools", [("web_search",), ("yuanbao_search",), ("web_search", "yuanbao_search")])
async def test_model_selected_search_queues_feedback_once_before_tools(chat_conn, monkeypatch, tools):
    chat_conn.loop = asyncio.get_running_loop()
    chat_conn.intent_type = "function_call"
    chat_conn.stop_event = threading.Event()
    chat_conn.features = {"emoji": True}
    chat_conn.tool_feedback = CameraFeedbackScheduler(chat_conn, choose=lambda phrases: phrases[1])
    chat_conn.tts.tts_tool_feedback = chat_conn.tts.tts_complete_sentence
    chat_conn.func_handler.has_tool = lambda name: name in tools
    phrase = SEARCH_PHRASES["zh-CN"][1]
    answer = "根据检索结果确认的回答。"
    prompts_at_dispatch = []

    async def execute(conn, call):
        prompts_at_dispatch.append((call["name"], spoken(conn)))
        return ActionResponse(Action.REQLLM, result="检索事实")

    chat_conn.func_handler.handle_llm_function_call = AsyncMock(
        side_effect=execute
    )
    monkeypatch.setattr("core.connection.enqueue_tool_report", Mock())
    chat_conn.llm.response_with_functions.side_effect = [
        iter([("", [
            SimpleNamespace(index=index, id=f"search-{index}", function=SimpleNamespace(
                name=name, arguments='{"query":"APEC峰会"}',
            ))
            for index, name in enumerate(tools)
        ])]),
        iter([("😌" + answer, None)]),
    ]
    await asyncio.to_thread(chat_conn.chat, "搜索一下APEC领导人峰会")
    assert spoken(chat_conn) == phrase + answer
    assert assistant_text(chat_conn) == [answer]
    assert prompts_at_dispatch == [(tool, phrase) for tool in tools]

    def wire_events():
        wire = [json.loads(item.args[0]) for item in chat_conn.websocket.send.await_args_list]
        return [item.get("emotion", item.get("state")) for item in wire]

    assert wire_events() == ["thinking"]
    for part in phrase.rstrip("。").split("，"):
        await _send_sentence_start(chat_conn, part, chat_conn.sentence_id)
    assert wire_events() == ["thinking", "sentence_start", "sentence_start"]
    await _send_sentence_start(chat_conn, answer, chat_conn.sentence_id)
    assert wire_events() == ["thinking", "sentence_start", "sentence_start", "relaxed", "sentence_start"]


@pytest.mark.asyncio
@pytest.mark.parametrize(("tool", "marker", "answer_emotion"), [
    ("web_search", "😌", "relaxed"),
    ("yuanbao_search", "", "happy"),
])
@pytest.mark.parametrize("emoji_enabled", [True, False])
async def test_embedding_search_sends_thinking_and_answer_emotions(
    chat_conn, monkeypatch, tool, marker, answer_emotion, emoji_enabled,
):
    from core.handle import intentHandler

    chat_conn.loop = asyncio.get_running_loop()
    chat_conn.intent_type = "embedding"
    chat_conn.stop_event = threading.Event()
    chat_conn.features = {"emoji": emoji_enabled}
    chat_conn.device_attributes = {"language": "en", "apexls_role": "expert"}
    chat_conn.tool_feedback = CameraFeedbackScheduler(chat_conn, choose=lambda phrases: phrases[0])
    chat_conn.tts.tts_tool_feedback = chat_conn.tts.tts_complete_sentence
    chat_conn.tts.supports_emotion_style = True
    chat_conn.func_handler.has_tool = lambda name: name == tool
    answer = "Here's what I found."
    delivered = []

    async def execute(conn, call):
        delivered.extend(json.loads(item.args[0]) for item in conn.websocket.send.await_args_list)
        assert call["name"] == tool
        assert spoken(conn) == SEARCH_PHRASES["en"][0]
        assert messages(conn)[0].sentence_type == SentenceType.FIRST
        return ActionResponse(Action.REQLLM, result="Search results")

    chat_conn.func_handler.handle_llm_function_call = AsyncMock(side_effect=execute)
    chat_conn.llm.response.return_value = iter([marker, answer])
    monkeypatch.setattr(intentHandler, "send_stt_message", AsyncMock())
    monkeypatch.setattr(intentHandler, "enqueue_tool_report", Mock())
    with ThreadPoolExecutor(max_workers=1) as executor:
        chat_conn.executor = executor
        intent = json.dumps({"function_call": {"name": tool, "arguments": {"query": "Latest news"}}})
        assert await intentHandler.process_intent_result(chat_conn, intent, "Look up the latest news.")
        await asyncio.wrap_future(executor.submit(lambda: None))

    queued = messages(chat_conn)
    assert [message.sentence_type for message in queued if message.content_type == ContentType.ACTION] == [
        SentenceType.FIRST, SentenceType.LAST,
    ]
    assert spoken(chat_conn) == SEARCH_PHRASES["en"][0] + answer
    assert assistant_text(chat_conn) == [answer]
    assert chat_conn.tts.texts[chat_conn.sentence_id] == answer
    assert [item["emotion"] for item in delivered] == (["thinking"] if emoji_enabled else [])

    emotions = [message.emotion_context for message in queued if message.content_type == ContentType.EMOTION]
    assert [context.emotion for context in emotions] == ([answer_emotion] if emoji_enabled else [])
    context = emotions[0] if emotions else None
    await _send_sentence_start(chat_conn, SEARCH_PHRASES["en"][0].rstrip("."), chat_conn.sentence_id)
    await _send_sentence_start(chat_conn, answer, chat_conn.sentence_id, context)
    wire = [json.loads(item.args[0]) for item in chat_conn.websocket.send.await_args_list]
    assert [item.get("emotion", item.get("state")) for item in wire] == (
        ["thinking", "sentence_start", answer_emotion, "sentence_start"]
        if emoji_enabled else ["sentence_start", "sentence_start"]
    )


def test_greeting_still_streams_without_waiting_for_the_complete_answer(chat_conn):
    chat_conn.intent_type = "function_call"
    chat_conn.func_handler.has_tool = lambda name: True

    def stream():
        yield "你好。", None
        assert spoken(chat_conn) == "你好。"
        yield "可以听到。", None

    chat_conn.llm.response_with_functions.return_value = stream()
    chat_conn.chat("你好")
    assert spoken(chat_conn) == "你好。可以听到。"


@pytest.mark.asyncio
async def test_explicit_search_for_a_museum_stays_an_online_query(monkeypatch):
    classifier = EmbeddingIntentClassifier({"base_url": "https://embedding.test"})
    embed = AsyncMock(side_effect=AssertionError("explicit search does not require embedding"))
    monkeypatch.setattr(classifier, "_embed", embed)
    result = await classifier.classify("搜索一下这个博物馆的最新消息", {"yuanbao_search"})
    assert result["function_call"] == {
        "name": "yuanbao_search", "arguments": {"query": "这个博物馆的最新消息"},
    }


@pytest.mark.asyncio
async def test_explicit_search_uses_selected_web_search_tool():
    classifier = EmbeddingIntentClassifier({"base_url": "https://embedding.test"})

    result = await classifier.classify(
        "搜索一下这个博物馆的最新消息", {"web_search"}, search_tool="web_search",
    )

    assert result["function_call"] == {
        "name": "web_search", "arguments": {"query": "这个博物馆的最新消息"},
    }


@pytest.mark.asyncio
@pytest.mark.parametrize("intent_type", ["embedding", "function_call"])
@pytest.mark.parametrize("question", ["用元宝搜索一下最新消息", "最近有什么娱乐新闻"])
async def test_disabled_online_search_answers_without_tools(chat_conn, monkeypatch, intent_type, question):
    from core.handle import intentHandler

    classifier = EmbeddingIntentClassifier({"base_url": "https://embedding.test"})
    monkeypatch.setattr(classifier, "_references_ready", AsyncMock(return_value={
        "web_search": [1.0, 0.0], "general_chat": [0.0, 1.0],
    }))
    monkeypatch.setattr(classifier, "_embed", AsyncMock(return_value=[[1.0, 0.0]]))
    monkeypatch.setattr(integration, "_embedding_classifier", lambda conn: classifier)
    chat_conn.ksz_online_search_tools = frozenset()
    chat_conn.intent_type = intent_type
    chat_conn.cmd_exit = []
    chat_conn.config = {"enable_wakeup_words_response_cache": False, "wakeup_words": []}
    chat_conn.func_handler.get_functions.return_value = [{"function": {"name": "get_weather"}}]
    chat_conn.llm.response.return_value = iter(["根据已有信息作答。"])

    assert await intentHandler.handle_user_intent(chat_conn, question) is False
    chat_conn.chat(question)

    chat_conn.llm.response_with_functions.assert_not_called()
    assert spoken(chat_conn) == "根据已有信息作答。"


@pytest.mark.asyncio
@pytest.mark.parametrize("provider", [None, "web_search", "yuanbao_search"])
async def test_private_config_limits_online_search_tools(chat_conn, monkeypatch, provider):
    chat_conn.read_config_from_api = True
    chat_conn.config = chat_conn.common_config = {"selected_module": {}}
    chat_conn.headers = {}
    chat_conn.bind_completed_event = asyncio.Event()
    chat_conn.loop = asyncio.get_running_loop()
    private_config = {"prompt": "test"}
    if provider:
        private_config["plugins"] = {provider: {}}
    monkeypatch.setattr("core.connection.get_private_config_from_api", AsyncMock(return_value=private_config))
    monkeypatch.setattr("core.connection.initialize_modules", Mock(return_value={}))
    await chat_conn._initialize_private_config_async()

    tool_type = ToolType.SERVER_MCP
    tools = {
        name: ToolDefinition(name, {"function": {"name": name}}, tool_type)
        for name in ("get_weather", "web_search", "yuanbao_search")
    }
    executor = SimpleNamespace(get_tools=lambda: tools, execute=AsyncMock())
    manager = ToolManager(chat_conn)
    manager.register_executor(tool_type, executor)

    expected = {"get_weather", provider} if provider else {"get_weather"}
    assert set(manager.get_supported_tool_names()) == expected
    for name in tools.keys() - expected:
        result = await manager.execute_tool(name, {"query": "测试"})
        assert result.action == Action.NOTFOUND
    executor.execute.assert_not_awaited()


@pytest.mark.parametrize(("question", "external"), [
    ("深圳博物馆里面有什么重要产品？", True),
    ("帮我查一下萍乡博物馆有哪些藏品", False),
    ("介绍这个博物馆的展品", False),
    ("本馆有哪些藏品", False),
    ("你是深圳博物馆的吗？", False),
    ("[位置变化] 用户当前位于深圳博物馆序厅", False),
    ("What are the highlights of the British Museum?", True),
    ("東京国立博物館の代表的な展示は何ですか", True),
])
def test_named_museums_respect_management_binding(question, external):
    assert external_museum_query(question, {"name": "萍乡市博物馆"}) is external


@pytest.mark.asyncio
@pytest.mark.parametrize("venue", [None, {"name": "萍乡博物馆"}])
async def test_cross_museum_question_selects_yuanbao_before_embedding(monkeypatch, venue):
    monkeypatch.setattr(integration, "_embedding_classifier", lambda conn: None)
    monkeypatch.setattr(integration, "runtime_for", lambda conn: SimpleNamespace(
        context=lambda device_id: {"venue_context": venue},
    ))
    conn = SimpleNamespace(
        device_id="device-a", logger=Mock(),
        func_handler=SimpleNamespace(get_functions=lambda: [{"function": {"name": "yuanbao_search"}}]),
    )
    question = "深圳博物馆里面有什么重要产品？"
    result = json.loads(await integration.classify_embedding_intent(conn, question))
    assert result["function_call"] == {"name": "yuanbao_search", "arguments": {"query": question}}


@pytest.mark.asyncio
async def test_general_chat_embedding_returns_direct_route(monkeypatch):
    classifier = EmbeddingIntentClassifier({"base_url": "https://embedding.test"})
    monkeypatch.setattr(classifier, "_references_ready", AsyncMock(return_value={"general_chat": [1.0, 0.0], "museum_rag": [0.0, 1.0]}))
    monkeypatch.setattr(classifier, "_embed", AsyncMock(return_value=[[1.0, 0.0]]))
    result = await classifier.classify("你好", {"web_search"})
    assert result["route"] == "direct_answer"
    assert "function_call" not in result


@pytest.mark.asyncio
async def test_greeting_skips_embedding_and_tools(monkeypatch):
    classifier = AsyncMock()
    classifier.configured = True
    classifier.classify = AsyncMock(side_effect=AssertionError("greeting must not reach embedding"))
    monkeypatch.setattr(integration, "_embedding_classifier", lambda conn: classifier)
    monkeypatch.setattr(integration, "runtime_for", lambda conn: None)
    conn = SimpleNamespace(device_id="device-a", logger=Mock(), func_handler=None)

    result = json.loads(await integration.classify_embedding_intent(conn, "你好！"))

    assert is_greeting("你好！")
    assert is_greeting("你好，你好。")
    assert result["route"] == "direct_answer"
    assert result["function_call"]["name"] == "continue_chat"
    classifier.classify.assert_not_awaited()


@pytest.mark.asyncio
async def test_embedding_miss_enters_generation_without_tool_selection(chat_conn, monkeypatch):
    from core.handle import intentHandler

    guide = SimpleNamespace(classify_embedding_intent=AsyncMock(return_value=None))
    monkeypatch.setattr(intentHandler, "guide", guide)
    chat_conn.intent_type = "embedding"
    chat_conn.cmd_exit = []
    chat_conn.config = {"enable_wakeup_words_response_cache": False, "wakeup_words": []}

    handled = await intentHandler.handle_user_intent(chat_conn, "现在音量是多少？")

    assert handled is False
    assert chat_conn.ksz_embedding_use_tools is False


def test_route_hint_is_consumed_once(monkeypatch):
    from ksz_guide.integration import filter_context
    monkeypatch.setattr(integration, "runtime_for", lambda conn: SimpleNamespace(
        context=lambda device_id: {"device_mode": "consumer"},
        client=SimpleNamespace(),
    ))
    connection = SimpleNamespace(
        device_id="AA:BB:CC:DD:EE:FF", ksz_route="direct_answer",
        ksz_route_version=1, ksz_route_confidence=0.99, ksz_route_margin=0.2,
        ksz_geographic_location=None, beacon_location=None, prompt="",
    )
    first = filter_context(connection, {})
    second = filter_context(connection, {})
    assert first["ksz_route"] == "direct_answer"
    assert "ksz_route" not in second


@pytest.mark.asyncio
async def test_low_confidence_non_original_question_falls_back_to_yuanbao(monkeypatch):
    classifier = EmbeddingIntentClassifier({"base_url": "https://embedding.test"})
    monkeypatch.setattr(classifier, "_references_ready", AsyncMock(return_value={
        "museum_rag": [0.0, 1.0], "general_chat": [1.0, 0.0],
    }))
    monkeypatch.setattr(classifier, "_embed", AsyncMock(return_value=[[0.7, 0.7]]))
    result = await classifier.classify("帮我查一个没有示例的问题", {"yuanbao_search"})
    assert result["function_call"]["name"] == "yuanbao_search"


@pytest.mark.asyncio
async def test_embedding_tool_does_not_call_web_search(monkeypatch):
    handler = SimpleNamespace(
        has_tool=lambda name: name == "yuanbao_search",
        handle_llm_function_call=AsyncMock(return_value=ActionResponse(Action.REQLLM, result="元宝结果")),
    )
    conn = SimpleNamespace(func_handler=handler)
    result = await integration.execute_embedding_tool(conn, {
        "name": "yuanbao_search", "arguments": '{"query":"测试"}',
    })
    assert result.result == "元宝结果"
    assert [call.args[1]["name"] for call in handler.handle_llm_function_call.call_args_list] == [
        "yuanbao_search"
    ]


@pytest.mark.asyncio
async def test_embedding_tool_can_execute_selected_web_search(monkeypatch):
    handler = SimpleNamespace(
        has_tool=lambda name: name == "web_search",
        handle_llm_function_call=AsyncMock(return_value=ActionResponse(Action.REQLLM, result="网页结果")),
    )
    conn = SimpleNamespace(func_handler=handler)

    result = await integration.execute_embedding_tool(conn, {
        "name": "web_search", "arguments": {"query": "测试"},
    })

    assert result.result == "网页结果"
    assert handler.handle_llm_function_call.call_args.args[1]["name"] == "web_search"


@pytest.mark.asyncio
async def test_embedding_filters_web_search_from_available_tools(monkeypatch):
    classifier = AsyncMock()
    classifier.configured = True
    classifier.classify = AsyncMock(return_value=None)
    monkeypatch.setattr(integration, "_embedding_classifier", lambda conn: classifier)
    monkeypatch.setattr(integration, "runtime_for", lambda conn: None)
    conn = SimpleNamespace(
        device_id="device-a", logger=Mock(),
        func_handler=SimpleNamespace(
            finish_init=True,
            get_functions=lambda: [
                {"function": {"name": "web_search"}},
                {"function": {"name": "yuanbao_search"}},
            ],
        ),
    )
    await integration.classify_embedding_intent(conn, "查一下最新消息")
    assert classifier.classify.call_args.args[1] == {"yuanbao_search"}


@pytest.mark.asyncio
async def test_embedding_keeps_web_search_when_agent_only_enables_web_search(monkeypatch):
    classifier = AsyncMock()
    classifier.configured = True
    classifier.classify = AsyncMock(return_value=None)
    monkeypatch.setattr(integration, "_embedding_classifier", lambda conn: classifier)
    monkeypatch.setattr(integration, "runtime_for", lambda conn: None)
    conn = SimpleNamespace(
        device_id="device-a", logger=Mock(),
        func_handler=SimpleNamespace(
            finish_init=True,
            get_functions=lambda: [{"function": {"name": "web_search"}}],
        ),
    )

    await integration.classify_embedding_intent(conn, "查一下最新消息")

    assert classifier.classify.call_args.args[1] == {"web_search"}
    assert classifier.classify.call_args.args[3] == "web_search"


@pytest.mark.asyncio
async def test_edition_clarification_speaks_without_reporting_a_search(chat_conn, monkeypatch):
    from core.handle import intentHandler

    send_stt = AsyncMock()
    report_tool = Mock()
    speak = Mock()
    monkeypatch.setattr(intentHandler, "send_stt_message", send_stt)
    monkeypatch.setattr(intentHandler, "enqueue_tool_report", report_tool)
    monkeypatch.setattr(intentHandler, "speak_txt", speak)
    question = "下一届在哪里举办？"
    clarification = "您指的是哪项活动？"

    handled = await intentHandler.process_intent_result(
        chat_conn, json.dumps({"search_clarification": clarification}), question,
    )

    assert handled is True
    send_stt.assert_awaited_once_with(chat_conn, question)
    speak.assert_called_once_with(chat_conn, clarification)
    report_tool.assert_not_called()
    assert chat_conn.dialogue.dialogue[-1].content == question

@pytest.mark.asyncio
async def test_device_manual_and_photo_use_individual_embedding_examples(monkeypatch):
    classifier = EmbeddingIntentClassifier({"base_url": "https://embedding.test"})
    classifier.examples = {
        "device_manual": ["触点", "租借"],
        "take_photo": ["拍照", "拍摄展品"],
        "web_search": ["新闻"],
    }
    vectors = {
        "触点": [1.0, 0.0, 0.0],
        "租借": [0.0, 1.0, 0.0],
        "拍照": [0.0, 0.0, 1.0],
        "拍摄展品": [0.0, 0.6, 0.8],
        "新闻": [0.0, -1.0, 0.0],
        "金属接点有什么用": [1.0, 0.0, 0.0],
        "我想留个影": [0.0, 0.0, 1.0],
    }

    async def embed(texts):
        return [vectors[text] for text in texts]

    monkeypatch.setattr(classifier, "_embed", embed)
    tools = {"web_search", "self_camera_take_photo"}
    manual = await classifier.classify("金属接点有什么用", tools)
    assert manual["route"] == "direct_answer"
    assert "function_call" not in manual
    photo = await classifier.classify("我想留个影", tools)
    assert photo["function_call"]["name"] == "self_camera_take_photo"


@pytest.mark.asyncio
@pytest.mark.parametrize(("question", "expected"), [
    ("看看馆里的青铜器", "museum_rag"),
    ("有宋代书画吗", "museum_rag"),
    ("看看古钱币", "museum_rag"),
    ("这个博物馆里面有什么藏品", "exhibit_catalog"),
])
async def test_collection_kinds_match_individual_examples_like_the_manual(monkeypatch, question, expected):
    classifier = EmbeddingIntentClassifier({"base_url": "https://embedding.test"})
    classifier.examples = {
        "museum_rag": ["青铜器", "书画", "唐代", "宋代", "钱币"],
        "exhibit_catalog": ["有什么藏品"],
        "web_search": ["新闻"],
        "device_manual": ["触点"],
    }
    vectors = {
        "青铜器": [1.0, 0.0, 0.0, 0.0],
        "书画": [0.0, 1.0, 0.0, 0.0],
        "唐代": [0.0, 0.0, 1.0, 0.0],
        "宋代": [0.0, 0.0, 0.0, 1.0],
        "钱币": [0.0, 0.0, 0.0, -1.0],
        "有什么藏品": [0.6, 0.8, 0.0, 0.0],
        "新闻": [-1.0, 0.0, 0.0, 0.0],
        "触点": [0.0, -1.0, 0.0, 0.0],
        "看看馆里的青铜器": [1.0, 0.0, 0.0, 0.0],
        "有宋代书画吗": [0.0, 0.0, 0.0, 1.0],
        "看看古钱币": [0.0, 0.0, 0.0, -1.0],
        "这个博物馆里面有什么藏品": [0.6, 0.8, 0.0, 0.0],
    }
    monkeypatch.setattr(classifier, "_embed", AsyncMock(side_effect=lambda texts: [vectors[text] for text in texts]))
    result = await classifier.classify(question, {"web_search"})
    assert result["route"] == expected
    assert "function_call" not in result

@pytest.mark.asyncio
async def test_search_and_rag_run_concurrently_and_attach_ticket(monkeypatch):
    search_started = asyncio.Event()
    rag_started = asyncio.Event()

    async def search(conn, call):
        search_started.set()
        await rag_started.wait()
        return ActionResponse(Action.REQLLM, result="搜索事实")

    async def rag(conn, question):
        rag_started.set()
        await search_started.wait()
        assert question == "设备功能"
        return {"ticket": "prepared-turn", "has_rag": True}

    monkeypatch.setattr(integration, "prepare_rag", rag)
    conn = SimpleNamespace(func_handler=SimpleNamespace(
        has_tool=lambda name: True, handle_llm_function_call=search,
    ))
    result = await asyncio.wait_for(integration.execute_embedding_tool(
        conn, {"name": "web_search", "arguments": {"query": "设备功能"}}, "设备功能",
    ), timeout=1)
    assert result.result == "搜索事实"
    assert result.ksz_rag_ticket == "prepared-turn"


@pytest.mark.asyncio
@pytest.mark.parametrize("action", [Action.ERROR, Action.RESPONSE, Action.NOTFOUND])
async def test_search_failure_keeps_available_rag(monkeypatch, action):
    async def search(conn, call):
        return ActionResponse(action, response="搜索失败")

    monkeypatch.setattr(integration, "prepare_rag", AsyncMock(return_value={
        "ticket": "prepared-turn", "has_rag": True,
    }))
    conn = SimpleNamespace(func_handler=SimpleNamespace(
        has_tool=lambda name: True, handle_llm_function_call=search,
    ))
    result = await integration.execute_embedding_tool(
        conn, {"name": "web_search", "arguments": {"query": "设备功能"}}, "设备功能",
    )
    assert result.action == Action.REQLLM
    assert json.loads(result.result)["status"] == "error"
    assert result.ksz_rag_ticket == "prepared-turn"


@pytest.mark.asyncio
@pytest.mark.parametrize(("question", "expected"), [
    ("你有哪些主要功能呢", "device_services"),
    ("你有天气功能吗", "device_services"),
    ("你能播放音乐吗", "device_services"),
    ("查看一下天气", "get_weather"),
    ("播放音乐", "play_music"),
])
async def test_service_questions_do_not_execute_tools(monkeypatch, question, expected):
    classifier = EmbeddingIntentClassifier({"base_url": "https://embedding.test"})
    classifier.examples = {
        "device_services": ["你有哪些主要功能呢", "你有天气功能吗", "你能播放音乐吗"],
        "weather": ["查看一下天气"],
        "play_music": ["播放音乐"],
    }
    vectors = {
        example: vector
        for examples, vector in zip(classifier.examples.values(), ([1, 0, 0], [0, 1, 0], [0, 0, 1]))
        for example in examples
    }
    monkeypatch.setattr(classifier, "_embed", AsyncMock(side_effect=lambda texts: [vectors[text] for text in texts]))
    result = await classifier.classify(question, {"get_weather", "play_music", "web_search"})
    assert (result.get("route") or result["function_call"]["name"]) == expected
