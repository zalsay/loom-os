# Loom 模型配置离线预览

直接在 Mac 浏览器中打开本目录的 `loom/config/index.html`，不用启动服务。URL 中的 `/loom/config` 是页面的目标路径标识；这不是 ESP-Mosaico 的 Wi‑Fi 路由。

可选 OpenAI、Anthropic、DeepSeek，每家可保存一份示例配置。切换供应商会更新可选的模型；切换模型会更新可选的思考深度，旧档位不适用时改用供应商默认。只有点「保存模拟配置」才写入标签页的会话存储；正常刷新保留，关闭标签页后不作为长期配置；浏览器不允许本地文件使用会话存储时只在当前页面保留数据。不接受 API 密钥、自定义 URL 或实际凭证，不发请求，不读取或写入设备。

## 模型范围

这是手工维护的示例目录，不是动态服务发现。「供应商默认」表示不指定档位。Claude Sonnet 4.6 采用保守档位样例；Claude Haiku 4.5 在本页面只提供供应商默认，不代表该模型无法启用其它形式的推理。

- OpenAI：[GPT-5.6 Sol](https://developers.openai.com/api/docs/models/gpt-5.6-sol)；[GPT-5.4 mini](https://developers.openai.com/api/docs/models/gpt-5.4-mini)
- Anthropic：[Effort](https://platform.claude.com/docs/en/build-with-claude/effort)；[Extended thinking](https://platform.claude.com/docs/en/build-with-claude/thinking)
- DeepSeek：[Thinking Mode](https://api-docs.deepseek.com/guides/thinking_mode/)；[Chat API](https://api-docs.deepseek.com/api/create-chat-completion/)

## 检查

在本目录运行 `node --test test-config.cjs` 和 `node test-browser.cjs`。浏览器测试用独立临时 Chrome 配置，以禁止联网的方式打开 `file://` 的页面，检查供应商切换、档位限制、显式保存、编辑、刷新和 1440/768/390/320 像素宽度，且校验页面未发出联网请求。可通过 `CHROME_BIN` 指定 Chrome 或 Chromium；设置 `SCREENSHOT_DIR` 可保留测试截图。不要求软件帐户登录，不连接设备。
