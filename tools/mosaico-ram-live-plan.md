# 固定输入的 RAM 试读计划

`python -B -m tools.mosaico_ram_live_plan --plan <已存在的独立session绝对路径>` 只检查本地输入并输出 JSON 计划与规范摘要，不枚举 USB、不查询录制器、不创建 attempt、不打开串口。没有执行 CLI。准备环境须为固定 Darwin 专用 Python、esptool5.6.0/pyserial3.5；私有父目录预先0700，attempt 必须不存在。

计划绑定五个已审源码摘要（包括Darwin录制器身份查询helper）、规划器自身摘要、固定官方 RAM 工件、私有299基线摘要、session 与唯一 attempt。身份查询不再启动setuid ps，未知/拒绝仍fail closed，不放宽录制、设备或授权门。范围固定为 NOR `0x2000` 起4096字节读两遍，RAM工件7716字节；不允许覆盖参数、重试、自动复位或Flash擦写。基线正文不会返回或记录。计划不是授权，也不是对恶意 Python 的安全隔离。

未来获明确设备授权的干净单线程调用方才可调用 `run_approved(plan, plan_sha, ready_sha, ack=..., approved_at=...)`：先验证本次授权，再校验计划及录制SHA，重新构建计划，完全匹配才调用一次 staged.execute。失败不重试。授权字串只防误操作，不自动表示用户已经批准；本轮不调用真实适配器。

规划/本地哈希在 staged 的45秒预算之外，不能声称全部调用45秒内完成。实际prepare/Popen/work/verify的监督与单线程/原生线程/内核阻塞限制沿用 [staged说明](mosaico-ram-staged-launcher.md)。旧控制器会在预算内重新核授权、双路录制余量、设备身份、单次消费及读回收据。

官方通用stub存在擦写能力，虽然主机只允许受限读取，RAM启动仍会改变易失状态，CDC控制线也可能导致状态变化；失败后stub可能继续运行，不自动复位。真机试读必须另明确授权、新session双路、当前唯一CDC身份及固定私有基线；主机PASS不等于设备/恢复/Runtime验收，deployment_ready=false。
