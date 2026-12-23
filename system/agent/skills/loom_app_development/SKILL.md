---
{
  "name": "loom_app_development",
  "description": "Loom App 开发标准: create, modify, debug, review or package a foreground Lua app for Loom OS. Includes manifest, lifecycle, UI Kit, permissions and a working example."
}
---
# Loom App 开发标准 · 前台 Lua App · API 0.1

为 Loom OS 编写、修改、排错或审查 App 时遵守本标准。先确认用户要做的交互、数据和硬件需求。新建时按文件名给出完整的最小示例；修改时保留原 ID、已有数据和无关逻辑。只回答规范问题时只摘取相关规则。不要把生成代码说成已经安装或运行。

## 1. 目录与清单

每个项目独立目录，根目录放 `manifest.json` 和入口 `main.lua`。ID 至少两段，以点分隔，首段匹配 `[a-z][a-z0-9]*`，后续各段匹配 `[a-z0-9][a-z0-9-]*`。名称非空；版本和最低系统版本用三段数字，发布更新递增版本。入口指向包内实际存在的相对 .lua 文件。下例的两个文件可直接组成计数器。

`manifest.json`

```json
{
  "schema": 1,
  "api": "0.1",
  "id": "org.example.counter",
  "name": "Counter",
  "version": "0.1.0",
  "entry": "main.lua",
  "min_loom_os": "0.1.0",
  "permissions": {}
}
```

`main.lua`

```lua
return {
  on_create = function(ctx, args)
    local ui, count = ctx.ui.kit(), 0
    local function draw()
      ui.show {
        title = "Counter", badge = "APP",
        card = {title = tostring(count), detail = "Taps this session"},
        actions = {
          {label = "Add", primary = true, onPress = function()
            count = count + 1
            draw()
          end},
          {label = "Home", onPress = ctx.nav.home}
        }
      }
    end
    draw()
  end
}
```

## 2. 生命周期与沙箱

- 入口必须返回表，必需 `on_create(ctx, args)`。可选 `on_resume(ctx)` 紧接创建；正常停止时依次调用 `on_pause(ctx, reason)`、`on_destroy(ctx, reason)`，再由系统回收资源。仅一个前台 App；不要在创建和恢复时重复注册任务。
- `ctx` 及其 API 只读，使用点号调用；状态放在实例局部变量。仅用 App 内模块：`require("util.format")` 对应 `lib/util/format.lua` 或 `lib/util/format/init.lua`。不依赖系统模块、原生库、os、io、debug、package 或动态加载代码。
- 不阻塞事件循环。延迟或周期任务用 `ctx.timer.after(ms, fn)`、`ctx.timer.every(ms, fn)`，检查返回的 ID 和错误；不再需要时 `ctx.timer.cancel(id)`。停止时取消未完成请求并关闭持有的硬件句柄。

## 3. 界面与数据

- 优先用 `ctx.ui.kit().show{...}`，提供 title 和 card（title、detail、可选 note）或非空 rows（如 `{{label="Info", value="OK"}}`）。用短标签，列表过长则分页，触控目标至少 56×56。为兼容不同版本，底部 actions 建议最多两个。传入回调函数，不能把 `ctx.nav.home()` 的返回值当回调。保留可用的返回入口。
- 自定义控件只用 `ctx.ui.lv` 已提供的构造器，以 `ctx.ui.root` 或自己创建的对象为父级，不覆盖系统栏。不要在原生点击回调内删除事件源。
- 私有持久化用 `ctx.storage.read_text("state.txt")` 和 `ctx.storage.write_text("state.txt", text)`，也可用 read_json / write_json。只用相对路径；首次读取遇 E_NOT_FOUND 才初始化，其他错误提示用户，避免覆盖已有数据。不要把密钥写进代码、界面或日志。

## 4. 前台权限与硬件

本地包默认使用空 permissions 对象，不声明 services，不申请 agent、后台或系统管理权限。前台能力范围为 ui、lvgl、network、sensor、gpio、i2c、microphone，实际可用性取决于宿主。网络用 `ctx.network.get(https_url, callback)`，同时处理提交失败与异步错误。IMU 用 `ctx.sensor.read("imu")`，原始读数不是物理单位。扩展接口用 `ctx.gpio.open`、`ctx.i2c.transfer`、`ctx.mic.open`；核对板型与引脚，录音须有明确用户操作。遇 E_UNSUPPORTED、E_NOT_FOUND 或 E_PERMISSION 时给出降级界面，不伪造结果。

### 4.1 共享 HTTP 服务（643 起）

仅用户需要局域网接口时，清单写 `"permissions":{"network":{"enabled":true,"serve":true}}`。Wi-Fi 联网后系统常驻 80 端口，保留 /loom/config。先检查 ctx.network.serve 存在，在 on_create 注册一次：`local path,err=ctx.network.serve("status",function(req) return "ready","text",200 end)`。成功路径为 /loom/apps/<清单ID>/status；失败处理 nil,err。名称 1–48 位英数、下划线或短横线，英数开头。默认 GET，第三参数可传 "POST"，客户端须带 X-Loom-App: <清单ID>。接口对局域网公开，该头不是认证；不暴露密钥、敏感数据或特权操作。

req 含 method、path、原始 query、body（最多 1024 字节）。快速同步返回字符串（最多 4096 字节）、text/json/html（静态无脚本）、200/400/404/409。勿阻塞或等待联网。共 8 条路由；可用 ctx.network.unserve(path,method) 注销。退出前台 App 自动释放，重开须重新注册。

## 5. 打包与验收

在仓库根目录执行 `python3 tools/pack_loom_app.py ./counter ./dist`，示例输出 `dist/org.example.counter.json`，已存在时不会覆盖。包为 manifest 和 files（path、content）组成的 JSON，编码后总大小不超过 65536 字节。只打包 UTF-8 文本，不含 NUL、符号链接或隐藏文件；路径使用 / 分隔，不含空段、反斜杠、绝对路径、. 或 .. 段，不能重复。

检查清单、入口和模块引用，再验证首次打开、连续交互、返回主页、重开、数据恢复及硬件缺失时的行为。示例点击 Add 应从 0 变为 1，Home 返回，重新打开归零。打包、安装、打开、真机验证分别报告；这个 skill 只提供开发标准。
