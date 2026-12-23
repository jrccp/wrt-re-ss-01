#!/usr/bin/env python3
"""Generate strict DAWN r5 patch after exact r4 patch stack. No router changes."""
from pathlib import Path
import argparse, hashlib, difflib, subprocess, tempfile, urllib.request, os, shlex
PIN="d5bdd2efee15cb427236806b79453343a2ac6e1a"
PINS={
"src/storage/datastorage.c":"b580b46872c7c2ab4316b6c2a29a5706b622b774",
"src/include/msghandler.h":"c77f8be03ff095ca2ff6a998d20a613c4fcb0df8",
"src/utils/msghandler.c":"14bc64e5430ed68cf5c405ccdd63a98790bb7a81",
"src/utils/ubus.c":"c99b94faac53a8d651d91693755eaf123d72f54d",
"src/include/datastorage.h":"dabdeeab895b0241fb1fb1bc8c4e4299a6df9172",
"src/network/tcpsocket.c":"9aeb4abe2efd32fbac7cb78923a14113e4c76fcf",
"src/utils/dawn_uci.c":"353f65505cd59732632dc4a350812adebc5d810b"}
def once(s,a,b):
    assert s.count(a)==1,repr(a)
    return s.replace(a,b,1)
def load(path,source):
    raw=(source/path).read_bytes() if source else urllib.request.urlopen(f"https://raw.githubusercontent.com/berlin-open-wireless-lab/DAWN/{PIN}/{path}",timeout=60).read()
    assert hashlib.sha1(b"blob "+str(len(raw)).encode()+b"\0"+raw).hexdigest()==PINS[path],path
    return raw
def patch(new,header):
    h="src/include/datastorage.h";s=new[h]
    s=once(s,'#include "utils.h"','#include "utils.h"\n#include "jrccp-roam-policy.h"')
    s=once(s,"    time_t rssi_timestamp; // remove_old...entries","    time_t rssi_timestamp; // remove_old...entries\n    time_t jrccp_observed;\n    uint8_t jrccp_rssi_source; /* 1=local measurement, 2=explicit peer TCP observation */\n    char jrccp_rssi_profile[33];")
    s=once(s,"    uint32_t kick_count; // kick_clients()","    uint32_t kick_count; // kick_clients()\n    struct jrccp_seen jrccp_seen;")
    s=once(s,"    char owner_id[18];","    char owner_id[18];\n    char jrccp_profile[33];")
    new[h]=s
    h="src/include/msghandler.h";s=new[h]
    s=once(s,"int handle_network_msg(char* msg);","int handle_network_msg(char* msg);\nint handle_network_msg_peer(char *msg,const char *peer_ip);\nvoid jrccp_local_profile(const char *owner,const uint8_t *bssid,char out[33]);")
    new[h]=s
    h="src/utils/msghandler.c";s=new[h]
    s=once(s,"static int handle_uci_config(struct blob_attr* msg);","static int __attribute__((unused)) handle_uci_config(struct blob_attr* msg);")
    s=once(s,'if (strncmp(method, "probe", 5) == 0) {','if (!strcmp(method, "probe")) {')
    s=once(s,'else if (strncmp(method, "clients", 5) == 0) {','else if (!strcmp(method, "clients")) {')
    s=once(s,"    PROB_RSNI,","    PROB_RSNI,\n    PROB_JRCCP_OBSERVED,\n    PROB_JRCCP_PROFILE,")
    s=once(s,'        [PROB_RSNI] = {.name = "rsni", .type = BLOBMSG_TYPE_INT32},','        [PROB_RSNI] = {.name = "rsni", .type = BLOBMSG_TYPE_INT32},\n        [PROB_JRCCP_OBSERVED] = {.name = "jrccp_observed_at", .type = BLOBMSG_TYPE_STRING},\n        [PROB_JRCCP_PROFILE] = {.name = "jrccp_probe_profile", .type = BLOBMSG_TYPE_STRING},')
    s=once(s,"    CLIENT_TABLE_OWNER,","    CLIENT_TABLE_OWNER,\n    CLIENT_TABLE_PROFILE,")
    s=once(s,'        [CLIENT_TABLE_OWNER] = {.name = "jrccp_owner_id", .type = BLOBMSG_TYPE_STRING},','        [CLIENT_TABLE_OWNER] = {.name = "jrccp_owner_id", .type = BLOBMSG_TYPE_STRING},\n        [CLIENT_TABLE_PROFILE] = {.name = "jrccp_roam_profile", .type = BLOBMSG_TYPE_STRING},')
    s=once(s,"    if (hwaddr_aton(blobmsg_data(tb[PROB_BSSID_ADDR]), prob_req->bssid_addr.u8))","    if (!tb[PROB_BSSID_ADDR] || !tb[PROB_CLIENT_ADDR] || !tb[PROB_TARGET_ADDR] ||\n        hwaddr_aton(blobmsg_data(tb[PROB_BSSID_ADDR]), prob_req->bssid_addr.u8))")
    s=once(s,"    if (tb[PROB_SIGNAL]) {","    prob_req->jrccp_rssi_source = 0;\n    memset(prob_req->jrccp_rssi_profile,0,33);\n    if(tb[PROB_JRCCP_PROFILE]) {\n        const char *profile=blobmsg_get_string(tb[PROB_JRCCP_PROFILE]);\n        if(jrccp_profile_ok(profile))memcpy(prob_req->jrccp_rssi_profile,profile,33);\n    }\n    prob_req->jrccp_observed = tb[PROB_JRCCP_OBSERVED] ?\n        jrccp_origin_time(blobmsg_get_string(tb[PROB_JRCCP_OBSERVED]),time(0)) : 0;\n    if (tb[PROB_SIGNAL]) {")
    s=once(s,"int handle_network_msg(char* msg) {",'''static int parse_to_clients_from(struct blob_attr* msg,bool local,bool trusted);
int handle_network_msg_peer(char *msg,const char *peer_ip) {
    struct jrccp_policy policy;
    bool trusted = peer_ip && network_config.tcp_local &&
        (network_config.network_option==2 || network_config.network_option==3) &&
        jrccp_policy_load(&policy) && jrccp_peer_matches(&policy,peer_ip);''')
    s=once(s,"        probe_entry *entry = parse_to_probe_req(data_buf.head);","        probe_entry *entry = parse_to_probe_req(data_buf.head);\n        if (entry) entry->jrccp_rssi_source = trusted && entry->jrccp_observed && jrccp_profile_ok(entry->jrccp_rssi_profile) ? 2 : 0;")
    s=once(s,"        parse_to_clients(data_buf.head);","        parse_to_clients_from(data_buf.head,false,trusted);")
    for key in ["deauth","setprobe","addmac","macfile"]:
        old=f'    else if (strncmp(method, "{key}", 5) == 0) {{'
        s=once(s,old,f'    else if (trusted && !strcmp(method, "{key}")) {{')
    a='''    else if (strncmp(method, "uci", 2) == 0) { // TODO: Should this be 3 or is something special happening?
        dawnlog_debug("HANDLING UCI!\\n");
        handle_uci_config(data_buf.head);
    }'''
    s=once(s,a,'''    else if (!strcmp(method, "uci")) {
        /* Local policy/config is authoritative; never remotely overwrite saved settings. */
        dawnlog_info("Remote UCI sync ignored by strict roaming policy\\n");
    }''')
    s=once(s,"static uint8_t\ndump_rrm_data",'''int handle_network_msg(char *msg) {
    return handle_network_msg_peer(msg,NULL); /* UDP never supplies trusted steering proof */
}
static uint8_t
dump_rrm_data''')
    s=once(s,"static int parse_to_clients_from(struct blob_attr* msg, bool local) {",'''void jrccp_local_profile(const char *owner,const uint8_t *bssid,char out[33])
{
    struct jrccp_policy p;
    char mac[18];
    out[0]=0;
    if(!jrccp_policy_load(&p)||strcmp(owner,p.local_owner)) return;
    jrccp_mac_text(bssid,mac);
    for(unsigned i=0;i<p.count;i++)if(!strcmp(p.pairs[i].local_bssid,mac)){
        memcpy(out,p.pairs[i].profile,33);return;
    }
}
static int parse_to_clients_from(struct blob_attr* msg, bool local,bool trusted) {''')
    s=once(s,"    if (tb[CLIENT_TABLE] && tb[CLIENT_TABLE_BSSID] && tb[CLIENT_TABLE_FREQ]) {","    if (tb[CLIENT_TABLE] && tb[CLIENT_TABLE_BSSID] && tb[CLIENT_TABLE_FREQ] && tb[CLIENT_TABLE_SSID] &&\n        strlen(blobmsg_get_string(tb[CLIENT_TABLE_SSID]))<=SSID_MAX_LEN) {\n        struct dawn_mac checked_bssid;\n        if (hwaddr_aton(blobmsg_data(tb[CLIENT_TABLE_BSSID]),checked_bssid.u8)) return -1;")
    s=once(s,"            blobmsg_get_u8(tb[CLIENT_TABLE_HT]), blobmsg_get_u8(tb[CLIENT_TABLE_VHT]));","            tb[CLIENT_TABLE_HT]?blobmsg_get_u8(tb[CLIENT_TABLE_HT]):0,\n            tb[CLIENT_TABLE_VHT]?blobmsg_get_u8(tb[CLIENT_TABLE_VHT]):0);")
    s=once(s,"        ap *ap_entry = dawn_malloc(sizeof(struct ap_s));\n        hwaddr_aton(blobmsg_data(tb[CLIENT_TABLE_BSSID]), ap_entry->bssid_addr.u8);","        ap *ap_entry = dawn_malloc(sizeof(struct ap_s));\n        if (!ap_entry) return -1;\n        ap_entry->bssid_addr=checked_bssid;")
    s=once(s,"        insert_to_ap_array(ap_entry, time(0));",'''        memset(ap_entry->jrccp_profile,0,33);
        if(local) jrccp_local_profile(ap_entry->owner_id,ap_entry->bssid_addr.u8,ap_entry->jrccp_profile);
        else if(trusted && tb[CLIENT_TABLE_PROFILE]){
            const char *profile=blobmsg_get_string(tb[CLIENT_TABLE_PROFILE]);
            if(jrccp_profile_ok(profile))memcpy(ap_entry->jrccp_profile,profile,33);
        }
        insert_to_ap_array(ap_entry, time(0));''')
    s=once(s,"return parse_to_clients_from(msg, false);","return parse_to_clients_from(msg, false,false);")
    s=once(s,"return parse_to_clients_from(msg, true);","return parse_to_clients_from(msg, true,true);")
    new[h]=s
    h="src/utils/ubus.c";s=new[h]
    s=once(s,'        UBUS_METHOD_NOARG("reload_config", reload_config)','        UBUS_METHOD_NOARG("jrccp_roam_status", jrccp_roam_status),\n        UBUS_METHOD_NOARG("reload_config", reload_config)')
    s=once(s,"static const struct ubus_method dawn_methods[]","static int jrccp_roam_status(struct ubus_context *local_ctx,struct ubus_object *obj,\n                           struct ubus_request_data *req,const char *method,struct blob_attr *msg)\n{\n    (void)obj;(void)method;(void)msg;\n    struct blob_buf out={0};\n    struct jrccp_policy p;\n    char owner[18];\n    jrccp_get_owner_id(owner);\n    int valid=jrccp_policy_load(&p) && !strcmp(owner,p.local_owner);\n    blob_buf_init(&out,0);\n    blobmsg_add_u8(&out,\"policy_valid\",valid);\n    blobmsg_add_u32(&out,\"kicking_config\",dawn_metric.kicking);\n    blobmsg_add_u32(&out,\"tcp_local\",network_config.tcp_local);\n    blobmsg_add_u32(&out,\"network_option\",network_config.network_option);\n    blobmsg_add_string(&out,\"local_owner\",owner);\n    if(valid)blobmsg_add_string(&out,\"expected_peer_owner\",p.peer_owner);\n    void *aps=blobmsg_open_array(&out,\"aps\");\n    dawn_mutex_lock(&ap_array_mutex);\n    for(ap *m=ap_set;m;m=m->next_ap){\n        void *item=blobmsg_open_table(&out,NULL);\n        char bssid[18];jrccp_mac_text(m->bssid_addr.u8,bssid);\n        blobmsg_add_string(&out,\"bssid\",bssid);\n        blobmsg_add_string(&out,\"ssid\",(const char *)m->ssid);\n        blobmsg_add_string(&out,\"owner\",m->owner_id);\n        blobmsg_add_u8(&out,\"owner_local\",m->owner_local);\n        blobmsg_add_u8(&out,\"owner_ambiguous\",m->owner_ambiguous);\n        blobmsg_add_u8(&out,\"compatible_profile_present\",jrccp_profile_ok(m->jrccp_profile));\n        time_t now=time(0);\n        blobmsg_add_u8(&out,\"ap_recent\",m->time>0 && m->time<=now && difftime(now,m->time)<=30);\n        blobmsg_close_table(&out,item);\n    }\n    dawn_mutex_unlock(&ap_array_mutex);\n    blobmsg_close_array(&out,aps);\n    int rc=ubus_send_reply(local_ctx,req,out.head);\n    blob_buf_free(&out);\n    return rc;\n}\n\nstatic const struct ubus_method dawn_methods[]")
    s=once(s,"        probe_entry* probe_req_updated = insert_to_probe_array(probe_req_new, true, false, time(0));","        probe_req_new->jrccp_rssi_source=1;\n        memset(probe_req_new->jrccp_rssi_profile,0,33);\n        probe_req_new->jrccp_observed=time(0);\n        probe_entry* probe_req_updated = insert_to_probe_array(probe_req_new, true, false, time(0));")
    s=once(s,'    blobmsg_add_string(&b, "jrccp_owner_id", owner_id);','    blobmsg_add_string(&b, "jrccp_owner_id", owner_id);\n    char profile[33];\n    jrccp_local_profile(owner_id,entry->bssid_addr.u8,profile);\n    blobmsg_add_string(&b, "jrccp_roam_profile",profile);')
    s=once(s,'        blobmsg_add_u32(&b, "signal", probe_entry->signal);','        blobmsg_add_u32(&b, "signal", probe_entry->signal);\n        if(probe_entry->jrccp_rssi_source==1 && probe_entry->jrccp_observed>0){\n            char observed[24];\n            snprintf(observed,sizeof(observed),"%lld",(long long)probe_entry->jrccp_observed);\n            char owner[18],profile[33];\n            jrccp_get_owner_id(owner);\n            jrccp_local_profile(owner,probe_entry->bssid_addr.u8,profile);\n            blobmsg_add_string(&b,"jrccp_observed_at",observed);\n            blobmsg_add_string(&b,"jrccp_probe_profile",profile);\n        }')
    # A WNM request must name the single qualified best candidate, never an empty list.
    a='    while(neighbors_added < dawn_metric.disassoc_nr_length && neighbor_list != NULL && neighbor_list->score >= threshold) {'
    s=once(s,a,'    while(neighbors_added < 1 && dawn_metric.disassoc_nr_length>0 && neighbor_list != NULL && neighbor_list->score >= threshold) {')
    a='''    blobmsg_close_array(&b, nbs);
    int timeout = 1;
    ubus_invoke(ctx, id, "bss_transition_request", b.head, NULL, NULL, timeout * 1000);

    blob_buf_free(&b);
    dawn_unregmem(&b);

    return 0;
}'''
    b='''    blobmsg_close_array(&b, nbs);
    int timeout = 1;
    int rc = neighbors_added==1 ? ubus_invoke(ctx, id, "bss_transition_request", b.head, NULL, NULL, timeout * 1000) : -1;

    blob_buf_free(&b);
    dawn_unregmem(&b);

    return rc;
}'''
    s=once(s,a,b)
    new[h]=s
    h="src/network/tcpsocket.c";s=new[h]
    s=once(s,"            if (network_config.use_symm_enc) {","            char peer_ip[INET6_ADDRSTRLEN]={0};\n            addr_to_str(&cl->sin,peer_ip,sizeof(peer_ip),NULL);\n            if (network_config.use_symm_enc) {")
    s=once(s,"                handle_network_msg(dec);","                handle_network_msg_peer(dec,peer_ip);")
    s=once(s,"                handle_network_msg(cl->str + HEADER_SIZE);","                handle_network_msg_peer(cl->str + HEADER_SIZE,peer_ip);")
    new[h]=s
    h="src/utils/dawn_uci.c";s=new[h]
    for k in ["eval_auth_req","eval_assoc_req","eval_probe_req"]:
        s=once(s,f"        DAWN_SET_CONFIG_INT(ret, global_s, {k});",f"        ret.{k}=0; /* strict roaming: never deny connection setup */")
    new[h]=s
    h="src/storage/datastorage.c";s=new[h]
    s=once(s,"    int own_signal = (int)own_probe->signal;","    int own_signal = (int)own_probe->signal;\n    struct jrccp_policy pair_policy;\n    if (!network_config.tcp_local || (network_config.network_option!=2 && network_config.network_option!=3) ||\n        !jrccp_policy_load(&pair_policy) || own_probe->jrccp_rssi_source!=1 ||\n        own_probe->jrccp_observed<=0) return 0;")
    a="        if (!jrccp_candidate_fresh(own_signal, (int)i->signal,"
    s=once(s,a,'''        if (i->jrccp_rssi_source!=2 || i->jrccp_observed<=0 ||\n            !jrccp_profile_ok(i->jrccp_rssi_profile) || strcmp(i->jrccp_rssi_profile,candidate_ap->jrccp_profile) ||
            difftime(now,i->jrccp_observed)>20 || difftime(i->jrccp_observed,now)>2 ||
            !jrccp_paired(&pair_policy,kicking_ap->owner_id,candidate_ap->owner_id,
                          kicking_ap->bssid_addr.u8,candidate_ap->bssid_addr.u8,
                          kicking_ap->jrccp_profile,candidate_ap->jrccp_profile) ||
            !jrccp_nr_matches(candidate_ap->neighbor_report,candidate_ap->bssid_addr.u8)) {
            i=i->next_probe;
            continue;
        }
'''+a)
    s=once(s,"    int kicked_clients = 0;","    int kicked_clients = 0;\n    if (!kicking_ap) {\n        dawn_mutex_unlock(&ap_array_mutex);\n        dawn_mutex_unlock(&probe_array_mutex);\n        dawn_mutex_unlock(&client_array_mutex);\n        return 0;\n    }")
    s=once(s,"        int own_score = 0;","        int own_score = 0;\n        probe_entry *own_probe=NULL;")
    s=once(s,"            probe_entry* own_probe = probe_array_get_entry(j->client_addr, kicking_ap->bssid_addr);","            own_probe = probe_array_get_entry(j->client_addr, kicking_ap->bssid_addr);")
    a='''            j->kick_count++;
            if (j->kick_count < dawn_metric.min_number_to_kick) {'''
    b='''            unsigned required=dawn_metric.min_number_to_kick>3?(unsigned)dawn_metric.min_number_to_kick:3;
            probe_entry *best_probe=(kick_nr_list && kick_nr_list->score>=own_score+dawn_metric.kicking_threshold) ?
                probe_array_get_entry(j->client_addr,kick_nr_list->nr_ap->bssid_addr):NULL;
            int ready=jrccp_observe(&j->jrccp_seen,best_probe?best_probe->bssid_addr.u8:NULL,
                                    own_probe?own_probe->jrccp_observed:0,best_probe?best_probe->jrccp_observed:0,required);
            j->kick_count=j->jrccp_seen.count;
            if (!ready) {'''
    s=once(s,a,b)
    s=once(s,"                            int sync_kick = wnm_disassoc_imminent","                            memset(&j->jrccp_seen,0,sizeof(j->jrccp_seen));\n                            j->kick_count=0;\n                            int sync_kick = wnm_disassoc_imminent")
    s=once(s,"            j->kick_count = 0;","            j->kick_count = 0;\n            memset(&j->jrccp_seen,0,sizeof(j->jrccp_seen));")
    s=once(s,"        probe_req_new->signal = rssi;","        probe_req_new->signal = rssi;\n        probe_req_new->target_addr=connected_ap->bssid_addr;\n        probe_req_new->jrccp_rssi_source=1;\n        memset(probe_req_new->jrccp_rssi_profile,0,33);\n        probe_req_new->jrccp_observed=time(0);")
    s=once(s,"            (*node_ref)->rssi_timestamp = expiry;","            (*node_ref)->rssi_timestamp = expiry;\n            (*node_ref)->jrccp_rssi_source=entry->jrccp_rssi_source;\n            (*node_ref)->jrccp_observed=entry->jrccp_observed;\n            memcpy((*node_ref)->jrccp_rssi_profile,entry->jrccp_rssi_profile,33);")
    s=once(s,"        entry->rssi_timestamp = expiry;\n        entry->rcpi_timestamp = expiry;","        entry->rssi_timestamp = expiry;\n        entry->rcpi_timestamp = expiry;\n        if(is_beacon){entry->jrccp_rssi_source=0;entry->jrccp_observed=0;memset(entry->jrccp_rssi_profile,0,33);}")
    s=once(s,"        entry->kick_count = old_entry->kick_count;  // TODO: Not sure we need to keep this...","        entry->kick_count = old_entry->kick_count;\n        entry->jrccp_seen=old_entry->jrccp_seen;")
    s=s.replace("        entry->kick_count = 0;","        entry->kick_count = 0;\n        memset(&entry->jrccp_seen,0,sizeof(entry->jrccp_seen));")
    assert s.count("memset(&entry->jrccp_seen")==2
    new[h]=s
    new["src/include/jrccp-roam-policy.h"]=header
    return new
def main():
    p=argparse.ArgumentParser();p.add_argument("feed",type=Path);p.add_argument("--source-dir",type=Path);p.add_argument("--header",type=Path,default=Path(__file__).with_name("jrccp-roam-policy.h"));a=p.parse_args()
    pkg=a.feed/"net/dawn"
    assert f"PKG_SOURCE_VERSION:={PIN}" in (pkg/"Makefile").read_text()
    with tempfile.TemporaryDirectory() as td:
        root=Path(td)
        for f in PINS:
            target=root/f;target.parent.mkdir(parents=True,exist_ok=True);target.write_bytes(load(f,a.source_dir))
        for name in ("998-jrccp-ubus-discovery.patch","999-jrccp-strict-roaming.patch","9999-jrccp-physical-owner.patch"):
            subprocess.run(["patch","--batch","--fuzz=0","-p1"],cwd=root,input=(pkg/"patches"/name).read_bytes(),check=True)
        test=Path(__file__).with_name("test-dawn-qualified-pair.c")
        subprocess.run(shlex.split(os.environ.get("HOSTCC","cc"))+["-std=gnu99","-Wall","-Wextra","-Werror","-Wmissing-declarations","-I",str(a.header.parent),str(test),"-o",str(root/"test-roam")],check=True)
        subprocess.run([str(root/"test-roam")],check=True)
        old={f:(root/f).read_text() for f in PINS}
        new=patch(dict(old),a.header.read_text())
        diffs=[]
        for f,s in new.items():
            orig=old.get(f,"")
            if s!=orig:diffs.extend(difflib.unified_diff(orig.splitlines(True),s.splitlines(True),fromfile="a/"+f if f in old else "/dev/null",tofile="b/"+f))
        data="".join(diffs).encode()
        subprocess.run(["patch","--batch","--fuzz=0","-p1"],cwd=root,input=data,check=True)
        assert all((root/f).read_text()==s for f,s in new.items())
        out=pkg/"patches/99999-jrccp-qualified-pair.patch"
        assert not out.exists();out.write_bytes(data)
    print("DAWN R5 exact pinned stack replay PASS; non-authenticated peer IP + explicitly approved pair/profile + refreshed observations")
if __name__=="__main__": main()
