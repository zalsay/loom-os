# 本地 WASM 屏幕释放修复与生命周期回归

本工具只针对 ESP-Claw **应用级模拟器**，不刷写真机，不构造完整 S31 外设健康或 Runtime/HTTP/自启收据。

## 固定输入与隔离

- 官方源码：`62aaeed7de8f3055615448620dd00ed39fd6af13`，原 git archive SHA-256 `f7f7e398baf8af0534baa7281516044c4ddfe343dde36a2cb8313b7784a1bb62`。
- 工具链：项目私有 Emscripten 6.0.13，emsdk commit `d7b4130688bfa348392b921ab04015aa15c4f154`。启动 emsdk 需要 Python>=3.10；用项目已有隔离3.12，不用系统3.9。SDK会在自己的目录准备其配套工具，不改系统 Python 或 shell 启动文件。
- 构建依赖：上游 CMake 指定的 LVGL v9.5.0、Lua 5.4.8，通过正常 HTTPS 获取并记本地摘要，不能冒充上游签名。
- [构建工具](mosaico_sim_lifecycle.py)要求全新且非符号链接的项目私有 build-cache 子目录。已存在时拒绝，不覆盖旧成功或失败。原下载的181四资产不动。

## 修复范围

[`mosaico_patches/wasm-display-release-01.patch`](mosaico_patches/wasm-display-release-01.patch)只改模拟兼容层：保存服务创建的默认 screen；关闭非 RAW 且设置 RESTORE_DEFAULT_ON_RELEASE 的会话时，先切回有效默认 screen，再执行调用者 cleanup；stop 清空指针。与设备服务已有 restore-before-cleanup 顺序一致。

不新增无人管理的 fallback screen，不跳过 Lua deinit，不屏蔽 LVGL WARN，不改 Loom main/require_touch、五真实模块、硬件保护或生产存储。

## 真实测试与验证边界

[`mosaico_sim_lifecycle_test.c`](mosaico_sim_lifecycle_test.c)链接真实 LVGL/Lua 和实际兼容层，不用 mock lv_obj。构建同时生成原版负对照与修复版测试。预期：

1. 原版应在 cleanup 前 active screen 未恢复的断言失败，不能当正常 PASS。
2. 修复版105次会话循环、无效/重复close、RAW、restore flag关闭、默认screen缺失/已删除、active stop/double stop通过；热身后 live heap 不增长。
3. 真实Lua正常脚本反复init/deinit、二次deinit、事件/对象清理与异常脚本退出，通过实际 Lua exit cleanup 检查，并在热身后检查 live heap。
4. 原模拟器四件套成功输出才生成带 locally_built/patch/toolchain/source-ref 的派生 manifest。编译/Node通过不是Safari GUI验收。

[`mosaico_sim_lifecycle_repeat.lua`](mosaico_sim_lifecycle_repeat.lua)是后续Safari实际25次init/deinit夹具；是否已加载/运行必须看本次session证据，不能因文件存在而算通过。浏览器加载新派生WASM须在操作时确认，且先新短测门控、正式Safari/Otty/相机录屏就绪。服务只允许loopback固定白名单，不挂生产数据。

## 当前执行记录

191源码/emsdk准备后清单字段KeyError，媒体已独立验收；192包装截断、录制前失败；193被系统Python3.9拒绝；194换隔离3.12，SDK已就绪并已在独立源码副本应用补丁，构建/测试终态见194的build.log和后续验收记录。本段只记当时进度，不将未结束的构建当PASS。

三路录像只证明各自窗口内容：Safari旧终态不能冒充新GUI回归，相机是实体Works而非模拟UI。默认MP4，源MOV仅在完整解码/摘要/参数通过后删，发布pending。

## 196最终主机构建结果（覆盖上段进行中快照）

194实际在Lua官方HTTPS TLS失败而未编译；195直连同地址成功、TLS保持，五项预期源码差异精确核验并独立复制后完成1096项编译。原helper/夹具保留作失败证据，不直接重跑它们期待通过。195原C夹具误用luaL_dostring的逻辑OR结果和LUA_ERRRUN比较；新`mosaico_sim_lifecycle_test_v2.c`只保留实际load/pcall状态，断言不放宽。

196的`mosaico_sim_lifecycle_check.py`用既有build02真实对象/库，在新check01重编原版/修复版测试，不覆盖旧输入/资产。原版恢复断言预期失败，修复版105会话及RAW/flag/默认缺失/active/double stop、真实Lua正常30/异常30次退出、两组堆占用相等均PASS，无active-screen WARN；12文件检查测试PASS。派生四资产9,458,893B与195已编译结果精确相同，manifest位于`firmware/.build-cache/wasm-lifecycle-check-01/runtime/`；独立日志/摘要/大小/WASM.validate（无instantiate）和280pins通过。详见196/BUILD.INDEPENDENT.REVIEW.json及验收记录。

Safari仍是旧start#3停止画面，未加载新构建；新GUI执行须动作时确认和新三路录制ready。浏览器25循环、原中文/按钮回归、完整Runtime/设备HTTP/物理触摸/重启自启都不能由本轮主机PASS代替。实体操作0。
