# HW Check：Loom Lua App 真机验收

这是一个不声明额外权限的验收 App，包 ID 为 `org.loom-os.hardware-check`。安装或打开不会发起网络请求、录音或操作外接引脚。每项检查都要从屏幕选中，再按 `Run check`（麦克风为 `Read 40 ms`）。

## 打包和准备

```sh
python3 tools/pack_loom_app.py examples/org.loom-os.hardware-check <本机输出目录>
```

需要运行带有 [前台硬件 API](lua-app-hardware.md) 的 Loom，且宿主已配置对应驱动。将打好的 JSON 包暂存到设备的 `<DATA>/loom-os/packages/`，使用[现有 Agent 管理接口](runtime-control.md)依次调用：

- `apps.install`：`{"app_id":"org.loom-os.hardware-check"}`。预期安装待确认版本，但未运行该 App。
- `apps.open`：使用同一 ID，按需传下面的 `args`。UI 首次正常打开后核对 `apps.status`，确认该版本正在运行。

不带参数也可检查 LVGL、IMU 和麦克风。其他三项缺少参数时显示 `SKIP`，不会尝试猜测地址或端口。下面是**参数格式示例**，不是现场设备的接线或 URL：

```json
{
  "app_id": "org.loom-os.hardware-check",
  "args": {
    "https_url": "https://example.invalid/health",
    "gpio_pin": 11,
    "i2c": { "sda": 5, "scl": 10, "address": 64, "reg": 0, "expected": 165 }
  }
}
```

用实际允许访问且返回 2xx 的 HTTPS 地址替换示例；`gpio_pin` 和 I²C 参数必须对应已经确认的板卡引脚与外接器件。没有接好测试件时省略参数，不扫描周边设备。I²C 的 `reg` 可以省略；提供时驱动会先寻址到该寄存器，只读取一个字节，不写入数据。

## 验收记录

| 检查 | 真机通过条件 |
| --- | --- |
| LVGL | 点击后出现清晰、可读的结果卡片，返回操作有效 |
| IMU | 显示六轴有效读数；换一个朝向后再次读，确认加速度读数有变化 |
| Microphone | 在有声音时读到 640 帧和非零峰值；全零显示 `CHECK`。App 不保留原始音频 |
| HTTPS | 指定目标返回 2xx。只显示状态码，不显示或保存响应体 |
| GPIO input | 对已核对的输入测试件分别给出稳定低、高电平，各点一次读取；在同一次 App 会话里观察到两种电平才显示 `PASS` |
| External I²C | 读取实际器件的已知字节并匹配 `expected` |

点击 `Loom Home` 后核对该 App 已停止；随后调用 `apps.uninstall`，核对 `apps.list` 中不再有该 ID。卸载删除的是已安装 App，不会删除用于安装的暂存包；保留包时它仍会出现在待安装目录中。

主机可运行 `lua tests/hardware_check_lifecycle_test.lua`，用模拟驱动走真实安装、沙箱、Runtime 和 UI Kit 的路径。它不证明设备屏幕可见、物理传感器可用或固件已部署。
