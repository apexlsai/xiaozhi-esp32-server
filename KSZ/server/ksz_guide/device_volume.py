import asyncio
import json
import re
import unicodedata

from plugins_func.register import Action, ActionResponse

from .prompt import response_language


DEVICE_VOLUME_TOOL = "device_volume"
DEVICE_RETRY_TOOL = "device_retry"
GET_STATUS = "self_get_device_status"
SET_VOLUME = "self_audio_speaker_set_volume"

_VOLUME = r"(?:音量|声音)"
_VOLUME_EXCLUDED = re.compile(r"搜索|联网|上网|教程|什么意思|怎么读|定义|介绍方法")
_VOLUME_NEGATED = re.compile(r"不要|别|不必|不用|禁止")
_OTHER_DEVICE = re.compile(r"亮度|屏幕|画面|显示|灯光|拍照|照片|相机")
_DEVICE_CONTROL = re.compile(r"音量|声音|声量|亮度|屏幕|相机|拍照|设备")
_DEVICE_CONTROL_ACTION = re.compile(r"调|设置|控制|提高|降低|增大|减小|打开|关闭|开启|关掉|切换|拍")
_DEVICE_CONTROL_EXCLUDED = re.compile(r"搜索|联网|上网|教程|什么意思|定义|介绍")
_DEVICE = r"(?:(?:这台|这个)?设备的?|本机的?|你的)?"
_NOW = r"(?:现在的?|当前的?|目前的?)?"
_TARGET = rf"{_NOW}{_DEVICE}{_NOW}{_VOLUME}"
_DIGITS = "零一二三四五六七八九"
_NUMBER = (
    r"(?:[+-]?[0-9]{1,3}|[零〇一二两三四五六七八九]"
    r"|[一二两三四五六七八九]?十[一二三四五六七八九]?|一百)"
)
_AMOUNT = rf"(?:百分之)?(?P<amount>{_NUMBER})%?"
_POLITE = re.compile(
    r"^(?:(?:小智|你好|您好),?)*(?:请问|你?(?:能不能|可以|能)|麻烦|请)?(?:帮我)?(?:再)?"
)
_QUESTION = r"是?(?:多少|多大|几格)(?:了|呢)?"
_QUERY = re.compile(
    rf"{_TARGET}{_QUESTION}|(?:查看|查询|查一下|报一下|告诉我){_TARGET}(?:{_QUESTION})?"
)
_SETTING = (
    rf"(?:(?:把|将)?{_TARGET}(?:调|设置?|定|改)?|(?:设置|调节|调|改){_TARGET})"
    r"(?:到|至|为|成)?"
)
_SET = re.compile(rf"{_SETTING}{_AMOUNT}(?:格|档)?")
_LIMITS = {"最大": 100, "最高": 100, "最小": 0, "最低": 0, "静音": 0}
_SET_LIMIT = re.compile(
    rf"(?:{_SETTING}|调(?:到|至|成))(?P<limit>{'|'.join(_LIMITS)})(?:{_VOLUME})?"
    rf"(?:,?调(?:到|至|成){_AMOUNT})?"
)
_UP = ("调大", "调高", "提高", "增大", "加大", "增加", "放大", "开大")
_DOWN = ("调小", "调低", "降低", "减小", "减少", "放小", "关小")
_DIRECTION = rf"(?P<direction>{'|'.join(_UP + _DOWN)})"
_LITTLE = r"一?(?:点儿?|些|下)"
_DELTA = rf"(?:{_LITTLE}|{_AMOUNT}(?:点|格|档)?)?"
_ADJUST = (
    re.compile(rf"(?:把|将)?{_TARGET}{_DIRECTION}{_DELTA}"),
    re.compile(rf"{_DIRECTION}{_TARGET}{_DELTA}"),
    re.compile(rf"{_DIRECTION}{_DELTA}{_TARGET}"),
)
_LOUDNESS = re.compile(rf"(?:(?:{_TARGET}|调)(?P<direction>大|小)|(?P<voice>大|小)声){_LITTLE}(?:吗)?")

_REPLIES = {
    "zh-CN": (
        "当前音量是百分之{volume}。", "音量已调到百分之{volume}。",
        "音量范围是 0 到 100。", "暂时无法确认设备音量，请再试一次。",
    ),
    "en": (
        "The volume is {volume} percent.", "Volume set to {volume} percent.",
        "Volume must be between 0 and 100.", "I couldn't confirm the device volume. Please try again.",
    ),
    "ja": (
        "現在の音量は{volume}パーセントです。", "音量を{volume}パーセントに設定しました。",
        "音量は0から100の間で指定してください。", "音量を確認できませんでした。もう一度お試しください。",
    ),
    "ko": (
        "현재 볼륨은 {volume}퍼센트입니다.", "볼륨을 {volume}퍼센트로 설정했습니다.",
        "볼륨은 0부터 100까지 설정할 수 있습니다.", "볼륨을 확인할 수 없습니다. 다시 시도해 주세요.",
    ),
}


def _number(value):
    try:
        return int(value)
    except ValueError:
        value = value.replace("〇", "零").replace("两", "二")
    if value == "一百":
        return 100
    tens, separator, ones = value.partition("十")
    if not separator:
        return _DIGITS.index(tens)
    return _DIGITS.index(tens or "一") * 10 + _DIGITS.index(ones or "零")


def volume_command(text):
    command = re.sub(r"\s+", "", unicodedata.normalize("NFKC", text))
    command = re.sub(r"[，、；;]+", ",", command)
    command = command.strip("，,。.!！？?~～、")
    if _VOLUME_NEGATED.search(command):
        return None
    command = _POLITE.sub("", command).removesuffix("吧")
    if _QUERY.fullmatch(command):
        return {}
    if match := _SET.fullmatch(command):
        return {"volume": _number(match["amount"])}
    if match := _SET_LIMIT.fullmatch(command):
        volume = _number(match["amount"]) if match["amount"] else _LIMITS[match["limit"]]
        return {"volume": volume}
    if match := _LOUDNESS.fullmatch(command):
        return {"delta": 10 if (match["direction"] or match["voice"]) == "大" else -10}
    for pattern in _ADJUST:
        if match := pattern.fullmatch(command):
            step = abs(_number(match["amount"])) if match["amount"] else 10
            return {"delta": step if match["direction"] in _UP else -step}
    if match := re.fullmatch(rf"(?:调|调整|设置|设)(?:到|至|成|为)?{_AMOUNT}", command):
        return {"volume": _number(match["amount"])}
    if re.fullmatch(r"(?:调|调整|设置|设)(?:到|至|成|为)?(?:最大|最高)", command):
        return {"volume": 100}
    if re.fullmatch(r"(?:调|调整|设置|设)(?:到|至|成|为)?(?:最小|最低|静音)", command):
        return {"volume": 0}
    if re.search(r"(?:声音|音量)(?:(?:有点|有些|太|过|偏)(?:小|低)|(?:小|低)(?:了|一点|一些|点)|小声)", command):
        return {"delta": 10}
    if re.search(r"(?:声音|音量)(?:(?:有点|有些|太|过|偏)(?:大|高)|(?:大|高)(?:了|一点|一些|点)|大声)", command):
        return {"delta": -10}
    return None


def device_volume_hint(text):
    command = re.sub(r"\s+", "", unicodedata.normalize("NFKC", text or ""))
    if _VOLUME_NEGATED.search(command) or _VOLUME_EXCLUDED.search(command):
        return False
    if _OTHER_DEVICE.search(command) and not re.search(r"音量|声音", command):
        return False
    if re.search(r"音量|声音|静音", command):
        return True
    return bool(re.fullmatch(
        r"(?:请|帮我|把)?(?:调|设置|设)(?:到|至|成|为)?"
        r"(?:最大|最高|最小|最低|静音|[0-9]{1,3}%?|[零〇一二两三四五六七八九十百]+%?)",
        command,
    ) or re.fullmatch(r"(?:调大|调高|调小|调低)(?:一点|一些|一下)?", command))


def infer_volume_command(text):
    command = volume_command(text)
    if command is not None:
        return command
    normalized = re.sub(r"\s+", "", unicodedata.normalize("NFKC", text or ""))
    normalized = re.sub(r"[，、；;]+", ",", normalized).strip("，,。.!！？?~～、")
    if _VOLUME_NEGATED.search(normalized):
        return None
    if _OTHER_DEVICE.search(normalized) and not re.search(r"音量|声音", normalized):
        return None
    if re.search(r"(?:音量|声音).*(?:多少|多大|几格|当前|现在)", normalized):
        return {}
    if re.search(r"(?:调大|调高|提高|增大|加大|开大|大声|太小|偏低|太低|有点小|有点低)", normalized):
        return {"delta": 10}
    if re.search(r"(?:调小|调低|降低|减小|减少|关小|小声|太大|偏高|太高|有点大|有点高)", normalized):
        return {"delta": -10}
    if match := re.search(r"(?:调|设置|设|改)(?:到|至|成|为)?(?P<amount>[0-9]{1,3})%?", normalized):
        return {"volume": int(match["amount"])}
    return None


def device_control_hint(text):
    command = re.sub(r"\s+", "", unicodedata.normalize("NFKC", text or ""))
    return bool(
        _DEVICE_CONTROL.search(command)
        and _DEVICE_CONTROL_ACTION.search(command)
        and not _VOLUME_NEGATED.search(command)
        and not _DEVICE_CONTROL_EXCLUDED.search(command)
    )


def device_retry_message(conn):
    language = response_language(conn)
    return {
        "en": "I didn't catch the device command. Please try again.",
        "ja": "機器への指示を確認できませんでした。もう一度お試しください。",
        "ko": "기기 명령을 확인하지 못했습니다. 다시 시도해 주세요.",
    }.get(language, "我没有确认到设备指令，请再说一次。")


async def execute_volume_command(conn, command, sentence_id, timeout):
    status_reply, set_reply, range_reply, unavailable = _REPLIES.get(
        response_language(conn), _REPLIES["zh-CN"]
    )
    handler = getattr(conn, "func_handler", None)

    async def call(name, arguments):
        if handler is None or not handler.has_tool(name):
            raise ValueError("Missing device volume tool")
        result = await handler.handle_llm_function_call(conn, {"name": name, "arguments": arguments})
        if result is None or result.action != Action.REQLLM:
            raise ValueError("Missing device volume result")
        return json.loads(result.result)

    def is_current():
        return conn.sentence_id == sentence_id and not conn.client_abort

    async def run():
        if not is_current():
            return None
        if "volume" in command:
            volume = command["volume"]
            if not 0 <= volume <= 100:
                return range_reply
        else:
            status = await call(GET_STATUS, {})
            volume = status["audio_speaker"]["volume"]
            if type(volume) is not int or not 0 <= volume <= 100:
                raise ValueError("Invalid device volume")
            if "delta" not in command:
                return status_reply.format(volume=volume)
            volume = max(0, min(100, volume + command["delta"]))
        if is_current() and await call(SET_VOLUME, {"volume": volume}) is True:
            return set_reply.format(volume=volume)
        return unavailable

    try:
        reply = await asyncio.wait_for(run(), timeout=timeout)
    except (KeyError, TypeError, ValueError, asyncio.TimeoutError) as error:
        conn.logger.bind(tag=__name__).warning(f"设备音量操作失败: {type(error).__name__}")
        reply = unavailable
    if is_current() and reply is not None:
        return ActionResponse(Action.RESPONSE, result=reply, response=reply)
    return None
