#!/usr/bin/env bash
# SPDX-License-Identifier: AGPL-3.0-or-later
# Copyright (C) 2014-2026 Mohsen Hozan
#
# A private, headless GNOME desktop to test against: the compositor (mutter)
# with its own Xwayland, on its own D-Bus session, home folder and runtime
# folder. Nothing of it shows on the real screen, and it reads and writes none
# of the real desktop's settings.
#
#   scripts/wayland_qa/desktop.sh [--scale 1.25] [--monitor 1920x1200] COMMAND [ARGS...]
#
# COMMAND runs inside it, with DISPLAY and WAYLAND_DISPLAY pointing at it:
#
#   scripts/wayland_qa/desktop.sh --scale 1.25 .venv/bin/python scripts/wayland_qa/session.py
#   scripts/wayland_qa/desktop.sh --scale 1.25 .venv/bin/python scripts/wayland_qa/probe.py
#
# Why it exists. Under Wayland a program can't move the pointer: it can only
# ask the desktop to (emognition/ui/pointer.py), and what the desktop then does
# depends on its version and on the display's scale. An X server on its own
# (Xvfb) tells nothing about that, and on a real desktop only a human hand can
# move the pointer. Here the real compositor runs without a screen, and
# hand.py moves its pointer the way a mouse would.
#
#   --scale S      the monitor's scale, with GNOME's "scale-monitor-framebuffer"
#                  and "xwayland-native-scaling" features on, as on a desktop
#                  with fractional scaling (Ubuntu's default for it). Without
#                  it: 100 %, no features.
#   --monitor WxH  the virtual monitor [1920x1200]. Scales above 200 % are only
#                  offered for a larger one: 3840x2400 for 250 %.
#
# Needs (Debian/Ubuntu names): the GNOME desktop's own libmutter and xwayland,
# dbus-daemon (dbus-run-session) and python3-gi. The small `mutter` program
# itself is usually not installed; it is then fetched with `apt-get download
# mutter` -- no root needed -- and unpacked under ~/.cache/emognition/wayland_qa.
# Set MUTTER to a mutter program of your own to skip that.
set -euo pipefail

here="$(cd "$(dirname "$0")" && pwd)"
scale=""
monitor="1920x1200"
while [ $# -gt 0 ]; do
    case "$1" in
        --scale) scale="$2"; shift 2 ;;
        --monitor) monitor="$2"; shift 2 ;;
        -h|--help) sed -n '5,36p' "$0" | sed 's/^# \{0,1\}//'; exit 0 ;;
        --) shift; break ;;
        *) break ;;
    esac
done
[ $# -gt 0 ] || { echo "desktop.sh: nothing to run (see --help)" >&2; exit 2; }

cache="${XDG_CACHE_HOME:-$HOME/.cache}/emognition/wayland_qa"
home="$cache/home"
run="$cache/run"
mkdir -p "$home/.config/glib-2.0/settings" "$run"
chmod 700 "$run"

# -- the compositor ---------------------------------------------------------------
# One on the PATH comes with its plugin in place; the unpacked one has to be
# told where its plugin is.
plugin=()
mutter="${MUTTER:-$(command -v mutter || true)}"
if [ -z "$mutter" ]; then
    mutter="$cache/mutter/usr/bin/mutter"
    if [ ! -x "$mutter" ]; then
        echo "desktop.sh: fetching the mutter program (apt-get download mutter)..." >&2
        mkdir -p "$cache/deb" "$cache/mutter"
        (cd "$cache/deb" && apt-get download mutter >&2)
        dpkg -x "$(ls -t "$cache"/deb/mutter_*.deb | head -1)" "$cache/mutter"
    fi
    found="$(ls "$cache"/mutter/usr/lib/*/mutter-*/plugins/libdefault.so 2>/dev/null | head -1 || true)"
    [ -n "$found" ] || { echo "desktop.sh: the unpacked mutter has no default plugin" >&2; exit 1; }
    plugin=(--mutter-plugin="$found")
fi

# -- its settings -----------------------------------------------------------------
# A settings store of its own: an empty one in memory, or -- for a scaled
# monitor -- a key file holding the two features a scaled desktop runs with.
backend=memory
if [ -n "$scale" ]; then
    backend=keyfile
    printf "[org/gnome/mutter]\nexperimental-features=['scale-monitor-framebuffer', 'xwayland-native-scaling']\n" \
        > "$home/.config/glib-2.0/settings/keyfile"
fi

# -- what runs inside ---------------------------------------------------------------
# The compositor starts this as its child: it notes the compositor's process
# (for the tidying up below), sets the monitor's scale, then becomes COMMAND.
inside='echo "$PPID" > "$XDG_RUNTIME_DIR/mutter.pid"
if [ -n "$WAYLAND_QA_SCALE" ]; then
    "$WAYLAND_QA_PYTHON" "$WAYLAND_QA_DIR/scale.py" "$WAYLAND_QA_SCALE" >&2 || exit 3
fi
exec "$@"'

# -- tidying up ---------------------------------------------------------------------
# However this ends (COMMAND finished, a timeout, Ctrl+C) the compositor goes
# too, and so do the X display locks it leaves in /tmp when it is killed.
# Only locks holding ITS process number are touched: the real desktop's are
# someone else's.
tidy() {
    trap - EXIT TERM INT
    local pid=""
    [ -f "$run/mutter.pid" ] && pid="$(tr -d ' \n' < "$run/mutter.pid")"
    if [ -n "$pid" ]; then
        kill "$pid" 2>/dev/null || true
        for _ in 1 2 3 4 5 6 7 8 9 10; do
            kill -0 "$pid" 2>/dev/null || break
            sleep 0.2
        done
        for lock in /tmp/.X*-lock; do
            [ -e "$lock" ] || continue
            if [ "$(tr -d ' \n' < "$lock")" = "$pid" ]; then
                number="${lock#/tmp/.X}"
                rm -f "$lock" "/tmp/.X11-unix/X${number%-lock}"
            fi
        done
        rm -f "$run/mutter.pid"
    fi
}
trap tidy EXIT
trap 'tidy; exit 143' TERM INT

# `env -i`: nothing of the real session leaks in (its displays, its D-Bus, its
# toolkit settings). --unsafe-mode lets hand.py use the compositor's remote
# desktop interface, which is otherwise kept for GNOME's own remote desktop.
rm -f "$run/mutter.pid"
status=0
env -i PATH=/usr/bin:/bin HOME="$home" LANG=C.UTF-8 \
    XDG_RUNTIME_DIR="$run" XDG_CONFIG_HOME="$home/.config" XDG_DATA_HOME="$home/.local/share" \
    XDG_CACHE_HOME="$home/.cache" GSETTINGS_BACKEND="$backend" \
    WAYLAND_QA_DIR="$here" WAYLAND_QA_SCALE="$scale" WAYLAND_QA_PYTHON="${WAYLAND_QA_PYTHON:-/usr/bin/python3}" \
    dbus-run-session -- "$mutter" --headless --wayland --unsafe-mode "${plugin[@]}" \
        --virtual-monitor "$monitor" --wayland-display emognition-qa \
        -- /bin/bash -c "$inside" inside "$@" &
wait $! || status=$?
exit "$status"
