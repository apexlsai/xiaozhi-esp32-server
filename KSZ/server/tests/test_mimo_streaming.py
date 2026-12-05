import asyncio
import base64
import json
import threading
from types import SimpleNamespace

import httpx
import pytest

from core.providers.tts import mimo
from core.providers.tts.dto.dto import SentenceType
from core.utils.tts_emotion import build_emotion_context


def provider_for(**config):
    provider = mimo.TTSProvider({"api_key": "fixture-key", **config}, True)
    provider.conn = SimpleNamespace(
        sentence_id="turn", sample_rate=16000, audio_format="opus",
        client_abort=False, stop_event=threading.Event(),
    )
    provider.current_sentence_id = "turn"
    return provider


def audio_event(pcm):
    encoded = base64.b64encode(pcm).decode()
    event = {"choices": [{"delta": {"audio": {"data": encoded}}}]}
    return f"data: {json.dumps(event)}\r\n\r\n".encode()


def mock_stream(monkeypatch, events, payloads):
    class AudioStream(httpx.AsyncByteStream):
        closed = False

        def __aiter__(self):
            return events()

        async def aclose(self):
            self.closed = True

    stream = AudioStream()

    def handler(request):
        assert request.headers["api-key"] == "fixture-key"
        assert request.headers["accept"] == "text/event-stream"
        payloads.append(json.loads(request.content))
        return httpx.Response(200, headers={"Content-Type": "text/event-stream"}, stream=stream)

    client = httpx.AsyncClient
    monkeypatch.setattr(mimo.httpx, "AsyncClient", lambda **kw: client(transport=httpx.MockTransport(handler), **kw))
    return stream


@pytest.mark.parametrize("audio_format, frame_length", [("opus", None), ("pcm", 1920)])
def test_first_audio_frame_is_sent_before_stream_finishes(monkeypatch, audio_format, frame_length):
    provider = provider_for(
        voice="mimo_default", private_voice="Chloe", voice_description="Warm voice.",
        style="Model default.", emotion_style_enabled=True, emotion_styles={"joy": "Brightly."},
        correct_words=["展品|藏品"],
    )
    provider.conn.audio_format = audio_format
    emotion = build_emotion_context("😆")
    packets = []
    payloads = []

    async def events():
        yield b": keep-alive\r\n\r\ndata: {\"choices\": []}\r\n\r\n"
        line = audio_event(b"\x05\x00" * 1440 + b"\x06")
        yield line[:3]
        yield line[3:]
        assert packets, "设备首帧应在下一批上游音频之前入队"
        assert provider.tts_audio_queue.get_nowait() == (
            SentenceType.FIRST, None, "欢迎参观展品", "turn", emotion,
        )
        if frame_length:
            assert len(packets[0]) == frame_length
        yield audio_event(b"\x00" + b"\x07\x00" * 719)
        yield b'data: [DONE]\n\n'

    stream = mock_stream(monkeypatch, events, payloads)
    provider.to_tts_stream("欢迎参观展品", opus_handler=packets.append, emotion_context=emotion)
    assert len(packets) == 2
    assert stream.closed
    assert payloads == [{
        "model": mimo.PRESET_MODEL,
        "messages": [
            {"role": "user", "content": "Warm voice. 当前片段的表达方式：Brightly."},
            {"role": "assistant", "content": "欢迎参观藏品"},
        ],
        "audio": {"format": "pcm16", "voice": "Chloe"},
        "stream": True,
    }]


def test_blank_voice_code_uses_description_as_voice_design(monkeypatch):
    provider = provider_for(voice="mimo_default", private_voice="", voice_description="年轻女声，明亮自然")
    another_voice = provider_for(private_voice="", voice_description="低沉男声")
    payloads = []

    async def events():
        yield audio_event(b"\x01\x00" * 480)
        yield b'data: {"choices":[{"delta":{},"finish_reason":"stop"}]}\n\n'

    stream = mock_stream(monkeypatch, events, payloads)
    provider.to_tts_stream("您好")
    assert provider.tts_audio_queue.qsize() == 2
    assert stream.closed
    assert provider.wakeup_voice != another_voice.wakeup_voice
    assert payloads[0]["model"] == mimo.VOICE_DESIGN_MODEL
    assert payloads[0]["audio"] == {"format": "pcm16"}
    assert payloads[0]["messages"] == [
        {"role": "user", "content": "年轻女声，明亮自然"},
        {"role": "assistant", "content": "您好"},
    ]


@pytest.mark.parametrize("change_turn", [False, True])
def test_cancels_a_stalled_stream_on_interrupt(monkeypatch, change_turn):
    provider = provider_for()

    async def events():
        yield audio_event(b"\x01\x00" * 1440)
        if change_turn:
            provider.conn.sentence_id = "replacement"
        else:
            provider.conn.client_abort = True
        await asyncio.Future()

    stream = mock_stream(monkeypatch, events, [])
    provider.to_tts_stream("您好")
    assert stream.closed
    assert [entry[0] for entry in provider.tts_audio_queue.queue] == [SentenceType.FIRST, SentenceType.MIDDLE]


def test_nonstream_file_download_preserves_requested_format(monkeypatch, tmp_path):
    provider = provider_for()
    payloads = []

    def handler(request):
        payloads.append(json.loads(request.content))
        return httpx.Response(200, json={"choices": [{"message": {"audio": {"data": "YWJj"}}}]})

    client = httpx.AsyncClient
    monkeypatch.setattr(mimo.httpx, "AsyncClient", lambda **kw: client(transport=httpx.MockTransport(handler), **kw))
    filename = tmp_path / "voice.wav"
    asyncio.run(provider.text_to_speak("您好", filename))
    assert filename.read_bytes() == b"abc"
    assert payloads[0]["audio"] == {"format": "wav", "voice": "mimo_default"}
    assert payloads[0]["stream"] is False


@pytest.mark.parametrize(
    "config, expected",
    [
        ({}, 1000),
        ({"volume": 0}, 0),
        ({"volume": "75"}, 1500),
        ({"volume": 100}, 2000),
        ({"volume": ""}, 1000),
        ({"volume": "NaN"}, 1000),
        ({"volume": 150}, 1000),
        ({"volume": 75, "ttsVolume": -100}, 0),
        ({"volume": 75, "ttsVolume": 0}, 1000),
        ({"volume": 75, "ttsVolume": 100}, 2000),
    ],
)
def test_volume_adjustment_is_applied_to_streaming_pcm(config, expected):
    provider = provider_for(**config)
    provider.conn.sample_rate = 24000
    provider.conn.audio_format = "pcm"

    async def stream_pcm(text, emotion_context, on_pcm):
        on_pcm((1000).to_bytes(2, "little", signed=True) * 1440)

    provider._stream_pcm = stream_pcm
    packets = []
    provider.to_tts_stream("您好", opus_handler=packets.append)

    assert len(packets) == 1
    assert int.from_bytes(packets[0][:2], "little", signed=True) == expected
