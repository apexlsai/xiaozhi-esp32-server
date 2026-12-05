import asyncio
import base64
import json
import os
import re
import uuid
import wave
from io import BytesIO
from urllib.parse import urlencode

import websockets

from config.logger import setup_logging
from core.providers.tts.base import TTSProviderBase
from core.providers.tts.dto.dto import InterfaceType, SentenceType
from core.utils.alibl_endpoint import build_ws_connect_options
from core.utils.opus_encoder_utils import OpusEncoderUtils
from core.utils.tts import MarkdownCleaner
from core.utils.util import pcm_to_data_stream

TAG = __name__
logger = setup_logging()

_REGION_HOSTS = {
    "cn-beijing": "dashscope.aliyuncs.com",
    "ap-southeast-1": "dashscope-intl.aliyuncs.com",
}
_SAMPLE_RATES = (8000, 16000, 24000, 48000)


class TTSProvider(TTSProviderBase):
    TTS_PARAM_CONFIG = (
        ("ttsVolume", "volume", 0, 100, 50, int),
        ("ttsRate", "speech_rate", 0.5, 2.0, 1.0, None),
        ("ttsPitch", "pitch_rate", 0.5, 2.0, 1.0, None),
    )

    def __init__(self, config, delete_audio_file):
        super().__init__(config, delete_audio_file)
        self.interface_type = InterfaceType.SINGLE_STREAM
        api_key = (config.get("api_key") or "").strip()
        if not api_key:
            raise ValueError("Qwen3-TTS 需要配置百炼 API Key")
        region = (config.get("region") or "cn-beijing").strip()
        host = _REGION_HOSTS.get(region)
        if host is None:
            raise ValueError("Qwen3-TTS 地域须为 cn-beijing 或 ap-southeast-1")
        self.model = (config.get("model") or "qwen3-tts-flash-realtime").strip()
        if not self.model.startswith("qwen3-tts-") or "-realtime" not in self.model:
            raise ValueError("Qwen3-TTS 需要使用 qwen3-tts 系列实时模型")
        self.voice = (config.get("private_voice") or "").strip()
        self.headers = {"Authorization": f"Bearer {api_key}"}
        workspace_id = (config.get("workspace_id") or "").strip()
        if workspace_id:
            if not re.fullmatch(r"[a-zA-Z0-9](?:[a-zA-Z0-9-]{0,61}[a-zA-Z0-9])?", workspace_id):
                raise ValueError("Qwen3-TTS 业务空间 ID 格式无效")
            host = f"{workspace_id}.{region}.maas.aliyuncs.com"
            self.headers["X-DashScope-WorkSpace"] = workspace_id
        self.ws_url = f"wss://{host}/api-ws/v1/realtime?{urlencode({'model': self.model})}"
        for _, name, minimum, maximum, default, convert in self.TTS_PARAM_CONFIG:
            try:
                value = float(config.get(name, default))
            except (TypeError, ValueError, OverflowError):
                value = default
            if not minimum <= value <= maximum:
                value = default
            setattr(self, name, convert(value) if convert else value)
        self._apply_percentage_params(config)

    def _sample_rate(self):
        rate = getattr(self.conn, "sample_rate", 24000)
        return rate if rate in _SAMPLE_RATES else 24000

    def _prepare_text(self, text):
        text = MarkdownCleaner.clean_markdown(text).strip()
        if self._correct_words_pattern:
            text = self._correct_words_pattern.sub(
                lambda match: self.correct_words[match.group(0)], text
            )
        return text

    async def _send(self, ws, event_type, **payload):
        event = {"event_id": uuid.uuid4().hex, "type": event_type, **payload}
        await asyncio.wait_for(ws.send(json.dumps(event)), self.tts_timeout)

    async def _receive(self, ws):
        event = json.loads(await asyncio.wait_for(ws.recv(), self.tts_timeout))
        if event["type"] == "error":
            error = event.get("error", {})
            raise RuntimeError(f"{error.get('code', 'unknown')} - {error.get('message', '')}")
        if event["type"] == "session.finished":
            raise RuntimeError("Qwen3-TTS 会话提前结束")
        return event

    async def _configure_session(self, ws, sample_rate):
        await self._send(
            ws,
            "session.update",
            session={
                "voice": self.voice,
                "mode": "commit",
                "response_format": "pcm",
                "sample_rate": sample_rate,
                "volume": self.volume,
                "speech_rate": self.speech_rate,
                "pitch_rate": self.pitch_rate,
            },
        )
        while True:
            event = await self._receive(ws)
            if event["type"] == "session.updated":
                session = event["session"]
                if session.get("voice") != self.voice:
                    raise RuntimeError("Qwen3-TTS 未采用选定音色，请核对模型与音色代码")
                if session.get("sample_rate") != sample_rate or session.get("response_format") != "pcm":
                    raise RuntimeError("Qwen3-TTS 返回的采样率或格式与请求不一致")
                return

    async def _synthesize(self, text, sample_rate, on_pcm):
        if not self.voice:
            raise ValueError("请在音色管理添加 Qwen3-TTS 音色，并在智能体角色配置中选择")
        async with websockets.connect(
            self.ws_url,
            additional_headers=self.headers,
            close_timeout=1,
            **build_ws_connect_options(self.tts_timeout),
        ) as ws:
            await asyncio.wait_for(self._configure_session(ws, sample_rate), self.tts_timeout)
            await self._send(ws, "input_text_buffer.append", text=text)
            await self._send(ws, "input_text_buffer.commit")

            has_audio = False
            while True:
                event = await self._receive(ws)
                if event["type"] == "response.audio.delta":
                    pcm = base64.b64decode(event["delta"], validate=True)
                    if len(pcm) % 2:
                        raise ValueError("Qwen3-TTS 返回了不完整的 PCM 样本")
                    if pcm:
                        on_pcm(pcm)
                        has_audio = True
                elif event["type"] == "response.done":
                    status = event["response"]["status"]
                    if status != "completed" or not has_audio:
                        raise RuntimeError(f"Qwen3-TTS 未返回完整音频（{status}）")
                    break
            await self._send(ws, "session.finish")

    def to_tts_stream(self, text, opus_handler=None, emotion_context=None):
        spoken_text = self._prepare_text(text)
        sentence_id = self.current_sentence_id

        def is_current():
            return (
                sentence_id == self.conn.sentence_id
                and not self.conn.client_abort
                and not self.conn.stop_event.is_set()
            )

        if not spoken_text or not is_current():
            return

        first_frame = True

        def send_subtitle():
            self.tts_audio_queue.put(
                (SentenceType.FIRST, None, text, sentence_id, emotion_context)
            )

        sample_rate = self._sample_rate()
        encoder = OpusEncoderUtils(sample_rate, channels=1, frame_size_ms=60)

        def send_frame(frame):
            nonlocal first_frame
            if not is_current():
                return
            if first_frame:
                send_subtitle()
                first_frame = False
            (opus_handler or self.handle_opus)(frame)

        async def play():
            synthesis = asyncio.create_task(
                self._synthesize(
                    spoken_text, sample_rate,
                    lambda pcm: encoder.encode_pcm_to_opus_stream(pcm, False, send_frame),
                )
            )
            try:
                while is_current():
                    done, _ = await asyncio.wait((synthesis,), timeout=0.1)
                    if done:
                        synthesis.result()
                        encoder.encode_pcm_to_opus_stream(b"", True, send_frame)
                        return
            finally:
                synthesis.cancel()
                await asyncio.gather(synthesis, return_exceptions=True)

        try:
            asyncio.run(play())
        except Exception as exc:
            logger.bind(tag=TAG).warning(f"Qwen3-TTS 合成失败: {exc}")
            if first_frame and is_current():
                send_subtitle()
        finally:
            encoder.close()

    async def _collect_pcm(self, text, sample_rate):
        spoken_text = self._prepare_text(text)
        pcm = bytearray()
        if spoken_text:
            await self._synthesize(spoken_text, sample_rate, pcm.extend)
        return pcm

    def to_tts(self, text):
        sample_rate = self._sample_rate()
        try:
            pcm = asyncio.run(self._collect_pcm(text, sample_rate))
            frames = []
            pcm_to_data_stream(pcm, callback=frames.append, sample_rate=sample_rate)
            return frames
        except Exception as exc:
            logger.bind(tag=TAG).warning(f"Qwen3-TTS 合成失败: {exc}")
            return []

    async def text_to_speak(self, text, output_file):
        sample_rate = self._sample_rate()
        pcm = await self._collect_pcm(text, sample_rate)
        if not pcm:
            return None
        target = os.fspath(output_file) if output_file else BytesIO()
        with wave.open(target, "wb") as audio:
            audio.setparams((1, 2, sample_rate, 0, "NONE", "not compressed"))
            audio.writeframes(pcm)
        return None if output_file else target.getvalue()
