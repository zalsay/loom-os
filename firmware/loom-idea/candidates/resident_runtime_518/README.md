# IDEA 518 · Loom App 安装包收件目录

在 517 的 USB-only Iris 启动前注册 `loom-pkgs`，仅映射 `/nand/loom-os/packages`。
未就绪时返回 BUSY，平台初始化成功后由 app_main 检查并创建目录，再发布状态。
注册或目录失败时记录错误，继续原有 UI 路径。允许枚举、读取和新建文件；Iris 在提交前校验 SHA-256。
不开放删除、建目录、重命名或覆盖。只限目录，不按扩展名过滤写入；包内容由 Loom 另行验证。

将独立包传入卷根目录，文件名为 `org.loom-os.hello.json`。Loom 内点 Install → Hello → Install，
点 Open 运行，Back to Loom 返回。Manage → Uninstall Hello → Uninstall 删除安装内容、私有数据和日志。
安装包仍在收件目录，可重装。同名包不能直接覆盖。

仓库根目录运行，用新输出目录；主机验证使用 macOS CommonCrypto 和官方 Iris worker，模拟任务和文件系统挂载。
打包读取 517 和 518 已有离线回执，校验输入、保留分区布局与 SYSTEM 资产。

```sh
python3 -I -B firmware/loom-idea/candidates/resident_runtime_518/verify.py NEW_HOST_DIR --ffmpeg /path/to/ffmpeg
firmware/.build-cache/idf-tools/python_env/idf6.2_py3.12_env/bin/python -I -B firmware/loom-idea/candidates/resident_runtime_518/build.py NEW_BIN_DIR
```

主机回放不覆盖 USB 物理传输或真机 NAND。
