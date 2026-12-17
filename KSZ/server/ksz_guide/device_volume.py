import asyncio
import json
import re
import unicodedata

from plugins_func.register import Action, ActionResponse

from .prompt import response_language


DEVICE_VOLUME_TOOL = "device_volume"
DEVICE_BRIGHTNESS_TOOL = "device_brightness"
DEVICE_THEME_TOOL = "device_theme"
DEVICE_SETTING_TOOLS = {DEVICE_VOLUME_TOOL, DEVICE_BRIGHTNESS_TOOL, DEVICE_THEME_TOOL}
DEVICE_RETRY_TOOL = "device_retry"
GET_STATUS = "self_get_device_status"
SET_VOLUME = "self_audio_speaker_set_volume"
SET_BRIGHTNESS = "self_screen_set_brightness"
SET_THEME = "self_screen_set_theme"
BRIGHTNESS_MIN = 10

_VOLUME = r"(?:音量|声音|声量)"
_SCREEN = r"(?:屏幕|显示屏)"
_BRIGHTNESS = rf"(?:(?:{_SCREEN}|背光)的?亮度|亮度|背光)"
_VOLUME_EXCLUDED = re.compile(r"搜索|联网|上网|教程|什么意思|怎么读|定义|介绍方法")
_VOLUME_NEGATED = re.compile(r"不要|别|不必|不用|禁止")
_OTHER_DEVICE = re.compile(r"亮度|屏幕|画面|显示|背光|主题|灯光|拍照|照片|相机")
_DEVICE_CONTROL = re.compile(r"音量|声音|声量|亮度|屏幕|相机|拍照|设备")
_DEVICE_CONTROL_ACTION = re.compile(r"调|设置|控制|提高|降低|增大|减小|打开|关闭|开启|关掉|切换|拍")
_DEVICE_CONTROL_EXCLUDED = re.compile(r"搜索|联网|上网|教程|什么意思|定义|介绍")
_DEVICE = r"(?:(?:这台|这个)?设备的?|本机的?|你的)?"
_NOW = r"(?:现在的?|当前的?|目前的?)?"
_DIGITS = "零一二三四五六七八九"
_NUMBER = (
    r"(?:[+-]?[0-9]{1,3}|[零〇一二两三四五六七八九]"
    r"|[一二两三四五六七八九]?十[一二三四五六七八九]?|一?百)"
)
_AMOUNT = rf"(?:百分之)?(?P<amount>{_NUMBER})%?"
_POLITE = re.compile(
    r"^(?:小智|你好|您好|请问|你?(?:能不能|可以|能)|麻烦|请|帮我|给我|再)*"
)
_QUESTION = r"(?:是|有)?(?:百分之)?(?:多少|多大|几格|几档|几)(?:了|呢)?"
_LIMITS = {"最大": 100, "最高": 100, "最小": 0, "最低": 0}
_VOLUME_LIMITS = {**_LIMITS, "静音": 0}
_BRIGHTNESS_LIMITS = {
    "最大": 100, "最高": 100, "最小": BRIGHTNESS_MIN, "最低": BRIGHTNESS_MIN,
    "最亮": 100, "最暗": BRIGHTNESS_MIN,
}
_UP = ("调大", "调高", "提高", "增大", "加大", "增加", "放大", "开大")
_DOWN = ("调小", "调低", "降低", "减小", "减少", "放小", "关小")
_CHANGE = "|".join(_UP + _DOWN)
_LITTLE = r"一?(?:点儿?|些|下)"
_DELTA = rf"(?:{_LITTLE}|{_AMOUNT}(?:点|格|档)?)?"
_VOLUME_TARGET = rf"{_NOW}{_DEVICE}{_NOW}{_VOLUME}"
_LOUDNESS = re.compile(rf"(?:(?:{_VOLUME_TARGET}|调)(?P<direction>大|小)|(?P<voice>大|小)声){_LITTLE}(?:吗)?")
_MUTE = re.compile(rf"(?:(?:把|将)?{_DEVICE}(?:{_VOLUME})?)静音")
_DIM_TARGET = rf"(?:{_BRIGHTNESS}|{_SCREEN})"
_DIM = re.compile(
    rf"(?:(?:把|将)?{_DEVICE}{_DIM_TARGET}调?|调)(?P<direction>亮|暗)(?:{_DIM_TARGET})?{_DELTA}"
)
_BRIGHTNESS_FEEDBACK = re.compile(
    rf"(?:感觉)?{_DEVICE}{_DIM_TARGET}(?:太|有点|有些|过|偏)(?P<level>亮|暗|高|低)了?"
)
_THEME_TARGET = rf"(?:{_SCREEN}(?:的?主题)?|主题)"
_THEME = re.compile(
    rf"(?:(?:把|将)?{_DEVICE}{_THEME_TARGET}(?:改|换|调|切换|设置?)"
    rf"|(?:改|换|切换|设置|打开|开启){_THEME_TARGET}?)"
    r"(?:到|至|为|成)?(?P<theme>浅色|亮色|白天|深色|暗色|夜间|黑暗)(?:主题|模式)?"
)

_VOLUME_REPLIES = {
    "zh-CN": (
        "当前音量是百分之{value}。", "音量已调到百分之{value}。",
        "音量范围是 0 到 100。", "暂时无法确认设备音量，请再试一次。",
    ),
    "en": (
        "The volume is {value} percent.", "Volume set to {value} percent.",
        "Volume must be between 0 and 100.", "I couldn't confirm the device volume. Please try again.",
    ),
    "ja": (
        "現在の音量は{value}パーセントです。", "音量を{value}パーセントに設定しました。",
        "音量は0から100の間で指定してください。", "音量を確認できませんでした。もう一度お試しください。",
    ),
    "ko": (
        "현재 볼륨은 {value}퍼센트입니다.", "볼륨을 {value}퍼센트로 설정했습니다.",
        "볼륨은 0부터 100까지 설정할 수 있습니다.", "볼륨을 확인할 수 없습니다. 다시 시도해 주세요.",
    ),
}

_BRIGHTNESS_REPLIES = {
    "zh-CN": (
        "当前屏幕亮度是百分之{value}。", "屏幕亮度已调到百分之{value}。",
        "屏幕亮度范围是 10 到 100。", "暂时无法确认屏幕亮度，请再试一次。",
    ),
    "en": (
        "The screen brightness is {value} percent.", "Screen brightness set to {value} percent.",
        "Brightness must be between 10 and 100.", "I couldn't confirm the screen brightness. Please try again.",
    ),
    "ja": (
        "現在の画面の明るさは{value}パーセントです。", "画面の明るさを{value}パーセントに設定しました。",
        "明るさは10から100の間で指定してください。", "画面の明るさを確認できませんでした。もう一度お試しください。",
    ),
    "ko": (
        "현재 화면 밝기는 {value}퍼센트입니다.", "화면 밝기를 {value}퍼센트로 설정했습니다.",
        "밝기는 10부터 100까지 설정할 수 있습니다.", "화면 밝기를 확인할 수 없습니다. 다시 시도해 주세요.",
    ),
}

_THEME_REPLIES = {
    "zh-CN": ("屏幕主题已切换。", "暂时无法确认屏幕主题，请再试一次。"),
    "en": ("Screen theme changed.", "I couldn't confirm the screen theme. Please try again."),
    "ja": ("画面のテーマを切り替えました。", "画面のテーマを確認できませんでした。もう一度お試しください。"),
    "ko": ("화면 테마를 변경했습니다.", "화면 테마를 확인할 수 없습니다. 다시 시도해 주세요."),
}


def _number(value):
    try:
        return int(value)
    except ValueError:
        value = value.replace("〇", "零").replace("两", "二")
    if value in ("百", "一百"):
        return 100
    tens, separator, ones = value.partition("十")
    if not separator:
        return _DIGITS.index(tens)
    return _DIGITS.index(tens or "一") * 10 + _DIGITS.index(ones or "零")


def _command_text(text):
    command = re.sub(r"\s+", "", unicodedata.normalize("NFKC", text))
    command = re.sub(r"(?<=\d)[,:;、。]+(?=\d)", ".", command)
    command = re.sub(r"[,。!?;:、~…]|\.(?!\d)", "", command)
    if _VOLUME_NEGATED.search(command):
        return ""
    return _POLITE.sub("", command).removesuffix("吧")


def _delta(match, increase):
    step = abs(_number(match["amount"])) if match["amount"] else 10
    return {"delta": step if increase else -step}


def _level_command(command, field, label, limits):
    target = rf"{_NOW}{_DEVICE}{_NOW}{label}"
    if re.fullmatch(rf"{target}{_QUESTION}|(?:查看|查询|查一下|报一下|告诉我){target}(?:{_QUESTION})?", command):
        return {}
    target_first = rf"(?:把|将)?{target}"
    setting = rf"(?:{target_first}(?:调整?|调节|设置?|定|改)?|(?:设置|调整?|调节|改){target})"
    absolute = (
        rf"(?:{setting}(?:到|至|为|成)?"
        rf"|(?:{target_first}(?:{_CHANGE})|(?:{_CHANGE}){target})(?:到|至|为|成))"
    )
    if match := re.fullmatch(rf"{absolute}{_AMOUNT}(?:格|档)?", command):
        return {field: _number(match["amount"])}
    limit = "|".join(limits)
    if match := re.fullmatch(
        rf"(?:{absolute}|调(?:到|至|成)(?=(?:{limit}){label}))"
        rf"(?P<limit>{limit})(?:{label})?(?:调(?:到|至|成){_AMOUNT})?", command,
    ):
        return {field: _number(match["amount"]) if match["amount"] else limits[match["limit"]]}
    direction = rf"(?P<direction>{_CHANGE})"
    for pattern in (
        rf"{target_first}{direction}{_DELTA}",
        rf"{direction}{target}{_DELTA}",
        rf"{direction}{_DELTA}{target}",
    ):
        if match := re.fullmatch(pattern, command):
            return _delta(match, match["direction"] in _UP)
    return None


def volume_command(text):
    command = _command_text(text)
    if (level := _level_command(command, "volume", _VOLUME, _VOLUME_LIMITS)) is not None:
        return level
    if match := _LOUDNESS.fullmatch(command):
        return {"delta": 10 if (match["direction"] or match["voice"]) == "大" else -10}
    if match := re.fullmatch(rf"(?:调|调整|设置|设)(?:到|至|成|为)?{_AMOUNT}", command):
        return {"volume": _number(match["amount"])}
    if match := re.fullmatch(
        rf"(?:调|调整|设置|设)(?:到|至|成|为)?(?P<limit>{'|'.join(_VOLUME_LIMITS)})"
        rf"(?:调(?:到|至|成){_AMOUNT})?", command,
    ):
        return {"volume": _number(match["amount"]) if match["amount"] else _VOLUME_LIMITS[match["limit"]]}
    if _MUTE.fullmatch(command):
        return {"volume": 0}
    if _OTHER_DEVICE.search(command) or _VOLUME_EXCLUDED.search(command):
        return None
    if re.search(rf"{_VOLUME}(?:(?:有点|有些|太|过|偏)(?:小|低)|(?:小|低)(?:了|一点|一些|点)|小声)", command):
        return {"delta": 10}
    if re.search(rf"{_VOLUME}(?:(?:有点|有些|太|过|偏)(?:大|高)|(?:大|高)(?:了|一点|一些|点)|大声)", command):
        return {"delta": -10}
    return None


def brightness_command(text):
    command = _command_text(text)
    if match := _DIM.fullmatch(command):
        return _delta(match, match["direction"] == "亮")
    if match := _BRIGHTNESS_FEEDBACK.fullmatch(command):
        return {"delta": 10 if match["level"] in ("暗", "低") else -10}
    if re.search(_BRIGHTNESS, command):
        return _level_command(command, "brightness", _BRIGHTNESS, _BRIGHTNESS_LIMITS)
    return None


def theme_command(text):
    if match := _THEME.fullmatch(_command_text(text)):
        return {"theme": "dark" if match["theme"] in {"深色", "暗色", "夜间", "黑暗"} else "light"}
    return None


def how_to_adjust_device(text):
    if re.search(r"亮度|背光|音量|声音|屏幕主题|深色模式", text):
        return bool(re.search(r"(?:怎么|怎样|如何).{0,9}(?:调|改|设置|切换)|"
                              r"(?:调节|调整|设置|切换).{0,10}(?:的方法|的步骤|教程)", text))
    return bool(re.search(
        r"\bhow (?:do i|can i|to)\s+(?:adjust|change|set)\b.{0,30}\b(?:brightness|volume|theme)\b"
        r"|(?:音量|明るさ|テーマ).{0,18}(?:方法|どう)|(?:볼륨|음량|밝기|테마).{0,18}(?:방법|어떻게)",
        text, re.IGNORECASE,
    ))


def device_volume_hint(text):
    command = re.sub(r"\s+", "", unicodedata.normalize("NFKC", text or ""))
    if _VOLUME_NEGATED.search(command) or _VOLUME_EXCLUDED.search(command):
        return False
    if _OTHER_DEVICE.search(command):
        return False
    if re.search(rf"{_VOLUME}|静音", command):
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
    normalized = _command_text(text)
    if _VOLUME_EXCLUDED.search(normalized):
        return None
    if _OTHER_DEVICE.search(normalized):
        return None
    if re.search(rf"{_VOLUME}.*(?:多少|多大|几格|当前|现在)", normalized):
        return {}
    if re.search(r"(?:调大|调高|提高|增大|加大|开大|大声|太小|偏低|太低|有点小|有点低)", normalized):
        return {"delta": 10}
    if re.search(r"(?:调小|调低|降低|减小|减少|关小|小声|太大|偏高|太高|有点大|有点高)", normalized):
        return {"delta": -10}
    if match := re.search(r"(?:调|设置|设|改)(?:到|至|成|为)?(?P<amount>[+-]?[0-9]{1,3})(?![0-9.])", normalized):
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


async def execute_device_setting(conn, tool_name, command, sentence_id, timeout):
    language = response_language(conn)
    is_theme = tool_name == DEVICE_THEME_TOOL
    if is_theme:
        field, setter = "theme", SET_THEME
        set_reply, unavailable = _THEME_REPLIES.get(language, _THEME_REPLIES["zh-CN"])
    else:
        if tool_name == DEVICE_BRIGHTNESS_TOOL:
            field, section, setter = "brightness", "screen", SET_BRIGHTNESS
            replies = _BRIGHTNESS_REPLIES
        else:
            field, section, setter = "volume", "audio_speaker", SET_VOLUME
            replies = _VOLUME_REPLIES
        status_reply, set_reply, range_reply, unavailable = replies.get(language, replies["zh-CN"])
    handler = getattr(conn, "func_handler", None)

    async def call(name, arguments):
        if handler is None or not handler.has_tool(name):
            raise ValueError("Missing device tool")
        result = await handler.handle_llm_function_call(conn, {"name": name, "arguments": arguments})
        if result is None or result.action != Action.REQLLM:
            raise ValueError("Missing device tool result")
        return json.loads(result.result)

    def is_current():
        return conn.sentence_id == sentence_id and not conn.client_abort

    async def run():
        if not is_current():
            return None
        if is_theme:
            value = command.get(field)
            if value not in ("light", "dark"):
                return unavailable
        elif field in command:
            value = command[field]
            minimum = BRIGHTNESS_MIN if tool_name == DEVICE_BRIGHTNESS_TOOL else 0
            if type(value) is not int or value > 100 or value < 0:
                return range_reply
            value = max(minimum, value)
        else:
            status = await call(GET_STATUS, {})
            value = status[section][field]
            if type(value) is not int or not 0 <= value <= 100:
                raise ValueError("Invalid device status")
            if "delta" not in command:
                return status_reply.format(value=value)
            minimum = BRIGHTNESS_MIN if tool_name == DEVICE_BRIGHTNESS_TOOL else 0
            value = max(minimum, min(100, value + command["delta"]))
        if not is_current():
            return None
        result = await call(setter, {field: value})
        if result is True or (
            isinstance(result, dict) and result.get("success") is True and not result.get("isError")
        ):
            return set_reply.format(value=value)
        return unavailable

    try:
        reply = await asyncio.wait_for(run(), timeout=timeout)
    except (KeyError, TypeError, ValueError, asyncio.TimeoutError) as error:
        conn.logger.bind(tag=__name__).warning(f"设备操作失败 {tool_name}: {type(error).__name__}")
        reply = unavailable
    if is_current() and reply is not None:
        return ActionResponse(Action.RESPONSE, result=reply, response=reply)
    return None
