# 浏览器模型设置：复用 605 的真实提交后端（未接入口）

用户需要在大屏浏览器填完，点击 Save 即保存，不在板子上打字或确认。
本目录只实现已独立验证的模型保存步骤：还没有将浏览器接到板子，现行
605 的 /loom/config 仍只读。没有新版本号、设备操作、联网或刷机。

## 已实现

`model_submit.inc` 私有保存操作接收现有板上原生模型结构（供应商、HTTPS
端点、模型名、兼容的思考档位、可选替换 Key）。复用既有字段验证和
`model-profile-v1` 加密原子保存，返回有限状态，不读取给网页、回显或导出
Key，也不替模型发出请求。同供应商和相同端点可留用已存 Key；更换供应商
或端点必须输入 Key。失败不覆盖旧配置。同一设置且保留 Key 时不重复写入。
它只能由未来通过专用配置写权限认证的入口、在同一个现有模型存储 worker
中串行调用。调用方负责清除请求缓冲区并禁止日志记录、缓存和跨来源提交。
Wi-Fi 密码不属于这个接口；没有改变 605 的 Wi-Fi 保存逻辑。

## 需要用户选择的真正入口

- 这台 Mac 的浏览器 + USB：在本机页填写后走 USB。板子可以未联网；
  不需要每次触屏，没有局域网敏感写服务。首次部署需明确授予这个客户端
  独立的模型配置权限；旧的 Mac 配对只允许打开 Install，不能复用为
  保存权限。实际填写地址不是板子 IP。
- 板子 IP 的 HTTPS 页面：板子先需已经连上 Wi-Fi，浏览器需一次建立
  板子身份信任并取得独立配置权限（不是每次到板上确认）。私人 IP
  无法凭公共 CA 自动获得可信证书；不得接受证书告警或让明文页面处理
  Key。当前 605 的标准 TLS 服务端没有链入，容量也要进一步优化验证。

参考：[CA/Browser Forum 服务器证书基线](https://cabforum.org/working-groups/server/baseline-requirements/requirements/)
与 [ESP-IDF 原生 HTTPS Server](https://docs.espressif.com/projects/esp-idf/en/stable/esp32/api-reference/protocols/esp_https_server.html)。

## 验证

- `test_submit.py NEW_JSON`：27 个场景，以一次性临时文件执行真实文件
  I/O、生产字段规则与加密记录格式，密码学回调是合成夹具。涵盖保留
  Key、替换 Key、原 Settings 回读、记录损坏和部分写入/同步/重命名故障。
  使用已装 ESP-IDF Python 环境（含 cryptography）。
- `check_target_budget.py VERIFIED_605_ELF SDK_LIBMBEDTLS_A RISCV32_GCC NEW_JSON`：
  实测 S31 提交代码 292 字节（另 8 字节测量入口，不含公共函数），其栈帧
  800 字节（不含被调函数）。核对真机所用 ELF 的 SHA，对比链接符号和
  同一 SDK 的对象。605 的分区净剩 2,240 字节；未链接的现有 TLS 服务端
  握手单函数 4,370 字节。该数字不是完整 HTTPS 镜像或所有其他安全实现
  的容量结论。未建立浏览器会话、未启路由、没有固件镜像需要刷入。
