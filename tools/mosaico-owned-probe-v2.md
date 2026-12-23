# Schema2 Slot 的受限传输

`mosaico_owned_probe_deploy_v2.py` 是独立v2工具。它不执行Works作品、exporter、validator或Runtime，不调用重启、刷机、清理或设置接口。它不会自动补齐会话、审核清单或私有binding；这些必须先经审阅准备。离线测试通过也不代表已经部署或完成真机验收。

## 两个分离入口

在项目根目录使用已核实的Python≥3.10运行，以下仅说明参数，不是当前设备操作授权：

```text
python -B tools/mosaico_owned_probe_deploy_v2.py deploy --session-dir <绝对部署会话目录> --nonce <12位小写十六进制>
python -B tools/mosaico_owned_probe_deploy_v2.py readback --session-dir <绝对读回会话目录> --nonce <相同nonce>
```

部署会话名仅允许`2026-MM-DD-ep04-owned-probe-v2-deploy-N`；读回仅允许`2026-MM-DD-ep04-owned-probe-v2-readback-N`，且必须是EP04的`执行记录`直接子目录，非符号链接。host108/109不符合此门槛，不能直接拿来部署。

每次请求前核对同会话的正式双路状态、配置一致、会话ID、原Otty与QuickTime窗口身份、时间、存活PID及剩余录像预算。设备IP固定`10.0.0.129:80`，下次部署前需独立确认它仍是用户设备，不扫描/猜其他地址。`device_requests_allowed`必须明确为true；本次host会话为false。

部署总量≤24请求/90秒，单请求timeout≤4秒；读回是独立≤1个GET/15秒。录像预留15秒，任何失败停止，不追随重定向、不猜凭据、不重试含糊POST。401/403立即停止；完整响应和大小限制仍适用，超时边界受底层socket调度影响，不声称实时系统级精度。

## 部署输入

`代码证据/reviewed-inputs.json`精确字段：

```text
schema: 2
nonce: 12位小写十六进制
inputs: REQUIRED_INPUTS中六个工具文件的实际SHA256映射
artifacts: launcher.json、scripts/diagnose.lua、slot.pending.json三项渲染字节SHA256
private_binding_sha256: 下述私有binding的字节SHA256
```

六个工具为本工具、`mosaico_owned_probe_entry_v2.py`、`mosaico_owned_probe_contract_v2.py`、`mosaico_export_probe_v2.lua`、两个只复用低层函数的旧helper`mosaico_export_probe_deploy.py`/`mosaico_check_deploy.py`。不调用旧v1 owned deploy入口，不修改helper模块全局变量。五个依赖有静态SHA pins；所有六个仍须通过本次清单核对。

仅部署读取`.secrets/mosaico-backups/<部署会话名>/binding-v2.json`；父目录逐级0700、文件0600、非symlink，≤2048字节、SHA吻合，JSON精确为`{"schema":2,"source":"<经审阅的/nand绝对源路径>"}`。公开记录不得包含真实源路径或binding正文；读回不读取该binding或私有目录。

先核对设备状态和新namespace无碰撞，再创建两个新目录，写diagnose、binding、canonical PENDING，launcher最后。四个文件逐字节回读，目录核对，最多6个POST。路径仅限新`/nand/apps/loom_slot_v2_<nonce>`和`/nand/inbox/v2_<nonce>-binding.json`、`-result.json`；不存在覆盖、删除或旧入口运行流程。成功仅为`slot_uploaded_not_run`，Works可见性、单次执行及Runtime另行验证。

## 单次读回

读回审核清单仅允许`schema`、`nonce`、六文件`inputs`，拒绝部署私有字段。只GET`/files/inbox/v2_<nonce>-result.json`，响应完整且≤8192字节，再用真实v2分类器判定pending/started/completed/error/unknown。v1或非归属报告保持unknown；404立即停止，不推断文件不存在、不补点旧入口。此入口不是自动轮询器。

两种操作各用独占0600净化journal；已有journal拒绝重放，失败保留当前请求计数及POST的attempted_unknown/accepted/verified边界，不记录正文、私有路径或原始异常。没有持久报告时，不把stdout或Running→Stopped直接当成通过。

## 当前状态

2026-10-23 session110已用全新nonce `c3790771bee8`完成一次仅上传：24请求、6项POST verified、四文件逐字节读回、launcher最后，显示名`Loom Slot V2 c37907`。主Agent审阅后以本session闸门和独占空pycache_prefix运行，不修改本工具；详见[110验收](../copis/宣传计划/05-Mosaico实机纪录/EP04-LoomRuntime上传与验证/执行记录/2026-10-23-ep04-owned-probe-v2-deploy-110/验收记录.md)。尚未确认Works可见、单次执行或新报告，未重启。不得直接重放该session/journal或点击旧入口。

实现与验收记录以EP04 session108/109为准。108审阅超时、未测试，失败原片保留；109独立验收结论见其`验收记录.md`。新工具不修改v1诊断或旧档案，也不放宽ENOENT、unknown与归属保护。设备现场stat契约、完整源备份和Runtime仍待真机证据。
