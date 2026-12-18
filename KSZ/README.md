# KSZ 本地构建部署

本目录是 KSZ 定制开发、部署与运维的唯一入口。`compose.yml` 从项目根目录构建本地 server 和 web 镜像，不依赖不存在的 `xiaozhi-esp32-server:*_local` 远程镜像。上游通用部署请使用项目根目录的 `docker-compose.yml`。

测试命令、单次请求延时诊断、天气缓存对比及验收口径见 [KSZ 测试篇](testing.md)。

普通问答等待模型时可由服务端先下发思考表情，行为、构建和固件要求见[请求等待表情](thinking-expression.md)。

## 场馆资产联动入口

场馆、区域、信标、设备归属及工程/C端模式统一由 management 管理。启用方法、缓存生效规则和验证见 [场馆与设备联动](guide-management.md)，固件团队对接见 [导览控制协议](guide-protocol.md)。

活动会话可通过 `hello.features.location_updates=true` 订阅服务端确认的位置，屏幕按独立 `guide_control/location` 消息显示楼层、区域及位置描述，并在失位、断线或有效期到达时清空；WS 与 MQTT+UDP 使用同一消息契约，详见[位置显示协议](guide-protocol.md#活动会话的位置显示)。部署时同步更新 KSZ server 和 MQTT 网关镜像：网关沿用 JSON 透传，并保证先发送设备 `hello`、后发送位置快照。未声明能力的设备保持原协议。

屏幕位置下发同时提供 `place_name` 和旧固件兼容字段 `location_description`，两者均取当前绑定位置名称；字段更名不会要求旧固件立即升级显示解析。

信标扫描、上报/保活和自动讲解参数统一在管理后端“信标配置”维护，与持久化的 `config.toml` 双向同步；小智每 5 秒通过现有鉴权接口热加载。`KSZ/.env` 的讲解参数仅作启动回退，变量及默认值见[信标讲解规则](guide-management.md#信标讲解规则)。统一由一枚有效信标触发；同位置默认共享60秒冷却、两次讲解默认间隔15秒。设备扫描与上报参数须由固件应用策略，旧固件可能需要升级。首次接入本功能需构建并重新创建 server 容器，之后调整上述配置无需重启。

场馆可在管理中心统一选择 RAG、固定音频或关闭讲解，场馆内所有位置继承；固定音频的配置、打断续讲和历史记录见[固定讲解播放](fixed-guides.md)。RAG 播报采用固定位置开场加模型正文，中文默认“您现在位于{location}。”；四语模板同样放在 `KSZ/.env`。专用 `guide-announcement.patch` 将开场接入同一轮 TTS，并过滤模型正文开头的问候、自我介绍和重复位置，普通聊天不受影响。

Embedding 意图识别见[场馆与设备联动](guide-management.md#embedding-意图识别)，默认由后端先分类天气、联网搜索、元宝搜索和拍照，命中的独立工具并发执行，主 LLM 统一流式生成最终回答。搜索与 Agent RAG 独立触发并并发执行。未命中工具时进入普通生成。

自动讲解从固定开场起增量保存到当前会话历史，追问可引用已生成内容；打断、位置切换或过期后仍保留此前有效讲解。记录不代表用户已经听完，当前会话历史不提供跨连接恢复。

模型按本轮意图选择讲解或简答，讲解解除默认字数限制。打断状态和播放进度可传入下一轮上下文；精确区分用户听过哪些段落需固件回执，接入及 `KSZ_NARRATION_MAX_TOKENS` 配置见[讲解模式与播放进度](narration-playback.md)。

固件可在空闲后通过 `device_event/idle_greeting` 请求绑定角色主动招呼；计时、建链、去重及用户打断约定见[主动招呼协议](idle-greeting.md)。

Agent 统一接管提示词与最近 20 轮历史的配置、接口、构建和回滚见 [提示词接管](prompt-owner.md)。默认不启用，先更新 Agent，再为目标智能体配置 `prompt_owner: agent` 并重新建连。

## 前置条件

- 已安装 Docker Engine 和 Docker Compose v2。
- 保留 `KSZ/Dockerfile-server`、`KSZ/Dockerfile-web`、`KSZ/patches/` 和 `main/` 源码目录。
- 确保 Docker 可以拉取基础镜像，以及 MySQL、Redis 镜像。
- 默认使用远程 ASR（Fun-ASR-Flash 或 OpenAI 兼容接口），无需下载或挂载本地 SenseVoice 模型。

## 首次构建并启动

在 `KSZ/.env` 中配置各服务的镜像与容器名。server、web 和 MQTT 网关分别通过 `XIAOZHI_SERVER_IMAGE`、`XIAOZHI_WEB_IMAGE` 和 `XIAOZHI_MQTT_GATEWAY_IMAGE` 填写完整镜像名，版本写在冒号后。首次部署可复制 `.env.example`，修改后重新执行 Compose 构建并创建容器。

自定义容器名后，Compose 命令仍使用下方的服务名。延时诊断脚本通过 `--server-container`、`--mqtt-container` 指定对应容器名。

```bash
cd /apps/xiaozhi-esp32-server/KSZ

# 可单独构建指定镜像
docker compose build xiaozhi-esp32-server-web
docker compose build xiaozhi-esp32-server

# 构建并启动全部服务
docker compose up -d --build
```

Compose 会在 `KSZ/` 下创建并使用以下默认持久化目录：

- `data/`：server 配置和运行数据
- `uploadfile/`：智控台上传文件
- `mysql/data/`：MySQL 数据

如需将数据保存到其他位置，可在启动前设置环境变量：

```bash
export DATA_DIR=/srv/xiaozhi/data
export UPLOAD_DIR=/srv/xiaozhi/uploadfile
export MYSQL_DATA_DIR=/srv/xiaozhi/mysql
docker compose up -d --build
```

## 依赖服务端口

Bridge 网络模式下，MySQL、Redis 仅在 Compose 内网暴露，不占用宿主机自定义端口。信标位置服务在宿主机运行时，server 容器经 `host.docker.internal` 访问，可在 `KSZ/.env` 中配置 `BEACON_LOCATION_API`：

```bash
cp .env.example .env
```

`8000`、`8002`、`8003` 分别是 server WebSocket、智控台、server HTTP 端口，与上游全模块 Docker 一致。

## 常用操作

```bash
# 查看容器状态和日志
docker compose ps
docker compose logs -f xiaozhi-esp32-server
docker compose logs -f xiaozhi-esp32-server-web

# 仅重建并更新一个服务
docker compose up -d --build xiaozhi-esp32-server-web

# 停止服务（保留数据目录）
docker compose down

# 清除服务端配置缓存后重启 server
docker compose exec xiaozhi-esp32-server-redis redis-cli DEL server:config
docker compose restart xiaozhi-esp32-server
```

## 服务端口

配置采用 Host 网络模式，服务直接占用宿主机端口：

- `8000`：WebSocket 服务
- `8002`：智控台（Nginx）与 OTA 接口
- `8003`：manager-api Java（仅本机，由 `8002` 反代，勿当作 server HTTP）
- `8004`：xiaozhi-server HTTP / 视觉与内部回调（`server.internal_api`）
- `${MYSQL_PORT}`：MySQL（默认 `3307`）
- `${REDIS_PORT}`：Redis（默认 `6379`）

启动前请确认这些端口没有被其他进程占用。

### 同机启动 dev

开发工作树的 `KSZ/.env` 使用 `COMPOSE_PROJECT_NAME=ksz-dev` 和 `COMPOSE_FILE=compose.yml:compose.dev.yml`，容器名及应用镜像标签使用 dev 后缀。进入该目录后执行 `docker compose up -d --build`。

开发容器端口发布到本机。智控台和 OTA 用 `28002`，管理 API 用 `28003`，WebSocket 用 `28000`，视觉与内部回调用 `28004`。MySQL 和 Redis 分别用 `23307`、`26380`。启用 `mqtt` profile 后使用 `21883/TCP`、`28884/UDP`、`28007/TCP`。

公网直连智控台时，先初始化 dev 管理员并确认公开注册已关闭。将 `.env` 的 `WEB_PORT` 设置为 `28012` 并重新创建 Web 容器。`28002` 的 Nginx 配置由 `/apps/ApexlsGuide-gateway` 的 `nginx/conf.d/xiaozhi-dev-28002.conf.template` 维护，按该网关的部署流程加载。

[开发智控台](http://apexlsai.com:28002/#/login) 使用公网 `28002` 直连，也支持同域名的 HTTPS。Nginx 将智控台和 OTA 转发到 `127.0.0.1:28012`。

公网模拟器使用 `https://8.138.182.36:28002/xiaozhi/ota/` 获取 dev 连接配置，再通过同一端口的 `wss://8.138.182.36:28002/xiaozhi/v1/` 连接。Nginx 将 WebSocket 转发到 `127.0.0.1:28000`，并将带设备鉴权的 `/mcp/vision/explain` 上传请求转发到 `127.0.0.1:28004`。

Web 在容器网络中通过 `MYSQL_HOST=xiaozhi-esp32-server-db` 和 `REDIS_HOST=xiaozhi-esp32-server-redis` 访问 dev 数据，server 的 `manager-api.url` 指向 `http://xiaozhi-esp32-server-web:8003/xiaozhi`。共享的 Manage 和 RAG 通过 `host.docker.internal` 访问。两套环境共享 Manage 的设备记录，dev 联调使用独立测试设备。

开发库的讲解角色选用 `KSZ 博物馆讲解Agent_dev` 的文本和视觉模型。两项模型通过 `http://host.docker.internal:25000/v1/` 访问独立的 `museum-guide-agent-dev`，该 Agent 监听 Docker 网关地址并沿用共享 RAG。

## 配置与维护

### 配置模型服务

优先在智控台的【模型配置】中修改 ASR、LLM 或 SLM 地址；保存后清除 Redis 配置缓存并重启 server：

```bash
docker compose exec xiaozhi-esp32-server-redis redis-cli FLUSHALL
docker compose restart xiaozhi-esp32-server
```

也可直接进入数据库：

```bash
docker compose exec xiaozhi-esp32-server-db \
  mysql -uroot -p"${MYSQL_ROOT_PASSWORD:-123456}" xiaozhi_esp32_server
```

首次部署前，复制 `.env.example` 为 `.env` 并按需修改 `MYSQL_ROOT_PASSWORD` 与 `SPRING_DATASOURCE_DRUID_PASSWORD`。默认账号和密码仅用于首次本地部署；若数据库已初始化，修改密码后需同步更新 MySQL root 密码及已有连接配置。

若后端启动时报 `Public Key Retrieval is not allowed` 或 SSL 相关错误，在 `.env` 中设置：

```bash
SPRING_DATASOURCE_DRUID_EXTRA_ARGS=allowPublicKeyRetrieval=true&useSSL=false
```

### 更新代码后的部署

修改 `main/manager-api/`、`main/manager-web/` 或 `KSZ/patches/` 后：

```bash
docker compose up -d --build xiaozhi-esp32-server-web
docker compose exec xiaozhi-esp32-server-redis redis-cli DEL server:config
docker compose restart xiaozhi-esp32-server
```

修改 `main/xiaozhi-server/` 后：

```bash
docker compose up -d --build xiaozhi-esp32-server
docker compose logs --tail=50 xiaozhi-esp32-server
```

### 智能体 prompt 容量

KSZ 将角色设定上限统一为 10,000 字符，覆盖角色配置、模板管理、模板快速配置和移动端编辑；智能体更新及模板创建、更新接口执行相同上限校验。总结记忆仍保留原有上限。数据库沿用 `TEXT`，无需迁移；实际模型上下文预算按最终拼接后的 token 数评估。

定制保存在 `patches/prompt-limit.patch`。`Dockerfile-web` 在独立源码阶段执行 `git apply --check` 和 `git apply` 后构建网页与 Java API，不修改工作区的 `main/` 文件。补丁与上游源码不匹配时构建失败，应调整补丁后重新验证。

“无需迁移”仅指此 prompt 补丁。旧部署升级整个分支时仍会执行该分支已有的历史迁移；单独发布此补丁时，应在与当前部署匹配的源码副本中使用 KSZ 构建文件和补丁，并核对数据库资源保持一致。

在 `KSZ/` 中部署本次修改：

```bash
docker compose build xiaozhi-esp32-server-web
docker compose up -d --no-deps xiaozhi-esp32-server-web
```

网页部署后刷新浏览器即可使用新上限，无需重启语音服务。此镜像不包含移动端安装包；移动端补丁也经过构建阶段校验，单独发布移动端时，在临时源码副本的仓库根目录应用对应部分后按移动端原有流程构建：

```bash
git apply --check --include='main/manager-mobile/*' KSZ/patches/prompt-limit.patch
git apply --include='main/manager-mobile/*' KSZ/patches/prompt-limit.patch
```

### 验证设备属性接口

```text
PUT /xiaozhi/device/attribute/{deviceId}/language
Body: en

PUT /xiaozhi/device/attribute/{deviceId}/last_beacon_id
Body: beacon-abc-123
```

`language` 须使用下文「语言码约定」中的规范写法。该接口只写入属性，不切换智能体；切换语言请用 `language_change` 事件（见下文“语言切换”）。验证 LLM 收到的设备上下文：

```bash
docker compose logs -f xiaozhi-esp32-server | grep "发送给LLM的请求"
```

### 常见问题

- `pull access denied for xiaozhi-esp32-server`：确认命令在 `KSZ/` 执行，并使用 `docker compose up -d --build`；本地镜像必须由 `build` 段生成。
- server 报缺少 `TTS` 或设备无法识别语音：重建 web，清 Redis 的 `server:config`，再重启 server。
- 数据库已迁移但 web 报 `Unknown column 'attr_key'`：web 镜像与数据库结构不一致，按“更新代码后的部署”重建 web。
- 容器启动失败或端口无法监听：检查 `8000`、`8002`、`8003`、`8004`、`${MYSQL_PORT}`、`${REDIS_PORT}` 是否已被宿主机进程占用。
- `curl :8004/mcp/vision/explain` 报「MCP Vision 接口运行不正常」：`data/.config.yaml` 缺 `server.vision_explain` 或仍为上游默认 `8003`；见下文「Server 与智控台连接」。

版本变更、迁移背景与已知问题见 [CHANGELOG.md](CHANGELOG.md)（Keep a Changelog，自 `0.1.1` 起按版本记录）。

## 运行时配置

### Server 与智控台连接

全模块部署时，`data/.config.yaml` 只需保留连接智控台与 Host 网络端口相关项；模型密钥等在智控台【模型配置】维护。`secret` 与 `sys_params` 表中的 `server.secret` 保持一致。

Host 网络下 **不要沿用上游默认 `http_port: 8003`**：Java manager-api 已占用宿主机 `8003`，xiaozhi-server HTTP（视觉、内部回调）须用 **`8004`**。

推荐 `data/.config.yaml` 模板（将 `<HOST_IP>` 换为设备可达的局域网 IP 或公网 IP/域名）：

```yaml
server:
  ip: 0.0.0.0
  port: 8000
  http_port: 8004
  # 必填：GET /mcp/vision/explain 健康检查及设备下发均依赖此项
  # 内网可先留占位符，启动时自动探测本机 IP + http_port
  vision_explain: http://<HOST_IP>:8004/mcp/vision/explain

manager-api:
  url: http://127.0.0.1:8002/xiaozhi
  secret: <从 sys_params 的 server.secret 获取>

tool_feedback:
  enabled: true
  delay_ms: 500
  tools:
    self_camera_take_photo: "我看看。"

prompt_template: agent-base-prompt.txt
```

`tool_feedback` 在设备 MCP 工具执行超过设定时间时播放临时提示；工具快速完成、失败、超时、会话中断或连接关闭时取消尚未播放的提示。提示不经过 Agent，也不写入对话历史。

配置职责（避免与上游 bridge 默认混淆）：

| 配置项 | 写入位置 | KSZ 端口 / 地址 |
|--------|----------|-----------------|
| 连接智控台 | `.config.yaml` → `manager-api` | `http://127.0.0.1:8002/xiaozhi` |
| WebSocket（设备） | `sys_params.server.websocket` | `ws://<HOST_IP>:8000/xiaozhi/v1/` |
| OTA（设备） | `sys_params.server.ota` | `http://<HOST_IP>:8002/xiaozhi/ota/` |
| 视觉 HTTP | `.config.yaml` + `sys_params.server.vision_explain` | `http://<HOST_IP>:8004/mcp/vision/explain` |
| 内部回调 | `sys_params.server.internal_api` | `http://127.0.0.1:8004`（勿填 `8003`） |
| manager-api Java | 无需配置 | 宿主机 `8003`，由 `8002` 反代 |

> 全模块模式下，`.config.yaml` 的 `server` 段会覆盖 API 返回值。若未写 `vision_explain`，即使智控台已填 `server.vision_explain`，GET 检查仍会报「运行不正常」。

设备与对外地址写入 `sys_params`：

```bash
docker compose exec xiaozhi-esp32-server-db \
  mysql -uroot -p"${MYSQL_ROOT_PASSWORD:-123456}" xiaozhi_esp32_server -e "
  UPDATE sys_params SET param_value='ws://<HOST_IP>:8000/xiaozhi/v1/'
  WHERE param_code='server.websocket';
  UPDATE sys_params SET param_value='http://<HOST_IP>:8002/xiaozhi/ota/'
  WHERE param_code='server.ota';
  UPDATE sys_params SET param_value='8004'
  WHERE param_code='server.http_port';
  UPDATE sys_params SET param_value='http://127.0.0.1:8004'
  WHERE param_code='server.internal_api';
  UPDATE sys_params SET param_value='http://<HOST_IP>:8004/mcp/vision/explain'
  WHERE param_code='server.vision_explain';"
```

修改后清除配置缓存并重启 server：

```bash
docker compose exec xiaozhi-esp32-server-redis redis-cli DEL server:config
docker compose restart xiaozhi-esp32-server
```

验证视觉接口（公网部署须放行安全组/防火墙 **8004**）：

```bash
curl http://<HOST_IP>:8004/mcp/vision/explain
# 正常：MCP Vision 接口运行正常，视觉解释接口地址是：http://...
```

视觉模型密钥与智能体绑定见下文「视觉模型（VLLM）」；上游 [`mcp-vision-integration.md`](../docs/mcp-vision-integration.md) 中的 **`8003` 端口不适用 KSZ Host 部署**，一律改为 **`8004`**。

### 视觉模型（VLLM）

地址与端口按上文「Server 与智控台连接」配好 `vision_explain` 并通过 `curl` 健康检查后再启用识图。

Museum Guide Agent 接入使用智控台现有的 OpenAI VLLM，无需新增 Provider 或数据库迁移：

1. 智控台【模型配置】→【视觉大语言模型】新增模型，接口类型选择 `OpenAI接口`。
2. `base_url` 填写 `https://<MUSEUM_AGENT_HOST>/v1`，`model_name` 填写 `museum-guide-vision`，`api_key` 填写 Museum Agent 当前有效密钥。
3. 在目标智能体【配置角色】中，将「视觉大语言模型(VLLM)」选为该模型并保存。
4. 清除 Redis 配置缓存并重启 server（见上文命令）。
5. 设备固件 ≥ 1.6.6，唤醒后说「请打开摄像头，说你看到了什么」，并查看 server 日志是否有 VLLM 报错。

`server.vision_explain` 始终填写本 xiaozhi-server 的 `/mcp/vision/explain`，不能填写 Museum Agent 地址。小智会把图片、问题、`device_id`、规范语言码和最近 Beacon ID 转发给 `museum-guide-vision`，Museum Agent 返回最终可播报文本。

KSZ 保留上游完整返回协议：MCP `initialize` 继续下发 `vision.url` 与 `vision.token`，官方固件通过 `file` 字段上传，服务端返回 `success`、`action` 与 `response`；同时兼容旧客户端的 `image` 字段。旧端无需修改即可继续使用完整返回，启用逐句播报需要下述可选适配。

KSZ 向 Agent 的语音与拍照请求统一传递 `session_id`，拍照增加 `image_id`、`image_seq` 和 `captured_at`，成功后供后续追问引用；视觉请求携带最近文字上下文。默认图片引用有效期 180 秒，换图、失败和重连受隔离保护。Agent 需配套实现共享图片缓存、指代解析与身份核验；字段、失效语义、开关和联调要求见[图片会话关联](vision-context.md)。

兼容模式的手动拍照由 KSZ 向原在线连接直推播报，顺序为 `tts:start → sentence_start → 音频帧 → tts:stop`。服务端先完成启动通知并设置播放状态，再提交语音；识别或启动期间换轮、打断、断线，或者出现待处理 MCP 调用时不追加旧结果。MCP 拍照仍沿用已有工具播报链路，不重复直推。此修复无需修改固件上传接口，也不要求启用视觉流式能力。

若“测试网页有声、固件按键无声”，先核对固件收到音频前是否有 `tts:start`；旧版 KSZ 手动直推缺少此通知，应重建并更新 server 后验证。HTTP `success=true` 仅说明识别成功，不保证音频已经送达设备；可使用测试器的严格播放模式检查启停顺序，再进行实机联调。

生产环境必须使用内网或 HTTPS 连接 Museum Agent。不要通过公网明文 HTTP 传输游客图片和 Bearer Token；曾出现在命令、日志或聊天记录中的密钥应立即轮换。

#### 视觉流式播报与客户端适配

流式链路为「图片 → VLM 正文增量 → 按句 TTS → 对应音频与字幕」，不再交给聊天 LLM 改写。服务端按 `。！？!?；;`、换行和英文句末句点分句，保留小数点，流结束时提交最后一段。字幕随对应音频发送，不按 HTTP 完整回答一次刷屏。

这不是 `.env` 中的 `stream` 开关。OpenAI 兼容 VLLM 流式请求使用 `stream:true`，目标 `museum-guide-vision` 或其他视觉服务必须支持 SSE 正文增量；如果目标服务仍缓存完整回答才输出，小智侧无法提前取得首句。首句延迟需在实际模型、网络与设备上验证。

仓库数字人页面已支持下列协议，并在摄像头预览增加「拍照识别」按钮。外部测试器、固件需同步适配后才能启用流式：

1. WebSocket `hello.features` 增加 `"vision_stream":true`，保留既有 `mcp` 等能力。
2. MCP 相机调用读取 `payload.params._meta.vision_request_id`；上传到 `vision.url` 时，将该值作为 multipart `request_id`，并设置 `delivery_mode=mcp`。原有 `question`、`file`/`image`、`Device-Id`、`Client-Id` 和 Bearer Token 保持不变。
3. 手动拍照每次生成新的 UUID，上传 `request_id` 和 `delivery_mode=push`。先发起新 HTTP 请求，由服务端取消旧识别；不要只中止旧上传而不发送新请求。
4. 上传请求最终仍返回 JSON，设备无需解析 SSE。保留返回的 `request_id` 与 `delivery`，MCP 调用仍按原 JSON-RPC `id` 回传结果；不能把完整 `response` 再送聊天 LLM 或本地 TTS。字幕、音频从现有设备 WebSocket 接收。

| `delivery_mode` | 用途 | 结果交付 |
| --- | --- | --- |
| `mcp` | 已关联的 MCP 拍照调用 | HTTP 未完成时即可逐句播报，最终 MCP 回执由服务端登记去重 |
| `push` | 手动拍照，使用新的请求 UUID | 向在线设备逐句推送字幕与音频 |
| `return` | 仅取完整结果 | 只返回 HTTP JSON，不推送 TTS |

`delivery:"streamed"` 表示结果已由服务端接管播报，失败提示也可能使用此标记；`delivery:"cancelled"` 表示请求已取消，回传对应 MCP 回执后静默结束。未声明能力、未携带新增参数的旧端继续走原完整返回路径；成功纯文本、顶层 JSON 与嵌套 `vision_analysis` 都可兼容。不要把整张图片的 Base64 再塞进 MCP 回执。

带请求编号的新链路中，新照片替换同设备旧照片；打断、断线会取消旧识别，迟到正文和回执不能恢复旧播报。视觉请求与 MCP 工具调用共用从请求创建起算的 **120 秒**截止时间，外层线程另留 2 秒用于取消清理，不增加模型生成预算。SSE 连续无数据仍有 30 秒读取超时，不等于整轮只能运行 30 秒。

首句前服务异常统一提示「视觉服务暂时不可用，请稍后再试。」；已有正文下发时仅补一次「识别中断了，请再拍一次。」。取消时不播失败提示，不自动重试 VLM；原始错误仅写服务端日志。

### 配置 Fun-ASR-Flash 远程识别

当前服务端已支持通义千问多模态 ASR。它把服务端收到的 PCM 音频转为 WAV 的 Base64 Data URI 发送，不需要公开音频文件地址。推荐在智控台【模型配置】→【语音识别模型】选择「Qwen3-ASR-Flash」，填写：

- `api_key`：百炼 API Key
- `base_url`：`https://maas.qianwenaiapi.com/api/v1/services/aigc/multimodal-generation/generation`
- `model_name`：`fun-asr-flash-2026-06-15`

官方预设 `ASR_Qwen3Flash` 的 `qwen3-asr-flash` 同样可用，保持原地址和模型名即可；只有切换 Fun-ASR-Flash 时才需改为上述值。KSZ 适配保留两种请求协议，云端等待采用异步 HTTP，并限制整次请求默认最多60秒，避免识别服务卡住时阻塞所有设备握手。实现位于 `patches/qwen-fun-asr.patch`，由 `Dockerfile-server` 在源码构建阶段检查并应用，上游工作区源码保持原样。

儿童、青年、专家等不同语言角色可共用现有 `ASR_Qwen3Flash`，无需增加韩语专用选项。连接打开音频通道时，Qwen/Fun ASR 按当前绑定角色为该连接设置识别语言：中英日韩分别为 `zh`、`en`、`ja`、`ko`；其他语种保留模型原设置。`qwen3-asr-flash` 发送 `parameters.asr_options.language`，Fun-ASR-Flash 发送 `parameters.language_hints`。公共模型配置、API Key 和其他连接均不受影响。

配置下发始终携带设备实际绑定的智能体名称，避免扩展属性缺失或残留旧名称时误用中文回复。更新镜像后，已有数据库可先备份相关模型、角色和设备属性，再在 `KSZ/` 执行以下迁移，将三个正式韩语角色的通用 OpenAI ASR 或旧韩语专用选项改为现有千问配置，清理无人引用的旧选项并补齐韩语设备属性。下面使用 MySQL `3307`、Redis `6379` 端口，须与实际部署一致：

```bash
docker compose exec -T xiaozhi-esp32-server-db sh -c \
  'MYSQL_PWD="$MYSQL_ROOT_PASSWORD" mysql -h127.0.0.1 -P3307 -uroot --default-character-set=utf8mb4' \
  < mysql-init/100-korean-asr.sql
docker compose exec xiaozhi-esp32-server-redis redis-cli DEL server:config model:data:ASR_Qwen3Flash_Korean
docker compose restart xiaozhi-esp32-server
```

模拟器使用正式角色时须关闭“测试智能体”；语言下拉框只选择目标，须点击“切换语言”，等待“已确认”及自动重连后才生效。`dev=true` 请求名称以“-测试”结尾的独立智能体，目标不存在会返回失败。

ASR HTTP 客户端在同一设备会话内跨轮复用，连接默认空闲保留300秒，建连超时20秒，设备断开时释放连接池。可在模型配置 JSON 中设置 `keepalive_expiry`、`connect_timeout`、`timeout`（均以秒计）；空闲保留时间受云端主动断开限制，不能保证连接持续存在，也不会自动发送保活识别请求。整次请求超时与连接空闲过期分别控制。

更新适配后，先在 `KSZ/` 重建服务端：

```bash
docker compose up -d --build xiaozhi-esp32-server
```

保存后，在【智能体】中把语音识别模型改为该模型。清理 Redis 配置并重启 server：

下面以 Redis 默认端口 `6379` 为例；若 `.env` 使用 `6380`，将命令改为 `redis-cli -p 6380 DEL server:config`。

```bash
docker compose exec xiaozhi-esp32-server-redis redis-cli DEL server:config
docker compose restart xiaozhi-esp32-server
```

不使用智控台时，在私有 `data/.config.yaml` 设置 `selected_module.ASR: Qwen3ASRFlash`，并在 `ASR.Qwen3ASRFlash` 填写 `type: qwen3_asr_flash`、`api_key`、上述 `base_url`、`model_name` 和 `output_dir: tmp/`。私有配置与密钥不提交到 Git。

也可直接修改数据库。将 `<API_KEY>` 换成真实密钥，禁止提交到 Git：

```bash
docker compose exec xiaozhi-esp32-server-db \
  mysql -uroot -p"${MYSQL_ROOT_PASSWORD:-123456}" xiaozhi_esp32_server -e "
  UPDATE ai_model_config
  SET config_json='{
    \"type\":\"qwen3_asr_flash\",
    \"api_key\":\"<API_KEY>\",
    \"base_url\":\"https://maas.qianwenaiapi.com/api/v1/services/aigc/multimodal-generation/generation\",
    \"model_name\":\"fun-asr-flash-2026-06-15\",
    \"output_dir\":\"tmp/\"
  }'
  WHERE id='ASR_Qwen3Flash';
  UPDATE ai_agent_template SET asr_model_id='ASR_Qwen3Flash';"
docker compose exec xiaozhi-esp32-server-redis redis-cli DEL server:config
docker compose restart xiaozhi-esp32-server
```

ASR 隔离回归会在临时目录应用同一构建补丁后加载 Provider，无需真实 API Key 或模型服务：

```bash
uv run --with httpx==0.28.1 python -m unittest discover -s KSZ/server/tests -p test_qwen_asr.py -v
```

接口说明见[通义千问 Fun-ASR-Flash HTTP API](https://help.aliyun.com/zh/model-studio/fun-asr-flash-recorded-speech-recognition-http-api)。如果使用的是自建 OpenAI 兼容 FunASR 服务，再选择「OpenAI 语音识别」并填写 `/v1/audio/transcriptions` 地址。

### 配置 OpenAI 兼容 LLM / SLM

在智控台中配置优先。直接写数据库时，用实际值替换 `<API_KEY>`、`<LLM_HOST>` 和 `<MODEL_NAME>`；不要将 API Key 提交到 Git：

```bash
docker compose exec xiaozhi-esp32-server-db \
  mysql -uroot -p"${MYSQL_ROOT_PASSWORD:-123456}" xiaozhi_esp32_server -e "
  UPDATE ai_model_config
  SET config_json='{
    \"type\":\"openai\",
    \"api_key\":\"<API_KEY>\",
    \"base_url\":\"http://<LLM_HOST>:15000/v1/\",
    \"model_name\":\"<MODEL_NAME>\",
    \"enable_thinking\":false
  }'
  WHERE id IN ('LLM_ChatGLMLLM', 'SLM_ChatGLMLLM');"
docker compose exec xiaozhi-esp32-server-redis redis-cli FLUSHALL
docker compose restart xiaozhi-esp32-server
```

智控台 OpenAI 模型配置提供“允许思考模式”开关，默认关闭。关闭时，Museum Guide Agent 请求会携带顶层 `enable_thinking: false`；阿里、DeepSeek、智谱、Moonshot 和火山等已知兼容服务使用各自的禁用参数；未知 OpenAI 兼容服务不附加厂商字段，避免 HTTP 400。打开开关仅取消 Xiaozhi 的禁用参数，由模型服务采用自身默认行为。

Xiaozhi 默认不再向真实会话注入“讲故事/拜拜”工具调用示例。只有兼容极小旧模型时，才在 `KSZ/data/.config.yaml` 中显式开启：

```yaml
tool_call_fewshot_enabled: true
```

`direct_answer` 虚拟工具仍然保留，用于降低支持函数调用的小模型误触发真实工具的概率。

测试模型网关连通性：

```bash
curl --request POST http://<LLM_HOST>:15000/v1/chat/completions \
  --header 'Content-Type: application/json' \
  --header "Authorization: Bearer <API_KEY>" \
  --data '{"model":"<MODEL_NAME>","messages":[{"role":"user","content":"连通性测试"}],"stream":false}'
```

## 数据库与设备属性

### 查询与维护用户令牌

查询用户令牌：

```bash
docker compose exec xiaozhi-esp32-server-db \
  mysql -uroot -p"${MYSQL_ROOT_PASSWORD:-123456}" xiaozhi_esp32_server -e "
  SELECT u.id, u.username, t.token, t.expire_date
  FROM sys_user_token t
  JOIN sys_user u ON u.id = t.user_id
  WHERE u.username='<USERNAME>';"
```

临时延长指定令牌的有效期：

```bash
docker compose exec xiaozhi-esp32-server-db \
  mysql -uroot -p"${MYSQL_ROOT_PASSWORD:-123456}" xiaozhi_esp32_server -e "
  UPDATE sys_user_token
  SET expire_date=DATE_ADD(NOW(), INTERVAL 12 HOUR)
  WHERE token='<TOKEN>';"
```

### 设备属性迁移

`ai_device_attribute` 已从 `attr_key`/`attr_value` 迁移为每设备一行：`language`、`last_beacon_id`、`agent_name`。相关脚本已登记到 Liquibase 主清单：

- `202607101600.sql`：列模式重建（`language`、`last_beacon_id`）
- `202607311534.sql`：新增 `agent_name` 并按 `ai_device.agent_id` 回填
- `202608131200.sql`：将旧 `*-test` 及 `VARCHAR(16)` 截断值清理为基础规范语言码

正常部署由 manager-api 启动时自动执行。若旧库仍为 key-value 结构且需手动迁移，先备份再执行：

```bash
mkdir -p backup
docker compose exec -T xiaozhi-esp32-server-db \
  mysqldump -uroot -p"${MYSQL_ROOT_PASSWORD:-123456}" xiaozhi_esp32_server ai_device_attribute \
  > backup/ai_device_attribute-$(date +%F-%H%M%S).sql

docker compose exec -T xiaozhi-esp32-server-db \
  mysql -uroot -p"${MYSQL_ROOT_PASSWORD:-123456}" xiaozhi_esp32_server \
  < ../main/manager-api/src/main/resources/db/changelog/202607101600.sql

docker compose exec -T xiaozhi-esp32-server-db \
  mysql -uroot -p"${MYSQL_ROOT_PASSWORD:-123456}" xiaozhi_esp32_server \
  < ../main/manager-api/src/main/resources/db/changelog/202607311534.sql
```

迁移后重建 web 并检查表结构：

```bash
docker compose up -d --build xiaozhi-esp32-server-web
docker compose exec xiaozhi-esp32-server-db \
  mysql -uroot -p"${MYSQL_ROOT_PASSWORD:-123456}" -D xiaozhi_esp32_server \
  -e "DESC ai_device_attribute;"
```

### 设备属性 API

```text
GET /xiaozhi/device/attribute/{deviceId}/entity
PUT /xiaozhi/device/attribute/{deviceId}/language
Body: en
PUT /xiaozhi/device/attribute/{deviceId}/last_beacon_id
Body: beacon-abc-123
```

兼容的通用接口仍可用：`GET /xiaozhi/device/attribute/{deviceId}` 与 `PUT /xiaozhi/device/attribute/{deviceId}/{attrKey}`。

### 设备固件自动升级

博物馆设备通过 HTTP `8002` 检查版本，管理端下发 HTTPS `8002` 固件下载地址。查看旧 4G 模组下载断连的诊断、上线配置和真机验收记录。[设备固件自动升级](docs/ota-upgrade.md)

### 首次 OTA 自动临时绑定

在智控台打开目标智能体的角色配置，从页面 URL 取得 `agentId`，填入 `KSZ/.env`。配置 ID 后，同名或改名均按 ID 绑定。

```dotenv
KSZ_OTA_AUTO_BIND_AGENT_ID=<智能体 ID>
```

ID 留空时按 `KSZ_OTA_AUTO_BIND_AGENT_NAME` 查找，默认值为 `儿童-韩语-测试`，名称须在此环境所有账号中唯一。设备归属于目标智能体的管理账号，两项均显式留空时恢复验证码绑定。指定目标不存在、名称匹配多条或目标没有所属账号时，首次 OTA 返回配置错误。

新设备首次访问现有 `POST /xiaozhi/ota/` 时，后台登记 MAC、硬件型号和固件版本，绑定临时智能体并同步设备属性中的智能体名称，然后直接返回连接配置，无需输入验证码或修改固件。首次上报须包含原有 `application.version`。自动登记设备默认关闭固件自动升级，避免登记时顺带触发刷机；后续可在设备管理中单独开启。

固件名取设备上报的 `board.name`。已有设备的板型与 OTA 上报一致时可补录空缺固件名。通过 Manage Web 的「固件型号映射」按环境、`board.type` 和 `board.name` 配置设备型号。小智首次连接及后台同步通过已有管理中心凭据获取型号，成功匹配后传给 Museum Agent。只部署旧版 Manage 时沿用设备同步。

模拟器板型固定为 `museum-guide-simulator`，Git 版本写在 `board.name`（固件名）。真机板型为 `ksz-traveler-esp32p4`。管理端只需这两条板型映射。`KSZ_SIMULATOR_OTA_ENABLED=true` 时，已登记的旧模拟器（`museum-guide-web-device` 或带版本后缀的板型）重连后更新为该板型，不改绑智能体。设备备注不要写进 `board.name`。

已登记设备保持当前归属，手动改绑后重连不会返回临时智能体；即使临时目标后来被改名或删除，也不影响已有设备获取连接配置。连接前携带 `language_change` 或 `profile_change` 时，先完成首次登记，再沿用现有按钮选择逻辑。同一 MAC 并发首次上报只创建一条登记，不覆盖同时完成的手动绑定。

从该环境的 `KSZ/` 目录重建管理端生效：

```bash
docker compose up -d --build xiaozhi-esp32-server-web
```

恢复验证码绑定时将两项配置留空，再重新创建管理端容器。删除设备登记后，下次 OTA 会重新按新设备分配。设备停用仍由后台权限控制。

### 蜂窝小区上报与读取

设备启动时向 `POST /xiaozhi/ota/` 上报，使用 `Device-Id` 请求头关联设备，蜂窝信息放在请求体的 `board.cell` 中：

```json
{"board":{"type":"ksz-traveler-esp32p4","cell":{"valid":1,"stat":1,"op":1,"mcc":"460","mnc":"00","act":7,"lac":10158,"cellid":88090510}}}
```

上述片段合并到原有 OTA 请求，继续携带 `application` 等字段。`mcc`、`mnc` 保留字符串及前导零，`lac`、`cellid` 使用长整数；兼容小区信息中的可选十六进制字符串 `tac`、`ci`。

最近一次明确携带 `cell` 的上报按设备保存在 Redis 中，有效期24小时；缺少 `cell` 时不覆盖或续期，`valid=0` 会更新为无效状态。查询结果中的 `reportedAt` 是服务端接收时间（Unix 毫秒），表示上报快照；未上报或已过期返回 `data: null`。日志记录 MAC 和 `board.cell`，缓存写入失败不会阻断 OTA。

使用设备所属用户的智控台登录令牌查询：

```bash
curl 'http://127.0.0.1:8002/xiaozhi/device/80:f1:b2:d4:ce:64/cell' \
  -H 'Authorization: Bearer <TOKEN>'
```

成功结果的 `data` 包含 `deviceId`、`boardType`、`reportedAt` 和原始 `cell`。接口仅允许设备所属用户读取，`valid`、`stat` 按设备原值返回。

改动由 `KSZ/Dockerfile-web` 应用补丁并覆盖 `KSZ/manager-api/src`。基站定位同时启用下节的数据库迁移；重建管理端后，设备下次 OTA 上报即可接收：

```bash
docker compose -f KSZ/compose.yml up -d --build xiaozhi-esp32-server-web
docker compose -f KSZ/compose.yml logs -f --tail=100 xiaozhi-esp32-server-web | rg '80:f1:b2:d4:ce:64.*board.cell'
```

### 基站定位、数据库缓存与城市兜底

小智使用设备实际的 `board.cell` 上报，向 `https://jiso.bbroot.com/api/cell/v1/index` 发送带 `mnc`、`lac` 和 `cellid` 的 GET 请求。在部署环境中设置 `KSZ_CELL_LOCATION_API_TOKEN`，管理端将它作为 `Authorization` 请求头的 Bearer 凭据。启用 `KSZ_CELL_LOCATION_ENABLED=1` 后构建并更新管理端。配置项见 `.env.example`。

管理端启动时由 Liquibase 创建 `ksz_device_location` 和 `ksz_cell_location_cache`。前者按设备保存最新 cell 上报、定位模式及配置城市，后者按 MCC、MNC、接入制式、LAC 和 Cell ID 保存基站结果。多个设备连接同一基站时共用结果，服务重启和断线重连不触发重复外部查询。基站缓存默认30天，设备上报默认24小时有效；缓存过期才重查，基站变化先查对应缓存。数据库中的查询租约避免并发重复请求，失败默认60秒后重试。旧 Redis 上报在首次解析时可导入 MySQL，Redis 故障不影响已持久化的有效上报。

Python 服务端每次连接时读取管理端位置，完成首次读取后每分钟检查一次更新。位置到达后更新现有 system 中的位置上下文，不新增历史消息；首次读取超时或失败且尚未取得城市时按未知位置处理。设备定位过期、无效或查询失败时使用该设备的配置城市，再使用显式配置的 `KSZ_LOCATION_DEFAULT_CITY`，均不回退到4G出口 IP。默认城市仅用于本地查询，不声称是实际定位；没有兜底城市时询问用户。没有 cell 上报、使用 `cell` 模式且未配置单设备城市的 WiFi 设备保留原 IP 定位。用户明确指定的查询城市始终优先。

`POST /xiaozhi/config/device-location` 使用小智现有 `server.secret` 服务间鉴权，Body 为 `{"deviceId":"80:f1:b2:d4:ce:64"}`。返回 `source`（`cell`、`fixed`、`default`、`unknown` 或 `ip`）、`city`、`position`、`locatedAt`、`expiresAt`、`cellReported`、`status` 和 `retryAt`；时间均为 Unix 毫秒。城市、位置状态和天气工具共用该结果。

设备连接时并行读取 management 场馆策略与基站定位，在 `hello` 完成前等待首次结果；基站读取最多等待10秒，失败后继续普通对话并在后台重试。绑定场馆名称、简介、业务编号与基站返回的地址、WGS84 坐标、覆盖半径、定位时间和有效期同时进入 Agent 的系统消息，普通问答无需等待信标。普通位置问答按接口地址回答到行政区、街道及附近道路，不主动播报定位来源、坐标和覆盖半径；用户追问详情时再提供。拍照请求复用当前连接的有效位置；每轮重新检查场馆授权和位置有效期。场馆绑定说明服务归属，具体楼层和展区仍以有效信标为准。

馆内 RAG 检索使用设备当前绑定的 `venue_context.code` 作为 `museum_id`，不能使用内部场馆 ID 或固定的旧默认代号。KSZ Agent 镜像按请求传递该 code，构建方法与 Agent 兼容参数见[新闻与联网检索](news-retrieval.md#agent-路由)。

同样鉴权的 `POST /xiaozhi/config/device-location/settings` 可保存单设备配置：

```json
{"deviceId":"80:f1:b2:d4:ce:64","mode":"cell","city":"深圳市"}
```

`cell` 表示优先基站定位、失败以 `city` 兜底；`fixed` 表示固定场馆城市且不调用基站 API；`disabled` 表示不调用基站 API并使用配置城市或未知位置。`fixed` 必须填写城市。关闭全局查询开关后，蜂窝设备仍遵循兜底规则。清空单设备城市传 `null`，显式传空字符串可禁用全局默认城市对该设备的兜底。模式和城市变更最迟一分钟作用于已连接会话。

当前按已确认的中国移动/联通 MCC/MNC 映射适配探数 `mnc=0/1`，注册状态仅接受 `stat=1/5` 且 `valid=1`；中国电信、其他国家或不支持的制式走配置兜底，不把 LTE MNC 误作电信 SID。`mcc/mnc` 保留原始字符串，API 参数按接口定义转换。返回坐标为 WGS84，`radius` 是基站覆盖半径，不能作为设备精确道路、楼层或房间定位；室内信标定位继续独立使用。移动设备应在小区变化时重新上报，避免持续使用开机位置。

### 记忆模式选择

智控台在智能体「记忆模式」旁提供「会话上下文轮数」，可填写 1–50 轮。每轮从用户提问开始，包含该轮回复和工具消息，当前提问计入轮数。留空沿用所选模型的原有行为，Agent 接管模式默认 20 轮。设备重连后应用配置。

本场景下设备端为公用硬件，用户选定智能体（语言）后通常会持续使用同一智能体完成一次完整服务，服务结束后再由后端归档对话记录。因此推荐以下配置：

```yaml
selected_module:
  Memory: nomem
```

理由：

- `nomem` 不在本地保存跨会话记忆，避免不同用户、不同智能体之间的上下文污染。
- 当前会话的 LLM 上下文由 `Dialogue` 自身维护，只要连接未断开，当前智能体的多轮对话即可连续。
- 服务结束后，由后端统一持久化完整对话 JSON，而不是让设备端或服务端维护长期记忆。

#### 聊天记录上报（默认进 MySQL）

当 `read_config_from_api` 启用且智控台开启聊天记录时，server 会在每轮 ASR/TTS 后自动把单条消息上报到 manager-api：

```text
POST /xiaozhi/agent/chat-history/report
```

数据最终落入 `ai_agent_chat_history`（MySQL）。`chat_history_conf` 控制上报粒度：

- `0`：不上报
- `1`：上报文本
- 旧配置 `2` 按 `1` 处理。KSZ 聊天记录仅保存文字。

该配置在智控台「聊天上报」中按智能体设置。

#### 完整对话 JSON 归档到 PostgreSQL

如果需要将一整轮服务的完整对话以 JSON 形式写入外部 PG 库（例如 `127.0.0.1:5432`），不建议改动现有逐条上报表，而是扩展一个独立归档流程：

1. 在 `core/connection.py` 的 `_save_and_close` 中，连接关闭前将 `self.dialogue.dialogue` 序列化为 JSON。
2. 使用 `asyncpg` 或同步 `psycopg2` 写入 PG 业务库：

```python
import json
import asyncpg

async def archive_dialogue_to_pg(device_id, session_id, agent_id, dialogue):
    records = [
        {"role": m.role, "content": m.content}
        for m in dialogue
        if m.role in ("user", "assistant", "system")
    ]
    conn = await asyncpg.connect("postgresql://user:pass@127.0.0.1:5432/db")
    await conn.execute(
        """
        INSERT INTO chat_archive (device_id, session_id, agent_id, dialogue_json, created_at)
        VALUES ($1, $2, $3, $4, now())
        """,
        device_id, session_id, agent_id, json.dumps(records, ensure_ascii=False)
    )
    await conn.close()
```

3. PG 表示例：

```sql
CREATE TABLE chat_archive (
    id BIGSERIAL PRIMARY KEY,
    device_id TEXT NOT NULL,
    session_id TEXT NOT NULL,
    agent_id TEXT,
    dialogue_json JSONB NOT NULL,
    created_at TIMESTAMPTZ DEFAULT now()
);
CREATE INDEX idx_chat_archive_session ON chat_archive(session_id);
CREATE INDEX idx_chat_archive_device ON chat_archive(device_id);
```

注意：

- 不要在 `nomem` 模式下启用 `mem_local_short` 或 `mem0ai`，否则记忆会按 `device_id` 共享，导致公用设备上的上下文串扰。
- 切换智能体（`agent_rebind`）会断开连接、清空当前 `Dialogue`，这是预期行为；PG 归档应在断连前完成。
- 如果希望服务端也按智能体维度区分，归档时务必带上 `agent_id`。

### 设备智能体换绑

设备不直连 manager-api。设备经 WebSocket 上报 `device_event` / `agent_rebind`，由 `xiaozhi-server` 使用 `server.secret` 调用：

```text
POST /xiaozhi/device/rebind
Authorization: Bearer <server.secret>
```

设备请求示例：

```json
{
  "type": "device_event",
  "event": "agent_rebind",
  "request_id": "req-001",
  "payload": {
    "current_agent_name": "导游A",
    "target_agent_name": "导游B",
    "confirm": true
  }
}
```

约束：

- `deviceId` 由 server 取当前连接 MAC，忽略设备自报身份。
- `current_agent_name` / `target_agent_name` 在设备所属用户范围内精确匹配 `ai_agent.agent_name`；目标不存在或重名均失败。
- `confirm` 必须为 `true`。
- 事务内按 `device_id + old_agent_id` 条件更新 `ai_device.agent_id`，同步 `ai_device_attribute.agent_name`，并回读三处确认后才返回成功。

成功响应（server → 设备）：

```json
{
  "type": "device_event_result",
  "event": "agent_rebind",
  "request_id": "req-001",
  "success": true,
  "data": {
    "deviceId": "aa:bb:cc:dd:ee:ff",
    "previousAgentName": "导游A",
    "agentName": "导游B",
    "confirmed": true,
    "reconnectRequired": true
  }
}
```

成功响应的 `reconnectRequired=true` 时 server 主动关闭 WebSocket；设备自动重连即可加载新智能体配置，无需关机重启。目标已是当前智能体时返回 `reconnectRequired=false` 并保持连接。失败时 `success=false` 且附带 `error`，连接保持。

KSZ 支持通过 `profile_change` 同时切换语言与角色：

```json
{
  "type": "device_event",
  "event": "profile_change",
  "request_id": "profile-001",
  "payload": {"language": "en", "role": "child", "dev": false}
}
```

`language` 仅接受 `zh-CN`、`en`、`ja`、`ko`，`role` 仅接受 `child`（儿童）、`youth`（青年）、`expert`（专家）；`dev` 为可选布尔值，默认 `false`。目标按 `<角色中文名>-<语言后缀>` 推导，`dev=true` 时追加 `-测试`，例如上述请求对应 `儿童-英语`。目标必须在设备所属用户下唯一存在，绑定与语言属性在同一事务更新。OTA 连接前请求也支持使用 `event=profile_change` 和相同 `payload`，在返回连接配置前完成选择。

仅切换角色时，可发送 `agent_rebind` 配合 `payload: {"role": "expert"}`，沿用当前语言和测试环境后缀；此形式不能与旧换绑字段 `current_agent_name`、`target_agent_name`、`confirm` 混用。

### 语言码约定

`payload.language` **大小写固定**，禁止 `zh-cn` / `ZH-CN` 等变体；manager-api、内部 HTTP 与 WebSocket 事件均按下表规范码精确校验并原样持久化、透传。

| 规范码 | 智能体名后缀 | 说明 |
|--------|--------------|------|
| `zh-CN` | 汉语 | 普通话 |
| `en` | 英语 | 英语 |
| `ja` | 日语 | 日语 |
| `ko` | 韩语 | 韩语 |
| `zh-CN-yue` | 粤语 | 粤语 |
| `zh-CN-sichuan` | 四川话 | 方言示例 |
| `zh-CN-shanghai` | 上海话 | 方言示例 |
| `zh-CN-minnan` | 闽南语 | 方言示例 |
| `zh-CN-shanxi` | 陕西话 | 方言示例 |

规则：

- `language` 始终使用表中的规范码，不允许追加 `-test`；测试智能体由同级布尔参数 `dev` 选择。
- `dev=true` 切换到 `<基名>-<语言后缀>-测试`，缺省或 `false` 切换到生产智能体。例如 `language=zh-CN-yue, dev=true` 对应 `小硕-粤语-测试`。
- 语种：`zh-CN` / `en` / `ja` / `ko`（语言小写或 `zh`，地区大写；与 BCP 47 常见写法一致）。
- 汉语方言：`zh-CN-{pinyin_of_region}`，地区拼音全小写、无声调，如 `zh-CN-sichuan`。
- 粤语固定为 `zh-CN-yue`（不写 `zh-HK` / `yue`）。
- 智能体命名必须为 `<基名>-<后缀>`，例如 `小硕-汉语`、`小硕-英语`、`小硕-粤语`、`小硕-日语`、`小硕-韩语`；换绑按后缀推导，同一基名下各语言智能体并存。

服务会根据当前智能体的任一已知语言后缀和目标语言码推导目标智能体，例如 `小硕-粤语` + `ja` → `小硕-日语`。
生产与测试智能体可双向切换，例如 `小硕-粤语-测试` + `language=en, dev=true` → `小硕-英语-测试`，`小硕-粤语-测试` + `language=en, dev=false` → `小硕-英语`。

### 语言切换（智能体切换路线）

KSZ 不走“按 `device_language` 强制翻译”路线（`agent-base-prompt.txt` 的 `output_language_directive` 段已移除），回复语言完全由当前绑定智能体自身的 `base_prompt` 决定。因此**语言切换 = 切换到对应语言的智能体**，复用上面的换绑流程。

设备希望首次 WebSocket 连接即使用目标智能体时，可把原有事件结构直接作为 OTA 请求体发送到 `POST /xiaozhi/ota/`。manager-api 会在生成 WebSocket 地址和 JWT 前完成换绑；此时尚未建立 WebSocket，因此无需先连接再断开：

```json
{
  "deviceId": "{{DEVICE_ID}}",
  "event": "language_change",
  "payload": { "language": "zh-CN", "dev": true },
  "timestamp": {{$timestamp}}
}
```

`Device-Id` 请求头仍为设备身份的权威值；请求体携带 `deviceId` 时必须与该请求头一致。OTA 的普通固件字段可与上述字段并存。重复提交同一目标是幂等的。若目标智能体不存在、重名或参数错误，OTA 响应包含 `error` 且不返回 WebSocket 配置，设备应修正配置后重试。

外部系统调用事件上报接口后，manager-api 先校验语言与目标智能体，再回调 xiaozhi-server 的 `/internal/device/language-change-v2`；server 调用 `/device/rebind`，在同一事务内完成智能体换绑及基础 `language` 持久化，随后断开设备连接。v2 端点用于在滚动升级时拒绝旧 server，避免 `dev` 被忽略后误绑生产智能体；旧内部端点仅保留用于兼容旧 manager-api，并会在新 server 内把历史 `*-test` 入参规范化为基础语言码。滚动发布须先升级 manager-api、再升级 xiaozhi-server：中间阶段 v2 回调会安全失败且不改库，待 server 升级后恢复：

```json
{
  "deviceId": "{{DEVICE_ID}}",
  "event": "language_change",
  "payload": { "language": "zh-CN-yue", "dev": true },
  "timestamp": {{$timestamp}}
}
```

HTTP 层恒为 `200`，业务成败看 JSON 的 `code`（`0` 成功，非 `0` 失败）。这是 manager-api 的 `Result` 约定，不是传输异常。`code=0` 表示语言已保存且换绑已在 server 侧执行（设备须在线）。

`server.internal_api`（参数字典）**必须**指向 xiaozhi-server 内部 HTTP，Host 网络 Docker 部署下为 `http://127.0.0.1:8004`（不要填 `8003`，那是 manager-api Java）；回调使用 `server.secret` 的 Bearer 鉴权。未配置或换绑失败时返回非零业务码，语言属性与设备绑定均保持原值。

设备也可直接通过 WebSocket 上报 `device_event` / `language_change`，效果相同。目标智能体始终由 `language` 与 `dev` 推导，设备传入的 `target_agent_name` 不会覆盖该规则：

```json
{
  "type": "device_event",
  "event": "language_change",
  "request_id": "lang-001",
  "payload": {
    "language": "zh-CN-yue",
    "dev": true,
    "current_agent_name": "小硕-英语"
  }
}
```

- 当前智能体名后缀须在「语言码约定」表中，否则无法推导目标智能体（例如 `小硕-英语` + `zh-CN-yue` → `小硕-粤语`）。
- `language` 持久化到设备属性；无论 `dev` 取值如何，数据库与下游 `extra_body.language` 都只使用原规范码，不写入 `-test`。
- 成功后 server 调用 `POST /xiaozhi/device/rebind` 换绑并主动断开，设备重连即加载新语言智能体。
- 失败（无法推导目标、智能体不存在/重名、设备离线、未配置 `server.internal_api`、未启用 manager-api 等）时业务 `code≠0` 或 WS `success=false`。
- manager-api 会在回调前校验同用户下的目标智能体。若上报 `language=zh-CN-yue, dev=true` 但 `小硕-粤语-测试` 不存在，返回 `code=10253`、`msg=需要名为小硕-粤语-测试的智能体`，语言属性和设备绑定保持不变。

`PUT /xiaozhi/device/attribute/{deviceId}/language` 仍可用，但仅写入 `language` 属性，**不会切换智能体也不会触发翻译**；切换语言请用上面的 `language_change` 事件或直接调用 `/device/rebind`。

### 信标位置语音导览

启用 management 联动时，首次有效定位默认讲解，同信标重复上报不重播；设 `KSZ_GUIDE_ANNOUNCE_ON_FIRST_BEACON=0` 可恢复首次只建立基准。联动模式的校验、有效期和新固件协议见[场馆与设备联动](guide-management.md)及[导览控制协议](guide-protocol.md)。

设备可通过 WebSocket 上报 `device_event` 的 `beacon_change`。信标以 MAC 地址作为 `beacon_mac.beacon_id` 传递；未启用 management 联动时，旧逻辑使用该 MAC 查询固定位置接口：

```json
{
  "type": "device_event",
  "event": "beacon_change",
  "beacon_mac": {
    "beacon_id": "DA:01:16:00:08:87",
    "rssi": -65
  },
  "timestamp": 1785223540
}
```

- `beacon_mac.beacon_id`：必填，蓝牙信标 MAC 地址，也是位置服务查询参数。
- `beacon_mac.rssi`：可选，随事件持久化，当前不参与服务端导览触发判断。
- `timestamp`：可选事件时间戳，用于事件记录。

未启用 management 联动的旧逻辑中，首个有效 MAC 仅建立当前位置上下文；同一设备后续上报不同 MAC 时，才会触发当前位置和附近展品的自动语音导览。原有 `payload.beacon_id` 报文仍兼容，但新接入设备应统一使用 `beacon_mac.beacon_id`。

位置查询接口：

```text
GET http://127.0.0.1:14000/api/v1/beacons/by-beacon-id/{beaconId}
```

接口响应至少应包含匹配的 `beacon_id`，以及 绑定位置名称 `place_name`（楼层 `floor` 和区域 `area` 可选）。例如：

```json
{
  "beacon_id": "jx-pxm-003",
  "floor": "2F",
  "area": "古代文明展厅",
  "place_name": "北墙 A12 展柜旁"
}
```

KSZ Compose 使用 Host 网络，故 `127.0.0.1:14000` 指向宿主机的位置服务。上述旧逻辑中首个信标仅建立当前位置；后续实际变更会自动发起“当前位置与附近展品”的对话，并沿用现有 TTS 输出。用户随后询问当前位置或附近展品时，会使用当前信标位置上下文。

位置服务在 2 秒内未响应、返回 404 或响应无效时，设备属性仍会持久化；自动播报仅提示已进入新区域，不会编造具体位置或展品。每个连接对成功结果缓存 60 秒，失败结果 5 秒后允许重试。

验证指定蓝牙 MAC 的位置接口：

```bash
curl --request GET \
  --url http://127.0.0.1:14000/api/v1/beacons/by-beacon-id/DA%3A01%3A16%3A00%3A08%3A87 \
  --header 'accept: application/json'
```

### 多段表情与 MiMo 动态语气

小米 MiMo 默认按句请求流式合成。服务端接收 24 kHz PCM16 音频块，按设备采样率转换后立即发出可播放的帧。开启音频文件保留时沿用模型配置中的文件格式。

在智控台【模型配置 → 语音合成 → 小米 MiMo → 修改】的「调用信息」中可设置默认音量。范围为 0–100，50 是原始音量，0 是静音，100 是两倍增益。智能体【高级设置】中已保存的音量优先，滑块的 0% 对应原始音量。服务端逐块处理流式 PCM，设备重连后使用保存的设置。

在智控台【模型配置 → 语音合成 → 小米 MiMo → 音色管理】点「新增」，填写音色名称与语种。填入 `Chloe` 或 `冰糖` 等官方音色编码时，声音描述用于调节预置音色的风格。编码留空并填写声音描述时，MiMo 使用 `mimo-v2.5-tts-voicedesign` 按描述生成音色。例如「年轻女声，亲切自然，语速稍快」。在角色配置中选择保存的音色后，让设备重连生效。[MiMo 音色与流式接口](https://mimo.mi.com/docs/zh-CN/quick-start/usage-guide/audio/speech-synthesis-v2.5)

普通短回答仍只使用一个句首 Emoji；较长回答允许在新情绪句段开头使用最多三个白名单 Emoji。服务端会移除朗读文本中的 Emoji，并在对应音频分句开始前向设备发送表情消息。双流式或不支持情绪上下文的 TTS 保持原合成参数，表情消息采用兼容回退路径。

MiMo 可把页面下发的基础风格与情绪描述组合为 user message，无需额外调用 LLM：

```yaml
TTS:
  MimoTTS:
    type: mimo
    style: "声音干练、清晰、专业，具有博物馆资深导览员的自信与从容。"
    emotion_style_enabled: true
    emotion_styles:
      joy: "声音轻快，带明显笑意，节奏活泼。"
      sad: "声音温和低沉，语速稍缓，避免夸张哭腔。"
      "😆": "笑意更明显，节奏更活泼。"
```

`emotion_styles` 支持两级覆盖：具体 Emoji 优先于情绪类别，未配置时回退内置描述。可用类别为 `neutral`、`warm`、`joy`、`sad`、`sleepy`、`angry`、`surprise`、`thinking`、`confident`。

以 `😆` 片段为例，MiMo 最终收到：

```json
[
  {"role":"user","content":"声音干练、清晰、专业，具有博物馆资深导览员的自信与从容。 当前片段的表达方式：笑意更明显，节奏更活泼。"},
  {"role":"assistant","content":"真的假的啦，这件事也太好笑了。"}
]
```

代码中的 `emotion_style_enabled` 默认值为关闭；管理后台迁移后的 MiMo 默认模型会显式开启。只有声明支持描述词的 Provider 才会消费动态情绪上下文，其他 TTS 会忽略该能力并继续使用原接口。

### 阿里百炼 Workspace TTS

智控台【模型配置】→【语音合成】→【阿里百炼（流式）】提供 `ws_url`。旧公有地址无需修改；业务空间按地域填写完整地址，其中 `<WorkspaceId>` 替换为真实业务空间 ID：

```text
wss://<WorkspaceId>.cn-beijing.maas.aliyuncs.com/api-ws/v1/inference
wss://<WorkspaceId>.ap-southeast-1.maas.aliyuncs.com/api-ws/v1/inference
```

该配置不读取 `.env`。保存后清除 Redis 配置缓存并重启 server。为避免 API Key 泄露，Provider 仅接受阿里云官方域名、`wss` 协议和 `/api-ws/v1/inference` 路径。

百炼合成任务在实际文本到达后才启动。「我看看。」使用独立短任务，文本发完即结束合成，视觉正文回来后再开新任务；两者仍属于同一设备对话轮次，提示结束不会提前发送整轮 `tts stop`。这可避免等待识图时把提示语任务空挂至供应商超时。

流式视觉正文也按完整句子分别结束百炼任务，句间等待与等待 MCP 回执时不保留活动合成任务；只有整轮 `LAST` 才触发设备停止。普通聊天的增量文本仍使用原连续合成路径。

若百炼返回 `task-failed`、1011 或连接关闭，服务端会使旧任务与连接失效，防止后续正文继续写入已关闭的连接。正文合成失败不自动重播已发送内容。此修改仅针对百炼任务生命周期，其他 TTS Provider 沿用各自接口。

### 百炼 CosyVoice 与 Qwen3-TTS

在 `KSZ/` 目录更新服务端和智控台，智控台启动时注册两个模型。各模型分别填写 API Key 后启用。

```bash
docker compose up -d --build xiaozhi-esp32-server-web xiaozhi-esp32-server
```

- 在【模型配置】→【语音合成】编辑「CosyVoice V3 Flash」，模型填 `cosyvoice-v3-flash`，WebSocket 地址填所在业务空间的 `/api-ws/v1/inference` 完整地址。`411` 可先核对音色是否属于所填模型，以及对应地域是否提供该音色。[CosyVoice 接入](https://help.aliyun.com/zh/model-studio/cosyvoice-websocket-api) [CosyVoice 音色](https://help.aliyun.com/zh/model-studio/cosyvoice-voice-list)
- 编辑「Qwen3-TTS 实时」，模型填 `qwen3-tts-flash-realtime`。北京地域填 `cn-beijing`，新加坡填 `ap-southeast-1`。填写 Workspace ID 后使用该业务空间的 `/api-ws/v1/realtime` 地址。[Qwen-TTS 接入](https://help.aliyun.com/zh/model-studio/realtime-websocket-python-sdk-qwen-tts-realtime) [Qwen-TTS 音色](https://help.aliyun.com/zh/model-studio/qwen-tts-voice-list)

在 Qwen3-TTS 实时的模型配置中可设置默认音量（0–100，默认 50）、语速和音调（0.5–2.0，默认 1.0）。智能体在角色配置的【高级设置】中保存的调节值优先，滑块的 0% 对应百炼标准值。参数随设备重连生效。

在所选模型的【音色管理】中填写音色名称、代码和语种。随后在智能体的角色配置中选择模型和该音色，保存后让设备重新连接。合成失败时，设备仍可显示回答文字，服务端日志会记录百炼返回的错误。

### 定向语音开发 WebSocket

开发控制端连接 `ws://<SERVER_HOST>:8000/dev/ws` 后，可查询在线设备，并向指定真实设备注入文本；目标设备会沿用原有 LLM、TTS 和 Opus 音频下发流程。

查询在线设备：

```json
{"action":"list_connections"}
```

按稳定的设备 MAC 播报：

```json
{
  "action":"speak",
  "target":{"device_id":"98:88:e0:6c:29:1c"},
  "text":"请介绍你当前附近的展品。"
}
```

按临时 TCP 对端地址播报：

```json
{
  "action":"speak",
  "target":{"peer_address":"113.87.144.31:61157"},
  "text":"请介绍你当前附近的展品。"
}
```

`peer_address` 的端口会在设备重连后变化，应优先使用 `device_id`。`/dev/ws` 不鉴权，仅可在受控内网使用；若服务暴露到公网，任何连接者都可向在线设备发起语音播报。

## MQTT 首期接入

可选 `mqtt` profile 将设备的 MQTT 控制消息和 UDP 音频桥接到现有 xiaozhi-server WebSocket。首期覆盖设备唤醒并建立会话后的语音、字幕表情、打断、语言换绑、信标导览、MCP 拍照、视觉流式及按 MAC 定向播报；不提供休眠自动唤醒、离线事件补发和设备互通电话功能。

固件须支持上游 MQTT+UDP 应用协议 v3、QoS 0，并能在 MQTT 通道发送既有 KSZ 事件。语言换绑后需处理 `goodbye`，重新发送 `hello` 建立会话。视觉流式还需实现本文的 `vision_stream`、`_meta.vision_request_id` 与 HTTP 上传约定；未适配的旧端继续使用原视觉返回方式。

### 构建与启动

在 `KSZ/.env` 中补齐 `.env.example` 的 MQTT 配置：

| 环境变量 | 填写要求 |
| --- | --- |
| `MQTT_PUBLIC_HOST` | 设备可访问的服务器 IPv4 或域名，不带协议和端口 |
| `MQTT_PORT` | MQTT TCP 端口，默认 `1883` |
| `MQTT_UDP_PORT` | 音频 UDP 端口，默认 `8884` |
| `MQTT_API_PORT` | 管理 API 宿主机端口，默认 `8007`，只监听宿主机回环地址 |
| `MQTT_SIGNATURE_KEY` | 与智控台 `server.mqtt_signature_key` 一致 |
| `MQTT_SERVER_SECRET` | 与智控台 `server.secret` 一致 |
| `MQTT_CHAT_SERVER` | 默认 `ws://host.docker.internal:8000/xiaozhi/v1/?from=mqtt_gateway` |

签名密钥至少 8 位，包含大小写字母，不能包含上游禁止的弱密码片段 `test`、`1234`、`admin`、`password`、`qwerty`、`xiaozhi`。两种密钥各有用途，不要互相替代。配置缺失时网关会在监听端口前退出；普通 Compose 启动不要求配置 MQTT。

先确保现有 server/web 已正常运行，再启动网关：

```bash
cd /apps/xiaozhi-esp32-server/KSZ
docker compose --profile mqtt build xiaozhi-mqtt-gateway
docker compose --profile mqtt up -d xiaozhi-mqtt-gateway
docker compose --profile mqtt ps xiaozhi-mqtt-gateway
docker compose --profile mqtt logs --tail=100 xiaozhi-mqtt-gateway
```

生产默认：网关独立使用 Bridge 网络，其余服务使用 Host 网络。网关通过 Docker 的 `host-gateway` 访问宿主机 `8000`；宿主机防火墙须允许该容器访问服务端。设备网络须可达 MQTT TCP 和音频 UDP 端口；仅 HTTP 反向代理不能承载这两个入口。Host 网络下智控台访问管理 API 用 `127.0.0.1:<MQTT_API_PORT>`。当前生产网关容器名为 `xiaozhi-esp32-server-mqtt-prob`。

`compose.dev.yml` 的 ksz-dev 把 web、server、网关放在同一 Bridge（`ksz-dev_default`）。智控台必须填网关容器名和容器内端口 `8007`，不能填宿主机映射 `127.0.0.1:28007`。当前开发网关容器名为 `xiaozhi-exp32-server-mqtt-dev`。

镜像固定使用上游 [xiaozhi-mqtt-gateway](https://github.com/xinnan-tech/xiaozhi-mqtt-gateway/tree/93f026ad3a9a5572c9cf6ce651dd8fcf46fd2419) 提交 `93f026ad3a9a5572c9cf6ce651dd8fcf46fd2419`，校验源码归档 SHA256，通过 `npm ci` 使用提交的依赖锁。`qs` 使用兼容修复版本覆盖。构建文件、依赖及补丁均位于 `mqtt/`；升级网关时须同步更新提交、校验和、补丁及锁文件，并重新运行协议测试。

若本机 Docker Hub 镜像代理不可用，可通过构建参数指定可访问的 Node 镜像仓库，例如：

```bash
docker compose --profile mqtt build \
  --build-arg NODE_REGISTRY=public.ecr.aws/docker/library xiaozhi-mqtt-gateway
```

### 智控台参数与 OTA

`.env` 只配置网关，不会自动写入数据库。通过智控台【参数管理】设置：

| 系统参数 | 值 |
| --- | --- |
| `server.mqtt_gateway` | `<MQTT_PUBLIC_HOST>:<MQTT_PORT>` |
| `server.mqtt_signature_key` | 与网关 `MQTT_SIGNATURE_KEY` 完全一致 |
| `server.udp_gateway` | `<MQTT_PUBLIC_HOST>:<MQTT_UDP_PORT>` |
| `server.mqtt_manager_api` | 生产 Host：`127.0.0.1:<MQTT_API_PORT>`。ksz-dev：`xiaozhi-exp32-server-mqtt-dev:8007` |

保留 `server.websocket` 和 `server.ota`；`server.internal_api` 仍为 KSZ 的 `http://127.0.0.1:8004`。视觉 `vision.url` 必须可被设备访问，不能使用网关内部地址 `host.docker.internal`；图片仍直接上传 HTTP 视觉接口，音频和字幕经网关返回。

这些 OTA 参数是全局配置，首期不提供按设备灰度。应先在测试环境启用，记录原参数值。保存后清理配置缓存、重启 server，再让测试设备重新获取 OTA。下面清缓存命令适用于默认 Redis 端口 `6379`；如果 `.env` 配置了 `REDIS_PORT=6380`，需使用 `redis-cli -p 6380 DEL server:config`。Compose 会读取 `.env`，直接执行的 `redis-cli` 不会自动读取其中的端口：

```bash
docker compose exec xiaozhi-esp32-server-redis redis-cli DEL server:config
docker compose restart xiaozhi-esp32-server
```

可用 Node.js 22 执行 OTA 检查，指定专用测试 MAC：

```bash
node mqtt/verify-ota.cjs http://<HOST_IP>:8002/xiaozhi/ota/ aa:bb:cc:dd:ee:ff
```

该命令会提交真实 OTA 请求，可能更新测试设备连接信息或产生激活码；不会切换语言、连接 MQTT 或播放语音。检查设备身份、主题、凭据及 WebSocket 回退地址，只输出检查结果，不输出密码。若进程环境提供 `MQTT_SIGNATURE_KEY`，还会校验 OTA 密码签名；脚本不自动读取 `.env`。

### 兼容行为与验收

`mqtt/ksz.patch` 让 MCP 初始化、工具发现和调用直接经过 KSZ 会话，避免网关提前缓存尚未配置视觉能力的工具列表；保留服务端下发的设备专属 `vision.url/token`。补丁还限定使用现有 OTA 生成的签名身份，认证完成才返回成功，并在 MQTT 断开时关闭后端会话。重新建立会话后，设备需重新发送 UDP 数据建立音频回程地址。

每次设备发送 `listen stop` 时，网关日志输出 `上行音频统计`。`收到` 是本轮停止前到达网关并转发的帧数，`序列跨度` 是设备 UDP 序列号前进量，`缺失` 是跨度内未到达的帧数。60 ms 音频一秒约 16.7 帧；若设备端已发送帧数明显更高，且网关 `缺失` 大于零，丢包发生在设备至网关的公网 UDP 路径。

单次请求可用 `python KSZ/scripts/request_latency.py logs --query '今天天气怎么样？'` 分析（在仓库根目录执行）。脚本也支持原生 MQTT+UDP 请求、文本/音频输入、可选设备 MCP、天气/新闻场景及 JSON 输出，按 ASR、RAG、各轮模型、工具执行和首音频拆分耗时；安装、命令与本次测量结论见[请求延时诊断](request-latency.md)。

支持末序列扩展的模拟设备会在 `listen stop` 中声明已发送的 UDP 末序列，网关等该序列到达后再向 Xiaozhi 服务端结束本轮识别，最长等待 3 秒。普通设备未声明末序列时，网关至少等待 500ms，并在 UDP 连续静默 300ms 后结束。服务端手动拾音直接按 WebSocket 接收顺序累计 PCM，避免异步 VAD 队列尚未清空时提前提交 ASR；日志中的 `ASR输入音频` 可核对最终 WAV 时长。

仅保持 MQTT 连接时，不代表存在 KSZ 活动会话。没有会话时信标事件不转发、定向播报不可用；首期不缓存这些事件。按 MAC 定位设备，服务端显示的 TCP 对端地址属于网关。

构建后运行隔离协议测试，无需模型、数据库或真实设备，不发布宿主机端口：

```bash
docker run --rm --network none \
  --mount type=bind,source="$PWD/mqtt/tests",target=/app/tests,readonly \
  --entrypoint node "$(docker compose --profile mqtt config --images xiaozhi-mqtt-gateway)" \
  --test tests/gateway.test.cjs
```

该测试使用真实网关进程、模拟设备和模拟后端，验证鉴权、MCP 视觉能力与工具列表、事件回执、双向 UDP 音频、会话重建和断线清理。健康检查只确认 MQTT/管理 API 进程可用，不证明设备端 UDP 或模型链路可用。

真机上线前须完成以下验收，不能用模拟测试代替：

- 普通对话、连续播报、字幕表情同步、语音打断；拔网线或重启网关后恢复。
- 信标变化后属性落库、位置上下文进入 Agent，并只播报一次。
- 切换语言及 `dev` 测试智能体后收到结果和 `goodbye`，重新 `hello` 后使用新智能体；目标不存在时保留原绑定。
- MCP 拍照及手动上传均正常识别、流式播报；重复拍照、打断、断线后的旧结果不再播放。
- 活动会话中按 MAC 定向播报；未唤醒时不误报可播报；UDP 被阻断时不以 MQTT 连接成功判断语音成功。
- 原 WebSocket 设备连接和 OTA 连接前语言切换仍正常。

回退时先恢复原 MQTT 系统参数（原本未配置则恢复字符串 `null`，包括管理 API 参数），清除 `server:config` 缓存并重启 server，让设备重新获取 OTA 并确认改回 WebSocket，再停止网关：

```bash
docker compose --profile mqtt stop xiaozhi-mqtt-gateway
```

如果固件持久化 MQTT 配置，需按固件流程清除旧配置或切换协议；仅停止网关不构成设备侧回退。

## MCP 配置

外部 MCP 服务配置文件为 `data/.mcp_server_settings.json`；示例见 `../main/xiaozhi-server/mcp_server_settings.json`。支持 `stdio`、`sse`、`streamable-http` 三种传输方式。修改后重启 server：

```bash
docker compose restart xiaozhi-esp32-server
```

项目参考文档：

- [MCP 接入点部署](../docs/mcp-endpoint-enable.md)
- [MCP 接入点使用](../docs/mcp-endpoint-integration.md)
- [视觉模型 MCP 集成](../docs/mcp-vision-integration.md)（KSZ Host 部署请将文档中 **8003** 改为 **8004**）
- [通过 MCP 获取设备信息](../docs/mcp-get-device-info.md)

### 视觉语言与超时对齐

KSZ 服务镜像构建时应用 `patches/vision-language-timeout.patch`。拍照等待、失败与识别中断提示均按绑定智能体语言选择中英日韩文，未知语言回退中文；普通聊天仍由角色 prompt 决定语言。视觉会话总上限为 120 秒，HTTP 与拍照 MCP 等待使用会话剩余预算，用户打断和断线仍会取消结果投递。

配套 Museum Guide Agent 使用 `VISION_REQUEST_TIMEOUT=120` 与 `VISION_TOTAL_TIMEOUT=120`，图像分析、检索和回答共享总预算；前者仅限制单次图像分析，实际等待不超过剩余总预算。

三个儿童角色的历史中文回复指令可用 `python KSZ/scripts/align_child_languages.py` 预览修正；增加 `--apply --backup /安全目录/child-prompts.json` 才写入，备份文件以 0600 权限创建。整批更新使用事务和原值校验，并只替换对应语言指令。恢复使用 `--apply --rollback /安全目录/child-prompts.json`，若原值已被他人修改则整批回滚。设备重连后加载新 prompt。

回归测试需先在隔离目录应用构建补丁，再运行上游视觉测试与 `KSZ/server/tests`；不要将补丁应用到工作区的上游源码。

### 相机完整句子的 TTS 提交

`patches/vision-complete-tts.patch` 配合 `server/ksz_guide/tts.py`，让拍照等待词和已分好的视觉正文以完整句子提交给采用通用文本队列的 TTS（包括 MiMo）。通用分句器原先不识别英文句号，英文等待词会一直缓冲，并与后续正文合并到整轮结束才合成。KSZ 标记让这些完整句子立即进入合成队列，不需要额外追加标点或提前结束整个播报；已有原生完整句子接口的流式 Provider 继续使用自身实现。普通聊天的增量分句由下面的多语言补丁处理。

补丁通过 `KSZ/Dockerfile-server` 在语言和超时补丁后检查并应用，不直接改写工作区的上游文件。回归覆盖真实 MiMo 队列、英文和韩文句末、手动及 MCP 视觉路径、取消、旧轮次过滤和原生流式 TTS。

诊断时需分别检查视觉完成、TTS 合成和客户端连接：HTTP `delivery=streamed` 只表示结果已交给服务端播报。模拟器新版本会在 hello 中携带 `tts_sentence_audio_timeout=true`，页面记录 Python 实际运行的源码指纹和超时策略；发生回退时的诊断包含 TTS 状态和 UDP 计数。仅拉取文件或刷新页面不会更新已经运行的 Python 桥接进程。

### KSZ 多语言提示词与分句

`patches/ksz-prompt.patch` 在 KSZ 镜像构建时接入 `server/ksz_guide/agent-base-prompt.txt`，替代默认基础模板。管理端保存的角色设定仍是身份、专业程度与语气的来源；基础模板只补充开放问答、事实边界、语音格式和工具调用规则，移除默认活泼人设、中文口头语、强制追问及无关上下文。已显式配置其他 `prompt_template` 路径时保留该模板。

`server/ksz_guide/prompt.py` 为快速初始化和增强提示词统一附加语言规则，同时对齐发送给 Museum Guide Agent 的 `language` 参数。语言按当前绑定智能体名称后缀、设备扩展属性 `language`、连接语言依次确定，最终回退 `zh-CN`；不根据游客的 ASR 文本或 TTS 音色猜测语言。游客换用其他语言提问不会修改绑定语言，显式翻译请求允许译文使用目标语言。角色与语言切换继续走智能体换绑流程。

助手以当前设备的可信位置回答“我在哪、你在哪里”，保留角色名称与语气，不虚构感知或设备动作。位置口播只使用行政区、街道、附近道路或有效信标对应的楼层与展区；完整定位字段保留在结构化请求中，模型文字上下文不包含坐标或覆盖半径。询问定位方式时使用“通过 AI 综合计算得到位置信息”的说明。未核验的场馆、产品细节引导咨询现场工作人员，不解释资料或证据不足；已有答案不机械追加该提示。公司名称逐字沿用后台场馆配置，配置拼写错误应修正数据，不能依靠模型猜测纠错。需配套 Agent 的四语事实边界与视觉回答规则；排查实例见 [设备身份与品牌纠错](device-identity.md)。

`patches/multilingual-sentences.patch` 接入 `server/ksz_guide/sentences.py`，供通用 TTS 文本队列和视觉 SSE 共用。每轮 TTS 收到 `FIRST` 时固定当前语言，视觉请求使用该请求解析出的语言：中文及方言、英文、日文、韩文分别选择标点规则，同时兼容混用的句末标点。多句一起到达时逐句处理，不再合并到最后一个同类标点；英文与韩文句号可在整轮结束前触发合成。

分句器保护小数、版本号、域名和常见英文缩写；ASCII 句点处于增量末尾时等待后续字符或流结束，以免将下一块中的小数部分误切开。中文、日文、韩文、英文分别在累计至少 12、8、20、40 个字符后的本语言逗号处分段，括号内枚举及数字分组不切开；英文和韩文超过 120、60 个字符时也可在词间空格处分段，不截断单词，中日文不按字数强切。完整相机等待词仍即时提交，普通聊天首句保留按逗号提前合成的行为。打断、断线和旧轮次消息不会继续播报剩余句子。原生流式 Provider 的供应商内部分句仍由该 Provider 控制。

回归测试位于 `server/tests/test_prompt_policy.py` 和 `server/tests/test_multilingual_sentences.py`，覆盖四语逐字符/多句增量、缩写与数字跨块、语言换绑、打断、断线及情绪切换。Museum Guide Agent 的配套修改移除追加上下文中的冲突人设，并在下游 Tools 推理载荷末尾按请求语言补充简短系统提醒；提醒不写入对话历史，也不改变工具结果轮的判定或原始工具消息顺序。提示词不能保证模型对所有输入绝不偏离，需结合真实模型验证语言遵循情况。

视觉链路规划、直接回答模式与拍照延迟基线见 [视觉路线](vision-roadmap.md)。Agent 使用 `VISION_ANSWER_MODE=direct`（默认）由 VLM 直接流式回答，`structured` 恢复原两阶段流程；更改 Agent 配置后需重新创建对应容器。

### 新闻与联网检索

新闻播报默认先访问配置主源，失败才切换 RSS；用户指定来源或类别时严格遵守，不混入其他新闻。娱乐圈等话题新闻及具体事件的最新进展使用联网搜索，工具描述兼容旧模板配置并按连接隔离。Embedding 负责首层意图分类，Agent 只保留工具协议和工具结果续答，不再按关键词强制追加搜索。小智与实际使用的 Agent 实例均需更新；配置、两端构建与验收结果见[新闻与联网检索](news-retrieval.md)。

智控台的“编辑功能”中新增“元宝搜索”插件，使用腾讯云元宝搜索 `SearchPro` 的 TC3 签名接口。勾选插件后填写 `Secret ID` 和 `Secret Key`，临时凭证可填写 `Token`；`返回数量` 默认 5，接口不需要 Region。配置保存后重新建立设备连接即可生效。密钥只填写在管理端插件配置中，不写入 KSZ 源码。

韩语可使用独立的 `ASR_Qwen3Flash_Korean`（“Qwen3Flash韩语专用”）配置：复制现有千问 API 地址、密钥和模型参数，在配置 JSON 中增加 `"language": "ko"`，再让儿童、青年、专家三个韩语智能体选择该语音识别模型。`qwen3-asr-flash` 会将其发送为 `parameters.asr_options.language: ko`；Fun-ASR-Flash 对应 `parameters.language_hints: [ko]`。当前表单未展示独立语言字段，需要在模型配置 JSON 中维护。指定语种适合固定韩语输入，混合语言输入应使用自动识别配置。
