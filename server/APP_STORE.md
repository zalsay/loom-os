# LoomOS App Store · 671

671 默认使用 [公网商店目录](https://public-1300265842.cos.ap-shanghai.myqcloud.com/LoomOS/Apps/catalog.json)。直接进入 Tools → App Store → Online；已保存的自定义地址优先。发布到同一目标：在 server 目录使用 `python3 publish_cos.py --cos /path/to/app.json`。桶、地域和前缀来自 `store.json`；凭据只从发布机环境变量或 `.env` 读取。以下手动指定地址步骤用于自定义商店或旧版固件。

## 直接使用腾讯云 COS（推荐）

发布机 → COS 的 `store/` 目录 → 小屏直接 HTTPS GET。无需运行 Go 服务、数据库、静态网站或 CDN。只给商店目录下的对象开放匿名读取；写入仅允许发布者。发布工具不改桶权限。参考腾讯云 [地域与访问域名](https://cloud.tencent.com/document/product/436/6224) 和 [COS 权限说明](https://cloud.tencent.com/document/product/436/68279)。

**控制台上传**：在 server 下运行以下命令，将生成的 `store/` 目录上传至桶根目录，先传包文件，最后传 `catalog.json`。按原始字节上传，不要格式化 JSON。以后请复用同一份完整的本地目录；若从其他机器接手，先同步当前线上目录。

```sh
python3 publish_cos.py --out ./store /path/to/reef.json /path/to/noel.json
```

**直接发布**：在发布机的 Python 虚拟环境中安装 SDK。在 `server/.env` 填写 `COS_SECRET_ID`、`COS_SECRET_KEY`，临时凭据另填 `COS_SESSION_TOKEN`。工具自动读取脚本同目录的文件，已有环境变量优先。凭据只需能读取目录和写入该前缀，不放入固件。在 server 下运行（替换桶名、地域和包路径）：

```sh
python3 -m pip install cos-python-sdk-v5
python3 publish_cos.py --bucket loom-1250000000 --region ap-guangzhou --prefix store /path/to/reef.json /path/to/noel.json
```

工具读取 COS 上现有的 catalog.json，合并新条目，先 PUT 内容摘要命名的包，再 PUT 目录并读回。目录使用 no-store，摘要文件可长期缓存。首次发布时仅 NoSuchKey 视作空目录。每个前缀使用一个发布任务，避免同时写入；发布前复读检查不能替代原子并发控制。同 ID 同内容跳过，修改包时递增版本。当前最多 64 个 App，每包最大 64 KiB。设备校验摘要和包内容；新包首次启动成功后确认，否则回退。

**小屏**：将工具输出的根地址（例如 `https://loom-1250000000.cos.ap-guangzhou.myqcloud.com/store`）填到设备的 `/loom/config#store`。670 支持 128 字符，669 仅支持 48。完整操作见文末。设备只读 `catalog.json` 与 `<sha256>.json`，无需桶列表权限。

## 可选：自建 Go 发布服务（669 起）

同一个 Go 服务可以分发 Runtime 和 Loom App。App 目录独立，装 App 不会刷写固件。
发布者持有商店的发布令牌，浏览和下载公开。设备通过 HTTPS 拉取目录和原始 JSON 包。

### 部署

在 server 目录运行 `go build -o release-server .`。给服务进程设置环境变量
`LOOM_APP_PUBLISH_TOKEN`（不设时只读），使用一份可持久化、单实例写入的数据目录：

```sh
./release-server serve -root /var/lib/loom -host 127.0.0.1 -port 8080
```

把公网域名的 `/store/*` 原路径反代到该服务。例如以下 Caddy 配置（替换域名）：

```caddy
apps.example.com {
    reverse_proxy /store/* 127.0.0.1:8080
}
```

使用设备信任的公共证书，直接返回内容，不重定向。不要缓存 catalog.json 或重写安装包。
`GET https://apps.example.com/store/catalog.json` 首次返回 `{"schema":1,"apps":[]}`。
只做静态托管也可将服务数据目录下的 `app-store/` 同步到 HTTPS 的 `/store/`，先传所有摘要文件再替换 catalog.json。静态托管的发布端仍是原始 Go 服务。

### 发布与更新

在发布机上用环境变量提供同一枚令牌（无需写入 App 或固件）。在 server 目录运行：

```sh
python3 publish_app.py https://apps.example.com/store /path/to/org.example.clock.json
```

使用与 Wi-Fi 上传相同的 Loom JSON 包（manifest 和 files，最多 64 KiB）。同 ID 再发布时递增 manifest.version，例如 1.9.0 → 1.10.0；目录保留每个 ID 的最新版，最多 64 个 App。请先在本地测试启动；服务端只核对包结构和版本，运行时检查权限、兼容性和 Lua 语法。已发布版本不可原地覆盖。

- 发布：`POST /store/publish`，Bearer 令牌，正文是原包。201 返回 id、name、version、size、sha256；401 无发布权限，409 版本冲突或目录已满，413 超限，422 包格式不符。
- 浏览：`GET /store/catalog.json`。每条记录与发布响应格式一致。
- 下载：`GET /store/<sha256>.json`。旧版本仍可按摘要读取；当前列表更新不会换掉用户选中的包。

## 小屏操作

1. 在设备的 `/loom/config#store` 输入商店根地址（如 `https://apps.example.com/store`），点击 Send store address。
2. 小屏 Tools → App Store → Online → Use store。确认后地址保存在 NAND 的 `loom-os/app-store.url`；更换商店时重新发送并确认。不要填单包或 catalog.json 地址。
3. 再次进入 Online 或在最后一页点 Refresh 获取最新目录。更新优先显示。点 App 看版本，再点 Install 或 Update；下载时 Back 放弃本次安装。Open 首次成功启动后确认新版本；启动失败由现有 App Runtime 回退。未首次启动的版本先 Open，再升级。已回退的失败版本仍占用该版本号，修复后发布更高版本。
4. Tools → App Store → Local apps 仍可安装 Wi-Fi / USB 本地包。原有上传接口不变。

