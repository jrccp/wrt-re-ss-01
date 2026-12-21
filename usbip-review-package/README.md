# 231 USB/IP 候选 APK：独立安装包审计
分析模型：OpenAI ChatGPT，精确版本未由运行环境公开。候选源码基线 ce30763c6146399d5064d00efc50402f48636459，隔离真实 nft 数据面 CI 50929007089。原始源码 ZIP 16,105 B（非原 APK）；未读取231旧 APK，旧包体积未知。
- 纯 LuCI JS、shell、RPC ACL、nft模板，无 ELF、驱动或内核 ABI。固定 apk-tools v3.0.13-r0、apk v3 compat 3.0.0_pre1；按 OpenWrt package-pack.mk 的 PKGARCH=all 约定采用 noarch。目标依赖解析、LuCI实机加载和 USB 设备未测试。
- 独立命名 luci-app-usbip-control-review，独立 LuCI /admin/services/usbip-control-review、RPC/ACL、临时状态与锁，不覆盖历史包文件。无安装钩子、rc.d挂钩、UCI、hotplug或活动fw4 include。guard模板仅放 /usr/share/usbip-control-review/firewall-template.nft。仅安装不会启动、更改、重启或开放任何服务。候选guard不存在或旧guard仍活动时阻止启动。
- 保留 OPNsense 源IP、接口、目的和固定静态反向路径。单CIDR或手动明确批准最多8段同路径CIDR，不做通配、SNAT回退或上游改动。
- 迁移需独立维护窗口：备份原防火墙文件，核对 SSH/控制台、原 USB/IP 会话和 p910nd 状态；确认是否需要替换旧guard。不要叠加冲突规则，不自动重载防火墙或rpcd。若回退先停止候选共享/解绑并验证进程和监听停止，再原样恢复旧防火墙，最后移除独立包。实验公钥只对应本包，正式部署需独立批准和受信构建链。未部署231、未导入用户设备密钥。
