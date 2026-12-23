# IDEA STA＋网页容量实验（非安装候选）

现有 569 封存不变。所有代码、编译、资源解包和 HTTP 生命周期测试在本机执行；不探测网络、不操作开发板，不触发 Wi‑Fi 或 HTTP。
 
1. budget_detail.py 用固定 S31 SDK 量出当前布局的 STA 基础链接成本，并生成临时 map。measure_opt.py 从该 map 选择已实际链接的 C 对象重新以 -Oz 编译；不关功能、日志、诊断、密钥检查或原恢复路径。只更换临时归档。
2. solid_assets.py 用 ROM 可解的 raw DEFLATE 无损打包 74 项 SYSTEM 文件。仅对闪存内固定、产物绑定的资源解码；使用定长 PSRAM 而不是内部堆，ROM 工作区另分配在 PSRAM，一份缓存一次发布。必须满足输出长度及整包 SHA‑256；原有逐文件一致性检查仍在。不能从 DATA、网页或 USB 向解压器传入数据。
3. font_assets.py 无损打包原 14 / 36 像素字形。只改变固定 glyph plane 的驻留方式；描述、字距、映射与字节一致。start gate 不改变现有配对。合计固定 PSRAM 常驻量 402,938 字节，另有首次解压的有限临时工作区；真机首次渲染耗时、并发和 PSRAM 余量尚未验收。
4. sta_static.c 对既有已关联的默认 STA 网卡与当前 IPv4 租约提供精确 GET/HEAD；不创建 STA、不发起连接、无写路由。只可由未来的 Wi‑Fi 所有者在连接/断开事件中串行启停，当前不会由启动或 UI 调用。静态 gzip 页面和源码与已审阅的公开资源相同，不读真实配置。
5. check_sta_static.py 以生产 SDK 交叉编译独立代码和运行主机生命周期测试；test_solid_assets.py 与 test_font_assets.py 核验精确字节及失败分支。verify_link_receipt.py 校验诊断 ELF、S31 封装、现有分区上限、74 项资源、两套字形、网页和无 Wi‑Fi/HTTP 启动调用。
6. 以固定 IDF Python 复跑 measure_opt.py 时使用 --with-http --with-compression --with-fonts --with-compact-route，以及从原先离线缓存加载 zopfli==0.2.3.post1 和 LOOM_571_ZOPFLI=1，不从外部下载。生成的 ELF/map 是诊断中间文件；不生成可部署候选，不执行刷写或回滚。
