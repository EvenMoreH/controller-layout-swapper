# Controller Layout Swapper

A Linux tool that reads a physical gamepad, applies input swaps (for example left stick ↔ right stick, or a
trigger ↔ a bumper), and sends the result to a virtual Xbox 360 pad that games use. The swaps are turned on and
off while the game runs, so one controller can be shared between a player using a swapped layout and a player
using the default layout.

## Requirements

- Linux with evdev and uinput
- [uv](https://docs.astral.sh/uv/); it installs Python 3.12 or newer when the system has none
- `git`, for installing and updating from the repository
- x86_64: glibc 2.34 or newer (for example Ubuntu 22.04, Debian 12, Fedora 35 and later) or musl 1.2 or
  newer. Other processors: a C compiler and the kernel headers, to build `evdev`
- Read access to the controller's `/dev/input/event*` node and read/write access to `/dev/uinput` (see
  [Permissions](#permissions))
- Optional: Konsole, for window presets (see [Window presets](#window-presets))

## Installation

Install uv with its installer or the distribution package (see the uv documentation), for example:

```sh
curl -LsSf https://astral.sh/uv/install.sh | sh
```

Install the tool:

```sh
uv tool install git+https://github.com/EvenMoreH/controller-layout-swapper.git
```

The command `controller-layout-swapper` is placed in `~/.local/bin`. When that directory is not on `PATH`,
`uv tool update-shell` adds it; the change applies in terminals opened afterwards.

Start the tool in a terminal:

```sh
controller-layout-swapper
```

The first start adds **Controller Layout Swapper** to the application menu (see [Menu entry](#menu-entry)).
From then on the tool also starts from the menu.

| Task | Command |
|---|---|
| update | Shift + `u` in the tool, or `uv tool upgrade controller-layout-swapper` (see [Update](#update)) |
| installed version | `controller-layout-swapper --version` |
| uninstall | `controller-layout-swapper --remove-launcher`, then `uv tool uninstall controller-layout-swapper` |

In a copy of the repository, `uv run controller-layout-swapper` starts the tool without installing it.

### Update

In the tool, press Shift + `u`. A prompt shows the installed version; `y` closes the tool and runs
`uv tool upgrade controller-layout-swapper` in the same terminal, `n` or Esc goes back. The game loses the
virtual pad until the tool runs again. After the output of uv, `Press Enter to start the tool again.` appears:
Enter starts the tool with the same options; Ctrl+C ends it. When uv fails or is not found, the message stays
above that line and Enter starts the version that is installed. Shift + `u` works in an installation made with
`uv tool install`; in a copy of the repository it shows a message instead.

Without the tool running, the same update is:

```sh
uv tool upgrade controller-layout-swapper
```

It installs the latest version from the repository, or prints `Nothing to upgrade` when the installed one is
the latest. Profiles, `settings.toml` and the menu entry stay. A tool that runs during the update keeps the
version it started with until it is started again. An installed version without this key is updated with
this command.

`controller-layout-swapper --version` prints the version and the commit it was installed from, for example
`controller-layout-swapper 0.2.0 (d3473b8)`. Each version has a release with its changes on
[GitHub](https://github.com/EvenMoreH/controller-layout-swapper/releases).

## Usage

```sh
controller-layout-swapper [--profile PATH] [--device PATH | --name TEXT] [--no-notify]
controller-layout-swapper --list-devices [--name TEXT]
controller-layout-swapper --open-window [NAME] [--profile PATH] [--device PATH | --name TEXT] [--no-notify]
controller-layout-swapper --remove-launcher
controller-layout-swapper --version
```

| Option | Effect |
|---|---|
| `--profile PATH` | profile file; default: the default profile of the profile directory (see [Profiles](#profiles)) |
| `--device PATH` | event node of the physical pad, for example `/dev/input/event26`; default: the first connected pad with an Xbox 360 layout |
| `--name TEXT` | the first connected pad whose name contains `TEXT`, ignoring case, for example `--name 8bitdo` |
| `--list-devices` | print the connected pads (`<path>  <vendor>:<product>  <name>`) and exit; with `--name`, only the matching ones |
| `--no-notify` | no desktop notifications |
| `--open-window [NAME]` | open Konsole with window preset `NAME`, or the default preset, and the tool in it (see [Window presets](#window-presets)); no terminal needed |
| `--remove-launcher` | delete the menu entry, keep the tool from adding it again, and exit (see [Menu entry](#menu-entry)) |
| `--version` | print the version and the commit it was installed from, and exit |

The tool needs a terminal: without one on standard input and output it exits with status 2.

Event node numbers can change when a controller reconnects. `--name` finds the pad by name on every
reconnect.

The tool grabs the physical pad, so only the tool receives its input, and creates a virtual Xbox 360 pad
(`045e:028e`, name `Microsoft X-Box 360 pad`) for the game. When the controller disconnects, the virtual pad
stays and the tool reconnects when the controller is back. Buttons and sticks held at the moment the
controller connects reach the game at once.

Exit status: 0 after quitting, `--list-devices`, `--remove-launcher` and `--version`; 1 when the virtual pad
cannot be created, and for `--open-window` when `konsole` is not found, the Python path contains `=`, or
Konsole cannot be started; 2 for a `--profile` load error, a profile directory that cannot be created or
written, an invalid command line, no terminal, or a `--remove-launcher` error. `--open-window` replaces itself
with Konsole, so after a start the exit status is the one of Konsole.

### Screen

The screen shows the controller, the profile (name, file, `★ default`, the on-load flag, `● unsaved`), the
profile switch in large block letters, the stick speed, the trigger booster and the swaps in panels, and the
last message (`✔` done, `✖` error). The profile list, the swap editor, the booster box and the prompts open as
boxes in the middle.

| Terminal size | Layout |
|---|---|
| 80 × 22 cells or more | the panels on the left, all keys in the `Controls` panel on the right |
| 48 × 22 cells or more | the panels without the `Controls` panel, one line of keys; `?` shows all keys in a box |
| smaller | the terminal size and the size needed |

The text size is the font size of the terminal: a larger font gives fewer cells, and below 80 × 22 the compact
layout is shown. With `NO_COLOR` set to a non-empty value, the screen uses bold, dim and reverse text instead
of colors.

### Keys

| Input | Action |
|---|---|
| L3 + R3 held for `hold_ms` (default 1 s) | switch the profile on or off |
| space | switch the profile on or off |
| `1` … `9` | switch one swap on or off |
| `e` | open the swap editor (see [Swap editor](#swap-editor)) |
| `s` | switch stick speed on or off |
| `z` / `x` | left stick `factor` − 0.05 / + 0.05 |
| `c` / `v` | right stick `factor` − 0.05 / + 0.05 |
| Shift + `z` / `x` | left stick `deadzone` − 0.05 / + 0.05 |
| Shift + `c` / `v` | right stick `deadzone` − 0.05 / + 0.05 |
| `t` | switch the trigger booster on or off |
| Shift + `t` | open the booster box (see [Trigger booster](#trigger-booster)) |
| `w` | write the on-load flag, the swaps and their toggles, the stick speed and the trigger booster into the profile file |
| `r` | reload the profile file |
| `o` | switch the on-load flag of the profile on or off |
| `p` | open the profile list |
| `?` | show all keys in a box; Esc or `?` closes it |
| Shift + `w` | save the window as a window preset (see [Window presets](#window-presets)) |
| Shift + `u` | update the tool (see [Update](#update)) |
| Shift + `q`, Ctrl+C | quit |

The `Controls` panel and the `?` box list the keys pressed with Shift below the line `with Shift`.

`w` writes the current state of the tool into the profile file, so the next load begins with it: the on-load
flag (`enabled`), the swaps of the swap editor with their toggles (`swaps`, `swaps[].enabled`), the stick
speed (`speed.enabled`, and `factor` and `deadzone` of both sticks) and the trigger booster (`booster.enabled`,
and `full_at` of both triggers). Comments and all other content of the file stay; missing keys and `[speed]`
and `[booster]` tables are added. Nothing is written, and the error is shown, when the file
is missing, is not a valid profile, or its swaps changed since the profile was loaded or written (labels and
their order; `r` loads them).

`r` reads the profile file again and applies it while the virtual pad stays; the profile switch keeps its
current state. When the file has an error, the previous profile stays and the error is shown.

The on-load flag (`enabled` in the profile file) is the state of the profile switch when the profile is
loaded: at start and when the profile list loads it. `o` changes the flag, not the current switch state.

### Swap editor

`e` opens the swaps of the active profile in a box: the number, the toggle (`■` on, `□` off), the label and the
pair of each swap.

| Key | Action |
|---|---|
| ↑ / ↓ | move the selection |
| `n` | new swap: choose the first control and press Enter, then the second control and Enter; Esc goes back one step |
| `r` | rename the selected swap: edit the label, Enter renames it, Esc goes back |
| `x`, Delete | delete the selected swap: `y` confirms, Esc goes back |
| ← / → | threshold of the selected trigger-as-button entry − 0.05 / + 0.05 (see [Trigger as button](#trigger-as-button)) |
| Esc, `e` | close the editor |

- The second list shows the controls that make a pair with the first one (see the pairs in
  [Profile file](#profile-file)) and are not already swapped with it. For LT and RT it ends with
  `As button`, which adds a trigger-as-button entry, while that trigger has none.
- A new swap is added at the end and switched on; swaps that share a control with it are switched off. Its
  label is `<first> / <second>`, for example `LB / RT`, `Sticks` for the stick swap, or `RT button` for a
  trigger-as-button entry; ` 2`, ` 3`, … is added when the label is taken. A profile holds at most 9 swaps,
  trigger-as-button entries included.
- A label has up to 40 characters, and two swaps cannot have the same label.
- Changes apply at once, also in the game, and `● unsaved` shows until `w` writes the swaps into the profile
  file. `r` and loading another profile drop the changes; loading another profile asks first. The swaps kept
  in the file keep their comments; a deleted swap is removed with its lines.

### Profiles

Profiles are the `*.toml` files in `$XDG_CONFIG_HOME/controller-layout-swapper/profiles/`
(`~/.config/...`). `settings.toml` in `$XDG_CONFIG_HOME/controller-layout-swapper/` names the default
profile, which the tool loads at start:

```toml
default_profile = "one-hand-right.toml"
```

On a start without `--profile` and without profiles, `profile.toml` of earlier versions is moved from
`$XDG_CONFIG_HOME/controller-layout-swapper/` into `profiles/`; without it, the default profile is written to
`profiles/one-hand-right.toml`. The moved or written file becomes the default profile when none is set. When
the default profile is not set, is missing or has an error, the tool starts without a profile (input passes
unchanged, the switch is off), shows the error and opens the profile list. With `--profile PATH`, the tool
starts with that file.

Profile list (`p`):

| Key | Action |
|---|---|
| ↑ / ↓ | move the selection |
| Enter | load the selected profile |
| `d` | set the selected profile as the default profile |
| `n` | new profile: type the name, Enter creates it, Esc goes back |
| `r` | rename the selected profile: edit the name, Enter renames it, Esc goes back |
| `x`, Delete | move the selected profile to the trash: `y` confirms, Esc goes back |
| Esc, `p` | close the list |

The list shows each file with its `name`; a file with an error is listed with the error and cannot be
loaded. While the list is open, the other keys do nothing; the controller and the L3 + R3 combination work.

- Loading a profile is a switch: the swaps, stick speed, trigger booster and the profile switch (by its
  on-load flag) come from the file. With unsaved changes (on-load flag, swaps, swap toggles, stick speed or
  trigger booster different from the file as last loaded or saved; the screen shows `● unsaved`), a prompt
  asks first: `w` saves and loads, `n`
  discards the changes and loads, Esc goes back.
- A new profile is a copy of the active profile file with the new name and the current on-load flag, swaps,
  swap toggles, stick speed and trigger booster; comments stay. The active profile file is not changed. Without an active profile,
  the new file is the built-in profile (the one written to `one-hand-right.toml`) with the new name. The new
  profile becomes the active one.
- The file name comes from the name: lower case, accents removed (`Zażółć gęślą` → `zazolc-gesla.toml`),
  other characters replaced by `-`; `-2`, `-3`, … is added when the file exists. Rename changes `name` in the
  file and the file name; the default profile setting follows the file.
- The trash is `$XDG_DATA_HOME/Trash` (`~/.local/share/Trash`), the one desktop file managers use. The active
  profile cannot be deleted. Deleting the default profile clears the default.

Each profile switch shows a desktop notification (`notify-send`). Every switch releases all buttons and
centers all axes of the virtual pad. A button or axis held during a switch has no effect until it is released
or returns to the center.

### Profile file

```toml
name = "One-hand (right)"
enabled = true            # on-load flag: profile switch when the profile is loaded

[chord]
hold_ms = 1000            # 200 to 5000

[trigger]
press = 0.5               # trigger as a button: pressed at 50 % or more
release = 0.4             # released below 40 %

[[swaps]]
label = "Sticks"
pair = ["left_stick", "right_stick"]
enabled = true

[[swaps]]
label = "LT / RB"
pair = ["lt", "rb"]
enabled = true

[[swaps]]
label = "RT button"
as_button = "rt"          # lt or rt: the trigger acts as a button
threshold = 0.1           # 0.05 to 0.95
enabled = true

[speed]
enabled = true            # stick speed on start

[speed.left_stick]
factor = 1.0              # 0.1 to 2.0
deadzone = 0.0            # 0 or more, less than 1

[speed.right_stick]
factor = 0.3
deadzone = 0.35

[booster]
enabled = false           # trigger booster on start

[booster.lt]
full_at = 1.0             # 0.1 to 1.0

[booster.rt]
full_at = 0.5
```

Controls: `a`, `b`, `x`, `y`, `lb`, `rb`, `back`, `start`, `guide`, `l3`, `r3`, `lt`, `rt`, `left_stick`,
`right_stick`.

| Pair | Effect |
|---|---|
| two buttons | each button acts as the other |
| `lt` and `rt` | the triggers exchange values |
| `left_stick` and `right_stick` | the sticks exchange axes and clicks (`l3` ↔ `r3`) |
| a trigger and a button | the trigger acts as the button (by the `press` / `release` thresholds); the button acts as the trigger fully pressed |

A swap has either `pair` or `as_button` (see [Trigger as button](#trigger-as-button)). A profile holds at
most 9 swaps. Only one enabled swap may use a given control; switching a swap on in the tool switches off the
swaps that share a control with it. The L3 + R3 combination always reads the physical
buttons and is not sent to the game.

### Stick speed

Stick speed scales the sticks the game receives, for games without a camera or cursor speed setting. It has
its own on/off switch (`speed.enabled`, key `s`), independent of the profile switch. Without a `[speed]`
section, stick speed is off and both sticks use `factor = 1.0`, `deadzone = 0.0` (no change).

- `deadzone`: the dead zone of the game, as a fraction of the stick range (XInput recommends about 0.24 for
  the left and 0.27 for the right stick; games can use more). With a value above 0, the first 5 % of physical
  deflection rises up to the dead zone, so the game reacts to small movements.
- `factor`: the share of the stick range above `deadzone` that full deflection reaches. Full deflection gives
  `deadzone + factor × (1 − deadzone)` of the stick range. When `deadzone` matches the game's dead zone and the
  game's speed follows the deflection above it, `factor = 0.3` gives about 30 % of the game's full speed.
  Above `1.0` the full output is reached before full deflection; the game's own maximum stays the same.
- With `deadzone = 0.0`, full deflection gives `factor` of the stick range. A `factor` at or below the game's
  dead zone gives no response in the game.

Finding the game's dead zone while the game runs:

1. Switch stick speed on (`s`) with `factor = 1.0` and `deadzone = 0.0`.
2. Raise the dead zone of the stick (`X` for the left, `V` for the right stick) step by step, each time
   touching the stick lightly. The smallest value at which a light touch moves the game is the game's dead
   zone. One step higher makes a light touch start at a noticeable speed.
3. Lower `factor` (`z` or `c`) to the wanted speed.
4. Press `w` to write the values into the profile file.

The values belong to the game's sticks: with the `left_stick` / `right_stick` swap active, the physical left
stick moves the game's right stick with the `right_stick` values. The direction of the stick is kept.

### Trigger as button

A trigger-as-button entry makes a game trigger act as a button: as soon as the trigger is pressed a little,
the game receives it fully pressed. It is an entry of the swap list (`as_button = "lt"` or `"rt"`), switched
on and off with `1` … `9` like a swap and applied only while the profile is on.

- The game trigger is fully pressed from `threshold` of the trigger travel (default 0.1, 10 %) and released
  below half of it; in between it stays as it is, so a trigger held near the threshold does not flicker.
- In the swap editor: `n`, the trigger, `As button` adds the entry with `threshold = 0.1`; ← / → change the
  threshold of the selected entry by 0.05, from 0.05 to 0.95. The editor shows the entry as
  `RT as button, 10%`.
- The entry acts on the game's trigger, whichever control drives it, so it combines with the swaps of that
  trigger: with the `lt` / `rt` swap on, an `rt` entry makes the physical LT a button for the game's RT. A
  button swapped with the trigger already gives full or nothing.
- With the trigger booster on, the entry still gives only full or nothing; its threshold compares the trigger
  value before the booster.
- Only one enabled entry per trigger.

### Trigger booster

The trigger booster makes a trigger reach full output before it is fully pressed, for players who cannot hold
a trigger all the way down (full throttle in a racing game). Each trigger has a value `full_at`, the share of
the trigger travel at which the game receives the trigger fully pressed; below it the output rises in
proportion. With `full_at = 0.5`, a trigger pressed 25 % gives 50 % and a trigger pressed halfway or more
gives 100 %.

The booster has its own on/off switch (`booster.enabled`, key `t`), independent of the profile switch.
Without a `[booster]` section, the booster is off and both triggers use `full_at = 1.0` (no change).

Shift + `t` opens the booster box:

| Key | Action |
|---|---|
| ↑ / ↓ | select LT or RT |
| ← / → | `full_at` of the selected trigger − 0.05 / + 0.05, from 0.1 to 1.0 |
| `t` | switch the booster on or off |
| Esc, Shift + `t` | close the box |

Changes apply at once, also to a trigger held down; `w` writes them into the profile file. The values belong
to the game's triggers: with the `lt` / `rt` swap active, the physical LT drives the game's RT with the `rt`
value. A trigger driven by a button is fully pressed or released and stays so.

### Menu entry

At start the tool writes `$XDG_DATA_HOME/applications/controller-layout-swapper.desktop`
(`~/.local/share/applications/...`) when the file is missing or has other content. The entry starts the tool
in the terminal that the desktop uses for terminal programs, with the Python of the installation started
last. A desktop notification shows when the entry is added or cannot be written (not with `--no-notify`).
Menus hide the entry when that Python no longer exists.

When `konsole` is on `PATH`, the entry runs `--open-window` instead: it opens Konsole with the default window
preset, and has one action per preset (in KDE Plasma, right-click the entry). Saving a preset writes the entry
again, so the actions follow the presets.

`--remove-launcher` deletes the entry and sets `launcher = false` in `settings.toml`, so the tool does not
add it again:

```toml
default_profile = "one-hand-right.toml"
launcher = false          # no menu entry
```

`launcher = true`, or no `launcher` line, turns the entry on again at the next start.

### Window presets

A window preset is a Konsole window for the tool with a font and a size in cells, for example a small window
for a side screen. `--open-window NAME` opens Konsole with preset `NAME` and the tool in it; without `NAME`, the
default preset. The menu entry opens the presets (see [Menu entry](#menu-entry)). Only Konsole is supported.

To make a preset:

1. Start the tool from the menu.
2. Change the font size with Ctrl+scroll and the window size with the mouse until the screen fits.
3. Press Shift + `w`. The box `Save window` shows the name, the font, the size in cells and whether the preset
   is the default.
4. Edit the name, correct the font size with ↑ / ↓ if needed, and press Enter.

| Key in `Save window` | Action |
|---|---|
| typing, Backspace | edit the name (up to 40 characters) |
| ↑ / ↓ | font size + 1 / − 1 (4 to 100) |
| Tab | make the preset the default, or not |
| Enter | save the preset into `settings.toml` |
| Esc | close the box without saving |

The font size is estimated from the cell size that Konsole reports, at start and when Shift + `w` is pressed;
the estimate can be one point off. Shift + `w` works only in a window opened with `--open-window`; elsewhere
the message line shows `Open the tool from the menu to save its window`.

Presets are tables in `settings.toml`; they can also be written by hand:

```toml
default_window = "Side screen"

[windows."Side screen"]
font = "Hack"
font_size = 13
columns = 93
rows = 27
```

| Key | Value |
|---|---|
| `windows."<name>"` | a preset; at most 9; a name has 1 to 40 characters, no control characters and no space at either end |
| `font` | optional: the font family; without it, the family of the default Konsole font |
| `font_size` | font size in points, 4 to 100 |
| `columns` | width in cells, 48 to 1000 |
| `rows` | height in cells, 20 to 1000 |
| `default_window` | optional: the default preset; without it, the first preset |

Without presets, `--open-window` opens the preset `Default`: the default Konsole font, 100 × 30 cells. The
default font is `Font` of the default Konsole profile, else the fixed font of KDE Plasma (`fixed` in
`kdeglobals`), else Hack 10.

Konsole remembers the size of a window when it closes and then ignores the size it is given. The tool keeps
the Konsole state of its windows in `$XDG_STATE_HOME/controller-layout-swapper/konsole/`
(`~/.local/state/...`) and removes the remembered size there before each start, so a preset always opens with
its size; other Konsole windows are not affected. The monitor a window opens on is decided by the window
manager.

When a preset cannot be used, a desktop notification shows the reason: a settings error opens `Default`, an
unknown `NAME` opens the default preset (`Window preset not found: <name>`), and `Konsole not found` or
`Cannot start Konsole: <reason>` ends with exit status 1.

### Permissions

The tool needs read access to the controller's `/dev/input/event*` node and read/write access to
`/dev/uinput`. On systemd systems the logged-in user gets access to gamepad event nodes through
`70-uaccess.rules`. Steam's udev rules give the same access to `/dev/uinput`. Without them, a rule such as
this one in `/etc/udev/rules.d/60-uinput.rules` gives it:

```
KERNEL=="uinput", SUBSYSTEM=="misc", TAG+="uaccess", OPTIONS+="static_node=uinput"
```

These commands write the rule and apply it; when access is still missing afterwards, logging out and in
again applies it:

```sh
echo 'KERNEL=="uinput", SUBSYSTEM=="misc", TAG+="uaccess", OPTIONS+="static_node=uinput"' | sudo tee /etc/udev/rules.d/60-uinput.rules
sudo udevadm control --reload-rules
sudo udevadm trigger --property-match=DEVNAME=/dev/uinput
```

When the virtual pad cannot be created, the tool prints these commands after the error when it has no write
access to `/dev/uinput`, and `sudo modprobe uinput` (loads the uinput kernel module) when `/dev/uinput` does
not exist.

### Games

Turn Steam Input off for a game played with the tool: in Steam, the game's Properties → Controller →
`Disable Steam Input`. The tool is tested only with Steam Input off.

SnowRunner (Proton, Steam Input disabled for the game) with the BIGBIG WON and the 8BitDo 2.4 GHz dongle uses
only the virtual pad, without launch options. With `deadzone = 0.0` the game does not respond to `factor = 0.3`
and responds to `factor = 0.4` (8BitDo dongle): its dead zone lies between 0.3 and 0.4 of the stick range.
With `deadzone = 0.35`, the game responds to `factor = 0.1`, the lowest value (BIGBIG WON dongle).

The Ascent uses only the virtual pad, and stick speed works.

A game that also reads the physical pad sees two pads. For SDL-based games, this launch option hides the
physical pads by their USB IDs (BIGBIG WON `413d:2104`, 8BitDo Ultimate 2C `2dc8:310a`) and keeps the virtual
pad:

```
SDL_GAMECONTROLLER_IGNORE_DEVICES=0x413d/0x2104,0x2dc8/0x310a %command%
```

## Development

Install the environment:

```sh
uv sync
```

Run the format check, lint, strict type check and tests:

```sh
scripts/check.sh
```

The integration tests in `tests/integration` create uinput devices: a test source pad and a virtual Xbox 360
pad. They need read/write access to `/dev/uinput`. While they run, both devices are visible to other programs.
