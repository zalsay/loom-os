# 独立 Runtime Check 受限传输核心

`mosaico_runtime_manual_transport.mjs` 是可注入传输的协议核心，**没有网络适配器、CLI 或默认联网行为**。本轮只做离线 mock 验收；不能拿它直接操作设备，也不能用旧 stage 的 `run` 入口补位。

`loadBundle(session)` 重新核对73源、66模块清单、validator模板和三件manual产物，得到不可变的77文件上传清单。使用现有149候选时保持nonce `343a39c9b2f4`；不重新生成或覆盖。每个独立操作都须由未来live驱动绑定真实授权和新双路会话。

## 协议约束

- 上传：身份GET、apps/inbox新namespace碰撞检查、非递归mkdir、目录回查；每文件写前检查碰撞，POST一次并精确字节读回；launcher最后。最多400请求/240秒，每请求最多5秒、响应大小受限。失败即停，不重试、不清理、不重置、不重启。固件没有条件写入/CAS，因此写前检查不能抵抗外部并发篡改。
- 人工执行准备：独立GET-only接收实例，重新核对设备、全部77文件、精确PENDING，以及新started/result均404，共80GET；成功后120秒内接受当前用户真实单击确认。不能复用其他实例/Backup/旧Check的确认。
- 确认后35秒settle，再一次读取manual、started、result；最多总83GET（硬预算84）。无轮询/重试。COMPLETED只表示validator返回，只有73syntax与66require逐项身份/顺序/布尔结果及未boot/UI声明全部合格才返回compile/require证据。BLOCKED不等于硬件坏；READY也不等于触摸功能或Runtime验收。
- 所有JSON拒绝重复键、无效UTF8、非有限数、尾随数据、过深嵌套；manual/started使用精确字段。响应不得重定向或自动重试。

## live驱动仍待实现的边界

核心强制调用方提供 `exchange`、`guard`、`journal` 和精确操作scope；**scope字符串/收据digest不是认证或设备授权**。本轮mock只验证接口调用顺序，不能证明真实HTTP wire framing或持久化fsync。

未来驱动必须固定10.0.0.129:80、禁代理/重定向/重试、完整受限读取响应、强制socket总超时及AbortSignal；每次请求前重新核验冻结文件/双路ready/两PID/剩余时间。journal必须独占0600、fsync并核对身份，才能返回true。点击收据只在当前用户确认后真实独占创建，绑定新session/nonce并核验；不得从mock构造收据。`monotonicNow`仅为测试注入；live必须固定系统单调时钟，不允许配置替换。

live驱动与HTTP适配器还需独立mock审查/冻结。之后才另授权“只上传并读回”；Works可见性、必要时单次普通重启、单次人工运行均分开授权。本轮上传、设备GET/POST、Lua运行、Runtime/安装/HTTP/自启/刷机均为0/not_run。

## 离线测试

新双路ready并禁网后执行（显式TAP，Lua路径须先核实）：

```sh
LOOM_TEST_LUA=/actual/lua node --test --test-reporter=tap tools/tests/mosaico_runtime_stage.test.mjs tools/tests/mosaico_runtime_manual_check.test.mjs tools/tests/mosaico_runtime_manual_transport.test.mjs
```

测试使用内存设备和虚拟单调时间，不打开socket，不等待/伪造真实点击。逐一注入77个上传位置和77个读回位置故障，保留错误不前进的证据；mock通过不是设备部署通过。
