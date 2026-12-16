#!/usr/bin/env python3
"""Per-keyboard layout rules for the Omarchy bar widget.

Hyprland knows every keyboard separately, so each one can keep its own layout.
This helper lists the real keyboards (cross-referencing /proc/bus/input/devices
so vendor hotkey blocks and virtual devices stay out), stores the rule for each
keyboard in ~/.config/omarchy/kb-autolayout.json and applies it live with
`hyprctl eval 'hl.device({...})'` (Hyprland 0.57 Lua config).

Commands:
  sync                     apply the saved rules and print status JSON
  set <base> <layout> <variant>   save a rule for a keyboard and apply it
  forget <base>            drop a keyboard's rule
  set-auto <on|off>        turn automatic application on or off
"""

import json
import os
import re
import subprocess
import sys

CONFIG_PATH = os.path.expanduser("~/.config/omarchy/kb-autolayout.json")

# Hyprland reports vendor hotkey blocks, HID consumer controls and virtual
# keyboards as keyboards too. None of them are typed on, so they stay out of
# the picker and never get a layout of their own.
UNTYPED_NAME = re.compile(
    r"^(hl-virtual-keyboard|power-button|sleep-button|lid-switch|video-bus)"
    r"|(-wmi-hotkeys|-wireless-radio-control)(-\d+)?$"
    r"|(virtual-device|virtual-keyboard)$"
)

# Hardware entries in /proc/bus/input/devices that carry a kbd handler without
# being a keyboard anyone types letters on.
NOT_KEYBOARD_HW = re.compile(
    r"(consumer control|system control|wireless radio|wmi hotkeys|power button"
    r"|sleep button|lid switch|video bus|virtual|headphone|headset|jack"
    r"|smc power|lid events|touchpad|mouse|buttons)",
    re.I,
)

# Words a hardware name ends with that say nothing about which keyboard it is.
HW_SUFFIX = re.compile(
    r"(?:\b(?:consumer|system)\s+control\b|\bkeyboard\b|\bkbd\b|\bkeypad\b|\bkeys\b)\s*$",
    re.I,
)

SAFE_NAME = re.compile(r"^[A-Za-z0-9._:/-]+$")
SAFE_XKB = re.compile(r"^[A-Za-z0-9_-]*$")

LAYOUT_FULL = {
    ("br", "abnt2"): "Português (Brasil) ABNT2",
    ("br", ""): "Português (Brasil)",
    ("us", "intl"): "Inglês (EUA) Internacional",
    ("us", ""): "Inglês (EUA)",
    ("pt", ""): "Português (Portugal)",
    ("es", ""): "Espanhol",
}


def short_label(layout, variant):
    if layout == "us" and variant == "intl":
        return "US-INT"
    if layout == "br":
        return "BR"
    if not layout:
        return "?"
    label = layout.upper()
    if variant:
        label += "-" + variant.split("_")[0].upper()[:3]
    return label[:7]


def sanitize(name):
    return re.sub(r"[^a-z0-9.-]+", "-", name.lower()).strip("-")


def base_of(hw_name):
    return sanitize(HW_SUFFIX.sub("", hw_name.strip()))


def pretty(name):
    out = []
    for part in name.split():
        if part == part.upper():
            out.append(part)
        else:
            out.append(part[0].upper() + part[1:])
    return " ".join(out)


def load_config():
    try:
        with open(CONFIG_PATH) as handle:
            data = json.load(handle)
    except (OSError, ValueError):
        data = {}
    if not isinstance(data, dict):
        data = {}
    if not isinstance(data.get("devices"), dict):
        data["devices"] = {}
    if not isinstance(data.get("auto"), bool):
        data["auto"] = True
    return data


def save_config(cfg):
    tmp = CONFIG_PATH + ".tmp"
    with open(tmp, "w") as handle:
        json.dump(cfg, handle, indent=2, ensure_ascii=False)
        handle.write("\n")
    os.replace(tmp, CONFIG_PATH)


def read_hypr_keyboards():
    try:
        out = subprocess.run(
            ["hyprctl", "-j", "devices"], capture_output=True, text=True, timeout=5, check=True
        ).stdout
        data = json.loads(out or "{}")
    except Exception:
        return []
    keyboards = []
    for kb in data.get("keyboards", []) or []:
        name = str(kb.get("name") or "")
        if not name or UNTYPED_NAME.search(name):
            continue
        keyboards.append(kb)
    return keyboards


def read_hw_keyboards():
    """Hardware keyboards from /proc/bus/input/devices, keyed by sanitized name."""
    result = {}
    try:
        with open("/proc/bus/input/devices") as handle:
            blocks = handle.read().split("\n\n")
    except OSError:
        return result
    for block in blocks:
        name = None
        handlers = []
        for line in block.splitlines():
            if line.startswith("N: Name="):
                name = line.split("=", 1)[1].strip().strip('"')
            elif line.startswith("H: Handlers="):
                handlers = line.split("=", 1)[1].split()
        if not name or "kbd" not in handlers:
            continue
        if NOT_KEYBOARD_HW.search(name):
            continue
        result[sanitize(name)] = name
    return result


def collect(keyboards):
    hw_by_san = read_hw_keyboards()
    groups = {}
    for kb in keyboards:
        name = str(kb.get("name") or "")
        hw = hw_by_san.get(name)
        if hw is None:
            # Consumer/system-control interfaces of a keyboard arrive with the
            # keyboard's name as a prefix and belong to it.
            for key, value in sorted(hw_by_san.items(), key=lambda item: -len(item[0])):
                if name.startswith(key + "-"):
                    hw = value
                    break
        if hw is not None:
            base = base_of(hw)
            display = pretty(hw)
        else:
            # No /proc entry (weird platform or virtual keyboard): keep it only
            # when its name still reads like a real keyboard.
            if not re.search(r"(keyboard|kbd|keychron|logitech|corne|keys)$", name):
                continue
            base = sanitize(HW_SUFFIX.sub("", name.replace("-", " ")))
            display = pretty(name.replace("-", " "))

        group = groups.setdefault(base, {"base": base, "name": display, "names": [], "raw": []})
        group["names"].append(name)
        group["raw"].append(kb)

    return groups


def apply_rules(cfg, groups):
    errors = []
    applied = []
    if not cfg.get("auto", True):
        return applied, errors
    for base, group in groups.items():
        rule = cfg["devices"].get(base)
        if not isinstance(rule, dict) or not rule.get("layout"):
            continue
        layout = str(rule.get("layout") or "")
        variant = str(rule.get("variant") or "")
        if not SAFE_XKB.match(layout) or not SAFE_XKB.match(variant):
            errors.append("invalid rule for " + base)
            continue
        if all(str(kb.get("layout") or "") == layout and str(kb.get("variant") or "") == variant
               for kb in group["raw"]):
            continue
        for name in group["names"]:
            if not SAFE_NAME.match(name):
                errors.append("unsafe device name: " + name)
                continue
            lua = 'hl.device({ name = "%s", kb_layout = "%s", kb_variant = "%s" })' % (
                name, layout, variant)
            try:
                res = subprocess.run(["hyprctl", "eval", lua], capture_output=True, text=True, timeout=5)
                if res.returncode != 0 or "ok" not in (res.stdout + res.stderr).lower():
                    errors.append("eval failed for " + name + ": " + (res.stdout + res.stderr).strip())
            except Exception as exc:
                errors.append("eval failed for %s: %s" % (name, exc))
        applied.append(base)
    return applied, errors


def status():
    cfg = load_config()
    keyboards = read_hypr_keyboards()
    groups = collect(keyboards)
    applied, errors = apply_rules(cfg, groups)
    if applied:
        keyboards = read_hypr_keyboards()
        groups = collect(keyboards)

    devices = []
    for base, group in groups.items():
        rep = group["raw"][0]
        cur_layout = str(rep.get("layout") or "")
        cur_variant = str(rep.get("variant") or "")
        rule = cfg["devices"].get(base)
        rule = rule if isinstance(rule, dict) and rule.get("layout") else None
        keymap = str(rep.get("active_keymap") or "")
        devices.append({
            "base": base,
            "name": group["name"],
            "names": group["names"],
            "layout": cur_layout,
            "variant": cur_variant,
            "keymap": keymap,
            "label": short_label(cur_layout, cur_variant),
            "fullLabel": LAYOUT_FULL.get((cur_layout, cur_variant), keymap or cur_layout),
            "rule": rule,
            "mapped": rule is not None,
            # Hyprland flags the keyboard it considers active; it follows the
            # last keyboard typed on, so it says which layout is being used.
            "main": any(bool(kb.get("main")) for kb in group["raw"]),
        })

    return {
        "auto": cfg["auto"],
        "devices": devices,
        "applied": applied,
        "errors": errors,
    }


def main(argv):
    command = argv[1] if len(argv) > 1 else "sync"

    if command == "set" and len(argv) >= 4:
        base = argv[2]
        layout = argv[3]
        variant = argv[4] if len(argv) > 4 else ""
        if not re.match(r"^[a-z0-9._-]+$", base) or not SAFE_XKB.match(layout) or not SAFE_XKB.match(variant):
            print(json.dumps({"errors": ["invalid arguments"]}))
            return 2
        cfg = load_config()
        if layout:
            cfg["devices"][base] = {"layout": layout, "variant": variant}
        else:
            cfg["devices"].pop(base, None)
        save_config(cfg)

    elif command == "forget" and len(argv) >= 3:
        cfg = load_config()
        cfg["devices"].pop(argv[2], None)
        save_config(cfg)

    elif command == "set-auto" and len(argv) >= 3:
        cfg = load_config()
        cfg["auto"] = argv[2].lower() in ("on", "true", "1", "yes")
        save_config(cfg)

    elif command not in ("sync", "status"):
        print(json.dumps({"errors": ["unknown command: " + command]}))
        return 2

    print(json.dumps(status(), ensure_ascii=False))
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
