# IDEA 451：S31 OTA 只读采集

针对 447/450 核实的 Vibe 0.4.1 单 `ota_0` 布局：核对实际运行/启动槽、运行 app 描述符 ELF 摘要和 SDK 验证后的镜像摘要，读取两份 OTA 记录并调用固定版 ESP-IDF 的活跃记录选择器。两次采样不一致、读不完整或无法确定生效记录时关闭后续判断。重复采样不提供原子性，也不能代替将来由唯一写入者串行化前后读回。

不调用 NVS。固定版 IDF 的 `NVS_READONLY` 禁止通过该 handle 设置键，但 `Page::findItem` 遇到损坏项会进入 `eraseEntryAndSpan`，后者能更新 Flash 条目状态；`Storage::findItem` 也可能把页查找错误合并为 NOT_FOUND。451 仅检查 `sysmeta` 布局，不打开分区、不读键，向 450 明确回传两个 UNREAD；无论 OTA pending 还是 valid，均不给出确认或补写计划。没有集成应用任务或 RPC，也不改变设备运行态。
