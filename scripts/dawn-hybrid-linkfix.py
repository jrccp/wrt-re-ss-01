#!/usr/bin/env python3
"""Complete R6 test-only BSSID mock and link the actual upstream test_storage target."""
from pathlib import Path
import argparse,difflib,hashlib,re,subprocess,tempfile,shutil
PIN="d5bdd2efee15cb427236806b79453343a2ac6e1a"
TEST_BLOB="f34cad8bce9cda918c80d990991ba8e39d29bbdb"
CMAKE_BLOB="87fc393656bc9863b0608c6a7cb7406417913f9c"
LIBUBOX="184418767364cacbab01525b533a8717d5e117e1"
UBUS="faa929a7e720815e972768ce1bb04c4e572a1332"
def once(s,a,b):
    assert s.count(a)==1,a
    return s.replace(a,b,1)
def blob(p):
    b=p.read_bytes()
    return hashlib.sha1(b"blob "+str(len(b)).encode()+b"\0"+b).hexdigest()
def head(p):
    return subprocess.check_output(["git","-C",str(p),"rev-parse","HEAD"],text=True).strip()
def revised(s):
    s=once(s,"#include <inttypes.h>","#include <inttypes.h>\n#include <limits.h>")
    s=once(s,"int get_expected_throughput_iwinfo(struct dawn_mac client_addr)",'''/* test_storage has no production dawn_iwinfo.c in its target.
 * Unknown BSSID/client is not evidence; only explicit test fixture can return RSSI. */
static struct dawn_mac hybrid_mock_client={{0}},hybrid_mock_bssid={{0}};
static int hybrid_mock_enabled,hybrid_mock_calls;
int get_rssi_iwinfo_bssid(struct dawn_mac client_addr, struct dawn_mac bssid_addr)
{
    hybrid_mock_calls++;
    return hybrid_mock_enabled && mac_is_equal_bb(client_addr,hybrid_mock_client) &&
        mac_is_equal_bb(bssid_addr,hybrid_mock_bssid) ? -75 : INT_MIN;
}

static int hybrid_mock_test(void)
{
    struct dawn_mac own={{0x02,0x11,0x22,0x33,0x44,0x51}};
    struct dawn_mac other={{0x02,0x11,0x22,0x33,0x44,0x52}};
    struct dawn_mac sta={{0x02,0x11,0x22,0x33,0x44,0x53}};
    struct dawn_mac wrong={{0x02,0x11,0x22,0x33,0x44,0x54}};
    hybrid_mock_client=sta;
    hybrid_mock_bssid=own;
    if(get_rssi_iwinfo_bssid(sta,own)!=INT_MIN)return -1;
    hybrid_mock_enabled=1;
    if(get_rssi_iwinfo_bssid(sta,own)!=-75 ||
       get_rssi_iwinfo_bssid(sta,other)!=INT_MIN ||
       get_rssi_iwinfo_bssid(wrong,own)!=INT_MIN)return -1;
    puts("PASS: mock only answers explicit station AND exact BSSID");
    /* Real SUT update_iw_info, with two AP records for the same terminal. */
    ap *a=dawn_malloc(sizeof(*a)),*b=dawn_malloc(sizeof(*b));
    client *ca=dawn_malloc(sizeof(*ca)),*cb=dawn_malloc(sizeof(*cb));
    if(!a||!b||!ca||!cb)return -1;
    memset(a,0,sizeof(*a));memset(b,0,sizeof(*b));
    memset(ca,0,sizeof(*ca));memset(cb,0,sizeof(*cb));
    a->bssid_addr=own;b->bssid_addr=other;a->freq=2412;b->freq=2437;
    insert_to_ap_array(a,time(0));insert_to_ap_array(b,time(0));
    ca->client_addr=sta;ca->bssid_addr=own;
    cb->client_addr=sta;cb->bssid_addr=other;
    dawn_mutex_lock(&client_array_mutex);
    insert_client_to_array(ca,time(0));insert_client_to_array(cb,time(0));
    dawn_mutex_unlock(&client_array_mutex);
    hybrid_mock_calls=0;
    update_iw_info(own);
    update_iw_info(other);
    if(hybrid_mock_calls!=2)return -1;
    dawn_mutex_lock(&probe_array_mutex);
    probe_entry *p=probe_array_get_entry(sta,own);
    probe_entry *q=probe_array_get_entry(sta,other);
    int valid=p && (int)p->signal==-75 && p->jrccp_rssi_source==3 &&
        p->jrccp_observed>0 && !q;
    dawn_mutex_unlock(&probe_array_mutex);
    if(!valid)return -1;
    puts("PASS: actual update_iw_info sets source=3 only on matching BSSID");
    hybrid_mock_enabled=0;
    update_iw_info(own);
    dawn_mutex_lock(&probe_array_mutex);
    p=probe_array_get_entry(sta,own);
    valid=p && p->jrccp_rssi_source==0 && p->jrccp_observed==0;
    dawn_mutex_unlock(&probe_array_mutex);
    if(!valid)return -1;
    puts("PASS: actual update_iw_info invalidates evidence after association disappears");
    return 0;
}

int get_expected_throughput_iwinfo(struct dawn_mac client_addr)''')
    s=once(s,'        else if (strcmp(*argv, "test_null_guards") == 0)', '''        else if (strcmp(*argv, "test_hybrid_association_mock") == 0)
        {
            args_required=1;
            if(hybrid_mock_test()!=0){
                printf("ERROR: hybrid association mock regression failed\\n");
                ret=-1;
            }
        }
        else if (strcmp(*argv, "test_null_guards") == 0)''')
    return s
def main():
    p=argparse.ArgumentParser();p.add_argument("feed",type=Path);p.add_argument("--source-dir",required=True,type=Path);p.add_argument("--libubox",required=True,type=Path);p.add_argument("--ubus",required=True,type=Path);a=p.parse_args()
    src=a.source_dir.resolve();pkg=a.feed/"net/dawn"
    assert head(src)==PIN and head(a.libubox)==LIBUBOX and head(a.ubus)==UBUS
    test=src/"src/test/test_storage.c";cmake=src/"src/CMakeLists.txt"
    assert blob(test)==TEST_BLOB and blob(cmake)==CMAKE_BLOB
    old=test.read_text();new=revised(old)
    patch="".join(difflib.unified_diff(old.splitlines(True),new.splitlines(True),fromfile="a/src/test/test_storage.c",tofile="b/src/test/test_storage.c")).encode()
    sources=re.search(r"SET\(SOURCES_TEST_STORAGE\s+(.*?)\)",cmake.read_text(),re.S).group(1).split()
    sources=[s for s in sources if s.endswith(".c")]
    assert sources==["test/test_storage.c","utils/utils.c","utils/mac_utils.c","utils/memory_utils.c","storage/datastorage.c","utils/ieee80211_utils.c"]
    real=re.search(r"SET\(SOURCES\s+(.*?)\)",cmake.read_text(),re.S).group(1).split()
    assert "utils/dawn_iwinfo.c" in real and "test/test_storage.c" not in real
    with tempfile.TemporaryDirectory() as td:
        root=Path(td)
        tree=root/"source";shutil.copytree(src/"src",tree/"src")
        include=root/"include";include.mkdir();(include/"libubox").symlink_to(a.libubox.resolve(),target_is_directory=True)
        previous=("998-jrccp-ubus-discovery.patch","999-jrccp-strict-roaming.patch","9999-jrccp-physical-owner.patch","99999-jrccp-qualified-pair.patch","999999-jrccp-hybrid-rssi.patch")
        for name in previous:
            subprocess.run(["patch","--batch","--fuzz=0","-p1"],cwd=tree,input=(pkg/"patches"/name).read_bytes(),check=True)
        exe=root/"test_storage";cmd=["cc","-Os","-Wall","-Werror","-std=gnu99","-Wmissing-declarations","-Wno-format-truncation","-DNDEBUG","-Iinclude","-I"+str(include),"-I"+str(a.ubus.resolve()),*sources,"-o",str(exe)]
        fail=subprocess.run(cmd,cwd=tree/"src",capture_output=True,text=True)
        assert fail.returncode!=0 and "undefined reference to" in fail.stderr and "get_rssi_iwinfo_bssid" in fail.stderr,fail.stderr
        print("EXPECTED baseline real link failure: undefined reference to get_rssi_iwinfo_bssid",flush=True)
        subprocess.run(["patch","--batch","--fuzz=0","-p1"],cwd=tree,input=patch,check=True)
        assert (tree/"src/test/test_storage.c").read_text()==new
        subprocess.run(cmd,cwd=tree/"src",check=True)
        nm=subprocess.check_output(["nm","--defined-only",str(exe)],text=True)
        assert len(re.findall(r"(?m)^[0-9a-f]+ T get_rssi_iwinfo_bssid$",nm))==1
        output=subprocess.check_output([str(exe),"test_hybrid_association_mock","test_null_guards"],text=True)
        print(output)
        for marker in ("PASS: mock only answers explicit station AND exact BSSID","PASS: actual update_iw_info sets source=3 only on matching BSSID","PASS: actual update_iw_info invalidates evidence after association disappears","PASS: update_iw_info returned safely for non-existent BSSID"):
            assert marker in output,marker
        assert "ERROR: hybrid association" not in output
        print("PASS: actual upstream test_storage link/no duplicate symbol and runtime regression")
    out=pkg/"patches/9999999-jrccp-hybrid-test-storage-link.patch";assert not out.exists();out.write_bytes(patch)
if __name__=="__main__":main()
