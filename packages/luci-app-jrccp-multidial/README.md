# JRCCP 多线多拨 – luci-app-jrccp-multidial 0.1.0-r1

分析日期：2026-12-21（台北时间）。分析工具/模型：OpenAI ChatGPT 编程代理，当前运行环境未提供可核实的具体模型型号和构建版本，故不虚构版本。源码核对依据、模拟测试与实机验证分别标注。

## 支持范围

- 适用于 ImmortalWrt/OpenWrt 原生 netifd、PPPoE 与 MACVLAN；231（RE-SS-01）基线内核 6.18.67 已构建相关模块，但本插件尚未实际编译成 APK，也未在真实设备安装。
- 安装默认关闭：不包含 init/service/uci-defaults/hotplug，不自动启动，不改变 AP 管理地址、无线、LAN、DHCP、已有其他网络配置。菜单：网络 → JRCCP 多线多拨。
- 选择已经在线、配置为 PPPoE、唯一属于 WAN 防火墙区域、独立的非桥接以太网/VLAN 端口。不能选择 DHCP 或管理 LAN；无符合条件的 AP 禁止启用。
- 总路数 1–8（包含原 WAN）。选择 N 创建 N−1 个 netifd MACVLAN 虚拟设备及附加 IPv4 PPPoE 接口，保留主 WAN。原线路用户名/密码仅从 UCI 在设备内部读取；后端通过 stdin 传递给 UCI，不返回、不记录、不通过 RPC 输出。
- 附加会话明确关闭自动默认路由、DNS 与 IPv6，**不做流量负载均衡、不承诺提升速度或单连接聚合**；没有 IPv6-PD 多前缀支持。8 路上限是插件限制，非实机性能数据。同账号并发是否成功取决于运营商许可、线路/OLT/BRAS 及设备数据面。
- 用户可明确确认启用或关闭，随后查询在线状态；配置保存成功不是线路注册成功。网络和防火墙是 reload，不使用网络重启或 killall；应用期间连接可能短暂受影响。
- 负载均衡后续可选 dl12345 的 native nftables mwan3 3.6.12-r1，需独立完成 IPv4 连接级分流、NSS/硬卸载、PBR 与 IPv6 实机测试。

## 安全边界和回退

仅两个 RPC 方法：status 读（仅接口名称、底层设备名称、布尔在线状态）、apply 写（固定的 WAN 名称和 1–8 整数）。独立 RPC ACL，没有通用文件、UCI 全局写或命令执行授权。只管理固定 `jrccp_md_{d,w}2..8` 且带所有权标识的段及其防火墙成员；拒绝未受管同名对象。禁用只移除插件生成的段，不重写源 WAN、LAN、其它 WAN、防火墙其他成员。

私有 UCI 暂存目录，拒绝待提交的 network/firewall、并发插件调用、改动前后比较源文件；UCI 批处理/提交失败不会写入现场配置。两份配置先分别写入同一文件系统的暂存文件，之后分别原子替换；第二份失败尝试恢复第一份。两文件不是跨文件系统原子事务；并发其他管理员写入或突然断电仍有窗口，建议仅在维护时间使用。reload 失败明确返回已保存但加载失败，不谎称成功，也不覆盖可能出现的其他管理员更新。禁用附加会话可回到原主 WAN；如插件卸载前未禁用，生成接口可能仍存在，卸载前请先在页面选择关闭。不能自动修改实际设备。

## 源码比较

- 231 旧成功 run 50675419105，commit 451f4bec7dddd468ae2eae676a8d7935382812f6，IMM_REF 4eb6bce362234263724705f2a3461b3cc3f3d4f9；验证日志显示同批 PPPoE、MACVLAN、luci-proto-ppp 已验签，syncdial/mwan3 仅进入 feed，并无 APK 成品验签记录。
- [ImmortalWrt syncdial 2.0-r25](https://github.com/immortalwrt/luci/tree/5ee584a3bab1e8766c1adc9e0aae260ee766584d/applications/luci-app-syncdial)：原版 disabled 检查前清除 vwan/macvlan、多种全局配置改动、全局 killall pppd 与固定防火墙 zone 下标，不能直接集成。
- [X-Wrt xwan 1.0.1-r1](https://github.com/x-wrt/com.x-wrt/tree/154ca79ea1b9453447214d931cea73dbef2a925b/luci-app-xwan)：默认关闭、支持总路数；但有清理全部 mwan3 接口/成员/策略、禁用时不清除已生成接口及未声明 mwan3 依赖等问题。此独立实现不直接复制两者脚本。
- [netifd/macvlan.c](https://github.com/openwrt/netifd/blob/master/macvlan.c)：MACVLAN 父设备参数为 ifname。使用 netifd 原生管理，不手工全局 ip link 清理。

## 构建与验收

将目录复制到 ImmortalWrt buildroot `package/jrccp/luci-app-jrccp-multidial`，重新执行 feeds install 阶段后的配置生成及 `make defconfig`。要求 CONFIG_PACKAGE_luci-app-jrccp-multidial=y；用同一次构建的 kmod-macvlan、kmod-pppoe 和 PPP 协议软件包，严格核对 APK 签名/ABI、镜像容量和 LuCI ACL/菜单。不要单独混装不同内核 kmod。

离线测试：
```
sh -n root/usr/libexec/rpcd/jrccp.multidial
node --check htdocs/luci-static/resources/view/jrccp-multidial/index.js
node tests/test_view.js
python3 tests/test_mock.py
```
模拟后端通过实际 rpcd list/call 参数入口执行 shell，替换为隔离的 UCI/ubus/jsonfilter mock，不是实机；实际 LuCI JS 通过 DOM/rpc mock 执行用户操作，非浏览器/真实 rpcd。实际 APK 构建、真实 UCI 语法兼容、mwan3 分流、光口 PPPoE 多会话与 231 刷机后访问均需要分别验证；不能将模拟测试写成实机通过。
