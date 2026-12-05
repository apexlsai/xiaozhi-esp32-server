UPDATE ai_model_provider
SET fields = JSON_ARRAY_APPEND(fields, '$', JSON_OBJECT(
    'key', 'volume', 'label', '默认音量（0–100）', 'type', 'number', 'default', 50))
WHERE model_type = 'TTS'
  AND provider_code = 'mimo'
  AND NOT JSON_CONTAINS(fields, JSON_OBJECT('key', 'volume'));

UPDATE ai_model_config
SET config_json = JSON_INSERT(config_json, '$.volume', 50)
WHERE model_type = 'TTS'
  AND JSON_UNQUOTE(JSON_EXTRACT(config_json, '$.type')) = 'mimo'
  AND NOT JSON_CONTAINS_PATH(config_json, 'one', '$.volume');
