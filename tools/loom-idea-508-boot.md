# Loom IDEA 508：Launcher 开机自启动验收

508 的设计是正常开机自动进入 Loom Launcher；Runtime Demo 则留在菜单中，由用户或已授权的固定自测打开。退出 Launcher 回到 IDEA Home，不改变下一次启动入口。

## 已有证据

[508 安装后首启](../copis/宣传计划/05-Mosaico实机纪录/EP04-LoomRuntime上传与验证/执行记录/2026-12-10-ep04-idea-508-first-demo/验收记录.md)拍到了三卡片 Launcher。设备在任何 `OPEN_DEMO` 指令前就返回了 Launcher、修订 1、票据 0；已核对为新的 508 Boot ID，稳定采样期间崩溃计数为 0。这里的前一启动是原有 Vibe Recovery，**不能代替已安装的 508 普通重启**。同 Boot ID 的 USB 一键自测也不能补上这个证据缺口。

可用现有证据离线复核，无需保留原 MOV：

```sh
loom_first='copis/宣传计划/05-Mosaico实机纪录/EP04-LoomRuntime上传与验证/执行记录/2026-12-10-ep04-idea-508-first-demo'
python3 -I -B tools/loom_idea_508_boot_report.py \
  "$loom_first/VIBE.BASELINE.json" "$loom_first/AFTER.STATUS.json" \
  "$loom_first/LAUNCHER.READ.json" "$loom_first/INSTALLATION.READ.json"
```

输出 `transition: retained_vibe_to_508`，不能用作普通重启通过的依据。两类结果均不从 Boot ID 推断重启触发方式，也不把 Launcher 自启算作 Demo 自跑。

[508 普通软件重启](../copis/宣传计划/05-Mosaico实机纪录/EP04-LoomRuntime上传与验证/执行记录/2026-12-11-ep04-idea-508-normal-restart/验收记录.md)的相机画面确认 Launcher 自启；但旧脚本在开机约 1.96 秒时查询到 `OFF`（修订 0、票据 0），提前结束，未采到两份稳定回执。现有验收记录保持不变，不用离线测试补写真机结果。

[同一 Boot ID 的只读补验](../copis/宣传计划/05-Mosaico实机纪录/EP04-LoomRuntime上传与验证/执行记录/2026-12-10-ep04-idea-508-same-boot-followup/验收记录.md)取得两份修订 1、票据 0 的 Launcher 回执，并确认 `main_app`、uptime 递增、崩溃计数为 0。结合原重启录像，普通重启自启的功能证据已齐；原脚本失败记录保持不变，新版 10 秒等待仍未在一次新的真机启动中演练。

## 普通重启的自动验收

1. 获得一次正常重启的单独授权，新建双路录制会话。两路正式就绪后，复核当前设备、已确认的 508、正常模式、IDEA Home，以及重启前的新鲜 `FINAL.json`（状态和 Home 回执）。不直接拿昨天的文件作为新鲜基线。
2. 只执行一次已授权的正常重启，不进入 Vibe/Recovery，不更新任何镜像。[验收脚本](loom_idea_508_restart.py)将重启应答后的重连及全部读回限制在 24 秒内。确认同一 USB 对、同一 508 镜像、新 Boot ID 后，最多等待 10 秒让界面就绪。只有同一新 Boot ID 的精确初始 `OFF`（视图、修订、票据、动作、结果均为 0）可以每 250 毫秒重新只读查询一次；保存为 `LAUNCHER.PROBE-NNN.json`。`LAUNCHER.READ.json` 只保存首份合格的 Launcher 回执。随后取相机检查点、读回安装状态、约一秒后复查 Launcher，最后采集同一 Boot ID、uptime 增长的 STATUS。观察期间不发送 REOPEN、OPEN_DEMO、触控或其他导航动作。
3. 用以下命令核查同机、同 508 镜像、新 Boot ID、两份未经操作的 Launcher（修订均为 1、票据均为 0）及已确认的 `main_app`。另独立检查相机实际拍到 Launcher。异常、掉线或超时停下，不重启第二次补证；不把同镜像的新 Boot ID 单独视为正常重启证据。

```sh
python3 -I -B tools/loom_idea_508_boot_report.py \
  "$loom_run/FINAL.json" "$loom_run/AFTER.STATUS.json" \
  "$loom_run/LAUNCHER.READ.json" "$loom_run/INSTALLATION.READ.json" \
  --same-image --launcher-again "$loom_run/LAUNCHER.RECHECK.json"
```

`INSTALLATION.READ.json` 沿用历史格式：`state` 是安装状态，`post_status` 是末次 STATUS，且 `confirmed=true`、`read_only=true`。两个 Launcher 文件存已解码回执，不混用屏幕帧票据。普通软件重启和物理断电上电分别记录；这次若只做软件重启，不把物理冷开机标为已验证。

本次等待逻辑只经 16 项定向离线测试验证（12 项流程模拟、4 项证据校验），未连接设备或重启。已消费的历史重启授权不可用于新会话。
