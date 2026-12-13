#!/usr/bin/env bash
# analog_v04.sh - Shramko Analog FPV Link v0.4-alpha (test build): the tinkerglass analog pipeline (radio hook, colour
# FM/CVBS decoder, line-paced display writer; built here from source, see source/PATCHES.md) run inside the v0.3.1
# safety envelope (risk gate, lock, Goggles Link service mode, SELinux step, firmware gate, restore, RESTORED line).
# SPDX-License-Identifier: AGPL-3.0-or-later. DJI Goggles 3, firmware 01.00.1400. Bench and research use only.
# Usage (Windows PC, Git Bash, goggles on USB):
#   bash analog_v04.sh check                                 read-only: what the start would rely on; writes nothing
#   bash analog_v04.sh start --accept-risk --freq 5658       radio hook + live picture for --seconds (default 60)
#   bash analog_v04.sh start --accept-risk --freq 5658 --seconds 600
#   bash analog_v04.sh stop                                  stop + restore (also after a closed window)
# Everything it changes is volatile: programs in /data/local/tmp/shramko-v04 (removed by stop), the radio's RAM (DJI's
# firmware is loaded back by `analog_view stock`), the panel timing (put back by analog_view itself and checked by
# `analog_view panel`). Nothing under /vendor, /system or the radio's boot loader is written.
# Env: as v0.3.1 (ANALOG_ADB, ANALOG_GGL_SETUP, ANALOG_OUT, ANALOG_LOCK, ANALOG_ACCEPT_RISK=1).
VERB=${1:-}; shift || true
SECS=60; FREQ=""; ACCEPT=0
while [ $# -gt 0 ]; do
  case "$1" in
    --accept-risk) ACCEPT=1;;
    --freq) FREQ=${2:-}; shift;;
    --seconds) SECS=${2:-}; shift;;
    *) echo "unknown argument $1 (see the head of this file)"; exit 64;;
  esac; shift
done
case "$VERB" in check|start|stop) ;; *) sed -n 2,15p "$0"; exit 64;; esac
case "$SECS" in ''|*[!0-9]*) echo "--seconds needs a whole number"; exit 64;; esac
[ "$SECS" -ge 5 ] && [ "$SECS" -le 3600 ] || { echo "--seconds: 5 to 3600"; exit 64; }
if [ "$VERB" = start ]; then
  case "$FREQ" in 5[0-9][0-9][0-9]) ;; *) echo "--freq needs a frequency in MHz, 5000-5999"; exit 64;; esac
  if [ "$ACCEPT" != 1 ] && [ "${ANALOG_ACCEPT_RISK:-0}" != 1 ]; then
    sed -n '/^RISK NOTICE/,/^RISK_NOTICE_END/p' "$(dirname "$0")/../v0.3.1/analog_start.sh" | sed '$d'
    echo "v0.4 adds: the radio is restarted with tinkerglass's hook (its RAM only) and DJI's firmware afterwards."
    echo "If you accept this:   bash analog_v04.sh start --accept-risk --freq <MHz>"; exit 2
  fi
fi
[ "${ANALOG_DRY:-0}" = 1 ] && { echo "v0.4 has no dry mode yet (its replies must come from real goggles output)"; exit 64; }

V04=$(cd "$(dirname "${BASH_SOURCE[0]}")" && { pwd -W 2>/dev/null || pwd; })
. "$V04/../v0.3.1/analog_common.sh"       # lock, adb wrapper A(), service mode, SELinux step, firmware gate, say/sum
VERSION=v0.4-alpha
T4=/data/local/tmp/shramko-v04
AV_SHA=def05ee95fffc1dfe613934c9b5c0d154ede8f5d68b458f81637fc88818ab06c     # bin/analog_view (source/build_v04.sh)
HK_SHA=d52d5c1910dbbfdee762645f209389c77e8b5cf911cda16824519173bb3e3445     # bin/radio_hook.bin
out_dir "-v04-$VERB"

host_gate4() { local a h
  a=$(sha256sum "$V04/bin/analog_view" | cut -d' ' -f1); h=$(sha256sum "$V04/bin/radio_hook.bin" | cut -d' ' -f1)
  [ "$a" = "$AV_SHA" ] && [ "$h" = "$HK_SHA" ] || refuse "bin/analog_view or bin/radio_hook.bin differ from the hashes pinned in this script"
  echo "  v0.4 binaries match the pinned sha256"; }
health() { # $1 label: dji_glasses pid, crash dumps, radio service, display timing, plane 4 (all read-only)
  local f=$O/health_$1.txt
  A shell 'echo "pid $(pidof dji_glasses)"; echo "cores $(ls /blackbox/system/coredump/ | wc -l)"; echo "agent $(getprop init.svc.dji_sdrs_agent)"; echo "timing $(grep -m1 -i active /proc/display/timing 2>/dev/null || head -3 /proc/display/timing | tr "\n" " ")"; echo "plane4 $(grep -A4 "plane 4 - video" /proc/display/plane | tail -1)"; echo "av $(pidof analog_view)"' > "$f" 2>&1
  tr -d '\r' < "$f" | sed "s/^/  [$1] /"; }
hv() { tr -d '\r' < "$O/health_$1.txt" | grep "^$2 " | cut -d' ' -f2-; }
radio_set() { # read-only: the images analog_view's loader sends (load.c STAGE[]) are there
  A shell 'cd /vendor/modem_firmware/sparrow2 && ls bootarea.img za530_pro/scp.img za530_pro/share_info.bin za530_pro/pwr.bin za530_pro/cp_nvram.bin za530_pro/ipc.bin za530_pro/dsp.img za530_pro/l1c.img za530_pro/cp.img za530_pro/ap.img /cali/sdr/nvram/amt.bin /cali/sdr/nvram/rf_nvram.bin 2>&1; sha256sum za530_pro/ap.img ap.img za530_pro/cp.img cp.img' > "$O/radio_set.txt" 2>&1
  if grep -qi "no such" "$O/radio_set.txt"; then refuse "radio image set incomplete: $(grep -i 'no such' "$O/radio_set.txt" | head -2 | tr -d '\r' | tr '\n' ' ')"; fi
  sum "radio images: the za530_pro set and calibration are present | $(awk '{ print substr($1,1,12), $2 }' "$O/radio_set.txt" | grep -E 'ap.img|cp.img' | tr -d '\r' | tr '\n' ' ')"; }

stop4() { # stop our program, DJI's radio firmware back, panel mode checked, our folder removed
  STAGE="restore"
  A shell "pkill -TERM analog_view" > /dev/null 2>&1
  local k; for k in 1 2 3 4 5 6 7 8 9 10; do [ -z "$(A shell 'pidof analog_view' | tr -d '\r')" ] && break; sleep 1; done
  if [ -n "$(A shell 'pidof analog_view' | tr -d '\r')" ]; then say "analog_view did not end on SIGTERM in 10 s: SIGKILL"; A shell "pkill -KILL analog_view" > /dev/null 2>&1; sleep 1; fi
  if [ "$(A shell "[ -x $T4/analog_view ] && echo yes" | tr -d '\r')" != yes ]; then
    sum "no $T4/analog_view on the goggles: nothing of v0.4 to stop (a power cycle returns stock)"; health end; return 0; fi
  local r s=1
  for r in 1 2 3; do A shell "ulimit -c 0; cd $T4 && ./analog_view stock; echo rc=\$?" > "$O/stock_$r.txt" 2>&1
    grep -q 'rc=0' "$O/stock_$r.txt" && { s=0; break; }; sleep 4; done
  say "radio stock (try $r): $(tr -d '\r' < "$O/stock_$r.txt" | tail -2 | tr '\n' ' ' | cut -c1-140)"
  A shell "ulimit -c 0; cd $T4 && ./analog_view panel; echo rc=\$?" > "$O/panel.txt" 2>&1
  say "panel: $(tr -d '\r' < "$O/panel.txt" | tr '\n' ' ' | cut -c1-200)"
  A shell "rm -rf $T4" > /dev/null 2>&1
  health end
  local ok=1 msg=""
  [ "$s" = 0 ] || { ok=0; msg="$msg radio-stock-failed"; }
  grep -q 'rc=0' "$O/panel.txt" || { ok=0; msg="$msg panel-check-failed"; }
  [ "$(hv end agent)" = running ] || { ok=0; msg="$msg radio-service-$(hv end agent)"; }
  echo "$(hv end plane4)" | grep -q 'order: 0, alpha: 0' || { ok=0; msg="$msg plane4-not-off"; }
  [ -z "${PID0:-}" ] || [ "$(hv end pid)" = "$PID0" ] || msg="$msg dji_glasses-pid-changed($PID0->$(hv end pid))"
  [ -z "${CORE0:-}" ] || [ "$(hv end cores)" = "$CORE0" ] || { ok=0; msg="$msg new-crash-dump"; }
  [ -z "${TIM0:-}" ] || [ "$(hv end timing)" = "$TIM0" ] || msg="$msg timing-differs"
  if [ "$ok" = 1 ]; then sum "RESTORED: DJI radio firmware and panel back${msg:+ (note:$msg)}; service mode and SELinux stay until you power the goggles off"
  else sum "!!! NOT FULLY RESTORED:$msg - power the goggles off and on (everything v0.4 changes is undone by a reboot)"; fi
  CLEAN=1; }
on_exit4() { local rc=$?; trap '' INT TERM
  [ "$TOUCHED" = 1 ] && [ "$CLEAN" != 1 ] && stop4
  free_lock; echo "output: $O"; exit $rc; }

take_lock "$VERB"
trap on_exit4 EXIT; trap 'exit 130' INT TERM
host_gate4
service_mode "$VERB"
selinux_step
fw_gate
health start
PID0=$(hv start pid); CORE0=$(hv start cores); TIM0=$(hv start timing)
sum "start state: dji_glasses $PID0 | crash dumps $CORE0 | radio service $(hv start agent) | $(hv start timing | cut -c1-80) | plane 4 $(hv start plane4 | tr -s ' \t' ' ' | cut -c1-60)"
if [ -n "$(hv start av)" ]; then [ "$VERB" = check ] && refuse "analog_view runs already (pid $(hv start av)): run stop first"; fi
case "$VERB" in
  check) radio_set; sum "check: only reads (plus the volatile SELinux step when it was needed)"; exit 0;;
  stop) TOUCHED=1; stop4; exit 0;;
esac

radio_set
STAGE="push"; TOUCHED=1
A shell "mkdir -p $T4/config $T4/run" > /dev/null 2>&1
A push "$V04/bin/analog_view" $T4/analog_view > /dev/null 2>&1; A push "$V04/bin/radio_hook.bin" $T4/radio_hook.bin > /dev/null 2>&1
A shell "chmod 755 $T4/analog_view" > /dev/null 2>&1
got=$(A shell "cd $T4 && sha256sum analog_view radio_hook.bin" | tr -d '\r' | awk '{ print $1 }' | tr '\n' ' ')
[ "$got" = "$AV_SHA $HK_SHA " ] || refuse "the goggles copies differ from the pinned sha256 ($got)"
A shell "cd $T4 && ./analog_view version" > "$O/version.txt" 2>&1; sum "pushed and checked: $(tr -d '\r' < "$O/version.txt")"

STAGE="radio hook"
say "radio: restart with the hook (DJI's radio service stops while it runs)"
A shell "ulimit -c 0; cd $T4 && timeout 120 ./analog_view load ./radio_hook.bin; echo rc=\$?" > "$O/load.txt" 2>&1
sum "load: $(tr -d '\r' < "$O/load.txt" | tail -3 | tr '\n' ' ' | cut -c1-200)"
grep -q 'rc=0' "$O/load.txt" || refuse "the radio did not take the hook (see load.txt); the exit restores DJI's firmware"
health loaded

STAGE="live"
say "live: $FREQ MHz for $SECS s"
A shell "ulimit -c 0; cd $T4 && timeout $((SECS + 60)) ./analog_view -f $FREQ -t $SECS -s $T4/run/status -n v04; echo rc=\$?" > "$O/live.txt" 2>&1
sum "live: $(tr -d '\r' < "$O/live.txt" | tail -3 | tr '\n' ' ' | cut -c1-200)"
A pull "$T4/run/radio.log" "$O/radio.log" > /dev/null 2>&1 && sum "radio.log: $(grep -c . "$O/radio.log") lines | last: $(tail -1 "$O/radio.log" | tr -d '\r' | cut -c1-220)"
health live_end
stop4
