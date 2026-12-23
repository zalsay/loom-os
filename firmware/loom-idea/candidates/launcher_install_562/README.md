# 562：返回 Loom 后保留 Install

560 原逻辑在已安装 1 个 App 时，把主页右下角的 Install 替换成 Manage；Install apps 仍在 Manage 内。安装第二个 App 后会显示 View apps，右下角 Install 也会恢复。这个现象不需要重启，也不是 Hello A 的 Back to Loom 失效。

562 仅调整两个 Lua 模块。在一个 App 状态下，页脚显示 Voice / Manage / Install，Install 保持在右侧，原有 Manage、Install apps 和卸载全部保留。0 个与 2 个以上 App 的页脚不变。没有改测试包、服务权限、USB/HTTP、固件开机路径、分区或数据格式。

离线使用封存 560 的 Lua 源、真实原生 LVGL 主机和原 Hello A/B 包重现问题并验证：打开 Hello A、实际点 Back 回首页、实际点修复后的 Install、安装并显示第二个 App、再次返回、Manage 与卸载。ESP32-S31 应用镜像另行编译并通过检查。没有装到设备；不影响现在继续进行 A/B 真机切换测试。
