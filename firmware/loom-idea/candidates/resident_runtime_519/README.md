# IDEA 519 · Launcher failure-stage diagnostics

519 是 518 的离线诊断候选，未部署到设备。它只在 resident Launcher 进入 `bind`、Lua 首次 `lua_pcall` 失败或首帧门未通过时写入受限 ESP 日志：状态码、栈深度和 Lua 值类型，不输出 Lua 文本、包内容或凭据。这样下一次获得独立设备更新授权后，可从串口/日志区分 Lua 启动错误与首帧收据超时。

本候选不改变启动判定、OTA 确认、回滚和 Vibe 保留策略，也不绕过首帧门。518 的真机失败证据保存在相邻执行记录，不重演。
