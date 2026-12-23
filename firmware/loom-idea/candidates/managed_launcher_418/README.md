# IDEA 418 — Lua 与触控诊断回执

独立候选，未接入正式构建。沿用 417 的固定 ROM Launcher 与一次启动限制，
不接入 413 的健康门、OTA、远程调试或设备控制。

- Lua：在 cap_lua 的 `luaL_loadfile` 成功之后、`lua_pcall` 之前记录固定 ROM 脚本的 VM，
  之后由 Launcher 绘制树请求采样；必须是同一 VM，并持有已激活、无 presenter fault 的
  exclusive session、display、根屏及 lease generation。没有真实加载时 Lua 标记无法给出回执。
- 触控：必须是注册给该 session 的活动 LVGL pointer indev 产生的 `LV_EVENT_CLICKED`，
  目标必须是当前根屏内的同一个订阅对象。在队列锁内标记新排队的事件；不能把合并、
  读取 IRQ、退出手势或注册本身当作成功。只在 Lua owner 任务的回调成功返回后重新核对
  同一 VM、session、display、根屏、indev 和 generation。取出订阅的回调引用和票号
  后不再读取已出队的订阅指针。
- 退出、释放、交接、故障与 job 清理均按已有 417 撤销入口失效或由 live predicate 拒绝。
  回执只表示那一刻观察到的加载/回调成功；日志保留历史，不是持续在线状态、导航完成、
  实屏可见或下一版本可部署的证明。

`overlay.py` 只针对已绑定的原文件生成隔离源码，`proof_test.c` 独立测试状态机。
418 正式批次有 9 个主机用例通过、1 个 S31 对象生成，因审计误查未改名的
`app_main` 停止。独立对象审计确认 `loom_launcher_405_run` 与新钩子引文；
其他七个对象仍待新批次编译。下一次审计应从实际 `-Dapp_main=...`
推导入口名，区分定义/引用。此前不要链接，不打开健康门。
