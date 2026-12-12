#!/usr/bin/python3
# SPDX-License-Identifier: AGPL-3.0-or-later
# Copyright (C) 2014-2026 Mohsen Hozan
#
# This file is part of Emognition. It is free software: you can redistribute
# it and/or modify it under the terms of the GNU Affero General Public License
# as published by the Free Software Foundation, either version 3 of the
# License, or (at your option) any later version. See the LICENSE file.

"""Set the private desktop's monitor scale, as Settings > Displays would (desktop.sh runs this).

    /usr/bin/python3 scale.py 1.25

Asks the compositor for its monitor, picks the scale on offer nearest the one
wanted, applies it for this session only, and prints what it now is. Which
scales are on offer depends on the monitor's size (250 % needs 3840x2400) and
on fractional scaling being on (desktop.sh --scale turns it on).

Run with the system's Python (it has ``gi``, PyGObject).
"""

import sys

from gi.repository import Gio, GLib

NAME, PATH = "org.gnome.Mutter.DisplayConfig", "/org/gnome/Mutter/DisplayConfig"
TEMPORARY = 1                           # ApplyMonitorsConfig: for this session, nothing written
bus = Gio.bus_get_sync(Gio.BusType.SESSION, None)


def state():
    return bus.call_sync(NAME, PATH, NAME, "GetCurrentState", None, None, Gio.DBusCallFlags.NONE, 5000, None).unpack()


wanted = float(sys.argv[1])
serial, monitors, _logical, _properties = state()
(connector, _vendor, _product, _serial), modes, _monitor_properties = monitors[0]
mode = next((m for m in modes if m[6].get("is-current")), modes[0])
mode_id, width, height, _refresh, _preferred, scales, _mode_properties = mode
scale = min(scales, key=lambda s: abs(s - wanted))
if abs(scale - wanted) > 0.01:
    print(f"scale.py: {wanted} isn't on offer for {width}x{height} (only {[round(s, 3) for s in scales]}); "
          f"using {scale:.3f}", file=sys.stderr)
config = GLib.Variant("(uua(iiduba(ssa{sv}))a{sv})",
                      (serial, TEMPORARY, [(0, 0, scale, 0, True, [(connector, mode_id, {})])], {}))
bus.call_sync(NAME, PATH, NAME, "ApplyMonitorsConfig", config, None, Gio.DBusCallFlags.NONE, 5000, None)
_serial, _monitors, logical, _properties = state()
print(f"monitor {connector} {width}x{height} at scale {logical[0][2]:.3f}", flush=True)
