# IDEA 517 · Resident Runtime entry

517 将 515 的固定 SYSTEM searcher 接入 512 的 resident display owner。原生 VM
直接加载当前 `main.lua`，首帧完成后才进入常驻循环；它注册 `storage`、`json`、
LVGL、touch、UTF-8 和 coroutine，关闭 `loadfile`/`dofile`/`package.loadlib`，
App 源码通过受限的 `storage.read_file` + `load` 从 staging 或版本化 release
加载。

主机验证使用真实当前 SYSTEM 资产、真实 Lua 5.5、LVGL host bridge 和 Hello App：

```sh
python3 -B firmware/loom-idea/candidates/resident_runtime_517/verify.py \
  /tmp/loom-517-review \
  --ffmpeg /path/to/ffmpeg
```

通过的场景包括安装、安装后首次打开前卸载、打开两次、返回、取消卸载、确认卸载、
重装计数重置、正常退出和模拟 USB 退出。没有刷机、
复位、网络写入或 Mosaico 真机验收。

运行 `python3 -B firmware/loom-idea/candidates/resident_runtime_517/link.py` 做 S31 离线链接。
临时目录中重新编译 SYSTEM 组件，核对 ELF 含当前所有 Lua 源码后自动释放构建目录。
原生模式仅接入本地 App 和退出操作，不启用依赖 DATA 发行目录的 HTTP worker 或更新任务。
