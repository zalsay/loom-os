# 原厂风格 HTTP 入口：只读，未刷机

核对的是 ESP-Mosaico 本机型的 Mosaico-Claw，不只是一份通用 ESP-IDF 示例。
[Mosaico 官方 FAQ](https://mosaico.ai/zh-hans/faq) 列出未配网时的板上热点
HTTP 地址、联网后通过同一局域网访问，以及 Mosaico-Claw 的模型控制面板。
[ESP-Claw 官方 Web 控制台](https://esp-claw.com/zh-cn/tutorial/web-config/)
说明 HTTP 默认端口和未启用 HTTPS 的开发场景，分别列出 Wi-Fi 及模型配置，
并建议配网成功关闭热点。热点是一个入口而非唯一入口，不把原厂开发模式
描述成临时会话保护或可无限信任的安全范例。

[官方板级入口代码](https://github.com/esp-mosaico/esp-mosaico-claw/blob/master/main/main.c)
确实分别接了 Wi-Fi 配网及浏览器配置服务；[官方板级 Web 启动代码](https://github.com/esp-mosaico/esp-mosaico-claw/blob/master/components/http_server/http_server_core.c)
使用标准 HTTP 服务，端口 80。HTTP 是网页传输，不等同证实板上如何保存
真实 Wi-Fi 密码或 API Key，也不给 Loom 解除原有保护或启用明文写入。

Loom 候选实现只开放精确 /loom/config 的 GET/HEAD；不显示配置数据、不接收
表单、不接收凭据、不支持写操作。不自动开启热点或改变 Wi-Fi。加密配置服务
和本机身份确实可用时，页面只从当前绑定的板子网卡地址生成 HTTPS 入口；
未就绪给出状态，不会把浏览器发送的主机名或路径当跳转地址。不改现有
受保护的 API Key 保存、不修改受认证的模型提交，也不把这页当成写入功能。

本机 12 项测试通过，并用实际 S31 SDK 交叉编译了适配对象。此次未接进生产
镜像、未打开网络监听或真实浏览器信任、未访问或刷写开发板。最后确认的
实机版本依然是 605，现有已封存固件和配置未改。
