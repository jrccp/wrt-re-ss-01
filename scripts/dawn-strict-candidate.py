#!/usr/bin/env python3
"""Apply pinned DAWN safe-roaming policy in OpenWrt/ImmortalWrt build tree.
Usage: python3 scripts/dawn-strict-candidate.py feeds/packages [--source /path/datastorage.c]
No router changes. Fails closed on upstream drift. Runs C predicate self-test using HOSTCC/cc.
"""
from pathlib import Path
import argparse, difflib, hashlib, os, re, shlex, subprocess, tempfile, urllib.request

UPSTREAM = "d5bdd2efee15cb427236806b79453343a2ac6e1a"
SOURCE_BLOB = "b580b46872c7c2ab4316b6c2a29a5706b622b774"
CONFIG_BLOB = "1154d2b144c4eed6ea22e46bcdd23b27df410f52"
HELPER = """/* jrccp safety invariant: fresh AP-observed RSSI from the same client.
 * Beacon-only RCPI cannot establish AP-side reception; absence is not weakness. */
static int jrccp_rssi_fresh(int signal, time_t observed, time_t now)
{
    return signal >= -110 && signal < 0 && observed > 0 &&
           observed <= now && difftime(now, observed) <= 20;
}

static int jrccp_candidate_fresh(int own_signal, int candidate_signal,
                                 time_t observed, time_t ap_seen, time_t now,
                                 const char *neighbor_report)
{
    return jrccp_rssi_fresh(candidate_signal, observed, now) &&
           ap_seen > 0 && ap_seen <= now && difftime(now, ap_seen) <= 30 &&
           candidate_signal >= -78 && candidate_signal >= own_signal + 8 &&
           neighbor_report != NULL && strlen(neighbor_report) >= 26;
}

"""
def blob_sha(data):
    return hashlib.sha1(b"blob " + str(len(data)).encode() + b"\0" + data).hexdigest()

def once(text, old, new):
    assert text.count(old) == 1, "Unexpected source context: " + repr(old)
    return text.replace(old, new, 1)

def self_test():
    test = """
#include <assert.h>
#include <stddef.h>
#include <string.h>
#include <time.h>
""" + HELPER + """
int main(void) {
    const char *nr="00112233445500000000510107";
    assert(jrccp_rssi_fresh(-88, 990, 1000));
    assert(!jrccp_rssi_fresh(0, 990, 1000));
    assert(!jrccp_rssi_fresh(-88, 979, 1000));
    assert(!jrccp_rssi_fresh(-88, 1001, 1000));
    assert(!jrccp_rssi_fresh(-88, 0, 1000));
    assert(jrccp_candidate_fresh(-88,-70,990,990,1000,nr));
    assert(jrccp_candidate_fresh(-86,-78,980,970,1000,nr));
    assert(!jrccp_candidate_fresh(-88,0,990,990,1000,nr));
    assert(!jrccp_candidate_fresh(-88,-79,990,990,1000,nr));
    assert(!jrccp_candidate_fresh(-75,-70,990,990,1000,nr));
    assert(!jrccp_candidate_fresh(-70,-75,990,990,1000,nr));
    assert(!jrccp_candidate_fresh(-88,-70,979,990,1000,nr));
    assert(!jrccp_candidate_fresh(-88,-70,990,969,1000,nr));
    assert(!jrccp_candidate_fresh(-88,-70,1001,990,1000,nr));
    assert(!jrccp_candidate_fresh(-88,-70,990,1001,1000,nr));
    assert(!jrccp_candidate_fresh(-88,-70,990,990,1000,""));
    assert(!jrccp_candidate_fresh(-88,-70,990,990,1000,NULL));
    return 0;
}
"""
    with tempfile.TemporaryDirectory() as t:
        p=Path(t)
        (p/"test.c").write_text(test)
        subprocess.run(shlex.split(os.environ.get("HOSTCC","cc")) + ["-std=c99","-Wall","-Wextra","-Werror",str(p/"test.c"),"-o",str(p/"test")],check=True)
        subprocess.run([str(p/"test")],check=True)
    print("DAWN strict candidate C predicate: 17 assertions PASS")

def source_patch(original):
    signature = "int better_ap_available(ap *kicking_ap, probe_entry *own_probe, int own_score, struct kicking_nr **neighbor_report) {"
    revised=once(original, signature, HELPER+signature)
    revised=once(revised, "    int tgt_score = own_score + dawn_metric.kicking_threshold;", """    time_t now = time(0);
    int own_signal = (int)own_probe->signal;
    if (!jrccp_rssi_fresh(own_signal, own_probe->rssi_timestamp, now))
        return 0;

    int tgt_score = own_score + dawn_metric.kicking_threshold;""")
    revised=once(revised, "        ap_count++;", """        if (!jrccp_candidate_fresh(own_signal, (int)i->signal,
                                    i->rssi_timestamp, candidate_ap->time,
                                    now, candidate_ap->neighbor_report)) {
            i = i->next_probe;
            continue;
        }

        ap_count++;""")
    revised=once(revised, "            entry->rssi_timestamp = expiry;", "            (*node_ref)->rssi_timestamp = expiry;")
    revised=once(revised, "            entry->rcpi_timestamp = expiry;", "            (*node_ref)->rcpi_timestamp = expiry;")
    start="            if ((kick_type == 0) && own_probe && (dawn_metric.kicking & 2) == 2) {"
    assert revised.count(start)==1
    begin=revised.index(start)
    end=revised.index("\n        }\n\n        // better ap available",begin)
    old=revised[begin:end]
    assert "Low absolute RSSI" in old and "kick_type = 2;" in old
    revised=revised[:begin] + "            /* jrccp: absolute-RSSI fallback disabled: no observed alternative, no steering. */" + revised[end:]
    assert "kick_type = 2;" not in revised
    assert revised.count("jrccp_candidate_fresh(")==2
    return revised

def default_config(original):
    # Only package factory defaults; sysupgrade may retain existing /etc/config/dawn.
    # Safety behavior is enforced in C even if older saved kicking=3 reappears.
    revised=once(original, "option kicking '3'", "option kicking '1'")
    revised=once(revised, "option kicking_threshold '20'", "option kicking_threshold '8'")
    revised=once(revised, "option network_option '2'", "option network_option '2'\n\toption tcp_local '1'")
    # Keep 3 sequential samples and existing traffic guard, 10s polling.
    for key,value in {"initial_score":"100","ht_support":"0","vht_support":"0","no_ht_support":"0","no_vht_support":"0","rssi":"0","low_rssi":"0","chan_util":"0","max_chan_util":"0","rssi_weight":"1","rssi_center":"-70"}.items():
        revised,n=re.subn(rf"(?m)^(\s*option {re.escape(key)} )'[^']+'$",rf"\g<1>'{value}'",revised)
        assert n==2,(key,n)
    for key in ["eval_probe_req","eval_auth_req","eval_assoc_req"]:
        assert f"option {key} '0'" in revised
    return revised

def main():
    parser=argparse.ArgumentParser()
    parser.add_argument("feed",type=Path)
    parser.add_argument("--source",type=Path)
    args=parser.parse_args()
    pkg=args.feed/"net/dawn"
    makefile=(pkg/"Makefile").read_text()
    assert f"PKG_SOURCE_VERSION:={UPSTREAM}" in makefile
    cfg=pkg/"files/dawn.config"
    data=cfg.read_bytes()
    assert blob_sha(data)==CONFIG_BLOB, "Unrecognized DAWN config blob"
    if args.source:
        raw=args.source.read_bytes()
    else:
        with urllib.request.urlopen(f"https://raw.githubusercontent.com/berlin-open-wireless-lab/DAWN/{UPSTREAM}/src/storage/datastorage.c",timeout=60) as response:
            raw=response.read()
    assert blob_sha(raw)==SOURCE_BLOB, "Unrecognized DAWN source blob"
    original=raw.decode()
    revised=source_patch(original)
    newcfg=default_config(data.decode())
    patch="".join(difflib.unified_diff(original.splitlines(True),revised.splitlines(True),fromfile="a/src/storage/datastorage.c",tofile="b/src/storage/datastorage.c"))
    assert patch
    self_test()
    with tempfile.TemporaryDirectory() as t:
        root=Path(t)
        path=root/"src/storage/datastorage.c"
        path.parent.mkdir(parents=True)
        path.write_bytes(raw)
        subprocess.run(["patch","--batch","--fuzz=0","-p1"],cwd=root,input=patch.encode(),check=True)
        assert path.read_text()==revised
    patch_path=pkg/"patches/999-jrccp-strict-roaming.patch"
    assert not patch_path.exists(), "Unexpected pre-existing patch"
    patch_path.parent.mkdir(exist_ok=True)
    patch_path.write_text(patch)
    cfg.write_text(newcfg)
    print("DAWN strict patch verified against pinned blob and exact patch replay; factory defaults set")
if __name__=="__main__":
    main()
