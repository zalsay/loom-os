# 充电不息屏固件产物验收

主Agent于2026-10-17复核真实构建输出，未以worker结论或host测试代替固件构建。任务在Otty中执行，UTC 14:09:23.326–14:14:27.128，退出0；build-id为 `2026-10-17-charging-idf62-09`，录制session为 `2026-10-17-ep02-build-idf62-16`。

## 验收结果

| 项目 | 实际结果 |
| --- | --- |
| 构建 | Ninja 3466步、链接和BIN生成完成；build、package、inspect均succeeded |
| 应用镜像 | ESP32-S31，项目edge_agent，版本0.5.0；6,558,928字节，16MB/DIO/80MHz；esptool 5.6.0镜像checksum及validation hash均valid |
| ELF | ELF32、小端、RISC-V；50,824,180字节；镜像内ELF SHA与实际文件一致 |
| 补丁输入 | 实际构建的mosaic_ui.c与本地修改SHA一致；SDK补丁两目标文件均匹配固定postimage |
| 链接符号 | ELF包含 `s_screen_charging`、`mosaic_ui_set_screen_timeout` 和 `mcpwm_timer_get_resolution` |
| 文件完整性 | manifest列出的22个文件大小和SHA-256全部重算一致 |
| 官方格式归档 | 9个普通文件，路径安全；每一项与归档外原文件逐字节哈希一致；7个flash镜像映射与官方JSON一致 |
| 分区/容量 | 独立解码二进制分区表，共9分区；无重叠且在16MB内，7个镜像不互相覆盖并适合对应分区；main_app余1,633,072字节 |
| 恢复镜像 | 归档vibe-mode.bin哈希与官方包元数据的recovery_sha256一致，保留恢复ABI2/layout信息 |
| 主机回归 | 主Agent独立执行 `python3 -m unittest discover -s tools/tests -v`，34项通过 |

## 文件与哈希

所有路径相对于 `firmware/artifacts/2026-10-17-charging-idf62-09/`。

| 文件 | SHA-256 |
| --- | --- |
| `build/edge_agent.bin` | `c96505fb93729b112c49273e85fcaf7f7e0a33842a43a16e5eed0bb76d4534e9` |
| `build/edge_agent.elf` | `14df6f750eb79330d28d94645cf0a36205abd48369e874a0d632cbe68eb5de4d` |
| `official-package/ESP-Mosaico__usb_hs_cdc.tar.gz` | `796076e74f7b822657ba1f3a82d194fc3e3ff550502f9450625c082e84dfd6c9` |
| `partition-table.bin` | `07ec24c7b1767d23836e95d91f8fc0dd83687c5671c69b5bdd4de7864b4a357f` |

镜像映射为0x2000恢复bundle bootloader、0x8000当前分区表、0x9000应用启动otadata、0x20000恢复应用、0x210000主应用、0x9e0000 UI资源、0xd00000 system。以生成的 `flash_args` / `flasher_args.json` 为准；本地编译bootloader和恢复bundle原分区表也作为调试证据保留，不能自行替换映射中的对应文件。

## 使用过的独立检查

以下均为主机离线检查，不连接设备。工具前缀相对于项目根目录。

```sh
firmware/.build-cache/idf-tools/python_env/idf6.2_py3.12_env/bin/python -m esptool --chip esp32s31 image-info firmware/artifacts/2026-10-17-charging-idf62-09/build/edge_agent.bin
firmware/.build-cache/idf-tools/tools/riscv32-esp-elf/esp-16.1.0_20260609/riscv32-esp-elf/bin/riscv32-esp-elf-readelf -h firmware/artifacts/2026-10-17-charging-idf62-09/build/edge_agent.elf
firmware/.build-cache/idf-tools/tools/riscv32-esp-elf/esp-16.1.0_20260609/riscv32-esp-elf/bin/riscv32-esp-elf-nm firmware/artifacts/2026-10-17-charging-idf62-09/build/edge_agent.elf
```

另以独立Python检查逐项重算manifest文件哈希，在内存中读取TAR并比较所有9项内容，按ESP-IDF分区表32字节记录格式解码9项分区，检查7个实际映射镜像的偏移、大小、重叠和16MB边界，结果PASS。没有解压覆盖原文件，也没有调用flash命令。

本包保留0.5.0应用版本描述，包含本地充电不息屏修改和有来源记录的SDK回移植，不是未修改的官方发布包。未生成合并BIN，未刷机、复位、读写串口、提交、推送或发布。现场设备当前固件及真机充电/拔电行为尚未验证。
