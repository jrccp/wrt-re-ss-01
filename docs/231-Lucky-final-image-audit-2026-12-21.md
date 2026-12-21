# 231 Lucky 3.5.0 最终镜像启动失败排查与原件保护
- 日期：2026-12-21 台北 22:57–23:xx
- 分析模型：ChatGPT（当前执行环境未公开精确模型编号/版本）。
- 旧实机 231：Lucky 临时配置启动 HTTP200、VmRSS88748kB，清理后恢复，原配置未修改；该次为旧核心，不证明新3.5.0实机。
- run50809119453 前置官方3.5.0 ARM64隔离QEMU启动PASS，正式系统/包编译完成、LZMA内核payload 5126380B；最终镜像Lucky隔离启动exit10，整包未发布。第三轮 run50819242039 正在运行（含WiFi监管域与之前全部修复）。
## 独立实测
1. 官方 v3.5.0 ARM64 archive SHA256 e79982e1733d51b3237838e251bbc606e65aad1904884fb65a427d57bb6f83e3；原始 binary 14309477 B, SHA256 b468d1170d5f7fca6afc582138aade54be62e6326d066401a678a52cc7e0c0ef。
2. 原件为ARM64静态UPX打包ELF，无section headers。末尾879B超出最后Load segment。
3. 固定 ImmortalWrt 4eb6bce362234263724705f2a3461b3cc3f3d4f9 的 sstrip3.2 源归档 SHA 9b81e6c53e0c94fc198d9882eb737156f36d565152dc32118897c77b06a2687c。云端重新编译并对副本执行标准sstrip，结果14308598B，SHA 682690df325be2fcd780bcede6ee253a0cca02ea0065d7d15a9eac67eb43846e。与原件前缀完全一致，但截断879B。明确证明打包过程可能改变供应商文件；不宣称这一截断已证明导致此前启动exit10。
4. Debian QEMU 10.0.13 已用官方校验包提取，两个副本均能执行并输出命令行usage；云环境允许unshare但禁止开启隔离loopback的netlink，无法比较HTTP测试。不可把CLI能执行等同Web服务正常。前轮镜像startup日志未输出且未导出失败镜像，不能确认最终二进制真实SHA。
## 修复与验收
- 第四轮 commit 98b1d234d0f697b3a0e2c7953387e2c2d528a52f，run 50830550813 https://github.com/jrccp/wrt-re-ss-01/actions/runs/50830550813
- 只对Lucky包设置 RSTRIP:=: STRIP:=: 保留官方预构建文件；编译前与实际sysupgrade rootfs中的文件都要求官方原始 SHA、cmp逐字节一致。失败时保存独立隔离启动日志；不放宽原有功能、签名、容量、监管域、最终Web启动门槛。
- YAML、所有shell run 的 bash -n 通过。尚待正式编译/最终审计/实机升级。若确认官方核心确实在目标条件下不能启动，遵守用户要求剔除；不以模拟故障冒充实机故障。
- 参考官方发布 https://github.com/gdy666/lucky/releases/tag/v3.5.0 及固定上游工具 https://github.com/immortalwrt/immortalwrt/blob/4eb6bce362234263724705f2a3461b3cc3f3d4f9/tools/sstrip/Makefile .
