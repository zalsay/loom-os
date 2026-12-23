# Loom UI Kit · IDEA 511

[api/ui.lua](../../../../api/ui.lua) 统一定义主题、布局、页头、卡片、按钮、列表、开关和弹窗。[pages.lua](pages.lua) 只描述首页、设置、自检三个页面及它们的操作。IDEA 入口在构建时嵌入同一份源码，由已有的 20 ms 循环推进；使用新版 Runtime 的前台 App 通过 `ctx.ui.kit()` 获取自己的视图。旧 App 仍可用 `ctx.ui.lv` 和 `ctx.ui.root`。原生 IDEA Home、Vibe 和其他存量 App 没有自动换肤。

## 前台 App 示例

```lua
local view = ctx.ui.kit()
view.show {
    title = "Clock",
    card = {
        title = "Local time", detail = "Device clock",
        action = {label = "About", primary = true, onPress = function()
            view.dialog {title = "Clock", detail = "Local display only."}
        end},
    },
    actions = {{label = "Back", onPress = ctx.nav.back}},
}
```

- 同一个 App 实例重复调用 `kit()` 返回同一个只读接口。使用点号调用。页面正文选 `card` 或 `rows` 之一；卡片有主操作时不显示 `note`。页脚支持 0–2 个操作。
- 列表行可用 `value` 显示信息、`onPress` 打开详情，或用 `enabled` 和 `onChange(boolean)` 定义开关。示例见设置页。弹窗只允许一层，默认 Done 关闭，也可调用 `view.dismiss()`。
- 同一批次只接受首个点击，回调在事件分发后执行。新页面构建完成后再替换旧页面。默认切页位移 8 px、120 ms；`view.motion(false)` 立即停止动效，`view.motion()` 读取状态。设置只在当前视图实例有效。前台 App 在交互或过渡期间才启用定时器，退出时由资源管理器清理。
- 内容区至少 400 × 400；本轮验证了 480 × 480 屏幕和 480 × 448 的 App 内容区。标题 36 px、正文 24 px，使用内置拉丁字体。按短文案设计，不自动分页或缩字。每行和按钮至少高 56 px，列表必须一屏放得下。

## 本机预览

在仓库根目录运行，需要本机 clang、已固定的 496 构建依赖和 510 归档。输出目录必须尚不存在。

```sh
python3 -B firmware/loom-idea/candidates/ui_kit_511/preview.py /tmp/loom-511-new-preview
```

脚本用本机 LVGL、Lua 和指针事件验证五种场景，输出八张状态图和 overview.png。设备接入层、时间和控制请求由主机提供。详见[本轮记录](../../../../copis/宣传计划/05-Mosaico实机纪录/EP04-LoomRuntime上传与验证/执行记录/2026-12-12-ep04-idea-511-ui-kit/验收记录.md)。预览不安装应用，也不能证明物理触摸、屏幕亮度或真机切页效果。
