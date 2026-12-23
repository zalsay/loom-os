# 受限 RAM/NOR 启动入口与硬截止

`mosaico_ram_launcher.py`提供未来live调用的`execute()`，默认拒绝；没有面向用户的设备执行CLI，不在导入时枚举或连接。必须有本次明确的7716B RAM执行/固定0x2000起4KiB双读授权、原始确认时间和CDC控制线风险确认，以及当前session两路正式录制ready的固定SHA、精确存活录制命令、剩余预算。按2026-11-10用户要求，授权不再因经过120秒自动过期；时间仍须为正、有限、非未来值，保留原值不刷新。该授权只适用于已确认范围的一次尝试，计划/输入绑定、独占消费和失败不重试保持；没有授权仍默认拒绝。计划字段authorization_max_age_seconds=null。授权字符串是防误操作门，不是远程身份认证或对恶意调用方的安全边界。

取消的只是授权年龄上限，不是45秒设备阶段监督、录制剩余预算/15秒尾部或其他操作超时。313原失败及封存保持，不重跑旧入口，也不因此自动启动真机。

打开前重核299私有pass1/pass2的0700/0600、普通文件/无链接、4096B、固定SHA和逐字节一致；校验固定S31 RAM工件。Darwin IOKit-backed pyserial枚举唯一303a:0020端口，只对确认路径lsof；占用未知或被其他进程使用即拒绝。打开一次后重核location/serial元数据、设备节点及已打开fd身份，lsof必须只见当前worker；再交给已验收的固定主机核心。不调用connect、run_stub、高层attach_flash、CLI reset或自动重连。

固定pyserial3.5/esptool5.6.0，先创建port=None的关闭对象、预设DTR/RTS=false及exclusive，再open一次；向ESP32S31ROM传已打开对象，trace=false。**这不保证OS/驱动没有打开/关闭瞬态**：本机serialutil默认两线true，serialposix.open会应用当前值，关闭可能产生驱动控制线变化。未来现场授权须接受这一风险，不能把“没有主动reset命令”写成“保证无复位”。

普通worker独立进程组，父进程wait最多45秒，超时TERM后0.5秒再KILL、1秒回收预算；核心合作式预算30秒。普通进程不是代理。强制终止不会执行设备复位，设备可能保留stub或未知状态。输入准备/进程创建不在worker wait的45秒内，不能声称整个execute全路径严格45秒。录制门保留15秒尾部，外层live runner还需继续执行窗口/画面门及自身总截止。

每次新建私有attempt并独占request/consumed/阶段/结果文件，fsync；同session不能再次启动。日志只存类型/状态，不存异常正文、端口完整标识、MAC或NOR/RAM正文；正文仅在私有reads/pass*.bin。子进程stdout/stderr禁落盘。失败/硬截止均保留私有partial，不删除、不自动复位；零退出仍需父进程重核两份私有读取文件与299基线，不能当作成功。

录制器身份使用进程内Darwin只读libproc/sysctl查询，不执行setuid的`/bin/ps`。只查询ready里的两个PID，核对同用户、活态、出生时间稳定、精确可执行路径与逐项argv；不枚举、不返回环境变量、无降级或重试。API/ABI不支持、查询被拒绝、退出或不匹配均拒绝。KERN_PROCARGS2是Apple不稳定接口，升级系统后仍需重新实测；这不是针对恶意Python调用方的隔离或硬件画面证明。

当前测试仅fake串口/设备清单/公开fixture和本地无设备普通进程；不等于现场CDC、端口采集、RAM启动或读取通过。身份核查仍须结合外层本次窗口及短测实审。完整NOR/NAND/作品备份与恢复、Runtime/自启/点击仍未验，deployment_ready=false。首次live试验必须新双路、另获授权，不直接完整备份/刷写。
