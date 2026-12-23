# IDEA 385：独立首帧启动镜像

独立候选的 `app_main` 是驻留 owner/render task。它按冻结板级配置
初始化 `lcd_power_ctrl` 和 `display_lcd`，再调用 383 的 bootstrap
和 384 的 TE 首帧渲染器。不会启动 Board Manager 全板初始化、
Iris RPC、Lua、NAND 挂载、触摸诊断或独占会话。成功只代表软件
首帧回执，失败只保留诊断并驻留，不重试、不释放未证实归还的资源。

构建把 384 presenter overlay 作为原 presenter 编译单元的替代，
不重复编译原文件。默认 Loom 入口、冻结 381/383/384 都不改。
本候选仅用于离线固件链接验收；运行仍需要单独的真机授权。
