# IDEA 429 — Launcher 健康证明汇合（主机候选）

把 416 的 owner 绑定、一次性显示回执与 418 的真实 Lua/触摸状态机接入 413 健康门。只读复用三份旧候选源码。不是对 423 的补丁，不改 CMake、Iris、SDK、包或设备。

先在当前 Lua owner 已运行、TE 帧刚 arm 时固定 boot/job/lease、VM、session、display、根屏与 pointer indev；发布证据不调用 commit。显式确认时重查 native live owner，核对同一次帧的回执与同一 Lua owner 的已返回触摸回调，再消耗回执并调用一次 commit。缺项等待，过期、撤销或 owner 失配终止，部分写失败不重试（主机只计数，不写设备）。成功后相同且仍活动的 owner 可以得到幂等确认，不再次写入。

固件接入必须先核实 native boot/job 的来源（418 只检查非空 job id，并未提供 429 的可验证 ID），并证明启动绑定时序、显示/触摸观察和撤销与确认的串行关系。不能把来自各自独立锁的几张快照拼成事务；不要在 LVGL、显示服务锁或 spinlock 中执行 OTA/NVS。进入恢复模式、原应用备份、签名信任和安装授权仍是单独关卡。
