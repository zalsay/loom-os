# Loom 最小 UI 的独立应用模拟

此工具把真实 `core.errors`、`core.ui_runtime`、`core.navigation`、`api.nav`、`ui.launcher` 原样嵌入一个本地Lua文件。仅嵌入时去掉源文件开头的UTF-8 BOM，原文件和原字节SHA不变。模块白名单固定，不扫描工作区、不读取生产App数据、密钥或备份。

```sh
python3 tools/mosaico_loom_ui_sim.py /绝对路径/尚不存在的新目录
```

准备步骤只生成 `loom_ui_sim.lua` 与 `manifest.json`，不运行Lua、不打开浏览器、不启动HTTP或操作设备。同名目录/符号链接拒绝；manifest固定输入和输出的大小/SHA。它描述准备时事实，不会因后续运行而回填为成功。

在已获准且已执行的本地官方网页模拟器中，选择这份bundle并运行。480×480下依次操作SIM Demo、Back to launcher、设置、Home。设置页和示例App是合成内容；Launcher、UI初始化/清理和排队导航是实际Loom模块，不替换官方LVGL绑定。禁用App不应出现。无点击时循环最多9000次20ms事件等待；外层live任务还有独立墙钟期限，不依赖浏览器计时作为安全保证。

成功日志应为四条有序NAV、`COMPLETE open=1 back=1 settings=1 home=1`、`CLEANUP initialized=false`及官方runtime的exit0。仍需实际查看画布，不以主机mock、终端标记或人工写入的观察记录独自证明UI通过。

## 触控与生产边界

这不是生产main.lua或可部署Runtime。入口先拒绝可加载的loom_touch模块，再执行真实 `require_touch=true` 前置检查，预期E_UNSUPPORTED且未初始化。随后只有本模拟专用入口用已有可选display-only初始化：`touch_available=nil`、`touch_registered=false`。没有假loom_touch、没有物理点击收据，生产 `main.lua` 的 `require_touch=true` 从未改为false。

不包含bootstrap、board、HTTP控制、存储、配置写入、自启、App隔离或硬件探测。浏览器pointer只证明应用事件分发。不得将此bundle上传设备、作为正式固件更新包，或把它的PASS宣传为S31/Works/NAND/HMAC/设备HTTP/重启自启验收。

## 离线合同

```sh
PYTHONPATH=tools python3 -m unittest discover -s tools/tests -p test_mosaico_loom_ui_sim.py -v
<已核对的Lua5.4绝对路径> tests/mosaico_loom_ui_sim_test.lua
<已核对的Lua5.4绝对路径> tests/ui_runtime_official_api_test.lua
```

Python覆盖13项打包/边界场景；Lua五场景覆盖四次有序导航、超时、非法导航、尺寸不符、固件接口拒绝及清理，且断言UI销毁不发生在点击回调内部。Lua的lvgl是假对象，只是主机合同，不是网页或设备验收。184失败来自原测试误断言点击回调返回true，已改为检查真实队列待处理；失败源和日志仍独立保留。

live测试遵守项目原Otty复用、新双路短测及实际六帧门控、独立session和默认MP4要求。相机录实体设备，Otty录主机输出；本次Safari不在录像范围内，其AX/截图只存在本会话工具观察中，不能用另两路视频冒充模拟UI录像。

实际185结果：四个页面导航各一次，COMPLETE 1/1/1/1、CLEANUP initialized=false、自动exit0已通过Safari画布/AX观察。但GUI观察文件晚于200秒任务期限，原ui_deadline_not_verified/task-failed保留；不是整轮自动门控成功。中文设置标签方框、active-screen清理警告仍待修。见[185验收](../copis/宣传计划/05-Mosaico实机纪录/EP04-LoomRuntime上传与验证/执行记录/2026-10-27-ep04-loom-ui-simulator-185/验收记录.md)。
