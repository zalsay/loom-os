# 全阶段受控 RAM 启动入口

`mosaico_ram_staged_launcher.execute()` 是显式调用的新入口；没有公开执行 CLI，导入不访问设备，也不替换历史 `mosaico_ram_launcher.execute()`。仍要求本次 RAM/CDC 风险授权、有效授权时间、双路录制 ready 的固定 SHA、私有双基线及固定 RAM 工件。授权字符串仅防误操作。

prepare（授权、录制、基线、工件、私有单次 attempt）、launch（Popen）、work（worker 等待）、verify（收据与两份读回、基线、授权和录制复核）均置于 `run_stages()` 的同一个子进程组内，默认45秒总预算。worker 使用原生产 `-m tools.mosaico_ram_launcher --worker` 入口，显式 `start_new_session=False`，继承受控组；不调用旧的独立组监督器。外层超时、父中断/异常或正常退出均清理组内后代，直接子进程由外层回收。部分文件保留，无重试、自动复位或擦写。

调用者必须在 Python 主线程且 `threading.active_count()==1`；无法据此探测原生扩展创建的线程，因此仍须使用干净的单线程专用宿主。fork/kill/reap 内核阻塞与调度停顿不承诺绝对墙钟上界；TERM grace 与回收属于截止后的清理。后代禁止 setsid/setpgid 脱离。单个 supervisor-result 文件可能在最终完成标记前写入，只有调用方获得成功报告才表示完整主机验收；文件单独存在不是通过证明。

离线测试断言精确生产 argv/cwd/env 后替换为本地 fake-worker 入口，使用真实进程与文件，串口和 ROM 为假对象。这验证适配器成功/拒绝/挂起/取消/后代清理，不证明生产 `-m` 正向 exec、CDC、RAM 执行或真机读回已通过。现场有效请求尚未调用，deployment_ready=false。下次设备试读仍须新 session 双路和明确的固定4KiB试读授权。
