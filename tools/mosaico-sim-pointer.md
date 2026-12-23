# HTTP 模拟点按（仅本机应用模拟）

`mosaico_sim_pointer.py/.lua` 和 `mosaico_sim_pointer_bridge.js` 是独立适配，不修改 session199 冻结实现或生产 `main.lua`。

`POST /api/sim/control` 使用独立内存 Bearer 能力，递增 `id`，单浏览器、单请求、最多一次交付；超时后中毒关闭，不自动重试。固定 `simulator.start/stop`、`sim_input.status/tap` 和生产 `input.status/tap` 白名单，无任意脚本、文件、系统或设备入口。

`sim_input.tap` 参数 `x/y` 为 0–479 整数，`hold_ms` 为 16–250 整数（默认64）。固定信箱先绑定 id/generation 布防，再在 canvas 派发合成 DOM PointerEvent down/up，走官方输入队列和真实 WASM LVGL read callback。释放在 finally 中执行；阶段/会话变化或异常会停止模拟，不重试。Lua观察最多2秒，记录真实按钮 pressed/released/clicked 和真实 Loom 导航队列结果；空白处应无目标事件。回执不是独立视觉验收，仍须 CUA 核对。

派生 HTML 只对指针 capture/release 增加 `isTrusted` 判断（各一次、精确匹配，否则拒绝启动），避免合成 pointerId 触发浏览器 NotFoundError。可信原生指针路径不变；固定四资产和 WASM 不改，派生摘要记入新清单。不直接写触摸队列，不调用 Lua 按钮回调伪造成功。

生产 `input.tap` 仍真实返回 `E_UNSUPPORTED`；没有 fake loom_touch、原生 HTTP/thread 或完整 Runtime。诊断 Home/Settings 是英文模拟面板、不写生产配置；不证明物理触摸、设备重启或开机自启。
