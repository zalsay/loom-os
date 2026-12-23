# Runtime live 薄驱动

`mosaico_runtime_manual_live.mjs` 将固定 HTTP、真实 fsync journal、冻结输入门控和异步 macOS inspector 绑定。导入不联网。生产入口不接受 transport/host/clock/inspect/candidate 覆盖；测试注入只在显式 `offlineTestOnly`，不可作为设备执行入口。

本轮只做离线验收；没有真实授权文件、上传、设备请求、点击收据、重启或 Runtime 启动。旧 stage 的 run 模式仍禁止使用。

## 准备与授权（未来单独执行）

固定候选149：nonce `343a39c9b2f4`，manifest SHA `38c343451a47554f55a6c4752e389b5294f47e6f3ec171b5ddfa578dbb2f324a`。不会重新生成候选。只上传和接收须使用不同的新session及用户当前明确授权。

1. 复用当前 Otty，新建独立 session 目录，准备双路 setup；`device_requests_allowed:true`，`operation_scope` 精确为 `runtime_manual_upload` 或 `runtime_manual_receive`。`task` 精确为 `[node绝对路径, 本驱动绝对路径, scope, session绝对路径]`。不保留MOV。
2. 取得真实用户授权后，主Agent记录0600 `USER.AUTHORIZED.json`：`schema:1,session_id,nonce,scope,actor:"user",observed_at,request`。记录的是主机收到用户要求的时刻，不是设备事件；15分钟内开始。审批摘要是完整性保护，不是设备认证或用户身份的密码学证明。
3. 用系统 `/usr/bin/clang -fobjc-arc -framework Foundation -framework CoreGraphics tools/mosaico_runtime_inspector.m -o <session>/代码证据/runtime-inspector` 编译；源文件和二进制均冻结。helper仅查询两个目标窗口及其owner进程、两个screencapture进程的微秒启动时间/路径/完整参数；不请求权限、不录制、不操作UI、不读取无关进程参数。执行超过1.5秒时终止helper，任何失败停止。
4. `requiredLiveInputs(repo,session)` 返回必须显式审批的完整集合：生产实现、73当前源与73冻结源、manifest/validator/manual产物、录制/转码实现、setup、用户授权、helper二进制。不得按扩展名通配排除安全输入；历史媒体迁移另审，不纳入逐请求小文件列表。
5. 独立审阅字节/SHA后创建0600 `LIVE-REVIEWED.json`（schema1、session_id、nonce、固定host/port、operation_scope、setup_sha256、inputs数组[path,sha256]）；再创建0600 `LIVE.APPROVED`，内容为审批文件SHA加换行。不能直接沿用离线测试审批。新短测实际六帧通过、正式两路ready后才启动。

每请求在 fsync attempt **前后**两次重新检查；journal耗时不会越过片尾继续开socket。PID只存活不够：核对screencapture精确argv、目标窗口/时长/输出路径、微秒启动身份以及Otty/QuickTime owner身份。窗口检查为真正异步子进程。每次检查前后冻结输入不变，失败后实例不可恢复；journal保留，不覆盖、清理、重试或自动重启。

## 接收与真实点击

接收实例80GET精确基线后独占发布0600 `CLICK-READY.json`，包含session/nonce/随机challenge/当前审批SHA和120秒确认窗口。此时才请用户只点新Works入口一次。主Agent只在当前用户真实反馈后创建0600 `USER.CLICK.FEEDBACK.json`：

```
schema: 1
session_id / nonce / challenge: 来自本实例 CLICK-READY
kind: current_user_single_click_feedback
observed_at: 主机收到当前反馈的真实时刻
feedback: 当前用户反馈原文的简短摘录
```

禁止预造、复制旧反馈或回填物理触摸时间。CLI等待此文件至多120秒，持续检查录像。文件须单link、无symlink、时刻在ready之后；接收侧独占fsync并完整读回`CLICKED.json`，明确`physical_touch_at:"not_measured"`。同一个不可恢复实例先`confirmClick`，再35秒无网络settle，最多3报告GET；持续核对原反馈/收据字节和文件身份，任何篡改即停。

COMPLETED/COMPILE_REQUIRE_ONLY/READY只表示本次候选编译与require检查，不表示真实UI/触控、Runtime启动、安装、HTTP控制或自启通过。`require_touch=true`不变。固件无CAS，单操作者和写前检查不能抵御设备端并发写入。真实HTTP wire和设备兼容性仍须另授权的首次只上传现场验证。
