import asyncio
import math
import os
import re
import unicodedata

import httpx

from .device_volume import GET_STATUS, infer_volume_command


def normalize_intent_text(text):
    if not isinstance(text, str):
        return ""
    normalized = unicodedata.normalize("NFKC", text)
    return re.sub(r"[\s，,。.!！？?；;：:、~～…]+", "", normalized)


DEFAULT_EXAMPLES = {
    "weather": [
        "今天的天气怎么样",
        "查看一下天气",
        "看看今天的天气",
        "萍乡明天会下雨吗",
        "查一下广州现在的气温",
        "查一下深圳天气",
        "帮我查天气",
        "未来几天北京天气如何",
    ],
    "yuanbao_search": [
        "用元宝搜索最近的新闻",
        "请用元宝查一下这个事件的最新进展",
        "元宝搜一下这个公司的情况",
        "用腾讯元宝联网核实这个消息",
        "用元宝搜索一下黄仁勋离开英伟达的新闻",
        "用元宝搜索一下最近的国际新闻",
    ],
    "web_search": [
        "联网搜索这个问题",
        "上网查一下最新消息",
        "搜索一下这个活动什么时候举行",
        "帮我检索这个事件的实时进展",
        "帮我搜一下今天的新闻",
        "查一下最近的新闻",
        "今天有什么新闻",
        "看一下今天的娱乐圈新闻",
        "深圳的APEC会议结束了吗",
        "搜索一下深圳市康硕展人工智能科技有限公司",
        "搜索一下黄仁勋离开英伟达的新闻",
        "查一下唐代考古的最新新闻",
        "搜索宋代书画最近的拍卖消息",
        "青铜器最近有什么新闻",
    ],
    "device_services": [
        "功能", "功能介绍", "功能说明", "用途", "你会什么", "你能做什么",
        "你有什么功能", "你都有些什么功能", "你有哪些主要功能呢", "你有哪些其他功能吗",
        "你有其他哪些功能", "还有什么其他功能吗", "还有哪些服务",
        "你都有哪些服务", "你有天气功能吗", "可以查天气吗",
        "你支持播报新闻吗", "你能播放音乐吗", "播放音乐是你的功能吗",
        "除了导览你还能做什么", "我可以用它来有什么娱乐活动吗",
        "这台设备有哪些功能特点", "这台设备支持哪些功能",
        "这个导览机有哪些功能和用途", "支持哪些语言和交互方式",
        "这个设备能拍照吗", "What can you do?", "Do you have a weather feature?",
        "この案内端末にはどんな機能がありますか？", "이 안내 기기에는 어떤 기능이 있나요?",
    ],
    "device_manual": [
        "前置摄像头是做什么用的",
        "设备的摄像头和感应器有什么作用",
        "摄像头和屏幕有什么功能",
        "电源接口在哪里，充电接口在机身哪一侧",
        "租借设备怎么交押金，押金怎么退",
        "设备触点如何使用",
        "在哪里取机器和还设备",
        "使用说明",
        "说明书",
        "设备",
        "导览机",
        "租借",
        "归还",
        "设备租借",
        "租借导览机",
        "归还设备",
        "按钮",
        "按键",
        "屏幕",
        "充电",
        "触点",
        "充电触点",
        "机身接口",
        "这台设备怎么租借和使用",
        "我怎么归还这台租来的设备",
        "在哪租导览机，还设备需要怎么办",
        "租借设备要交押金吗，如何办理归还",
        "这台机器怎么开机或关机",
        "设备怎么充电，充电口在哪",
        "导览机没电了怎么办",
        "这台设备屏幕能触摸吗",
        "机身上这些按钮都是做什么用的",
        "前面的按键有什么作用",
        "屏幕下方的圆形按钮怎么操作",
        "这个设备上面的六个触点是什么",
        "机身背面的金属触点和接点有什么作用",
        "上面这几个金属接点是干什么的",
        "这些触点是用来充电还是连接底座的",
        "看看使用说明，上面的金属触点有什么功能",
        "设备底部的接口怎么用",
        "怎么调设备音量或屏幕亮度",
        "怎么选择菜单、语言和讲解角色",
        "设备坏了、卡顿、无法开机怎么办",
        "屏幕显示异常，设备充不了电怎么办",
        "拍照键在哪里，怎么自己按键拍照",
        "这台设备的相机功能怎么使用",
        "如何操作导览机的拍照功能",
        "我应该按哪个键和你说话",
        "音量键",
        "音量键在哪里，哪个按键是调音量的",
        "在哪里归还导览机，机器用完了怎么还",
        "租借机器要怎么还机",
        "在哪里还机器",
        "怎么拍照",
        "我怎么拍照",
        "拍照按钮有什么用",
        "怎么使用照相功能",
        "拍照模式如何操作",
        "取机还机",
        "借用设备",
        "设备押金",
        "屏幕下方的按键",
    ],
    "take_photo": [
        "请拍摄眼前的文物",
        "用摄像头帮我拍下这个屏幕",
        "帮我把这块屏幕拍下来",
        "你帮我拍下这块屏幕",
        "把镜头前的东西拍下来",
        "拍照",
        "照相",
        "拍摄",
        "拍一下",
        "帮我拍个照",
        "现在拍一张照片",
        "拍张图看看眼前的东西",
        "用摄像头识别这个展品",
        "拍照看看这是什么",
        "给我拍照并讲解",
        "再拍一次",
        "拍个照",
        "请拍照",
        "帮我拍拍",
        "请拍一个照片",
        "给我拍一张照片",
        "拍下这个东西",
        "拍张照片看看这是什么",
        "请拍照识别眼前的展品",
        "拍一下当前看到的东西",
        "帮我拍照分析这个物品",
    ],
    "continue_fixed_guide": [
        "继续刚才的讲解",
        "接着播放未完成的内容",
        "继续介绍这个展品",
        "刚才没讲完，请继续",
    ],
    "exhibit_catalog": [
        "这个博物馆里面有什么藏品",
        "看看这个博物馆里面有什么藏品",
        "这个博物馆有哪些藏品",
        "馆里有哪些展品",
        "这里有什么",
        "有什么藏品",
        "给我说说一两件藏品",
        "介绍几件馆藏",
        "本馆藏品有多少件",
    ],
    "museum_rag": [
        "这个展品是什么年代的",
        "介绍一下眼前的文物",
        "这个展厅有什么历史背景",
        "讲讲这件藏品的用途",
        "帮我查一下本馆有没有一件叫青铜鼎的藏品",
        "给我说一下这个编钟",
        "馆里有青铜器吗",
        "看看青铜器",
        "有没有青铜器",
        "青铜器",
        "馆里有书画吗",
        "看看书画",
        "有没有书法和绘画",
        "书画",
        "有唐代的文物吗",
        "看看唐代的藏品",
        "唐代",
        "有宋代的文物吗",
        "看看宋代的藏品",
        "宋代",
        "馆里有钱币吗",
        "看看古钱币",
        "钱币",
        "有瓷器吗",
        "有玉器吗",
    ],
    "general_chat": [
        "你好",
        "给我讲个笑话",
        "你是谁",
        "我想和你聊聊天",
        "你听到了吗",
        "我现在在哪里",
    ],
    "play_music": [
        "播放一首音乐",
        "播放音乐",
        "放音乐",
        "放歌",
        "播放歌曲",
        "放点音乐",
        "来一首轻松的歌",
        "我想听歌",
        "播放歌曲廉颇老矣尚能饭否",
    ],
    "movie_search": [
        "最近有什么好看的电影",
        "推荐几部最近的电影",
        "查一下最近上映的电影",
        "最近有哪些热门影片",
    ],
    "nearby_search": [
        "附近有什么好吃的",
        "附近有什么餐厅",
        "周边哪里可以吃饭",
        "附近有什么咖啡店",
    ],
    "random_joke": [
        "讲个笑话",
        "说个冷笑话",
        "逗我开心一下",
        "来个有趣的段子",
    ],
}

DEVICE_VOLUME_EXAMPLES = (
    "查询当前音量",
    "现在的音量是多少",
    "这个设备声音有多大",
    "把音量调高一点",
    "把声音调低一点",
    "音量调到50%",
    "音量调到最大",
    "声音太小了",
    "调到50%",
    "调大音量",
)

DEVICE_OTHER_EXAMPLES = (
    "调整屏幕亮度",
    "现在屏幕亮度是多少",
    "拍照看看眼前的东西",
    "搜索音量调节教程",
    "音量是什么意思",
)

ONLINE_SEARCH_TOOLS = ("yuanbao_search", "web_search")
ONLINE_SEARCH_INTENTS = {*ONLINE_SEARCH_TOOLS, "movie_search", "nearby_search"}

TOOL_NAMES = {
    "weather": "get_weather",
    "take_photo": "self_camera_take_photo",
    "device_status": GET_STATUS,
    "play_music": "play_music",
    "random_joke": "random_joke",
}
NUMBER_GUIDE_TOOL = "get_guide_by_number"


_NUMBER_GUIDE_BARE = re.compile(r"^[0-9]{4}$")
_NUMBER_GUIDE_EXPLICIT = re.compile(
    r"(?:编号|讲解|介绍|了解|播放|听听|听一下)\s*(?:藏品|文物)?\s*"
    r"([0-9]{4}|[A-Za-z][A-Za-z0-9_/-]{1,99}|[0-9]{1,4}号)$",
    re.IGNORECASE,
)


def extract_number_guide(text):
    normalized = unicodedata.normalize("NFKC", text or "").strip(" ，,。.!！？?；;：:")
    if _NUMBER_GUIDE_BARE.fullmatch(normalized):
        return normalized
    match = _NUMBER_GUIDE_EXPLICIT.search(normalized)
    return match.group(1) if match else None


def select_search_tool(available_tools):
    return next((name for name in ONLINE_SEARCH_TOOLS if name in available_tools), None)


_GREETING_WORDS = frozenset({
    "你好", "您好", "嗨", "哈喽", "嘿", "早上好", "早安", "午安", "下午好", "晚上好", "晚安",
    "在吗", "在不在", "听得到吗", "听见我了吗", "你好吗", "hello", "hi", "hey",
})
_GREETING_PREFIXES = ("你好", "您好", "嗨", "哈喽", "嘿", "hello", "hi", "hey")
_GREETING_ACTIONS = re.compile(
    r"打开|关闭|开灯|关灯|设置|调高|调低|调到|控制|查询|搜索|天气|播放|亮度|音量|拍照|讲解|介绍|继续|暂停|"
    r"屏幕|背光|主题|静音|电量|"
    r"turn\s*on|turn\s*off|set\s|search|weather|volume|brightness|photo|play",
    re.IGNORECASE,
)


def is_greeting(text):
    if not isinstance(text, str):
        return False
    normalized = unicodedata.normalize("NFKC", text).casefold()
    normalized = re.sub(r"[\s，,。.!！？?~～]+", "", normalized)
    return normalized in _GREETING_WORDS or (
        len(normalized) <= 12
        and any(normalized.startswith(prefix) for prefix in _GREETING_PREFIXES)
        and not _GREETING_ACTIONS.search(normalized)
    )


def _number(value, default):
    try:
        result = float(value)
    except (TypeError, ValueError):
        return default
    return result if math.isfinite(result) else default


def _normalize(vector):
    length = math.sqrt(sum(value * value for value in vector))
    if length <= 0:
        return None
    return [value / length for value in vector]


def _cosine(left, right):
    return sum(a * b for a, b in zip(left, right))


def extract_weather_location(text):
    english = re.search(r"\b(?:weather|temperature)\s+(?:in|for)\s+([A-Za-z][A-Za-z .'-]{0,30})", text, re.I)
    if english:
        return english[1].strip(" .'-") or None

    question = re.sub(
        r"^(?:[\s，,。]+|嗯|呃|是|请|帮我|给我|查询(?:一下)?|查(?:一下|一查)?|看看|看一下|想知道)+",
        "", text,
    )
    match = re.match(r"([^，,。!?！？]{0,30}?)(?:的)?(?:天气|气温|温度|降雨|下雨|预报)", question)
    if not match:
        return None
    relative = r"今天|明天|后天|现在|当前|今晚|今早|本地|当地|我这里|这里|这儿|附近|什么|怎么样|如何"
    city = re.sub(rf"^(?:(?:{relative})\s*)+|(?:\s*(?:{relative}))+$", "", match[1]).strip()
    return city or None


_SEARCH_PREFIX = r"^[\s，,。]*(?:(?:嗯|呃|请|帮我|麻烦|你)\s*[，,\s]*)*"
_SEARCH_COMMAND = (
    r"(?:用?(?:腾讯)?元宝\s*[，,]?\s*(?:搜索|查询|检索|搜|查)|"
    r"(?:联网|上网|网页|网络)(?:搜索|查询|检索|搜|查)|搜索|搜一搜|搜一下|搜下|检索)"
    r"(?:一下|一搜|一查|下)?"
)
_MUSIC_COMMAND = (
    r"(?:(?:请|帮我|给我)?播放(?:一[首支]|点)?(?:歌曲|音乐|歌)?"
    r"|(?:请|帮我|给我)?放(?:一[首支]|点)?(?:歌曲|音乐|歌)"
    r"|来(?:一[首支]|点)(?:歌曲|音乐|歌)"
    r"|(?:我想)?听(?:一[首支]|点)?(?:歌曲|音乐|歌))"
)
_MUSIC_FILLER = re.compile(r"^(?:歌曲|音乐|歌)?[《「『]?|[》」』]$")
_MUSIC_EMPTY = {"", "音乐", "歌", "歌曲", "去", "吧", "呀", "啊", "一下"}
_PHOTO_COMMAND = re.compile(
    r"(?:(?:小智|你好|您好|请|你|能不能|可以|麻烦|帮我|给我|现在|先|再)[，,\s]*)*"
    r"(?:拍(?:(?:一张|张|个)?照(?:片)?|摄|一下|下)|照相|重拍|重新拍)(?:一下|吧|好吗|可以吗)?"
    r"(?:[，,\s]*(?:看看|看一下|看一看|识别|分析|描述|告诉我).*)?"
    r"|(?:please\s*)?(?:take|capture|snap)\s*(?:a\s*)?(?:photograph|photo|picture)"
    r"(?:\s*of\s*.+|\s*(?:and|to)\s*(?:describe|identify|tell\s*me|show\s*me).+)?",
    re.IGNORECASE,
)
_PHOTO_WITHOUT_CAPTURE = re.compile(
    r"(?:不要|不用|别|禁止)(?:再)?拍|(?:怎么|如何|为什么)(?:拍照|拍摄|照相)"
    r"|(?:拍照|拍摄|照相)(?:的)?(?:功能|教程|技巧|参数|怎么|如何)"
)
_BUTTON_QUESTION = re.compile(
    r"(?:哪(?:一?[个颗]|种)?(?:颜色的?)?|什么颜色的?)(?:按钮|按键|键)"
    r"|(?:拍照|快门|语音|麦克风)(?:按钮|按键|键)(?:在哪|在什么位置|是哪个)"
)
_VOICE_OR_CAMERA = re.compile(r"说话|对话|聊天|语音|录音|麦克风|拍照|拍摄|照相|快门|相机")
_DEVICE_STATUS_QUERY = re.compile(
    r"(?:(?:请|帮我|麻烦|给我)\s*)*"
    r"(?:(?:查看|查询|查一下|查|告诉我)(?:一下)?(?:当前|现在)?"
    r"(?:设备状态|本机状态|电量|电池状态|网络状态)"
    r"|(?:设备|本机|电池|现在|当前)*(?:电量|电池)(?:还剩|还有|剩余|是|有)?(?:多少|几格|百分之几)(?:了|呢)?)"
)


def extract_search_query(text):
    return re.sub(
        _SEARCH_PREFIX + rf"(?:{_SEARCH_COMMAND}|(?:查询|查一下|查一查))(?:[，,\s]*{_SEARCH_COMMAND})*",
        "", text, flags=re.IGNORECASE,
    ).strip(" ，,。.!！？?")


def extract_music_query(text):
    query = re.sub(_SEARCH_PREFIX + _MUSIC_COMMAND, "", text)
    query = _MUSIC_FILLER.sub("", query).strip(" ，,。.!！？?《》\"'")
    return "random" if query in _MUSIC_EMPTY else query


_LLM_HIDDEN_TOOLS = frozenset({"play_music"})


def llm_tool_definitions(functions):
    return [
        item for item in functions or []
        if (item.get("function") or {}).get("name") not in _LLM_HIDDEN_TOOLS
    ]


def photo_without_capture(text):
    return bool(_PHOTO_WITHOUT_CAPTURE.search(text))


def device_button_question(text):
    return bool(_BUTTON_QUESTION.search(text) and _VOICE_OR_CAMERA.search(text))


def explicit_tool_name(text):
    if re.match(_SEARCH_PREFIX + _SEARCH_COMMAND, text, flags=re.IGNORECASE):
        return "yuanbao_search"
    if _PHOTO_COMMAND.fullmatch(text.strip(" ，,。.!！？?")) and not photo_without_capture(text):
        return "take_photo"
    if _DEVICE_STATUS_QUERY.fullmatch(text.strip(" ，,。.!！？?")):
        return "device_status"
    if re.search(r"天气|气温|降雨|下雨|天气预报", text):
        return "weather"
    if re.match(_SEARCH_PREFIX + _MUSIC_COMMAND, text) and not re.search(r"讲解|导览|电影|视频", text):
        return "play_music"
    if re.search(r"电影|影片|影院|上映", text) and re.search(r"推荐|最近|好看|查|有什么|哪些|新片", text):
        return "movie_search"
    if re.search(r"(?:附近|周边|这里|这儿|这边).*(?:吃|喝|餐厅|饭店|咖啡|美食)", text):
        return "nearby_search"
    if re.search(r"推荐.*(?:歌曲|音乐|专辑)|(?:歌曲|音乐|专辑).*(?:推荐|好听|最近)", text):
        return "yuanbao_search"
    if re.search(r"笑话|段子|逗我|讲个有趣的|说个有趣的", text):
        return "random_joke"
    return None


_NAMED_MUSEUM = re.compile(
    r"[\u3400-\u9fffぁ-ヿ]{2,}?(?:博物[馆館]|美术馆|美術館|纪念馆|記念館)|"
    r"[가-힣]{2,}?(?:\s*박물관|\s*미술관)|"
    r"\b(?:[A-Z][\w’'-]+\s+){1,6}(?:Museum|Gallery)\b"
)
_MUSEUM_REFERENCE = re.compile(
    r"(?:这个|那个|这家|那家|哪家|哪个|一家|一座|什么|附近|本地|当地|参观|去过|所有|"
    r"各地的?|博物[馆館]的|这座|那座|我们(?:的)?|我(?:的)?|这里的?|你们(?:的)?|"
    r"私は|この|その|近くの|어느|우리|이곳의|(?:this|that|the|a|which)\s+)$",
    re.I,
)


def external_museum_query(text, venue):
    text = unicodedata.normalize("NFKC", text)
    if text.startswith("[位置变化]") or re.match(
        r"^(?:(?:请问|请|帮我)[，, ]*)*(?:(?:你|您)(?:们)?(?:是|属于|代表|服务于)|"
        r"拍(?:照|张照|一张照)|(?:are you|do you work|take a photo)\b)", text, re.I
    ):
        return False
    name = unicodedata.normalize("NFKC", (venue or {}).get("name") or "").strip()
    name = re.sub(r"市(?=博物[馆館]|美术馆|纪念馆)", "", name).casefold()
    for match in _NAMED_MUSEUM.finditer(text):
        museum = match[0]
        suffix = re.search(r"博物[馆館]|美术馆|美術館|纪念馆|記念館|박물관|미술관|Museum|Gallery", museum)
        if not suffix or _MUSEUM_REFERENCE.search(museum[:suffix.start()]):
            continue
        museum = re.sub(r"市(?=博物[馆館]|美术馆|纪念馆)", "", museum).casefold()
        if not name or not museum.endswith(name):
            return True
    return False


class EmbeddingIntentClassifier:
    def __init__(self, config=None):
        config = config if isinstance(config, dict) else {}
        self.config = config
        self.base_url = (
            config.get("base_url")
            or os.environ.get("KSZ_INTENT_EMBEDDING_BASE_URL")
            or os.environ.get("EMBEDDING_BASE_URL")
            or ""
        ).strip()
        self.api_key = (
            config.get("api_key")
            or os.environ.get("KSZ_INTENT_EMBEDDING_API_KEY")
            or os.environ.get("EMBEDDING_API_KEY")
            or "dummy"
        ).strip()
        self.model = (
            config.get("model")
            or os.environ.get("KSZ_INTENT_EMBEDDING_MODEL")
            or os.environ.get("EMBEDDING_MODEL")
            or "qwen3.7-text-embedding-flash"
        ).strip()
        self.dimensions = int(_number(
            config.get("dimensions")
            or os.environ.get("KSZ_INTENT_EMBEDDING_DIMENSIONS")
            or os.environ.get("EMBEDDING_DIMENSIONS")
            or 0,
            0,
        ))
        self.threshold = _number(
            config.get("threshold") or os.environ.get("KSZ_INTENT_EMBEDDING_THRESHOLD"),
            0.72,
        )
        self.margin_threshold = _number(
            config.get("margin") or os.environ.get("KSZ_INTENT_EMBEDDING_MARGIN"),
            0.04,
        )
        self.device_threshold = _number(
            config.get("device_threshold") or os.environ.get("KSZ_INTENT_DEVICE_THRESHOLD"),
            max(0.64, self.threshold - 0.08),
        )
        self.device_margin = _number(
            config.get("device_margin") or os.environ.get("KSZ_INTENT_DEVICE_MARGIN"),
            max(0.03, self.margin_threshold),
        )
        self.timeout = _number(config.get("timeout"), 8.0)
        self.examples = self._load_examples(config.get("examples"))
        self._references = None
        self._example_references = {}
        self._device_references = None
        self._lock = asyncio.Lock()

    @property
    def configured(self):
        return bool(self.base_url and self.model)

    def _load_examples(self, configured):
        if not isinstance(configured, dict):
            return DEFAULT_EXAMPLES
        examples = {}
        for name, defaults in DEFAULT_EXAMPLES.items():
            values = configured.get(name, defaults)
            if isinstance(values, list):
                values = [item.strip() for item in values if isinstance(item, str) and item.strip()]
            else:
                values = []
            examples[name] = values or defaults
        return examples

    def _endpoint(self):
        base = self.base_url.rstrip("/")
        if base.endswith("/embeddings"):
            return base
        if not base.endswith("/v1"):
            base += "/v1"
        return base + "/embeddings"

    async def _embed(self, texts):
        headers = {"Authorization": f"Bearer {self.api_key}"}
        batch_size = 20 if self.model.startswith("qwen3.7-text-embedding") else len(texts)
        vectors = []
        async with httpx.AsyncClient(timeout=self.timeout, trust_env=False) as client:
            for start in range(0, len(texts), batch_size):
                batch = texts[start:start + batch_size]
                payload = {"model": self.model, "input": batch}
                if self.dimensions > 0 and self.model.startswith(("text-embedding", "qwen3.7-text-embedding")):
                    payload["dimensions"] = self.dimensions
                response = await client.post(self._endpoint(), json=payload, headers=headers)
                response.raise_for_status()
                data = response.json().get("data")
                if not isinstance(data, list) or len(data) != len(batch):
                    raise ValueError("embedding API returned an unexpected number of vectors")
                for item in sorted(data, key=lambda value: value.get("index", 0)):
                    vector = item.get("embedding") if isinstance(item, dict) else None
                    if not isinstance(vector, list) or not vector:
                        raise ValueError("embedding API returned an invalid vector")
                    try:
                        normalized = _normalize([float(value) for value in vector])
                    except (TypeError, ValueError):
                        normalized = None
                    if normalized is None:
                        raise ValueError("embedding API returned an invalid vector")
                    vectors.append(normalized)
        return vectors

    async def _references_ready(self):
        if self._references is not None:
            return self._references
        async with self._lock:
            if self._references is not None:
                return self._references
            names = list(self.examples)
            texts = [text for name in names for text in self.examples[name]]
            vectors = await self._embed(texts)
            references = {}
            offset = 0
            for name in names:
                values = vectors[offset:offset + len(self.examples[name])]
                offset += len(self.examples[name])
                mean = [sum(vector[index] for vector in values) / len(values) for index in range(len(values[0]))]
                references[name] = _normalize(mean)
                if name in {"device_manual", "device_services", "take_photo", "weather", "play_music", "museum_rag", "exhibit_catalog"}:
                    self._example_references[name] = values
            self._references = references
            return references

    async def _device_references_ready(self):
        if self._device_references is not None:
            return self._device_references
        async with self._lock:
            if self._device_references is not None:
                return self._device_references
            examples = {
                "volume": DEVICE_VOLUME_EXAMPLES,
                "other": DEVICE_OTHER_EXAMPLES,
            }
            texts = [text for values in examples.values() for text in values]
            vectors = await self._embed(texts)
            references = {}
            offset = 0
            for name, values in examples.items():
                references[name] = vectors[offset:offset + len(values)]
                offset += len(values)
            self._device_references = references
            return references

    async def classify_device_volume(self, text):
        if not self.configured or not isinstance(text, str) or not text.strip():
            return None
        references = await self._device_references_ready()
        query = (await self._embed([text]))[0]
        volume_score = max(_cosine(query, vector) for vector in references["volume"])
        other_score = max(_cosine(query, vector) for vector in references["other"])
        if volume_score < self.device_threshold or volume_score - other_score < self.device_margin:
            return None
        return infer_volume_command(text)

    async def match_topic(self, question, candidates):
        vector, *topics = await self._embed([question, *candidates])
        ranked = sorted(
            ((_cosine(vector, topic), name) for name, topic in zip(candidates, topics)),
            reverse=True,
        )
        best_score, best_name = ranked[0]
        if best_score >= self.threshold and best_score - ranked[1][0] >= self.margin_threshold:
            return best_name
        return None

    async def classify(self, text, available_tools, language="zh_CN", search_tool=None):
        if not self.configured or not isinstance(text, str) or not text.strip():
            return None
        if search_tool is None:
            search_tool = select_search_tool(available_tools)
        explicit_name = explicit_tool_name(text)
        name = explicit_name
        score = 1.0 if explicit_name else 0.0
        margin = 1.0 if explicit_name else 0.0
        if not name or name in {"weather", "play_music"}:
            try:
                references = await self._references_ready()
                query = (await self._embed([text]))[0]
            except (httpx.HTTPError, OSError, ValueError):
                if not explicit_name:
                    raise
                references = {}
            ranked = sorted(
                ((label, max(_cosine(query, example) for example in self._example_references[label])
                  if label in self._example_references else _cosine(query, vector))
                 for label, vector in references.items()),
                key=lambda item: item[1],
                reverse=True,
            )
            best_name, best_score = ranked[0] if ranked else (explicit_name, 0.0)
            second_score = ranked[1][1] if len(ranked) > 1 else -1
            best_margin = best_score - second_score
            confident = best_score >= self.threshold and best_margin >= self.margin_threshold
            if name is None or (best_name == "device_services" and confident):
                name, score, margin = best_name, best_score, best_margin
            if not explicit_name and not confident:
                if search_tool is None:
                    return None
                name = search_tool
                score = max(score, 0.60)
                margin = max(margin, self.margin_threshold)

        search_intent = name in ONLINE_SEARCH_INTENTS
        if name in {"general_chat", "device_manual", "device_services", "museum_rag", "exhibit_catalog"} or (search_intent and search_tool is None):
            return {
                "route": name if name in {"museum_rag", "device_services", "exhibit_catalog"} else "direct_answer",
                "confidence": round(max(0.0, min(1.0, score)), 4),
                "margin": round(max(0.0, min(1.0, margin)), 4),
            }
        tool_name = search_tool if search_intent else TOOL_NAMES.get(name)
        if tool_name is None or tool_name not in available_tools:
            return None

        arguments = {}
        if name == "weather":
            location = extract_weather_location(text)
            if location:
                arguments["location"] = location
            arguments["lang"] = language
        elif name == "play_music":
            arguments["song_name"] = extract_music_query(text)
        elif name == "take_photo":
            if photo_without_capture(text):
                return None
            arguments["question"] = text
        elif name not in {"device_status", "random_joke"}:
            arguments["query"] = extract_search_query(text)
        if name == "nearby_search":
            return {"function_call": {"name": tool_name, "arguments": arguments}, "nearby": True}
        return {"function_call": {"name": tool_name, "arguments": arguments}}
