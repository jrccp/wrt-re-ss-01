#!/usr/bin/env python3
"""Generate hybrid R6 patch after unchanged pinned R5 stack; no router actions."""
import argparse,difflib,hashlib,subprocess,tempfile
from pathlib import Path
import importlib.util
spec=importlib.util.spec_from_file_location('r5',Path(__file__).with_name('dawn-qualified-pair.py'))
r5=importlib.util.module_from_spec(spec); spec.loader.exec_module(r5)

EXTRA={"src/utils/dawn_iwinfo.c":"110d923ee8addf35b3dd3f09f136c73c030c1a7a","src/include/dawn_iwinfo.h":"2fc6a60160e968c03794b1e5a2561753304aac26"}
r5.PINS.update(EXTRA)
once=r5.once
def convert(old):
    new=dict(old)
    h="src/include/jrccp-roam-policy.h";s=new[h]
    helper=r'''/* Hybrid raw RSSI: own weak AND alternative strong AND enough improvement.
 * Defaults correspond to <=-70, >=-67 and >=8 dB. Optional root-only exact
 * three-integer line; malformed or unsafe configuration suppresses steering. */
#define JRCCP_THRESHOLDS_PATH "/etc/jrccp/dawn-roam-thresholds"
struct jrccp_thresholds { int weak,strong,delta; };
static inline int jrccp_thresholds_ok(const struct jrccp_thresholds *t)
{
    return t->weak>=-85 && t->weak<=-65 && t->strong>=-75 &&
        t->strong<=-55 && t->strong>t->weak && t->delta>=5 && t->delta<=20;
}
static inline int jrccp_thresholds_parse(FILE *f, struct jrccp_thresholds *t)
{
    char line[80],canonical[80],w[4],s[4],d[3],extra;
    if(jrccp_read_line(f,line,sizeof(line))!=1 ||
       sscanf(line,"%3s %3s %2s %c",w,s,d,&extra)!=3) return 0;
    char *end;
    long weak=strtol(w,&end,10);if(*end)return 0;
    long strong=strtol(s,&end,10);if(*end)return 0;
    long delta=strtol(d,&end,10);if(*end)return 0;
    t->weak=(int)weak;t->strong=(int)strong;t->delta=(int)delta;
    if(!jrccp_thresholds_ok(t))return 0;
    snprintf(canonical,sizeof(canonical),"%d %d %d",t->weak,t->strong,t->delta);
    return !strcmp(line,canonical) && jrccp_read_line(f,line,sizeof(line))==0;
}
static inline int jrccp_thresholds_load(struct jrccp_thresholds *t)
{
    *t=(struct jrccp_thresholds){-70,-67,8};
    struct stat st; int fd=open(JRCCP_THRESHOLDS_PATH,O_RDONLY|O_NOFOLLOW|O_NONBLOCK);
    if(fd<0) return errno==ENOENT;
    if(fstat(fd,&st)||!S_ISREG(st.st_mode)||st.st_uid!=0||
       (st.st_mode&0777)!=0600||st.st_size>80){close(fd);return 0;}
    FILE *f=fdopen(fd,"r");if(!f){close(fd);return 0;}
    int ok=jrccp_thresholds_parse(f,t);fclose(f);return ok;
}
static inline int jrccp_signal_gate(int own,int peer,const struct jrccp_thresholds *t)
{
    return jrccp_thresholds_ok(t) && own>=-110 && own<0 && peer>=-110 && peer<0 &&
        own<=t->weak && peer>=t->strong && peer-own>=t->delta;
}
static inline int jrccp_thresholds_equal(const struct jrccp_thresholds *a,const struct jrccp_thresholds *b)
{
    return a->weak==b->weak && a->strong==b->strong && a->delta==b->delta;
}
'''
    s=once(s,"struct jrccp_seen { uint8_t peer_bssid[6]; time_t own_at,peer_at; unsigned count; };",helper+"struct jrccp_seen { uint8_t peer_bssid[6]; time_t own_at,peer_at; unsigned count; struct jrccp_thresholds thresholds; };")
    new[h]=s
    h="src/storage/datastorage.c";s=new[h]
    s=once(s,"const char *neighbor_report)\n{\n    return jrccp_rssi_fresh(candidate_signal", "const char *neighbor_report, const struct jrccp_thresholds *thresholds)\n{\n    return jrccp_rssi_fresh(candidate_signal")
    s=once(s,"candidate_signal >= -78 && candidate_signal >= own_signal + 8 &&","jrccp_signal_gate(own_signal,candidate_signal,thresholds) &&")
    s=once(s,"    struct jrccp_policy pair_policy;","    struct jrccp_policy pair_policy;\n    struct jrccp_thresholds thresholds;\n    if(!jrccp_thresholds_load(&thresholds)) return 0;\n    (void)own_score;")
    s=once(s,"own_probe->jrccp_rssi_source!=1 ||\n        own_probe->jrccp_observed<=0", "own_probe->jrccp_rssi_source!=3 ||\n        !jrccp_rssi_fresh(own_signal,own_probe->jrccp_observed,now)")
    s=once(s,"    int tgt_score = own_score + dawn_metric.kicking_threshold;","    int tgt_score = own_signal; /* already filtered by the independent raw RSSI AND policy */")
    s=once(s,"now, candidate_ap->neighbor_report))","now, candidate_ap->neighbor_report,&thresholds))")
    s=once(s,"int score_to_compare = eval_probe_metric(i, candidate_ap);","int score_to_compare = (int)i->signal; /* ranking by raw measured dBm only */")
    a=s.index("        // Give a few marks for candidate AP");b=s.index("        else if (score_to_compare == tgt_score) {",a)
    s=s[:a]+s[b:]
    s=once(s,"static int compare_station_count(ap* ap_entry_own,", "static int __attribute__((unused)) compare_station_count(ap* ap_entry_own,") if s.count("static int compare_station_count(ap* ap_entry_own,")==1 else s.replace("static int compare_station_count(ap* ap_entry_own,","static int __attribute__((unused)) compare_station_count(ap* ap_entry_own,")
    s=once(s,"own_score = eval_probe_metric(own_probe, kicking_ap);","own_score = (int)own_probe->signal;")
    s=once(s,"probe_entry *best_probe=(kick_nr_list && kick_nr_list->score>=own_score+dawn_metric.kicking_threshold) ?","probe_entry *best_probe=kick_nr_list ?")
    a="            int ready=jrccp_observe(&j->jrccp_seen,best_probe?best_probe->bssid_addr.u8:NULL,"
    s=once(s,a,'''            struct jrccp_thresholds thresholds;
            int policy_ok=jrccp_thresholds_load(&thresholds) && own_probe && best_probe &&
                jrccp_signal_gate((int)own_probe->signal,(int)best_probe->signal,&thresholds);
            if(!policy_ok || !jrccp_thresholds_equal(&j->jrccp_seen.thresholds,&thresholds))
                memset(&j->jrccp_seen,0,sizeof(j->jrccp_seen));
            if(!policy_ok) best_probe=NULL;
            int ready=jrccp_observe(&j->jrccp_seen,best_probe?best_probe->bssid_addr.u8:NULL,''')
    s=once(s,"            j->kick_count=j->jrccp_seen.count;","            if(policy_ok) j->jrccp_seen.thresholds=thresholds;\n            j->kick_count=j->jrccp_seen.count;")
    s=once(s,"kick_nr_list, own_score + dawn_metric.kicking_threshold, dawn_metric.duration","kick_nr_list, own_score + 1, dawn_metric.duration")
    s=once(s,"int rssi = get_rssi_iwinfo(j->client_addr);","int rssi = get_rssi_iwinfo_bssid(j->client_addr,this_ap->bssid_addr);")
    s=once(s,"            if (rssi != INT_MIN) {","""            if(rssi>=-110 && rssi<0) {""")
    s=once(s,'                    dawnlog_trace("Updated rssi: %d\\n", rssi);\n                }\n            }',
        """                    dawnlog_trace("Updated rssi: %d\\n", rssi);
                }
            } else {
                probe_entry *old=probe_array_get_entry(j->client_addr,this_ap->bssid_addr);
                if(old && old->jrccp_rssi_source==3){
                    old->jrccp_rssi_source=0;old->jrccp_observed=0;
                }
            }""")
    s=once(s,"probe_req_new->target_addr=connected_ap->bssid_addr;\n        probe_req_new->jrccp_rssi_source=1;","probe_req_new->target_addr=connected_ap->bssid_addr;\n        probe_req_new->jrccp_rssi_source=3; /* current BSSID association measurement */")
    # A local probe must not erase a fresh associated sample, and a remote observation cannot establish own evidence.
    # The existing replacement path updates signal/timestamp together; retaining old value across probe is not attempted.
    s=once(s,"                //     prune_kicking_nr_list(neighbor_report, score_to_compare - dawn_metric.kicking_threshold);","                // Raw RSSI candidate gate already applied; no legacy score margin.")
    new[h]=s
    h="src/utils/ubus.c";s=new[h]
    s=once(s,"if(probe_entry->jrccp_rssi_source==1 && probe_entry->jrccp_observed>0)","if((probe_entry->jrccp_rssi_source==1 || probe_entry->jrccp_rssi_source==3) && probe_entry->jrccp_observed>0)")
    # Expose effective policy via existing read-only RPC (legacy score field remains UI-compatible but unused for kicks).
    s=once(s,'    blobmsg_add_u32(&out,"kicking_config",dawn_metric.kicking);','''    blobmsg_add_u32(&out,"kicking_config",dawn_metric.kicking);
    struct jrccp_thresholds thresholds;
    int thresholds_valid=jrccp_thresholds_load(&thresholds);
    blobmsg_add_u8(&out,"thresholds_valid",thresholds_valid);
    if(thresholds_valid){
        char weak[16],strong[16];
        snprintf(weak,sizeof(weak),"%d",thresholds.weak);
        snprintf(strong,sizeof(strong),"%d",thresholds.strong);
        blobmsg_add_string(&out,"own_weak_dbm",weak);
        blobmsg_add_string(&out,"target_strong_dbm",strong);
        blobmsg_add_u32(&out,"minimum_delta_db",thresholds.delta);
    }''')
    new[h]=s
    h="src/include/datastorage.h";s=new[h]
    s=once(s,"1=local measurement, 2=explicit peer TCP observation","1=local probe, 2=explicit peer TCP observation, 3=local BSSID association")
    new[h]=s
    h="src/include/dawn_iwinfo.h";s=new[h]
    s=once(s,"int get_rssi_iwinfo(struct dawn_mac client_addr);","int get_rssi_iwinfo(struct dawn_mac client_addr);\nint get_rssi_iwinfo_bssid(struct dawn_mac client_addr, struct dawn_mac bssid_addr);")
    new[h]=s
    h="src/utils/dawn_iwinfo.c";s=new[h]
    s=once(s,"int get_rssi(const char *ifname, struct dawn_mac client_addr) {",'''int get_rssi_iwinfo_bssid(struct dawn_mac client_addr, struct dawn_mac bssid_addr)
{
    DIR *dirp=opendir(hostapd_dir_glob);
    if(!dirp)return INT_MIN;
    struct dirent *entry;
    int matches=0, rssi=INT_MIN;
    while((entry=readdir(dirp))!=NULL){
        if(entry->d_type!=DT_SOCK || !strcmp(entry->d_name,"global"))continue;
        uint8_t bssid[6]={0};
        get_bssid(entry->d_name,bssid);
        if(!mac_is_equal(bssid_addr.u8,bssid))continue;
        matches++;
        if(matches>1){rssi=INT_MIN;break;}
        rssi=get_rssi(entry->d_name,client_addr);
    }
    closedir(dirp);
    return matches==1?rssi:INT_MIN;
}

int get_rssi(const char *ifname, struct dawn_mac client_addr) {''')
    new[h]=s
    return new
def main():
    p=argparse.ArgumentParser();p.add_argument("feed",type=Path);p.add_argument("--source-dir",type=Path);p.add_argument("--header",type=Path,default=Path(__file__).with_name("jrccp-roam-policy.h"));a=p.parse_args()
    pkg=a.feed/"net/dawn"
    assert f"PKG_SOURCE_VERSION:={r5.PIN}" in (pkg/"Makefile").read_text()
    with tempfile.TemporaryDirectory() as td:
        root=Path(td)
        for f in r5.PINS:
            target=root/f;target.parent.mkdir(parents=True,exist_ok=True);target.write_bytes(r5.load(f,a.source_dir))
        for name in ("998-jrccp-ubus-discovery.patch","999-jrccp-strict-roaming.patch","9999-jrccp-physical-owner.patch","99999-jrccp-qualified-pair.patch"):
            subprocess.run(["patch","--batch","--fuzz=0","-p1"],cwd=root,input=(pkg/"patches"/name).read_bytes(),check=True)
        files=list(r5.PINS)+["src/include/jrccp-roam-policy.h"]
        old={f:(root/f).read_text() for f in files}
        new=convert(old)
        data="".join(line for f,s in new.items() if s!=old[f] for line in difflib.unified_diff(old[f].splitlines(True),s.splitlines(True),fromfile="a/"+f,tofile="b/"+f)).encode()
        subprocess.run(["patch","--batch","--fuzz=0","-p1"],cwd=root,input=data,check=True)
        assert all((root/f).read_text()==s for f,s in new.items())
        # Test the exact patched header, not a hand-written imitation.
        test=Path(__file__).with_name("test-dawn-hybrid.c")
        subprocess.run(["cc","-std=gnu99","-Wall","-Wextra","-Werror","-I",str(root/"src/include"),str(test),"-o",str(root/"test-hybrid")],check=True)
        subprocess.run([str(root/"test-hybrid")],check=True)
        # Ensure candidate, selection and WNM thresholds are raw RSSI; no hidden DAWN margin.
        s=new["src/storage/datastorage.c"];start=s.index("int better_ap_available(");end=s.index("void update_iw_info(",start)
        assert "dawn_metric.kicking_threshold" not in s[start:end] and "eval_probe_metric(" not in s[start:end]
        # Compile the exact production freshness and candidate gate wrapper as well.
        helper=s[s.index("static int jrccp_rssi_fresh("):start]
        fresh=root/"fresh.c"
        fresh.write_text('#include "jrccp-roam-policy.h"\n#include <assert.h>\n'+helper+"""
int main(void){
struct jrccp_thresholds t={-70,-67,8};
const char *nr="00112233445500000000510107";
assert(jrccp_rssi_fresh(-75,980,1000));
assert(!jrccp_rssi_fresh(-75,979,1000));
assert(!jrccp_rssi_fresh(-75,1001,1000));
assert(jrccp_candidate_fresh(-75,-67,980,970,1000,nr,&t));
assert(!jrccp_candidate_fresh(-75,-67,979,970,1000,nr,&t));
assert(!jrccp_candidate_fresh(-75,-67,980,969,1000,nr,&t));
assert(!jrccp_candidate_fresh(-75,-67,980,970,1000,NULL,&t));
assert(!jrccp_candidate_fresh(-80,-72,990,990,1000,nr,&t));
assert(!jrccp_candidate_fresh(-65,-55,990,990,1000,nr,&t));
assert(!jrccp_candidate_fresh(-72,-67,990,990,1000,nr,&t));
puts("actual source freshness wrapper: 10 PASS");return 0;}
""")
        subprocess.run(["cc","-std=gnu99","-Wall","-Wextra","-Werror","-I",str(root/"src/include"),str(fresh),"-o",str(root/"test-fresh")],check=True)
        subprocess.run([str(root/"test-fresh")],check=True)
        out=pkg/"patches/999999-jrccp-hybrid-rssi.patch";assert not out.exists();out.write_bytes(data)
    print("DAWN R6 exact pinned hybrid stack replay and real header test PASS")
if __name__=="__main__": main()
