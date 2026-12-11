# -*- coding: utf-8 -*-
#############################################################################
#
#    Cyllo Pvt. Ltd.
#
#    Copyright (C) 2026-TODAY Cyllo(<https://www.cyllo.com>)
#    Author: Cyllo(<https://www.cyllo.com>)
#
#    You can modify it under the terms of the GNU LESSER
#    GENERAL PUBLIC LICENSE (LGPL v3), Version 3.
#
#    This program is distributed in the hope that it will be useful,
#    but WITHOUT ANY WARRANTY; without even the implied warranty of
#    MERCHANTABILITY or FITNESS FOR A PARTICULAR PURPOSE.  See the
#    GNU LESSER GENERAL PUBLIC LICENSE (LGPL v3) for more details.
#
#    You should have received a copy of the GNU LESSER GENERAL PUBLIC LICENSE
#    (LGPL v3) along with this program.
#    If not, see <http://www.gnu.org/licenses/>.
#
#############################################################################
"""Device Manager — discovers and manages IoT hardware drivers.

Loads drivers from two folders:
  drivers/        — built-in drivers (shipped with the server)
  custom_drivers/ — user-uploaded drivers (pushed from Cyllo UI)

Custom drivers load AFTER built-ins. A custom driver with the same
DRIVER_NAME as a built-in overrides it — enabling users to patch
existing behaviour without modifying server files.

Syntax errors or import failures in any single driver are caught and
logged — the rest of the drivers load normally.
"""
import logging, threading, importlib.util, pkgutil, sys
from pathlib import Path

logger = logging.getLogger("device_manager")


class DeviceManager:
    def __init__(self):
        self._devices = {}
        self._drivers = {}
        self._lock    = threading.RLock()
        self._event_callback = None

    def set_event_callback(self, cb):
        self._event_callback = cb

    def start(self):
        self._load_drivers()
        self.scan_devices()

    def stop(self):
        with self._lock:
            for dev in self._devices.values():
                try: dev.disconnect()
                except Exception: pass

    def _emit(self, event):
        if self._event_callback:
            try: self._event_callback(event)
            except Exception as e: logger.error(f"Event callback: {e}")

    def _load_drivers(self):
        base     = Path(__file__).parent
        built_in = base / "drivers"
        custom   = base / "custom_drivers"

        # Always ensure custom_drivers folder exists
        custom.mkdir(exist_ok=True)

        # Built-ins first, then custom (custom can override built-ins)
        self._load_from_folder(built_in, is_custom=False)
        self._load_from_folder(custom,   is_custom=True)

        logger.info(
            f"Drivers ready — {len(self._drivers)} active: {list(self._drivers.keys())}"
        )

    def _load_from_folder(self, folder: Path, is_custom: bool):
        if not folder.exists():
            return
        label = "custom" if is_custom else "built-in"

        # Make both the folder and server root importable so drivers can use
        # `from base_driver import BaseDriver` or `from drivers.base_driver import BaseDriver`
        for p in (str(folder), str(folder.parent)):
            if p not in sys.path:
                sys.path.insert(0, p)

        for finder, name, _ in pkgutil.iter_modules([str(folder)]):
            if name.startswith("_"):
                continue
            try:
                spec = finder.find_spec(name)
                mod  = importlib.util.module_from_spec(spec)
                spec.loader.exec_module(mod)

                classes = []
                if hasattr(mod, "DRIVER_CLASSES"):
                    classes = list(mod.DRIVER_CLASSES)
                elif hasattr(mod, "DRIVER_CLASS"):
                    classes = [mod.DRIVER_CLASS]

                if not classes:
                    logger.warning(f"[{label}] '{name}': no DRIVER_CLASS/DRIVER_CLASSES — skipped")
                    continue

                for cls in classes:
                    if not hasattr(cls, "DRIVER_NAME"):
                        logger.warning(f"[{label}] class {cls} in '{name}': missing DRIVER_NAME — skipped")
                        continue

                    if cls.DRIVER_NAME in self._drivers:
                        if is_custom:
                            logger.warning(
                                f"[custom] '{name}' overrides built-in driver '{cls.DRIVER_NAME}'"
                            )
                            # Custom override: replace the entry
                        else:
                            logger.warning(
                                f"[built-in] duplicate DRIVER_NAME '{cls.DRIVER_NAME}' in '{name}' — "
                                f"keeping first loaded, skipping duplicate"
                            )
                            continue

                    self._drivers[cls.DRIVER_NAME] = cls
                    logger.info(f"[{label}] Loaded: {cls.DRIVER_NAME}")

            except SyntaxError as e:
                logger.error(
                    f"[{label}] '{name}': syntax error on line {e.lineno}: {e.msg} — "
                    f"driver skipped, server unaffected"
                )
            except Exception as e:
                logger.warning(f"[{label}] '{name}': failed to load — {e}")

    def scan_devices(self):
        changes, current = [], set()
        for cls in self._drivers.values():
            try:
                found = cls.discover()
            except Exception as e:
                logger.debug(f"{cls.DRIVER_NAME} discover: {e}")
                continue
            for info in found:
                ident = info.get("identifier")
                if not ident: continue
                current.add(ident)
                with self._lock:
                    if ident not in self._devices:
                        try:
                            inst = cls(info)
                            inst._event_callback = self._emit
                            if hasattr(inst, "set_event_callback"):
                                inst.set_event_callback(self._emit)
                            inst.connect()
                            self._devices[ident] = inst
                            logger.info(f"Connected: {ident}")
                            changes.append({"type": "device_connected", "device": inst.to_dict()})
                        except Exception as e:
                            logger.warning(f"Init {ident}: {e}")

        with self._lock:
            missing = set(self._devices) - current
            for ident in missing:
                dev = self._devices[ident]
                miss = getattr(dev, "_miss_count", 0) + 1
                dev._miss_count = miss
                if miss >= 3:
                    dev = self._devices.pop(ident)
                    dev._miss_count = 0
                    try: dev.disconnect()
                    except Exception: pass
                    logger.info(f"Disconnected after {miss} missed scans: {ident}")
                    changes.append({"type": "device_disconnected", "identifier": ident})
                else:
                    logger.debug(f"Device missed scan {miss}/3: {ident}")
            for ident in list(current):
                dev = self._devices.get(ident)
                if dev is not None:
                    dev._miss_count = 0
        return changes

    def get_all_devices(self):
        with self._lock:
            return {k: v.to_dict() for k, v in self._devices.items()}

    def get_devices_summary(self):
        with self._lock:
            return [v.to_dict() for v in self._devices.values()]

    def get_devices_by_type(self, dtype):
        with self._lock:
            return {k: v.to_dict() for k, v in self._devices.items() if v.DEVICE_TYPE == dtype}

    def execute_action(self, ident, action, data):
        if not ident:
            with self._lock:
                for dev in self._devices.values():
                    if hasattr(dev, f"action_{action}"):
                        ident = dev.identifier; break
            if not ident:
                return {"status": "error", "message": "No suitable device"}

        with self._lock:
            device = self._devices.get(ident)
        if not device:
            return {"status": "error", "message": f"Device not found: {ident}"}

        method = getattr(device, f"action_{action}", None)
        if not method:
            return {"status": "error", "message": f"Action '{action}' not supported"}
        try:
            result = method(data)
            self._emit({"type": "action_executed", "device": ident, "action": action, "result": result})
            return result
        except Exception as e:
            logger.error(f"Action {action} on {ident}: {e}")
            return {"status": "error", "message": str(e)}

    def list_drivers(self):
        """Return info on all loaded drivers — used by /drivers/list endpoint."""
        base         = Path(__file__).parent
        custom       = base / "custom_drivers"
        custom_names = {f.stem for f in custom.glob("*.py") if not f.name.startswith("_")}
        return [
            {
                "driver_name": name,
                "device_type": cls.DEVICE_TYPE,
                "is_custom":   name in custom_names,
                "actions":     getattr(cls, "SUPPORTED_ACTIONS", []),
            }
            for name, cls in self._drivers.items()
        ]
