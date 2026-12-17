# 设备固件自动升级

已登记设备开启「自动升级」后，智控台按上报的硬件型号和当前固件版本匹配更新。设备通过 `POST /xiaozhi/ota/` 查版本，管理端根据参数字典中的 `server.ota` 生成带临时 UUID 的 `firmware.url`，设备再通过该地址下载固件。

## 2026-12-07 博物馆 4G 设备下载断连

### 故障与定位

1. `CE:64` 使用 `ML307R-DL-MBRH0S01` 模组，运行 `1.3.4`。它通过 HTTP `8002` 检查版本，收到 `200` 和 `1.3.5` 更新信息，随后访问 `https://xiaozhi.apexlsai.com/xiaozhi/otaMag/download/<UUID>`。
2. 串口显示 `Connection abnormal disconnection` 和 `Failed to get firmware, status code: -1`。该 UUID 在 Redis 中已指向正确的 `1.3.5` 固件，下载计数仍为 `0`，说明请求尚未到达下载处理接口。设备随后以 `1.3.4` 连上 MQTT `1883`。
3. 用同一域名测试 TLS 1.2，携带 SNI（TLS 握手里的域名）时证书校验成功，省略 SNI 时 `443` 返回 `unrecognized name`（告警 `112`）。原网关 `nginx/conf.d/00-default.conf` 的 `443` 默认虚拟主机启用了 `ssl_reject_handshake on`。该配置可以复现下载前断连。故障时的真机 ClientHello 未采集到，模组未发送 SNI 是最符合现场证据的解释。

### 上线步骤

1. 先试用单独的 HTTPS `8443` 监听。公网连通测试失败，撤回试验配置，复用设备已能访问的 `8002`。
2. 在统一网关的 `nginx/apps/xiaozhi.conf` 将博物馆智控台后端改为监听 `127.0.0.1:18002`，并将博物馆 `443` 虚拟主机的同一后端指向更新后的地址。
3. 在 `nginx/conf.d/museum-ota-8002.conf` 由宿主机 Nginx 接管公网 `8002`。HTTP 请求通过 `error_page 497 = @museum_web_http` 转到智控台，保留原 OTA `POST` 的方法和请求体。HTTPS 复用 `museum-services` 证书和 TLS 1.2/1.3 配置，允许无 SNI 握手，只提供 OTA 检查、激活和带临时 UUID 的固件下载。
4. 校验并热重载博物馆智控台与宿主机 Nginx。确认 HTTP `8002`、无 SNI 的 HTTPS `8002` 及两套原有 `443` OTA 检查接口均返回 `200`，再将博物馆参数字典中的 `server.ota` 更新为 `https://xiaozhi.apexlsai.com:8002/xiaozhi/ota/`。本次直接更新数据库后，清除了博物馆管理端 Redis 的 `sys:params` 哈希中 `server.ota` 字段缓存，使下次请求重新取值。

### 验收

| 检查 | 结果 |
| --- | --- |
| 从旧固件走实际 OTA 版本检查 | HTTP `8002` 返回 `1.3.5`，`firmware.url` 使用 HTTPS `8002` |
| 用无 SNI 的 TLS 1.2 请求实际下发的下载链接 | HTTP `200`，返回 `3,217,712` 字节，与上传的 `1.3.5` 固件逐字节一致 |
| `CE:51` 自动升级 | 下载完成后重启，`16:58:30` 上报 `1.3.5` |
| `CE:64` 自动升级 | 下载完成后重启，`17:02:56` 上报 `1.3.5` |

以上时间为北京时间。后续排障先检查版本接口返回的 `firmware.url`，再核对固件下载状态、下载字节数和设备重启后的版本上报。
