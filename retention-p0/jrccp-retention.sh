#!/bin/sh
# RE-SS-01 generic retained-config gate. No private settings. Root="" in image.
# Non-empty root argument is only supplied by isolated regression harness.
jrccp_services_v1='network firewall dnsmasq odhcpd dropbear rpcd uhttpd cron sysntpd ttyd autoreboot radius relayd qca-ppe-qos gpio_switch etherwake nss-wifi wpad packet_steering ustpd zram ubihealthd dawn umdns samba4 wsdd2 p910nd usbipd usbip-control-watchdog cupsd lucky omcproxy collectd luci_statistics dae daed honk nikki pbr miniupnpd vlmcsd appfilter oaf xl2tpd iperf3 avahi-daemon dbus usbmuxd'
jrccp_services="$jrccp_services_v1 fstab custom_task ucitrack led log sysctl usbip-control-gateway"
jrccp_sensitive='samba4 wsdd2 p910nd usbipd usbip-control-watchdog cupsd lucky omcproxy collectd luci_statistics dae daed honk nikki pbr miniupnpd vlmcsd appfilter oaf xl2tpd iperf3 avahi-daemon dbus usbmuxd usbip-control-gateway'

jrccp_preinit_class() {
    local r="$1" found
    if [ -e "$r/sysupgrade.tgz" ] || [ -L "$r/sysupgrade.tgz" ] ||
       [ -e "$r/tmp/sysupgrade.tar" ] || [ -L "$r/tmp/sysupgrade.tar" ]; then
        printf '%s\n' archive
    elif [ -d "$r/overlay/upper" ] &&
         [ ! -e "$r/etc/jrccp-retention/boot-state.v1" ] &&
         [ ! -L "$r/etc/jrccp-retention/boot-state.v1" ]; then
        if [ -d "$r/overlay/upper/etc" ]; then
            found="$(find "$r/overlay/upper/etc" \( -type f -o -type l \) -print 2>/dev/null)" || { printf '%s\n' unknown; return; }
        else
            found=
        fi
        if [ -z "$found" ]; then printf '%s\n' clean; else printf '%s\n' unknown; fi
    else
        printf '%s\n' unknown
    fi
}

jrccp_atomic() (
    local target="$1" value="$2" tmp
    umask 077
    mkdir -p "${target%/*}" || return 1
    tmp="$(mktemp "${target}.XXXXXX")" || return 1
    if printf '%s\n' "$value" >"$tmp" && mv -f "$tmp" "$target"; then
        return 0
    fi
    rm -f "$tmp"
    return 1
)

jrccp_preinit_note() {
    local r="$1" kind="$2"
    case "$kind" in clean|archive|unknown) ;; *) kind=unknown;; esac
    # This runs after extracting the archive; an imported marker cannot override the observation.
    rm -f "$r/tmp/jrccp-preinit-class.v1" || return 1
    jrccp_atomic "$r/tmp/jrccp-preinit-class.v1" "$kind"
}

jrccp_boot_prepare() {
    local r="$1" kind state
    kind=unknown
    if [ -f "$r/tmp/jrccp-preinit-class.v1" ] && [ ! -L "$r/tmp/jrccp-preinit-class.v1" ]; then kind="$(cat "$r/tmp/jrccp-preinit-class.v1" 2>/dev/null)" || kind=unknown; fi
    state=missing
    if [ -L "$r/etc/jrccp-retention/boot-state.v1" ]; then state=invalid; elif [ -f "$r/etc/jrccp-retention/boot-state.v1" ]; then state="$(cat "$r/etc/jrccp-retention/boot-state.v1" 2>/dev/null)" || state=invalid; fi
    JRCCP_BOOT_MODE=retained
    # A legacy generated archive script is positive *restore* evidence even if LAN equals factory default.
    if [ -e "$r/etc/uci-defaults/10_disable_services" ] || [ -L "$r/etc/uci-defaults/10_disable_services" ] ||
       [ "$kind" = archive ]; then
        JRCCP_BOOT_MODE=retained
    elif [ "$state" = completed ]; then
        JRCCP_BOOT_MODE=normal
    elif [ "$kind" = clean ] && [ "$state" = missing ] &&
         [ ! -L "$r/etc/jrccp-retention/boot-state.v1" ]; then
        JRCCP_BOOT_MODE=fresh
    fi
    jrccp_restore_healthy "$r" || JRCCP_BOOT_MODE=retained
    if jrccp_restore_needs_cleanup "$r"; then JRCCP_BOOT_MODE=retained; fi
    if [ "$JRCCP_BOOT_MODE" != normal ]; then
        jrccp_atomic "$r/etc/jrccp-retention/boot-state.v1" "begun-$JRCCP_BOOT_MODE" || JRCCP_BOOT_MODE=retained
    fi
    # Work must fail closed if we cannot record the boot disposition.
    rm -f "$r/tmp/jrccp-boot-mode.v1" || { JRCCP_BOOT_MODE=retained; return 1; }
    jrccp_atomic "$r/tmp/jrccp-boot-mode.v1" "$JRCCP_BOOT_MODE" || { JRCCP_BOOT_MODE=retained; return 1; }
}

jrccp_boot_finish() {
    local r="$1"; shift
    [ "${JRCCP_BOOT_MODE:-retained}" != normal ] || return 0
    # Remaining defaults mean their operation did not complete; next boot remains retained.
    [ "$#" -eq 0 ] || return 1
    jrccp_atomic "$r/etc/jrccp-retention/boot-state.v1" completed
}
jrccp_boot_incomplete() { jrccp_atomic "$1/etc/jrccp-retention/boot-state.v1" begun-retained; }

jrccp_fresh_ok() {
    [ -f "$1/tmp/jrccp-boot-mode.v1" ] && [ ! -L "$1/tmp/jrccp-boot-mode.v1" ] &&
    [ "$(cat "$1/tmp/jrccp-boot-mode.v1" 2>/dev/null)" = fresh ]
}

jrccp_factory_only() {
    case "$1" in
      991_custom_settings|992_set-wifi-uci.sh|994_disable_plugin_services.sh|99-usbip-control-no-boot|      99-default-settings-chinese|99-default-settings|90-nss-wifi-flowtable|99_firewall_nikki|      90-luci-app-fullconenat-sonic|15_odhcpd|21-wireless-radio-slots|\
      30_luci-theme-vantage|90-honk-autostart|90-luci-app-daede-init|90-pbr|99_init_nikki|99_migrate_nikki|995-jrccp-ap-repositories)
        return 0 ;;
    esac
    return 1
}
jrccp_default_action() {
    # legacy script is parsed as data, never executed here; normal/fresh never needs it either.
    [ "$1" != 10_disable_services ] || { printf '%s\n' parse; return; }
    if jrccp_factory_only "$1" && [ "${JRCCP_BOOT_MODE:-retained}" != fresh ]; then
        printf '%s\n' skip
    else
        printf '%s\n' run
    fi
}

jrccp_safe_default_name() {
    case "$1" in
      [A-Za-z0-9]*) case "$1" in *[!A-Za-z0-9._-]*) return 1;; esac;;
      *) return 1 ;;
    esac
}
jrccp_default_provenance() {
    local r="$1" name="$2" live rom
    jrccp_safe_default_name "$name" || return 1
    live="$r/etc/uci-defaults/$name"
    rom="$r/rom/etc/uci-defaults/$name"
    [ -f "$live" ] && [ ! -L "$live" ] &&
    [ -f "$rom" ] && [ ! -L "$rom" ] &&
    cmp -s "$live" "$rom"
}
jrccp_quarantine_default() (
    local r="$1" name="$2" dir src
    # Name must be a basename (can contain spaces/unsafe punctuation but never traverse).
    case "$name" in ''|.|..|*/*) return 1;; esac
    src="$r/etc/uci-defaults/$name"
    umask 077
    mkdir -p "$r/etc/jrccp-retention/quarantine" || return 1
    dir="$(mktemp -d "$r/etc/jrccp-retention/quarantine/default.XXXXXX")" || return 1
    printf '%s\n' "$name" > "$dir/name" || return 1
    mv -f -- "$src" "$dir/entry" || return 1
    [ -L "$dir/entry" ] || chmod go-rwx "$dir/entry" || return 1
)

jrccp_known_service() {
    case " $jrccp_services " in *" $1 "*) return 0;; esac
    # For legacy explicit disabled names, allow only exact installed firmware init scripts,
    # not arbitrary executable paths. This candidate restricts to the explicit AP whitelist.
    return 1
}

jrccp_capture_manifest() {
    local r="$1" board="$2" svc state rc
    [ "$board" = jdcloud,re-ss-01 ] || return 1
    printf '%s\n' jrccp-service-intent-v2 "board=$board"
    for svc in $jrccp_services; do
        if [ ! -f "$r/etc/init.d/$svc" ] || [ ! -x "$r/etc/init.d/$svc" ]; then state=absent
        else
            if "$r/etc/init.d/$svc" enabled >/dev/null 2>&1; then
                state=enabled
            else
                rc=$?
                case "$rc" in 1) state=disabled;; *) return 1;; esac
            fi
        fi
        printf '%s=%s\n' "$svc" "$state"
    done
}

jrccp_validate_manifest() {
    local file="$1" board="$2"
    [ -f "$file" ] && [ ! -L "$file" ] || return 1
    awk -v board="$board" -v names="$jrccp_services" -v legacy="$jrccp_services_v1" '
      BEGIN { ok=1 }
      NR==1 {
        if($0=="jrccp-service-intent-v2") n=split(names,a," ");
        else if($0=="jrccp-service-intent-v1") n=split(legacy,a," ");
        else ok=0;
        next
      }
      NR==2 {if($0!="board=" board) ok=0; next}
      NR>2 { if(NR-2>n || split($0,v,"=")!=2 || v[1]!=a[NR-2] || v[2]!~/^(enabled|disabled|absent)$/) ok=0 }
      END {exit !(ok && NR==n+2)}
    ' "$file"
}

jrccp_parse_legacy() {
    local file="$1" out
    [ -f "$file" ] && [ ! -L "$file" ] || return 1
    # Parse the stock generated grammar in full. No source/eval, no partial results on failure.
    out="$(awk '
       /^[[:space:]]*$/ {next}
       $0=="exit 0" {if(done)bad=1;done=1;next}
       done {bad=1;next}
       NF!=2 || $1!~/^\/etc\/init\.d\/[A-Za-z0-9_.+\-]+$/ || $2!="disable" {bad=1;next}
       {sub(/^\/etc\/init\.d\//,"",$1); if(seen[$1]++)bad=1; else print $1}
       END {exit (bad||!done)?1:0}
    ' "$file")" || return 1
    printf '%s\n' "$out"
}

jrccp_plan_service_intent() {
    local r="$1" board="$2" svc state manifest legacy legacy_ok=0 manifest_ok=0
    manifest="$r/etc/jrccp-retention/service-intent.v1"
    legacy="$r/etc/uci-defaults/10_disable_services"
    local neg
    neg="$(jrccp_parse_legacy "$legacy")" && legacy_ok=1
    jrccp_validate_manifest "$manifest" "$board" && manifest_ok=1
    # If the two explicit records conflict, trust neither positive claim.
    if [ "$manifest_ok" = 1 ] && [ "$legacy_ok" = 1 ]; then
        for svc in $jrccp_services; do
            state="$(sed -n "s/^$svc=//p" "$manifest")"
            if [ -n "$state" ] && printf '%s\n' "$neg" | grep -Fxq "$svc" && [ "$state" != disabled ]; then manifest_ok=0; break; fi
        done
    fi
    for svc in $jrccp_services; do
        state=unknown
        if [ "$manifest_ok" = 1 ]; then
            state="$(sed -n "s/^$svc=//p" "$manifest")"
            [ -n "$state" ] || state=unknown
        fi
        # A prior v1 archive has no fields newly enumerated in v2. Use only its explicit negative list.
        if [ "$state" = unknown ] && [ "$legacy_ok" = 1 ] && printf '%s\n' "$neg" | grep -Fxq "$svc"; then state=disabled; fi
        case "$state" in
          disabled) printf '%s %s %s\n' "$svc" "$state" disable ;;
          enabled)  case " $jrccp_sensitive " in
                      *" $svc "*) printf '%s %s %s\n' "$svc" "$state" pending-verified-restore-off ;;
                      *) printf '%s %s %s\n' "$svc" "$state" restore-link ;;
                    esac ;;
          *)        case " $jrccp_sensitive " in
                      *" $svc "*) printf '%s %s %s\n' "$svc" "$state" restricted-off ;;
                      *) printf '%s %s %s\n' "$svc" "$state" no-positive-inference ;;
                    esac ;;
        esac
    done
}

jrccp_apply_negative_plan() {
    local r="$1" board="$2" out plan svc state action
    # Fresh rootfs overlay does not include this marker. Never reapply on the same interrupted boot.
    # It is filtered from every future backup, so an actual fresh upgrade can apply again.
    [ "$(cat "$r/etc/jrccp-retention/service-plan-applied.v1" 2>/dev/null)" != applied ] || return 0
    plan="$(jrccp_plan_service_intent "$r" "$board")" || return 1
    jrccp_atomic "$r/etc/jrccp-retention/last-service-plan.v1" "$plan" || return 1
    # Apply only explicit positives for non-sensitive core links; disable protected pending/unknown.
    # Never start services, and never auto-enable protected services before board-specific gates.
    printf '%s\n' "$plan" | while read -r svc state action; do
        jrccp_known_service "$svc" || exit 1
        case "$action" in
            disable|restricted-off|pending-verified-restore-off)
                [ ! -x "$r/etc/init.d/$svc" ] || "$r/etc/init.d/$svc" disable >/dev/null 2>&1 || exit 1
                ;;
            restore-link)
                [ ! -x "$r/etc/init.d/$svc" ] || "$r/etc/init.d/$svc" enable >/dev/null 2>&1 || exit 1
                ;;
        esac
    done || return 1
    jrccp_atomic "$r/etc/jrccp-retention/service-plan-applied.v1" applied
}

jrccp_filter_backup_list() {
    # Standard current-data backup: never export prior init scripts/start links/binaries or stale generated state.
    # Paths may be relative or absolute, filter at the file-selection stage before tar.
    awk '
      function normalized(p){sub(/^\//,"",p);return p}
      { p=normalized($0);
        if(p=="" || p=="." || p~/^\// || p~/(^|\/)\.\.(\/|$)/ || p~/[[:cntrl:]]/) {bad=1;next}
        if(p~/^(etc\/(uci-defaults|init\.d|rc\.d|board\.d|hotplug\.d|rc\.button)(\/|$)|tmp(\/|$)|run(\/|$)|var\/run(\/|$)|proc(\/|$)|sys(\/|$)|dev(\/|$)|overlay(\/|$)|rom(\/|$)|bin(\/|$)|sbin(\/|$)|lib(\/|$)|usr\/(bin|sbin|lib|libexec)(\/|$)|www(\/|$))/) next;
        if(p~/^etc\/jrccp-retention\/(service-intent\.v1|device-binding\.v1|boot-state\.v1|last-service-plan\.v1|service-plan-applied\.v1|service-resume-attempted\.v1|last-service-resume\.v1|restore-state\.v1|stage-cleaned\.v1|recovery(\/.*)?|default-progress(\/.*)?|p910nd-managed\.v1|wsdd2-managed\.v1|quarantine(\/.*)?)$/)next;
        print $0;
      } END{exit !!bad}'
}


# Validate archive before writing restored files. No execution or extraction.
# Require regular files/directories, normalized member paths, no critical firmware code.
jrccp_validate_archive() (
    local archive="$1" format="$2" d
    [ -f "$archive" ] && [ ! -L "$archive" ] || return 1
    umask 077
    d="$(mktemp -d /tmp/jrccp-archive.XXXXXX)" || return 1
    trap 'rm -rf -- "$d"' EXIT
    case "$format" in
      gzip) gzip -t "$archive" >/dev/null 2>"$d/gzip.err" || return 1
            [ ! -s "$d/gzip.err" ] || return 1
            tar -tzf "$archive" > "$d/names" 2>"$d/names.err" || return 1
            [ ! -s "$d/names.err" ] || return 1
            tar -tvzf "$archive" > "$d/types" 2>"$d/types.err" || return 1
            [ ! -s "$d/types.err" ] || return 1 ;;
      plain) tar -tf "$archive" > "$d/names" 2>"$d/names.err" || return 1
            [ ! -s "$d/names.err" ] || return 1
             tar -tvf "$archive" > "$d/types" 2>"$d/types.err" || return 1
             [ ! -s "$d/types.err" ] || return 1 ;;
      *) return 1;;
    esac
    # Reject unsafe legacy archives rather than restoring old boot/init executables.
    # Standard generated 10_disable_services is the sole exception and is parsed as data.
    # Duplicate *directories* are allowed by upstream tar construction; duplicate files are not.
    awk '
      NR==FNR { ty[++n]=substr($0,1,1); if((ty[n]!="-" && ty[n]!="d") || index($0," -> ") || index($0," link to ")) bad=1; next }
      {
        k=FNR; p=$0; while(sub(/^\.\//,"",p)){}
        sub(/\/+$/,"",p);
        if(p=="" || p=="." || p~/^\// || p~/(^|\/)\.\.?($|\/)/ || p~/[[:cntrl:]\\]/ || k>n) {bad=1;next}
        if (p~/^(bin|sbin|lib|www|tmp|run|proc|sys|dev|overlay|rom)(\/|$)|^var\/run(\/|$)|^usr\/(bin|sbin|lib|libexec)(\/|$)|^etc\/(init\.d|rc\.d|board\.d|hotplug\.d|rc\.button)(\/|$)/) bad=1;
        if(p~/^etc\/uci-defaults(\/|$)/ && !(p=="etc/uci-defaults"&&ty[k]=="d") && !(p=="etc/uci-defaults/10_disable_services"&&ty[k]=="-")) bad=1;
        if(p=="etc/jrccp-retention" || (p~/^etc\/jrccp-retention\// && p!="etc/jrccp-retention/service-intent.v1" && p!="etc/jrccp-retention/device-binding.v1")) bad=1;
        if(p=="etc/jrccp-retention/device-binding.v1" && ty[k]!="-") bad=1;
        if(p~/^etc\/jrccp-retention\/(boot-state\.v1|last-service-plan\.v1|service-plan-applied\.v1|service-resume-attempted\.v1|last-service-resume\.v1|restore-state\.v1|recovery|default-progress|p910nd-managed\.v1|wsdd2-managed\.v1|quarantine)(\/|$)/) bad=1;
        if(ty[k]!="d" && seen[p]++) bad=1;
        # Prevent parent/child collision even if tar extraction order differs.
        if(p in types && types[p]!=ty[k]) bad=1;
        types[p]=ty[k]; count++;
        if(p~/^etc\/config\/(network|wireless|firewall|dhcp|system|dropbear|dawn|fstab)$/&&ty[k]=="-")req[p]=1;
        if((p=="etc/uci-defaults/10_disable_services"||p=="etc/jrccp-retention/service-intent.v1")&&ty[k]=="-") state=1;
      }
      END {
        for(p in types) {
            m=split(p,parts,"/"); q=parts[1];
            for(i=2;i<=m;i++) { if((q in types) && types[q]!="d") bad=1; q=q "/" parts[i]; }
        }
        for(p in req) have++; exit !(n>0 && count==n && !bad && have==8 && state)
      }' "$d/types" "$d/names"
)

# Offline private same-device binding: no hostname/BSSID/user-assigned IP.
# Require a kernel permanent physical MAC (addr_assign_type=0) and fixed board.
# Absence/mutation/mis-enumeration blocks injection; actual early availability
# must be checked on each target before any real flash. Not authentication.
jrccp_capture_device_binding() (
    local r="$1" board="$2" iface p mac digest
    [ "$board" = jdcloud,re-ss-01 ] || return 1
    for iface in eth0 eth1; do
        p="$r/sys/class/net/$iface"
        [ "$(cat "$p/addr_assign_type" 2>/dev/null)" = 0 ] || continue
        mac="$(cat "$p/address" 2>/dev/null | tr A-F a-f)"
        printf '%s\n' "$mac" | grep -Eq '^[0-9a-f][02468ace](:[0-9a-f]{2}){5}$' || continue
        [ "$mac" != 00:00:00:00:00:00 ] || continue
        digest="$(printf '%s\n' "$board" "$iface" "$mac" | sha256sum)" || return 1
        printf '%s\n' jrccp-device-binding-v1 "board=$board" "interface=$iface" "digest=${digest%% *}"
        return 0
    done
    return 1
)
jrccp_validate_device_binding() {
    local r="$1" file="$2" expected
    [ -f "$file" ] && [ ! -L "$file" ] || return 1
    expected="$(jrccp_capture_device_binding "$r" "$(cat "$r/tmp/sysinfo/board_name" 2>/dev/null)")" || return 1
    [ "$(cat "$file")" = "$expected" ]
}
jrccp_archive_binding_ok() {
    local r="$1" archive="$2" expected saved
    expected="$(jrccp_capture_device_binding "$r" "$(cat "$r/tmp/sysinfo/board_name" 2>/dev/null)")" || return 1
    saved="$(tar xOzf "$archive" etc/jrccp-retention/device-binding.v1)" || return 1
    [ "$saved" = "$expected" ]
}


# Migration transaction: keep a root-only immutable recovery copy; never remove a unique old backup.
# No credentials are printed; only generic state and digest are written into the reserved namespace.
jrccp_restore_state() {
    local r="$1" p="$1/etc/jrccp-retention/restore-state.v1"
    [ ! -L "$p" ] || return 1
    if [ -f "$p" ]; then cat "$p"; else printf '%s\n' absent; fi
}
jrccp_restore_needs_cleanup() {
    local s
    s="$(jrccp_restore_state "$1")" || return 0
    case "$s" in 'verified '*) s="${s#verified }";; *) return 1;; esac
    [ "$(cat "$1/etc/jrccp-retention/stage-cleaned.v1" 2>/dev/null)" != "$s" ]
}
jrccp_restore_healthy() {
    local r="$1" s d p identity cache
    [ ! -e "$1/tmp/jrccp-restore-hold" ] && [ ! -L "$1/tmp/jrccp-restore-hold" ] || return 1
    s="$(jrccp_restore_state "$1")" || return 1
    case "$s" in absent) return 0;; exported\ *) s="${s#exported }"; [ "${#s}" -eq 64 ] && case "$s" in *[!0-9a-f]*) return 1;; esac; return $?;; verified\ *) s="${s#verified }";; *) return 1;; esac
    [ "${#s}" -eq 64 ] && case "$s" in *[!0-9a-f]*) return 1;; esac || return 1
    d="$(jrccp_recovery_dir "$r")" || return 1
    for p in "$d/archive-$s.tgz" "$d/archive-$s.tar"; do
        if [ -f "$p" ] && [ ! -L "$p" ] && [ "$(stat -c '%u:%a' "$p")" = "$(id -u):600" ]; then
            identity="$(stat -c '%i:%s:%Y' "$p")" || return 1
            cache="$r/tmp/jrccp-restore-cache.v1"
            # Volatile root-only proof avoids repeating the full digest four times per boot.
            if [ -f "$cache" ] && [ ! -L "$cache" ] && [ "$(cat "$cache")" = "$s $identity" ]; then return 0; fi
            [ "$(jrccp_archive_digest "$p")" = "$s" ] || return 1
            jrccp_atomic "$cache" "$s $identity" || return 1
            return 0
        fi
    done
    return 1
}
jrccp_recovery_dir() {
    local r="$1" base="$1/etc/jrccp-retention" d="$1/etc/jrccp-retention/recovery" p
    for p in "$base" "$d"; do
        if [ ! -e "$p" ] && [ ! -L "$p" ]; then (umask 077; mkdir "$p") || return 1; fi
        [ -d "$p" ] && [ ! -L "$p" ] && [ "$(stat -c '%u:%a' "$p")" = "$(id -u):700" ] || return 1
    done
    printf '%s\n' "$d"
}
jrccp_archive_digest() {
    [ -f "$1" ] && [ ! -L "$1" ] || return 1
    local d
    d="$(sha256sum "$1")" || return 1
    d="${d%% *}"
    [ "${#d}" -eq 64 ] && case "$d" in *[!0-9a-f]*) return 1;; esac || return 1
    printf '%s\n' "$d"
}
jrccp_recovery_copy() (
    local r="$1" src="$2" format="$3" digest="$4" d dest tmp actual ext
    case "$format" in gzip) ext=tgz;; plain) ext=tar;; *) return 1;; esac
    d="$(jrccp_recovery_dir "$r")" || return 1
    dest="$d/archive-$digest.$ext"
    if [ -e "$dest" ] || [ -L "$dest" ]; then
        [ "$(stat -c '%u:%a' "$dest" 2>/dev/null)" = "$(id -u):600" ] && [ "$(jrccp_archive_digest "$dest")" = "$digest" ] || return 1
        printf '%s\n' "$dest"; return 0
    fi
    umask 077
    tmp="$(mktemp "$d/.recovery-copy.XXXXXX")" || return 1
    # Preserve a verified separate source before any extraction. A failed copy never overwrites an existing backup.
    if ! cat "$src" >"$tmp" || [ "$(jrccp_archive_digest "$tmp")" != "$digest" ]; then
        # Keep incomplete own temporary copy as evidence; manual local cleanup after recovery.
        return 1
    fi
    if ln "$tmp" "$dest" && [ "$(jrccp_archive_digest "$dest")" = "$digest" ]; then
        rm -f -- "$tmp" || return 1
        printf '%s\n' "$dest"
        return 0
    fi
    return 1
)
jrccp_restore_capacity() (
    local r="$1" src="$2" format="$3" phase="$4" free size needed
    free="$(df -Pk "${r:-/}/etc" | awk 'NR==2 && $4~/^[0-9]+$/ {print $4}')" || return 1
    case "$free" in ''|*[!0-9]*) return 1;; esac
    if [ "$phase" = copy ]; then
        size="$(stat -c '%s' "$src")" || return 1
        case "$size" in ''|*[!0-9]*) return 1;; esac
        needed=$(((size+1023)/1024+16384))
    else
        # Conservative temporary space: two copies of unpacked ordinary files,
        # metadata allowance per member, plus 16MiB operational headroom.
        set -o pipefail
        case "$format" in
          gzip) needed="$(tar -tvzf "$src" | awk '$3~/^[0-9]+$/ {sum+=int(($3+1023)/1024)+4;n++} $3!~/^[0-9]+$/ {bad=1} END {if(bad||!n)exit 1;printf "%.0f\n",sum*2+16384}')";;
          plain) needed="$(tar -tvf "$src" | awk '$3~/^[0-9]+$/ {sum+=int(($3+1023)/1024)+4;n++} $3!~/^[0-9]+$/ {bad=1} END {if(bad||!n)exit 1;printf "%.0f\n",sum*2+16384}')";;
          *) return 1;;
        esac || return 1
    fi
    case "$needed" in ''|*[!0-9]*) return 1;; esac
    [ "$free" -ge "$needed" ]
)
jrccp_stage_uci_check() (
    local stage="$1" name delta
    delta="$(mktemp -d /tmp/jrccp-uci-validate.XXXXXX)" || return 1
    trap 'rm -rf -- "$delta"' EXIT
    for name in network wireless firewall dhcp system dropbear dawn fstab; do
        [ -s "$stage/etc/config/$name" ] && [ ! -L "$stage/etc/config/$name" ] || return 1
        # Real UCI parser, no output and no commit/operation against live configuration.
        uci -c "$stage/etc/config" -C "$delta" -P "$delta" -q show "$name" >/dev/null 2>&1 || return 1
    done
)
jrccp_safe_restore_parent() (
    local r="$1" rel="$2" base part oldifs
    oldifs="$IFS"; IFS='/'; set -f; set -- $rel; IFS="$oldifs"
    base="$r"
    while [ "$#" -gt 1 ]; do
        part="$1"; shift
        case "$part" in ''|.|..) return 1;; esac
        base="$base/$part"
        [ ! -L "$base" ] && { [ ! -e "$base" ] || [ -d "$base" ]; } || return 1
    done
    case "$1" in ''|.|..) return 1;; esac
    [ ! -L "$base/$1" ] && { [ ! -e "$base/$1" ] || [ -f "$base/$1" ]; }
)
jrccp_stage_tree_check() (
    local stage="$1" r="$2" mode="$3" p rel n=0
    # archive gate forbids control characters; no symlink/device/hardlink accepted.
    [ -d "$stage" ] && [ ! -L "$stage" ] || return 1
    local list bad
    list="$(mktemp /tmp/jrccp-tree-list.XXXXXX)" || return 1
    trap 'rm -f -- "$list" "$list.bad"' EXIT
    find "$stage" \! -type d \! -type f -print >"$list.bad" || return 1
    [ ! -s "$list.bad" ] || return 1
    find "$stage" -type f -print >"$list" || return 1
    [ -s "$list" ] || return 1
    while IFS= read -r p; do
        rel="${p#"$stage/"}"
        [ "$rel" != "$p" ] && jrccp_safe_restore_parent "$r" "$rel" || exit 1
        if [ "$mode" = compare ] || [ "$mode" = cleanup ]; then
            if [ -f "$r/$rel" ] && [ ! -L "$r/$rel" ] && cmp -s "$p" "$r/$rel" &&
               [ "$(stat -c '%u:%g:%a' "$p")" = "$(stat -c '%u:%g:%a' "$r/$rel")" ]; then continue; fi
            [ "$mode" = cleanup ] && jrccp_known_cleanup_transition "$r" "$rel" "$p" || exit 1
        fi
    done < "$list"
)
# Declared same-base conversions only. Configuration changes outside these narrow
# transitions keep the duplicated stage and original recovery archive for review.
jrccp_known_cleanup_transition() (
    local r="$1" rel="$2" old="$3" line
    case "$rel" in
      etc/uci-defaults/10_disable_services)
        [ ! -e "$r/$rel" ] && [ ! -L "$r/$rel" ] &&
        [ "$(cat "$r/etc/jrccp-retention/service-plan-applied.v1" 2>/dev/null)" = applied ] &&
        jrccp_parse_legacy "$old" >/dev/null || return 1 ;;
      etc/nftables.d/92-usbip-control-v3.nft)
        [ ! -e "$r/$rel" ] && [ ! -L "$r/$rel" ] &&
        [ "$(jrccp_archive_digest "$old")" = d9fc9c0ca99c79c3e628980894e460a6183cccc8376d5dd493cd71f9777f430a ] &&
        [ "$(jrccp_archive_digest "$r/etc/usbip-control-legacy/92-usbip-control-v3.nft")" = d9fc9c0ca99c79c3e628980894e460a6183cccc8376d5dd493cd71f9777f430a ] &&
        [ "$(jrccp_archive_digest "$r/etc/nftables.d/90-usbip-control.nft")" = 7bac2397fc0c5f0d3e51e9c2821f19a78fd2a65df5c422ca6b7f5c5bc818731f ] || return 1 ;;
      etc/passwd|etc/group|etc/shadow)
        [ -f "$r/$rel" ] && [ ! -L "$r/$rel" ] &&
        [ "$(stat -c '%u:%g:%a' "$old")" = "$(stat -c '%u:%g:%a' "$r/$rel")" ] || return 1
        while IFS= read -r line || [ -n "$line" ]; do
            grep -Fxq -- "$line" "$r/$rel" || return 1
        done < "$old" ;;
      *) return 1 ;;
    esac
)
jrccp_apply_archive_restore() (
    local r="$1" archive="$2" format="$3" digest prior saved d stage
    # Return 10 for a previously verified identical archive (do not replay on a second reboot).
    digest="$(jrccp_archive_digest "$archive")" || return 1
    prior="$(jrccp_restore_state "$r")" || return 1
    case "$prior" in
        "verified $digest"|"exported $digest") return 10;;
        absent) ;;
        *) return 1;;  # manual review of interrupted/failed/different restore; never automatically replay
    esac
    # Preserve source even on a malformed UCI fixture. Structural validator must still pass before extraction.
    # Establish the secure reserved path and durable failure/pending marker before copying.
    jrccp_recovery_dir "$r" >/dev/null || return 1
    jrccp_atomic "$r/etc/jrccp-retention/restore-state.v1" "pending $digest" || return 1
    jrccp_restore_capacity "$r" "$archive" "$format" copy || return 1
    saved="$(jrccp_recovery_copy "$r" "$archive" "$format" "$digest")" || return 1
    jrccp_validate_archive "$saved" "$format" || return 1
    jrccp_restore_capacity "$r" "$saved" "$format" stage || return 1
    d="$(jrccp_recovery_dir "$r")" || return 1
    stage="$d/stage-$digest"
    [ ! -e "$stage" ] && [ ! -L "$stage" ] || return 1
    (umask 077; mkdir "$stage") || return 1
    case "$format" in
        gzip) tar xzf "$saved" -C "$stage" || return 1;;
        plain) tar xf "$saved" -C "$stage" || return 1;;
    esac
    jrccp_validate_device_binding "$r" "$stage/etc/jrccp-retention/device-binding.v1" &&
    jrccp_stage_uci_check "$stage" && jrccp_stage_tree_check "$stage" "$r" parents || return 1
    case "$format" in
        gzip) tar xzf "$saved" -C "${r:-/}" || return 1;;
        plain) tar xf "$saved" -C "${r:-/}" || return 1;;
    esac
    # Every unique archived regular file must round-trip in exact bytes and mode/owner before account merge/defaults.
    jrccp_stage_tree_check "$stage" "$r" compare || return 1
    [ "$(jrccp_archive_digest "$saved")" = "$digest" ] || return 1
    jrccp_atomic "$r/etc/jrccp-retention/restore-state.v1" "data-verified $digest"
)
jrccp_mark_restore_verified() {
    local r="$1" s hash d found=0 path
    s="$(jrccp_restore_state "$r")" || return 1
    case "$s" in 'data-verified '*) hash="${s#data-verified }";; *) return 1;; esac
    d="$(jrccp_recovery_dir "$r")" || return 1
    for path in "$d/archive-$hash.tgz" "$d/archive-$hash.tar"; do
        if [ -f "$path" ] && [ ! -L "$path" ] && [ "$(jrccp_archive_digest "$path")" = "$hash" ]; then found=1;fi
    done
    [ "$found" = 1 ] || return 1
    jrccp_atomic "$r/etc/jrccp-retention/restore-state.v1" "verified $hash"
}
jrccp_hold_sensitive_off() (
    local r="$1" svc
    for svc in $jrccp_sensitive; do
        if [ -x "$r/etc/init.d/$svc" ]; then "$r/etc/init.d/$svc" disable >/dev/null 2>&1 || return 1; fi
    done
)
# Separate cleanup primitive: reserved stage copy only, never source archive or arbitrary path.
# Only the NEW redundant scratch stage, after byte/UCI/default-transition validation.
# Source and compressed rollback copy are never removed here, regardless of hardware result.
jrccp_cleanup_verified_stage() (
    local r="$1" digest="$2" s d stage found=0 p
    [ "${#digest}" -eq 64 ] && case "$digest" in *[!0-9a-f]*) return 1;; esac || return 1
    s="$(jrccp_restore_state "$r")" || return 1
    [ "$s" = "verified $digest" ] && [ "$(cat "$r/etc/jrccp-retention/boot-state.v1" 2>/dev/null)" = completed ] || return 1
    d="$(jrccp_recovery_dir "$r")" || return 1
    for p in "$d/archive-$digest.tgz" "$d/archive-$digest.tar"; do
        [ -f "$p" ] && [ ! -L "$p" ] && [ "$(jrccp_archive_digest "$p")" = "$digest" ] && found=1
    done
    [ "$found" = 1 ] || return 1
    stage="$d/stage-$digest"
    [ -d "$stage" ] && [ ! -L "$stage" ] || return 1
    # Refuse user configuration changes. Only declared, verified generated-file
    # conversions and explicit account-record additions are compatible.
    jrccp_stage_tree_check "$stage" "$r" cleanup || return 1
    rm -rf -- "$stage" || return 1 # exact generated directory, verified duplicate; unique original remains
    jrccp_atomic "$r/etc/jrccp-retention/stage-cleaned.v1" "$digest"
)

# Post-defaults revalidation before removing any successfully applied default.
# Compare against staged source; only the declared transitions above may differ.
jrccp_post_defaults_verify() {
    local r="$1" s digest d stage
    s="$(jrccp_restore_state "$r")" || return 1
    case "$s" in absent|'exported '*) return 0;; esac
    jrccp_restore_healthy "$r" || return 1
    digest="${s#verified }"
    d="$(jrccp_recovery_dir "$r")" || return 1
    stage="$d/stage-$digest"
    if [ ! -e "$stage" ] && [ ! -L "$stage" ]; then
        [ "$(cat "$r/etc/jrccp-retention/stage-cleaned.v1" 2>/dev/null)" = "$digest" ]; return
    fi
    jrccp_stage_uci_check "$r" && jrccp_stage_tree_check "$stage" "$r" cleanup
}
jrccp_cleanup_current_stage() {
    local r="$1" s digest
    s="$(jrccp_restore_state "$r")" || return 1
    case "$s" in absent|'exported '*) return 0;; esac
    case "$s" in 'verified '*) digest="${s#verified }";; *) return 1;; esac
    if [ "$(cat "$r/etc/jrccp-retention/stage-cleaned.v1" 2>/dev/null)" = "$digest" ]; then return 0; fi
    jrccp_cleanup_verified_stage "$r" "$digest"
}

# Explicit operator cleanup only after real same-device/runtime acceptance plus
# a hash-checked separate filesystem copy. Not called by boot, not a daemon.
# The original external backup/report remain untouched. Only the known temporary
# device recovery copy and exact platform source are eligible, never arbitrary
# user configuration or unique rollback data.
jrccp_retire_recovery() (
    local r="$1" digest="$2" external="$3" runtime_report="$4" s d localcopy src extdev
    [ "${#digest}" -eq 64 ] && case "$digest" in *[!0-9a-f]*) return 1;; esac || return 1
    s="$(jrccp_restore_state "$r")" || return 1
    { [ "$s" = "verified $digest" ] || [ "$s" = "exported $digest" ]; } &&
    [ "$(cat "$r/etc/jrccp-retention/boot-state.v1" 2>/dev/null)" = completed ] &&
    [ "$(cat "$r/etc/jrccp-retention/stage-cleaned.v1" 2>/dev/null)" = "$digest" ] || return 1
    # The report is an explicit operator assertion after G3/G4, never created by this helper.
    [ -f "$runtime_report" ] && [ ! -L "$runtime_report" ] &&
    [ "$(cat "$runtime_report")" = "verified-runtime-v1 $digest" ] || return 1
    [ "$(jrccp_archive_digest "$external")" = "$digest" ] || return 1
    extdev="$(stat -c '%d' "$external")" || return 1
    d="$(jrccp_recovery_dir "$r")" || return 1
    [ "$extdev" != "$(stat -c '%d' "$d")" ] || return 1
    localcopy=
    for src in "$d/archive-$digest.tgz" "$d/archive-$digest.tar"; do
        if [ -f "$src" ] && [ ! -L "$src" ] && [ "$(jrccp_archive_digest "$src")" = "$digest" ]; then
            [ -z "$localcopy" ] || return 1; localcopy="$src"
        fi
    done
    { [ -n "$localcopy" ] || [ "$s" = "exported $digest" ]; } &&
    [ "$(jrccp_archive_digest "$external")" = "$digest" ] || return 1
    # Commit proof before removing temporary local copies; power loss cannot leave
    # a new boot dependent on an archive that was already independently exported.
    jrccp_atomic "$r/etc/jrccp-retention/restore-state.v1" "exported $digest" || return 1
    [ -z "$localcopy" ] || rm -f -- "$localcopy" || return 1
    for src in "$r/sysupgrade.tgz" "$r/tmp/sysupgrade.tar"; do
        if [ -f "$src" ] && [ ! -L "$src" ] && [ "$(jrccp_archive_digest "$src")" = "$digest" ]; then rm -f -- "$src" || return 1; fi
    done
    rmdir "$d" 2>/dev/null || :
)

# Applied-default progress makes post-error retry idempotent without deleting scripts early.
jrccp_default_done() {
    local r="$1" n="$2" p="$1/etc/jrccp-retention/default-progress/$2" f="$1/etc/uci-defaults/$2" h
    jrccp_safe_default_name "$n" && [ -f "$p" ] && [ ! -L "$p" ] || return 1
    h="$(jrccp_archive_digest "$f")" || return 1
    [ "$(cat "$p")" = "$h" ]
}
jrccp_record_default() {
    local r="$1" n="$2" f="$1/etc/uci-defaults/$2" h
    jrccp_safe_default_name "$n" || return 1
    h="$(jrccp_archive_digest "$f")" || return 1
    jrccp_atomic "$r/etc/jrccp-retention/default-progress/$n" "$h"
}
jrccp_forget_default_progress() {
    local r="$1" n="$2" p="$1/etc/jrccp-retention/default-progress/$2"
    jrccp_safe_default_name "$n" || return 1
    if [ -f "$p" ] && [ ! -L "$p" ]; then rm -f -- "$p" || return 1; fi
    rmdir "$r/etc/jrccp-retention/default-progress" 2>/dev/null || :
}
