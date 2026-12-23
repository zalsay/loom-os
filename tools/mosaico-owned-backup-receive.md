# Owned Backup：单次报告与完整输出接收

这是主机侧独立接收器，不修改既有上传器、设备exporter或其SHA pins。没有自动运行作品的接口，也没有POST、网络扫描、源码路径/binding读取、清理或重试。

## 前提与边界

- 新建独立 `2026-..-..-ep04-owned-backup-receive-<id>` 会话，复用原Otty并重新完成双路8秒短测/正式ready；不得复用上传或重启session的门槛。
- 用户确认新Backup可见不等于执行授权或已经完成备份。正式执行前由用户授权，只由同一操作者单击一次新入口；不点旧Slot/Diag/Check。
- 主Agent冻结、审阅接收器自身、三项既有输入及两公开入口产物。manifest含schema/nonce/inputs/artifacts，不含source/binding；批准文件是manifest精确SHA加换行。所有本轮目录0700、审阅文件/产物0600并拒绝symlink。
- 使用独占空pycache前缀、禁写字节码，并在导入前验证源码SHA，避免旧缓存脱离源码pin。模块导入路径及每请求输入/产物SHA重新核对。
- 固定目标 `10.0.0.129:80`，通过HTTPConnection直连；不得配置代理或凭据。401/403、重定向、非200及异常立即停止。

## 三个阶段，同一不可恢复实例

```python
with BackupReceiver(session, nonce, reviewed_manifest_sha) as receiver:
    receiver.prepare()        # 仅5个GET，成功才进入backup_click_ready
    # 调用方限时等待真实用户的一次点击确认，不能自动点击或假造确认。
    # 确认后创建同session/nonce、0600的CLICKED.json，真实时间、独占发布，不覆盖。
    receiver.confirm_click() # 无网络；首次确认须在收据时间60秒内
    # 此后才有界等待（例如35秒）；等待时继续检查pins/双路gate，不轮询设备。
    receiver.receive_once()   # 报告仅1 GET；仅COMPLETED再下载1 GET
```

prepare最多30秒checked budget/5 GET：设备身份→launcher→export.lua→精确report PENDING→精确output PENDING。它不读取设备private binding或原始源。开始须剩余至少125秒录像；每GET均验证同一session、窗口身份、活着的双路PID、代码pins与剩余15秒门槛。双路gate是调用方进程/时间证据，不保证场景内容或用户操作真实性。

准备前独占创建0700私有目录 `.secrets/mosaico-backups/<session>/` 和0600空的 `source-backup.bin`；这只是保留位置，不是备份。已有journal/私有目录不复用，失败后不删除或重新创建。

CLICKED.json精确三个字段：session_id、nonce、带时区的clicked_at。首次接受时需不早于此实例ready、不晚于当前时间且不超过60秒；拒绝额外字段、重复JSON键、错nonce/会话、旧时间、未来时间、不安全模式、symlink或多link。这个文件是主Agent对用户确认的记录，不是工具自动证明用户已授权/点击。调用方不得提前写入或把旧时间改晚。

`confirm_click()`只允许一次，5秒本地checked budget，不发网络请求；失败消耗生命周期，不能改收据后再接受。成功保存仅在本实例内的收据SHA和dev/inode/mode/nlink/size/mtime/ctime，记下接受时刻，并启动独立的**60秒单调时钟预算**，覆盖后续等待和整个接收过程。不再次把已及时接受的确认按原始clicked_at判过期。重复确认不得续期，改墙钟也不续期；不持久化可跨进程恢复的授权。

等待后及每个请求前、报告后、写入前/最终核验均复查同一收据指纹、pins和gate；同正文替换inode、改内容/重排JSON、改权限/时间/链接等都拒绝，不能用新的文件代替已接受的确认。显式确认后35秒等待，再最多20秒接收，可落在60秒接受预算内。首次确认延迟40.020秒再等待35秒也是合法路径；不是放宽首次60秒新鲜度。超过接受预算、gate撤销或任何异常即停，不追加GET。

为兼容原有立即接收用法，未显式确认的`receive_once()`会先调用一次`confirm_click()`；若调用方需要等待，必须先显式确认再等待，不能通过私有`_click_receipt()`代替接受阶段。历史task/收据/manifest保持原样，不能修改session122或直接重试它。该实例也不能恢复已点击但错过接收的旧结果；恢复须另行审阅独立GET-only通道，不重新prepare/运行作品。

receive_once最多20秒checked budget/2 GET，开始须剩余至少35秒录像。总共最多7 GET；没有自动轮询或重新接收。报告最多1024B，仅接受既有Lua exporter的schema1/version1/同nonce/role=report的精确LF文本：PENDING、STARTED、或COMPLETED（source_bytes/output_bytes为规范非负整数、两者相等且≤128KiB、小写64hex SHA-256）。重复/额外/未知字段、CRLF、缺换行、错误schema/nonce/role、超限均拒绝。仅stdout的completed不算报告。

PENDING或STARTED返回backup_not_completed、保留现场、禁止再次点击，不下载output。不推断缺失/零字节或故障根因；404也停止，不宣称设备文件不存在。

仅COMPLETED才完整下载同nonce的固定output槽≤128KiB，独立校验实际字节数和SHA后写入已保留的私有文件，再fsync、完整本地读回/重新计算SHA。最后核对inode/普通文件/单link/0600/私有目录0700及录制/时间门槛，通过才记backup_download_verified。空源合法，必须是0B且空串SHA，而不是默认把未知当0。

HTTP响应完整读取：明确身份编码、不跟随重定向，拒绝畸形或冲突的Content-Length/Transfer-Encoding，限制响应大小与每次socket超时（≤4秒），分块检查阶段deadline。它是有界检查预算，不是能原子中断所有本地文件系统调用的硬实时保证。超时/不完整/超限不重试。每次请求发送前持久记录attempted_unknown和准确尝试次数；私有正文、原始异常和源路径不进入公开journal。

## 失败与隐私

- prepare/confirm/receive均在开始时消耗各自单次机会，异常后不重试；私有空文件或部分写入保留，但backup_verified=false。接收的20秒预算同时受接受确认后60秒总预算限制。重启Python/Lua或保留PENDING不授权再次点击。
- 接收器无CLI自动执行链。真实执行session的限时等待、用户单次授权、导出完成后的适当等待以及CLICKED收据必须另行审阅/准备；本工具的离线通过不能替代该session。
- 既有exporter有非原子CAS、并发/同尺寸源改写/别名风险；接收器验证的是被复制字节与报告的匹配，不是源的不可变快照、签名认证或整个设备备份。HTTP未加密，仅可信隔离LAN。
- 本地fd/inode/mode检查不是对恶意本机并发修改的原子防护。不要并发运行；原始私有备份不加入Git、显示在Otty、上传或发布。公开日志只有nonce、状态、大小和摘要，发布仍须全片隐私审查。
- 成功备份不等于validator/Runtime/开机入口/HTTP模块控制通过；后续验证独立开展。

## 离线验收

`python -B -m unittest tools.tests.test_mosaico_owned_backup_receive -v`

按项目live流程在原Otty新双路下执行，并在测试进程禁止真实socket连接和真实HTTP构造器；所有传输仅FakeDevice。还须运行既有四组Lua/74项Python回归、核对31项旧输入不变。主机通过后才另建真实设备session，不能请求设备来补充mock结果。
