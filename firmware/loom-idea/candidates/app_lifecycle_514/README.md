# 514 · 本机运行独立 Loom App

从仓库根目录执行，依赖已有的 496 构建树和 512 预览依赖。只在临时目录构建主机程序，输出目录须不存在。省略 `--ffmpeg` 时只导出安装包和截图。

```sh
python3 -B firmware/loom-idea/candidates/app_lifecycle_514/preview.py /tmp/loom-514-preview --ffmpeg /path/to/ffmpeg
```

程序运行校验过的 Runtime 文件中的 `main.lua`，使用 512 预览桥、原生 LVGL 指针事件、固件源码里的 storage / JSON 模块和本机临时 DATA。板卡、GPIO、触摸可用性和时钟由主机模拟。回放是每次点击前的 LVGL 渲染帧，每帧停留 1.5 秒，圆圈为点击坐标，不能用来测量响应时间。

单独生成本地安装包：

```sh
python3 tools/pack_loom_app.py examples/org.loom-os.hello /tmp/loom-packages
```

由系统将 `<id>.json` 放到 DATA 的 `loom-os/packages/`。本地入口只接受不需要权限、未声明服务且不超过 64 KiB 的文本包。安装时重新读取包，检查清单、文件名、版本和目标目录，写入独立的版本目录。App 不能直接调用该系统入口。

操作：Install → Hello → Install → Open → Back to Loom → Manage → Uninstall Hello → Uninstall。首次启动成功才确认版本；卸载只删除已安装副本和该 App 的数据、日志，保留安装源。其他应用的旧式平铺目录不允许卸载。多 App 时用 View apps 查看详情。

这不是可刷写镜像。512 的固定 VM 与完整 Runtime 的模块和生命周期不同，513 仍为诊断入口。后续设备版本需接通 DATA、受限的 App 文件加载和系统模块，在保留原有 IDEA 返回与 Vibe 维护路径的前提下验证。
