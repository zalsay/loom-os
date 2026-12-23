# Loom IDEA 508：开发自测入口

从 Mac 的开发终端触发已经验证的固定自测：`IDEA Home → Launcher → Runtime Demo → Launcher → IDEA Home`。不刷机、不重启、不进入 Recovery，不运行任意脚本。适用于上一轮已正常返回 Home、设备仍是同一次启动的 IDEA 508。

日常回看结果不需要设备、摄像头或双路录制：

```sh
python3 -I -B tools/loom_idea_smoke.py 2026-12-10-ep04-idea-508-usb-smoke report
```

`report` 交叉核对四步 INTENT、ACK、APPLIED、设备状态和最终 Home，不单凭结果文件里的 PASS。输出不含设备 ID、Boot ID 或原始日志。`recording_validated` 表示会话里有技术校验记录，并不表示已人工审阅影片。

## 运行一次新的自测

在已核对的原 Otty pane 操作。先确认 Otty 的 CG 窗口 ID、QuickTime 的静音 FaceTime 预览 CG 窗口 ID，以及本机现有 FFmpeg 的绝对路径。不要沿用旧相机窗口 ID。

```sh
# 设置本轮的 loom_session、loom_otty_cg、loom_short_camera_cg、loom_ffmpeg 后：
python3 -I -B tools/loom_idea_smoke.py "$loom_session" prepare \
  --window "$loom_otty_cg" --camera "$loom_short_camera_cg" --ffmpeg "$loom_ffmpeg"
python3 -I -B tools/loom_idea_smoke.py "$loom_session" short
```

`prepare` 只写新的执行计划，不打开 USB 或录像。首次默认以上述已验收的 508 会话为基线；此后如上轮成功，用 `--from-session <上轮会话名>` 指向最近的成功归档。若设备重启、离开 Home 或上轮结果不确定，停止并重新核对基线，不自动恢复、重试或选别的设备。

短测结束后人工核看两路首、中、末帧。确认没有未保存内容后正常退出 QuickTime，再打开新静音预览并核对新的 CG 窗口 ID：

```sh
python3 -I -B tools/loom_idea_smoke.py "$loom_session" review \
  --fresh-camera "$loom_formal_camera_cg" --reviewed-and-quit
```

本轮真机执行获得明确同意后，用刚输出的确认值作为参数运行一条正式命令：

```sh
python3 -I -B tools/loom_idea_smoke.py "$loom_session" formal --confirm "$loom_confirmation"
```

正式录制复用现有 EP04 流程，两路进程就绪后自动派发一次。确认值绑定本轮计划、短测回执和新相机窗；不得复制到别的会话，也不能把命令返回 0 当作屏幕画面已审核。脚本使用已有隔离 Iris 运行环境，不安装依赖。超时、状态变化、录制中断或自测失败停在当时状态，保留已写回执；同一尝试不能再次执行。

结束后运行 `report`，分别核对录像和设备画面；确认录制已停止并落盘后正常退出 QuickTime，通过应用列表或进程查询单独复核。工具不替操作者关闭应用或发布素材。
