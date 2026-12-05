INSERT INTO ai_model_config (id, model_type, model_code, model_name, is_default, is_enabled,
                             config_json, doc_link, remark, sort)
SELECT 'TTS_KSZ_CosyVoiceV3Flash', 'TTS', 'CosyVoiceV3Flash', 'CosyVoice V3 Flash', 0, 0,
       JSON_OBJECT('type', 'alibl_stream', 'api_key', '', 'ws_url', '',
                   'model', 'cosyvoice-v3-flash', 'format', 'pcm', 'output_dir', 'tmp/'),
       'https://help.aliyun.com/zh/model-studio/cosyvoice-websocket-api',
       '填写对应地域和业务空间的 WebSocket 地址及百炼 API Key。请在本模型的音色管理添加所选音色。',
       29
WHERE NOT EXISTS (SELECT 1 FROM ai_model_config WHERE id = 'TTS_KSZ_CosyVoiceV3Flash');
