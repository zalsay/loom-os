# S31 固定 RAM/NOR 试读主机核心

`mosaico_ram_reader.py` 无设备执行CLI、USB枚举、串口打开或复位入口。导入不会访问设备。`PilotReader`接受已打开的transport、当前端口清单回调、可信4KiB基线和私有新输出目录；默认拒绝RAM执行。测试仅使用公开fixture和fake transport。

固定范围：esptool5.6.0 bundled S31 JSON SHA锁定，text7512/data204共7716B、入口0x2f00238c、USB-OTG块2048B；NOR仅0x2000起4096B两遍。不支持整片备份、NAND、任意地址或命令扩展。

流程为单次SYNC及7个仅读响应、20B安全信息（chip_id32/secure boot与secure download关闭/Flash加密计数关闭）、直接低层SPI_ATTACH和固定JEDEC0x9f寄存器序列（0x1840c8/16MiB），再固定RAM段/序号/checksum/MEM_END/OHAI，最后两次D2、累计ACK、MD5、私有fsync/完整读回和SHA/基线逐字节比较。命令payload与顺序守卫拒绝乱序、任意SPI值、写/擦/复位/NAND。只轮询JEDEC完成位最多10次，不重新发送JEDEC或SYNC，不自动重连或重试。

成功返回仅说明与调用方提供的基线相同；`reference_is_session299`只有SHA等于记录的299摘要才为true，公开fixture测试必须为false。它不是独立证明基线来源的认证。未来live入口必须重新验证299已pin的私有两份文件/权限/大小/SHA和逐字节一致，不能仅相信调用方传来的摘要。

每I/O最多2秒、控制器总预算最多60秒且每次I/O前后检查monotonic时钟。此为合作式截止，不能中断失控transport；未来仍须外部普通进程硬截止。失败停止、close-only，不复位、不Flash finish、不主动改DTR/RTS；保留已创建的私有输出，不覆盖、不自动删除。关闭不代表RAM stub退出，异常后设备状态可能未知。

`EsptoolIO`仅包装已经打开的精确S31 ROM类、5.6.0版本，临时设置并恢复读/写timeout；未真机验证。未来live启动器还必须处理唯一303a:0020端口/占用、打开前后身份、CDC控制线、禁trace正文泄漏、授权与录制门控、输出私有父目录，以及独立总截止/失败记录。当前核心不替代这些门槛，不能直接宣称可安全部署。

主机白名单不是对恶意Python/transport的安全沙箱；官方通用stub仍有写/擦能力，启动会修改时钟/SPI易失状态。不是专用只读固件、零副作用承诺或完整NOR/NAND/恢复验证，deployment_ready=false。
