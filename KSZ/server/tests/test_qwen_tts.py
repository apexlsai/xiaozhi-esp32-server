import asyncio
import base64
import json
import queue
import threading
import wave
from types import SimpleNamespace

import pytest

from core.providers.tts import qwen_tts
from core.providers.tts.dto.dto import ContentType, SentenceType, TTSMessageDTO
from core.utils.tts import create_instance


class QwenSocket:
    def __init__(self, on_audio=None, session_overrides=None):
        self.events = asyncio.Queue()
        self.sent = []
        self.closed = False
        self.on_audio = on_audio
        self.session_overrides = session_overrides or {}

    async def __aenter__(self):
        self.events.put_nowait({"type": "session.created"})
        return self

    async def __aexit__(self, *_):
        self.closed = True

    async def send(self, raw):
        event = json.loads(raw)
        self.sent.append(event)
        if event["type"] == "session.update":
            session = dict(event["session"], **self.session_overrides)
            self.events.put_nowait({"type": "session.updated", "session": session})
        elif event["type"] == "input_text_buffer.commit":
            rate = self.sent[0]["session"]["sample_rate"]
            pcm = b"\x10\x00" * (rate * 90 // 1000)
            self.events.put_nowait({
                "type": "response.audio.delta", "delta": base64.b64encode(pcm).decode(),
            })
            self.events.put_nowait({"type": "response.done", "response": {"status": "completed"}})

    async def recv(self):
        event = await self.events.get()
        if self.on_audio and event["type"] == "response.audio.delta":
            self.on_audio()
            await asyncio.Future()
        return json.dumps(event)


@pytest.mark.parametrize(("region", "workspace_id", "host"), [
    ("cn-beijing", "", "dashscope.aliyuncs.com"),
    ("ap-southeast-1", "test-space", "test-space.ap-southeast-1.maas.aliyuncs.com"),
])
def test_selected_voice_streams_through_device_tts_queue(monkeypatch, region, workspace_id, host):
    socket = QwenSocket()
    voice_id = "test-selected-voice"

    def connect(url, **options):
        assert url == f"wss://{host}/api-ws/v1/realtime?model=qwen3-tts-flash-realtime"
        assert options["additional_headers"]["Authorization"] == "Bearer test-key"
        assert options["additional_headers"].get("X-DashScope-WorkSpace", "") == workspace_id
        return socket

    monkeypatch.setattr(qwen_tts.websockets, "connect", connect)
    provider = create_instance("qwen_tts", {
        "api_key": "test-key", "private_voice": voice_id, "region": region, "workspace_id": workspace_id,
    }, True)
    provider.conn = SimpleNamespace(
        sentence_id="turn", sample_rate=16000, stop_event=threading.Event(), client_abort=False,
    )

    class DrainQueue(queue.Queue):
        def get(self, *args, **kwargs):
            try:
                return super().get(block=False)
            except queue.Empty:
                provider.conn.stop_event.set()
                raise

    provider.tts_text_queue = DrainQueue()
    for kind, content, text in (
        (SentenceType.FIRST, ContentType.ACTION, None),
        (SentenceType.MIDDLE, ContentType.TEXT, "你好世界。"),
        (SentenceType.LAST, ContentType.ACTION, None),
    ):
        provider.tts_text_queue.put(TTSMessageDTO("turn", kind, content, text))

    provider.tts_text_priority_thread()
    assert [event["type"] for event in socket.sent] == [
        "session.update", "input_text_buffer.append", "input_text_buffer.commit", "session.finish",
    ]
    assert socket.sent[0]["session"]["voice"] == voice_id
    assert socket.sent[0]["session"]["sample_rate"] == 16000
    assert socket.closed
    packets = list(provider.tts_audio_queue.queue)
    assert [item[0] for item in packets] == [
        SentenceType.FIRST, SentenceType.MIDDLE, SentenceType.MIDDLE, SentenceType.LAST,
    ]
    assert packets[0][2] == socket.sent[1]["text"] == "你好世界"
    assert all(item[3] == "turn" for item in packets)


@pytest.mark.parametrize(("settings", "expected"), [
    ({}, (50, 1.0, 1.0)),
    ({"volume": "0", "speech_rate": "1.25", "pitch_rate": "0.8"}, (0, 1.25, 0.8)),
    ({"volume": 65, "speech_rate": 0.9, "pitch_rate": 1.25}, (65, 0.9, 1.25)),
    ({"volume": "101", "speech_rate": "nan", "pitch_rate": ""}, (50, 1.0, 1.0)),
    ({
        "volume": 85, "speech_rate": 1.5, "pitch_rate": 1.3,
        "ttsVolume": 0, "ttsRate": -40, "ttsPitch": 100,
    }, (50, 0.8, 2.0)),
])
def test_session_applies_model_audio_params_and_role_overrides(monkeypatch, settings, expected):
    socket = QwenSocket()
    monkeypatch.setattr(qwen_tts.websockets, "connect", lambda *_args, **_kwargs: socket)
    provider = qwen_tts.TTSProvider({"api_key": "test-key", "private_voice": "Maia", **settings}, True)

    assert asyncio.run(provider.text_to_speak("你好世界。", None))
    session = socket.sent[0]["session"]
    assert (session["volume"], session["speech_rate"], session["pitch_rate"]) == expected
    assert isinstance(session["volume"], int)


def test_abort_closes_stream_and_file_generation_still_works(monkeypatch, tmp_path):
    provider = qwen_tts.TTSProvider({"api_key": "test-key", "private_voice": "test-selected-voice"}, True)
    provider.conn = SimpleNamespace(
        sentence_id="turn", sample_rate=24000, stop_event=threading.Event(), client_abort=False,
    )
    provider.current_sentence_id = "turn"
    interrupted = QwenSocket(lambda: setattr(provider.conn, "client_abort", True))
    output = QwenSocket()
    sockets = iter((interrupted, output))
    monkeypatch.setattr(qwen_tts.websockets, "connect", lambda *_args, **_kwargs: next(sockets))

    provider.to_tts_stream("你好。")
    assert interrupted.closed
    assert provider.tts_audio_queue.empty()

    provider.conn.client_abort = False
    filename = tmp_path / "sample.wav"
    asyncio.run(provider.text_to_speak("你好世界。", filename))
    with wave.open(str(filename), "rb") as audio:
        assert audio.getframerate() == 24000
        assert audio.getnframes() == 2160
    assert output.closed


def test_missing_selected_voice_stops_before_connecting(monkeypatch):
    provider = qwen_tts.TTSProvider({"api_key": "test-key", "voice": "test-model-voice"}, True)
    monkeypatch.setattr(qwen_tts.websockets, "connect", lambda *_args, **_kwargs: pytest.fail("unexpected connection"))

    with pytest.raises(ValueError, match="音色管理"):
        asyncio.run(provider.text_to_speak("你好世界。", None))


def test_rejected_voice_still_displays_reply(monkeypatch):
    socket = QwenSocket(session_overrides={"voice": "different-fixture"})
    monkeypatch.setattr(qwen_tts.websockets, "connect", lambda *_args, **_kwargs: socket)
    provider = qwen_tts.TTSProvider({"api_key": "test-key", "private_voice": "fixture-selected"}, True)
    provider.conn = SimpleNamespace(
        sentence_id="turn", sample_rate=24000, stop_event=threading.Event(), client_abort=False,
    )
    provider.current_sentence_id = "turn"

    provider.to_tts_stream("回复文字。")

    assert [event["type"] for event in socket.sent] == ["session.update"]
    assert socket.closed
    assert list(provider.tts_audio_queue.queue) == [(SentenceType.FIRST, None, "回复文字。", "turn", None)]
