# 574 单镜像工程

用项目固定 ESP-IDF Python 执行 link_574.py。map569 复建 569 的链接 map，临时镜像立即关闭；extra-oz/lto 使用 571 原始 STA 链路 map（而非 571 最终 LTO 或 NAND map），参数 --sta-map。两种 574 对照均使用默认 zlib，不设置 LOOM_571_ZOPFLI=1。原始 STA map 可通过 idea_sta_budget_571/budget_detail.py 的同一离线测量重建。先阅读同版本证据目录的验收记录。

用 idea_sta_budget_571/verify_link_receipt.py 检查生成 ELF，再用 check_boundary_574.py 校验独立单镜像、保护性调用图、配对及无 NAND 资源依赖。compare_maps.py 接收 N 组事实图和镜像收据，供复核。所有代码仅面向本机离线文件，不调用 USB、Recovery、NAND 或网络；容量结果不是更新候选放行凭证。
