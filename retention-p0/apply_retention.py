#!/usr/bin/env python3
"""Exact sixth-round generic patch candidate; abort on any source drift.
Use --rootfs on extracted image fixture; --build-tree expects post-Wood prepared tree.
Not a flash tool. New safe-service positive restoration gate is deliberately still pending.
"""
from pathlib import Path
import argparse,hashlib,shutil,os,stat,tempfile
P=argparse.ArgumentParser()
P.add_argument('target',type=Path)
P.add_argument('--build-tree',action='store_true')
A=P.parse_args(); ROOT=A.target.resolve(); H=Path(__file__).resolve().parent
BASE=ROOT/'package/base-files/files' if A.build_tree else ROOT
OVER=ROOT/'files' if A.build_tree else ROOT
CHECK={
 'etc/init.d/boot':'7d072ac0367d91f49ce8592e974ed11ddd38d52ba9d43c068ca54c539a83fb83',
 'lib/preinit/80_mount_root':'49dd41d36e10a3d6d0c2d7598ba84c13f20a72236aeb2999b65866e5994cebe6',
 'sbin/sysupgrade':'89ae066aeaebe56f8b8b2059f6e11b7eb0fef5f2f028a11e1eee6fd42e8a1bd8',
 'etc/init.d/custom_task':'e2955548f13ed9443e8ffd6e899f1b54c59839cfdbb7debc6df760e71541b939',
 'etc/sysupgrade.conf':'c89d65a568e92c3919fdde7202ef2bfcaa74c30389b293ea7e1289181d11d4db',
 'etc/uci-defaults/992_set-wifi-uci.sh':'5a24f4b81dedffbc654a2121c9c15a6558601d42aeda7894fcffdb8b69d675ab',
 'etc/uci-defaults/994_disable_plugin_services.sh':'6af7eec9194a5af2640f7707aebff002c0cd3c041cc8fc7f45998b709b17c82a',
}
old={}
for key,h in CHECK.items():
 f=BASE/key
 if not f.is_file() or f.is_symlink():raise SystemExit("P0 patch aborted: not a regular source file "+str(f))
 b=f.read_bytes()
 if hashlib.sha256(b).hexdigest()!=h:raise SystemExit('P0 patch aborted: exact input drift at '+str(f))
 old[key]=b.decode()
def once(s,old,new):
 if s.count(old)!=1:raise SystemExit('P0 context drift: '+old[:70])
 return s.replace(old,new,1)
p='lib/preinit/80_mount_root';s=old[p]
s=once(s,'\tmount_root start "$(compose_rootfs_mount_options)"\n\tboot_run_hook preinit_mount_root','''\tmount_root start "$(compose_rootfs_mount_options)"
\t# Observe actual restore archive before extraction; do not infer from LAN/default SSIDs.
\t. /usr/libexec/jrccp-retention.sh
\tlocal jrccp_class archive_ok=1
\tboot_run_hook preinit_mount_root
\t# A platform preinit hook can stage the actual archive; observe only after it ran.
\tjrccp_class="$(jrccp_preinit_class "")"
\tif [ "$jrccp_class" = archive ]; then
\t\tif [ -f /sysupgrade.tgz ] && [ -f /tmp/sysupgrade.tar ]; then archive_ok=0; fi
\t\tif [ -e /sysupgrade.tgz ] || [ -L /sysupgrade.tgz ]; then [ -f /sysupgrade.tgz ] && [ ! -L /sysupgrade.tgz ] || archive_ok=0; fi
\t\tif [ -e /tmp/sysupgrade.tar ] || [ -L /tmp/sysupgrade.tar ]; then [ -f /tmp/sysupgrade.tar ] && [ ! -L /tmp/sysupgrade.tar ] || archive_ok=0; fi
\tfi
\tif [ "$archive_ok" != 1 ]; then
\t\techo "jrccp retention: unsafe/partial archive; not extracted; local recovery required"
\t\ttouch /tmp/jrccp-restore-hold
\t\tjrccp_preinit_note "" archive || :
\t\treturn
\tfi''')
start=s.index('\t[ -f /sysupgrade.tgz -o -f /tmp/sysupgrade.tar ] && {')
end=s.index('\n}',start)
s=s[:start]+'''\tif [ "$jrccp_class" = archive ]; then
\t\tlocal source format account_dir rc
\t\tif [ -f /sysupgrade.tgz ]; then source=/sysupgrade.tgz; format=gzip
\t\telse source=/tmp/sysupgrade.tar; format=plain; fi
\t\taccount_dir="$(mktemp -d /tmp/jrccp-accounts.XXXXXX)" || {
\t\t\ttouch /tmp/jrccp-restore-hold; jrccp_preinit_note "" archive || :; return
\t\t}
\t\tcp -p /etc/passwd /etc/group /etc/shadow /etc/profile "$account_dir/" || {
\t\t\ttouch /tmp/jrccp-restore-hold; jrccp_preinit_note "" archive || :; return
\t\t}
\t\tjrccp_apply_archive_restore "" "$source" "$format"
\t\trc=$?
\t\tif [ "$rc" = 10 ]; then
\t\t\t# Same verified source left behind by platform: never overwrite later user changes.
\t\t\tjrccp_class=unknown
\t\telif [ "$rc" != 0 ] ||
\t\t     ! missing_lines "$account_dir/passwd" /etc/passwd >> /etc/passwd ||
\t\t     ! missing_lines "$account_dir/group" /etc/group >> /etc/group ||
\t\t     ! missing_lines "$account_dir/shadow" /etc/shadow >> /etc/shadow ||
\t\t     ! jrccp_stage_uci_check "" ||
\t\t     ! jrccp_mark_restore_verified ""; then
\t\t\techo "jrccp retention: migration/readback failed; source/recovery copy and stage retained; defaults or positive restore held"
\t\t\ttouch /tmp/jrccp-restore-hold
\t\t\tjrccp_preinit_note "" archive || :
\t\t\treturn
\t\tfi
\t\t# Only our account scratch copies are redundant after successful verified restore.
\t\trm -f -- "$account_dir/passwd" "$account_dir/group" "$account_dir/shadow" "$account_dir/profile" || :
\t\trmdir "$account_dir" || :
\t\tsync
\tfi
\t# Source and unique durable recovery archive are never cleaned here.
\tjrccp_preinit_note "" "$jrccp_class" || echo "jrccp retention: classification write failed; defaults blocked"
'''+s[end:]
new={p:s}
p='etc/init.d/boot';s=old[p]
a=s.index('uci_apply_defaults() {'); b=s.index('\nmigrate_luci_theme()',a)
s=s[:a]+'''uci_apply_defaults() {
\t. /lib/functions/system.sh
\tcd /etc/uci-defaults || return 1
\tapplied=""
\tlocal failed=0 action
\tif ! jrccp_restore_healthy ""; then
\t\tjrccp_hold_sensitive_off "" || :
\t\techo "jrccp retention: unverified restore; defaults and positive service restoration held"
\t\treturn 1
\tfi
\tfor file in *; do
\t\t[ -e "$file" ] || [ -L "$file" ] || continue
\t\tif ! jrccp_safe_default_name "$file"; then
\t\t\tjrccp_quarantine_default "" "$file" || failed=1
\t\t\tcontinue
\t\tfi
\t\tif [ "$JRCCP_BOOT_MODE" = retained ] && [ "$file" != 10_disable_services ] &&
\t\t   ! jrccp_default_provenance "" "$file"; then
\t\t\tjrccp_quarantine_default "" "$file" || failed=1
\t\t\tcontinue
\t\tfi
\t\taction="$(jrccp_default_action "$file")"
\t\tcase "$action" in
\t\t\tparse|skip) applied="$applied $file";;
\t\t\trun) if jrccp_default_done "" "$file"; then
\t\t\t\t  applied="$applied $file"
\t\t\t\telif ( . "./$(basename "$file")" ) && jrccp_record_default "" "$file"; then
\t\t\t\t  applied="$applied $file"
\t\t\t\telse failed=1; fi;;
\t\t\t*) failed=1;;
\t\tesac
\tdone
\t# Legacy disabled list is data and is still present until the end of this loop.
\t# Reapply negative-only plan after package hooks; sensitive positive intent remains off pending actual guard.
\tif [ "$JRCCP_BOOT_MODE" = retained ]; then
\t\tjrccp_apply_negative_plan "" "$(cat /tmp/sysinfo/board_name)" || failed=1
\tfi
\tuci commit || failed=1
\tsync || failed=1
\tjrccp_post_defaults_verify "" || failed=1
\tif [ "$failed" = 0 ]; then
\t\t# Remove only applied new-image defaults after every migration step succeeds.
\t\t[ -z "$applied" ] || rm -f $applied || failed=1
\tfi
\tif [ "$failed" = 0 ]; then
\t\tfor file in $applied; do jrccp_forget_default_progress "" "$file" || failed=1; done
\tfi
\tif [ "$failed" = 0 ]; then
\t\tjrccp_boot_finish "" || { echo "jrccp retention: completion marker failed"; return 1; }
\t\tjrccp_cleanup_current_stage "" || { jrccp_boot_incomplete "" || :; echo "jrccp retention: verified scratch cleanup pending; rollback archive retained"; return 1; }
\telse
\t\techo "jrccp retention: first boot incomplete; no fresh defaults on retry"
\t\tjrccp_hold_sensitive_off "" || :
\t\treturn 1
\tfi
}
''' + s[b:]
s=once(s,'\t# update wifi config before additional ieee80211 hotplug events','''\t. /usr/libexec/jrccp-retention.sh
\tJRCCP_BOOT_MODE=retained
\tjrccp_boot_prepare "" || JRCCP_BOOT_MODE=retained
\tjrccp_restore_healthy "" || JRCCP_BOOT_MODE=retained

\t# update wifi config before additional ieee80211 hotplug events''')
s=once(s,'\t[ -f /etc/board.json ] && /sbin/wifi config','''\t# Retained config is not a new radio discovery; preserve configured radio/BSS sections.
\t# Unknown/partial retained settings are held for explicit migration instead of regeneration.
\t[ "$JRCCP_BOOT_MODE" = fresh ] && [ -f /etc/board.json ] && /sbin/wifi config''')
s=once(s,'\tuci_apply_defaults\n\tmigrate_luci_theme','\tuci_apply_defaults || { jrccp_hold_sensitive_off "" || :; return 1; }\n\t[ "$JRCCP_BOOT_MODE" = fresh ] && migrate_luci_theme')
new[p]=s
p='etc/init.d/custom_task';s=old[p]
s=once(s,'boot() {\n','''boot() {
    # Seed schedules on a proven fresh appliance only; never rewrite user cron after upgrade/reboot.
    . /usr/libexec/jrccp-retention.sh
    jrccp_fresh_ok "" || return 0
''')
new[p]=s
p='sbin/sysupgrade';s=old[p]
s=once(s,'\t\t-c) SAVE_OVERLAY=1 SAVE_OVERLAY_PATH=/etc;;\n\t\t-o) SAVE_OVERLAY=1 SAVE_OVERLAY_PATH=/;;','''\t\t-c|-o) echo "P0: use explicit stock config archive; broad old overlay restore is forbidden" >&2; exit 1;;''')
s=once(s,'include /lib/upgrade\n','''include /lib/upgrade
. /usr/libexec/jrccp-retention.sh

jrccp_filter_current_backup() {
    local clean path
    clean="$(mktemp /tmp/jrccp-conffiles.XXXXXX)" || return 1
    if jrccp_filter_backup_list < "$CONFFILES" > "$clean"; then
        # Require file/symlink entries; recursive directory imports could bypass filtering.
        while IFS= read -r path; do
            [ ! -d "$path" ] || [ -L "$path" ] || { rm -f "$clean"; return 1; }
        done < "$clean"
        mv -f "$clean" "$CONFFILES" && return 0
    fi
    rm -f "$clean"
    return 1
}
''')
s=once(s,'\task_bool 0 "Edit config file list" && vi "$CONFFILES"\n','''\task_bool 0 "Edit config file list" && vi "$CONFFILES"
\t# Do not let a stale marker, rc.d/init.d or old binaries shadow the new image.
\tjrccp_filter_current_backup || return 1
''')
s=once(s,'\tlocal disabled\n\tlocal err','\tlocal disabled intent binding\n\tlocal err')
s=once(s,'\t\tif [ $ret -eq 0 ]; then\n\t\t\tfor service in /etc/init.d/*; do','''\t\tif [ $ret -eq 0 ]; then
\t\t\tintent="$(jrccp_capture_manifest "" "$(cat /tmp/sysinfo/board_name)")" || ret=1
\t\t\tif [ $ret -eq 0 ]; then
\t\t\t\ttar_print_member "/etc/jrccp-retention/service-intent.v1" "$intent" "$(date -r /etc/rc.d "+%s")" || ret=1
\t\t\tfi
\t\t\tif [ $ret -eq 0 ]; then
\t\t\t\tbinding="$(jrccp_capture_device_binding "" "$(cat /tmp/sysinfo/board_name)")" || ret=1
\t\t\tfi
\t\t\tif [ $ret -eq 0 ]; then
\t\t\t\ttar_print_member "/etc/jrccp-retention/device-binding.v1" "$binding" "$(date -r /etc/rc.d "+%s")" || ret=1
\t\t\tfi
\t\tfi
\t\tif [ $ret -eq 0 ]; then
\t\t\tfor service in /etc/init.d/*; do''')
s=once(s,'\tif [ "$err" -ne 0 ]; then','''\tif [ "$err" -eq 0 ] && [ -n "$conf_tar" ]; then
\t\tjrccp_validate_archive "$conf_tar" gzip && jrccp_archive_binding_ok "" "$conf_tar" || err=1
\tfi
\tif [ "$err" -ne 0 ]; then''')
s=once(s,'\tget_image "$CONF_IMAGE" "cat" > "$CONF_TAR"\n\texport SAVE_CONFIG=1','''\tget_image "$CONF_IMAGE" "cat" > "$CONF_TAR"
\tjrccp_validate_archive "$CONF_TAR" gzip && jrccp_archive_binding_ok "" "$CONF_TAR" || { echo "Unsafe/partial or wrong-device private archive; no upgrade"; exit 1; }
\texport SAVE_CONFIG=1''')
s=once(s,'if [ -n "$CONF_RESTORE" ]; then\n\tif [ "$CONF_RESTORE" != "-" ] && [ ! -f "$CONF_RESTORE" ]; then','''if [ -n "$CONF_RESTORE" ]; then
\tjrccp_restore_healthy "" || { echo "Unverified prior migration; preserve rollback and use reviewed recovery"; exit 1; }
\t[ "$CONF_RESTORE" != "-" ] || { echo "Use a named backup for validated AP restore"; exit 1; }
\tjrccp_validate_archive "$CONF_RESTORE" gzip && jrccp_archive_binding_ok "" "$CONF_RESTORE" || { echo "Unsafe/partial or wrong-device archive; no restore"; exit 1; }
\tif [ "$CONF_RESTORE" != "-" ] && [ ! -f "$CONF_RESTORE" ]; then''')
s=once(s,'type platform_check_image >/dev/null 2>/dev/null || {','''# Never overwrite the only old recovery copy in a subsequent flash. Private configs
# must be exported and actual same-device runtime verified before retiring it.
jrccp_restore_healthy "" || { echo "Unverified prior migration; no upgrade"; exit 1; }
case "$(jrccp_restore_state "")" in
    absent|exported\\ *) ;;
    *) echo "Verified external rollback and runtime acceptance required before another upgrade"; exit 1;;
esac
type platform_check_image >/dev/null 2>/dev/null || {''')
s=once(s,'if [ $CONF_BACKUP_LIST -eq 1 ]; then\n\trun_hooks "$CONFFILES" $sysupgrade_init_conffiles','''if [ $CONF_BACKUP_LIST -eq 1 ]; then
\trun_hooks "$CONFFILES" $sysupgrade_init_conffiles
\tjrccp_filter_current_backup || exit 1''')
new[p]=s
# Second independent safety layer if these factory scripts are invoked other than via boot dispatcher.
for p in ('etc/uci-defaults/992_set-wifi-uci.sh','etc/uci-defaults/994_disable_plugin_services.sh'):
 s=old[p]
 start=s.index('WOOD_DEFAULT_LAN=');end=s.index('wood_fresh_install || exit 0',start)
 s=s[:start]+'''. /usr/libexec/jrccp-retention.sh
wood_fresh_install() {
    jrccp_fresh_ok ""
}
'''+s[end:]
 new[p]=s
# Build-time default only, never edit a user's existing on-device sysupgrade.conf.
new['etc/sysupgrade.conf']='''## This file contains files and directories that should be preserved during an upgrade.
## Firmware-owned additions are in /lib/upgrade/keep.d/98-jrccp-retention.
# /etc/example.conf
# /etc/openvpn/
'''
for k,t in new.items():
 f=BASE/k
 # The squashfs-extracted old hooks legitimately have 0444/0555 mode. Replace within
 # the writable isolated staging directory, preserving old final mode and exact data.
 # No broad chmod and no changes to the observed/original image.
 mode=stat.S_IMODE(f.stat().st_mode)
 fd,tmp=tempfile.mkstemp(prefix="."+f.name+".jrccp-",dir=f.parent)
 try:
  with os.fdopen(fd,"wb") as out:
   out.write(t.encode("utf-8"));out.flush();os.fsync(out.fileno())
  os.chmod(tmp,mode);os.replace(tmp,f)
 finally:
  if os.path.exists(tmp):os.unlink(tmp)
 assert stat.S_IMODE(f.stat().st_mode)==mode
 print('PATCH',k,hashlib.sha256(f.read_bytes()).hexdigest(),oct(mode))
helper=OVER/'usr/libexec/jrccp-retention.sh'
helper.parent.mkdir(parents=True,exist_ok=True);shutil.copyfile(H/'jrccp-retention.sh',helper);helper.chmod(0o755)
keep=OVER/'lib/upgrade/keep.d/98-jrccp-retention';keep.parent.mkdir(parents=True,exist_ok=True)
keep.write_text('''# Data-only additions to stock keep.d. No scripts, no rc.d or old binaries.
/etc/sysupgrade.conf
/etc/wood-setup.done
/etc/AdGuardHome.yaml
/etc/easytier
/etc/lucky/
/etc/config/jrccp_smb_guard
/etc/jrccp/dawn-roam-pairs
/etc/nftables.d/93-jrccp-smb-guard.nft
''')
print('NEW',helper.relative_to(ROOT),hashlib.sha256(helper.read_bytes()).hexdigest())
print('NEW',keep.relative_to(ROOT),hashlib.sha256(keep.read_bytes()).hexdigest())
print('CANDIDATE ONLY: stage-2 exact image boot/backup/restore and per-service positive guard NOT yet verified.')
