UPDATE ai_model_provider
SET fields = JSON_ARRAY_APPEND(fields, '$', JSON_OBJECT(
    'key', 'volume', 'label', '音量', 'type', 'number', 'default', 50))
WHERE id = 'KSZ_TTS_Qwen3Realtime'
  AND NOT JSON_CONTAINS(fields, JSON_OBJECT('key', 'volume'));

UPDATE ai_model_provider
SET fields = JSON_ARRAY_APPEND(fields, '$', JSON_OBJECT(
    'key', 'speech_rate', 'label', '语速', 'type', 'number', 'default', 1.0))
WHERE id = 'KSZ_TTS_Qwen3Realtime'
  AND NOT JSON_CONTAINS(fields, JSON_OBJECT('key', 'speech_rate'));

UPDATE ai_model_provider
SET fields = JSON_ARRAY_APPEND(fields, '$', JSON_OBJECT(
    'key', 'pitch_rate', 'label', '音调', 'type', 'number', 'default', 1.0))
WHERE id = 'KSZ_TTS_Qwen3Realtime'
  AND NOT JSON_CONTAINS(fields, JSON_OBJECT('key', 'pitch_rate'));

UPDATE ai_model_config
SET config_json = JSON_INSERT(config_json, '$.volume', 50, '$.speech_rate', 1.0, '$.pitch_rate', 1.0)
WHERE model_type = 'TTS'
  AND JSON_UNQUOTE(JSON_EXTRACT(config_json, '$.type')) = 'qwen_tts'
  AND NOT JSON_CONTAINS_PATH(config_json, 'all', '$.volume', '$.speech_rate', '$.pitch_rate');
