# IDEA 386：首帧应用入口头文件修正

`main.c` 与 385 的候选仅差一条 `#include "esp_board_manager_defs.h"`。这个头文件定义 LCD 设备名，避免依赖其他模块的间接包含。构建仍使用 385 的应用 CMakeLists 和 383/384 的 bootstrap/TE renderer；不开放触摸、独占交接、RPC 或 Runtime 自动启动。

先用 385 留下的真实 S31 编译参数检查新入口，再从新的 386 目录完整构建；不从历史目录复用任何已编译对象。两项检查都离线，不访问设备。
