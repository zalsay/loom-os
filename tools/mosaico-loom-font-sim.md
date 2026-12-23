# 最小 UI 字体与有界观察

`mosaico_loom_font_sim.py` 复用旧固定五模块打包器，只在独立entry的既有pcall/完整shutdown范围内插入官方 `font_load({size=20,cache_size=96})` / `set_default_font`。原bundle/entry、生产main与强触控策略、五模块源和已下载官方四资产不变。输出新目录的 `loom_font_sim.lua`，拒覆盖/符号链接；准备不运行guest、浏览器或服务。

```sh
python3 tools/mosaico_loom_font_sim.py /绝对路径/尚不存在的新目录
```

旧候选的默认路径 `fonts/NotoSansSC-Regular-sub.ttf` 在固定模拟源码里链接到DATA的 `/fonts/NotoSansSC-Regular.ttf`，但实际TTF cmap中“设/置/中/文”glyph ID均0。该候选保留作回归，不再当中文修复方案。

实际使用 `mosaico_loom_cjk_sim.py`：读取同一官方DATA预载 `/fonts/fusion-pixel-12px.ttf`（5,159,320B，SHA `227f1055d96a0d2f975e7ebeebc99a658932b859c7db042057c44d95068e6ab1`），在WASM guest内复制到独占 `/storage/loom-sim-fusion.ttf`，通过官方API `font_load("loom-sim-fusion.ttf",{size=24,cache_size=96})` 加载，在创建Launcher前设置全局默认字体，完整shutdown后删除本次owned scratch。读取有界、核大小/EOF、拒覆盖；不挂载主机字体或生产存储。上述四字glyph ID为22964/19812/7203/13181。输出独立 `loom_cjk_sim.lua`，不改生产main、原模块或旧产物。

```sh
python3 tools/mosaico_loom_cjk_sim.py /绝对路径/尚不存在的新目录
```

session187已实际Safari验证中文“设置”、四步导航和自动exit0，120.089秒内消费本轮观察；session186的测试路径失败原样保留。不是完整生产Runtime或设备部署证明。

`mosaico_sim_observation.py` 只收主Agent实际CUA观察，不是guest或物理设备收据。实际GUI查看之后才写本轮GUI.OBSERVED.json，固定会话/challenge/bundleSHA、十条有序日志（含guest字体删除）/四动作各一次/中文可读/自动exit0和按钮恢复；接收前后都核录制门控、单调硬截止。过期文件不消费、不重设deadline，错误/重复/缺项均拒绝。保留已知清理警告字段，不能伪称无警告。测试是合成host合同，不是浏览器或设备证明。

清理警告仍需官方模拟层修正并重编WASM；本轮不跳过deinit、不屏蔽日志、不直接改下载JS/WASM。固定源码的模拟close直接cleanup，设备端先restore默认屏幕后cleanup，故可定位差异，但hosted具体build未知，不称已修。后续需隔离源码副本及Emscripten构建授权/环境准备，不能把旧官方产物SHA记录改成派生构建。

来源：[官方字体实现](https://github.com/espressif/esp-claw/blob/62aaeed7de8f3055615448620dd00ed39fd6af13/components/lua_modules/lua_module_lvgl/src/lua_lvgl_font.c)、[模拟显示释放](https://github.com/espressif/esp-claw/blob/62aaeed7de8f3055615448620dd00ed39fd6af13/tools/lua_lvgl_web_sim/sim/sim_esp_compat.c)、[设备释放对照](https://github.com/espressif/esp-claw/blob/62aaeed7de8f3055615448620dd00ed39fd6af13/components/common/display_service/src/display_service.c)。

每轮新双路、原Otty同pane执行，正式仅已授权最小公开UI；Safari不在录像范围，CUA观察不可称视频。实体操作0、生产Runtime/HTTP/自启未验收，默认MP4/校验后删本轮MOV、发布pending。
