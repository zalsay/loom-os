# 本机模型配置预览：/loom/config

这一版是可以直接用的本机演示，不是设备的 Wi‑Fi 服务器，不是一个可刷写的固件候选。

- Mac 浏览器直接打开该次执行记录目录的 index.html；也可在仓库根目录运行 python3 -B firmware/loom-idea/candidates/config_local_570/serve_preview.py，打开命令显示的本机地址。无登录、开关或配对。服务只绑定 127.0.0.1，不会保持后台启动。仅精确 /loom/config 的 GET / HEAD 返回同一份静态 HTML。按 Ctrl-C 停止。
- 可添加已列出的模型供应商、选择模型和其兼容的思考档位。保存至浏览器标签页当前会话；用「下载示例 JSON」把已保存的选择下载到本机。不读写设备、不使用或收集真实密钥、URL 或 Wi‑Fi 密码，也不执行模型请求。刷新情况下由浏览器决定本地文件是否支持会话存储；本机 HTTP 页面可正常用会话存储。
- 硬件路由暂未实现。IDEA 569 的 SDK 虽备有网络库，但发布镜像不链接/启动 Wi‑Fi STA。用同一封存 569 重新静态链接十个必要的 SDK STA 基础入口，连 HTTP、连接生命周期逻辑及配网页都没加，镜像就从 1,890,208 增至 2,420,944 字节，超过保留 main_app 的 2,031,616 字节容量 389,328 字节。没有为此动分区、移除其他功能或引入旧 Claw 控制台。现有 IDEA 的 Lua 文本输入有密码遮罩，但没有读取输入的绑定；完整设备本机配网仍需要合适的输入和 RAM-only 生命周期。既有 SDK 的 Wi‑Fi/PHY 持久化选项也不能照搬。

## 本机检查

- python3 -B build_preview.py NEW_OUTPUT_DIR：使用从 569 读出的四项固定静态资源生成单 HTML。
- python3 -B test_route.py -v：校验精确 GET / HEAD、禁止请求体、其他方法及路径在真实的临时回环连接中的结果；测试完立即停止服务。
- node test_export.cjs PATH_TO_OUTPUT/index.html：运行实际输出脚本，校验只导出已经保存的无凭证示例。
- 使用 569 同一固定 IDF Python 运行 python -B measure_sta_budget.py NEW_REPORT_JSON：离线链接、打包及量化 STA 下限。临时诊断镜像不保留、不可当作安装候选；不运行 Wi‑Fi 代码或接触设备。
