# Loom IDEA App 目标文档

本文件是 Loom Runtime 作为 ESP-Mosaico 原生 IDEA App 的执行基线。后续构建、打包、安装和真机验收都以本文件为准。

## 产品定义

Loom IDEA App 是运行在 ESP-Mosaico 上的 Espressif 原生应用。它负责启动 Loom Runtime、管理 Lua App，并把设备基础能力交给当前前台 App。它不是 JetBrains IntelliJ IDEA，也不是一套需要进入 ROM/BOOT 才能运行的工具。

设备保留原厂固件和 Vibe 模式。Loom 作为一个可退出的系统 App 运行；退出后回到 Loom 主页或设备默认主页，不覆盖原厂恢复路径。

## 目标行为

1. 设备正常启动后进入 Loom Launcher。
2. Loom 只允许运行一个前台 Lua App；切换和卸载前先停止旧 App 并释放资源。
3. Agent 通过 Iris 管理通道安装、打开、停止、卸载 Lua App，不要求用户逐项授权基础硬件能力。
4. 默认向前台 Lua App 开放网络、LVGL、IMU、I²C、GPIO 和麦克风接口；接口不可用时返回明确错误。
5. App 可以退出到 Loom 主页；Loom 自身可以退出到设备默认主页或 Vibe 入口。
6. 支持自动启动、App 健康检查、失败回退和远程调试所需的状态收据。
7. 安装、运行、停止和卸载都能通过 Iris/IDEA 控制通道得到可核对的结果。

## 部署路径

构建使用 ESP-IDF 的 IDEA 工程，生成应用镜像和与当前设备布局匹配的 Iris 更新包。部署优先使用设备正常应用态可接收的 Iris OTA 或 system-update 通道；该路径不要求进入 BOOT。

ROM/BOOT 只用于底层 Flash 读取、救援或恢复。读取原始 `otadata` 是可选的启动审计，不是 IDEA App 的构建、安装或运行前置条件。

## 验收门

| 门 | 目标 | 通过证据 |
| --- | --- | --- |
| A0 | 目标和布局绑定 | 镜像、分区表、Iris bundle 的 SHA 和目标布局一致 |
| A1 | IDEA App 构建 | 新鲜构建收据、ESP32-S31 镜像检查、无未声明组件 |
| A2 | 更新包 | manifest、分区表、App/System/UI 资源与目标布局逐字节匹配 |
| A3 | 设备安装 | Iris 返回明确的接受、完成和新 Boot ID 收据 |
| A4 | Loom 启动 | Launcher 可见，自动启动状态和版本可读 |
| A5 | Lua App 生命周期 | install → open → stop → uninstall 全链路通过，只运行一个前台 App |
| A6 | 硬件接口 | 网络、LVGL、IMU、I²C、GPIO、麦克风各有一次真机结果 |
| A7 | 调试与测试 | 远程状态、日志、自动测试入口可用，失败有错误码和阶段 |
| A8 | 回退 | App 启动失败时保留 Vibe/原厂路径并能回到主页 |

未通过某一门时，只记录该门的失败证据，不把主机测试或包生成结果提升为设备通过。

## 当前状态

- 560 已通过 Iris/Vibe Recovery 安装到设备的 `main_app`，分区表和引导程序摘要未变。启动后自动进入 Loom Launcher，设备确认镜像、崩溃计数为 0。556 保留为上一版恢复镜像。
- A0–A2 构建与包核对通过；A3 真机安装与 A4 Launcher 自动启动通过。A5–A8 尚待完整真机验收，不能据此宣称全部发布验收通过。
- [557 正式验收记录](../../copis/宣传计划/05-Mosaico实机纪录/EP04-LoomRuntime上传与验证/执行记录/2026-12-18-ep04-idea-557-update-556/验收记录.md)中有同一设备的 OTA 回执、新 Boot ID、Launcher 状态及 Lua 启动追踪。

### 当前设备版本：560

560 已经经同一台 ESP-Mosaico 的 Iris/Vibe Recovery 更新到 `main_app`，新启动 `15026698852216580218`，Launcher 自动显示、镜像确认、Lua trace admitted，保留布局与 bootloader 不变。Hello A/B 收件箱文件前后大小及摘要相同。新增 Install 目录的 Mac 本机 HTTP → USB 通道尚未在设备上验证，需要实体 Settings 的一次性 USB 授权；设备没有新增 LAN 服务。

[561 真机安装与验收](../../copis/宣传计划/05-Mosaico实机纪录/EP04-LoomRuntime上传与验证/执行记录/2026-12-18-ep04-idea-561-update-560/验收记录.md)

### 556 保留回退快照

555 虽然通过镜像大小、校验和与主机 UI 回放，但沿用了 517 原生入口，缺少 `loom-pkgs` 安装通道。**拒绝部署 555**；其历史 bundle 和构建收据只供对照。不要用工程 `build/` 的旧诊断镜像替代它。

556 采用 526 已用的原生入口（PSRAM 分配、启动诊断、Iris 包收件箱），嵌入当前 74 个 SYSTEM Lua 文件，共 336,755 字节。已通过离线 S31 编译链接、包与现有分区/基线核对，以及主机 LVGL 生命周期回放。封存镜像为 1,785,584 字节，目标 `main_app` 容量 2,031,616 字节，余量 246,032 字节；镜像 SHA-256 为 `69fe4f356d717108708a6430949ab68ad578759b4fecbd34e6f85ef2e93cf863`。

[封存包与离线复核记录](../../copis/宣传计划/05-Mosaico实机纪录/EP04-LoomRuntime上传与验证/执行记录/2026-12-18-ep04-idea-556-retained/README.md)。557 会话的 `record.py offline` 只检查封存文件与工作树，既不打开 USB，也不启动录像。557 的单次授权已经消费，不得重跑。

## 下一步真机验收

1. 安装一个最小 Lua App，验证打开、停止、卸载和单前台约束。
2. 验证各项硬件接口、自动测试、远程调试与失败回退。

任何涉及原始 Flash 读取的工作都放在部署主线之外单独记录；它不能阻塞 IDEA App 的构建和安装流程。

