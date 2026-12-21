#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-2.0-only
"""Apply the two exact RPC socket lifetime fixes verified on the user's 231.
The full relative file hashes fail closed if the build source drifts.
"""
from pathlib import Path
import hashlib
import sys

PATCHES = [
    (
        "feeds/luci/modules/luci-base/root/usr/share/rpcd/ucode/luci",
        "0871940532aabe536f57ad94fee07a7f32a7cbc4df8d833626f5e04f81300ce3",
        "9652a36d6c5cd781f416f91e09847b9ce9179342bc7f7162ee39960c8033039d",
        "\tgetBuiltinEthernetPorts: {\n\t\tcall: function() {\n\t\t\tconst ubus = connect();\n\t\t\tconst sysboard = ubus.call('system', 'board');\n\t\t\tlet ports = [];\n\n\t\t\tif (\n\t\t\t\t(type(sysboard) !== 'object') ||\n\t\t\t\tmatch(sysboard.release.target, /^(armsr|bcm27xx|mvebu|rockchip|sifiveu|sunxi|x86)/)\n\t\t\t) {\n\t\t\t\tconst stat = ubus.call('network.device', 'status') || {};\n\t\t\t\tmap(keys(stat), (ifname) => {\n\t\t\t\t\tif (\n\t\t\t\t\t\tifname &&\n\t\t\t\t\t\tstat[ifname]?.devtype in ['ethernet', 'dsa'] && (\n\t\t\t\t\t\t\tlength(stat[ifname]['link-advertising']) ||\n\t\t\t\t\t\t\tmatch(ifname, /^eth\\d+$/)\n\t\t\t\t\t\t)\n\t\t\t\t\t)\n\t\t\t\t\t\tpush(ports, { role: 'unknown', device: ifname });\n\t\t\t\t});\n\t\t\t} else {\n\t\t\t\tconst fd = open('/etc/board.json', 'r');\n\t\t\t\tconst board = fd ? json(fd) : {};\n\t\t\t\tfor (let k in [ 'lan', 'wan' ]) {\n\t\t\t\t\tif (!board?.network?.[k])\n\t\t\t\t\t\tcontinue;\n\n\t\t\t\t\tif (type(board.network[k].ports) == 'array') {\n\t\t\t\t\t\tfor (let ifname in board.network[k].ports)\n\t\t\t\t\t\t\tpush(ports, { role: k, device: ifname });\n\t\t\t\t\t} else if (type(board.network[k].device) == 'string') {\n\t\t\t\t\t\tpush(ports, { role: k, device: board.network[k].device });\n\t\t\t\t\t}\n\t\t\t\t}\n\t\t\t}\n\n\t\t\treturn { result: ports };\n\t\t}\n\t},\n\n",
        "\tgetBuiltinEthernetPorts: {\n\t\tcall: function() {\n\t\t\tconst ubus = connect();\n\t\t\tif (!ubus) return { result: [] };\n\t\t\ttry {\n\t\t\tconst sysboard = ubus.call('system', 'board');\n\t\t\tlet ports = [];\n\n\t\t\tif (\n\t\t\t\t(type(sysboard) !== 'object') ||\n\t\t\t\tmatch(sysboard.release.target, /^(armsr|bcm27xx|mvebu|rockchip|sifiveu|sunxi|x86)/)\n\t\t\t) {\n\t\t\t\tconst stat = ubus.call('network.device', 'status') || {};\n\t\t\t\tmap(keys(stat), (ifname) => {\n\t\t\t\t\tif (\n\t\t\t\t\t\tifname &&\n\t\t\t\t\t\tstat[ifname]?.devtype in ['ethernet', 'dsa'] && (\n\t\t\t\t\t\t\tlength(stat[ifname]['link-advertising']) ||\n\t\t\t\t\t\t\tmatch(ifname, /^eth\\d+$/)\n\t\t\t\t\t\t)\n\t\t\t\t\t)\n\t\t\t\t\t\tpush(ports, { role: 'unknown', device: ifname });\n\t\t\t\t});\n\t\t\t} else {\n\t\t\t\tconst fd = open('/etc/board.json', 'r');\n\t\t\t\tconst board = fd ? json(fd) : {};\n\t\t\t\tfor (let k in [ 'lan', 'wan' ]) {\n\t\t\t\t\tif (!board?.network?.[k])\n\t\t\t\t\t\tcontinue;\n\n\t\t\t\t\tif (type(board.network[k].ports) == 'array') {\n\t\t\t\t\t\tfor (let ifname in board.network[k].ports)\n\t\t\t\t\t\t\tpush(ports, { role: k, device: ifname });\n\t\t\t\t\t} else if (type(board.network[k].device) == 'string') {\n\t\t\t\t\t\tpush(ports, { role: k, device: board.network[k].device });\n\t\t\t\t\t}\n\t\t\t\t}\n\t\t\t}\n\n\t\t\tubus.disconnect();\n\t\t\treturn { result: ports };\n\t\t\t} catch (e) {\n\t\t\t\tubus.disconnect();\n\t\t\t\tdie(e);\n\t\t\t}\n\t\t}\n\t},\n\n",
    ),
    (
        "feeds/luci/applications/luci-app-vantage/root/usr/share/rpcd/ucode/luci.vantage",
        "075f861a579bd1511852b210e788f44aafc5b78cfc5e55b4eb5194677b4c7a52",
        "ec389f723a2ce4935cf8652742a714f15b2967b8a76b6077966afe6fd6e8bde8",
        "\t\t\tlet reply = connect()?.call('network.wireless', 'status');",
        "\t\t\tconst bus = connect();\n\t\t\tlet reply;\n\t\t\tif (bus) {\n\t\t\t\ttry { reply = bus.call('network.wireless', 'status'); }\n\t\t\t\tcatch (e) { bus.disconnect(); die(e); }\n\t\t\t\tbus.disconnect();\n\t\t\t}",
    ),
]
def sha(data):
    return hashlib.sha256(data).hexdigest()
root = Path(sys.argv[1]).resolve()
written = []
for path, before, after, old, new in PATCHES:
    p = root / path
    raw = p.read_bytes()
    if sha(raw) == after:
        print(f"Already fixed: {path} {after}")
        continue
    if sha(raw) != before:
        raise SystemExit(f"Unrecognized pre-patch source {path}: {sha(raw)}")
    old, new = old.encode(), new.encode()
    assert raw.count(old) == 1, path
    updated = raw.replace(old, new, 1)
    assert sha(updated) == after, (path, sha(updated), after)
    written.append((p, updated, after))
# Validate both before mutating either.
for p, data, expected in written:
    p.write_bytes(data)
    assert sha(p.read_bytes()) == expected
    print(f"Verified fix: {p.relative_to(root)} {expected}")
