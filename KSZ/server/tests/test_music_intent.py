from ksz_guide.intent_embedding import extract_music_query, explicit_tool_name, llm_tool_definitions


def test_play_music_commands_are_explicit():
    for text in ("播放音乐。", "放音乐。", "放歌去。", "播放歌曲。", "播放歌曲《廉颇老矣，尚能饭否》。"):
        assert explicit_tool_name(text) == "play_music", text
    assert explicit_tool_name("廉颇老矣尚能饭否") is None
    assert explicit_tool_name("使用说明。") is None


def test_music_query_keeps_song_title_or_random():
    assert extract_music_query("播放音乐。") == "random"
    assert extract_music_query("放音乐。") == "random"
    assert extract_music_query("放歌去。") == "random"
    assert extract_music_query("播放歌曲。") == "random"
    assert extract_music_query("播放歌曲《廉颇老矣，尚能饭否》。") == "廉颇老矣，尚能饭否"
    assert extract_music_query("播放廉颇老矣尚能饭否") == "廉颇老矣尚能饭否"


def test_llm_does_not_receive_play_music():
    tools = [
        {"function": {"name": "play_music"}},
        {"function": {"name": "get_weather"}},
        {"function": {"name": "yuanbao_search"}},
    ]
    assert [item["function"]["name"] for item in llm_tool_definitions(tools)] == [
        "get_weather", "yuanbao_search",
    ]
