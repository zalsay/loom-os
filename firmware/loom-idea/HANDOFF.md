# 354退出交接审计：完成标志不等于资源释放

本轮仅固定343真实来源与危险行为证据；不修改生产代码，不接353候选，不生成overlay，不编译SDK，不执行Lua VM或设备。15项主机探针的PASS表示预期危险/对照分支被观察到，不表示缺陷修复。

## 已观察的真实接口缺口

1. `lua_lvgl_quiesce_runtime`先清initialized；`deinit_runtime`随后close失败保留owner/session。exit cleanup丢弃错误，且下次可能因initialized=false跳过。不能将quiesced当released。
2. session cleanup为void；锁超时仅返回。真实prepare-close消费该回调后仍返回OK，无法携带“清理未完成”。完整VM退出路径中的cleanup→lua_close仅静态核对，主机探针没有运行VM或关闭真实状态。
3. job STOPPED/DONE等终态只说明slot状态；不包含显示资源收据，不等同任务join。adapter已paused时不核ack，自worker暂停也不等外层回调返回。raw task字段置空不等同线程、ISR和观察者全部退出。

## 下一关协议提案（未实现）

请求提交 → dispatcher取出 → 外层callback归还/producer drain → 资源清理收据 → VM可关闭 → job终态应区分。提交成功、取出成功、quiesced和released必须是不同状态，不合并为单个ESP_OK。

- 退出请求只排队，不在LVGL worker、自身回调或ISR内等待自己归还。由独立、稳定生命周期的dispatcher持有owner/generation和请求引用。
- 外层callback、touch handler、raw observer与生产者有显式in-flight门及最终归还屏障；暂停标志/volatile/递归锁/固定延时均不是完成证明。worker停止需有实际退出确认，不能把字段NULL当join。
- cleanup改成可回传的结果/收据；锁超时、回调未归还或清理失败向上保留原始错误。不得在失败后继续lua_close；必须保留活VM、稳定owner和资源引用并进入隔离态，不自动重试或重新获取同slot。
- VM关闭前核验同owner、同generation、同请求的释放收据；所有Lua refs已对活VM排空、显示/输入资源安全移交后才允许关闭。VM层需能表达blocked-cleanup，避免栈内Lua指针在任务退出后悬空。
- job区分stop_requested、execution_terminal、cleanup_blocked、resources_released和task_joined；兼容现有API时不能默默把STOPPED升级为释放成功。等待须绑定expected_job_id/generation，防止slot复用/过期信号误认。

下一轮先实现有错误回传的VM生命周期候选与静态所有权设计，加入失败不关闭VM、回调归还前拒绝清理、重入及job身份保护的离线测试；再决定如何接353。不得直接接线、靠反复close或延时绕过失败。

## 主机探针边界

`verify_exit_handoff.py`硬绑定9个来源文件，提取12个真实函数运行、7个真实函数仅静态核对。C harness的类型、RTOS调度、close后端和release是显式fakes，资源字段只是标记；15个进程是顺序分支探针，不是竞态/RTOS/Lua VM真实性证明。ASan/UBSan仅检查该主机程序。任何结果均不改变runtime_ready=false、deployment_ready=false。
