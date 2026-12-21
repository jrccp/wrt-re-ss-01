# OPNsense 路由模式：兼容性设计（待实际拓扑核验，非本版可用功能）

用户现有 OPNsense 负责 VLAN 与跨 VLAN ACL。不能把直连模式的 subnet 验证改为“所有私网”从而绕过上游策略。保留默认关闭与启停/单设备30分钟机制，并明确独立模式。

## 直连与路由的区别
直连：所选受信接口 (br-lan 或 br18) 的一个 IPv4 直连子网；输入 CIDR 必须是其子集。已实现 review candidate。
经 OPNsense：管理者单次明确选原始源 CIDR、实际 ingress (只允许已验证信任接口)、本机 USB/IP 服务地址、OPNsense 下一跳的私网地址。路由模式要求上游保留源IP，不支持 SNAT 对端冒充路由器地址；绝不把源前缀自动扩大或替换为网关身份。

## 设计验收门
1. 在真实231/OPN拓扑上独立只读确认 ingress 对应逻辑口、唯一局部IPv4目标、OPNsense下一跳地址与MAC/路由关联（ARP只作为辅助证据）。验证该网关自身在受信直连子网，并且不是设备本机地址；WAN/guest禁止。需要用户确认目标 VLAN 经过 OPN ACL。
2. 严格归一 RFC1918 CIDR；若网段与 ingress 直连范围重叠，则使用直连模式，不允许把它当路由网段。检查 ip route 和策略路由规则：源CIDR整体均须可经明确下一跳反向送达；存在更具体路由、策略路由、多个表或无法解释的 default fallback 时拒绝。不能只抽查 CIDR 一个IP就宣称整个前缀安全。
3. 允许规则只匹配 selected iifname + original source IPv4 CIDR + local destination IP + TCP3240；其余 USB/IP 一律落入早期 drop guard。匹配只从本 guard return，不在 fw4/OPN 自动生成 accept，也不添加路由/NAT。上游 ACL仍需放行目标服务IP:3240。
4. 访问授权过期或 fw4 reload 时清空动态集合并由 watchdog 清理绑定；如反向路由、服务目标 IP、ingress 或下一跳变化，撤销规则并释放。若源端 SNAT 或状态不明必须拒绝，不能凭 OPN 网关的地址猜原客户端。
5. 后续隔离 real nft netns 需包含 CLIENT VLAN -> OPN router -> USB/IP host，验证源IP保留且允许指定CIDR，错误源/接口/目标、OPN ACL 拒绝、SNAT、下一跳不匹配、路由改变、IPv6、超时及reload fail-closed。

本 revision 未启用路由控制；真实 ingress/service IP/next-hop 仍未确认，不能发布为完整功能。上游 OPNsense 不改动，本机现有打印 VLAN 规则不扩张。模型：OpenAI ChatGPT（精确版本未公开）。