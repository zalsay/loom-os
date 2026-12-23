# Runtime HTTP control

## 当前实现与验证（2026-10-20）

部署更新：session59已把含后续触摸修正的73项源码暂存至
`/nand/inbox/r_2679edd93d70`，全部SHA-256读回一致，validator另行读回通过。
Agent回复试用额度耗尽，未取得新版编译/require执行报告。
Runtime仍未安装、激活或boot，新固件尚未刷写，自启未启用，真实HTTP配对/控制未验证。
session60的32项构建工具测试通过，但新固件配置在固定组件
`touch_sensor_fsm 0.9.0` 的registry解析处失败，尚无可刷写的新产物。
session61单次只读请求确认官方storage的19项版本索引不含0.9.0，exact筛选为空。
session62包检查在首个请求出现HTTPError，未得到0.9.1~1兼容结论。
后续session67保留0.9.0版本/哈希，通过本地vendor覆盖和真实Manager锁完成配置；
build03编译因main未声明cap_lua早期依赖而失败。已修正，session70以新的build04
独立验证，尚不以旧产物作为本次固件。session68/69部署测试各出现一个夹具错误，
均未开始真实备份或向Mosaico请求；69补充脚本未启动，错误记录保留。
session70中build04配置成功，实际编译约996/3519步后达到530秒预算，
进程组已停止，构建可续接但尚无完整产物。session71的10项部署测试及
1项CMake依赖测试通过；单次真实只读备份之后，driver在清单检查处
以`excluded_entry_not_supported`停止，尚未POST或上传loader，构建分支未执行。
session73续接同一build04完成build/package/inspect，22项固件产物均已核验，
保存于`firmware/artifacts/2026-10-20-runtime-secure-04/`；未刷写设备。
当次USB设备0、无usbmodem端口。导出上限现改为128KiB（256字节分块、30秒），
实际90,189字节文件仍需导出并保存原始字节及一致哈希，不能用主机样例替代。
session74的18项Python通过，Lua超时mock仍使用旧10秒跳时而失败；未访问设备。
仅修正mock后，session75在双路录制内通过18项Python、两组Lua及diff-check，
单次只读备份保存195个文件共998,943字节，清单251项/196个文件、大小稳定；
另一个90,189字节文件仍未备份。随后3次POST分别上传exporter、私有binding和Check loader，
全部接受并精确读回，终态`loader_uploaded_not_run`。旧Check已实际备份为0600，
12,474字节及SHA-256与已知旧入口一致。新loader为6,422字节，SHA-256
`95be73f07aa8f0500b36c648c0a17fa519e9c9255ece3689c4a004b10c9113de`。
没有重试、执行validator或Runtime、刷写或重启；需在Works本机启动
`Loom Runtime Check 2b4663`一次，完成真实文件导出与新版validator。双路素材结论
另见各session独立验收记录，不能用上传成功替代执行或完整备份。
源码核对确认，原厂Settings更新页仅显示版本信息，没有Web OTA写入实现；
后续固件部署需要可用USB连接，不能用HTTP文件上传代替刷写。
另核对固定源码的Works启动链：非活动条目每次启动均从已注册entry路径
重新`luaL_dofile`，因此可在保留并校验旧文件后更新已有Check入口，
由本机点选执行新检查，无需依赖LLM或重新注册。若条目仍活动，点击先停止；
这一替代路径尚未在现场验证，也不是远程执行接口或备份完成证据。
以下session47–52段落是实现阶段的历史边界，不应读作session59仍未上传。

代码已加入默认关闭的开机入口，以及逐模块 HTTP 管理接口。session47
曾冻结 68 个 Runtime 文件和 4 个支持文件；新增配对后的session51已通过
12组Lua与52项Node/Python主机回归，并离线冻结69个Runtime文件及4个支持文件。
session51使用旧64位hex令牌；本轮按用户要求改为4字符令牌，session52独立
通过12组Lua与53项Node/Python主机回归，离线冻结73项输入，不以旧回归替代
新实现验收。随机源/触摸/屏幕配对/HTTP仍未在真机验证，性能收益未测量。
session52当时没有上传、安装、激活、启动、重启或刷写设备，也没有执行真机HTTP控制。
当前上传及固件编译进度以上方session59/73/75为准；真机开机/HTTP联调尚未完成。此前设备上的
触摸前置检查仍为 BLOCKED，未修改或绕过 `require_touch=true`。

用户已授权开始部署。启用顺序是：完成备份、编译及核验USB后部署新固件 → 部署稳定 bootstrap 和已验收
Runtime → 设备本机发起一次性配对并保存长期令牌 → 验证控制后再启用开机启动。
设备旧固件不能仅通过上传这些 Lua 文件获得开机启动能力。

新增配对实现：设备设置页本机生成一次性4位码（120秒、最多5次），
`POST /api/lua/loom_control/pair`换取长期随机令牌；调用侧保存0600凭据文件。
撤销/轮换以持久化epoch阻止旧授权的排队请求继续派发。session48/49/50失败
日志保留；session51主机回归通过，媒体结果以其独立验收记录为准；本文不
声称已在真实设备显示配对码或执行配对；原生固件编译已于session73单独完成。

使用下方统一 JSON 请求，将 `module` / `action` / `params` 替换为：

| 目的 | module | action | params |
| --- | --- | --- | --- |
| 查看可控模块 | runtime | modules | `{}` |
| 查看 Runtime | runtime | status | `{}` |
| 开启/关闭开机启动 | autostart | set | `{"enabled":true}` / `{"enabled":false}` |
| 打开已安装作品 | apps | open | `{"app_id":"实际作品 ID"}` |
| 卸载已安装作品 | apps | uninstall | `{"app_id":"实际作品 ID"}` |
| 返回主页 | navigation | home | `{}` |
| 更改亮度 | settings | set_brightness | `{"value":50}` |

这些是接口用法，不是已向当前设备执行的操作；缺少硬件 provider 时返回
`E_UNSUPPORTED`，不伪造控制成功。ID 必须递增，令牌不要放在 URL 或终端
命令参数中。当前只适合可信隔离局域网，不具备生产级 TLS/账号访问控制。

## Boot startup and deployment boundary

See [stable bootstrap autostart](../provision/autostart.md). New firmware must
contain the boot hook and HTTP path protection; updating Lua alone cannot add
power-on execution. Separately provision the fixed stable bootstrap, a healthy
active release, then explicitly enable autostart. Neither this implementation
nor host tests install, activate, restart or flash the physical device.

The modified firmware denies file-list/download/upload/delete access to the
entire `/loom-os-runtime` subtree and recursive deletion of DATA root. Provision
it only through an explicitly authorized privileged deployment path, not the
public file manager. **This is not a security boundary against the firmware's
other development/Agent/Lua execution APIs or local privileged scripts.** Those
surfaces must also be access-controlled before use outside a trusted network.
Do not expose the device to the Internet. The worker rereads the credential for
every control request, so a committed rotation/revocation rejects the old token
on subsequent requests without restarting the listener. A non-secret persisted
authorization epoch also travels with queued commands; the main Lua state checks
it again before dispatch. Revocation/rotation rejects commands queued under an
older authorization. Commands already executing cannot be rolled back.

## Public module contract

Authenticated `runtime.modules` returns the current explicit action registry.

| Module | Actions |
| --- | --- |
| runtime | status, modules, soft restart (not physical reboot) |
| autostart | status, set (`enabled` boolean, applies on a future power-on) |
| apps | list, status, install (`app_id`, staged local package), open (`app_id`, optional object `args`), stop, uninstall (`app_id`) |
| navigation | status, home, back, reload, settings |
| services | status, stop (`id`); `start` returns `E_UNSUPPORTED` in the foreground-only Loom Runtime |
| settings | status, set_theme/set_brightness/set_volume (`value`) |
| ui | status, set_title (`title`) |
| sensors | list, read (`id`) |
| notifications | show (`message`, optional `title`/`level`), get/dismiss (`id`) |
| timers | status, after (`delay_ms`, `message`), cancel own remote timer (`id`) |
| updates | status, cancel an existing download; no remote installation |
| network, agent | provider status; no unpermissioned request/prompt execution |
| capabilities | actual registered API/sensor/permission catalog |
| gpio, storage, store, creator | status explicitly unavailable; actions return `E_UNSUPPORTED` |

Missing brightness/volume/sensor providers remain unsupported. This API does not
make unavailable board drivers work. App/navigation commands report queued
acceptance, not completed rendering. Inspect subsequent status and device logs
to establish execution. Full Runtime remains blocked until its original UI and
touch gate passes; the listener is deliberately not a touch-gate bypass.

## Opt-in HTTP listener

The HTTP control bridge is opt-in. The preferred setup is local one-time pairing:

1. On the device, open Settings and tap **开始配对**. This is not remotely callable.
2. Read the four-digit code (including leading zeroes). It expires after 120
   seconds or five total wrong attempts; leaving Settings cancels it.
3. POST `{"code":"<screen code>"}` to `/api/lua/loom_control/pair`, with JSON
   content type and no query parameters. Success returns `{"ok":true,"token":"..."}`.
4. Save the independent four-character random token on the calling computer;
   use it in subsequent `/control` JSON bodies. Its format is exactly
   `[A-Za-z0-9]{4}`, case-sensitive (for example, `a7Q2`; not a real credential).
   The four-digit one-time screen code cannot authorize control.

The included client prompts without echo, disables proxies/redirects, never
automatically retries, and writes a new credential file with mode `0600`:

```sh
# .secrets must already be an existing private (0700), git-ignored directory.
python3 tools/loom_pair.py --device http://10.0.0.129 --output .secrets/loom-control.json
```

This is a usage example, not an executed device request. An existing output is
never overwritten. After a timeout or failed save, start a fresh pairing on the
device; the previous code may already have been consumed. Use the local
**撤销远程授权** button to invalidate the token, or pair again to replace it.
Only one token is supported; replacement invalidates previous callers. An
existing token remains valid while a new local pairing is pending. If replacing
a potentially compromised token, revoke it locally before starting new pairing.
Other LAN participants can exhaust the five-guess budget: it is a bounded
brute-force limit, not protection against denial of service.

The four-character token is a deliberate trusted-LAN tradeoff, not a strong
Internet-facing secret. The worker compares four characters without hashing or
encryption. After five consecutive well-formed but incorrect tokens, all
`/control` requests (including the correct token) return HTTP 429 for 60 seconds
without queueing a command. A successful authentication clears the failure
count; successful re-pairing also clears the cooldown. This limiter lives only
in the HTTP worker's RAM and resets when that worker restarts. Missing or
backward-moving clocks fail closed. Another LAN participant can deliberately
trigger this cooldown, so it does not prevent denial of service. No device CPU,
latency or power improvement has been measured; the previous long token also
used string comparison rather than a cryptographic operation per request.

Legacy 64-character hexadecimal credentials are not shortened or accepted.
They load as disabled in memory so the local Settings UI can re-pair or revoke;
the old file is not silently rewritten. Pair again on the device and save a new
client credential file before using the updated implementation.

Codes/tokens require native `loom_security.random_bytes`, backed by
`esp_fill_random` only while Wi-Fi is active. Missing secure randomness fails
closed; there is no clock/`math.random` fallback. Token generation uses bounded
rejection sampling over the 62 ASCII letters and digits, and refuses to issue
the current token again during rotation. Exhausted RNG/collision retries fail
closed, consume the one-time code and preserve the previous credential.
The code exists only in main
Lua RAM. The token is committed through a temporary file, atomic rename and
readback to `DATA/loom-os-runtime/control.json`:

```json
{"schema":1,"enabled":true,"token":"a7Q2","epoch":1}
```

The file is read-only from the control API. Loom OS generates a token on a
successful pairing and returns it only in that pairing HTTP response. It never
prints or transports the token in job arguments, URLs, query parameters, or
the IPC queues. Subsequent tokens are sent only in the JSON request body. Use this
only on a trusted LAN: the firmware listener is plain HTTP, so a bearer token
can be observed by an on-path network participant. The code is also plaintext
in transit: four-digit pairing does not solve eavesdropping or MITM. Use an
isolated/trusted network; this is not an Internet-facing authentication design.

Pairing/native RNG/UI and client changes are host-side implementation only.
Even a successful host acceptance record cannot establish device pairing,
firmware build/deployment, or physical screen-code verification.

The listener is exposed by the firmware Lua HTTP module at
`POST /api/lua/loom_control/control`. Requests must use `Content-Type:
application/json`, have no query parameters, and contain only:

```json
{"token":"<configured token>","id":"1","module":"runtime","action":"status","params":{}}
```

IDs are canonical decimal strings in the range `1` through `2147483647` (no
leading zeroes). Within a Runtime generation they must be strictly increasing;
replays and out-of-order IDs are rejected, including across HTTP listener
stop/start cycles. The system Lua state executes at most four queued requests
per main-loop turn. This in-memory rule does not guarantee replay prevention
across a Runtime restart. If the HTTP request times out, the response says
`unknown_execution; do not retry automatically`; the command may already be
queued or running. Check status before issuing another state-changing command.

Action names and parameter fields are exclusively defined by
`core.control_modules`. Unknown actions/fields are rejected there. The bridge
does not provide arbitrary Lua evaluation, module loading/reflection, file
access, URL fetches, permission grants, raw GPIO operations, Agent prompting,
or remote OTA installation. Error responses contain stable codes and generic
messages; result data is restricted to a field whitelist and bounded depth and
size.

The blocking native HTTP listener runs as a separate `thread` job. It reads the
config itself and exchanges request/response envelopes through per-generation
native `thread.sync` queues. Shutdown stops the job and drains/deletes those
queues. `apps.install` accepts only an App ID for a package previously staged
under Loom's local `packages/` directory. It accepts neither a file path nor
Lua source, does not start the App, and cannot grant system or background
privileges. The foreground Runtime rejects attempts to start App services.

HTTP server support is firmware-dependent. If `http_server`, `thread.sync`, or
the monotonic clock API is missing, Loom OS keeps running without the optional
listener and reports only a generic initialization error code. A failed
required/pending Runtime UI boot still follows the existing bootstrap rollback
path before HTTP control can start.
