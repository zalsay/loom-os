# Mosaico 充电不息屏固件构建记录

用户请求：继续编译。仅准备工具链、编译与保存产物，未授权刷机、复位、串口访问或发布。本记录不代表现场设备已经运行本地修改。

## 固定输入

- 官方源码：`esp-mosaico/esp-mosaico-claw`，`2e1017e42d507cd9216d4da5b2c7d45cb2007971`，项目版本0.5.0。
- esp-claw：`62aaeed7de8f3055615448620dd00ed39fd6af13`。
- esp-mosaico-utils：`ca2f9c1eae4d95cd11ca49487949a8f5e7a39f9c`。
- 本地 `mosaic_ui.c` SHA-256：`e32f2215425a8307b59069516e06e9a93f62c025c8e5cd89a91e651e7e9168f3`。
- 本地 `mosaic_charging_screen_policy.h` SHA-256：`994ba3ca4fb4b089bc7ab9e09239f609a2d855bb4738084408ee8ed935d33e77`。
- 目标ESP32-S31；源码组件明确要求ESP-IDF>=6.2。采用上游验证记录中的官方提交 `7b9cc1ac79f865983f59bb8ff3ff43eb74ff1dbe`，不降低依赖约束。

## 执行证据

| session | 实际结果 | 固件结论 |
| --- | --- | --- |
| 2026-10-17-ep02-build-deps-07 | Otty中完成独立源码checkout、固定子模块和两个本地修改覆盖；12:54:59–12:55:41 UTC，退出0。双路600秒录像自然结束，完整解码及六帧复核通过。 | 只完成源码准备，不是编译通过。 |
| 2026-10-17-ep02-build-08 | 初选ESP-IDF6.1；源码约束核对发现需要6.2，在子模块下载阶段主动SIGTERM中断。清理的killpg空组探测触发EPERM，日志保留；ps复核自有构建/Git进程均已退出。双路600秒录像自然结束，完整解码及六帧复核通过，任务失败与媒体通过分别记录。 | 未编译，不适用的SDK尝试保留，不当作成功。 |
| 2026-10-17-ep02-build-idf62-09 | 新窗口双路8秒短测中，相机RTSP报Invalid data found，录制未就绪，工具停止。未释放PREFLIGHT.OK、未执行构建命令。 | 无编译结果；失败原片与日志保留。 |
| 2026-10-17-ep02-build-idf62-10 | 旧07录制结束后双路短测及六帧复核通过；13:05:58.895–13:14:59.213 UTC任务exit124。固定6.2工具链及Python环境安装完成，板级configure成功；build中CMake组件处理到42/87，共享540秒预算到限，进程组已清理，缓存保留。 | 阶段续接，不是固件编译通过；双路600秒正式录像、解码与六帧复核通过。 |
| 2026-10-17-ep02-build-idf62-11 | 双路短测及六帧复核通过；确认10的构建任务退出后放行，13:15:18.982–13:15:43.041 UTC退出2。组件管理器拒绝上次中断留下的esp_lcd_touch不完整目录，缺少.component_hash/CHECKSUMS.json。 | 构建失败；双路600秒正式录像、解码与六帧复核通过。 |
| 2026-10-17-ep02-build-idf62-12 | 双路短测及六帧复核通过，审查恢复实现和host测试期间PREFLIGHT.OK等待300秒到期；未执行任务。 | 没有正式素材或编译结果，不覆盖旧session。 |
| 2026-10-17-ep02-build-idf62-13 | 双路短测及六帧复核通过；13:28:06 UTC重验并保留式隔离单个不完整组件，继续build。13:30:00 UTC系统日志确认空闲屏保/锁屏停止Otty录屏，保护逻辑终止构建。Otty仅118.64秒，TP600.04秒，两份实际文件解码及六帧复核通过。 | 正式双路完整时长未通过，未完成编译；失败与部分素材保留。 |
| 2026-10-17-ep02-build-idf62-14 | 新专用Otty窗口，双路短测及六帧复核通过；有限caffeinate声明不改全局设置。13:42:45.902–13:47:25.909 UTC，Ninja到2795/3531，Lua MCPWM调用当前SDK未声明的mcpwm_timer_get_resolution，退出2。 | 实际编译失败，已编译对象保留；Otty600.01秒/TP600.04秒，完整解码与正式六帧复核通过。 |
| 2026-10-17-ep02-build-idf62-15 | 双路8秒预检及六帧复核通过；实现审阅和测试期间300秒门闩到期，未启动任务。 | 无正式录像、无编译结果，保留预检和超时记录。 |
| 2026-10-17-ep02-build-idf62-16 | 双路8秒预检及六帧复核通过；14:09:23.326–14:14:27.128 UTC任务退出0。固定SDK的官方MCPWM接口回移植已应用，3466步重编译、链接、官方打包及驱动inspect均完成。 | 固件构建与主Agent独立产物核验通过；正式Otty420.02秒/TP420.00秒，无音频，完整解码和主Agent正式六帧复核通过。原片、日志与操作说明独立归档；公开脱敏/全片审阅pending，未刷机。 |

各session位于项目 `copis/宣传计划/05-Mosaico实机纪录/EP02-第一次通电/执行记录/`，各自的 `setup.json`、`session.json`、`操作说明.md`、`日志/`、`preflight/` 和原片不覆盖。正式媒体最终复核另记。TP只在本地保存RTSP，无音频、不改SD计划或云台；Otty只录任务窗口。并行录像不声称帧级同步。

## 当前验证边界

主Agent独立运行 `python3 -m unittest discover -s tools/tests -v`，14:04:30 UTC最终34项通过，包括host C充电策略、录制控制、构建阶段控制、单组件恢复、SDK补丁幂等/拒绝篡改及打包输入适配测试。进程清理既有mock单测，也有实际创建并终止sleep子进程的检查；这些均不当作设备验证。最终构建驱动SHA-256为 `fc8cc52f84b5cbdae153db9a1a24ceb6493d9dc5e95f2d4a656783566676ad91`。SDK、工具、pip/component缓存均隔离在项目忽略目录，不修改系统Python或共享SDK。14:14:27 UTC构建、打包、inspect均完成，主Agent随后独立复核通过，详见[产物验收](ARTIFACT-VALIDATION-2026-10-17.md)。

## SDK兼容回移植与打包输入

固定SDK虽报告6.2.0，但早于ESP-Claw所调用的 `mcpwm_timer_get_resolution()` 接口。保留SDK提交、组件和编译错误检查；从官方ESP-IDF提交 `9a97f6c54ec638111ce55cd36581b3c192f15207` 回移植公开声明及实现，读取实际 `timer->resolution_hz`，空参数返回 `ESP_ERR_INVALID_ARG`。补丁位于 `tools/mosaico_patches/mcpwm_timer_get_resolution.patch`，SHA-256 `9b171442c4491696f64752a1074a4d1f2ac01a5a79a71b789045e10d98e8447e`；来源和目标文件前后哈希记录在同目录JSON及构建manifest。主Agent独立核对哈希和 `git apply --check` 后冻结驱动。

固定上游打包器读取 `build/recovery/manifest.json`，实际构建输出为 `build/recovery/bundle/manifest.json`。驱动以独立临时构建视图提供字节相同且哈希校验过的清单、原镜像和原始flash映射，调用未经修改的官方打包器；不修改原分区表或镜像。适配信息随产物manifest归档，成功后仅移除驱动自己创建的重复临时视图。

## 完成产物

归档目录：`firmware/artifacts/2026-10-17-charging-idf62-09/`。主应用 `build/edge_agent.bin` 为6,558,928字节，`build/edge_agent.elf` 为50,824,180字节；版本描述为0.5.0，包含本地充电不息屏修改，不是未经修改的官方发布包。官方格式整包为 `official-package/ESP-Mosaico__usb_hs_cdc.tar.gz`，7,152,580字节，SHA-256 `796076e74f7b822657ba1f3a82d194fc3e3ff550502f9450625c082e84dfd6c9`。

`manifest.json` 保存源码/SDK/补丁来源与全部22个文件的哈希。完整7镜像映射以 `flash_args` / `flasher_args.json` 及官方格式包为准；归档也保留了用于调试的本地bootloader和原恢复bundle，二者不是可随意互换的安装输入。本轮没有生成或声称生成合并BIN。

恢复是保留式隔离，不是删除：原目录内容保存在 `.build-cache/component-quarantine/2026-10-17-charging-idf62-09/espressif__esp_lcd_touch-20261017T132806Z-b04427a45440/`，内附原子操作manifest。未伪造完整性元数据、禁用校验或修改依赖版本。

发布状态pending：全片人工检查、隐私脱敏及真机验证均未完成。未刷入设备，未重启设备，未提交或推送。
