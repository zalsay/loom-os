# Backup preflight 受限传输合同

这是 session127 的 metadata-only 诊断的独立传输层，复用固定摘要的有界 HTTP 读体/目录/上传辅助函数，不调用旧 backup renderer/deployer，不改 helper 全局。无 CLI 自动动作。

`perform(session, nonce, manifest_sha, operation)` 只接受 `deploy` 或 `readback`，分别使用全新独立的 `2026-MM-DD-ep04-backup-preflight-{operation}-N` session。固定目标 `10.0.0.129:80`，无重试、重定向、猜密码、执行/发布/重启/设置/USB/清理接口。

## 部署

- 固定两新目录、六文件：新诊断脚本、私有 binding、两个新 backup PENDING 槽、自身 preflight PENDING 报告、最后写入的 launcher。不是上传/执行 exporter。
- 最多30请求/90秒：4个初查GET＋两目录各4请求＋六文件各3请求，8POST/22GET。每次新写前查碰撞，写后精确回读；部分失败留原状态，不清理/重置/续跑。私有binding回读仅内存比较，日志只有字节数/摘要，不含正文。
- 拒绝同nonce已有app和任一`owned-backup-<nonce>*`/`backup-preflight-<nonce>*` inbox名称（无论文件或目录）。不得复用060785或旧槽；本工具不证明nonce在已删除的历史中未曾使用。
- 本地私有binding路径 `.secrets/mosaico-backups/<session>/binding.json`，只允许schema1/同nonce/source的规范JSON；source不得碰撞任何本轮槽或app子路径。只本地读取指针，不读取源正文。

## 结果接收

独立session，最多一次GET/15秒，仅同nonce `/files/inbox/backup-preflight-<nonce>.report`，完整响应≤512B；不读status/binding/source/output/旧报告，无轮询或点击API。404、超长、截断、认证/重定向或非规范报告即停；原文不落日志，仅严格分类后的固定字段/摘要。PENDING/STARTED/ready都不代表备份或Runtime通过，永远`backup_verified=false`和`do_not_click_again=true`。

调用方仍须单独处理部署、Works可见、用户单次执行授权和结果接收；本层不证明点击时序/真实执行身份，不自动等待或要求再次点击。

## 本地与录制门槛

每次请求前重验同session双路正式ready、剩余时间/进程、全部输入SHA、本机module路径、manifest SHA及批准文件；部署还重验全部公开artifact和私有binding。session/代码证据/日志/artifact/private目录0700，审阅及私有文件0600、单链接、拒绝符号链接和读时身份变更。读回不访问私有目录或artifact。

manifest规范键：`schema=1, nonce, operation, inputs`；部署增加`artifacts`（`artifacts(nonce)`的五个公开文件摘要）和`private_binding_sha256`。inputs精确为工具`REQUIRED_INPUTS`；批准文件`PARENT.APPROVED`必须为manifest SHA加换行。日志独占创建，拒绝同session再次调用；源码任务仍须使用隔离空pycache和`-B`，磁盘SHA不能单独证明缓存模块字节。

这些是非原子读后写/上传，不能保证并发CAS、硬链接别名、现场固件一致性或bootstrap一定可写报告；网络deadline为检查点和单次socket超时，不是阻塞IO的硬截止。脚本/loader/IO故障仍可能PENDING/STARTED。不得为了“诊断ready”修改旧证据或放宽保护。新传输只经host/mock验收时不得称已部署。
