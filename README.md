# Keyboard Auto Layout for Omarchy

A bar widget that keeps **each keyboard on its own XKB layout** and shows the
layout of the keyboard you are typing on.

Hyprland 0.57+ gives every keyboard its own `kb_layout` / `kb_variant` through
`hl.device()`. With a saved rule per keyboard, a USB Brazilian ABNT2 keyboard
and the laptop's US keyboard both type correctly at the same time — no manual
switching between layouts.

![Clicking the bar widget opens the keyboard panel](preview.gif)

| Bar indicator | Keyboard panel |
| --- | --- |
| ![Keyboard icon with the active layout label on the bar](docs/images/bar.png) | ![Per-keyboard layout panel with presets and automatic toggle](docs/images/panel.png) |

## Install

```sh
omarchy plugin add https://github.com/marceloid/omarchy-kb-autolayout.git --enable
```

Or, once added without `--enable`:

```sh
omarchy plugin enable io.github.marceloid.kb-autolayout
omarchy bar put io.github.marceloid.kb-autolayout --after omarchy.keyboard-layout
```

The widget runs entirely inside the running Omarchy shell, so it appears on the
bar as soon as the shell picks up the new plugin — no Hyprland restart needed.
A static `hl.device({...})` entry in `~/.config/hypr/input.lua` is optional
(see below).

## Usage

- The bar shows a keyboard icon and the active keyboard's layout: `BR` (Brazil
  ABNT2), `US-INT` (US International), `US`, etc.
- **Click** the widget to open the panel. It lists every real keyboard found
  and a row of layout presets for each:

  | Preset | XKB layout | Variant |
  | --- | --- | --- |
  | BR ABNT2 | `br` | `abnt2` |
  | US INTL | `us` | `intl` |
  | US | `us` | — |
  | PT | `pt` | — |
  | ES | `es` | — |

  Picking a preset saves it as that keyboard's rule and applies it immediately.
- A brand-new keyboard has no rule yet: it uses Hyprland's global layout and
  the panel marks it *no rule yet*. Pick a preset once and it stays automatic
  for that keyboard from then on (across reboots and replugs).
- The button at the bottom toggles automatic application on or off.
- **Right-click** the widget forces a fresh reading.

## How it works

- The helper (`kb-autolayout.py`) reads the keyboards from `hyprctl -j devices`
  and matches them against `/proc/bus/input/devices` so vendor hotkey blocks,
  HID consumer controls and virtual keyboards (e.g. Espanso's virtual device)
  are left alone and never get a layout of their own.
- Rules are stored in `~/.config/omarchy/kb-autolayout.json` (kept outside the
  plugin folder so saving a rule does not reload the plugin):

  ```json
  {
    "auto": true,
    "devices": {
      "dell-kb216-wired": { "layout": "br", "variant": "abnt2" },
      "apple-mtp": { "layout": "us", "variant": "intl" }
    }
  }
  ```

  The key is the keyboard's base name: its hardware name lowercased, with
  non-alphanumerics folded to `-` and the trailing `keyboard` / `consumer
  control` / `system control` suffix dropped. A rule is applied to every
  Hyprland interface of that keyboard so they stay in lockstep.
- Rules are applied live with
  `hyprctl eval 'hl.device({ name = "...", kb_layout = "...", kb_variant = "..." })'`
  and re-applied when a device is added or removed (`InputDevices.changed`),
  when Hyprland reloads its config (`configreloaded`) and when the shell starts.
- The label follows Hyprland's active-keyboard flag (`main`), which moves to the
  last keyboard typed on, and the `activelayout` event.
- Refresh events are coalesced into a single pending sync and user picks run
  ahead of any pending refresh; distinct pending user actions are kept in a
  small ordered queue, with only a newer change to the same setting replacing
  the older one. Each helper run is bounded (2 s per `hyprctl` call, 5 s
  overall) so a stuck compositor call cannot leave the widget queued
  indefinitely.
- Config writes are atomic (uniquely named sibling temporary file + rename) and
  serialised with a lock file, so concurrent helper runs cannot lose a rule.

### Optional static config

A rule saved through the panel survives reboots because the widget re-applies it
at shell start. To have the right layout from the very first keystroke after
login (before the shell finishes loading), also add a per-device block to
`~/.config/hypr/input.lua`:

```lua
hl.device({
  name = "dell-kb216-wired-keyboard",
  kb_layout = "br",
  kb_variant = "abnt2",
})
```

Use the exact device name from `hyprctl -j devices`. Apply with
`hyprctl reload` and check `hyprctl configerrors`.

## Requirements and dependencies

- **Omarchy 4.6+** with the Hyprland Lua configuration (Hyprland 0.57+): the
  runtime switching needs `hyprctl eval` and `hl.device`.
- `python3` (standard library only — `json`, `os`, `re`, `subprocess`) and
  `hyprctl`, both already present on Omarchy.
- No extra packages, no AUR, no network access, no root privileges, no
  background daemon or service, no installer script, no remote build.

## Privacy and privileges

- Runs inside the Omarchy shell process with your user permissions, like every
  shell plugin (Omarchy plugins are unsandboxed; read the code before enabling).
- The widget runs only the local helper script and `hyprctl`:
  `hyprctl -j devices` (read), `hyprctl eval 'hl.device(...)'` (set per-device
  layout), reads `/proc/bus/input/devices`, and writes
  `~/.config/omarchy/kb-autolayout.json`.
- No network requests, no telemetry, no privileged operations.

## Limitations

- USB/HID does not report a keyboard's physical layout, so the first time a
  keyboard is seen you pick its layout once in the panel; after that it is
  automatic. A keyboard that is never configured falls back to Hyprland's
  global layout.
- Each configured keyboard is held on its single saved layout, so the built-in
  `Super + I` layout cycling does not apply to it; change layout through the
  panel instead.
- The script recognises presets above; other layouts can be written straight
  into `~/.config/omarchy/kb-autolayout.json` using standard XKB layout and
  variant names.

## Remove

```sh
omarchy plugin remove io.github.marceloid.kb-autolayout
```

Then optionally delete the saved rules and any static block added to Hyprland:

```sh
rm ~/.config/omarchy/kb-autolayout.json
```

and remove the `hl.device({...})` entries from `~/.config/hypr/input.lua`.

## Files

- `manifest.json` – plugin manifest (`bar-widget`, id `io.github.marceloid.kb-autolayout`).
- `BarWidget.qml` – bar indicator and the keyboard/layout panel.
- `kb-autolayout.py` – keyboard discovery, rule storage and live application.
- `i18n/en.json`, `i18n/pt-BR.json` – English and Portuguese (Brazil) strings.
- `preview.png` – widget on the bar.

## Development

```sh
omarchy plugin validate ~/.config/omarchy/plugins/io.github.marceloid.kb-autolayout
omarchy agent look plugin ~/.config/omarchy/plugins/io.github.marceloid.kb-autolayout
```

Helper script commands (same ones the widget uses):

```sh
~/.config/omarchy/plugins/io.github.marceloid.kb-autolayout/kb-autolayout.py sync
~/.config/omarchy/plugins/io.github.marceloid.kb-autolayout/kb-autolayout.py set dell-kb216-wired br abnt2
~/.config/omarchy/plugins/io.github.marceloid.kb-autolayout/kb-autolayout.py set-auto off
```

## License

MIT — see [LICENSE](LICENSE).
