# Loom IDEA 509：用设备时钟驱动 Runtime Demo

508 的固定 Demo 已在板上通过，但快进虚拟时钟，只验证服务和定时器逻辑。509 继承已封存的 508，仅替换生成的 Launcher Lua 内容和一个 Launcher 所属 Lua VM 内部的时钟绑定。已安装的 508 不受影响。

- 仍由用户打开 Local Demo 或走已有固定自测入口触发。Launcher 显示“Running timer test…”，继续处理 LVGL 事件，每轮采样 ESP 单调时钟并推进 Runtime；不忙等，不让 Demo 在开机时自行运行。
- 服务登记两个定时器：第一个 120 ms 到期并仅执行一次；随即停止服务，释放第二个 360 ms 定时器。在第二个原定到期时间复核没有残留回调，才显示 `Runtime PASS` 并报告原有的成功回执。120/360 ms 为计划间隔，不是上板测量值。
- 时钟倒退、事件循环跨越两个期限、超过 750 ms 或 128 次步进都不会伪报成功；退出任务时清理其服务和定时器。保留原有成功/失败回执、Boot、Exit 和 Recovery 行为，不增加网络接口、命令或存储写入。

从仓库根目录运行：

```sh
python3 -B firmware/loom-idea/candidates/runtime_clock_509/verify.py link
```

主机以冻结的 508 Lua 模块和生成的 509 入口检查定时器、清理、失败画面与导航；模拟时钟/LVGL 不代表物理设备。S31 只链接临时 ELF，并校验绑定调用 `esp_timer_get_time`。不生成可刷写镜像，不连接设备。

下一关：如需真机验证，先单独准备 `main_app` 候选和回滚证据；获准安装后只跑一次 Local Demo，同时核对板端回执与画面。509 仍不是完整 Loom Runtime、通用远程调试或物理冷启动验收。
