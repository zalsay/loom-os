# IDEA 516 · 完整 Runtime 入口准入

516 在 515 的全量 SYSTEM searcher 之后增加入口准入检查。它使用固定 Lua 5.5
主机编译器逐个编译当前 70 个 Runtime Lua 文件，并审计所有静态
`require("...")` 依赖：仓库资产必须存在，`storage`、`json`、`lvgl`、
`loom_touch`、`board_manager`、`gpio`、`system`、`capability`、`thread` 等
列入明确的 native 模块边界。

这一步只证明 SYSTEM 字节可编译、依赖闭包完整；没有执行 `main.lua`，不宣称
设备 Runtime 已启动，也不替代 Mosaico 真机验收。

```sh
python3 -m unittest firmware.loom-idea.candidates.runtime_entry_516.test_require_graph -q
python3 firmware/loom-idea/candidates/runtime_entry_516/verify.py
```
