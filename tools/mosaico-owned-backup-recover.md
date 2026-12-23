# session122 已有结果只读恢复

独立生命周期，不重新prepare、接受新点击或恢复失败Python实例。只支持122已确认的同nonce历史任务；没有运行API、POST、上传、重置PENDING、重启、轮询或重试。历史do_not_retry保持原样，表示不能重试旧实例/作品；当前独立授权仅允许读取已有结果。

新session名`2026-..-..-ep04-owned-backup-recover-N`；新0700目录/0600独占journal和私有备份，不复用122目标。复用原Otty，重新双路8秒短测/六帧与正式ready。导入前冻结源码和独占空pycache；正式每请求核对新gate、代码/产物/旧证据pins。

`reviewed-inputs.json`精确schema1/mode=recover_existing_only/nonce/五项inputs/两个artifacts/prior。prior只含固定122 session_id及其真实CLICKED.json/失败journal摘要；PARENT.APPROVED为manifest SHA加换行。全部0600、无symlink、多link拒绝。旧日志须5个精确完成的GET基线、无POST、click_confirmed/execution_authorized/baseline_verified、仅click_receipt_stale失败且未验证备份；收据必须相同session/nonce，旧首次接受时距收据≤60秒并在原窗口内。恢复时不伪造新时间、不把旧收据当“刚点击”。这些是本机证据，不能证明独立物理点击或防LAN伪造。

`BackupRecovery(...).recover_once()`最多30秒checked budget/5GET：status身份→launcher与export.lua逐字节→同nonce一次report。仅规范COMPLETED再一次output≤128KiB，大小/SHA/fsync/完整本地读回/私有fd身份检查后才recovered_backup_download_verified。新目标`.secrets/mosaico-backups/<新session>/source-backup.bin`不公开正文。HTTP/报告分类/私有fd原语来自固定SHA的接收器，不修改其fresh-click保护，不调用其prepare/confirm/receive。

PENDING/STARTED在4GET后返回recovery_not_completed，404/认证/重定向/异常停止；不取output、不再点、不轮询。完整下载是公开报告匹配的复制字节，不是整个设备或并发不可变源快照；HTTP明文且未签名，只限可信LAN，Runtime/validator仍未运行。

测试只用FakeDevice，必须阻断真实socket和HTTP构造器；真实恢复须离线测试通过、主Agent审阅当前SHA与精确历史证据、另放行本session DEVICE.READY，不能用测试自称成功替代授权。源正文、private binding、旧4323d2/Check报告和旧私有占位均不读取。
