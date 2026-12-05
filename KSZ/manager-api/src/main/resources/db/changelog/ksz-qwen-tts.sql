INSERT INTO ai_model_provider (id, model_type, provider_code, name, fields, sort)
SELECT 'KSZ_TTS_Qwen3Realtime', 'TTS', 'qwen_tts', '阿里百炼 Qwen3-TTS 实时',
       JSON_ARRAY(
           JSON_OBJECT('key', 'api_key', 'label', '百炼 API Key', 'type', 'string'),
           JSON_OBJECT('key', 'region', 'label', '地域', 'type', 'string', 'default', 'cn-beijing'),
           JSON_OBJECT('key', 'workspace_id', 'label', '业务空间 ID（选填）', 'type', 'string'),
           JSON_OBJECT('key', 'model', 'label', '模型', 'type', 'string', 'default', 'qwen3-tts-flash-realtime')
       ),
       30
WHERE NOT EXISTS (SELECT 1 FROM ai_model_provider WHERE id = 'KSZ_TTS_Qwen3Realtime');

INSERT INTO ai_model_config (id, model_type, model_code, model_name, is_default, is_enabled,
                             config_json, doc_link, remark, sort)
SELECT 'TTS_Qwen3Realtime', 'TTS', 'Qwen3Realtime', 'Qwen3-TTS 实时', 0, 0,
       JSON_OBJECT('type', 'qwen_tts', 'api_key', '', 'region', 'cn-beijing', 'workspace_id', '',
                   'model', 'qwen3-tts-flash-realtime'),
       'https://help.aliyun.com/zh/model-studio/interactive-process-of-qwen-tts-realtime-synthesis',
       '填写百炼 API Key 后启用。北京填写 cn-beijing，新加坡填写 ap-southeast-1。请在音色管理添加音色。',
       30
WHERE NOT EXISTS (SELECT 1 FROM ai_model_config WHERE id = 'TTS_Qwen3Realtime');
