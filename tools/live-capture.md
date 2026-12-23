# Mac/TP 摄像头 × Otty 每次执行双路录制

本工具只在用户授权的 live 任务内运行，有限时长，无音频；不启用摄像头 SD 卡/云端录像，不修改摄像头配置，不操作 Mosaico 串口、复位或固件。Otty 录制核对过的专用目标窗口。相机来源由 setup 明确选择：QuickTime 模式只录已核对的 QuickTime 预览窗口图像（非原生相机流），不录 QuickTime 自带的 Record、麦克风或音频；AVFoundation 和历史 TP RTSP 分支仍保留兼容。

当前 live 任务可显式设置 `camera_source: "quicktime_window"`，并填写本次实际枚举的 `camera_window_id`、`camera_window_title: "录影"`、`camera_window_owner: "QuickTime Player"`、`camera_name: "FaceTime高清相机"`。工具在短测前及正式录制前分别核对该窗口和 Otty 窗口的 ID、所有者、标题、层级及 Screen Recording 权限；ID 必须不同，任何不符都停止。相机轨使用 `screencapture -x -l <camera_window_id> -v -V <seconds>` 暂存为 `MAC-camera.mov`，与 Otty MOV 分别录制；两边都按各自进程 PID 核实 ReplayKit 录制计时。无音频、无全屏回退、无 ONVIF/RTSP 或 AVFoundation 相机访问。2026-10-26 起按用户要求，默认将本次两路正式及短测窗口 MOV 转为 MP4，校验成功后删除对应 MOV；失败保留，不追溯处理历史素材。

若本机的历史 `log show` 查询超时，可在新 session 的 `setup.json` 显式设为 `"recorder_ready_source": "log_stream"`。此路径在启动录制前订阅限时的 screencapture 实时计时事件，仍须匹配各实际 PID、录制器仍在运行、短录实审通过后才可派发。没有计时、进程已退出或日志流不可用时停止；不以 MOV 存在代替就绪，不自动回退。省略此项继续使用旧的 `log_show` 路径。

当前选择 Mac 摄像头时，主 Agent 先枚举并核对本次实际 video index/name，再在 setup 中显式填写 `camera_source: "avfoundation"`、`camera_index`、`camera_name`、`video_size` 和 `framerate`。不硬编码永久 index，不自动选择或切换设备；采集输入形如 `2:none`，只启用视频轨，不启动音频，也不发送 ONVIF/RTSP 或其他网络请求。分辨率与帧率按本次枚举结果填写。FFmpeg 使用限线程 H.264/yuv420p 编码、有限时长和 `-n` 防覆盖。任一路失败保留现场并停止，不自动重试。

## 一次执行，一个目录

```text
copis/宣传计划/05-Mosaico实机纪录/EPxx-主题/执行记录/<session_id>/
├── 操作说明.md              # 自动生成：目标、命令、顺序、结果和隐私边界
├── setup.json               # 当前实际工具路径、窗口身份、时长、任务 argv
├── session.json             # 两路时间、任务退出码、媒体信息、SHA-256
├── screen-compression.json  # 后台压缩独立状态、体积与校验，不修改 session.json
├── camera-compression.json  # QuickTime 相机正式录像的转码/删除结果
├── preflight-*-compression.json # 两路短测的转码/删除结果
├── 压缩素材/OTTY-screen.mp4 # H.264 30 fps，校验成功后删除对应原 MOV
├── 压缩素材/MAC-camera.mp4  # QuickTime 来源同样默认转码并校验后删 MOV
├── 压缩素材/preflight/      # 对应短测 MP4，抽帧仍保留在 preflight/
├── preflight/               # 两路 8 秒短测、日志、首中末帧
├── 原始素材/
│   ├── OTTY-screen.mov      # 转码和校验成功后自动删除
│   ├── MAC-camera.mov       # quicktime_window 暂存；MP4 校验成功后自动删除
│   ├── MAC-camera.mp4       # camera_source=avfoundation
│   ├── TP-camera.mp4        # 缺省旧 setup 的 TP RTSP 兼容路径
│   └── ...                  # 录制进度、日志与首中末抽帧
└── 日志/                    # ONVIF 只读请求、任务、Git 和严格解码结果
```

`session.lock` 防止复用同一目录。任一路失败保留错误与残留文件，重试用新 session；旧原片不覆盖。`session.json` 按来源写入 `camera_source`、`camera_mode`、设备名/窗口身份、媒体信息；QuickTime 预览窗文件为 MOV，无 camera progress 文件，并注明不是原生相机流。项目全局忽略媒体等二进制，它们仍保存在本地项目目录中；不默认加入 Git、推送或发布。

## 启动方法

1. 检查 Otty CLI `help`、ffmpeg 路径及 Screen Recording 权限。目标窗口内容只包含本任务，不出现密码、Wi-Fi、账号或儿童信息。
2. 主 Agent 核对并复用上一执行保留的同一 Otty 窗口及可用 pane，在该窗口内通过已授权且经核对的路径自动启动 `python3 /绝对项目路径/tools/live_capture.py --session-dir /绝对项目路径/.../执行记录/<唯一session_id>`。工具先等待 `SETUP.READY`，此时尚未开始录设备或执行任务。不得用 `open --command` 新建窗口；若保留窗口或 pane 不存在、不可用，停止并如实报告，不得另开窗口规避。
3. 再核对复用窗口和 pane 的 UUID、任务归属，以及 macOS 的 CGWindowID；当前记录的 `w_7495DBEB-0E12-4457-9F67-F4FF4D338B6E`、`p_1a14a2f26ff_f` 和标题 `Loom EP02 IDF62 20261017-16` 仅为本次参考值，每次均须重新确认。不能把 Otty UUID 当 CGWindowID。可在同一窗口内按需更新专用 `Loom ...` 标题；确认身份和权限后再生成 `setup.json`，不得通过新建窗口取得新标题或 ID。
4. `setup.json` 至少包括 `question`、`episode_id`、`seconds`（15–600）、`ffmpeg`（本次实际可执行文件）、Otty `window_id`/`window_title`、`task`（argv 数组）。QuickTime 模式还须显式填写 `camera_source: "quicktime_window"`、`camera_window_id`、`camera_window_title: "录影"`、`camera_window_owner: "QuickTime Player"`、`camera_name: "FaceTime高清相机"`；两个窗口 ID 必须不同。AVFoundation 模式使用其既有显式索引/尺寸/帧率字段；未指定来源的旧 setup 仍走 TP RTSP 兼容路径，不自动改选。新 setup 省略 `preserve_screen_source` 或显式设为 `false`：默认生成 MP4、校验后删除对应窗口 MOV，包括两路短测。仅用户另行明确要求保留时才设为布尔值 `true`，这会跳过本次所有窗口 MOV 的自动转码/删除。记录 Otty UUID/版本；未知固件/Runtime/模型会话写未知，不猜。任务 argv 里不得放凭据。
5. Agent 创建内容为 `START` 的 `SETUP.READY`。工具核对 Otty 窗口和权限；QuickTime 模式还单独核对相机预览窗口的身份、层级与权限，再以有限时长无音频窗口录制并用两条 screencapture 进程各自的 ReplayKit PID 计时做 ready 门控。不录 QuickTime Record/麦克风。AVFoundation 模式只使用 setup 明确的本地视频输入，不请求网络；TP 兼容模式核对 ONVIF profile/URI，401/SOAP fault/地址变化直接停止，不猜密码或扫描。
6. Agent 打开 preflight 两路各自首/中/末帧，确认范围、可读性、非黑屏、隐私；通过后才创建内容为 `START` 的 `PREFLIGHT.OK`。设备屏幕本身黑，不等于摄像头采集黑屏；需区分。
7. 工具重新核对 Otty 与（QuickTime 模式下）相机预览窗口，正式启动两路。分别确认每个窗口录制进程自己的 ReplayKit 计时后，才自动执行 `task`。任务必须是本次已授权范围，工具不是安全沙箱，不扩大权限。若需 Codex 开发，由既定委托流程准备合适 argv 和审批/文件边界，不默认独立模型 CLI 或 YOLO。
8. `seconds` 必须足够覆盖准备与执行；当前任务最长运行预算为 `seconds - 14`，超过会终止本工具创建的任务进程组并记 TIMEOUT。两路录制按有限时长自然结束；不以 Ctrl-C 结束 screencapture，否则可能丢失 MOV。
9. 工具核验 Otty 与所选相机素材的时长、分辨率、帧率、无音频、大小、SHA-256 和严格解码，并抽取首/中/末帧。相机文件为 QuickTime 模式 `MAC-camera.mov`、AVFoundation 模式 `MAC-camera.mp4` 或 TP 兼容模式 `TP-camera.mp4`。主 Agent 再实际打开正式帧和日志，补本次 `验收记录.md`。`media-validated` 仅代表文件校验，不能冒充全片人工/发布验收。

相机与窗口并行开启但不是帧级硬同步。`session.json` 保存 UTC 毫秒时间、两路进程启动差、both_ready/task_started 时间；设备缓冲和相机 OSD 时钟需后期按画面校准。两路自然结束后无后台录制。

### QuickTime 预览退出

这一步由主 Agent 在独立的短测或正式录制阶段结束后执行，不由录制脚本发送退出命令。两路录制器都已自然结束且文件落盘后，先用 `cua.listApps()` 确认 QuickTime 仍运行，再检查仅有本次预览且无录制、未保存提示或用户打开的其他文档。已退出则跳过，不为确认状态而打开它。

正常退出和验证分两次调用：先只向已核对的 QuickTime 发一次 `Command-Q`；随后只用 `cua.listApps()` 查 `com.apple.QuickTimePlayerX` 的 `isRunning`，或用 `/usr/bin/pgrep -x 'QuickTime Player'`（返回 1 表示没有匹配进程）。退出后不要向 QuickTime 调 `getAXState()` / `getApp()` 或截图，即使为了“确认退出”；354 的正常退出后，应用定向查询触发 `rapp` 重开请求，系统返回 `-600 procNotFound`。如果应用仍运行，做一次被动复查；仍运行或出现保存提示则报告，保留用户内容，不重发退出、不强退、不关闭系统告警。仅在下一录制阶段确实需要预览时主动重开，并重新核对窗口身份。

2026-11-18 收尾验证（macOS 26.5.2）：仅开静音预览，不录制；单独退出、被动查询 `isRunning=false`，独立进程检查无匹配。系统日志记录正常退出，未发现同类重开错误。未更改系统设置。用户本次要求的 `AGENTS.md` 规则增补属于 354 封存后的文档改动：旧快照 SHA-256 `382baa43ab1414bf881fb9ddf8baa030007cdbd8fd7aa60b503059fc587b21e8`，增补后 `effc3c30ee55c991265b4fa1dae6412616d05adfc92eb0a63cce2e32d550483c`。下一轮保护快照如继承 354，应先精确核对并记录这项文档差异，不修改旧清单、不跳过其他路径校验。

## 自动后台压缩

默认 `preserve_screen_source=false`（省略等效），正式素材验证完成后，录制工具自动启动独立后台转码进程，不等待压缩完成即可返回；任务测试失败但媒体有效（`task-failed`）也照常转码。设置为 true 是用户明确要求保留时的例外，不走本节自动转码和清理流程。该选项不能阻止用户后来独立运行转码/批处理工具，历史清理仍需单独明确授权。

转码使用 H.264、CRF 26、30 fps，保持窗口分辨率（奇数尺寸只补一像素），无音频。进程降低优先级、限制两条编码线程，并串行处理多个 session，避免并发转码占满电脑。

正式输出保存至 `压缩素材/OTTY-screen.mp4` 和 QuickTime 来源的 `压缩素材/MAC-camera.mp4`；两路短测在 `压缩素材/preflight/` 下同名保存。只有完整解码、时长、尺寸、30 fps 及体积变小校验通过后，才会出现对应 MP4；随后再次核对已发布 MP4 和原 MOV 的大小及 SHA-256，确保 MP4 已落盘，再删除该 session 的对应 MOV，实际释放空间。删除不能直接撤销，保留的 MP4 为有损转换，不能恢复原 MOV。AVFoundation/TP 来源已直接输出 MP4，不重复编码或删除。

转码或校验失败、体积没有变小、原片指纹变化时不删除对应 MOV；若删除本身失败，已验证的 MP4 仍保留，状态和错误会记录，不覆盖旧输出。一个文件失败不阻止其他文件独立转码；只选本次 session 记录中的固定窗口 MOV，不扫描历史目录、不动已有 MP4 或抽帧。代码文字仍需抽帧复核，发布保持 pending。

进度分别查看 `screen-compression.json`、`camera-compression.json` 和 `preflight-{screen,camera}-compression.json` 的 `queued / encoding / validating / deleting-source / complete / failed`；其中包含原始/转换后字节数、缩小比例、输出 SHA-256、`source_preserved`、删除时间、实际释放字节数和错误。详细输出在 `日志/*-compression-*.log`，不会回写录制器的 `session.json`；后者保留原片当时的校验信息，当前文件及清理结果以压缩状态为准。

为此前已完成并通过校验的 session 补转码，可运行：

```sh
python3 tools/compress_otty_recording.py --session-dir /绝对项目路径/.../执行记录/<session_id> --ffmpeg /本次核实的/ffmpeg
```

该手动命令默认仍只处理指定 session 的正式 Otty MOV，不改变历史命令的删除范围。新增 `--all-window-recordings` 才处理该 session 记录的两路正式及短测窗口 MOV；自动录制器会传入此参数。拒绝尚未结束的录像、重复任务及覆盖已有 MP4，不批量修改历史原片。自动后台步骤对之后启动的录制生效；已运行的压缩进程保持启动时的行为。

## 已有 MOV 批量转换

用户明确要求批量处理历史素材时，使用以下命令；报告目录每次必须唯一：

```sh
python3 tools/batch_compress_mov.py --ffmpeg /本次核实的/ffmpeg --report-dir copis/宣传计划/05-Mosaico实机纪录/批量转码/<唯一批次>
```

工具只处理启动时项目内的 MOV 清单，包括历史正式录屏和短测。MP4 保存于原 MOV 旁边；已有同名 MP4 时尝试 `.30fps.mp4`，仍冲突则保留原片并报错。共用后台转码锁，逐个低优先级转换。活动录制/文件跳过，损坏或含音频的原片保留；每个输入与输出完整解码，校验通过且体积变小后才删除原 MOV。删除不可撤销，MP4 为有损保留版本。报告目录的 `manifest.json` 记录每个路径、指纹、校验、删除或失败结果及释放空间，`操作说明.md` 记录汇总；既有 session 校验记录保持历史原貌。

## 安全与验证

- session76 在当前 Otty 宿主上失败：系统 TCC 日志指出其 hardened runtime 缺少 `com.apple.security.device.camera` entitlement，禁止弹出授权，正常 requestAccess 返回 false。不是用户漏点授权；不能靠重试、改签名/entitlement、重置 TCC 绕过。原生AVFoundation分支未在此宿主验收；session77虽获Terminal授权，但桌面控制接口明确禁止操作该App，不换技术绕过。历史失败保留，不由后续替代来源倒填。
- 用户确认QuickTime预览窗无声采集后，session78实际完成两路8秒短测及两路120.01秒正式MOV，均无音轨、完整解码及各六帧复核通过；预览结束关闭，原片保留，发布pending。这仅验收`quicktime_window`来源与录制链路，不证明原生相机分支或设备任务成功。该次只读任务因loader `export_failed`/导出报告404而失败，素材与任务结果分开报告。
- 不录系统音频、麦克风或相机音轨；不回退全桌面/区域录屏，不改权限绕过拒绝。
- TP 兼容模式仅固定目标 `10.0.0.13` 和当前核对的 `profile_1`；URI 变化要重新审阅，不能默默换相机或处理 URL 中凭据。Mac 模式不访问网络，且只接受显式枚举的本次 video index/name。
- 既往只有录屏的执行不补造 TP 录像。新拍设备镜头必须标新 session 和实际时间。
- 本地原片可能包含工作区/人员，公开前脱敏、人工画面复核，发布保持 pending。不自动上传或发布。
- 单元测试：`python3 -m unittest discover -s tools/tests -v`。真实双路验收必须实际录制和打开视频，不能用单元测试代替。
- 离线转码实测：`OTTY_TEST_FFMPEG=/本次核实的/ffmpeg python3 -m unittest discover -s tools/tests -p 'test_screen_compression.py' -v`。额外生成临时 MOV，验证实际 30 fps 编码、完整解码和成功后删除；不使用或清理已有用户素材。

选项依据：[FFmpeg 文档](https://ffmpeg.org/ffmpeg.html)、[RTSP 协议选项](https://ffmpeg.org/ffmpeg-protocols.html#rtsp)，以及当前系统 `screencapture` 帮助。ffmpeg 临时路径不得硬编码成永久入口，重用前重新确认。
