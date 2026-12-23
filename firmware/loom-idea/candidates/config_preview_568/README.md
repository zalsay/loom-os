# IDEA 568: 静态预览固件资源与 Loom OS 圆角留白

568 从封存的 566 独立构建。镜像只针对 `main_app`，没有部署或调用设备。

- 用 4 个固定审阅摘要打包上一版浏览器预览。数据保留在 S31 Flash 映射的 `.flash.rodata`；未在启动、USB、Lua 或 HTTP 注册读取入口。构建产物的 `offline-preview/index.html` 是从镜像逐字节校验、提取的版本，可以直接在 Mac 打开。添加供应商、选模型与档位以及显式模拟保存均为浏览器标签页示例。
- 566 的 IDEA application 本身没有可复用的 Wi‑Fi/HTTP 静态服务。旧 ESP-Claw 控制台是另一个固件目标。568 不启动 Wi‑Fi/HTTP、不更改原配对权限、不注册任何新路由。设备 IP + `/loom/config` 尚不可用。
- IDEA Launcher 左上角的系统字标 `Loom OS` 向右移 16 像素，垂直位置不变。非 IDEA 和其他运行状态文字沿用 566，Settings 齿轮、Launcher、透明栏未改。
- `check_idea.py` 对比基于原生 LVGL 的 480×480 逐像素渲染，并跑现有交互用例；真机面板外壳遮挡未复测。

## 验证入口

- 用 566 同一固定 IDF Python 执行 `python -B build.py NEW_OUTPUT_DIR`：复核原镜像和留存分区、启动/配对调用点、链接符号、镜像摘要、预览的 DROM 映射及逐字节读回。
- `python3 -B check_idea.py NEW_LVGL_OUTPUT_DIR`：测试原生排版、Settings、配对模拟、Install 菜单和回到 Home。
- `python3 -B test_resources.py` 与 `node test-preview.cjs PATH_TO_EXTRACTED_PREVIEW`：测试封包校验、精确 HTML/JS 的目录过滤和模拟会话保存。不启动服务。
