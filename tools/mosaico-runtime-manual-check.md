# 独立 Runtime Check（仅离线准备）

`mosaico_runtime_manual_check.mjs` 复用现有严格源码清单/冻结器，但**不调用**旧 `runSession()`、WebIM/Agent、旧Check loader或任何导出器。导入模块/调用 `prepareManualCheck(session)` 仅生成本地文件；没有网络传输入口。

生成新随机12位hex身份，冻结69个Runtime源及4个支持文件，共73项；生成只编译/加载依赖的validator（66个require），以及Works launcher、一次性manual入口、精确PENDING和计划。`main.lua`、HTTP/OTA worker不作为模块运行，installer/bootstrap仅编译；不执行完整Runtime、不初始化LVGL、不安装/自启。保留`require_touch=true`。

本地调用须放在新的live双路会话中，实际短测六帧复核后正式ready再执行。目标session已有目录，不能复用已有`runtime-source`/产物或覆盖。公开输出不得包含私有备份正文/源指针；session147的已验证备份只是一个Lua文件，不能称整机备份。

## 未来部署与手动执行边界

当前模块**没有实现/执行受限上传器或结果接收器**，`manual-check-plan.json`只是待审阅部署计划，不是设备授权或部署收据。不得用旧stage的`run`模式代替，因为它会自动请求Agent执行。

后续经上传授权，在新session和新双路内：只向新nonce的Runtime暂存目录和新Works目录写77个文件（73源＋v.lua＋PENDING＋manual脚本＋launcher），每项精确读回，launcher最后；不覆盖旧槽、不注册自启、不运行作品或重启。上传器仍须实现并用mock验证请求白名单、总预算、同nonce、碰撞/失败即停和不重试POST。

Works全部分页确认标题可见后，才准备另一个有界执行/读回session。缺标题不能自动重传或重启；一次普通重启需要用户另外授权。新基线必须重新核实设备身份、全部冻结源码/入口逐字节一致、manual slot精确PENDING、validator started/result未产生。不要让用户提前点。

只允许一次人工点击新`Loom Runtime Check <nonce前6位>`，记录本轮真实确认，不能复用Backup或旧Preflight确认。入口先核对PENDING，写STARTED并精确读回，最多调用一次新validator；无导出器/旧binding/私有源访问。非PENDING即拒绝，异常只写受限错误码。顺序guard**不是原子CAS**，不能宣称可抵抗并发外部改写。

validator写独立started/result，manual报告`COMPLETED/validator_returned`只说明匹配的validator返回，不等于编译/依赖/触摸或Runtime PASS。接收器需严格核对同nonce/路径、73项syntax与66项require及全部ok、未boot/UI状态，再分别解释触摸可用性。`READY_FOR_SEPARATE_UI_TEST`也只表明句柄可用，仍需另外验证LVGL、真实触摸、退出清理/Works恢复；`BLOCKED`不代表硬件损坏。绝不改`require_touch=false`或靠mock宣称真机通过。

失败不自动再点、重置PENDING、读取旧报告或重启。安装、激活、完整Runtime、HTTP实际调用及自启动均另走验收和授权。

## 离线测试

在新会话冻结审批、双路正式ready和联网阻断内执行：

```sh
LOOM_TEST_LUA=/本次核实的/lua node --test --test-reporter=tap tools/tests/mosaico_runtime_stage.test.mjs tools/tests/mosaico_runtime_manual_check.test.mjs
/本次核实的/lua tests/mosaico_runtime_validator_test.lua
/本次核实的/lua tests/ui_runtime_official_api_test.lua
```

固定TAP：Node24在Otty的默认报告器可能是spec，不能把格式解析失败误称测试失败或跳过证据检查。新入口动态测试执行真实生成Lua，覆盖非PENDING、STARTED写入失败/被替换、load/执行异常、缺结果、错误身份、boot/UI声明、owner变化、正常及编译失败报告。它是内存mock，不访问设备，不替代真机验证。
