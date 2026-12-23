# Loom IDEA 510 · 小屏视觉候选

参考[乐鑫 Mosaico 的 Vibe Mode / Idea Run 界面](https://mosaico.ai/zh-hans/guide/install)和[官方 Mosaic UI](https://github.com/esp-mosaico/esp-mosaico-claw)，保留黑底、深灰圆角面和少量橙色。Loom 用由经纬线组成的像素标记识别自己，没有照搬官方图标、联网状态或下载导航。版式方向为 True-black flat（seed 480），按设备的 480×480 圆角方屏取消桌面边栏。

- 首页回答“怎么运行本机自检”：一张 Local Demo 主卡，白色主按钮；设置与退出放在固定的第二行。
- 自检回答“是否真的通过”：运行中、通过、失败分别显示。通过后才显示定时器已触发和服务已停止。运行中没有返回按钮，也不会消费第二个原生操作请求。
- 设置回答“能改什么”：当前只有屏幕尺寸与 IDEA 模式信息，明确只读，不摆没有实现的开关。

标题 36 px，正文和按钮文字 24 px，点击区域最小 56 px 高。使用内置拉丁字符字体，不依赖 TTF 文件；本版沿用英语界面。退出仍进入 Loom 的原生 IDEA Home，该原生页面与 Vibe 不在本次换肤范围。

## 预览与验证

[四屏总览](preview/overview.png) · [失败状态](preview/05-failed.png) · [8 秒界面演示](preview/loom-idea-ui-preview.mp4)（本地预览产物，视频由渲染帧串接，不是实拍或实时计时；MP4 按仓库惯例忽略）。

```sh
python3 -B firmware/loom-idea/candidates/visual_ui_510/preview.py /绝对路径/新的预览目录
```

以真实 509 Lua 导航及定时器代码、同版 LVGL 的 RGB565 本机渲染和 pointer hit-testing 验证。主机替换的是设备接入层与单调时钟，不伪造真机触控或运行回执。验证四条路径：点按成功、时钟倒退失败、固定原生操作、事件循环报错时清理。五个画面实审可读；未见裁切，触控目标尺寸符合设计。浏览器检查不适用于此 LVGL 实现，未使用 Chrome。

`overlay.patches()` 逐项复核已封存的 509 来源，仅生成两个文件的差异：嵌入的 Lua 页面与编译字体适配。S31 临时 ELF 已链接通过，未构建更新包，未访问设备、重启或安装，也未录制 Otty/QuickTime 真机素材。屏幕亮度、相机成像与物理触控仍待上板确认。
