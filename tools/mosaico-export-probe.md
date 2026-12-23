# Mosaico 导出失败元数据探针

`mosaico_export_probe.lua` 是独立、只读的 Lua 模块，不是导出器。session80 完成模块主机验收；session85 完成独立 Works 包装入口与传输契约验收；session82 已将内联该模块的 `Loom Diag 4323d2` 上传至 10.0.0.129 并精确读回，尚未在设备执行。

接口为 `inspect({source, output, report, missing_probe})`，返回固定形状的 Lua table。四个路径必须互异：源路径是受限 ASCII `/nand/` 绝对路径，其余为 `/nand/inbox/` 下的单层安全名称。必须由后续部署上下文绑定具体目标，不接受网络侧任意路径。

范围与保护：

- 只查询四个路径的 `storage.stat` / `storage.exists` 元数据；能力检查仅 require `storage`、`system`，检查现有全局 `io.open`，不 require `io`、不调用时钟。
- 不打开、读取、写入、移动、删除或执行文件；不运行旧 exporter、validator 或 Runtime。
- 返回布尔能力、固定状态、封顶 128 KiB 的大小及白名单错误码。不返回路径、文件内容或任意异常正文；封顶值必须同时看 `size_capped`，不能解释为实际大小。
- `exists=false` 不能证明不存在。只有 `stat` 的结构化第三返回值 `detail.code=ENOENT` 且无矛盾时才标记 absent/missing。旧两值、权限失败、未知 errno、异常或矛盾保留 unknown/partial 等状态。
- `state=inspected` 只表示元数据可判读，不表示源文件已导出、备份完整或 Runtime 成功。缺失测试名不一定不存在，以实际结果为准。

session80 在原 Otty 和有限双路录像内通过新探针 Lua 测试、38 项 Python 回归和旧 exporter Lua 测试。所有设备 API 是 mock，没有设备或网络请求；测试和解释器指纹保存在 session80 的 `代码证据/reviewed-inputs.json`。

模块本身不写报告；下述包装入口提供固定 binding 与受限报告机制。下一步需用户在 Works 中单击新入口一次，再于独立录制 session 受限读回同 nonce 报告。不能把本机 table 或上传成功当作设备报告；不要重跑旧一次性 Check、覆盖未知残留或借诊断执行清理、重启、刷机、自启。

## 独立 Works 入口（2026-10-21）

`mosaico_export_probe_entry.py`离线生成`launcher.json`及`scripts/diagnose.lua`，内联hash固定的模块。nonce必须为12位小写hex。本次新名称为`Loom Diag 4323d2`，与旧Check分开。私有binding只包含schema与固定source，部署时从`.secrets`读取；入口只读此binding，不读取source内容。结果JSON和stdout不包含私有路径或异常正文。

入口发现既有结果（exists=true或stat返回表）即ALREADY_USED并停止；仅在结果路径的stat第三返回值明确ENOENT、存在性无矛盾时，写入前再次检查后尝试一次`storage.write_file`。这是check-then-write，设备API没有已验证的原子exclusive-create，仍存在检查至写入之间的竞争窗口。旧stat两值、拒绝、异常或无法确认时不写，输出`stdout_only`。这种情况下没有持久的一次性标记，不能宣称反复点击也被可靠拦截；本次操作只点击一次。

磁盘结果中的`persistence=write_attempted_after_stat_enoent`描述写入尝试；stdout的`persisted`仅表示写函数返回true，后续仍需HTTP读取有效同nonce结果，不能只据标记确认持久化。若stdout_only且结果GET404，停止，不重跑入口；需另行准备受限日志读取。

`mosaico_export_probe_deploy.py`只上传不运行：固定10.0.0.129和本次session82，校验冻结代码/生成文件/私有binding指纹；新namespace碰撞则停止。最多24次HTTP/90秒，单次4秒，无代理、重定向、重试或清理。两个新目录与三个新文件逐项核对，launcher最后写入；POST前先记attempted_unknown，响应和逐字节读回分别记载。不支持把上传完成当作注册、执行、备份或Runtime验收。

session81 的 Lua 既有结果 mock 失败；修正后 session83 的传输测试暴露异常名/临时路径 fixture 问题，session84 又暴露录制预算 fixture 的时间顺序问题。各次失败日志和原片均保留；修正后 session85 的 13 项 Python、Lua 入口与基础 probe 回归全部通过，设备请求 0。session82 实际 21 个请求、5 个 POST 全部核对，三个文件精确读回；终态 `diagnostic_entry_uploaded_not_run`，不表示设备诊断成功。
