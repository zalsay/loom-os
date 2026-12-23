# 606 · 基于 605 的 HTTP 模型配置开发版

这是单个 ESP32-S31 `main_app`，沿用 605 的分区、74 项内置 SYSTEM 资源、两套字体、LoomUI 和 Wi-Fi 记忆。无需外置 SYSTEM 包。没有刷写或真机验收。

- [镜像与验证记录](../../../../copis/宣传计划/05-Mosaico实机纪录/EP04-LoomRuntime上传与验证/执行记录/2026-12-19-ep04-idea-606-http-model-save-dev/验收记录.md)
- 连接 Wi-Fi 后打开板上显示的 `http://<设备 IP>/loom/config`。第一次选 Use new key，输入供应商、供应商的 HTTPS 地址、模型、思考档位及 Key 后保存。普通模型用 Provider default。保存本身不调用模型。
- 在设备上重新打开 AI Model 可查看结果。后续选 Keep saved key 并留空 Key 能沿用同供应商、同地址的已存 Key。网页不读回已有配置。
- 开发版不要求登录，能访问该地址的客户端都可以改写模型配置。HTTP 传输和 `/nand/loom-os/model-profile-dev-606` 均为明文，CRC32 仅用于检测损坏。不会读取、迁移或覆盖 605 的加密模型记录；切换回 605 也不会删除开发版记录。Wi-Fi 继续用原有受保护记录。

## 本机复现

在仓库根目录运行。依赖本机固定 IDF、历史候选及下列缓存；缓存目录不进 Git。最后一步使用 macOS WebKit 和仅监听回环地址的临时 HTTP 服务，提交合成配置，不接触设备或外部服务。

```sh
set -eu
py606="$PWD/firmware/.build-cache/idf-tools/python_env/idf6.2_py3.12_env/bin/python"
src606=firmware/loom-idea/candidates/http_plain_save_606
cache606=firmware/.build-cache/loom606-inputs
run606="$(mktemp -d /tmp/loom606.XXXXXX)"
shasum -a 256 -c 'copis/宣传计划/05-Mosaico实机纪录/EP04-LoomRuntime上传与验证/执行记录/2026-12-19-ep04-idea-606-http-model-save-dev/CACHE-SHA256.txt'
"$py606" -B "$src606/link_606.py" "$cache606/sta.map" "$cache606/575.elf" "$cache606/587.elf" "$cache606/588.elf" "$cache606/594.elf" "$cache606/603.elf" "$cache606/605.elf" "$cache606/SYSTEM.DEFLATE" "$run606/build"
"$py606" -B "$src606/verify_606.py" "$run606/build" "$cache606/605.elf" "$run606/verified"
"$py606" -B "$src606/test_browser_606.py" "$run606/build/sta.elf"
```

`link_606.py` 由封存的 605 原生 UI 生成候选，在临时链接模块中替换页面与路由。目标网页由 HTML 实时压缩生成；主机测试的 `public_config_page_606.h` 解压后必须与之相同。修改 HTML 时同步更新此测试头。
`verify_606.py` 检查实际 ELF、调用关系、资源与分区大小，运行两组带 ASan/UBSan 的 C 测试，再输出独立校验的 bin 和报告。
