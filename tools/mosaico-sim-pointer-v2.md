# HTTP 模拟输入 v2：实际已验证与未验证

当前修复入口是 `mosaico_sim_pointer_v2.py/.lua`，共用独立 `mosaico_sim_pointer_bridge.js`。原 v1/session200 固定保留，不能再把 v1 用作正常启动入口。

v2仅修正 `ui_runtime.set_title()` 无返回值，移除调用外错误的assert；不修改该生产函数或放宽硬件保护。host Lua有6类契约场景，含v1预期失败和v2事件/导航/防重放/generation/参数/超时/未布防拒绝，host mock不是原生LVGL验收。

session201在Safari实际完成7条HTTP、5次合成DOM点按：空白无目标事件，两次Counter各pressed/released/clicked一次，Settings/Home各一次，最终Counter2和4/4/4。主Agent只刷新和Connect一次，目标按钮没有手点；真实WASM LVGL回调和真实Loom导航队列均被使用，页面实际观察成立。

自动门控仍失败：300秒预算等待逐屏检查至STEP3超时，保留verification_failed，不写迟到OK/GUI.DONE。界面已观察Home/清理initialized=false/exit1/Run恢复/Stop禁用。后续原生input浏览器重检、停止后第二Lua实例尚未执行，不声称完整流程通过。

下一步应把可重复模拟序列改为有界自动执行、各阶段记录时间点；待命令完成后从正式Safari MP4核对各阶段画面，再单独给出视觉验收。不再让模型逐帧往返消耗guest执行预算；超时/未知结果仍不得自动重放。还需验证第二实例、取消及异常清理。

本接口仅127.0.0.1临时256bit能力，不替代设备四字符配对。生产input.tap和require_touch不改；不证明真机触摸、S31整机模拟、生产HTTP/full Runtime、实体重启或开机自启。详细输入链和安全约束见[mosaico-sim-pointer.md](mosaico-sim-pointer.md)。媒体最终结果以各session验收记录为准。
