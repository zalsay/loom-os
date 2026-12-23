# 本机应用模拟 HTTP 控制

这是独立的应用级适配，不是 ESP32 固件 HTTP worker、完整 Loom Runtime 或实体控制入口。实现为：

`Otty 驱动 → loopback HTTP → Safari JS → WASM 固定内存信箱 → core.control_modules.dispatch`

入口只嵌入七个真实 Loom 模块和 `mosaico_sim_control.lua`。源文件不改；打包时仅去除嵌入源码的 UTF-8 BOM。先验证生产默认 `require_touch=true` 因没有原生触控而拒绝，再在独立模拟入口启用现有 display-only 模式。不注入假 `loom_touch`、线程或 HTTP 服务，也不挂载生产文件、Wi-Fi、配对数据或设备存储。

## 接口与隔离

`mosaico_sim_control.make_server()` 校验固定四个本地 WASM 资产，将其冻结在内存；派生 HTML 只添加独立桥接 JS 和临时浏览器能力。不修改原资产。仅监听 `127.0.0.1`，预算 1–900 秒；没有后台常驻 CLI。

控制请求为 `POST /api/sim/control`，`Content-Type: application/json`，`Authorization: Bearer <本轮内存能力>`：

```json
{"id":1,"module":"runtime","action":"status","params":{}}
```

能力分控制侧和浏览器侧两组独立随机 256 bit 值，只留内存，不写日志、文件或 URL。它们仅保护本机模拟适配，**不是用户要求的生产四字符令牌及设备配对协议**。本机同用户进程不是隔离的可信边界；不要把此有限开发服务器暴露到 LAN 或当作生产安全方案。

白名单：

| module | action | 本轮行为 |
| --- | --- | --- |
| simulator | start / stop | 适配层启动新 Lua state / 请求取消并等清理 |
| runtime | status / restart | 真实控制模块查询 / 真实请求退出后由适配层重建 Lua state |
| ui | status / set_title | 真实显示状态及标题更新 |
| navigation | settings / home / back / status | 真实导航队列；目标是独立合成面板，无配置写入 |
| input | status / tap | 真实原生能力检查；本构建返回 unavailable / E_UNSUPPORTED |

原生 `input.tap` 不由浏览器事件替代。HTTP 200 包含 `ok:false` 时仍是操作拒绝，不表示点按完成；`accepted/queued` 本身也不证明 UI 改变。`runtime.restart` 不是设备重启或开机自启。

服务拒错误 Host、跨源 Origin/Sec-Fetch-Site、query、非法/重复 JSON 键、未知字段、非法坐标及超大请求。一个会话只允许一个浏览器和一个待处理命令；ID 在执行前消费、严格递增，命令只交付一次。执行超时会 poison 当前会话，返回 outcome unknown，禁止自动重试；这不是任意故障下的 exactly-once 保证。

信箱只使用 WASM 的三条固定路径 `loom-control-sim-{config,request,response}.json`，不是主机路径。新 state 使用新 generation，回复须匹配 id/generation/simulation scope。

## 验证方式

主 Agent 复用现有 Otty/Safari，建立独立录制 session；短测三路九帧实际通过后才录正式三路。Safari 显式点击 `Connect local SIM HTTP` 一次，随后由 Otty 驱动发真实 HTTP；检查点必须由主 Agent 看到实际画面并在有限预算内落盘，不能以 guest 收据代替 GUI 验证。

主机定向测试：

```sh
PYTHONPATH=tools PYTHONDONTWRITEBYTECODE=1 /usr/bin/python3 -m unittest discover -s tools/tests -p test_mosaico_sim_control.py -v
/Users/sisu/.local/bin/node --test tools/tests/mosaico_sim_control_bridge.test.cjs
PYTHONPATH=tools PYTHONDONTWRITEBYTECODE=1 /usr/bin/python3 -m unittest discover -s tools/tests -p test_mosaico_loom_cjk_sim.py -v
```

session199 实际为 **16 Python + 2 Node + 3 CJK 回归** 全过。冻结 runner 的 `host_tests` 文案误写为17，保留原件并以原始测试日志和独立验收更正，不回填原冻结文件。12 条真实本机 HTTP 请求中，11 条成功，一条 `input.tap` 按预期返回 `E_UNSUPPORTED`。CUA 已观察设置/Home/g2 标题/停止清理，GUI.DONE 在预算内消费；媒体终态另见该 session 验收。

取消时固定 WASM 源码抛 `script stopped`，Lua 完成清理后返回1；这是 Stop 合同，不改为正常退出0，不隐藏警告。当前普通 Launcher 中文设置按钮没有载入 CJK 字体，显示方框是已知限制，不能声称本轮中文通过。

下一关优先做显式 `simulation_only` 的 HTTP 坐标输入闭环与可观测事件回执；不得伪装成生产 `loom_touch` 成功。完整 Runtime、生产四字符配对、原生固件部署、实体点按及重启自启需要各自独立验收与授权。
