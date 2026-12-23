#!/bin/sh
# Late guarded activation only for explicitly enabled prior intent and current approved policy.
# No synthesis of private rules, no USB/IP lease restore and no blind positive inferred from old list.
jrccp_resume_one() {
    local r="$1" svc="$2" guard="$3" manual=0 i
    [ -x "$r/etc/init.d/$svc" ] && [ -x "$r/usr/libexec/$guard" ] || { printf '%s pending-no-guard-or-package\n' "$svc"; return 0; }
    "$r/usr/libexec/$guard" >/dev/null 2>&1 || { printf '%s pending-policy-or-runtime\n' "$svc"; return 0; }
    # The package init always re-verifies its protected guard on managed starts.
    # Mark only after validation and before start; retained marker is local data, not new ACL permission.
    case "$svc" in p910nd|wsdd2) jrccp_atomic "$r/etc/jrccp-retention/$svc-managed.v1" managed || { printf '%s pending-marker-write\n' "$svc"; return 0; };; esac
    if "$r/etc/init.d/$svc" running >/dev/null 2>&1; then manual=1; fi
    if [ "$manual" = 0 ]; then
        if ! "$r/etc/init.d/$svc" start >/dev/null 2>&1; then
            "$r/etc/init.d/$svc" disable >/dev/null 2>&1 || :
            "$r/etc/init.d/$svc" stop >/dev/null 2>&1 || :
            printf '%s pending-start-failed\n' "$svc"; return 0
        fi
        i=0
        until "$r/etc/init.d/$svc" running >/dev/null 2>&1; do
            i=$((i+1))
            if [ "$i" -ge 5 ]; then
                "$r/etc/init.d/$svc" disable >/dev/null 2>&1 || :
                "$r/etc/init.d/$svc" stop >/dev/null 2>&1 || :
                printf '%s pending-start-unverified\n' "$svc";return 0
            fi
            sleep 1
        done
    fi
    # Re-test guard after actual start; fail closed if mount, ACL or authorization changed.
    if ! "$r/usr/libexec/$guard" >/dev/null 2>&1 || ! "$r/etc/init.d/$svc" enable >/dev/null 2>&1; then
        "$r/etc/init.d/$svc" disable >/dev/null 2>&1 || :
        [ "$manual" = 1 ] || "$r/etc/init.d/$svc" stop >/dev/null 2>&1 || :
        printf '%s pending-final-guard-or-link\n' "$svc";return 0
    fi
    printf '%s guarded-running-link-restored\n' "$svc"
}
jrccp_resume_plan() {
    local r="$1" board="$2" plan manifest out svc state guard
    plan="$r/etc/jrccp-retention/last-service-plan.v1"
    manifest="$r/etc/jrccp-retention/service-intent.v1"
    jrccp_restore_healthy "$r" || return 1
    [ "$(cat "$r/etc/jrccp-retention/boot-state.v1" 2>/dev/null)" = completed ] || return 1
    [ "$(cat "$r/tmp/jrccp-boot-mode.v1" 2>/dev/null)" = retained ] || return 0
    [ "$(cat "$r/etc/jrccp-retention/service-plan-applied.v1" 2>/dev/null)" = applied ] || return 0
    [ "$(cat "$r/etc/jrccp-retention/service-resume-attempted.v1" 2>/dev/null)" != attempted ] || return 0
    jrccp_validate_manifest "$manifest" "$board" || return 0
    [ -f "$plan" ] && [ ! -L "$plan" ] || return 1
    out=
    # WS-DD depends on Samba and is checked only after its verified start; no USB/IP restore here.
    for svc in samba4 p910nd wsdd2; do
        grep -Fxq "$svc enabled pending-verified-restore-off" "$plan" || continue
        grep -Fxq "$svc=enabled" "$manifest" || continue
        case "$svc" in
            samba4) guard=jrccp-smb-guard;;
            p910nd) guard=jrccp-p910nd-guard;;
            wsdd2) guard=jrccp-wsdd-guard;;
        esac
        state="$(jrccp_resume_one "$r" "$svc" "$guard")" || return 1
        out="$out$state
"
    done
    jrccp_atomic "$r/etc/jrccp-retention/last-service-resume.v1" "$out" || return 1
    jrccp_atomic "$r/etc/jrccp-retention/service-resume-attempted.v1" attempted
}
