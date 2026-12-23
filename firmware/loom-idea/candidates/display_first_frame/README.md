# IDEA 384：Mosaico TE 首帧

`loom_render_start_frame` 是 383 `start_and_wait` 的独立实现，由
同一个驻留 owner/render task 同步调用。仅接收 480×480、RGB565、
PARTITION 的 TE compose 端点。它把整帧完整铺成八个水平色带，不
接管触摸，不留后台渲染任务，也不保留借用的 presenter/缓冲区。

目标构建用 `presenter_overlay.c` 替代（不同时编入）被冻结的
上游 presenter 编译单元。新精确围栏在提交前取得 active ticket，
在提交后等待端点的 submitted、DMA transfer、present 三个水位
都等于同一个新 ticket；不使用允许 scanout 尾帧的通用
`quiesce()`。先后校验初始 producer/generation，只是针对 383
串行启动契约的令牌检查，不把 `presenter_validate` 当作已提交
租约查询。

接受范围只到软件端点对该帧的完成确认，不是扫描时序或可见画面的
实测。预算是协作式的：若上游提交阻塞，不能抢占其中的调用；
一旦返回超时或失败，不发回执，不自动重试。预提交活动帧走
正常 cancel；已被端点接受的 DMA 不会因为超时而被撤销或释放。

目前未接入默认固件 main，也没有为独占会话的真实 handoff
提供 activate/quiesce 回调。主机使用模拟端点和时钟执行实际
栅栏代码；S31 用冻结 SDK 编译真实 presenter overlay，但不刷机。
