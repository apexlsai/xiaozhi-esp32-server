UPDATE ai_model_config
SET remark = 'MiMo TTS 支持流式播报。请填写小米 MiMo API Key。在音色管理添加预置音色编码与声音描述，也可留空编码并填写描述来设计音色。'
WHERE id = 'TTS_MimoTTS' AND remark LIKE '%暂不可选其他%';

ALTER TABLE ai_tts_voice
ADD COLUMN voice_description VARCHAR(1000) DEFAULT NULL COMMENT '声音描述';
