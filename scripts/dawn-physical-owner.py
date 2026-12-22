#!/usr/bin/env python3
"""Stack physical-node protection after pinned strict and UBUS discovery patches."""
from pathlib import Path
import argparse, hashlib, difflib, subprocess, tempfile, urllib.request, os, shlex
PIN="d5bdd2efee15cb427236806b79453343a2ac6e1a"
PINS={"src/storage/datastorage.c":"b580b46872c7c2ab4316b6c2a29a5706b622b774","src/include/msghandler.h":"c77f8be03ff095ca2ff6a998d20a613c4fcb0df8","src/utils/msghandler.c":"14bc64e5430ed68cf5c405ccdd63a98790bb7a81","src/utils/ubus.c":"c99b94faac53a8d651d91693755eaf123d72f54d","src/include/datastorage.h":"dabdeeab895b0241fb1fb1bc8c4e4299a6df9172"}
HELPER="static int jrccp_owner_valid(const char *s)\n{\n    if (!s || strlen(s) != 17)\n        return 0;\n    int any = 0;\n    for (int i=0; i<17; i++) {\n        unsigned char c=s[i];\n        if (i % 3 == 2) { if (c != ':') return 0; continue; }\n        if (!((c >= '0' && c <= '9') || (c >= 'a' && c <= 'f'))) return 0;\n        if (c != '0') any=1;\n    }\n    /* unicast only, reject zero */\n    int low = s[1] <= '9' ? s[1]-'0' : s[1]-'a'+10;\n    return any && !(low & 1);\n}\nstatic int jrccp_other_node(int own_local, int own_ambiguous, const char *own,\n                            int candidate_local, int candidate_ambiguous, const char *candidate)\n{\n    return own_local && !own_ambiguous && !candidate_local && !candidate_ambiguous &&\n           jrccp_owner_valid(own) && jrccp_owner_valid(candidate) && strcmp(own,candidate);\n}\n"
TEST="#include <assert.h>\n#include <string.h>\nstatic int jrccp_owner_valid(const char *s)\n{\n    if (!s || strlen(s) != 17)\n        return 0;\n    int any = 0;\n    for (int i=0; i<17; i++) {\n        unsigned char c=s[i];\n        if (i % 3 == 2) { if (c != ':') return 0; continue; }\n        if (!((c >= '0' && c <= '9') || (c >= 'a' && c <= 'f'))) return 0;\n        if (c != '0') any=1;\n    }\n    /* unicast only, reject zero */\n    int low = s[1] <= '9' ? s[1]-'0' : s[1]-'a'+10;\n    return any && !(low & 1);\n}\nstatic int jrccp_other_node(int own_local, int own_ambiguous, const char *own,\n                            int candidate_local, int candidate_ambiguous, const char *candidate)\n{\n    return own_local && !own_ambiguous && !candidate_local && !candidate_ambiguous &&\n           jrccp_owner_valid(own) && jrccp_owner_valid(candidate) && strcmp(own,candidate);\n}\n\nint main(void) {\n const char *a=\"02:00:00:00:00:01\",*b=\"02:00:00:00:00:02\";\n assert(!jrccp_other_node(1,0,a,1,0,a)); /* both local radios */\n assert(!jrccp_other_node(1,0,a,1,0,b)); /* local provenance always wins */\n assert(jrccp_other_node(1,0,a,0,0,b));\n assert(jrccp_other_node(1,0,b,0,0,a));\n assert(!jrccp_other_node(1,0,a,0,0,a)); /* duplicate ID */\n assert(!jrccp_other_node(0,0,a,0,0,b)); /* own unknown/nonlocal */\n assert(!jrccp_other_node(1,1,a,0,0,b));\n assert(!jrccp_other_node(1,0,a,0,1,b));\n assert(!jrccp_other_node(1,0,\"\",0,0,b));\n assert(!jrccp_other_node(1,0,a,0,0,NULL));\n assert(!jrccp_owner_valid(\"00:00:00:00:00:00\"));\n assert(!jrccp_owner_valid(\"01:00:00:00:00:00\"));\n assert(!jrccp_owner_valid(\"ff:ff:ff:ff:ff:ff\"));\n assert(!jrccp_owner_valid(\"02:00:00:00:00:0G\"));\n return 0;\n}\n"
p=argparse.ArgumentParser(); p.add_argument("feed",type=Path)
args=p.parse_args(); pkg=args.feed/"net/dawn"
assert f"PKG_SOURCE_VERSION:={PIN}" in (pkg/"Makefile").read_text()
def once(s,old,new):
    assert s.count(old)==1,repr(old)
    return s.replace(old,new,1)
def load(path):
    raw=urllib.request.urlopen(f"https://raw.githubusercontent.com/berlin-open-wireless-lab/DAWN/{PIN}/{path}",timeout=60).read()
    assert hashlib.sha1(b"blob "+str(len(raw)).encode()+b"\0"+raw).hexdigest()==PINS[path]
    return raw
with tempfile.TemporaryDirectory() as t:
    root=Path(t)
    for path in PINS:
        x=root/path;x.parent.mkdir(parents=True,exist_ok=True);x.write_bytes(load(path))
    for patch in ("998-jrccp-ubus-discovery.patch","999-jrccp-strict-roaming.patch"):
        subprocess.run(["patch","--batch","--fuzz=0","-p1"],cwd=root,input=(pkg/"patches"/patch).read_bytes(),check=True)
    original={path:(root/path).read_text() for path in PINS}
    new=dict(original)
    h="src/include/datastorage.h"
    new[h]=once(new[h],"    char hostname[HOST_NAME_MAX]; // (1)","    char hostname[HOST_NAME_MAX]; // (1)\n    char owner_id[18];\n    uint8_t owner_local;\n    uint8_t owner_ambiguous;")
    h="src/include/msghandler.h"
    new[h]=once(new[h],"int parse_to_clients(struct blob_attr* msg);","int parse_to_clients(struct blob_attr* msg);\nint parse_to_clients_local(struct blob_attr* msg);\nvoid jrccp_get_owner_id(char owner[18]);")
    h="src/utils/msghandler.c"
    s=new[h]
    s=once(s,"#include <libubus.h>","#include <libubus.h>\n#include <stdio.h>")
    s=once(s,"    CLIENT_TABLE_HOSTNAME,","    CLIENT_TABLE_HOSTNAME,\n    CLIENT_TABLE_OWNER,")
    s=once(s,'        [CLIENT_TABLE_HOSTNAME] = {.name = "hostname", .type = BLOBMSG_TYPE_STRING},','        [CLIENT_TABLE_HOSTNAME] = {.name = "hostname", .type = BLOBMSG_TYPE_STRING},\n        [CLIENT_TABLE_OWNER] = {.name = "jrccp_owner_id", .type = BLOBMSG_TYPE_STRING},')
    s=once(s,"int parse_to_clients(struct blob_attr* msg) {",'''/* Owner ID is physical LAN MAC; fail closed if absent. Never accept local provenance from a peer. */
void jrccp_get_owner_id(char owner[18])
{
    owner[0] = '\\0';
    FILE *f = fopen("/sys/class/net/br-lan/address", "r");
    if (!f)
        return;
    char tmp[32] = {0};
    if (fgets(tmp, sizeof(tmp), f) && strlen(tmp) == 18 && tmp[17] == '\\n') {
        memcpy(owner, tmp, 17);
        owner[17] = '\\0';
    }
    fclose(f);
}

static int parse_to_clients_from(struct blob_attr* msg, bool local) {''')
    s=once(s,"        insert_to_ap_array(ap_entry, time(0));",'''        ap_entry->owner_local = local;
        ap_entry->owner_ambiguous = false;
        ap_entry->owner_id[0] = '\\0';
        if (local) {
            jrccp_get_owner_id(ap_entry->owner_id);
        } else if (tb[CLIENT_TABLE_OWNER]) {
            const char *wire = blobmsg_get_string(tb[CLIENT_TABLE_OWNER]);
            if (strlen(wire) == 17)
                memcpy(ap_entry->owner_id, wire, 18);
        }
        insert_to_ap_array(ap_entry, time(0));''')
    marker="\nenum {\n    UCI_CONFIG_VERSION,"
    s=once(s,marker,'''
int parse_to_clients(struct blob_attr* msg)
{
    return parse_to_clients_from(msg, false); /* remote payload cannot assert local */
}

int parse_to_clients_local(struct blob_attr* msg)
{
    return parse_to_clients_from(msg, true);
}
'''+marker)
    new[h]=s
    h="src/utils/ubus.c"
    s=new[h]
    s=once(s,'    blobmsg_add_string(&b, "hostname", entry->hostname);','    blobmsg_add_string(&b, "hostname", entry->hostname);\n    char owner_id[18];\n    jrccp_get_owner_id(owner_id);\n    blobmsg_add_string(&b, "jrccp_owner_id", owner_id);')
    s=once(s,"    parse_to_clients(b.head);","    parse_to_clients_local(b.head);")
    # Event callbacks do not shortcut real-BSS discovery or allow-list checks.
    s=once(s,"    subscribe(ctx_local, sub);\n}","    (void)ctx_local;\n    uloop_timeout_set(&hostapd_timer, 1);\n}")
    new[h]=s
    h="src/storage/datastorage.c"
    s=new[h]
    m="static int jrccp_rssi_fresh("
    assert s.count(m)==1
    s=s.replace(m,HELPER+"\n"+m,1)
    m="        if (!jrccp_candidate_fresh(own_signal, (int)i->signal,"
    s=once(s,m,'''        if (!jrccp_other_node(kicking_ap->owner_local, kicking_ap->owner_ambiguous,
                              kicking_ap->owner_id, candidate_ap->owner_local,
                              candidate_ap->owner_ambiguous, candidate_ap->owner_id)) {
            i = i->next_probe;
            continue;
        }
'''+m)
    m="    ap* old_entry = ap_array_update_entry(entry);"
    s=once(s,m,'''    ap *previous = ap_array_get_ap(entry->bssid_addr);
    if (previous) {
        bool conflict = previous->owner_ambiguous ||
            (jrccp_owner_valid(previous->owner_id) && jrccp_owner_valid(entry->owner_id) &&
             strcmp(previous->owner_id, entry->owner_id));
        if (previous->owner_local && !entry->owner_local) {
            /* Network cannot replace a known local BSS. Conflicting ID is unsafe. */
            previous->owner_ambiguous = conflict;
            dawn_free(entry);
            dawn_mutex_unlock(&ap_array_mutex);
            return previous;
        }
        entry->owner_ambiguous = conflict;
    }
'''+m)
    new[h]=s
    (root/"test.c").write_text(TEST)
    subprocess.run(shlex.split(os.environ.get("HOSTCC","cc"))+["-std=c99","-Wall","-Wextra","-Werror",str(root/"test.c"),"-o",str(root/"test")],check=True)
    subprocess.run([str(root/"test")],check=True)
    patch="".join("".join(difflib.unified_diff(original[path].splitlines(True),new[path].splitlines(True),fromfile="a/"+path,tofile="b/"+path)) for path in PINS)
    subprocess.run(["patch","--batch","--fuzz=0","-p1"],cwd=root,input=patch.encode(),check=True)
    assert all((root/path).read_text()==new[path] for path in PINS)
    dest=pkg/"patches/9999-jrccp-physical-owner.patch"
    assert not dest.exists();dest.write_text(patch)
print("DAWN mandatory local vs remote physical owner and 14 identity assertions PASS; pinned patch stack exact replay")
