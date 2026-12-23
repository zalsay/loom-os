# IDEA 588：减少重复工作（离线候选）

基线是已封存的 587。仍为一份 main_app 镜像，不需要另写 NAND 资源或更改布局，不新增外部连接、权限或设备设置。

- 首页 App 库只取一次有序列表。独立网格的参数及原排序不变。
- Wi‑Fi 页仍按 700 ms 查询状态。只在显示地址变化时格式化 URL；不能取得有效地址时，不继续显示旧 URL；编辑后返回或重新打开会显示当前地址。
- AI Model 后台保存完成时只改状态标签（成功和失败均如此），不清掉表单、不重复运行存储自检。保存行为、API Key 掩码、退回或超时处理及加密存储不变。
- 主循环在空闲时不分配无用结果或给空/单项定时器排序；既有标准返回格式、时钟异常、回调顺序和通知保持不变。
- 仅合并同一次启动的目录检查；独立 App 扫描仍检查目录和扫描结果。
- Mac 端预览打包只枚举一次源清单。仍核对原预期绑定和复制后的独立大小及 SHA-256。

固件 Lua 改动通过 runtime_588.py 应用于 SHA 固定的 587 资源；对既有工作树另提供 working-tree-runtime.patch 便于审阅/后续提升为新基线。这份补丁不直接应用到旧树，以免破坏先前冻结的候选还原和用户未提交内容。主机预览打包器的修复已直接适用于现有工具文件。

使用已有 ESP-IDF Python（不下载依赖），以已保存的 571 STA 链接 map、575 ELF 和 587 ELF 为输入：

    "$IDF_PYTHON" -B link_588.py "$STA_571_MAP" "$ELF_575" "$ELF_587" "$NEW_BUILD"
    "$IDF_PYTHON" -B verify_588.py "$NEW_BUILD" "$ELF_587" "$NEW_READBACK" "$NEW_BIN"
    "$IDF_PYTHON" -B test_native_588.py "$ELF_587" "$NEW_BUILD/sta.elf" "$NEW_NATIVE_REPORT"
    "$IDF_PYTHON" -B test_pack_588.py "$NEW_PACK_REPORT"

沿用同一份固定的 587 保护存储实现，并通过它的主机加密存储回归。test_native_588.py 以同样的真实主机 LVGL 和 Lua 分别跑 587 和 588：原生页用合成网络/后台状态，Lua 从两个实际 ELF 分别取源码，目录及设备依赖用本地替身。计数不是真机耗时，不证明已刷写。
