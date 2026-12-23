# Runtime 传输 IO 适配层（离线验收节点）

`mosaico_runtime_manual_io.mjs` 提供三个构件，无 CLI、导入副作用或默认设备请求。不能把它当作已授权部署器；不调用旧 stage run。

- `createFixedHttpExchange(bundle)`：真实 Node HTTP 实现，只允许固定 `10.0.0.129:80` 与该77文件候选的有限路由、匹配写入大小/SHA；不使用环境代理，不重定向/池化/重试。每请求≤5秒总时限，支持 AbortSignal；限制头部和正文，拒绝重复/冲突 framing、压缩、认证失败、3xx、截断、trailer 和升级。一次网络错误后实例不能继续。使用 Node 严格 HTTP parser；离线 fake request 测试不等于真实设备 wire 已验收。
- `createDurableJournal(canonicalDirectory, relativeName)`：独占新建、NOFOLLOW、0600、单link；目录与文件 fsync。每行仅有限路由/seq/state/大小/SHA/status 或确认摘要，拒绝正文及额外字段；attempt在response前，不可跳seq或在模糊attempt后继续下一请求。返回true前完整写入、fsync、独立读回并核对路径/文件身份/权限/内容；失败保留原日志并poison，不删除或重建。
- `createRecordingGuard(options)`：冻结setup和显式pins大小/身份/SHA；每请求重查ready flags、两路短测PASS、正式recording/任务ready顺序、两PID、两路剩余时间、时钟与身份稳定性。调用方的`inspect`必须重新读取当前两窗口CG身份及Screen Recording权限，最多2秒；检查前后再核对输入及时间。默认不保留MOV，拒绝preserve=true。offline_validation必须device_requests_allowed=false；upload/receive必须匹配操作scope和true。过去session的verified_window字段不能冒充当前窗口检查。

测试注入集中在显式`offlineTestOnly`，生产factory不允许host、transport、PID/clock覆盖。mock会创建和清理自己持有的临时日志/夹具，不读私有备份、不创建真实点击收据。

## 尚未实现/验收

**尚无完整live CLI/驱动。** 下一关需把固定实时窗口inspector、真实用户scope审批、冻结候选/迁移清单、新会话与上述构件以不可配置替换的入口绑定；接收侧还需独占真实点击收据与状态交接。adapter的scope字符串、SHA或任意调用方提供的inspect不是设备认证。不可据本轮mock通过直接上传。

只上传与人工执行分别授权；接收仍先80GET精确基线→当前用户单击确认→confirmClick→35秒settle→最多3报告GET。READY/COMPLETED不等于UI/触控/Runtime运行；require_touch=true不变。固件无CAS，写前检查无法抵抗其他并发写入。

## 定向回归

在新双路ready及禁网guard下运行四组Node测试（新增IO、既有stage/manual/core）与两组Lua。断言无skip、零设备socket，实际候选仍343a39c9b2f4/77文件；不改149候选、旧pins或真实收据。历史MOV已转MP4的证据须单独审阅迁移映射，不伪造原MOV存在。
