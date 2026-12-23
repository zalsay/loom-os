# Loom IDEA 506 — Launcher USB 操作候选

506 基于 505 的自启动 Launcher，只接入打开 Local Demo、返回 Launcher、退出到 IDEA Home 三个固定动作。不新增网络监听、触摸注入或脚本执行，不改变原有 OTA/恢复注册。

- USB Iris 请求只入队。显示所有者在 Lua 导航循环处理，状态可区分入队、执行和完成；旧界面版本、重放、换会话和超时请求不执行。
- Demo 和返回的完成状态表示 Lua 导航已更新界面对象；不替代屏幕观察。退出只在既有主页显示回执和 VM 正常清理后报告完成。
- 复用现有 Loom 状态方法的非空请求，保留旧空请求语义，避免耗尽 Iris 服务表。协议常量和处理逻辑见 `loom_launcher_control.h` / `loom_launcher_control.inc`。
- 本机联测运行真实 Lua 及 Launcher/导航代码，用测试替身模拟显示和 Iris 状态。S31 构建复用既有缓存，只生成 `main_app` 镜像。离线通过不等同于上板验收。
