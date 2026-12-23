# Lua App 硬件接口

通过 Loom 安装的 Lua App 在前台运行时默认获得下列基础能力，不需要在 manifest 逐项声明或让用户确认。安装和启动是两步：受信任的 Agent 可把包暂存到 Loom 的本地包目录，通过既有管理通道执行 `apps.install`，再执行 `apps.open`。安装本身不运行 App，也不会开始录音。Loom 只运行一个前台 App，不启动 App 后台 Service；切换时先关闭上一 App 的资源，硬件清理失败则不启动下一 App。

| 能力 | Lua App 接口 | Loom 保留的限制 |
| --- | --- | --- |
| 网络 | `ctx.network.get(url, callback)` 或 `ctx.network.request(options, callback)` | 异步 HTTPS，沿用 ESP-Claw 的目标策略；单请求、请求文本不超过 2048 字节，响应最多 1024 字节 |
| LVGL | `ctx.ui.root`、`ctx.ui.lv`、`ctx.ui.kit()` | 使用 App 的界面层，退出时清理 |
| IMU | `ctx.sensor.read("imu")` | 只读三轴加速度和三轴角速度 |
| I²C | `ctx.i2c.transfer({sda=5, scl=10, address=0x40, reg=0, read=2})` | 外接控制器 1、扩展引脚、100 kHz；`read` 为字节数，或用 `write` 传字节串，最大 256 字节；`reg` 可省略，显式范围 0–254 |
| GPIO | `ctx.gpio.open(pin, "output")`，句柄支持 `:read()`、`:write(level)`、`:close()` | 只允许开发板配置的扩展引脚，不占用系统或音频引脚；与外接 I²C 互斥 |
| 麦克风 | `local mic = ctx.mic.open()`；`mic:read(frames)`；`mic:close()` | 借用 ESP-Claw 音频 APP 槽位；每次读 1–640 帧的 16 kHz / 单声道 / 16-bit PCM，退出释放。不自动保存、上传或使用 ESP-Claw 的云凭据 |

App 同时拥有网络和麦克风能力，因此只应安装受信任 Agent 生成或审查过的包。默认授权不是自动录音，也不是系统控制权限；系统总线、原生模块、后台 Service 和云端凭据均不对 App 开放。麦克风和 I²C 器件调用是同步的，按需读取，不应在每个界面帧调用。

## 板载 IMU（BMI270，只读）

在 `on_create(ctx)` 等 App 回调中调用：

```lua
local sample, err = ctx.sensor.read("imu")
if sample then
    print(sample.accel.x, sample.accel.y, sample.accel.z)
    print(sample.gyro.x, sample.gyro.y, sample.gyro.z)
else
    print(err.code)
end
```

- `ctx.sensor.list()` 只列出当前 Runtime 已注册且 App 可访问的传感器。
- `accel`、`gyro` 各有 `x/y/z` 三轴，`unit = "raw_counts"`。读数处于传感器自身坐标系，不是屏幕坐标、g 或 °/s。按需读取，不在界面每帧轮询。
- 宿主未提供 IMU 时不注册，读取返回 `E_NOT_FOUND`。已注册但打开、采样或关闭失败时返回 `E_IO`。
- 宿主须编译并启用 ESP-Claw 的 `imu` 模块，且提供 Board Manager 的 `imu_sensor` 设备。Loom 每次读取只借用该板载设备，读完尝试释放借用，不向 App 返回原生句柄。独立 IDEA 构建不会凭这份 Lua 代码获得 IMU 驱动。

默认授权和宿主是否提供驱动是两回事。宿主少了音频、I²C 或 HTTPS 适配器时，调用返回 `E_UNSUPPORTED`；HTTPS 任务还需要版本化 Runtime 路径及 ESP-Claw 的 `capability`、`thread`、`json`、`system`。目前这些接口和生命周期已做主机验证，尚未在真机联调。

用 [HW Check 验收 App](hardware-check-app.md) 可逐项检查这六个接口，也可验证安装、退出和卸载。
