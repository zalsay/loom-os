# IDEA 515 · 完整 SYSTEM 模块加载器

515 在 499 Launcher 主机测试框架中验证原生加载器；517 才将它接入 512 的显示流程。515 替换
Lua 原生 searcher：`require("core.apps")` 会严格映射到固定 SYSTEM 资产
`/system/core/apps.lua`，不再维护容易遗漏的手写模块表。

模块名只接受小写字母、数字、下划线和点；点会转换成目录分隔符，最终仍由
`loom_system_read()` 做精确路径和 SHA-256 校验。不存在、越界、含路径穿越字符的
模块只返回 Lua searcher 约定的错误字符串。没有 DATA 回退，也没有动态加载器。

在仓库根目录运行合同测试：

```sh
python3 -m unittest firmware.loom-idea.candidates.runtime_loader_515.test_module_search -q
python3 firmware/loom-idea/candidates/runtime_loader_515/verify.py
```

这是离线候选，尚未刷写或部署到 Mosaico；它也不把主机合同测试当作真机验收。
