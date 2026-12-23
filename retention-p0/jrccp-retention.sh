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
        if(p~/^etc\/jrccp-retention\/(service-intent\.v1|boot-state\.v1|last-service-plan\.v1|service-plan-applied\.v1|service-resume-attempted\.v1|last-service-resume\.v1|p910nd-managed\.v1|wsdd2-managed\.v1|quarantine(\/.*)?)$/)next;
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
        if(p~/^etc\/jrccp-retention\/(boot-state\.v1|last-service-plan\.v1|service-plan-applied\.v1|service-resume-attempted\.v1|last-service-resume\.v1|p910nd-managed\.v1|wsdd2-managed\.v1|quarantine)(\/|$)/) bad=1;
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

