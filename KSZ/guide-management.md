# 场馆、设备与信标联动

资产配置统一在 `museum_guide_management` 的 `/admin/` 管理。小智保留设备激活、用户和智能体绑定，通过 management 的集成 API 获取导览策略。

## 部署

先升级 management、执行迁移、构建管理页面并创建管理员，按其 README 操作。既有信标的 MAC 必须是有效蓝牙地址，迁移会拒绝非法值或规范化冲突，不会猜测或删除资产。

在 `KSZ/.env` 配置：

```dotenv
KSZ_GUIDE_ENABLED=1
KSZ_GUIDE_PRESENCE_ENABLED=1
KSZ_MANAGEMENT_API_URL=http://127.0.0.1:14000/api/v1/integration
KSZ_MANAGEMENT_API_TOKEN=<与management的INTEGRATION_API_KEY一致>
KSZ_GUIDE_CONTROL_URL=http://host.docker.internal:8004/internal/ksz/guide/control
KSZ_GUIDE_CONTROL_TOKEN=<单独生成的至少32字符令牌>
```

两个令牌使用不同的随机值。management 的服务凭据不能供浏览器或固件使用。控制令牌只用于 MQTT 网关调用小智 HTTP 服务。KSZ Host 部署的 HTTP 端口为 `8004`，`8003` 是 Java manager-api。

```bash
docker compose --env-file .env --profile mqtt up -d --build xiaozhi-esp32-server xiaozhi-mqtt-gateway
```

此命令是部署操作，会重启对应服务。仓库默认 `KSZ_GUIDE_ENABLED=0`，便于先完成资产登记及固件联调后再启用。启用时不得关闭现有设备接入鉴权。源码运行时将 `KSZ/server` 加入 `PYTHONPATH`；专用 Dockerfile 已打包 `ksz_guide`。

仅同步设备在线状态时，设置 `KSZ_GUIDE_PRESENCE_ENABLED=1`、`KSZ_GUIDE_ENABLED=0`。开启导览会同时开启在线同步。两种模式均需配置上述服务地址和令牌；management 还需设置 `REDIS_URL`。管理端在容器中访问宿主机 Redis 时使用 `host.docker.internal` 和实际 Redis 端口，例如 `redis://host.docker.internal:6380/2`。

更新源码后必须重新构建 server 和 MQTT 网关镜像；单独 `restart` 不会更新代码或容器环境变量。management 修改环境变量后也需要通过其 Compose 重新创建 API 容器。

## 设备版本与环境

启用导览或在线状态同步时必须设置 `KSZ_DEVICE_ENVIRONMENT`：普通实例使用 `museum`，展厅实例使用 `showroom`。该标识由服务端配置，不读取设备自报值或推断固件版本后缀。管理端先执行最新数据库迁移，再升级本实例的 manager-api 和 Python server，并重新创建 server 容器使环境变量生效。

新增 `POST /xiaozhi/config/device-metadata` 批量读取接口，沿用 `/config/**` 的 `server.secret` 鉴权；请求为 `{"deviceIds":["AA:BB:CC:DD:EE:FF"]}`，每批1～100台。响应 `data` 仅包含 `device_mac`、`model`、`firmware_version`，来源为 OTA 已保存的设备记录，未知设备不返回，不暴露用户或智能体配置。

设备认证连接后同步实际版本，在线设备每30秒重新读取并同步，包括 MQTT 待机。该更新独立于首次注册缓存，无需固件新增报文；短暂失败保留管理端已知版本，之后自动重试，空值不清除已知版本。

管理端首次收到有效环境后固定设备归属。不同环境或缺失环境的元数据和运行态写入会在 `conflicts` 中逐设备返回原因并写入日志，保留原信息，同批其他设备继续处理。需要切换时，在管理页“设备管理”点击“迁移环境”，填写原因并确认，同时配置目标环境固件；保留资产、场馆与用途配置，新环境重新上报版本和运行态。此校验保护管理数据，接入仍沿用固件现有分流。

## 共享设备名称

升级导览后台并执行迁移后，在各小智环境复用 `KSZ_MANAGEMENT_API_URL`、`KSZ_MANAGEMENT_API_TOKEN` 和 `KSZ_DEVICE_ENVIRONMENT`。将 `KSZ_MANAGEMENT_ADMIN_URL` 设为浏览器可访问的导览后台入口，包含 `/admin/`。

首次升级时，在每个小智环境用已有 MySQL 连接导出设备别名。使用 MySQL 客户端的 `--batch --raw --skip-column-names` 选项，并将查询结果通过标准输入交给 `python3 KSZ/scripts/import_device_names.py`。在运行脚本的环境中设置上述服务连接变量。

```sql
SELECT JSON_OBJECT('device_mac', mac_address, 'name', alias)
FROM ai_device
WHERE REPLACE(REPLACE(TRIM(mac_address), ':', ''), '-', '') REGEXP '^[0-9A-Fa-f]{12}$'
ORDER BY id;
```

导入包含离线设备，以 MAC 和已登记的归属环境匹配。首次采用小智非空别名，空别名保留导览名称。脚本可重跑，已接管的名称保留当前值。完成后，用 KSZ Compose 重建小智管理网页和 API 的镜像。新关联设备在智控台首次加载时按同样规则初始化。

## 信标讲解规则

扫描、上报/保活和讲解规则统一在 management 管理页“信标配置”，与其持久化目录中的 `config.toml` 双向同步。小智复用 `KSZ_MANAGEMENT_API_URL` 和服务令牌读取 `GET /beacon-config`，每 5 秒按版本热更新；管理端读取失败或返回无效数据时保留本进程最近有效配置，不延长设备授权租期。配置变化后立即批量刷新在线设备策略，设备下次上报时取得新版并重新确认；设备扫描/保活频率须由支持这些字段的固件实际应用。

`KSZ/.env` 中的连接开关、地址和密钥仍在启动时读取；下列讲解参数及环境模板只作尚未取得管理端配置时的回退，管理端有效配置优先。布尔开关使用 `0/1`，时间单位为毫秒；默认值如下：

| 配置 | 默认值 | 作用 |
| --- | --- | --- |
| `KSZ_GUIDE_ENABLED` | `0` | management 导览联动总开关，启用前须配置服务地址和令牌 |
| `KSZ_GUIDE_PRESENCE_ENABLED` | `0` | 导览关闭时仍可独立同步设备在线状态 |
| `KSZ_GUIDE_AUTO_ANNOUNCE_ENABLED` | `1` | 自动讲解总开关；设为 `0` 时仍更新可信位置，可供文字和视觉使用 |
| `KSZ_GUIDE_ANNOUNCE_ON_FIRST_BEACON` | `1` | 首次有效信标默认讲解；设为 `0` 时只建立基准 |
| `KSZ_GUIDE_INTERRUPT_ON_BEACON_CHANGE` | `1` | 默认允许在冷却结束后打断旧信标讲解；`0` 等待旧讲解结束，用户交互仍优先 |
| `KSZ_GUIDE_MIN_ANNOUNCE_INTERVAL_MS` | `15000` | 两次自动讲解的最小间隔，`0` 关闭冷却 |
| `KSZ_GUIDE_SAME_BEACON_COOLDOWN_MS` | `60000` | 同设备、同位置的重复讲解间隔，位置内成员共享；`0` 关闭此项冷却 |
| `KSZ_GUIDE_POSITION_TTL_MS` | `15000` | 最后一次有效信标确认后的可信位置有效期，必须大于 `0` |
| `KSZ_GUIDE_PENDING_TTL_MS` | `15000` | 信标变化后待播任务的有效期，必须大于 `0` |
| `KSZ_GUIDE_USER_QUIET_MS` | `15000` | `listen stop/detect` 后的额外静默时间，`0` 关闭额外静默 |
| 位置开场模板 | `server/ksz_guide/guide-templates.yaml` | 四语固定开场，环境变量 `KSZ_GUIDE_LOCATION_TEMPLATE_*` 可临时覆盖 |

自动讲解需同时满足全局开关、设备策略 `auto_announce` 和资产授权；用户正在录音、对话或使用视觉时仍优先处理用户交互。管理端配置版本参与策略及校验摘要，不修改资产目录版本。服务端运行报告的 `config_revision` 表示已读取的全局版本，设备管理中的固件策略确认表示协议确认状态；旧固件可能忽略未知字段，仍须实际验证设备周期。

每次有效信标上报均可直接确认位置，不再按绑定数量区分触发模式。同一位置重复上报或成员切换不重播。位置切换不会清空最小播报间隔；同位置在重复讲解间隔内返回时只更新位置、不创建待播任务，到期也不会自动补播。两项间隔均从发起讲解时计时，不代表设备已播放完成。失位、策略版本变化和同一服务进程内的语音重连不会清除近期播报记录，服务重启后记录重建。

默认允许信标切换打断旧讲解，但须先满足最小播报间隔、同位置重复讲解间隔及用户交互优先等条件，最新待播任务也须仍有效。冷却期间继续旧讲解，位置立即更新，只保留最新有效信标的待播任务；设为 `0` 时等待旧讲解结束。用户打断、失位及授权失效仍会取消旧任务。首次播报开关也适用于服务重启或策略重置后重新建立基准，仍受重复讲解间隔限制。位置有效期应覆盖固件位置心跳间隔；待播任务即使因冷却或用户交互等待，也不会延长到期时间。时间参数最大为 `86400000`（24 小时），非法开关、负数或不合法的有效期会在启动时明确报错。

服务端统一使用单信标触发：一个位置即使绑定多枚信标，收到其中任意一枚有效信标也可触发一次讲解，不等待第二枚信标、不要求成员跳变或确认时间窗。管理端保留场馆、区域、位置及信标绑定，用于位置名称、资产查看和同位置防重；无需删除多余成员或重新绑定已有资产。

同位置成员共享讲解防重和默认60秒重复讲解间隔。持续同位置成员切换不重复讲解；其他位置已启动讲解后才允许返回重新触发，仍受冷却限制。不同位置即使属于同一区域也独立识别。固件继续负责稳定1秒和同信标1分钟冷却，无需改报文或上报连续 scan。原 `KSZ_GUIDE_PLACE_CONFIRMATION_WINDOW_MS` 已移除，旧环境文件中遗留的该变量不再生效。

`KSZ_GUIDE_ANNOUNCE_ON_FIRST_BEACON` 对所有位置生效：默认首次有效信标触发，设为 `0` 时首次只建立基准，后续有效信标变化才触发。语音重连、设备重新启动或策略刷新不会清除当前服务进程内最近播报的位置记录，因此不会仅因重新建立基准就重复讲解；服务重启后内存记录重建。修改环境变量后需重新创建 server 容器。

### Embedding 意图识别

Embedding 是设备意图识别的首层入口。`KSZ_INTENT_EMBEDDING_ENABLED` 默认开启，使用 `KSZ_INTENT_EMBEDDING_BASE_URL` 对用户文字分类，命中后直接路由天气、联网搜索、元宝搜索和拍照，搜索与 Agent 的 RAG 检索并发执行，汇合本轮工具结果后交给主 LLM 统一流式生成。未命中或服务不可用时进入普通生成。

明确说“搜索”时，小智并行执行已启用的元宝和网页搜索。电影、音乐推荐、附近餐饮和新闻等外部信息由网页搜索查询；点歌使用本地音乐插件。附近查询使用设备已核实的城市。工具按实际执行显示 `% yuanbao_search`、`% web_search` 等标记，馆藏检索显示 `% RAG`。外部工具的结果通过 `role=tool` 交给 Agent，回复依据本轮查到的内容。

Agent 不再按“查一下”“调大”等关键词强制选择或追加工具。搜索工具由 Embedding 或客户端已经选中的工具决定，因此“查一下天气”只执行天气工具，不会同时追加两个搜索工具。`KSZ_INTENT_EMBEDDING_MODEL`、`KSZ_INTENT_EMBEDDING_DIMENSIONS`、`KSZ_INTENT_EMBEDDING_THRESHOLD` 和 `KSZ_INTENT_EMBEDDING_MARGIN` 分别控制模型、维度、最低相似度和第一二名分差。

RSSI 门槛、扫描窗口、稳定判定、蓝牙发射功率及固件自身冷却仍由 management 下发策略和固件实现控制；以上服务端变量不会改变旧固件的扫描或上报行为。

自动讲解先由服务端填充并播报固定位置句，再接模型生成的简短介绍。例如：“您现在位于3F，当代萍乡规划展，出口。”开场不经过模型改写，也不等待模型首字。`{location}` 由已校验信标的楼层、区域和位置名称组成，楼层和区域为空时跳过；地点名称保留登记值，语言按本轮绑定语言选择。

模板内置在 `server/ksz_guide/guide-templates.yaml`，每项必须且只能包含一个 `{location}`，不支持其他字段、格式说明或转换符；环境变量可临时覆盖，空值回退到 YAML 中的内置模板。模型仅生成后续介绍，导览专用流式过滤会移除开头的问候、自我介绍和重复位置句；正文中的正常引用不做全局替换。普通对话的人设和回复方式保持原样。

固定开场与正文共用本轮字幕、音频和取消状态；用户打断、失位或启用切换打断时一起取消，迟到内容不会恢复播放。模型失败、没有正文或只返回被过滤的开场时，结束当前播报，不补造介绍。最终记录与实际提交到 TTS 的文本一致。

开场、模型位置上下文与播报记录使用同一位置文本，只采用当前绑定位置的名称；管理端和导览链路不再读取旧 `location_description` 数据或回退信标历史说明。屏幕位置下发同时提供 `place_name` 与兼容字段 `location_description`，两者均取当前绑定位置名称，供新旧固件读取。生成期间切换到另一位置或收到更新的位置名称时，旧讲解后续内容失效；同位置成员切换不改变位置名称。

修改 `.env` 或 `server/ksz_guide/guide-templates.yaml` 后，在 `KSZ/` 执行以下命令重建并更新 server；仅修改已有镜像支持的环境变量时可去掉 `--build`，不能只执行 `restart`：

```bash
docker compose --env-file .env -f compose.yml up -d --build --no-deps xiaozhi-esp32-server
```

## 管理操作

1. 在管理端“场馆与区域”按场馆 → 区域 → 位置逐层进入并创建位置；在“信标资产”编辑页选择位置，或勾选信标后“批量调整位置”。位置页可查看绑定成员、启用数量并登记新信标，编号分组仍用于资产编号。绑定多个成员不改变单信标触发规则。
2. 设备可手工登记，也可在认证连接后出现在待配置列表。连接 MAC 是本期设备运行身份，SN 只读预留，不生成、不必填。
3. 选择设备模式：场馆机必须指定一个场馆；工程机选择测试场馆或单独信标；C 端机自由识别平台有效场馆。工程范围取并集，空范围不放行。
4. 场馆机与 C 端机默认自动讲解，工程机默认关闭。资产禁用、报废、场馆停用都会阻止导览。
5. 查看设备详情的服务端策略版本、固件确认版本和更新时间。旧固件显示兼容模式，不代表已经下载白名单。

设备资产归属与当前所在场馆不同。C 端跨馆、工程测试都不会修改设备的固定归属。场馆不能在仍有引用时删除，日常退出使用停用。

有效场馆机的管理策略还下发 `venue_context`，包含绑定场馆的 `id`、业务编号 `code`、名称 `name` 和最多6000字符的简介 `description`。文字与拍照请求均转发该上下文，不依赖信标定位；信标失位只移除当前楼层、区域等位置，仍可介绍设备所服务的场馆。策略失效、设备停用或调馆后使用最新策略，移除旧绑定。工程测试范围与 C 端发现范围不作为固定服务场馆。

需配套支持该字段的 Museum Guide Agent：按设备场馆注入角色上下文，并以 `code` 作为 RAG 的 `museum_id`，不修改实例共享配置。管理端场馆业务编号应与已建知识库编号一致。场馆名称和简介用于身份与概览，其他产品、人物和参数仍需检索依据；固定归属不能证明游客实际位于该场馆或某个楼层。

## 生效与故障语义

management 的 PostgreSQL 保存资产和操作记录。Redis 仅缓存目录和运行态，使用独立键前缀；小智不直接读取该 Redis。

设备只连接 xiaozhi。MQTT 网关和 WebSocket 服务根据已认证连接同步在线状态，旧固件无需新增报文；MQTT 待机连接也会显示在线。在线状态、语音会话、当前位置和策略确认分别记录，连接保活不会延长位置有效期。连接变化合并上报，网关每10秒更新存活快照；状态服务暂时失败后自动重试。

小智每30秒批量校验策略，授权硬有效期最多60秒；同场馆共享目录缓存，未知候选有负缓存及限速。变更不会被设备自报场馆或模式覆盖。配置页应根据实际服务端版本与固件 ACK 判断同步状态。

导览控制独立于语音会话。MQTT 待机也能上报稳定位置，有效信标 MAC 变化且允许播报时下发 `request_hello`；开启首次播报时首次有效信标也可唤醒。固件建链并建立 UDP 回程后发送 `ready`；服务端核验会话、策略、位置和 TTS 就绪后播报。具体协议见 [固件协议](guide-protocol.md)。

所有位置默认首次有效信标即触发讲解，绑定数量不影响触发。同位置持续上报、成员切换、位置显示过期或语音重连不重复讲解。新协议每5秒确认稳定信标，默认15秒无有效确认即失位；旧协议只在跳变时上报，因此显示会过期。位置显示过期保留最近基准，下一次有效上报可恢复显示；显式 lost、策略变更或设备启动变化清除基准。15秒最小讲解间隔、用户交互优先、TTS和音频就绪检查仍有效。

自动讲解的内部位置提示仅用于模型请求，不作为用户识别文本下发设备；设备仍接收正常的TTS播放控制、讲解字幕和音频。首次自动讲解无声、普通对话后恢复时，检查固件是否在hello之后主动发送UDP首包，不能以MQTT在线代替音频就绪。

management 超时不会沿用旧逻辑播报“进入新区域”。授权过期后停止自动导览，文字与视觉请求均移除未确认的位置，普通对话继续。Redis 不可用时目录受限回源数据库、管理页实时状态显示未知；Redis 中的历史位置不能恢复成当前导览位置。

## 验证

```bash
PYTHONPATH=KSZ/server:main/xiaozhi-server python -m pytest KSZ/server/tests
node --test KSZ/mqtt/tests/guide-control.test.cjs
GATEWAY_DIR=<已应用KSZ补丁的网关目录> node --test KSZ/mqtt/tests/gateway.test.cjs
```

规模脚本 `KSZ/server/benchmarks/management_load.py` 使用独立本地测试数据库，默认1000台设备、10个场馆、5秒心跳12轮。脚本会重建专用 `guide_benchmark` 库内的表，内置连接校验禁止使用其他数据库；依赖 management 开发依赖及 aiohttp。结果统计真实 HTTP/SQL 请求数、控制处理延迟和进程最大内存，不包含真实无线电、语音合成或硬件响应耗时。

本地隔离验证记录见 [result.json](server/benchmarks/result.json)：1000设备、10场馆、12000次心跳，共61.64秒（首次同步和完整ACK占4.61秒）。预热后产生10次批量策略查询、10次运行态报告及每馆1次目录周期刷新，合计110条SELECT；控制处理P95为12.886ms，进程峰值内存111.79MiB。该结果为本机模拟控制链测试，不代表硬件无线链路或真实语音服务容量。

本次验证：管理端24项测试、管理页面19项测试、构建与浏览器真实API流程、小智新增35项及原链路55项、MQTT网关20项均通过。固件接入契约已同步到[现有联调文档](https://my.feishu.cn/wiki/PBPKwcEKDiTkHLkSf9tcEEHJnJt)第2章。

## 收到信标但未讲解

服务日志的 `Guide narration` 和运行报告 `announcement_status` 给出原因：`first_beacon_disabled` 首次播报被关闭，`same_location` 同位置已讲解，`location_cooldown` 同位置60秒冷却，`announce_interval` 两次讲解15秒间隔，`user_quiet` 用户交互静默，`vision_active` 视觉处理中，`playback_active` 等待播放结束，`session_not_ready` 会话未就绪，`position_expired` 或 `pending_expired` 表示位置或待播任务已过期。

视觉请求对象在完成或取消后仍会保留，只有尚未完成且未取消的请求可以阻塞导览。修复前仅检查对象存在，会导致拍照后所有信标持续被判为忙碌。更新 management 后再重建小智 server；运行旧镜像或仅 restart 不会应用代码修复。
