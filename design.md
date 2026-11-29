# Design

## 1. Purpose

A Linux tool that sits between a physical gamepad and a game. It reads the physical pad, applies a set of
input swaps, and writes the result to a virtual Xbox 360 pad that the game uses. One action turns the whole
set of swaps on or off while the game is running, so one controller serves a player who needs a one-handed
layout and a player who uses the default layout.

## 2. Scope

### MVP

1. Detect one controller, grab it, create the virtual pad.
2. Swap kinds: button ↔ button, stick ↔ stick, trigger ↔ trigger, trigger ↔ button.
3. One profile file, loaded on start. Each swap in it has its own on/off toggle.
4. Master switch (profile on/off) from the TUI and from the controller chord L3 + R3 held.
5. Every state change releases all outputs of the virtual pad.
6. Desktop notification and TUI status line on master switch change.
7. Controller disconnect and reconnect without restarting the tool.
8. Device selection by event node or by name; list of connected pads.
9. Stick speed per game stick, with game dead zone compensation and its own toggle.
10. Profile reload from the TUI without removing the virtual pad.

### Out of scope

- Macros, turbo, combos, sequences.
- Keyboard and mouse emulation.
- Gyro, per-game auto-switching, cloud sync.
- Force feedback of any kind: no rumble passthrough from the game, no rumble on the physical pad.
- D-pad swaps (the D-pad is passed through unchanged).
- Saving toggle and speed changes back to the profile file.
- Multiple controllers, multiple profiles, GUI, tray icon, systemd user service.

## 3. Target hardware and environment

| Item | Value |
|---|---|
| Controllers | BIGBIG WON pad with 2.4 GHz dongle; 8BitDo pad with 2.4 GHz dongle |
| Controller mode | X-input (Xbox 360 event layout) |
| Game | SnowRunner through Proton, Steam Input disabled for the game |
| OS | Linux with evdev and uinput |
| Python | 3.12 or newer |

The vendor ID, product ID, driver, event codes, axis ranges and presence of a hidraw node for each dongle are
recorded in section 15 after the hardware probe.

## 4. Architecture

```
Physical pad (evdev, grabbed)
        │ raw evdev events
        ▼
Input adapter ── evdev code → Control, raw value → normalized value
        │ PadEvent
        ▼
Engine (pure logic) ◄── Profile, master switch, swap toggles, clock (now_ms)
        │ PadEvent
        ▼
Output adapter ── Control → evdev code
        │
        ▼
Virtual Xbox 360 pad (uinput) ──► Game

TUI (curses) ──► Engine: master toggle, swap toggles
Engine ──► Notifier (notify-send), TUI status line
```

- The engine has no I/O. It receives typed events and the current time and returns typed events.
- The adapters are the only modules that use `evdev`.
- One thread. The main loop waits on the physical device file descriptor and stdin with a 50 ms timeout and
  calls `Engine.tick(now_ms)` on every iteration.

## 5. Controls

Codes are the ones the kernel `xpad` driver reports for an Xbox 360 layout. The virtual pad uses the same codes.

### Buttons

| Control | evdev code |
|---|---|
| `a` | `BTN_A` (0x130) |
| `b` | `BTN_B` (0x131) |
| `x` | `BTN_X` (0x133) |
| `y` | `BTN_Y` (0x134) |
| `lb` | `BTN_TL` (0x136) |
| `rb` | `BTN_TR` (0x137) |
| `back` | `BTN_SELECT` (0x13a) |
| `start` | `BTN_START` (0x13b) |
| `guide` | `BTN_MODE` (0x13c) |
| `l3` | `BTN_THUMBL` (0x13d) |
| `r3` | `BTN_THUMBR` (0x13e) |

### Axes

| Control | evdev code | Virtual pad range |
|---|---|---|
| Left stick X | `ABS_X` | −32768 … 32767 |
| Left stick Y | `ABS_Y` | −32768 … 32767 |
| Right stick X | `ABS_RX` | −32768 … 32767 |
| Right stick Y | `ABS_RY` | −32768 … 32767 |
| `lt` | `ABS_Z` | 0 … 255 |
| `rt` | `ABS_RZ` | 0 … 255 |
| D-pad X | `ABS_HAT0X` | −1 … 1 |
| D-pad Y | `ABS_HAT0Y` | −1 … 1 |

### Normalization

The input adapter converts each physical axis value to the virtual pad range with the physical device's
`absinfo` minimum and maximum:

```
out = out_min + round((raw − in_min) × (out_max − out_min) / (in_max − in_min))
```

The result is clamped to `[out_min, out_max]`. When the physical range equals the virtual range, the value is
unchanged.

### Rest state

A control is at rest when:

| Kind | Rest condition |
|---|---|
| Button | released |
| Trigger | value ≤ 12 (5 % of 255) |
| Stick axis | \|value\| ≤ 6553 (20 % of 32767) |
| D-pad axis | value = 0 |

## 6. Swaps

A swap is a pair of controls. While a swap is active, input from either control is emitted as the other. The
swap list also holds trigger-as-button entries, which have one trigger instead of a pair (below).

| Kind | Pair | Behavior |
|---|---|---|
| Button ↔ button | any two different buttons | press/release of A is emitted as press/release of B, and B as A |
| Stick ↔ stick | `left_stick`, `right_stick` | the whole stick: `ABS_X` ↔ `ABS_RX`, `ABS_Y` ↔ `ABS_RY`, `l3` ↔ `r3`; values unchanged |
| Trigger ↔ trigger | `lt`, `rt` | `ABS_Z` ↔ `ABS_RZ`; values unchanged |
| Trigger ↔ button | one trigger, one button | see below |
| Trigger as button | one trigger (`as_button`), no pair | see "Trigger as button" below |

Trigger ↔ button:

- Physical trigger → output button: the button is pressed when the trigger value rises to `press × 255` or more,
  and released when it falls below `release × 255`. Output is emitted only when the button state changes.
- Physical button → output trigger: press emits 255, release emits 0.

A stick swap covers `left_stick`, `right_stick`, `l3` and `r3`, so it shares a control with every swap that uses
`l3` or `r3`.

Controls not covered by an active swap pass through unchanged. The engine emits an output event only when the
value of that virtual pad output changes. A stick can only be swapped with the other stick.
A control cannot be swapped with itself.

### Trigger as button

A trigger-as-button entry names one trigger, `as_button` (`lt` or `rt`), and a `threshold` (0.05 … 0.95,
default 0.1). It makes the game trigger (that trigger of the virtual pad) act as a button. It applies after the
pair swaps: its input is the value routed to the game trigger by the physical control that drives it.

- The game trigger outputs 255 when the input rises to `threshold × 255` or more, and 0 when the input falls
  below `threshold × 255 / 2`. Between the two levels the output keeps its value.
- With `lt ↔ rt` active, an `as_button = "rt"` entry makes the physical LT act as a button for the game's RT;
  the physical RT drives the game's LT unchanged.
- A game trigger driven by a button (trigger ↔ button swap) gets 0 or 255, which the entry keeps. The other
  direction of that swap, physical trigger → output button, uses `[trigger] press` and `release`, not the entry.

With `threshold = 0.1`: input 25 → 0, 26 → 255, then 13 → 255, 12 → 0.

Turning an entry on or off is a state change (section 7), as for every swap. A threshold change is not: no
release, no muting; the game trigger is recomputed at once from its current input with the new levels.

### Shared controls

Two swaps share a control when the same control appears in both, for example `lb ↔ rb` and `rt ↔ rb`. At most
one swap per control is enabled at a time. Turning a swap on turns off every enabled swap that shares a control
with it. Both changes form one state change. In the profile file, two enabled swaps that share a control are a
parse error (`ActiveOverlap`).

A trigger-as-button entry shares no control with the pair swaps, so it is combined with them. Two entries with
the same trigger share a control.

### Master switch

When the master switch is off, every event passes through unchanged and the swap toggles keep their values.
When it is on, the active swaps are the enabled ones.

## 6a. Stick speed

Stick speed scales the output of each game stick (the left and right stick of the virtual pad). The values
belong to the game stick, so they follow a stick swap: with the stick swap active, the physical left stick
drives the game's right stick with the `right_stick` values.

Each game stick has a `factor` and a `deadzone`. The speed toggle turns stick speed on and off for both sticks.
It is independent of the master switch. With the toggle off, or with `factor = 1.0` and `deadzone = 0.0`, stick
values pass through unchanged.

The output is computed from the two physical axes that drive the game stick:

- `m = hypot(x, y) / 32767`, the deflection of the physical stick (0 at the center, 1 at full deflection along
  one axis).
- `deadzone = 0`: output deflection `g = factor × m`.
- `deadzone > 0`: the output skips the game's dead zone, and `factor` applies to the range above it. With
  `RAMP = 0.05`:
  - `m < RAMP`: `g = deadzone × m / RAMP` (stays inside the game's dead zone);
  - `m ≥ RAMP`: `g = deadzone + (m − RAMP) / (1 − RAMP) × factor × (1 − deadzone)`.
  Full deflection gives `deadzone + factor × (1 − deadzone)`. When `deadzone` equals the game's dead zone and
  the game responds linearly above it, `factor` is the share of the game's full speed.
- Output axes: `(x, y) × g / m`, rounded to the nearest integer and clamped to −32768 … 32767; `(0, 0)` when
  `m = 0`. The direction of the physical stick is kept.

| Key | Range | Default |
|---|---|---|
| `factor` | 0.1 … 2.0 | 1.0 |
| `deadzone` | 0 ≤ `deadzone` < 1 | 0.0 |

A `factor` above 1.0 reaches full output before full deflection; output beyond the axis range is clamped.

A muted physical axis (section 7) counts as 0 in the computation. Speed changes (toggle, factor or dead zone
change) are not state changes: no release, no muting; both game sticks are recomputed at once from the current
physical position.

TUI changes move `factor` and `deadzone` in steps of 0.05; `w` writes them into the profile file (section 10,
"Saving the profile state"). A step that would leave the range does nothing.

Stage 8 game test (SnowRunner, 8BitDo dongle, `deadzone = 0`): `factor = 0.3` gave no response of the camera
and the vehicle, `factor = 0.4` gave slowed response. The game's dead zone lies between 0.3 and 0.4 of the
stick range.

Stage 9 game test (SnowRunner, BIGBIG WON dongle, values set with the TUI keys): with `deadzone = 0.35`, the
game responds to `factor = 0.1`.

## 6b. Trigger booster

The trigger booster raises the output of each game trigger (LT and RT of the virtual pad): the output reaches
255 at `full_at` of the trigger travel. The values belong to the game trigger, so they follow a trigger swap:
with `lt ↔ rt` active, the physical LT drives the game's RT with the `rt` value.

The booster toggle turns the booster on and off for both triggers. It is independent of the master switch, as
the speed toggle is. With the toggle off, or with `full_at = 1.0`, trigger values pass through unchanged.

- Output: `min(255, round(v / full_at))`, where `v` is the value routed to the game trigger (0 … 255) after
  the swaps and a trigger-as-button entry (section 6).
- A game trigger driven by a button, or by an active trigger-as-button entry, gets 0 or 255, which the booster
  keeps.

| Key | Range | Default |
|---|---|---|
| `full_at` | 0.1 … 1.0 | 1.0 |

With `full_at = 0.5`: 26 (10 %) → 52, 64 (25 %) → 128, 128 and more → 255.

A muted physical control (section 7) counts as 0. Booster changes (toggle, `full_at`) are not state changes: no
release, no muting; both game triggers are recomputed at once from the current physical values.

TUI changes move `full_at` in steps of 0.05; `w` writes it into the profile file (section 10, "Saving the
profile state"). A step that would leave the range does nothing.

## 7. State change transition

A state change is a master switch change, a swap toggle change while the master switch is on, or a profile
reload. A swap toggle change while the master switch is off only updates the toggles. Stick speed, booster and
threshold changes are not state changes (sections 6, 6a, 6b). On every state change the engine:

1. Emits a rest value for every virtual pad output whose value differs from its rest value: button release,
   stick axis 0, trigger 0, D-pad 0.
2. Rebuilds the mapping table.
3. Mutes every physical control that is not at rest at that moment. A muted control produces no output. The
   first event that brings it to rest unmutes it, and that event is processed with the new mapping.

`Engine.release_all()` emits the same release (step 1) when the physical controller disconnects. It also
resets the tracked physical state to rest, clears muted controls and cancels an armed chord.

## 8. Controller chord

The chord is the physical L3 + R3 held for `hold_ms` (default 1000 ms). It flips the master switch. The chord
reads physical buttons, before any swap.

| Situation | Output |
|---|---|
| L3 or R3 pressed alone | forwarded through the mapping |
| The second of L3/R3 pressed while the first is held | chord armed at that time; the second press is not forwarded; a release is emitted for the first one's output |
| Either released before `hold_ms` elapses | chord cancelled, no switch; the button still held stays muted until released |
| Both still held when `hold_ms` elapses | master switch flips (section 7 applies); fires once per arming |
| L3/R3 events after arming, until each is released | not forwarded |

`Engine.tick(now_ms)` detects the elapsed hold time when no input events arrive. `Engine.handle(event, now_ms)`
runs the same check first, so a chord whose hold time has elapsed by `now_ms` flips the master switch before
the event is processed. A game action bound to L3 and
R3 pressed together cannot be triggered while the tool runs.

## 9. Feedback

On every master switch change:

- desktop notification, unless `--no-notify` is given:
  `notify-send --app-name="Controller Layout Swapper" --expire-time=2000 --transient "<summary>"` with summary
  `Profile ON: <profile name>` or `Profile OFF: <profile name>`. The tool does not wait for `notify-send` to
  exit;
- TUI message line: `Profile ON` or `Profile OFF`. When `notify-send` is not installed:
  `Profile ON; notify-send not found`.

Once per menu entry (section 14c), unless `--no-notify` is given:
`notify-send --app-name="Controller Layout Swapper" "<summary>"` (default expiry, kept in the notification
history) with summary `Added to the application menu: Controller Layout Swapper` when the entry was added, or
`Menu entry not written: <path>: <reason>` when writing it failed. An updated entry shows no notification. When
`notify-send` is not installed, nothing is shown.

`--open-window` has no terminal: its errors (section 14d) are shown with the same command, unless
`--no-notify` is given.

## 10. Profile file

Location: `profiles/*.toml` in the configuration directory (section 10a), or the path given with
`--profile PATH`.

```toml
name = "One-hand (right)"
enabled = true            # master switch state on start

[chord]
hold_ms = 1000            # 200 … 5000

[trigger]
press = 0.5               # 0 < release < press ≤ 1
release = 0.4

[[swaps]]
label = "Sticks"
pair = ["left_stick", "right_stick"]
enabled = true

[[swaps]]
label = "LT / RB"
pair = ["lt", "rb"]
enabled = true

[[swaps]]
label = "LB / RT"
pair = ["lb", "rt"]
enabled = true
```

Stick speed (section 6a):

```toml
[speed]
enabled = true            # speed toggle state on start

[speed.left_stick]
factor = 1.0              # 0.1 … 2.0
deadzone = 0.0            # 0 ≤ deadzone < 1

[speed.right_stick]
factor = 0.6
deadzone = 0.25
```

Trigger booster (section 6b):

```toml
[booster]
enabled = true            # booster toggle state on start

[booster.lt]
full_at = 1.0             # 0.1 … 1.0

[booster.rt]
full_at = 0.5
```

Trigger as button (section 6), an entry of the swap list:

```toml
[[swaps]]
label = "RT button"
as_button = "rt"          # lt or rt
threshold = 0.1           # 0.05 … 0.95
enabled = true
```

Control names: `a`, `b`, `x`, `y`, `lb`, `rb`, `back`, `start`, `guide`, `l3`, `r3`, `lt`, `rt`, `left_stick`,
`right_stick`.

Optional keys and defaults: `enabled` (top level) = `false`, `chord.hold_ms` = 1000, `trigger.press` = 0.5,
`trigger.release` = 0.4, `swaps[].enabled` = `false`, `swaps[].threshold` = 0.1 (only with `as_button`),
`speed.enabled` = `false`, `speed.<stick>.factor` = 1.0, `speed.<stick>.deadzone` = 0.0, `booster.enabled` =
`false`, `booster.<trigger>.full_at` = 1.0. Required keys: `name`, `swaps`, `swaps[].label`, and in each swap
either `pair` or `as_button`. At most 9 swaps, trigger-as-button entries included. The default profile text
contains the `[speed]` and `[booster]` sections with the toggles off and default values.

Parse errors. Each one names the key path, for example `swaps[2].pair`:

| Error | Cause |
|---|---|
| `TomlSyntaxError` | file is not valid TOML (line and column) |
| `MissingKey` | required key absent; a swap without `pair` and `as_button` gives `swaps[<i>].pair` |
| `UnknownKey` | key not listed above; `threshold` in a swap with `pair` |
| `WrongType` | value of the wrong type; `as_button` other than `"lt"` or `"rt"` (`expected "lt" or "rt"`) |
| `UnknownControl` | control name not in the list |
| `InvalidPair` | pair kinds not in the table in section 6, or not exactly two items |
| `SelfSwap` | both items are the same control |
| `DuplicateLabel` | two swaps with the same label |
| `OutOfRange` | `hold_ms`, `press`, `release`, `factor`, `deadzone`, `full_at`, `threshold` outside their ranges, or more than 9 swaps |
| `ActiveOverlap` | two enabled swaps share a control, two enabled trigger-as-button entries with the same trigger included |
| `MixedSwap` | a swap has both `pair` and `as_button` (`a swap has either pair or as_button`) |

### Load errors

| Error | Cause | Message |
|---|---|---|
| `ProfileNotFound` | `--profile PATH` names a file that does not exist | `<path>: file not found` |
| `ProfileUnreadable` | the file or its directory cannot be read or written | `<path>: <OS error text>` |
| `ProfileInvalid` | the file content has a parse error from the table above | `<path>: <key path>: <description>` |

On a load error the tool prints the message to stderr and exits with status 2, before creating the virtual pad.

### Saving the profile state

The TUI key `w` (section 14) writes the current state of the tool into the profile file:

- `enabled` (top level): the on-load flag (section 10a);
- `swaps`: the swap list of the swap editor (section 14) with the toggle of each swap and the threshold of
  each trigger-as-button entry;
- `speed.enabled`, and `factor` and `deadzone` of both game sticks;
- `booster.enabled`, and `full_at` of both game triggers.

The file is read again and changed with `tomlkit`; every other key, comment and the order of the file stay as
they are on disk. A value is updated where it is: in a table (`[speed.left_stick]`, `[[swaps]]`), a dotted key
(`speed.left_stick.factor = 1.0`) or an inline table (`left_stick = { factor = 1.0, deadzone = 0.0 }`,
`swaps = [{ label = "Sticks", ... }]`). Missing keys and `[speed]`, `[speed.left_stick]`,
`[speed.right_stick]`, `[booster]`, `[booster.lt]` and `[booster.rt]` tables are added. A comment after a
changed value moves by the change in the value's length.

The swaps are matched by position: the labels of the swaps in the file must be the labels of the swaps when
the profile was loaded or last saved (`ProfileState.base`), in the same order. Otherwise nothing is written
(`SwapsChanged`). A swap that comes from the file stays in its table with its comments: `label` changes when
the swap was renamed, `enabled` is set, and `threshold` of a trigger-as-button entry is set when it differs
from the file (as `label`, so an unchanged entry without `threshold` keeps its default). A deleted swap is
removed. An added swap is appended after the last
swap: a `[[swaps]]` table after an empty line, ending with an empty line when the last swap table did, when
the file has `[[swaps]]` tables; an inline table in
`swaps = [...]` otherwise. Its keys are `label`, `pair` and `enabled`, or `label`, `as_button`, `threshold` and
`enabled` for a trigger-as-button entry. When the last `[[swaps]]` table is
deleted, the file gets `swaps = []` before its other keys (tomlkit).

The changed text is written to a temporary file in the directory of the profile file, which then replaces
the profile file (`os.replace`). A symbolic link to the profile file stays a link: its target is replaced. The
file mode stays.

| Error | Cause | Message |
|---|---|---|
| `ProfileNotFound` | the profile file does not exist | `<path>: file not found` |
| `ProfileUnreadable` | the file cannot be read or written | `<path>: <OS error text>` |
| `ProfileInvalid` | the file content on disk is not a valid profile | `<path>: <key path>: <description>` |
| `SwapsChanged` | the swap labels in the file differ from the loaded profile | `<path>: swaps differ from the loaded profile` |

On an error the file stays unchanged.

## 10a. Profiles and settings

Files in the configuration directory `$XDG_CONFIG_HOME/controller-layout-swapper/` (`~/.config/...`):

| Path | Content |
|---|---|
| `profiles/*.toml` | profiles (section 10), one file per profile |
| `settings.toml` | `default_profile = "<file name in profiles/>"`; `launcher = true` or `false` (section 14c); `default_window` and the `windows` tables (section 14d); other keys are kept and not read |

A profile is identified by its file name. The profile list shows the `*.toml` files of `profiles/` sorted by
file name, each with the `name` key of the file; names that start with `.` are not listed. A file with a load error is listed with the error and cannot
be loaded.

The top-level `enabled` key of a profile is its "on at load" flag: when the profile is loaded at start or by a
switch, the master switch takes this value. Key `o` flips the flag of the active profile and `w` writes it
(section 10, "Saving the profile state"); `w` does not write the current master switch state. Reload (`r`)
keeps the master switch.

Start without `--profile`:

1. When `profiles/` has no `*.toml` file, `profile.toml` of the configuration directory (the single profile
   file of earlier versions) is moved to `profiles/profile.toml`; without it, the default profile text is
   written to `profiles/one-hand-right.toml`. When `settings.toml` has no `default_profile`, it is set to that
   file.
2. The default profile is loaded. When `default_profile` is unset, names a missing file, or the file or
   `settings.toml` has an error, the tool starts without a profile, shows the error (`Default profile not set`
   when it is unset) and opens the profile list.

When `profiles/` cannot be created or written in step 1, the tool prints the error and exits with status 2.

With `--profile PATH`, the file at PATH is the active profile; a load error exits with status 2 (section 14a).
The profile list still lists `profiles/`.

Without a profile: no swaps, stick speed off, master switch off; the virtual pad gets the physical input
unchanged. `w`, `r` and `o` show `No profile loaded`.

Unsaved changes: the on-load flag, the swap toggles or the stick speed of the tool differ from the values of
the active profile as last loaded or saved. Switching to another profile with unsaved changes asks first: `w`
saves and switches, `n` discards and switches, Esc stays.

New profile (`n` in the profile list): the name is typed in the TUI. The file is `profiles/<slug>.toml`: the
name in lower case with accents removed (NFKD; `ł`, `đ`, `ø`, `ß`, `æ`, `œ`, `þ` become `l`, `d`, `o`, `ss`,
`ae`, `oe`, `th`), ASCII letters and digits kept, every run of other characters
replaced by `-`, `-` trimmed at both ends; `profile` when nothing is left; `-2`, `-3`, … added when the file
exists. The content is the text of the active profile file with the new `name` and the current on-load flag,
swap toggles and stick speed (comments kept); without an active profile, the default profile text with the
new `name`. The new profile becomes the active profile without unsaved changes; the master switch stays; the
previous profile file is not changed.

Default profile (`d` in the profile list): `default_profile` of `settings.toml` is set to the selected file
(tomlkit; other content kept; the file is created when missing).

Rename (`r` in the profile list): the name entry opens with the current name. Enter writes the new `name`
into the file (comments kept) and moves the file to `profiles/<slug>.toml` (slug as for a new profile; the
file name stays when the slug is the same). When the file is the default profile or the active profile,
`default_profile` and the active profile follow the new file. Unsaved changes of the active profile stay
unsaved.

Delete (`x` or Delete in the profile list): a prompt asks first; `y` moves the file to the trash, Esc keeps
it. The active profile cannot be deleted. The trash follows the XDG trash specification:
`$XDG_DATA_HOME/Trash` (`~/.local/share/Trash`), the file in `files/` and a `.trashinfo` file with `Path` and
`DeletionDate` in `info/`; a name that exists in the trash gets `.2`, `.3`, … When the deleted file was the
default profile, `default_profile` is removed from `settings.toml`.

## 11. Virtual pad

| Property | Value |
|---|---|
| Name | `Microsoft X-Box 360 pad` |
| Vendor / product | `045e` / `028e` |
| Version | `0x0114` |
| Bus | USB |
| Keys | buttons from section 5 |
| Axes | axes and ranges from section 5; sticks fuzz 16, flat 128 |
| Force feedback | none |

The virtual pad is created once at start and stays present while the physical controller disconnects and
reconnects, so the game keeps the same pad.

## 12. Physical device handling

- Candidates: evdev devices that report `BTN_A`, `BTN_THUMBL`, `BTN_THUMBR`, `ABS_X`, `ABS_Y`, `ABS_RX`, `ABS_RY`,
  `ABS_Z`, `ABS_RZ`, and whose sysfs path is not under `/sys/devices/virtual/`. This excludes the tool's own
  virtual pad and other uinput pads.
- `--device PATH` selects a device by event node. `--name TEXT` selects the first candidate whose name
  contains `TEXT`, ignoring case. Otherwise the first candidate in event number order is used.
- `--list-devices` prints one line per candidate, `<path>  <vendor>:<product>  <name>` (IDs as 4 hex digits),
  in event number order, limited to `--name` matches when given, and exits 0. With no candidate it prints
  `No controllers found`.
- The device is grabbed with `EVIOCGRAB`. While grabbed, the kernel delivers its events only to the tool: other
  evdev readers and the joydev interface (`/dev/input/js*`) receive nothing.
- Disconnect: `PhysicalPad.read` returns `Disconnected`, or raises `OSError`. The engine release (section 7) is
  written to the virtual pad, the device is closed, and the TUI shows `Controller disconnected` (with the error
  text for `OSError`).
- While no pad is open, the tool tries to open one every 1000 ms: the `--device` path when given, otherwise
  `find_pad(name)` with the `--name` text or `None`. A failed open shows `Cannot open <path>: <error text>` and
  is retried on the next attempt. A successful open shows `Controller connected: <name>`.
- On open, the tool reads the current state of the pad (pressed keys with `EVIOCGKEY`, axis values with
  `EVIOCGABS`) and passes it to the engine as events. Buttons held and axes moved at that moment reach the
  game at once.
- `SYN_DROPPED` (the kernel buffer of the tool's reader overflowed): the events of the current packet and all
  events up to and including the next `SYN_REPORT` are discarded; then the current state of the pad is read and
  passed to the engine as on open. Events reach the engine only in complete packets (ending with
  `SYN_REPORT`).

## 13. Permissions

The tool needs read/write access to `/dev/uinput` and read access to the controller's `/dev/input/event*` node.
No root.

- On systemd systems, joystick event nodes receive a `uaccess` ACL for the logged-in user from
  `70-uaccess.rules`.
- Steam installs `60-steam-input.rules`, which gives `/dev/uinput` a `uaccess` ACL.
- Without these, a udev rule is needed (documented in README).

When the virtual pad cannot be created, the tool opens `/dev/uinput` for reading and writing to find the cause
(`UinputAccess`) and prints, after `Cannot create the virtual pad: <error>`:

| `UinputAccess` | Cause | Lines |
|---|---|---|
| `MISSING` | `/dev/uinput` does not exist | `/dev/uinput is missing. This command loads the uinput kernel module:`, then `  sudo modprobe uinput` |
| `NO_ACCESS` | `EACCES` or `EPERM` | `No write access to /dev/uinput. These commands add a udev rule that gives the logged-in user access:`, then the three commands below, then `When the error stays after a new start, log out and log in again.` |
| `OK` | opens; the error has another cause | none |

```
  echo 'KERNEL=="uinput", SUBSYSTEM=="misc", TAG+="uaccess", OPTIONS+="static_node=uinput"' | sudo tee /etc/udev/rules.d/60-uinput.rules
  sudo udevadm control --reload-rules
  sudo udevadm trigger --property-match=DEVNAME=/dev/uinput
```

The commands are printed with two spaces of indent; the tool does not run them. The exit status stays 1.

## 14. TUI

curses, standard library. The screen is redrawn after every input batch, key and tick. The layout is in
section 14b.

| Key | Action |
|---|---|
| space | flip the master switch |
| `1` … `9` | flip the toggle of swap 1 … 9; keys without a swap do nothing |
| `e` | open the swap editor; without a profile the message line shows `No profile loaded` |
| `s` | flip the speed toggle |
| `z` / `x` | left game stick `factor` − 0.05 / + 0.05 |
| `c` / `v` | right game stick `factor` − 0.05 / + 0.05 |
| `Z` / `X` | left game stick `deadzone` − 0.05 / + 0.05 |
| `C` / `V` | right game stick `deadzone` − 0.05 / + 0.05 |
| `t` | flip the booster toggle (section 6b) |
| `T` | open the box `Trigger booster` |
| `w` | write the on-load flag, swaps, stick speed and booster into the profile file (section 10, "Saving the profile state") |
| `r` | reload the profile file |
| `o` | flip the on-load flag of the active profile (section 10a) |
| `p` | open the profile list |
| `?` | open the key table (box `Keys`) |
| `U` | open the update prompt (section 14c, "Update from the TUI"); in an installation not made with `uv tool install` the message line shows `Not a uv tool install: <sys.prefix>` (section 14c) |
| `W` | open the box `Save window` (section 14d); in a window not opened by `--open-window` the message line shows `Open the tool from the menu to save its window` |
| `Q` | quit; `q` does nothing |

Profile list (section 10a), open over the main screen:

| Key | Action |
|---|---|
| ↑ / ↓ | move the selection |
| Enter | load the selected profile; with unsaved changes the unsaved prompt opens first |
| `d` | set the selected profile as the default profile |
| `n` | new profile: opens the name entry |
| `r` | rename the selected profile: opens the name entry with its name |
| `x`, Delete | delete the selected profile: opens the delete prompt |
| Esc, `p` | close the list |

Swap editor, open over the main screen:

| Key | Action |
|---|---|
| ↑ / ↓ | move the selection |
| `n` | new swap: opens the first control list; with 9 swaps the message line shows `At most 9 swaps` |
| `r` | rename the selected swap: opens the label entry with its label |
| `x`, Delete | delete the selected swap: opens the swap delete prompt |
| ← / → | threshold of the selected trigger-as-button entry − 0.05 / + 0.05, within 0.05 … 0.95; on other swaps nothing |
| Esc, `e` | close the editor |

New swap: the first control list shows the controls of section 10 (in that order) that have a partner left;
Enter opens the partner list of that control, Esc goes back to the editor. The partner list shows the controls
that make a pair with it (section 6) and are not already paired with it (same controls as an existing swap);
for `LT` and `RT` it ends with `As button` while the swap list has no trigger-as-button entry for that trigger.
Enter adds the swap, Esc goes back to the first control list. The added swap is the last one, selected and
enabled: enabled swaps that share a control with it are turned off (section 6, "Shared controls"). Its label
is `<first> / <second>` with the control names in the order of section 10 (`LB / RT`, `LT / RT`), `Sticks` for
the stick swap, `LT button` or `RT button` for a trigger-as-button entry; when the label is taken, ` 2`, ` 3` …
is appended. A trigger-as-button entry is added with `threshold = 0.1`.

Control names: `A`, `B`, `X`, `Y`, `LB`, `RB`, `Back`, `Start`, `Guide`, `L3`, `R3`, `LT`, `RT`, `Left stick`,
`Right stick`; a pair is shown as `<first> ↔ <second>` in the same order, a trigger-as-button entry as
`<trigger> as button, <p>%` with `<p>` = `round(threshold × 100)` (`RT as button, 10%`).

A threshold step applies at once without a state change (section 6) and counts as an edit for `● unsaved`;
the message line shows `<label>: threshold <p>%`, with ` (limit)` when the step does nothing.

Booster box (`T`), open over the main screen:

| Key | Action |
|---|---|
| ↑ / ↓ | select LT or RT (LT first; the box opens on LT) |
| ← / → | `full_at` of the selected trigger − 0.05 / + 0.05, within 0.1 … 1.0 |
| `t` | flip the booster toggle |
| Esc, `T` | close the box |

Booster changes apply at once (section 6b) and count for `● unsaved`. Message line texts: `Booster: on|off`,
`LT booster: full at <p>%`, `RT booster: full at <p>%` (` (limit)` when the step does nothing).

Label entry: typed characters are added up to 40, Backspace removes the last one, Enter renames the swap
(`Label is empty` when only spaces are left, `Label already used: <label>` when another swap has it; the
label is stripped), Esc closes the entry. Swap delete prompt: `y` deletes the swap, `n` and Esc close the
prompt; the selection stays at its row, or on the last swap. List entries and prompts of the editor go back to
the editor.

A change in the editor is applied at once: the engine gets the new swap list (a state change, section 7, also
when the master switch is on), the `Swaps` panel and the keys `1` … `9` follow the list, and `● unsaved`
shows while the list differs from the file. A rename does not change the engine. `w` writes the list (section
10), reload and loading another profile drop it.

Name entry: typed characters are added, Backspace removes the last one, Enter creates the profile, Esc closes
the entry. Unsaved prompt: `w` saves and switches, `n` discards and switches, Esc closes the prompt. Delete
prompt: `y` moves the file to the trash, Esc closes the prompt. Update prompt: `y` updates, `n` and Esc
close the prompt. Save window box: section 14d. Key table: Esc or `?` closes it. While the
list, the entry, a prompt, the booster box or the key table is open, other keys do nothing; pad input and the
chord work.

Keys are read with `get_wch`: characters (including non-ASCII letters) and key codes. The Escape delay is
25 ms (`curses.set_escdelay`), so Esc acts at once and arrow keys stay one key.

Reload reads the active profile file again (a missing file is not created). On success the new profile replaces the old one: name, swaps and their toggles, trigger thresholds,
chord hold time, speed toggle and values, booster toggle and values come from the file; the master switch keeps its current state. The
reload is a state change (section 7). On a load error the old profile stays and the message line shows the
error.

On quit, SIGINT or SIGTERM the tool writes the engine release to the virtual pad, closes the physical pad and
removes the virtual pad. Exit status 0.

## 14a. Command line

```
controller-layout-swapper [--profile PATH] [--device PATH | --name TEXT] [--no-notify]
controller-layout-swapper --list-devices [--name TEXT]
controller-layout-swapper --remove-launcher
controller-layout-swapper --open-window [NAME] [--profile PATH] [--device PATH | --name TEXT] [--no-notify]
controller-layout-swapper --version
python -m controller_layout_swapper [same options]
```

| Option | Effect |
|---|---|
| `--profile PATH` | profile file; default: the default profile of the profile directory (section 10a) |
| `--device PATH` | event node of the physical pad; default: first candidate from `find_pad()` |
| `--name TEXT` | first candidate whose name contains `TEXT`, ignoring case; searched again on every reconnect |
| `--list-devices` | print the candidates (section 12) and exit |
| `--no-notify` | no desktop notifications |
| `--remove-launcher` | remove the menu entry, set `launcher = false` (section 14c) and exit |
| `--open-window [NAME]` | open Konsole with window preset `NAME`, or the default preset, and the tool in it (section 14d) |
| `--window NAME`, `--window-font FAMILY,SIZE` | set by `--open-window` for the tool in the window: the preset name and the font it was opened with (section 14d); not listed by `--help` |
| `--version` | print the version (section 14c) and exit |

`--device` with `--name`, `--device` with `--list-devices`, `--remove-launcher` with `--list-devices`, and an empty `--name` are
command line errors. Other options have no effect with `--remove-launcher`. `--open-window` with `--list-devices`,
`--remove-launcher`, `--window` or `--window-font`; `--window` without `--window-font` or the other way round; a
`--window-font` value that is not `<family>,<size>` with a family of section 14d and a size from 4 to 100: command
line errors.

| Exit status | Cause |
|---|---|
| 0 | quit by key or signal; `--list-devices`; `--remove-launcher`; `--version` |
| 1 | the virtual pad cannot be created (message on stderr, for example missing access to `/dev/uinput`); `--open-window` cannot start Konsole (section 14d) |
| 2 | `--profile` load error, the profile directory cannot be prepared, invalid command line, standard input or output is not a terminal, or a `--remove-launcher` error |

Without a terminal on standard input and output, the tool prints
`controller-layout-swapper: standard input and output must be a terminal` to stderr and exits 2, before
creating the virtual pad. The check runs after the profile is loaded.

The screen layout is in section 14b. Message line texts:
`Controller connected: <name>`, `Controller disconnected`, `Controller disconnected: <error text>`,
`Cannot open <path>: <error text>`, `Profile ON`, `Profile OFF`, `Swap <n> <label>: on|off`, `Speed: on|off`,
`Left stick speed: <f>`, `Right stick speed: <f>`, `Left stick dead zone: <d>`, `Right stick dead zone: <d>`,
`Booster: on|off`, `LT booster: full at <p>%`, `RT booster: full at <p>%`, `<label>: threshold <p>%`
(each with ` (limit)` when the step does nothing),
`Profile reloaded: <name>`, `Reload failed: <load error message>`, `Profile saved: <path>`,
`Save failed: <save error message>`, `No profile loaded`, `On at load: on|off`, `Profile loaded: <name>`,
`Load failed: <load error message>`, `Default profile: <name>`, `Default failed: <message>`,
`Profile created: <file name>`, `Create failed: <message>`, `Name is empty`, `Profile renamed: <file name>`,
`Rename failed: <message>`, `Moved to trash: <file name>`, `Delete failed: <message>`,
`The active profile cannot be deleted`, `Default profile not set`,
`Not a uv tool install: <path>`, `Swap added: <label>`,
`Swap renamed: <label>`, `Swap deleted: <label>`, `At most 9 swaps`, `Label is empty`,
`Label already used: <label>`, `Window saved: <name>`, `Save window failed: <message>`,
`At most 9 window presets`, `Open the tool from the menu to save its window`.

Each message has a tone (`Tone`), which sets its symbol and style on the message line:

| Tone | Messages |
|---|---|
| `SUCCESS` (`✔`, green) | `Controller connected`, `Profile reloaded`, `Profile saved`, `Profile loaded`, `Default profile`, `Profile created`, `Profile renamed`, `Moved to trash`, `Swap added`, `Swap renamed`, `Swap deleted`, `Window saved` |
| `ERROR` (`✖`, red) | `Controller disconnected` (both), `Cannot open`, `Reload failed`, `Save failed`, `No profile loaded`, `Load failed`, `Default failed`, `Create failed`, `Name is empty`, `Rename failed`, `Delete failed`, `The active profile cannot be deleted`, `Not a uv tool install`, `At most 9 swaps`, `Label is empty`, `Label already used`, `Save window failed`, `At most 9 window presets`, `Open the tool from the menu to save its window`, the start message without a profile, `Profile ON` / `Profile OFF` with a notification error |
| `INFO` (no symbol) | the other messages, and no message |

## 14b. Screen layout

curses with colors when the terminal has them and `NO_COLOR` is unset or empty; otherwise bold, dim and
reverse only. The terminal background stays (`use_default_colors`). Box and block characters are Unicode
(`╭─╮│╰╯├┤`, `■□`, `█░`, `●○★▶✔✖`). Text width is counted in terminal cells: East Asian wide and full-width
characters take 2 cells, combining characters 0; characters that are not printable are shown as `?`. Text that
does not fit its place ends with `…` (spaces before `…` are removed). An overlay cell over one half of a wide
character turns the other half into a space.

`render(model, width, height)` returns `height` rows of `width` cells in one of two layouts:

| Terminal | Layout |
|---|---|
| at least 80 × 22 | wide: panels in a left column, the key table in a right column |
| at least 48 × 22, not wide | compact: panels without the key table, one key line, `?` opens the key table |
| smaller | empty except `Terminal too small: <w> × <h>, needs 48 × 22` in the middle row, centered (`WARN`) |

The sizes do not depend on the profile, so loading a profile does not change the layout. The swaps take the
rows they need up to the message line; swaps that do not fit are counted on the last row (below).

Wide layout at 80 × 24:

```
 Controller Layout Swapper   ● 8BitDo Ultimate 2C Wireless…  /dev/input/event28
╭─ Profile ──────────────────╮╭─ Switch ───────╮╭─ Controls ───────────────────╮
│ One-hand (right) ★ default ││   ▄▀▀▄ █▄ █    ││ space    switch on/off       │
│ one-hand-right.toml        ││   █  █ █▀▄█    ││ L3+R3    switch, hold 1.0 s  │
│ On at load   ON  ● unsaved ││   ▀▄▄▀ █ ▀█    ││ 1-9      swap on/off         │
╰────────────────────────────╯╰────────────────╯│ e        edit swaps          │
╭─ Stick speed ─────────────────────────── ON ─╮│ s        stick speed on/off  │
│ Left   1.00  █████░░░░░  dead zone 0.00      ││ z x      left speed - +      │
│ Right  0.60  ███░░░░░░░  dead zone 0.25      ││ c v      right speed - +     │
╰──────────────────────────────────────────────╯│ t        booster on/off      │
╭─ Trigger booster ─────────────────────── ON ─╮│ o        on at load on/off   │
│ LT  full at 100%      RT  full at  50%       ││ w r      save/reload profile │
╰──────────────────────────────────────────────╯│ p        profiles            │
╭─ Swaps ──────────────────────────────────────╮│ ── with Shift ────────────── │
│ 1 ■ Sticks   2 ■ LT / RB   3 □ LB / RT       ││ z x      left dead zone - +  │
│ 4 ■ RT button                                ││ c v      right dead zone - + │
╰──────────────────────────────────────────────╯│ t        trigger booster     │
                                                │ w        save window         │
                                                │ u        update the tool     │
                                                │ q        quit                │
                                                ╰──────────────────────────────╯


 ✔ Profile saved: /p/one-hand-right.toml
```

Compact layout at 48 × 22, master switch off:

```
 ● 8BitDo Ultimate 2C Wire…  /dev/input/event28
╭─ Profile ──────────────────╮╭─ Switch ───────╮
│ One-hand (right) ★ default ││ ▄▀▀▄ █▀▀▀ █▀▀▀ │
│ one-hand-right.toml        ││ █  █ █▀▀  █▀▀  │
│ On at load   ON  ● unsaved ││ ▀▄▄▀ █    █    │
╰────────────────────────────╯╰────────────────╯
╭─ Stick speed ─────────────────────────── ON ─╮
│ Left   1.00  █████░░░░░  dead zone 0.00      │
│ Right  0.60  ███░░░░░░░  dead zone 0.25      │
╰──────────────────────────────────────────────╯
╭─ Trigger booster ─────────────────────── ON ─╮
│ LT  full at 100%      RT  full at  50%       │
╰──────────────────────────────────────────────╯
╭─ Swaps ──────────────────────── not applied ─╮
│ 1 ■ Sticks   2 ■ LT / RB   3 □ LB / RT       │
│ 4 ■ RT button                                │
╰──────────────────────────────────────────────╯



 ✔ Profile saved: /p/one-hand-right.toml
 space switch  p profiles  ? keys  Q quit
```

Profile list over the wide layout:

```
│ Left   1.00  █████░░░░░  dead zone 0.00      ││ c v      right speed - +     │
│ Ri╭─ Profiles ───────────────────────────────────────────────────────────╮+  │
╰───│   B                       b.toml                  ★ default          │ + │
╭─ S│   ! broken.toml           /p/broken.toml: invalid TOML               │   │
│ 1 │ ▶ One-hand (right)        one-hand-right.toml     active             │   │
╰───├──────────────────────────────────────────────────────────────────────┤   │
    │ Enter load  d default  n new  r rename  x delete  Esc close          │   │
    ╰──────────────────────────────────────────────────────────────────────╯   │
                                                ╰──────────────────────────────╯
```

Profile list over the compact layout:

```
│ one-hand-right.toml        ││   █  █ █▀▄█    │
│ On╭─ Profiles ───────────────────────────╮   │
╰───│   B                                ★ │───╯
╭─ S│   ! broken.toml  /p/broken.toml: in… │N ─╮
│ Le│ ▶ One-hand (right)            active │   │
│ Ri├──────────────────────────────────────┤   │
╰───│ Enter load  d default  n new         │───╯
╭─ S│ r rename  x delete  Esc close        │───╮
│ 1 ╰──────────────────────────────────────╯   │
╰──────────────────────────────────────────────╯
```

Wide layout, rows from the top (L = `width − 32`, the left column width):

| Rows | Content |
|---|---|
| 0 | header with the title (below) |
| 1–5 | panel `Profile`, columns 0 … L−19, 3 content rows; panel `Switch`, columns L−18 … L−1 |
| 6–9 | panel `Stick speed`, columns 0 … L−1, 2 content rows |
| 10–12 | panel `Trigger booster`, columns 0 … L−1, 1 content row |
| 13 … | panel `Swaps`, columns 0 … L−1, at most `height − 16` content rows |
| 1–20 | panel `Controls`, columns L … width−1, the key table (18 rows) |
| height−1 | message line |

Compact layout, rows from the top:

| Rows | Content |
|---|---|
| 0 | header without the title |
| 1–5 | panel `Profile`, columns 0 … width−19; panel `Switch`, columns width−18 … width−1 |
| 6–9 | panel `Stick speed`, full width |
| 10–12 | panel `Trigger booster`, full width |
| 13 … | panel `Swaps`, full width, at most `height − 17` content rows |
| height−2 | message line |
| height−1 | from column 1: `space switch  p profiles  ? keys  Q quit` (keys `KEY`, descriptions `NORMAL`); `Q` is Shift+q |

Header: with the title, ` Controller Layout Swapper` (`TITLE`) and on the right, ending one cell before the
edge, `● <name>  <path>` (`●` `ON`, path `DIM`) or `○ waiting for controller` (`DIM`); the right part starts at
column 28 or later. Without the title, the same right part starts at column 1 and ends one cell before the edge
or earlier. The name is shortened first (down to 8 cells), then the path, which keeps its end (`…<end>`).

Message line from column 1: ` ✔ <text>` (`SUCCESS`), ` ✖ <text>` (`ERROR`), ` <text>` (`INFO`, `NORMAL`).

A panel: top border `╭─ <title> ─…─╮` (title `TITLE`), content rows `│ <content> │` (content width = panel width
− 4), bottom border `╰─…─╯`; borders `BORDER`. A right title ends as `─ <right title> ─╮`.

Profile panel content (columns counted from the content start):

| Row | Content |
|---|---|
| 1 | profile name (`STRONG`); `★ default` right-aligned (`WARN`) for the default profile. Without a profile: `No profile` (`DIM`) |
| 2 | file name (`DIM`). Without a profile: `Press p to load a profile` (`DIM`) |
| 3 | `On at load`; at column 13 `ON` (`ON`) or `OFF` (`OFF`); `● unsaved` right-aligned (`WARN`) with unsaved changes |

Switch panel: 18 cells wide, 3 content rows: the master switch state in block letters, `ON` (`ON`) or `OFF`
(`OFF`), from column `(14 − letters width) // 2` of the content.

Block letters (`big_text`), 3 rows high, one space between letters:

```
O     N     F
▄▀▀▄  █▄ █  █▀▀▀
█  █  █▀▄█  █▀▀
▀▄▄▀  █ ▀█  █
```

Stick speed panel: right title `ON` (`ON`) or `OFF` (`OFF`). Row 1 `Left`, row 2 `Right`; at column 7 the factor
with 2 decimals, at column 13 a bar of 10 cells: `int(factor × 5 + 0.5)` cells `█`, the rest `░`; at column 25
`dead zone <d>` (2 decimals, `DIM`). With stick speed on, the factor is `NORMAL` and `█` is `ACCENT`; with
stick speed off, both are `DIM`. `░` is `DIM`.

Trigger booster panel: right title `ON` (`ON`) or `OFF` (`OFF`). One content row: `LT` at column 0 and `RT` at
column 22 (`NORMAL`), each followed by two spaces and `full at <p>%`, with `<p>` = `round(full_at × 100)`
right-aligned in 3 cells. With the booster on the values are `NORMAL`, with it off `DIM`.

Swaps panel: with the master switch off and at least one swap, right title `not applied` (`DIM`). A swap is
`<n>` (`KEY`), ` `, `■` (`ON`) or `□` (`DIM`), ` `, label (`NORMAL` when on, `DIM` when off). Swaps go in lines
from left to right with 3 spaces between them; a swap that does not fit the rest of a line starts the next
line; a label longer than a whole line is shortened to it. The panel has one content row per line, at least
one, at most the rows above the message line. When there are more lines than rows, the last row shows the
swaps that fit beside `+<n> more` (`DIM`, 3 spaces after the last swap), where `<n>` is the number of swaps not
shown; when none fits beside it, the row shows only `+<n> more`. Without swaps: `(no swaps in profile)`
(`DIM`).

Nine swaps in a `Swaps` panel with 3 rows:

```
╭─ Swaps ──────────────────────────────────────╮
│ 1 ■ Swap 1   2 □ Swap 2   3 ■ Swap 3         │
│ 4 □ Swap 4   5 ■ Swap 5   6 □ Swap 6         │
│ 7 ■ Swap 7   8 □ Swap 8   +1 more            │
╰──────────────────────────────────────────────╯
```

Key table (`controls(hold_ms)`), in the `Controls` panel and the `Keys` box: key rows with the key at column 0
(`KEY`) and the description at column 9 (`NORMAL`), the hold time in seconds with 1 decimal. Letters are lower
case, as printed on the keyboard; the keys below the section row `with Shift` are pressed with Shift. The
section row is `── with Shift ` followed by `─` up to the width of the table (28 cells): the lines `BORDER`,
`with Shift` `TITLE`.

```
space    switch on/off
L3+R3    switch, hold 1.0 s
1-9      swap on/off
e        edit swaps
s        stick speed on/off
z x      left speed - +
c v      right speed - +
t        booster on/off
o        on at load on/off
w r      save/reload profile
p        profiles
── with Shift ──────────────
z x      left dead zone - +
c v      right dead zone - +
t        trigger booster
w        save window
u        update the tool
q        quit
```

While an overlay is open, every cell of the main screen is `DIM` and the overlay is drawn over it in the
middle: a box like a panel, its top row `(height − box height) // 2`, its left column `(width − box width) // 2`,
the inside cleared.

| Overlay | Box | Content |
|---|---|---|
| profile list | title `Profiles`, width `min(width − 8, 72)` | one row per visible entry; a separator `├─…─┤` (with ` <first>–<last> of <n> ` at its right end when not all entries are visible); `Enter load  d default  n new  r rename  x delete  Esc close` (keys `KEY`) |
| unsaved prompt | title `Unsaved changes` | `<name> has unsaved changes.`; `w  save, then load <target>`; `n  discard, then load <target>`; `Esc  back` |
| name entry | title `New profile` or `Rename <file>`, width `min(width − 8, 56)` | `Name: <text>█` (`█` `KEY`; a text longer than the field shows its end after `…`); `File: <file name>` (`DIM`); `Enter create  Esc back` or `Enter rename  Esc back` |
| delete prompt | title `Move to trash` | `<name> (<file>)`; `y  move to the trash`; `Esc  back` |
| update prompt | title `Update` | `Installed: <version label>`; `Closes the tool, installs the latest`; `version and starts the tool again.`; `The game loses the pad until then.`; `y  update`; `Esc  back` |
| key table | title `Keys`, width 32 | the key table; a separator `├─…─┤`; `Esc close` |
| swap editor | title `Swaps`, width `min(width − 8, 60)` | one row per swap; a separator `├─…─┤`; `n new  r rename  x delete  ←→ threshold  Esc close` (keys `KEY`) |
| booster box | title `Trigger booster` with right title `ON` (`ON`) or `OFF` (`OFF`), width `min(width − 8, 40)` | rows `LT  full at <p>%` and `RT  full at <p>%` (as in the panel); a separator `├─…─┤`; `←→ - +  t on/off  Esc close` |
| control list | title `New swap: first control` or `New swap: <name> with`, width `min(width − 8, 40)` | one row per visible control; a separator `├─…─┤` (with ` <first>–<last> of <n> ` at its right end when not all are visible); `Enter choose  Esc back` |
| label entry | title `Rename swap`, width `min(width − 8, 56)` | `Label: <text>█` (as the name entry); `Enter rename  Esc back` |
| swap delete prompt | title `Delete swap` | `<label> (<pair>)`; `y  delete`; `Esc  back` |
| save window box | title `Save window`, width `min(width − 8, 56)` | `Name: <text>█` (as the name entry); `Font: <family> <size>` with `↑↓` right-aligned (`KEY`), the family shortened with `…`; `Size: <columns> × <rows>`; `Default: yes` or `Default: no` with `Tab` right-aligned (`KEY`); a separator `├─…─┤`; `Enter save  Esc back` |

Prompt boxes are as wide as their longest row + 4, at least 40 and at most `width − 8` cells.

Profile list entry rows: column 0 `▶` (`ACCENT`) for the selected entry; the name at column 2 (22 cells), the
file name at column 26 (22 cells, `DIM`), at column 50 `active` (`ACCENT`) and `★ default` (`WARN`) separated by
a space, each only when it applies. A broken entry: `! <file name>` at column 2 (`ERROR`), the load error at
column 26 (`DIM`, up to the end of the row). The selected row has the `SELECTED` style in every cell. An empty
list shows `(no profiles)` (`DIM`). At most `height − 6` entries are visible; the first visible entry is
`max(0, selected − visible + 1)`.

In a list box with less than 66 content cells, entry rows have no file name column: the name at column 2,
then, right-aligned, `active` (`ACCENT`) and `★` (`WARN`) separated by a space, each only when it applies; the
name is shortened to the room before them. A broken entry: `! <file name>` (`ERROR`), two spaces and the load
error (`DIM`) from column 2, shortened to the row. When the list keys do not fit one row of the box, they take
two: `Enter load  d default  n new` and `r rename  x delete  Esc close`; then at most `height − 7` entries are
visible.

Swap editor rows: column 0 `▶` for the selected swap; the number at column 2 (`KEY`), the toggle at column 4
(`■` `ON` or `□` `OFF`), the label at column 6 (24 cells, `NORMAL`, shortened with `…`), the pair at column 32
(`DIM`). The selected row has the `SELECTED` style in every cell. Without swaps: `(no swaps)` (`DIM`). In a box
with less than 56 content cells the rows have no pair column and the label takes the rest of the row; a
trigger-as-button row then ends with its threshold `<p>%` right-aligned (`DIM`) and the label takes the room
before it, one space apart. The keys take 50 cells: in a box with less than 50 content cells they take two
rows, `n new  r rename  x delete` and `←→ threshold  Esc close`, and the box is one row higher.

Booster box rows: column 0 `▶` for the selected trigger, `LT` or `RT` at column 2, `full at <p>%` at column 6
(`<p>` right-aligned in 3 cells); the selected row has the `SELECTED` style in every cell. The values are `DIM`
with the booster off.

```
╭─ Trigger booster ─────────────── ON ─╮
│ ▶ LT  full at 100%                   │
│   RT  full at  50%                   │
├──────────────────────────────────────┤
│ ←→ - +  t on/off  Esc close          │
╰──────────────────────────────────────╯
```

Control list rows: column 0 `▶` for the selected control, the control name at column 2 (`NORMAL`); the selected
row has the `SELECTED` style in every cell. At most `height − 6` controls are visible; the first visible control
is `max(0, selected − visible + 1)`. The title is shortened to the box. The label entry has the `Label:` row and
the key row (height 4); its text keeps its end, as the name entry.

Styles (`Style`) and their curses attributes:

| Style | Colors | Without colors |
|---|---|---|
| `NORMAL` | default | normal |
| `STRONG` | bold | bold |
| `DIM` | dim | dim |
| `TITLE`, `KEY` | cyan, bold | bold |
| `ACCENT` | cyan | normal |
| `BORDER` | dim | dim |
| `ON` | green, bold | bold |
| `OFF` | dim | dim |
| `WARN` | yellow | bold |
| `ERROR` | red, bold | bold |
| `SUCCESS` | green | bold |
| `SELECTED` | black on cyan | reverse |

A terminal resize (`KEY_RESIZE`) is followed by a redraw at the new size.

## 14c. Installation and menu entry

Installation with uv: `uv tool install git+https://github.com/EvenMoreH/controller-layout-swapper.git` creates
an environment for the tool and the command `controller-layout-swapper` in `~/.local/bin`. On x86_64 the
`evdev-binary` wheels are used, so no C compiler is needed; they need glibc 2.34 or newer, or musl 1.2 or
newer. Other processors build `evdev` from source (C compiler and kernel headers).

Menu entry: the file `$XDG_DATA_HOME/applications/controller-layout-swapper.desktop`
(`$HOME/.local/share/applications/...` when `XDG_DATA_HOME` is unset or empty):

```
[Desktop Entry]
Type=Application
Name=Controller Layout Swapper
Comment=Swap gamepad inputs through a virtual Xbox 360 pad
Icon=input-gaming
TryExec=<python>
Exec="<python>" -m controller_layout_swapper
Terminal=true
Categories=Game;
```

With `konsole` on `PATH` (`shutil.which`) the entry opens the tool in a Konsole window of its own (section
14d), and lists the window presets as actions (the menu shows them when the entry is right-clicked):

```
[Desktop Entry]
Type=Application
Name=Controller Layout Swapper
Comment=Swap gamepad inputs through a virtual Xbox 360 pad
Icon=input-gaming
TryExec=<python>
Exec="<python>" -m controller_layout_swapper --open-window
Terminal=false
Categories=Game;
Actions=window-1;window-2;

[Desktop Action window-1]
Name=<name of preset 1>
Exec="<python>" -m controller_layout_swapper --open-window "<name of preset 1>"

[Desktop Action window-2]
Name=<name of preset 2>
Exec="<python>" -m controller_layout_swapper --open-window "<name of preset 2>"
```

One action per preset of `settings.toml`, in file order; without presets the `Actions` line and the action
groups are left out. A preset name in `Exec` is quoted as the path; in `Name` every `\` is doubled. An error in
`default_window` or the `windows` tables gives `LauncherFailed` with the settings error, and nothing is written.

`<python>` is `sys.executable` of the running tool; with an empty `sys.executable` no entry is written. In
`Exec` the path is quoted: `"`, `` ` ``, `$` and `\` get a `\` before them, then every `\` is doubled (string
escape) and `%` becomes `%%`. In `TryExec` every `\` is doubled. A path with a control character (below U+0020, or
U+007F) cannot be written: the result is `LauncherFailed` with reason
`Python path contains a control character`.
`TryExec` hides the entry in menus when the Python of the tool no longer exists.

At start (not with `--list-devices` or `--remove-launcher`), after the terminal check and before the virtual
pad is created, the tool reads `launcher` from `settings.toml`:

| `launcher` | Action |
|---|---|
| missing, or no `settings.toml` | on |
| `true` | on |
| `false` | nothing is written (`LauncherOff`) |
| another value, or invalid TOML | `LauncherFailed` with the settings error |

On: the file is written when it is missing (`Added`) or its text differs (`Updated`); the same text leaves the
file as it is (`Unchanged`). Missing directories are created. A write error gives `LauncherFailed(path,
reason)`. The entry follows the installation started last. Notifications: section 9.

`--remove-launcher` sets `launcher = false` in `settings.toml` (tomlkit; other content kept; the file and the
configuration directory are created when missing), then deletes the menu entry. Output on stdout:
`Menu entry removed: <path>`, or `No menu entry: <path>` when the file is missing; exit 0. An error prints
`<path>: <reason>` on stderr; exit 2. Setting `launcher = true` or removing the key turns the entry on again.

Installing and updating from a git URL needs the `git` program: without it uv stops with `Git executable not
found`.

Update: `uv tool upgrade controller-layout-swapper` installs the latest commit of the default branch, also when
the version number is the same; without a new commit it prints `Nothing to upgrade`. The tool environment keeps
its path (`~/.local/share/uv/tools/controller-layout-swapper/`), so the menu entry stays valid. Profiles and
`settings.toml` are not part of the tool environment and stay. A running tool keeps the code it started with.

The installed version comes from the package metadata (`importlib.metadata`), the commit from the
`direct_url.json` file that the installer writes into the package metadata (PEP 610). The version label is
`<version>`, followed by the suffix below; `--version` prints `controller-layout-swapper <version label>`:

| `direct_url.json` | Suffix |
|---|---|
| `vcs_info.commit_id` (string) | ` (<first 7 characters of the commit>)` |
| `dir_info.editable = true` (`uv run` in a copy of the repository) | ` (editable)` |
| missing, invalid JSON, or neither key | none |

Without installed package metadata (the sources run without an installation) the version is `unknown`.

Update from the TUI (key `U`): available when `sys.prefix` holds `uv-receipt.toml`, the file uv writes into
the environment of a tool installed with `uv tool install`. Without that file `U` shows
`Not a uv tool install: <sys.prefix>`, with the home directory shown as `~` (for example
`~/Projekty/controller-layout-swapper/.venv`); a path longer than the message line ends with `…`. The prompt shows the version label (`0.2.0
(dbd838a)`, section "Versions" below). `y` ends the TUI with an update request; then, after the clean-up of a
quit (engine release, physical pad closed, virtual pad removed, notifier closed), the terminal shows:

1. `Updating with uv tool upgrade controller-layout-swapper`, then the output of
   `<uv> tool upgrade controller-layout-swapper`, run in the terminal.
2. `uv tool upgrade ended with status <n>` when its exit status is not 0: 127 when it cannot start, 130 after
   Ctrl+C (Ctrl+C reaches uv too; the tool waits up to 10 s for it to end, then kills it);
   `uv not found in PATH, $XDG_BIN_HOME, ~/.local/bin or ~/.cargo/bin` when no `uv` is found.
3. `Press Enter to start the tool again.` Enter or the end of input replaces the process with
   `<sys.executable> -m controller_layout_swapper <the same arguments>` (`os.execv`); Ctrl+C ends the tool
   with exit status 0. When the replacement fails: `Cannot start the tool again: <error>`, exit status 1.

`uv` is the first executable file of: `uv` on `PATH`, `$XDG_BIN_HOME/uv`, `$HOME/.local/bin/uv`,
`$HOME/.cargo/bin/uv`. A tool started from the menu may run without `~/.local/bin` on `PATH`. The first update
to a version with this key is made with the command.

Versions are `0.MINOR.PATCH`: MINOR for new behavior, PATCH for fixes only. Each release has the tag
`v<version>` on both remotes and a GitHub release with the changes (section 21, "Releases").

## 14d. Window presets

A window preset is a Konsole window for the tool with a font and a size in cells. `--open-window` starts
Konsole with the preset and the tool in it; the menu entry runs it (section 14c). Only Konsole is supported.

Presets in `settings.toml`:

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
| `windows` | table of presets, at most 9; a name has 1–40 characters, no control characters and no space at either end |
| `font` | optional: the font family (not empty, no `,`, no control characters); without it, the family of the default font (below) |
| `font_size` | integer from 4 to 100 (points) |
| `columns` | integer from 48 to 1000 |
| `rows` | integer from 20 to 1000 |
| other keys of a preset | kept, not read |
| `default_window` | optional: the name of a preset |

Settings errors (`SettingsInvalid`, section 10a): `windows: expected table`, `windows: at most 9`,
`windows: invalid name "<name>"`, `windows."<name>": expected table`, `windows."<name>".<key>: missing`,
`windows."<name>".<key>: expected integer from <low> to <high>`, `windows."<name>".font: expected font family`,
`default_window: expected string`, `default_window: no window "<name>"`.

Default preset: the preset that `default_window` names; without the key, the first preset of the file; without
presets, the built-in preset `Default` with the default font (family and size), 100 × 30 cells.

Default font, the first that gives a family and a size from 4 to 100:

1. `Font` in `[Appearance]` of the default Konsole profile: the file that `DefaultProfile` in `[Desktop Entry]`
   of `$XDG_CONFIG_HOME/konsolerc` names, in `$XDG_DATA_HOME/konsole/`;
2. `fixed` in `[General]` of `$XDG_CONFIG_HOME/kdeglobals`;
3. `Hack`, 10: the fixed font of KDE Plasma when `fixed` is unset.

A font value is Qt font text, `<family>,<size>,…`; the size is rounded to a whole number (half up).

### Opening a window

`--open-window [NAME]` (no terminal needed):

1. Reads the presets. With `NAME`, the preset of that name; without it, or with an empty `NAME`, the default
   preset.
2. Creates `$XDG_STATE_HOME/controller-layout-swapper/konsole/` (`$HOME/.local/state/...` when
   `XDG_STATE_HOME` is unset or empty), the Konsole state directory of the tool. In its `konsolestaterc` the
   keys of the `[MainWindow]` group whose names end in ` Width`, ` Height`, ` XPosition` or ` YPosition`, or
   start with `Window-Maximized`, are removed (the window size and place Konsole remembers); other lines stay.
3. Replaces itself (`os.execvpe`) with Konsole, `XDG_STATE_HOME` set to that directory:

```
konsole --separate -qwindowtitle "Controller Layout Swapper" -qwindowicon input-gaming
        -p "Font=<family>,<size>" -p TerminalColumns=<columns> -p TerminalRows=<rows>
        -e env <user state> <python> -m controller_layout_swapper
           --window <name> --window-font "<family>,<size>" [--profile PATH] [--device PATH | --name TEXT] [--no-notify]
```

`<user state>` is `-u XDG_STATE_HOME` when the variable was unset, `XDG_STATE_HOME=<value>` otherwise: the tool
and the programs it starts see the value of the user. `--profile`, `--device`, `--name` and `--no-notify` are
passed on as given.

| Case | Notification (section 9) | Then |
|---|---|---|
| settings error | `<path>: <reason>` | opens the built-in preset |
| `NAME` is no preset | `Window preset not found: <name>` | opens the default preset |
| the state directory or `konsolestaterc` cannot be read or written | `<path>: <reason>` | opens the window |
| no `konsole` on `PATH` | `Konsole not found` | exit status 1 |
| the Python path contains `=` (`env` would read it as a variable) | `Python path contains "="` | exit status 1 |
| `os.execvpe` fails | `Cannot start Konsole: <error>` | exit status 1 |

Konsole facts (Konsole 26.08.3, KDE Plasma on Wayland):

- Without `--separate` a running Konsole process opens the window, with its own environment and state.
- `TerminalColumns` and `TerminalRows` apply only when `konsolestaterc` holds no window size; Konsole writes the
  size there when the window closes. The state directory of the tool keeps the remembered size of the user's
  other Konsole windows apart.
- Ctrl+scroll changes the font size by 1 point per step. Konsole ignores the font change of OSC 50 and has no
  D-Bus call for the font, so the font of an open window cannot be read or set by the tool.
- Konsole answers `CSI 16 t` with the cell size in pixels: `CSI 6 ; <height> ; <width> t`.
- Which monitor a window opens on is decided by KWin; the tool does not set it.

### Saving the window

`W` (Shift+w) saves the current window as a preset. It works in a window opened by `--open-window`
(`--window` and `--window-font` set); otherwise the message line shows
`Open the tool from the menu to save its window` and nothing opens.

Cell size: after curses starts, and again on `W`, the tool writes `CSI 16 t` and reads the answer for up to
200 ms. Bytes read that are not the answer are passed on as keys. No answer: the cell size is unknown.

`W` opens the box `Save window` (section 14b):

| Row | Value |
|---|---|
| `Name` | starts with the name of `--window`; typed characters are added up to 40, Backspace removes the last one |
| `Font` | the family of `--window-font` and the estimated size: `<size of --window-font> × <cell height now> / <cell height at start>`, rounded half up, from 4 to 100; the size of `--window-font` when a cell size is unknown. ↑ / ↓ add or take 1 (4 to 100) |
| `Size` | the terminal size in cells when `W` was pressed |
| `Default` | `yes` when the settings have no preset, the `--window` preset is the default preset, or the settings cannot be read; `no` otherwise. Tab flips it |

Cell heights are whole pixels, so the estimate can be one point off; the ↑ / ↓ keys correct it.

Enter: the name is stripped; `Name is empty` when nothing is left. A name that is not a preset when 9 presets
exist: `At most 9 window presets`. Otherwise the table `[windows."<name>"]` gets `font`, `font_size`,
`columns` and `rows` (tomlkit; other keys, comments and the other presets stay; the file and the directory are
created when missing); `Default: yes` sets `default_window` to the name, `Default: no` removes `default_window`
when it names this preset. Then the menu entry is written again (section 14c), so its actions follow the
presets. The message line shows `Window saved: <name>` and the box closes; on an error it shows the message
(`Save window failed: <message>` for a settings or write error) and the box stays. Esc closes the box. Other
keys do nothing while the box is open; pad input and the chord work.

The window size changes the next time the preset opens; the open window keeps its size.

## 15. Hardware probe results

Probed on 2026-11-27 with both dongles connected over USB, pads in X-input mode.

| Field | BIGBIG WON dongle | 8BitDo dongle |
|---|---|---|
| Vendor / product | `413d` / `2104` | `2dc8` / `310a` |
| Version | `0x0100` | `0x0114` |
| evdev name | `Black Shark Green Ghost Gamepad` | `8BitDo Ultimate 2C Wireless Controller` |
| Kernel driver | `xpad` (USB interface 0, class `ff`/`5d`/`01`) | `xpad` (USB interface 0, class `ff`/`5d`/`01`) |
| Keys | `BTN_A` `BTN_B` `BTN_X` `BTN_Y` `BTN_TL` `BTN_TR` `BTN_SELECT` `BTN_START` `BTN_MODE` `BTN_THUMBL` `BTN_THUMBR` | same |
| Sticks | `ABS_X` `ABS_Y` `ABS_RX` `ABS_RY`: −32768 … 32767, fuzz 16, flat 128 | same |
| Triggers | `ABS_Z` `ABS_RZ`: 0 … 255 | same |
| D-pad | `ABS_HAT0X` `ABS_HAT0Y`: −1 … 1 | same |
| Force feedback | `FF_RUMBLE` and others | same |
| Event node ACL | `uaccess` for the session user | same |
| Other USB interfaces | 1: HID keyboard (`2.4G XBOX 360 For Windows Keyboard`, own evdev node); 2: vendor HID (usage page `0xff7a`) | 1: HID keyboard; 2: vendor HID (usage page `0xff7a`) |
| hidraw nodes | interfaces 1 and 2, mode `0600 root` | interfaces 1 and 2, `uaccess` for the session user |

Both pads report the same key codes and axis ranges as the virtual pad, so normalization returns the input
unchanged for them. Gamepad input arrives only through the `xpad` interface; the hidraw nodes belong to the
keyboard and vendor interfaces.

With the pad switched off, the dongles enumerate with other IDs and have no event node with the pad layout:
BIGBIG WON `413d:2106` (`Zikway HID zk`), 8BitDo `2dc8:301c` (`8BitDo IDLE`). Event node numbers change between
connections (the BIGBIG WON pad was `event26` and later `event28`).

## 16. Double input

The game may read the physical controller through a path that the grab does not block:

| Path | Blocked by grab | Notes |
|---|---|---|
| evdev `/dev/input/event*` | yes | |
| joydev `/dev/input/js*` | yes | |
| hidraw `/dev/hidraw*` | no | on both dongles only the keyboard and vendor interfaces have hidraw nodes (section 15) |
| Steam Input | no | disabled for the game |

Both dongles report their own VID/PID, not `045e:028e`, so these launch options hide the physical pads from SDL
without hiding the virtual pad:

```
SDL_GAMECONTROLLER_IGNORE_DEVICES=0x413d/0x2104,0x2dc8/0x310a %command%
```

`SDL_JOYSTICK_HIDAPI=0` turns off SDL's hidraw access.

Stage 6 result: SnowRunner (Proton, Steam Input disabled for the game) with the BIGBIG WON dongle used only the
virtual pad, without launch options. With the 8BitDo dongle, the game did not respond to the virtual pad at
`factor = 0.3` (section 6a), so it did not read the physical pad either.

Stage 10 result: The Ascent used only the virtual pad, and stick speed worked.

## 17. Module layout

```
src/controller_layout_swapper/
  __init__.py
  __main__.py        entry point: python -m controller_layout_swapper
  controls.py        Button, Trigger, Stick, StickAxis, DpadAxis, ranges, rest state
  events.py          PadEvent types
  normalize.py       raw → virtual pad range
  profile.py         TOML → Profile or ProfileError; default profile text
  profile_dir.py     profile directory, settings.toml, trash, FileProfileStore
  config.py          profile file load and save, error messages
  profile_edit.py    profile state and name written into profile text (tomlkit)
  swaps.py           swap pairs, control names and labels of the swap editor
  engine.py          mapping, swaps, master switch, transition, chord, stick speed and trigger routing
  speed.py           stick speed curve (section 6a)
  booster.py         trigger booster output (section 6b)
  evdev_codes.py     Control ↔ evdev code
  device.py          discovery, grab, read, disconnect (evdev)
  virtual_pad.py     uinput device (evdev)
  notify.py          notify-send
  launcher.py        menu entry: .desktop file, settings key `launcher`
  windows.py         window presets, Konsole command and state text, cell size, font size estimate
  konsole.py         default font, Konsole state directory, --open-window
  version.py         installed version and commit (`--version`)
  update.py          update from the TUI: uv lookup, uv tool upgrade, start again
  view.py            screen layout: cells and styles (section 14b)
  tui.py             curses loop, keys, colors
  app.py             main loop
tests/
  unit/              pure modules
  integration/       uinput: a test source pad created with uinput, grabbed by the tool, read back from
                     the virtual pad
  e2e/               the tool as a process: in a pseudo-terminal, and without a terminal
```

## 18. Engine contracts

```python
class Button(StrEnum):
    A = "a"; B = "b"; X = "x"; Y = "y"; LB = "lb"; RB = "rb"
    BACK = "back"; START = "start"; GUIDE = "guide"; L3 = "l3"; R3 = "r3"

class Trigger(StrEnum):
    LT = "lt"; RT = "rt"

class Stick(StrEnum):
    LEFT = "left_stick"; RIGHT = "right_stick"

class StickAxis(Enum):
    LX = auto(); LY = auto(); RX = auto(); RY = auto()

class DpadAxis(Enum):
    X = auto(); Y = auto()

@dataclass(frozen=True, slots=True)
class ButtonEvent:
    button: Button
    pressed: bool

@dataclass(frozen=True, slots=True)
class StickEvent:
    axis: StickAxis
    value: int                      # −32768 … 32767

@dataclass(frozen=True, slots=True)
class TriggerEvent:
    trigger: Trigger
    value: int                      # 0 … 255

@dataclass(frozen=True, slots=True)
class DpadEvent:
    axis: DpadAxis
    value: Literal[-1, 0, 1]

type PadEvent = ButtonEvent | StickEvent | TriggerEvent | DpadEvent

@dataclass(frozen=True, slots=True)
class ButtonSwap:
    first: Button
    second: Button                  # first != second, checked by the profile parser

@dataclass(frozen=True, slots=True)
class StickSwap: ...

@dataclass(frozen=True, slots=True)
class TriggerSwap: ...

@dataclass(frozen=True, slots=True)
class TriggerButtonSwap:
    trigger: Trigger
    button: Button

type Swap = ButtonSwap | StickSwap | TriggerSwap | TriggerButtonSwap

def swap_controls(swap: Swap) -> frozenset[Button | Trigger | Stick]: ...

@dataclass(frozen=True, slots=True)
class SwapEntry:
    label: str
    swap: Swap
    enabled: bool

@dataclass(frozen=True, slots=True)
class TriggerThresholds:
    press: float
    release: float

@dataclass(frozen=True, slots=True)
class Profile:
    name: str
    enabled: bool
    hold_ms: int
    thresholds: TriggerThresholds
    swaps: tuple[SwapEntry, ...]

# Parse errors (frozen dataclasses): TomlSyntaxError(message), MissingKey(path), UnknownKey(path),
# WrongType(path, expected), UnknownControl(path, name), InvalidPair(path), SelfSwap(path),
# DuplicateLabel(path, label), OutOfRange(path), ActiveOverlap(path, other)
type ProfileError = TomlSyntaxError | MissingKey | ... | ActiveOverlap

DEFAULT_PROFILE_TEXT: str

def parse_profile(text: str) -> Profile | ProfileError: ...

@dataclass(frozen=True, slots=True)
class AxisRange:
    minimum: int
    maximum: int                    # maximum > minimum

def normalize(raw: int, source: AxisRange, target: AxisRange) -> int: ...

@dataclass(frozen=True, slots=True)
class MasterChanged:
    enabled: bool

@dataclass(frozen=True, slots=True)
class Step:
    outputs: tuple[PadEvent, ...]
    master_changed: MasterChanged | None

@dataclass(frozen=True, slots=True)
class EngineState:
    master: bool
    swaps: tuple[bool, ...]

class Engine:
    def __init__(self, profile: Profile) -> None: ...
    def handle(self, event: PadEvent, now_ms: int) -> Step: ...
    def tick(self, now_ms: int) -> Step: ...
    def set_master(self, enabled: bool) -> Step: ...
    def set_swap(self, index: int, enabled: bool) -> Step: ...
    def release_all(self) -> tuple[PadEvent, ...]: ...
    @property
    def state(self) -> EngineState: ...
```

### Stage 3 contracts

```python
# evdev_codes.py
BUTTON_CODES: Mapping[Button, int]
TRIGGER_CODES: Mapping[Trigger, int]
STICK_CODES: Mapping[StickAxis, int]
DPAD_CODES: Mapping[DpadAxis, int]
type AxisRanges = Mapping[int, AxisRange]          # evdev ABS code → physical range

def to_pad_event(event_type: int, code: int, value: int, ranges: AxisRanges) -> PadEvent | None: ...
def to_evdev(event: PadEvent) -> tuple[int, int, int]: ...      # (type, code, value)

# device.py
REQUIRED_KEYS: frozenset[int]
REQUIRED_AXES: frozenset[int]

def is_candidate(keys: Collection[int], axes: Collection[int], sysfs_path: str) -> bool: ...
def find_pads() -> list[str]: ...                   # all candidates, event number order
def find_pad() -> str | None: ...                   # first of find_pads()

@dataclass(frozen=True, slots=True)
class Disconnected: ...

class PhysicalPad:
    @classmethod
    def open(cls, path: str) -> PhysicalPad: ...      # opens and grabs; raises OSError
    name: str
    path: str
    def fileno(self) -> int: ...
    def read(self) -> tuple[PadEvent, ...] | Disconnected: ...   # all pending events, non-blocking
    def close(self) -> None: ...

# virtual_pad.py
@dataclass(frozen=True, slots=True)
class AxisSpec:
    range: AxisRange
    fuzz: int = 0
    flat: int = 0

@dataclass(frozen=True, slots=True)
class DeviceSpec:
    name: str; vendor: int; product: int; version: int; phys: str
    keys: tuple[int, ...]
    axes: Mapping[int, AxisSpec]

VIRTUAL_PAD_SPEC: DeviceSpec                          # section 11
def create_uinput(spec: DeviceSpec) -> UInput: ...  # also used by tests for the test source pad

class VirtualPad:
    def __init__(self) -> None: ...                     # creates the uinput device (section 11)
    path: str                                           # event node
    def write(self, events: Sequence[PadEvent]) -> None: ...   # events, then SYN_REPORT; nothing when empty
    def close(self) -> None: ...
```

### Stage 4 contracts

```python
# config.py
def default_profile_path(env: Mapping[str, str]) -> Path: ...   # stage 15: replaced by profile_dir.config_dir

@dataclass(frozen=True, slots=True)
class ProfileNotFound:
    path: Path

@dataclass(frozen=True, slots=True)
class ProfileUnreadable:
    path: Path
    reason: str

@dataclass(frozen=True, slots=True)
class ProfileInvalid:
    path: Path
    error: ProfileError

type LoadError = ProfileNotFound | ProfileUnreadable | ProfileInvalid

def load_profile(path: Path, *, create_default: bool) -> Profile | LoadError: ...  # stage 15: load_profile(path)
def describe_profile_error(error: ProfileError) -> str: ...
def describe_load_error(error: LoadError) -> str: ...

# notify.py
def notification_command(enabled: bool, profile_name: str) -> list[str]: ...

class Notifier(Protocol):
    def master_changed(self, enabled: bool, profile_name: str) -> str | None: ...   # message for the TUI, if any

class DesktopNotifier: ...          # runs notification_command with subprocess.Popen
class SilentNotifier: ...           # --no-notify

# app.py
class PadSource(Protocol):          # PhysicalPad
    @property
    def name(self) -> str: ...
    @property
    def path(self) -> str: ...
    def fileno(self) -> int: ...
    def read(self) -> tuple[PadEvent, ...] | Disconnected: ...
    def close(self) -> None: ...

class PadSink(Protocol):            # VirtualPad
    def write(self, events: Sequence[PadEvent]) -> None: ...

type Opener = Callable[[str], PadSource]           # PhysicalPad.open
type Finder = Callable[[], str | None]             # find_pad

@dataclass(frozen=True, slots=True)
class FlipMaster: ...

@dataclass(frozen=True, slots=True)
class FlipSwap:
    index: int                                      # 0-based

@dataclass(frozen=True, slots=True)
class Quit: ...

type KeyAction = FlipMaster | FlipSwap | Quit

@dataclass(frozen=True, slots=True)
class Connected:
    name: str
    path: str

@dataclass(frozen=True, slots=True)
class Waiting: ...

@dataclass(frozen=True, slots=True)
class ScreenModel:
    device: Connected | Waiting
    profile_name: str
    master: bool
    swaps: tuple[tuple[str, bool], ...]             # (label, enabled)
    hold_ms: int
    message: str

class Session:
    def __init__(self, profile: Profile, sink: PadSink, notifier: Notifier, opener: Opener,
                 finder: Finder, device_path: str | None) -> None: ...
    def fileno(self) -> int | None: ...             # open pad, if any
    def on_readable(self, now_ms: int) -> None: ...
    def on_key(self, action: KeyAction, now_ms: int) -> None: ...
    def on_tick(self, now_ms: int) -> None: ...     # chord timer, reconnect attempts
    def shutdown(self) -> None: ...
    @property
    def quit_requested(self) -> bool: ...
    @property
    def screen(self) -> ScreenModel: ...

# tui.py
def key_action(key: int) -> KeyAction | None: ...
def render(model: ScreenModel) -> list[str]: ...
def run(session: Session) -> None: ...              # curses loop, 50 ms timeout

# __main__.py
@dataclass(frozen=True, slots=True)
class Options:
    profile: Path | None
    device: str | None
    notify: bool

def parse_args(argv: Sequence[str]) -> Options: ...
def main(argv: Sequence[str] | None = None) -> int: ...
```

### Stage 7 contracts

```python
# device.py
type RawEvent = tuple[int, int, int]                # (type, code, value)

@dataclass(frozen=True, slots=True)
class PadInfo:
    path: str
    name: str
    vendor: int
    product: int

def find_pads() -> list[PadInfo]: ...               # all candidates, event number order
def matching_pads(pads: Sequence[PadInfo], name: str | None) -> list[PadInfo]: ...  # substring, case ignored
def find_pad(name: str | None = None) -> str | None: ...   # path of the first match
def describe_pad(pad: PadInfo) -> str: ...          # "<path>  <vendor>:<product>  <name>"

@dataclass(frozen=True, slots=True)
class Batch:
    events: tuple[RawEvent, ...]                    # events of complete packets, SYN_REPORT removed
    resync: bool                                    # a dropped packet ended: read the device state

class PacketFilter:
    def feed(self, events: Iterable[RawEvent]) -> Batch: ...

class PhysicalPad:
    def state(self) -> tuple[PadEvent, ...]: ...    # current keys and axes as events; raises OSError

# app.py
class PadSource(Protocol):
    def state(self) -> tuple[PadEvent, ...]: ...    # added

# __main__.py
@dataclass(frozen=True, slots=True)
class Options:
    profile: Path | None
    device: str | None
    name: str | None
    notify: bool
    list_devices: bool
```

### Stage 8 contracts

```python
# profile.py
@dataclass(frozen=True, slots=True)
class StickSpeed:
    factor: float
    deadzone: float

@dataclass(frozen=True, slots=True)
class SpeedSettings:
    enabled: bool
    left: StickSpeed
    right: StickSpeed

DEFAULT_SPEED: SpeedSettings                        # off, factor 1.0, deadzone 0.0 for both
FACTOR_MIN = 0.1
FACTOR_MAX = 2.0
def valid_stick_speed(speed: StickSpeed) -> bool: ...
def stick_speed(settings: SpeedSettings, stick: Stick) -> StickSpeed: ...
def with_stick_speed(settings: SpeedSettings, stick: Stick, speed: StickSpeed) -> SpeedSettings: ...
# Profile gains: speed: SpeedSettings = DEFAULT_SPEED

# speed.py
RAMP = 0.05
def shape(x: int, y: int, speed: StickSpeed) -> tuple[int, int]: ...

# engine.py
class Engine:
    def set_speed_enabled(self, enabled: bool) -> Step: ...
    def set_stick_speed(self, stick: Stick, speed: StickSpeed) -> Step: ...   # ValueError when invalid
    def set_profile(self, profile: Profile) -> Step: ...                       # reload; keeps master
    @property
    def speed(self) -> SpeedSettings: ...

# app.py
@dataclass(frozen=True, slots=True)
class FlipSpeed: ...

@dataclass(frozen=True, slots=True)
class StepSpeed:
    stick: Stick
    up: bool

@dataclass(frozen=True, slots=True)
class StepDeadzone:
    stick: Stick
    up: bool

@dataclass(frozen=True, slots=True)
class Reload: ...

type KeyAction = FlipMaster | FlipSwap | FlipSpeed | StepSpeed | StepDeadzone | Reload | Quit
type Reloader = Callable[[], Profile | str]        # new profile, or the load error message
# ScreenModel gains: speed: SpeedSettings
# Session.__init__ gains: reloader: Reloader
```

### Stage 11 contracts

```python
# profile_edit.py
def with_speed(text: str, speed: SpeedSettings) -> str | ProfileError: ...
    # text must parse as a valid profile; the result parses with `speed`

# config.py
def save_speed(path: Path, speed: SpeedSettings) -> LoadError | None: ...   # None after writing

# app.py
@dataclass(frozen=True, slots=True)
class SaveSpeed: ...

@dataclass(frozen=True, slots=True)
class Saved:
    path: Path

type KeyAction = FlipMaster | FlipSwap | FlipSpeed | StepSpeed | StepDeadzone | SaveSpeed | Reload | Quit
type Saver = Callable[[SpeedSettings], Saved | str]   # saved, or the save error message
# Session.__init__ gains: saver: Saver
```

### Stage 12 contracts

```python
# profile_edit.py
@dataclass(frozen=True, slots=True)
class ProfileState:
    master: bool
    swaps: tuple[tuple[str, bool], ...]      # (label, enabled) in profile order
    speed: SpeedSettings

@dataclass(frozen=True, slots=True)
class SwapsDiffer: ...                       # swap labels of the text differ from the state

type EditError = ProfileError | SwapsDiffer
def with_switches(text: str, master: bool, swaps: tuple[tuple[str, bool], ...]) -> str | EditError: ...
def with_state(text: str, state: ProfileState) -> str | EditError: ...

# config.py
@dataclass(frozen=True, slots=True)
class SwapsChanged:
    path: Path

type SaveError = LoadError | SwapsChanged
def save_state(path: Path, state: ProfileState) -> SaveError | None: ...   # replaces save_speed
def describe_save_error(error: SaveError) -> str: ...

# app.py
@dataclass(frozen=True, slots=True)
class SaveProfile: ...                       # replaces SaveSpeed

type KeyAction = FlipMaster | FlipSwap | FlipSpeed | StepSpeed | StepDeadzone | SaveProfile | Reload | Quit
type Saver = Callable[[ProfileState], Saved | str]
```

### Stage 13–15 contracts

```python
# profile_dir.py (profile directory, settings, trash)
PROFILES_DIR = "profiles"
SETTINGS_FILE = "settings.toml"
LEGACY_PROFILE_FILE = "profile.toml"
DEFAULT_PROFILE_FILE = "one-hand-right.toml"

@dataclass(frozen=True, slots=True)
class ConfigDir:
    root: Path
    @property
    def profiles(self) -> Path: ...
    @property
    def settings(self) -> Path: ...

def config_dir(env: Mapping[str, str]) -> ConfigDir: ...        # replaces config.default_profile_path
def trash_dir(env: Mapping[str, str]) -> Path: ...              # $XDG_DATA_HOME/Trash

@dataclass(frozen=True, slots=True)
class ProfileFile:
    path: Path
    name: str

@dataclass(frozen=True, slots=True)
class BrokenProfileFile:
    path: Path
    message: str                                                # describe_load_error text

type ProfileEntry = ProfileFile | BrokenProfileFile

@dataclass(frozen=True, slots=True)
class SettingsInvalid:
    path: Path
    reason: str

def prepare_profiles(directory: ConfigDir) -> SaveError | None: ...
def list_profiles(directory: Path) -> tuple[ProfileEntry, ...]: ...
def read_default(directory: ConfigDir) -> Path | None | SettingsInvalid: ...
def write_default(directory: ConfigDir, profile: Path | None) -> SaveError | SettingsInvalid | None: ...
def profile_slug(name: str) -> str: ...
def create_profile(directory: Path, name: str, text: str) -> Path | SaveError: ...
def rename_profile(path: Path, name: str) -> Path | SaveError: ...
def trash_profile(path: Path, trash: Path, now: datetime) -> SaveError | None: ...

class FileProfileStore: ...                                     # ProfileStore on a ConfigDir

# profile_edit.py
def with_name(text: str, name: str) -> str | ProfileError: ...
# ProfileState.master is renamed to on_load

# app.py
class ProfileStore(Protocol):
    def entries(self) -> tuple[ProfileEntry, ...]: ...
    def default(self) -> Path | None: ...
    def load(self, path: Path) -> Profile | str: ...                      # profile or message
    def save(self, path: Path, state: ProfileState) -> str | None: ...    # message on error
    def create(self, name: str, source: Path | None, state: ProfileState | None) -> Path | str: ...
    def set_default(self, path: Path) -> str | None: ...
    def rename(self, path: Path, name: str) -> Path | str: ...            # new path or message
    def delete(self, path: Path) -> str | None: ...                       # message on error

@dataclass(frozen=True, slots=True)
class Loaded:
    path: Path
    profile: Profile

@dataclass(frozen=True, slots=True)
class NoProfile:
    message: str

type StartProfile = Loaded | NoProfile
# Session(start: StartProfile, sink, notifier, opener, finder, device_path, store); Reloader and Saver go

# key actions added: FlipOnLoad, OpenProfiles, MoveSelection(step: int), LoadSelected, SetDefaultSelected,
# NewProfile, RenameSelected, DeleteSelected, TypeText(text: str), DeleteText, ConfirmName, SaveAndSwitch,
# DiscardAndSwitch, ConfirmDelete, CloseOverlay

@dataclass(frozen=True, slots=True)
class ListEntry:
    file: str
    label: str            # the profile name, or the load error
    active: bool
    default: bool
    loadable: bool

@dataclass(frozen=True, slots=True)
class ProfileList:
    entries: tuple[ListEntry, ...]
    selected: int

@dataclass(frozen=True, slots=True)
class UnsavedPrompt:
    profile_name: str
    target_name: str

@dataclass(frozen=True, slots=True)
class NameEntry:
    text: str
    renaming: str | None     # file name of the profile being renamed; None for a new profile

@dataclass(frozen=True, slots=True)
class DeletePrompt:
    file: str
    name: str

type Overlay = ProfileList | UnsavedPrompt | NameEntry | DeletePrompt
# ScreenModel gains: profile_file: str | None, on_load: bool, default: bool, unsaved: bool,
#                    overlay: Overlay | None

# tui.py
def key_action(key: int | str, overlay: Overlay | None) -> KeyAction | None: ...   # get_wch keys

# config.py
def load_profile(path: Path) -> Profile | LoadError: ...       # create_default and default_profile_path go

# __main__.py
def start_profile(profile: Path | None, directory: ConfigDir) -> StartProfile | str: ...  # str: exit 2
```

### Stage 16 contracts

```python
# view.py (pure)
class Style(Enum):
    NORMAL, STRONG, DIM, TITLE, KEY, ACCENT, BORDER, ON, OFF, BADGE_ON, BADGE_OFF, WARN, ERROR, SUCCESS, SELECTED

@dataclass(frozen=True, slots=True)
class Span:
    text: str
    style: Style

type Row = tuple[Span, ...]          # adjacent cells of one style form one span

MIN_WIDTH = 80
MIN_HEIGHT = 20
def cell_width(text: str) -> int: ...
def render(model: ScreenModel, width: int, height: int) -> tuple[Row, ...]: ...   # moved from tui.py

# app.py
class Tone(Enum):
    INFO, SUCCESS, ERROR
# ScreenModel gains: tone: Tone
# NameEntry gains: file: str          # file name the profile gets; "" while the name is empty

# profile_dir.py
def profile_file_name(name: str, taken: Collection[str], current: str | None) -> str: ...
#   the first of <slug>.toml, <slug>-2.toml, … that is current or not in taken

# tui.py
COLOR_PAIRS: Mapping[int, tuple[int, int]]
def style_attributes(*, colors: bool) -> Mapping[Style, tuple[int, int]]: ...   # (color pair, attribute bits)
```

### Stage 29a contracts

```python
# update.py
@dataclass(frozen=True, slots=True)
class UvTool:                     # uv-receipt.toml in the environment
    version: str                  # installed_label()

@dataclass(frozen=True, slots=True)
class OtherInstall:               # no uv-receipt.toml
    prefix: str                   # home_relative(prefix, home)

type Installation = UvTool | OtherInstall

def home_relative(path: Path, home: Path) -> str: ...      # "~", "~/<rest>", or str(path) outside home
def installation(prefix: Path, home: Path) -> Installation: ...   # replaces update_version

# app.py
# Session(..., *, installation: Installation, window=None, windows=None)   replaces update_version
# NOT_UV_TOOL = "Not a uv tool install"; U with OtherInstall(prefix) shows f"{NOT_UV_TOOL}: {prefix}"
# __main__.main: Session(..., installation=installation(Path(sys.prefix), Path(os.path.expanduser("~"))))
```

### Stage 29 contracts

```python
# profile.py
THRESHOLD_MIN = 0.05
THRESHOLD_MAX = 0.95
DEFAULT_THRESHOLD = 0.1

@dataclass(frozen=True, slots=True)
class TriggerAsButton:            # section 6, "Trigger as button"
    trigger: Trigger
    threshold: float

type PairSwap = ButtonSwap | StickSwap | TriggerSwap | TriggerButtonSwap
type Swap = PairSwap | TriggerAsButton

@dataclass(frozen=True, slots=True)
class ButtonMode:                 # the control a TriggerAsButton entry covers
    trigger: Trigger
type SharedControl = SwapControl | ButtonMode

def swap_controls(swap: Swap) -> frozenset[SharedControl]: ...   # TriggerAsButton(t, _) → {ButtonMode(t)}
def make_swap(first: SwapControl, second: SwapControl) -> PairSwap | None: ...   # pairs only, as before
def valid_threshold(value: float) -> bool: ...                   # 0.05 ≤ value ≤ 0.95

@dataclass(frozen=True, slots=True)
class MixedSwap:                  # pair and as_button in one swap
    path: str
# ProfileError gains MixedSwap; config.describe_profile_error: "<path>: a swap has either pair or as_button";
# OutOfRange of swaps[<i>].threshold: "must be 0.05 to 0.95"

# swaps.py
@dataclass(frozen=True, slots=True)
class AsButton: ...               # the "As button" partner of LT and RT
type Partner = SwapControl | AsButton
def partners(first: SwapControl, swaps: Sequence[Swap]) -> tuple[Partner, ...]: ...
#   AsButton() last for a trigger without a TriggerAsButton entry in swaps
def partner_name(partner: Partner) -> str: ...                   # control_name, or "As button"
def new_swap(first: SwapControl, partner: Partner) -> Swap | None: ...
#   AsButton → TriggerAsButton(first, DEFAULT_THRESHOLD) for a trigger; None for other controls
def pair_controls(swap: PairSwap) -> tuple[SwapControl, SwapControl]: ...
def pair_names(swap: PairSwap) -> tuple[str, str]: ...
def pair_text(swap: Swap) -> str: ...                            # "LB ↔ RT", "RT as button, 10%"
# percent (stage 28) also gives the threshold percentage
def auto_label(swap: Swap, taken: Collection[str]) -> str: ...   # "RT button", "RT button 2"

# engine.py
Engine.set_threshold(index: int, threshold: float) -> Step
#   IndexError: no swap at index; ValueError: not a TriggerAsButton entry, or threshold outside 0.05 … 0.95
#   not a state change: the game trigger is recomputed with the new levels

# profile_edit.py: with_swaps sets threshold of a kept TriggerAsButton entry when it changed; an added one
# gets label, as_button, threshold, enabled

# app.py
# StepValue in the swap editor steps the threshold of the selected TriggerAsButton entry; nothing on others
# _ChoosingPartner.options: tuple[Partner, ...]
# SwapListEntry gains: threshold: int | None = None   # percent of a TriggerAsButton entry, None for a pair swap
# messages: "<label>: threshold <p>%", with " (limit)" when the step does nothing; INFO

# tui.py: in SwapEditor ← StepValue(False), → StepValue(True)

# view.py: EDITOR_KEYS gains ("←→", "threshold") before ("Esc", "close"); two key rows below 50 content cells
```

### Stage 28 contracts

```python
# profile.py
FULL_AT_MIN = 0.1
FULL_AT_MAX = 1.0

@dataclass(frozen=True, slots=True)
class BoosterSettings:
    enabled: bool
    lt: float                     # full_at of the game LT
    rt: float                     # full_at of the game RT

DEFAULT_BOOSTER = BoosterSettings(enabled=False, lt=1.0, rt=1.0)
def valid_full_at(value: float) -> bool: ...                     # 0.1 ≤ value ≤ 1.0
def full_at(settings: BoosterSettings, trigger: Trigger) -> float: ...
def with_full_at(settings: BoosterSettings, trigger: Trigger, value: float) -> BoosterSettings: ...
# Profile gains: booster: BoosterSettings = DEFAULT_BOOSTER
# DEFAULT_PROFILE_TEXT gains the [booster] section: toggle off, full_at 1.0 for lt and rt

# booster.py (pure)
def boost(value: int, full_at: float) -> int: ...               # min(255, round(value / full_at))

# engine.py
Engine.set_booster_enabled(enabled: bool) -> Step
Engine.set_full_at(trigger: Trigger, full_at: float) -> Step     # ValueError outside 0.1 … 1.0
Engine.booster -> BoosterSettings                                # property
#   both recompute the game triggers from the current physical values; not state changes

# profile_edit.py
# ProfileState gains: booster: BoosterSettings
def with_booster(text: str, booster: BoosterSettings) -> str | ProfileError: ...
# with_state writes the booster after the speed

# config.py: _RANGES gains "booster.lt.full_at" and "booster.rt.full_at": "must be 0.1 to 1"

# swaps.py
def percent(value: float) -> int: ...                            # round(value × 100), for <p> in the texts

# app.py
class FlipBooster: ...            # MainAction (t); also acts in the booster box
class OpenBooster: ...            # MainAction (T)
@dataclass(frozen=True, slots=True)
class StepValue:                  # OverlayAction (← / →): full_at in the booster box, threshold in the swap editor
    up: bool
@dataclass(frozen=True, slots=True)
class BoosterBox:                 # Overlay
    booster: BoosterSettings
    selected: Trigger
# MoveSelection and CloseOverlay also act in the booster box
# ScreenModel gains: booster: BoosterSettings
# messages: "Booster: on|off", "LT booster: full at <p>%", "RT booster: full at <p>%",
#           with " (limit)" when the step does nothing; INFO

# tui.py
# "t" → FlipBooster(), "T" → OpenBooster() on the main screen
# in BoosterBox: ↑ MoveSelection(-1), ↓ MoveSelection(1), ← StepValue(False), → StepValue(True),
#                "t" FlipBooster(), "T" and Esc CloseOverlay()

# view.py: KeyRow("t", "booster on/off") after "c v"; KeyRow("t", "trigger booster") after the Shift "c v";
# BOOSTER_HEIGHT = 3; WIDE_MIN_HEIGHT = 22; MIN_HEIGHT = 22
```

### Stage 27 contracts

```python
# tui.py: "Q" → Quit() on the main screen; "q" maps to nothing
# view.py: KeyRow("q", "quit") is the last row, below SectionRow("with Shift"); COMPACT_KEYS ends with ("Q", "quit")
```

### Stage 26 contracts

```python
# windows.py (pure: presets, Konsole command and state text, cell size answer, font size estimate)
WINDOWS_KEY = "windows"
DEFAULT_WINDOW_KEY = "default_window"
MAX_WINDOWS = 9
WINDOW_NAME_LIMIT = 40
FONT_SIZES = range(4, 101)
COLUMNS = range(48, 1001)
ROWS = range(20, 1001)
BUILT_IN_NAME = "Default"
BUILT_IN_COLUMNS = 100
BUILT_IN_ROWS = 30
CELL_QUERY = b"\x1b[16t"
KONSOLE = "konsole"
WINDOW_TITLE = "Controller Layout Swapper"
WINDOW_ICON = "input-gaming"
STATE_VARIABLE = "XDG_STATE_HOME"

@dataclass(frozen=True, slots=True)
class Font:
    family: str
    size: int

FALLBACK_FONT = Font("Hack", 10)

@dataclass(frozen=True, slots=True)
class WindowPreset:
    name: str
    font: str | None            # the family; None: the family of the default font
    font_size: int
    columns: int
    rows: int

@dataclass(frozen=True, slots=True)
class WindowPresets:
    presets: tuple[WindowPreset, ...]     # file order
    default: str | None                   # default_window

NO_PRESETS = WindowPresets((), None)

def parse_windows(values: Mapping[str, object]) -> WindowPresets | str: ...   # str: the settings error reason
def valid_window_name(name: str) -> bool: ...
def default_name(presets: WindowPresets) -> str | None: ...   # default_window, else the first preset's name
def default_preset(presets: WindowPresets, font: Font) -> WindowPreset: ...   # default_window, first, built-in
def find_preset(presets: WindowPresets, name: str) -> WindowPreset | None: ...
def qt_font(text: str) -> Font | None: ...              # "<family>,<size>,…"; None without a usable value
def parse_font_text(text: str) -> Font | None: ...      # "<family>,<size>" of --window-font, size 4 to 100
def font_text(font: Font) -> str: ...                   # "<family>,<size>"
def window_font(preset: WindowPreset, default: Font) -> Font: ...
def konsole_command(
    preset: WindowPreset,
    font: Font,
    tool: Sequence[str],                                 # [<python>, "-m", "controller_layout_swapper"]
    options: Sequence[str],
    user_state: str | None,
) -> list[str]: ...                                      # section 14d, step 3
def without_window_size(text: str) -> str: ...          # konsolestaterc text, step 2
def ini_value(text: str, group: str, key: str) -> str | None: ...   # INI text of KDE; the last value counts

@dataclass(frozen=True, slots=True)
class CellSize:
    height: int
    width: int

def parse_cell_answer(data: bytes) -> tuple[CellSize | None, bytes]: ...   # the answer, the other bytes
def estimate_font_size(opened: int, start: CellSize | None, now: CellSize | None) -> int: ...

# profile_dir.py
def read_windows(directory: ConfigDir) -> WindowPresets | SettingsInvalid: ...

@dataclass(frozen=True, slots=True)
class TooManyWindows:
    pass

def write_window(
    directory: ConfigDir, preset: WindowPreset, *, default: bool
) -> ProfileUnreadable | SettingsInvalid | TooManyWindows | None: ...   # preset.font is a family here

def config_home(env: Mapping[str, str]) -> Path: ...     # $XDG_CONFIG_HOME, ~/.config (config_dir uses it)
def state_home(env: Mapping[str, str]) -> Path: ...      # $XDG_STATE_HOME, ~/.local/state

# konsole.py (files and the process)
STATE_FILE = "konsolestaterc"
NO_KONSOLE = "Konsole not found"
EQUALS_IN_PATH = 'Python path contains "="'
def konsole_state_dir(env: Mapping[str, str]) -> Path: ...   # <state home>/controller-layout-swapper/konsole
def default_font(env: Mapping[str, str]) -> Font: ...        # section 14d, "Default font"
def open_window(
    name: str | None,
    options: Sequence[str],
    directory: ConfigDir,
    env: Mapping[str, str],
    python: str,
    notifier: Notifier,
    which: Callable[[str], str | None] = shutil.which,
    execvpe: Callable[[str, list[str], Mapping[str, str]], NoReturn] = os.execvpe,
) -> int: ...                                              # returns only when Konsole does not start

class FileWindowStore:                                     # the WindowStore of app.py on settings.toml
    def __init__(self, directory: ConfigDir, after_save: Callable[[], None]) -> None: ...
    # after_save runs after a preset is written: __main__ writes the menu entry again

# launcher.py
def desktop_entry(python: Path, windows: Sequence[str] | None = None) -> str | ControlCharacterInPath: ...
#   windows None: the entry without Konsole; a sequence: the Konsole entry with one action per preset name
def ensure_launcher(
    directory: ConfigDir, applications: Path, python: Path, *, konsole: bool = False
) -> LauncherResult: ...
OPEN_WINDOW = "--open-window"
WINDOW_ACTION = "window-{number}"

# app.py
@dataclass(frozen=True, slots=True)
class OpenedWindow:
    name: str
    font: Font

@dataclass(frozen=True, slots=True)
class WindowMeasure:
    columns: int
    rows: int
    cell: CellSize | None

class WindowMeter(Protocol):
    def measure(self) -> WindowMeasure: ...

class WindowStore(Protocol):
    def is_default(self, name: str) -> bool: ...          # no presets, the default preset, or unreadable settings
    def save(self, preset: WindowPreset, *, default: bool) -> TooManyWindows | str | None: ...
    # str: the settings or write error text

# MainAction gains OpenWindowSave(); OverlayAction gains StepFontSize(up: bool), FlipDefault()
# TypeText, DeleteText, ConfirmName and CloseOverlay also act in the save window box
@dataclass(frozen=True, slots=True)
class WindowSaveBox:
    name: str
    family: str
    font_size: int
    columns: int
    rows: int
    default: bool

# Overlay gains WindowSaveBox
# Session(..., *, update_version=None, window: OpenedWindow | None = None, windows: WindowStore | None = None)
# Session.on_screen(meter: WindowMeter) -> None    once after curses starts; measures the start cell size
#                                                  only when window is set, so a terminal outside a preset
#                                                  window gets no query
# messages: "Window saved: <name>" SUCCESS; "Save window failed: <message>", "At most 9 window presets",
#           "Open the tool from the menu to save its window" ERROR; "Name is empty" as before

# tui.py
# "W" → OpenWindowSave() on the main screen; in WindowSaveBox: ↑ StepFontSize(True), ↓ StepFontSize(False),
# Tab FlipDefault(), Enter ConfirmName(), Esc CloseOverlay(), Backspace DeleteText(), characters TypeText
CELL_TIMEOUT_S = 0.2
def read_cell_answer(fd: int, timeout_s: float, clock: Callable[[], float] = time.monotonic) -> bytes: ...
#   bytes read until they hold a cell size answer, the input ends or timeout_s passes
class TerminalMeter:                                       # the WindowMeter of app.py
    def __init__(self, window, stdin: int, stdout: int, push_back=curses.ungetch, timeout_s=CELL_TIMEOUT_S): ...
    def measure(self) -> WindowMeasure: ...
#   writes CELL_QUERY to stdout, reads stdin with read_cell_answer, passes the other bytes back (in order)
# run() calls session.on_screen(TerminalMeter(...)) before the first tick

# view.py: KeyRow("w", "save window") before KeyRow("u", ...); WIDE_MIN_HEIGHT = 20; MIN_HEIGHT = 20

# __main__.py
# Options gains: open_window: str | None = None ("" for --open-window without NAME),
#                window: OpenedWindow | None = None (from --window and --window-font)
# main: --open-window runs open_window(...) before the terminal check and returns its status;
#       update_launcher passes konsole=shutil.which("konsole") is not None; Session gets window=options.window
#       and windows=FileWindowStore(directory, <update_launcher with the same arguments>)
def update_launcher(
    directory: ConfigDir, env: Mapping[str, str], python: str, notifier: Notifier, *, konsole: bool = False
) -> None: ...
def window_options(options: Options) -> list[str]: ...   # --profile, --device, --name, --no-notify as given
```

### Stage 25 contracts

```python
# swaps.py
ALL_CONTROLS: tuple[SwapControl, ...]                     # order of section 10
LABEL_LIMIT = 40
def control_name(control: SwapControl) -> str: ...       # "LB", "Left stick"
def pair_controls(swap: Swap) -> tuple[SwapControl, SwapControl]: ...       # in the order of ALL_CONTROLS
def pair_names(swap: Swap) -> tuple[str, str]: ...       # file names: ("lb", "rt")
def pair_text(swap: Swap) -> str: ...                    # "LB ↔ RT"
def first_controls(swaps: Sequence[Swap]) -> tuple[SwapControl, ...]: ...
def partners(first: SwapControl, swaps: Sequence[Swap]) -> tuple[SwapControl, ...]: ...
def auto_label(swap: Swap, taken: Collection[str]) -> str: ...

@dataclass(frozen=True, slots=True)
class LabelEmpty: ...
@dataclass(frozen=True, slots=True)
class LabelTaken:
    label: str
type LabelError = LabelEmpty | LabelTaken
def check_label(text: str, taken: Collection[str]) -> str | LabelError: ...   # the stripped label

# profile.py
def make_swap(first: SwapControl, second: SwapControl) -> Swap | None: ...   # None: not a pair (section 6)
# _parse_pair uses make_swap; swaps.py imports it from profile.py

# profile_edit.py
@dataclass(frozen=True, slots=True)
class SwapState:
    label: str
    swap: Swap
    enabled: bool
    origin: int | None             # index in ProfileState.base; None: added in the TUI

@dataclass(frozen=True, slots=True)
class ProfileState:
    on_load: bool
    base: tuple[str, ...]          # swap labels of the file the state comes from, in order
    swaps: tuple[SwapState, ...]   # swaps from the file in file order, then the added ones
    speed: SpeedSettings
def saved_state(profile: Profile) -> ProfileState: ...      # origins 0 … n−1, base = the labels
def with_swaps(
    text: str, on_load: bool, base: tuple[str, ...], swaps: tuple[SwapState, ...]
) -> str | EditError: ...      # replaces with_switches; section 10
# with_swaps and with_state: SwapsDiffer when the file labels are not base; ValueError when the origins are not
# increasing indices of base or an added swap comes before a swap from the file

# app.py
class OpenSwaps: ...          # MainAction (e)
class NewSwap: ...            # OverlayAction (n in the swap editor)
class ChooseSelected: ...     # OverlayAction (Enter in a control list)
# MoveSelection, RenameSelected, DeleteSelected, ConfirmDelete, TypeText, DeleteText, ConfirmName and
# CloseOverlay also act in the swap editor and its boxes

@dataclass(frozen=True, slots=True)
class SwapListEntry:
    label: str
    pair: str
    enabled: bool
@dataclass(frozen=True, slots=True)
class SwapEditor:             # Overlay
    entries: tuple[SwapListEntry, ...]
    selected: int
@dataclass(frozen=True, slots=True)
class ControlPicker:          # Overlay
    title: str
    options: tuple[str, ...]
    selected: int
@dataclass(frozen=True, slots=True)
class LabelEntry:             # Overlay
    text: str
@dataclass(frozen=True, slots=True)
class SwapDeletePrompt:       # Overlay
    label: str
    pair: str

# view.py: KeyRow("e", "edit swaps") after "1-9"; WIDE_MIN_HEIGHT = 19; MIN_HEIGHT = 19
```

### Stage 24 contracts

```python
# view.py
@dataclass(frozen=True, slots=True)
class KeyRow:
    key: str
    description: str

@dataclass(frozen=True, slots=True)
class SectionRow:
    title: str                                              # "with Shift"

type ControlRow = KeyRow | SectionRow
def controls(hold_ms: int) -> tuple[ControlRow, ...]: ...   # was tuple[tuple[str, str], ...]
MIN_HEIGHT = 18                                             # was 17
```

### Stage 23 contracts

```python
# update.py
RECEIPT_FILE = "uv-receipt.toml"
def is_uv_tool(prefix: Path) -> bool: ...
def update_version(prefix: Path) -> str | None: ...        # installed_label() when is_uv_tool(prefix), else None
def find_uv(env: Mapping[str, str]) -> Path | None: ...
def upgrade_command(uv: Path) -> list[str]: ...                          # [uv, "tool", "upgrade", DIST_NAME]
def restart_command(python: str, argv: Sequence[str]) -> list[str]: ...  # [python, "-m", MODULE, *argv]

class UpdateIO(Protocol):
    def run(self, command: Sequence[str]) -> int: ...       # exit status; 130 after Ctrl+C
    def say(self, line: str) -> None: ...
    def wait(self) -> bool: ...                             # True: Enter or end of input; False: Ctrl+C
    def replace(self, command: Sequence[str]) -> OSError: ...   # os.execv; returns only its error

def update_and_restart(env: Mapping[str, str], python: str, argv: Sequence[str], io: UpdateIO) -> int: ...
class TerminalIO: ...                                       # UpdateIO on the terminal; run: 127 when not started

# version.py
def version_label(version: str, direct_url: str | None) -> str: ...   # "0.2.0 (dbd838a)"
def installed_label(name: str = DIST_NAME) -> str: ...
# version_text and installed_version prepend DIST_NAME to the label

# app.py
class RequestUpdate: ...      # MainAction (U)
class ConfirmUpdate: ...      # OverlayAction (y in the update prompt)
@dataclass(frozen=True, slots=True)
class UpdatePrompt:           # Overlay
    version: str
# Session(..., *, update_version: str | None = None)   None: not an installation made with uv tool install
# NOT_UV_TOOL = "Update works only for an installation made with uv tool install"
# __main__.main: Session(..., update_version=update_version(Path(sys.prefix))); after the clean-up, with
# session.update_requested: return update_and_restart(os.environ, sys.executable, <arguments>, TerminalIO())
# Session.update_requested: bool

# view.py: controls() rows "w r  save/reload profile" and "U  update the tool" replace "w" and "r"
```

### Stage 22 contracts

```python
# version.py
DIST_NAME = "controller-layout-swapper"
def version_text(version: str, direct_url: str | None) -> str: ...   # direct_url: text of direct_url.json
def installed_version(name: str = DIST_NAME) -> str: ...               # version_text of the installed package

# __main__.py: parse_args gains --version (argparse "version" action with installed_version())
```

### Stage 21 contracts

```python
# launcher.py
LAUNCHER_FILE = "controller-layout-swapper.desktop"
MODULE = "controller_layout_swapper"

def applications_dir(env: Mapping[str, str]) -> Path: ...      # $XDG_DATA_HOME/applications

@dataclass(frozen=True, slots=True)
class ControlCharacterInPath:
    path: Path

def desktop_entry(python: Path) -> str | ControlCharacterInPath: ...

@dataclass(frozen=True, slots=True)
class Added:
    path: Path

@dataclass(frozen=True, slots=True)
class Updated:
    path: Path

@dataclass(frozen=True, slots=True)
class Unchanged:
    path: Path

@dataclass(frozen=True, slots=True)
class LauncherOff:
    pass

@dataclass(frozen=True, slots=True)
class LauncherFailed:
    path: Path
    reason: str

type LauncherResult = Added | Updated | Unchanged | LauncherOff | LauncherFailed

def ensure_launcher(directory: ConfigDir, applications: Path, python: Path) -> LauncherResult: ...

@dataclass(frozen=True, slots=True)
class Removed:
    path: Path

@dataclass(frozen=True, slots=True)
class NotPresent:
    path: Path

type RemoveResult = Removed | NotPresent | LauncherFailed

def remove_launcher(directory: ConfigDir, applications: Path) -> RemoveResult: ...

# profile_dir.py
LAUNCHER_KEY = "launcher"
def read_launcher(directory: ConfigDir) -> bool | SettingsInvalid: ...   # True when missing
def write_launcher(
    directory: ConfigDir, *, enabled: bool
) -> ProfileUnreadable | SettingsInvalid | None: ...
def data_home(env: Mapping[str, str]) -> Path: ...    # $XDG_DATA_HOME; trash_dir uses it

# notify.py
def message_command(text: str, program: str = NOTIFY_PROGRAM) -> list[str]: ...
# Notifier gains: def show(self, text: str) -> str | None   (message when it fails)

# virtual_pad.py
UINPUT_PATH = Path("/dev/uinput")

class UinputAccess(Enum):
    OK = auto()
    MISSING = auto()
    NO_ACCESS = auto()

def uinput_access(path: Path = UINPUT_PATH) -> UinputAccess: ...

# __main__.py
# Options gains: remove_launcher: bool = False
def update_launcher(
    directory: ConfigDir, env: Mapping[str, str], python: str, notifier: Notifier
) -> None: ...                     # ensure_launcher, then notifier.show(launcher_notice(...))
def launcher_notice(result: LauncherResult) -> str | None: ...       # notification summary
def virtual_pad_error(error: str, access: UinputAccess) -> str: ...  # stderr text without the final newline
```

### Stage 19 contracts

```python
# view.py
SWAP_GAP = 3        # spaces between swaps in a line
# WIDE_SWAP_COLUMNS and COMPACT_SWAP_COLUMNS are removed
```

### Stage 18 contracts

```python
# view.py
WIDE_MIN_HEIGHT = 18
MIN_WIDTH = 48
MIN_HEIGHT = 17
SWITCH_WIDTH = 18
PROFILE_HEIGHT = 5
def big_text(text: str) -> tuple[str, str, str]: ...   # 3 rows
```

### Stage 17 contracts

```python
# view.py
class Style(Enum):
    NORMAL, STRONG, DIM, TITLE, KEY, ACCENT, BORDER, ON, OFF, WARN, ERROR, SUCCESS, SELECTED   # no badges

WIDE_MIN_WIDTH = 80
WIDE_MIN_HEIGHT = 20
MIN_WIDTH = 44
MIN_HEIGHT = 19
CONTROLS_WIDTH = 32
COMPACT_KEYS: tuple[tuple[str, str], ...]          # space switch, p profiles, ? keys, q quit
def big_text(text: str) -> tuple[str, str]: ...    # the 2 rows of text in block letters (O, N, F)
def controls(hold_ms: int) -> tuple[tuple[str, str], ...]: ...   # the key table: (key, description)

# app.py
@dataclass(frozen=True, slots=True)
class ShowKeys: ...       # MainAction: open the key table
@dataclass(frozen=True, slots=True)
class KeysHelp: ...       # Overlay: the key table is open
# CloseOverlay closes it; other actions do nothing while it is open

# tui.py
# "?" → ShowKeys on the main screen; Esc, "?" → CloseOverlay in KeysHelp
COLOR_PAIRS = {1: cyan, 2: green, 3: yellow, 4: red, 5: black on cyan}   # foreground on default unless given
```

## 19. Acceptance criteria

### Stage 1: project skeleton

- **AC0** `scripts/check.sh` runs format check, lint, strict type check on `src` and `tests`, and the test
  suite; it exits 0 with one trivial test.

### Stage 2: engine and profile

- **AC1** `normalize` maps the source range to the target range linearly: source minimum → target minimum,
  source maximum → target maximum, values outside the source range are clamped, equal ranges return the input.
- **AC2** With the master switch off, every event is output unchanged.
- **AC3** Active button swap: A is output as B and B as A; other buttons unchanged.
- **AC4** Active stick swap: LX ↔ RX and LY ↔ RY with values unchanged, and L3 ↔ R3. It shares a control with
  any swap that uses `l3` or `r3`.
- **AC5** Active trigger swap: LT ↔ RT with values unchanged.
- **AC6** Active trigger ↔ button swap: the trigger outputs the button press once at or above the press
  threshold and the release once below the release threshold, with no output between; the button outputs 255
  on press and 0 on release.
- **AC7** A swap with `enabled = false` has no effect.
- **AC8** On a state change, every output that differs from its rest value gets the rest value, and physical
  controls not at rest at that moment produce no output until they reach rest. A swap toggle change with the
  master switch off emits nothing.
- **AC9** Chord behavior as in section 8, with time from `now_ms`.
- **AC10** `parse_profile` returns a `Profile` for a valid file and the specific error with its key path for
  each case in section 10.
- **AC11** The default profile text parses to the expected `Profile`.
- **AC12** Turning on a swap turns off every enabled swap that shares a control with it, in one state change.
  `set_swap` with an index outside the profile raises `IndexError`.
- **AC13** `release_all` returns rest values for every output that differs from its rest value and nothing for
  the others.

### Stage 3: device adapters

- **AC14** `to_pad_event` turns key events of the section 5 buttons into `ButtonEvent` (1 pressed, 0 released),
  ignores key repeat (value 2), normalizes stick and trigger values from the physical range to the virtual pad
  range, turns D-pad values into −1/0/1, and returns `None` for `EV_SYN`, `EV_MSC` and codes not in section 5.
- **AC15** `to_evdev` returns the section 5 code and value for every `PadEvent`; `to_pad_event` of the result
  with virtual pad ranges returns the original event.
- **AC16** `is_candidate` is true only when all required keys and axes are present and the sysfs path is not
  under `/sys/devices/virtual/`.
- **AC17** `VirtualPad` creates a device with the section 11 identity and capabilities; written events appear
  on its event node in order, followed by `SYN_REPORT`.
- **AC18** `PhysicalPad.open` grabs the device: a second grab fails with `EBUSY`. `read` returns the pending
  events as `PadEvent`s, and `Disconnected` after the device is removed.
- **AC19** `find_pads` does not list a uinput pad; `find_pad` returns the first entry of `find_pads` or `None`.

### Stage 4: application

- **AC20** `default_profile_path` uses `XDG_CONFIG_HOME`, or `HOME/.config` when it is unset or empty.
  Stage 15: `default_profile_path` is removed; `config_dir` (AC61) covers the same rule.
- **AC21** `load_profile` returns the parsed profile; with `create_default` and a missing file it writes
  `DEFAULT_PROFILE_TEXT` (creating directories) and returns the default profile; without `create_default` a
  missing file is `ProfileNotFound`; OS errors are `ProfileUnreadable`; parse errors are `ProfileInvalid`.
  Stage 15: `create_default` is removed; `prepare_profiles` (AC62) writes the default profile.
- **AC22** `describe_profile_error` and `describe_load_error` produce the section 10 messages for every variant.
- **AC23** `notification_command` builds the section 9 command; `DesktopNotifier` returns `notify-send not
  found` when the program is missing.
- **AC24** `Session` writes engine outputs of each input batch to the sink, in one write per batch.
- **AC25** A master switch change from the chord or the space key calls the notifier once with the new state
  and sets the message line.
- **AC26** `Disconnected` or `OSError` from the pad writes the engine release, closes the pad and shows the
  section 12 message; reconnect attempts run every 1000 ms, using `--device` when given, otherwise the finder.
- **AC27** Keys: space flips the master switch, `1`–`9` flip existing swaps and do nothing otherwise, `q` sets
  `quit_requested`.
- **AC28** `shutdown` writes the engine release and closes the pad.
- **AC29** `render` produces the section 14 lines for connected and waiting states.
- **AC30** `parse_args` reads the section 14a options; `main` exits 2 with the message on stderr for a profile
  load error.
- **AC31** End to end: the tool started in a pseudo-terminal with `--device` set to a test source pad maps its
  input to the virtual pad through the profile; space and the chord flip the mapping; `q` exits with status 0
  and removes the virtual pad.

### Stage 9: speed above the game's dead zone, left-hand keys

- **AC47** With `deadzone > 0`, full deflection gives `deadzone + factor × (1 − deadzone)` and the curve
  follows section 6a; `deadzone` may be larger than `factor`; `deadzone` must be at least 0 and below 1.
- **AC48** Keys `c` / `v` step the right stick factor; `Z` / `X` and `C` / `V` step the left and right dead
  zone by 0.05 with the section 14 messages and limits; `n` and `m` have no action.

### Stage 10: factor step 0.05

- **AC49** Keys `z` / `x` and `c` / `v` step the factor by 0.05 with the section 14 messages and limits; the
  factor keeps two decimals.

### Stage 11: saving stick speed

- **AC50** `with_speed` sets `speed.enabled`, `factor` and `deadzone` of both sticks in profile text; other
  keys, comments and order stay; standard tables, dotted keys and inline tables are updated in place.
- **AC51** `with_speed` adds missing `[speed]`, `[speed.left_stick]`, `[speed.right_stick]` tables and keys;
  text that is not a valid profile returns its `ProfileError`.
- **AC52** `save_speed` writes the file through a temporary file and `os.replace`; a symbolic link stays a
  link; the file mode stays; a missing file, a read or write error and invalid content return their
  `LoadError` and leave the file unchanged.
- **AC53** Key `w` maps to `SaveSpeed`; the session passes the current speed settings to the saver and shows
  `Stick speed saved: <path>` or `Save failed: <message>`; outputs and state stay unchanged.
- **AC54** `render` shows `w: save speed` in the key help.
- **AC55** End to end: `c` and `w` write the new right stick factor into the profile file; its comments stay.

### Stage 12: saving the master switch and swap toggles

- **AC56** `with_switches` sets the top-level `enabled` and `swaps[].enabled`, in `[[swaps]]` tables and in an
  inline array; missing keys are added; other keys, comments and order stay.
- **AC57** `with_switches` returns `SwapsDiffer` when the swap labels of the text differ from the given labels
  (count, order or text), and the `ProfileError` of text that is not a valid profile. `with_switches` is
  `with_swaps` from stage 25 (AC136).
- **AC58** `with_state` applies the switches and the stick speed. `save_state` writes the file as `save_speed`
  did (AC52); `SwapsChanged` leaves the file unchanged; `describe_save_error` gives the section 10 messages.
- **AC59** Key `w` maps to `SaveProfile`; the session passes the master switch, the swap labels and toggles and
  the speed settings to the saver and shows `Profile saved: <path>` or `Save failed: <message>`; `render`
  shows `w: save`.
- **AC60** End to end: space, `1`, `c` and `w` write master off, swap 1 off and the right stick factor.

### Stage 7: device selection and resync

- **AC32** `find_pads` returns `PadInfo` (path, name, vendor, product) of the candidates; `matching_pads`
  keeps the pads whose name contains the text, ignoring case, in order; `None` keeps all; `find_pad(name)`
  returns the path of the first match or `None`; `describe_pad` formats a section 12 line.
- **AC33** `--name` and `--list-devices` are parsed; `--device` with `--name`, `--device` with
  `--list-devices`, and an empty `--name` exit 2. `--list-devices` prints the matching pads, or
  `No controllers found`, and exits 0. With `--name` the session finder is `find_pad(name)`.
- **AC34** `PacketFilter` passes events of complete packets without `SYN_REPORT`, keeps an incomplete packet
  until its `SYN_REPORT` arrives in a later feed, and on `SYN_DROPPED` discards the current packet and the
  events up to and including the next `SYN_REPORT`, then reports `resync`.
- **AC35** `PhysicalPad.state` returns a `ButtonEvent` for every section 5 button the device has (pressed
  from `EVIOCGKEY`) and an axis event for every section 5 axis it has, normalized like `read`. `read` appends
  the state after a resync.
- **AC36** On open, the session passes the pad state through the engine and writes the outputs in one write;
  `OSError` from `state` is handled as a failed open.
- **AC37** Started without a terminal on standard input, the tool exits 2 with the section 14a message.

### Stage 8: stick speed and reload

- **AC38** `shape` follows section 6a: identity for factor 1.0 and deadzone 0; linear scaling with deadzone 0;
  the ramp and the dead zone skip with deadzone > 0; direction kept; clamping; `(0, 0)` stays `(0, 0)`.
- **AC39** `parse_profile` reads `[speed]` with defaults; `factor` and `deadzone` outside section 6a ranges are
  `OutOfRange` with their key path; wrong types are `WrongType`; unknown keys are `UnknownKey`. The default
  profile text parses with `DEFAULT_SPEED`.
- **AC40** With the speed toggle on, the engine shapes each game stick with its own values, also with the master
  switch off; the values follow a stick swap (game stick, not physical stick); with the toggle off sticks pass
  unchanged.
- **AC41** With deadzone > 0, an event on one axis updates both axes of the game stick; a muted physical axis
  counts as 0.
- **AC42** `set_speed_enabled` and `set_stick_speed` recompute both game sticks at once without releasing
  other outputs or muting; `set_stick_speed` with invalid values raises `ValueError`.
- **AC43** `set_profile` keeps the master switch, takes swaps, toggles and speed from the new profile, and is a
  state change (section 7).
- **AC44** Keys `s`, `z`, `x`, `n`, `m`, `r` map to their actions; the session applies them with the section 14
  messages; steps that would leave the range do nothing and show `(limit)`; a failed reload keeps the profile.
- **AC45** `render` shows the speed line; the screen model carries the speed settings.
- **AC46** End to end: `r` reloads an edited profile file while the virtual pad stays.

### Stage 13: profile directory and settings

- **AC61** `config_dir` gives `$XDG_CONFIG_HOME/controller-layout-swapper` (`$HOME/.config/...` when unset or
  empty) with `profiles/` and `settings.toml`.
- **AC62** `prepare_profiles` moves `profile.toml` into `profiles/` when `profiles/` has no `*.toml`, otherwise
  writes the default profile text to `profiles/one-hand-right.toml`; it sets `default_profile` when unset; it
  changes nothing when `profiles/` has a `*.toml`; file errors are returned.
- **AC63** `list_profiles` lists the `*.toml` files sorted by file name as `ProfileFile` or `BrokenProfileFile`;
  other files are ignored; a missing directory gives an empty list.
- **AC64** `read_default` gives the path, `None` when unset or `settings.toml` is missing, `SettingsInvalid`
  for invalid TOML or a non-string value; `write_default` sets the key, keeps other content and creates the
  file.
- **AC65** `profile_slug` follows section 10a; `create_profile` writes a new file with the slug name and a
  free suffix, never overwriting; `with_name` sets `name` and keeps comments.
- **AC65a** `rename_profile` writes the new name and moves the file to its slug name (same file when the slug
  is the same, a free suffix otherwise); `trash_profile` moves the file into the trash with a `.trashinfo`
  entry and a free name; errors leave the file in place.

### Stage 14: profiles in the session

- **AC66** A `Loaded` start sets the master switch from the on-load flag; a `NoProfile` start passes input
  unchanged, shows the message and opens the profile list.
- **AC67** `o` flips the on-load flag, not the master switch; `unsaved` follows section 10a; `w` saves the
  on-load flag, swap toggles and stick speed through the store and clears `unsaved`; `w`, `r`, `o` without a
  profile show `No profile loaded`.
- **AC68** `p` opens the list with the store entries and the active entry selected; ↑ / ↓ move within the
  list; Enter loads the selected profile as a state change (section 7) with the master switch from its on-load
  flag; a broken entry shows its error; the active entry closes the list; a load error keeps the profile.
- **AC69** With unsaved changes, Enter opens the unsaved prompt: `w` saves and switches (a save error stays in
  the active profile), `n` discards and switches, Esc stays.
- **AC70** `d` sets the selected entry as the default through the store; the screen marks the default.
- **AC71** `n` opens the name entry; typing and Backspace edit the name; Enter creates the profile through the
  store and makes it active without unsaved changes, keeping the master switch; an empty name shows
  `Name is empty`; Esc closes the entry.
- **AC72** While an overlay is open, main screen keys do nothing; pad input and the chord work.
- **AC72a** `r` in the list opens the name entry with the selected name; Enter renames through the store; the
  active profile and the default follow the new file. `x` opens the delete prompt; `y` deletes through the
  store and refreshes the list; the active entry shows `The active profile cannot be deleted`.

### Stage 15: profile list in the TUI and start

- **AC73** `key_action` maps `get_wch` keys (characters and key codes) for the main screen and each overlay.
- **AC74** `render` shows the profile line (name, file, default mark, unsaved mark, on-load flag), the
  profile list, the name entry and the unsaved prompt.
- **AC75** `main` prepares the profile directory without `--profile`, starts with the default profile or without
  a profile, and exits 2 for a `--profile` load error or a preparation error.
- **AC76** End to end: with two profiles and a default, the tool starts in the default profile; `p`, ↓, Enter
  switch to the other profile and the virtual pad follows its swaps; `d` writes it as the default.

### Stage 16: screen layout

- **AC77** `render` returns `height` rows of `width` cells; below 80 × 20 it shows the size message.
- **AC78** Header: title; `● <name>  <path>` with the name shortened first, then the path; `○ waiting for
  controller`.
- **AC79** Profile panel: name, `★ default`, file name or the no-profile text, switch badge with the hold time,
  on-load flag, `● unsaved`.
- **AC80** Stick speed panel: `ON` / `OFF` title, factors with bars, dead zones, dim values when off.
- **AC81** Swaps panel: 3 columns row by row, marks, shortened labels, `(no swaps in profile)`, `not applied`.
- **AC82** Message line with the tone symbol and style; two key lines; the main screen dim under an overlay.
- **AC83** Overlays as boxes in the middle: profile list (selection, marks, broken entries, scrolling with the
  range, empty list), unsaved prompt, name entry (cursor, long text end, file name), delete prompt.
- **AC84** The session gives each message its tone (section 14a).
- **AC85** `profile_file_name` gives the slug file name with the first free suffix; the renamed file keeps its
  name when the slug matches; the session puts it into `NameEntry.file`.
- **AC86** Wide characters take 2 cells, combining characters 0, other non-printable characters show as `?`;
  an overlay over half of a wide character leaves a space.
- **AC87** `style_attributes` has an entry for every style with and without colors. End to end in a
  pseudo-terminal read with `pyte`: the main screen at 80 × 24, the green switch badge, the profile list box,
  `NO_COLOR` without colors, and a redraw after a resize.

### Stage 17: two layouts, block letters, key table

- **AC88** The wide layout from 80 × 20, the compact layout from 44 × 19, the size message below
  (`needs 44 × 19`); 9 swaps fit both layouts.
- **AC89** Wide layout: `Profile`, `Stick speed` and `Swaps` (2 columns) in the left column, the `Controls`
  panel (32 cells, the key table with the profile's hold time) in the right column, the message in the last
  row.
- **AC90** Compact layout: header without the title, the three panels at full width, swaps in 3 columns, the
  message line and the key line `space switch  p profiles  ? keys  q quit` at the bottom.
- **AC91** The master switch state in 2-row block letters: `ON` in `ON`, `OFF` in `OFF`; no badge styles.
- **AC92** Stick speed: one row per stick with the factor, the bar and the dead zone.
- **AC93** `?` opens the `Keys` box in both layouts; Esc or `?` closes it; other keys do nothing while it is
  open.
- **AC94** A profile list box with less than 66 content cells shows the name and the marks `active` and `★`
  without the file name column; a broken entry shows `! <file>  <error>`.
- **AC95** `COLOR_PAIRS` and `style_attributes` without the badge styles. End to end with `pyte`: the wide
  screen at 80 × 24, green bold block letters, bold without colors under `NO_COLOR`, the key table box, and the
  layouts after a resize to 100 × 30, 60 × 20 and 42 × 20.

### Stage 18: the Switch box

- **AC96** Panel `Switch`, 18 cells wide, 3 content rows: `ON` / `OFF` in 3-row block letters, centered, `ON`
  in `ON`, `OFF` in `OFF`; in the wide layout between `Profile` and `Controls`, in the compact layout right of
  `Profile`.
- **AC97** Panel `Profile`, 3 content rows: the name with `★ default`, the file name, `On at load` with
  `● unsaved`; its width is the left column width − 18.
- **AC98** The wide layout from 80 × 18, the compact layout from 48 × 17, the size message below
  (`needs 48 × 17`); 9 swaps fit both layouts. The compact minimum is 48 × 18 from stage 24 (AC128).
- **AC99** End to end with `pyte`: the wide screen at 80 × 24, green bold block letters, bold without colors
  under `NO_COLOR`, the layouts after a resize to 100 × 30, 60 × 20 and 46 × 20.

### Stage 19: swaps in lines

- **AC100** Swaps go in lines from left to right, 3 spaces apart; a swap that does not fit the rest of a line
  starts the next line; a label longer than a whole line is shortened.
- **AC101** The Swaps panel takes one row per line, up to the rows above the message line; the layout sizes
  stay 80 × 18 and 48 × 17.
- **AC102** With more lines than rows, the last row shows the swaps that fit and `+<n> more` (`DIM`) for the
  swaps not shown; only `+<n> more` when no swap fits beside it.

### Stage 21: installation and menu entry

- **AC103** The runtime dependency is `evdev-binary>=2.0.0` on x86_64 and `evdev>=2.0.0` on other processors
  (`platform_machine` markers); `uv.lock` holds both; `scripts/check.sh` passes with `evdev-binary`.
- **AC104** `desktop_entry` gives the text of section 14c; `Exec` and `TryExec` escape `"`, `` ` ``, `$`, `\`,
  `%` and spaces as section 14c says; a path with a control character gives `ControlCharacterInPath`.
- **AC105** `applications_dir` gives `$XDG_DATA_HOME/applications`, and `$HOME/.local/share/applications`
  when `XDG_DATA_HOME` is unset or empty.
- **AC106** `ensure_launcher` gives `Added`, `Updated`, `Unchanged` or `LauncherOff` as section 14c says and
  creates missing directories; invalid settings, a control character in the path and write errors give
  `LauncherFailed` and write nothing.
- **AC107** `read_launcher` gives `True` without the key or without `settings.toml`, the value for a boolean,
  and `SettingsInvalid` for another type or invalid TOML; `write_launcher` sets the key, keeps other content
  and comments, and creates the file and its directory.
- **AC108** `launcher_notice` gives `Added to the application menu: Controller Layout Swapper` for `Added`,
  `Menu entry not written: <path>: <reason>` for `LauncherFailed`, and `None` otherwise; `update_launcher`
  writes the entry for a non-empty Python path and shows that text; `message_command` and
  `DesktopNotifier.show` start `notify-send` without `--transient` and the expiry option; `show` returns
  `<program> not found` when the program is missing; `SilentNotifier.show` does nothing.
- **AC109** `--remove-launcher` sets `launcher = false`, deletes the entry, prints `Menu entry removed:
  <path>` or `No menu entry: <path>` and exits 0; an error prints `<path>: <reason>` on stderr and exits 2;
  with `--list-devices` it is a command line error (exit 2).
- **AC110** `uinput_access` gives `MISSING` for a missing path, `NO_ACCESS` for a path that cannot be opened
  for reading and writing because of permissions, and `OK` otherwise; `virtual_pad_error` gives the lines of
  section 13.
- **AC111** README has an "Installation" section (uv, `uv tool install` from GitHub, `uv tool update-shell`,
  `uv tool upgrade`, `--remove-launcher` before `uv tool uninstall`), the menu entry and `launcher` setting,
  the help printed for `/dev/uinput`, and requirements without a C compiler on x86_64.
- **AC112** The tool started in a pseudo-terminal writes the menu entry of section 14c with its Python into
  `$XDG_DATA_HOME/applications`.

### Stage 22: versions and updates

- **AC113** Runtime dependencies have upper bounds: `evdev-binary>=2.0.0,<3`, `evdev>=2.0.0,<3`,
  `tomlkit>=0.15,<1`; `uv lock` keeps the locked versions.
- **AC114** `version_text` gives the text of section 14c for a commit, an editable install, no file, invalid
  JSON and JSON without the keys; `installed_version` gives the text of the running installation; `--version`
  prints it and exits 0.
- **AC115** The version is `0.2.0`; the tag `v0.2.0` is on both remotes and a GitHub release `v0.2.0` lists
  the changes of stages 21 and 22; the release steps are in section 21.
- **AC116** README lists `git` in the requirements and has an "Update" section (the command, closing the tool
  first, what stays) and `--version`.

### Stage 23: update from the TUI

- **AC117** `U` on the main screen opens the update prompt with the version label when the session has an
  update version; without one it shows `Update works only for an installation made with uv tool install`
  (`ERROR`) and opens nothing; `main` gives the session `installed_label()` when `is_uv_tool(sys.prefix)`.
- **AC118** In the update prompt `y` requests the update and quits; `n` and Esc close the prompt; other keys
  do nothing; pad input and the chord work.
- **AC119** After the TUI ends with an update request, `main` does the clean-up of a quit and returns the
  status of `update_and_restart`: the lines and the commands of section 14c, in that order.
- **AC120** `find_uv` takes the first executable file of section 14c; a missing or not executable file is
  skipped; none gives `None`.
- **AC121** `update_and_restart` prints the status line for a status other than 0, the `uv not found` line
  without `uv`, starts again after Enter or the end of input in every case, ends with 0 after Ctrl+C, and ends
  with 1 and the error line when the replacement fails.
- **AC122** The key table has `w r  save/reload profile` and `U  update the tool` in place of the `w` and `r`
  rows; the layout sizes stay 80 × 18 and 48 × 17; README lists `U`.
- **AC123** `version_label` gives `<version>` with the suffix of section 14c; `version_text` is
  `controller-layout-swapper <label>`.
- **AC124** End to end: in the development environment `U` shows the message; a copy installed with
  `uv tool install --offline` into a temporary directory, with a fake `uv` first on `PATH`, runs `U`, `y`,
  shows the fake output and the prompt, and after Enter shows the screen again with a new virtual pad.

### Stage 24: Controls panel with a Shift section

- **AC125** `controls(hold_ms)` gives the 14 rows of section 14b in that order: 10 key rows, the section row
  `with Shift`, 3 key rows; letters are lower case.
- **AC126** The section row is drawn as section 14b says (`BORDER` lines, `TITLE` text, 28 cells); key rows
  are drawn as before.
- **AC127** The wide layout shows the `Controls` panel in rows 1–16 and fits 80 × 18 with the message in the
  last row; the wide minimum stays 80 × 18. From stage 25 the panel has 15 rows and the minimum is 80 × 19
  (AC138).
- **AC128** The `Keys` box has the 14 rows, the separator and `Esc close` (18 rows); the compact minimum is
  48 × 18 and a smaller terminal shows `Terminal too small: <w> × <h>, needs 48 × 18`. From stage 25 the box
  has 15 rows and the minimum is 48 × 19 (AC138).
- **AC129** The key mapping does not change: `Z`, `X`, `C`, `V` and `U` keep their actions.
- **AC130** README lists the Shift keys as `Shift` + `z` / `x`, `Shift` + `c` / `v`, `Shift` + `u` and the
  compact size 48 × 18; section 14b shows the new panel and sizes.

### Stage 25: swap editor

- **AC131** `e` opens the swap editor with the selection on the first swap; Esc and `e` close it; without a
  profile `e` shows `No profile loaded` and opens nothing.
- **AC132** `n` opens the first control list and then the partner list of section 14; Enter adds the swap as
  the last one, selected, enabled, with its label, and turns off the enabled swaps that share a control with
  it; Esc goes back one box; with 9 swaps `n` shows `At most 9 swaps`.
- **AC133** `r` opens the label entry with the label; Enter renames with the stripped label; an empty or taken
  label shows its message and the entry stays; at most 40 characters.
- **AC134** `x` and Delete open the swap delete prompt; `y` deletes the swap; `n` and Esc go back; the selection
  stays at its row or on the last swap.
- **AC135** The engine gets the edited list at once, the `Swaps` panel and `1` … `9` follow it, `● unsaved`
  shows while the list differs from the file (adding and deleting the same swap leaves no change).
- **AC136** `w` writes the swap list as section 10 says (renamed, deleted and added swaps, comments of the
  other swaps and the rest of the file kept; `SwapsChanged` when the file swaps changed); after saving the list
  is the saved state; a new profile from the profile list copies the edited list.
- **AC137** Reload and loading another profile drop the edits; loading another profile with edits opens the
  unsaved prompt.
- **AC138** The key table has `e  edit swaps` after `1-9` (15 rows); the wide layout starts at 80 × 19, the
  compact layout at 48 × 19 (`needs 48 × 19`); README has a "Swap editor" section and the new sizes.
- **AC139** End to end: `e`, `n`, LB, RT, Esc, `w` writes the new swap into the file, and LB on the source pad
  comes out as RT on the virtual pad.

### Stage 27: quit with Shift+q

- **AC150** `Q` (Shift+q) on the main screen quits; `q` does nothing; in overlays `Q` does what other letters
  do (nothing, or typed into a name).
- **AC151** The key table has `q  quit` as its last row, below `with Shift`; the compact key line ends with
  `Q quit`; the size of the key table and the layouts stay (16 rows, 80 × 20, 48 × 20); README lists Shift +
  `q`.

### Stage 26: window presets

- **AC140** `read_windows` gives the presets of section 14d in file order with `default_window`, and every
  settings error of section 14d; `default_preset` gives the `default_window` preset, else the first preset, else
  the built-in preset with the default font and 100 × 30.
- **AC141** `default_font` takes the `Font` of the default Konsole profile, else `fixed` of `kdeglobals`, else
  `Hack` 10; a value without a family or with a size outside 4–100 is skipped; `qt_font` rounds the size half
  up.
- **AC142** With Konsole, `desktop_entry` gives the Konsole entry of section 14c with one action per preset
  (quoted names in `Exec`, doubled `\` in `Name`); without presets no `Actions`; without Konsole the earlier
  text; `ensure_launcher` with `konsole=True` writes it and gives `LauncherFailed` for a `windows` error.
- **AC143** `--open-window` creates the state directory, removes the window size and place keys from its
  `konsolestaterc` (other lines kept) and replaces itself with the Konsole command of section 14d for a named
  preset, the default preset and the built-in preset, with `XDG_STATE_HOME` for Konsole, the user's value (or
  `-u`) for the tool, and the options passed on.
- **AC144** `--open-window` errors give the notifications of section 14d and their fallback or exit status 1;
  the new command line errors of section 14a exit 2.
- **AC145** `parse_cell_answer` finds the answer among other bytes and keeps the rest; `estimate_font_size`
  rounds half up, stays within 4–100 and gives the opened size when a cell size is unknown; the TUI meter
  writes `CSI 16 t`, reads the answer within 200 ms and passes other bytes on as keys.
- **AC146** `W` opens the box `Save window` with the name, the family and the estimated size, the size in
  cells and the default flag of section 14d; ↑ / ↓ change the size within 4–100, Tab flips the default,
  typing edits the name (40 characters), Esc closes; without `--window` `W` shows its message and opens nothing.
- **AC147** Enter writes `[windows."<name>"]` (comments, other keys and presets kept; the file created),
  sets or removes `default_window`, writes the menu entry again and shows `Window saved: <name>`; an empty
  name, a tenth preset and a write error show their messages and keep the box.
- **AC148** The key table has `w  save window` below `with Shift`, before `u` (16 rows); the wide layout
  starts at 80 × 20, the compact layout at 48 × 20 (`needs 48 × 20`); README has a "Window presets" section,
  the `windows` and `default_window` settings and the new sizes.
- **AC149** End to end: `--open-window` with a fake `konsole` on `PATH` runs it with the command of section
  14d; the tool in a pseudo-terminal started with `--window` and `--window-font`, answering `CSI 16 t`, writes
  the preset with the estimated font size into `settings.toml` after `W` and Enter.

### Stage 28: trigger booster

- **AC152** `boost(value, full_at)` gives `min(255, round(value / full_at))`; `full_at = 1.0` gives the value
  unchanged; with 0.5: 26 → 52, 64 → 128, 128 → 255.
- **AC153** The profile has `[booster]` with `enabled` and `full_at` of `lt` and `rt` (tables, dotted keys,
  inline tables); without it the booster is off with `full_at = 1.0`; unknown keys, wrong types and `full_at`
  outside 0.1 … 1.0 give the errors of section 10 (`booster.lt.full_at: must be 0.1 to 1`); the default
  profile text has the `[booster]` section with the toggle off and default values.
- **AC154** With the booster on, each game trigger gets the boosted value of the control that drives it: with
  `lt ↔ rt` the physical LT gets the `rt` value; a button driving a game trigger gives 0 or 255; with the booster
  off values are unchanged; the master switch does not change the booster.
- **AC155** `set_booster_enabled` and `set_full_at` recompute both game triggers from the current physical
  values without releasing or muting other outputs; a muted trigger stays 0; `set_full_at` raises `ValueError`
  outside 0.1 … 1.0.
- **AC156** `t` flips the booster with `Booster: on|off`; `T` opens the booster box on LT; ↑ / ↓ select the
  trigger; ← / → step `full_at` by 0.05 within 0.1 … 1.0 with `<trigger> booster: full at <p>%` and ` (limit)`;
  `t` in the box flips the booster; Esc and `T` close it; pad input and the chord work while it is open.
- **AC157** The `Trigger booster` panel shows `ON` / `OFF` and both values, `DIM` when off; the key table has
  `t  booster on/off` after `c v` and `t  trigger booster` below `with Shift` after `c v` (18 rows); the wide
  layout starts at 80 × 22, the compact layout at 48 × 22 (`needs 48 × 22`).
- **AC158** `w` writes `booster.enabled` and both `full_at` values (tables added when missing, comments kept);
  `● unsaved` shows while the booster differs from the file; reload reads the booster from the file; a new
  profile from the profile list copies the current booster.
- **AC159** README has a "Trigger booster" section, the keys `t` and Shift + `t`, and the new sizes.
- **AC160** End to end: a profile with the booster on and `rt.full_at = 0.5`; RT 64 on the source pad comes out
  as 128 on the virtual pad; after `t` the same RT comes out as 64.

### Stage 29: trigger as button

- **AC161** A swap entry with `as_button` (`"lt"` or `"rt"`) and `threshold` (0.05 … 0.95, default 0.1)
  parses into a trigger-as-button entry; `pair` and `as_button` in one swap give `MixedSwap`; neither gives
  `MissingKey` `swaps[<i>].pair`; `threshold` with `pair` gives `UnknownKey`; another `as_button` value gives
  `WrongType` (`expected "lt" or "rt"`); a threshold out of range gives `OutOfRange`; two enabled entries with
  the same trigger give `ActiveOverlap`; an entry with an enabled pair swap of the same trigger parses.
- **AC162** An active entry gives its game trigger 255 from an input of `threshold × 255` or more and 0 below
  `threshold × 255 / 2`, keeping the output between the levels; with `lt ↔ rt` the physical LT acts as a button
  for the game's RT and the physical RT drives the game's LT unchanged; a button driving the game trigger and
  the physical trigger → output button direction of a trigger ↔ button swap are unchanged; with the master
  switch off the entry has no effect.
- **AC163** With the booster on, an active entry still gives only 0 or 255, and its levels compare the value
  before the booster.
- **AC164** Turning an entry on or off is a state change (section 7); `set_threshold(index, threshold)`
  recomputes the game trigger with the new levels without releasing or muting other outputs; it raises
  `IndexError` for a missing index and `ValueError` for a pair swap or a threshold out of range.
- **AC165** In the swap editor the partner list of `LT` and `RT` ends with `As button` while that trigger has no
  entry; Enter adds `LT button` or `RT button` (` 2` … when taken), enabled, selected, with threshold 0.1; the
  editor row shows `RT as button, 10%` (in a narrow box `10%` at the right end); the delete prompt shows
  `RT button (RT as button, 10%)`.
- **AC166** ← / → on a selected entry step its threshold by 0.05 within 0.05 … 0.95 with
  `<label>: threshold <p>%` and ` (limit)`; on a pair swap they do nothing; the editor keys show
  `←→ threshold`, in two rows in a box with less than 50 content cells.
- **AC167** `w` writes `threshold` of an entry from the file and appends an added entry with `label`,
  `as_button`, `threshold` and `enabled` (`[[swaps]]` table or inline table); `● unsaved` shows while a
  threshold differs from the file.
- **AC168** README has a "Trigger as button" section (profile keys, editor, behavior with swaps and the
  booster).
- **AC169** End to end: `e`, `n`, RT, `As button`, Esc, `w` writes the entry into the file; RT 30 on the source
  pad comes out as 255 on the virtual pad, RT 10 as 0.

### Stage 29a: path in the update message

- **AC170** `U` in an installation without `uv-receipt.toml` shows `Not a uv tool install: <sys.prefix>`
  (`ERROR`) and opens nothing; a path in the home directory starts with `~/`, the home directory itself is
  `~`, a path outside it (also `/home/userx` for the home `/home/user`) is shown unchanged; with
  `uv-receipt.toml` `U` opens the update prompt as in AC117.

## 20. Test list (stage 2)

All unit tests.

| # | Test | AC |
|---|---|---|
| 1 | normalize maps source minimum and maximum to target minimum and maximum | AC1 |
| 2 | normalize maps a midpoint linearly (0 … 1023 → 0 … 255) | AC1 |
| 3 | normalize clamps values below and above the source range | AC1 |
| 4 | normalize returns the input when ranges are equal | AC1 |
| 4a | AxisRange rejects maximum ≤ minimum | AC1 |
| 5 | master off passes every event kind unchanged | AC2 |
| 6 | button swap outputs A as B and B as A | AC3 |
| 7 | button swap leaves other buttons unchanged | AC3 |
| 8 | stick swap exchanges LX/RX and LY/RY values | AC4 |
| 9 | stick swap exchanges L3 and R3 | AC4 |
| 9a | turning on the stick swap turns off an enabled swap that uses L3 | AC4 |
| 9b | parse_profile reports ActiveOverlap for enabled stick swap and enabled swap with R3 | AC4 |
| 10 | trigger swap exchanges LT and RT values | AC5 |
| 11 | trigger → button presses once at the press threshold | AC6 |
| 12 | trigger → button emits nothing between thresholds | AC6 |
| 13 | trigger → button releases once below the release threshold | AC6 |
| 14 | button → trigger emits 255 on press and 0 on release | AC6 |
| 15 | disabled swap has no effect | AC7 |
| 16 | master change releases pressed outputs and centers moved axes | AC8 |
| 17 | button held across a master change produces no output until released | AC8 |
| 18 | stick axis held across a change produces no output until within rest, then follows the new mapping | AC8 |
| 19 | trigger held across a change produces no output until at rest | AC8 |
| 20 | swap toggle change applies the same transition | AC8 |
| 20a | swap toggle change with the master switch off emits nothing | AC8 |
| 21 | L3 alone and R3 alone are forwarded | AC9 |
| 22 | second chord button press is not forwarded and releases the first one's output | AC9 |
| 23 | chord held for hold_ms flips the master switch via tick | AC9 |
| 24 | chord held for hold_ms flips the master switch via handle | AC9 |
| 25 | chord fires once per arming | AC9 |
| 26 | chord released early does not flip; held button stays muted until released | AC9 |
| 27 | chord works with the master switch on and off and with L3/R3 in a swap | AC9 |
| 28 | Step reports MasterChanged on flip and None otherwise | AC9 |
| 29 | parse_profile accepts a full valid file | AC10 |
| 30 | parse_profile applies defaults for optional keys | AC10 |
| 31 | parse_profile errors: one test per error in section 10, asserting error type and key path | AC10 |
| 32 | default profile text parses to the expected Profile | AC11 |
| 33 | turning on a swap turns off enabled swaps that share a control, with one transition | AC12 |
| 33a | set_swap with an unknown index raises IndexError | AC12 |
| 34 | release_all outputs rest values only for outputs not at rest | AC13 |

## 20a. Test list (stage 3)

| # | Test | Kind | AC |
|---|---|---|---|
| 35 | key events of every button map to ButtonEvent pressed / released | unit | AC14 |
| 36 | key repeat value 2 returns None | unit | AC14 |
| 37 | stick and trigger values are normalized by the device range | unit | AC14 |
| 38 | D-pad values map to −1, 0, 1 | unit | AC14 |
| 39 | EV_SYN, EV_MSC, unknown key code and unknown axis code return None | unit | AC14 |
| 40 | to_evdev round trip for every control | unit | AC15 |
| 41 | is_candidate accepts the probed key and axis set on a USB sysfs path | unit | AC16 |
| 42 | is_candidate rejects a device missing any required key or axis | unit | AC16 |
| 43 | is_candidate rejects a path under /sys/devices/virtual/ | unit | AC16 |
| 44 | VirtualPad reports name, 045e:028e, version 0x0114, USB bus, keys, axis ranges, no force feedback | integration | AC17 |
| 45 | VirtualPad.write: events arrive in order followed by SYN_REPORT; an empty write emits nothing | integration | AC17 |
| 46 | PhysicalPad.open grabs the device: a second grab fails with EBUSY | integration | AC18 |
| 47 | PhysicalPad.read returns PadEvents for events written to a test source pad | integration | AC18 |
| 48 | PhysicalPad.read returns Disconnected after the test source pad is removed | integration | AC18 |
| 49 | find_pads does not list the test source pad | integration | AC19 |
| 49a | find_pad returns the first entry of find_pads, or None | integration | AC19 |

## 20b. Test list (stage 4)

| # | Test | Kind | AC |
|---|---|---|---|
| 50 | default_profile_path with XDG_CONFIG_HOME, unset and empty | unit | AC20 |
| 51 | load_profile returns the parsed profile of an existing file | unit | AC21 |
| 52 | load_profile with create_default writes the default file in new directories and returns it | unit | AC21 |
| 53 | load_profile without create_default reports ProfileNotFound | unit | AC21 |
| 54 | load_profile reports ProfileUnreadable for a directory path | unit | AC21 |
| 55 | load_profile reports ProfileInvalid with the parse error | unit | AC21 |
| 56 | describe_profile_error message for every ProfileError variant | unit | AC22 |
| 57 | describe_load_error message for every LoadError variant | unit | AC22 |
| 58 | notification_command for on and off | unit | AC23 |
| 59 | DesktopNotifier reports notify-send not found when the program is missing | unit | AC23 |
| 60 | Session opens the device from the finder on the first tick and shows the connected message | unit | AC26 |
| 61 | Session writes the outputs of one input batch in one write | unit | AC24 |
| 62 | chord held through ticks flips the master switch, notifies once, sets the message | unit | AC25 |
| 63 | space flips the master switch and notifies | unit | AC25, AC27 |
| 64 | Disconnected writes the release, closes the pad, shows the message, state Waiting | unit | AC26 |
| 65 | OSError from read is handled as a disconnect with the error text | unit | AC26 |
| 66 | reconnect attempts run every 1000 ms, not more often | unit | AC26 |
| 67 | a failed open shows the error and is retried after 1000 ms | unit | AC26 |
| 68 | with a device path the finder is not used | unit | AC26 |
| 69 | number keys flip existing swaps; keys past the last swap do nothing | unit | AC27 |
| 70 | q sets quit_requested | unit | AC27 |
| 71 | shutdown writes the release and closes the pad | unit | AC28 |
| 72 | key_action maps space, 1–9 and q; other keys return None | unit | AC27 |
| 73 | render connected and waiting screens | unit | AC29 |
| 74 | parse_args defaults and each option; unknown option exits 2 | unit | AC30 |
| 75 | main exits 2 and prints the message for an invalid profile | unit | AC30 |
| 76 | end to end in a pseudo-terminal: mapping, space, chord, q | e2e | AC31 |

Unit tests of `Session` use in-memory implementations of `PadSource`, `PadSink`, `Notifier`, `Opener` and
`Finder` that record calls. Profile file tests use pytest's temporary directory. The end-to-end test runs
`python -m controller_layout_swapper --no-notify` in a pseudo-terminal of 80×24 with a profile in a temporary
directory (`hold_ms = 200`), creates the test source pad, finds the virtual pad by name and phys, and reads
its events with deadlines. Virtual pads that exist before the tool starts (a tool instance already running)
are not used.

Integration tests create uinput devices: a test source pad with the section 15 capabilities and the virtual
pad. They need read/write access to `/dev/uinput` and run as part of `scripts/check.sh`. They wait for device
nodes by polling with a deadline. They do not write `BTN_MODE`.

## 20c. Test list (stage 7)

| # | Test | Kind | AC |
|---|---|---|---|
| 77 | matching_pads: substring ignoring case, order kept, None keeps all, no match is empty | unit | AC32 |
| 78 | describe_pad line format | unit | AC32 |
| 79 | find_pads returns PadInfo; find_pad() is the first path or None; the test source pad is not listed | integration | AC32 |
| 80 | parse_args reads --name and --list-devices | unit | AC33 |
| 81 | parse_args exits 2 for --device with --name, --device with --list-devices, empty --name | unit | AC33 |
| 82 | main --list-devices with a name that matches nothing prints No controllers found and returns 0 | unit | AC33 |
| 83 | PacketFilter passes complete packets without SYN_REPORT | unit | AC34 |
| 84 | PacketFilter keeps an incomplete packet until a later SYN_REPORT | unit | AC34 |
| 85 | PacketFilter on SYN_DROPPED discards the packet and events up to the next SYN_REPORT, then resync | unit | AC34 |
| 86 | PhysicalPad.state reports held buttons, released buttons and normalized axis values | integration | AC35 |
| 87 | PhysicalPad.read after a kernel buffer overflow reports the current state | integration | AC35 |
| 88 | Session on open writes the engine outputs of the pad state in one write | unit | AC36 |
| 89 | Session: OSError from state is a failed open, the pad is closed and retried | unit | AC36 |
| 90 | the tool without a terminal exits 2 with the message | e2e | AC37 |

## 20d. Test list (stage 8)

| # | Test | Kind | AC |
|---|---|---|---|
| 91 | shape identity for factor 1.0, deadzone 0, at several points including corners and −32768 | unit | AC38 |
| 92 | shape scales linearly with deadzone 0 | unit | AC38 |
| 93 | shape with deadzone: inside the ramp, at full deflection, between | unit | AC38 |
| 94 | shape keeps direction on a diagonal; (0, 0) stays (0, 0) | unit | AC38 |
| 95 | shape clamps output for factor above 1 | unit | AC38 |
| 96 | parse_profile reads [speed] and applies defaults | unit | AC39 |
| 97 | parse_profile speed errors: factor and deadzone ranges, types, unknown keys | unit | AC39 |
| 98 | describe_profile_error messages for speed OutOfRange paths | unit | AC39 |
| 99 | engine shapes each game stick with its own values; master off too; toggle off passes | unit | AC40 |
| 100 | engine speed follows a stick swap | unit | AC40 |
| 101 | engine with deadzone updates both axes from one axis event | unit | AC41 |
| 102 | engine: muted axis counts as 0 for the other axis | unit | AC41 |
| 103 | set_speed_enabled recomputes sticks, keeps pressed buttons, no muting | unit | AC42 |
| 104 | set_stick_speed recomputes; invalid values raise ValueError | unit | AC42 |
| 105 | set_profile keeps master, applies new swaps and speed, releases and mutes | unit | AC43 |
| 106 | key_action maps s, z, x, n, m, r | unit | AC44 |
| 107 | session: s flips speed; z/x/n/m step factors with messages and limits | unit | AC44 |
| 108 | session: r reload success and failure | unit | AC44 |
| 109 | render speed line with and without dead zone | unit | AC45 |
| 110 | end to end: r reloads an edited profile | e2e | AC46 |

## 20e. Test list (stage 9)

| # | Test | Kind | AC |
|---|---|---|---|
| 111 | shape with dead zone: ramp, between, full deflection = deadzone + factor × (1 − deadzone), diagonal | unit | AC47 |
| 112 | shape with deadzone larger than factor | unit | AC47 |
| 113 | valid_stick_speed and parse errors for the new deadzone range | unit | AC47 |
| 114 | key_action maps c, v, Z, X, C, V; n and m return None | unit | AC48 |
| 115 | session dead zone steps with messages, limits and recomputed output | unit | AC48 |
| 116 | render key help | unit | AC48 |

## 20f. Test list (stage 10)

| # | Test | Kind | AC |
|---|---|---|---|
| 117 | session factor steps by 0.05 with recomputed output; a step reaches the lowest factor; two decimals after a file value | unit | AC49 |

## 20g. Test list (stage 11)

| # | Test | Kind | AC |
|---|---|---|---|
| 118 | with_speed updates standard tables, keeps comments, other keys and order | unit | AC50 |
| 119 | with_speed updates dotted keys and inline tables in place | unit | AC50 |
| 120 | with_speed adds missing speed tables and keys; the result parses with the given speed | unit | AC51 |
| 121 | with_speed returns TomlSyntaxError and other ProfileErrors for invalid text | unit | AC51 |
| 122 | save_speed writes the file; mode stays; symbolic link stays a link | unit (tmp_path) | AC52 |
| 123 | save_speed errors: missing file, unreadable file, invalid content; file unchanged | unit (tmp_path) | AC52 |
| 124 | key_action maps w to SaveSpeed | unit | AC53 |
| 125 | session w: saver gets the current speed; success and failure messages; no writes to the virtual pad | unit | AC53 |
| 126 | render key help with w | unit | AC54 |
| 127 | end to end: c and w write the right stick factor; comments stay | e2e | AC55 |

## 20h. Test list (stage 12)

| # | Test | Kind | AC |
|---|---|---|---|
| 128 | with_switches updates master and swap toggles in [[swaps]] tables; comments stay | unit | AC56 |
| 129 | with_switches adds missing enabled keys; inline swaps array | unit | AC56 |
| 130 | with_switches: SwapsDiffer for other count, order or labels; ProfileError for invalid text | unit | AC57 |
| 131 | with_state on the default profile text: switches and speed | unit | AC58 |
| 132 | save_state writes the state; SwapsChanged keeps the file; save errors from stage 11 | unit (tmp_path) | AC58 |
| 133 | describe_save_error messages | unit | AC58 |
| 134 | key_action w; session w passes the profile state; messages; render help | unit | AC59 |
| 135 | end to end: space, 1, c, w | e2e | AC60 |

## 20i. Test list (stages 13–15)

| # | Test | Kind | AC |
|---|---|---|---|
| 136 | config_dir paths | unit | AC61 |
| 137 | prepare_profiles: move legacy file, write default profile, set default, no change with profiles, errors | unit (tmp_path) | AC62 |
| 138 | list_profiles: sorted, broken files, other files, missing directory | unit (tmp_path) | AC63 |
| 139 | read_default and write_default | unit (tmp_path) | AC64 |
| 140 | profile_slug cases; create_profile suffixes; with_name | unit | AC65 |
| 140a | rename_profile and trash_profile | unit (tmp_path) | AC65a |
| 140b | FileProfileStore: default follows rename, delete clears the default | unit (tmp_path) | AC62–AC65a |
| 141 | session start: Loaded and NoProfile | unit | AC66 |
| 142 | session o, unsaved, w through the store, no profile messages | unit | AC67 |
| 143 | session profile list: open, move, load, broken entry, active entry, load error | unit | AC68 |
| 144 | session unsaved prompt: w, w with save error, n, Esc | unit | AC69 |
| 145 | session default | unit | AC70 |
| 146 | session name entry and create | unit | AC71 |
| 147 | session overlay blocks main keys; pad input works | unit | AC72 |
| 147a | session rename and delete | unit | AC72a |
| 148 | key_action for the main screen and the overlays | unit | AC73 |
| 149 | render profile line and overlays | unit | AC74 |
| 150 | main: preparation, start profile, exit statuses | unit | AC75 |
| 151 | end to end: default profile at start, switch, set default | e2e | AC76 |

## 20w. Test list (stage 29a)

| # | Test | Kind | AC |
|---|---|---|---|
| 300 | home_relative: in the home directory, the home directory, outside it, a directory next to it | unit | AC170 |
| 301 | installation: UvTool with installed_label() with uv-receipt.toml, OtherInstall with `~/.venv` without it | unit (tmp_path) | AC170 |
| 302 | session: U with OtherInstall shows `Not a uv tool install: ~/repo/.venv`; U with UvTool opens the prompt | unit | AC170 |
| 303 | end to end: U in the development environment with HOME the parent of `sys.prefix` shows `✖ Not a uv tool install: ~/<name>` | e2e | AC170 |

Existing tests change with the types: the session gets `installation` instead of `update_version`.

## 20v. Test list (stage 29)

| # | Test | Kind | AC |
|---|---|---|---|
| 283 | parse_profile: `as_button` entries for lt and rt, default threshold 0.1, thresholds 0.05 and 0.95 | unit | AC161 |
| 284 | parse_profile errors: MixedSwap, neither pair nor as_button, threshold with pair, as_button `"rb"` and 1, thresholds 0.0 and 1.0; their messages | unit | AC161 |
| 285 | swap_controls and ActiveOverlap: two enabled rt entries overlap; an enabled rt entry with enabled `lt ↔ rt`, `lb ↔ rt` or `rt ↔ rb` parses | unit | AC161 |
| 286 | engine: rt entry with 0.1: RT 25 → 0, 26 → 255, 20 → 255, 13 → 255, 12 → 0; LT unchanged | unit | AC162 |
| 287 | engine: with `lt ↔ rt` the physical LT is a button for the game's RT, the physical RT drives the game's LT | unit | AC162 |
| 288 | engine: with `rt ↔ rb` the physical RB gives the game's RT 255 / 0 and the physical RT gives RB by `[trigger]` levels | unit | AC162 |
| 289 | engine: master off gives the analog value; turning the entry on releases and mutes a held RT until rest | unit | AC162, AC164 |
| 290 | engine: booster 0.5 with an entry of 0.2: RT 40 → 0 (levels before the booster), RT 60 → 255 | unit | AC163 |
| 291 | engine: set_threshold with RT held at 30: 0.1 → 255, then 0.3 → 0; other outputs not released, nothing muted; IndexError, ValueError | unit | AC164 |
| 292 | swaps: partners of RT end with AsButton, not with an rt entry present; first_controls; new_swap; auto_label; pair_text | unit | AC165 |
| 293 | session: e, n, RT, As button adds `RT button` enabled and selected with its message; editor row, delete prompt | unit | AC165 |
| 294 | session: ← / → threshold steps, limits and messages, nothing on a pair swap; unsaved and back to saved | unit | AC166, AC167 |
| 295 | key_action: ← and → in the swap editor | unit | AC166 |
| 296 | render: editor key line in one row at 80 × 22 and two rows at 48 × 22; entry rows wide and narrow | unit | AC165, AC166 |
| 297 | with_swaps: threshold of a kept entry; added entry as a `[[swaps]]` table and as an inline table; comments kept | unit | AC167 |
| 298 | FileProfileStore.save with an added entry and a changed threshold, read back | unit (tmp_path) | AC167 |
| 299 | end to end: e, n, RT, As button, Esc, w; the file; RT 30 → 255 and RT 10 → 0 on the virtual pad | e2e | AC169 |

Existing tests change with the types: `partners` gives `Partner` values; `make_swap` returns `PairSwap`.
Checked outside the tests: a racing game with RT as button (user).

## 20u. Test list (stage 28)

| # | Test | Kind | AC |
|---|---|---|---|
| 267 | boost: full_at 1.0 keeps 0, 1, 128, 255; 0.5: 26 → 52, 64 → 128, 128 → 255, 255 → 255; 0.1: 26 → 255; 0 → 0 | unit | AC152 |
| 268 | parse_profile: no `[booster]` gives DEFAULT_BOOSTER; values from tables, dotted keys and inline tables | unit | AC153 |
| 269 | parse_profile errors: unknown keys, wrong types, full_at 0.05 and 1.05; 0.1 and 1.0 accepted; messages | unit | AC153 |
| 270 | DEFAULT_PROFILE_TEXT parses with DEFAULT_BOOSTER | unit | AC153 |
| 271 | engine: booster on, rt 0.5: RT 64 → 128, LT 64 → 64 with lt 1.0; booster off: RT 64 → 64 | unit | AC154 |
| 272 | engine: with `lt ↔ rt` the physical LT gets the rt value; LB driving RT gives 255 | unit | AC154 |
| 273 | engine: master off keeps the booster | unit | AC154 |
| 274 | engine: set_booster_enabled and set_full_at recompute a held RT, no other release, no muting; a muted RT stays 0; ValueError | unit | AC155 |
| 275 | session: t and its message; T opens the box on LT; ↑ / ↓; ← / → steps, limits, messages; t in the box; Esc and T close; pad events while open | unit | AC156 |
| 276 | key_action: t and T on the main screen; ↑ ↓ ← → t T Esc in the booster box; other keys give nothing | unit | AC156 |
| 277 | render: booster panel on and off at 80 × 22 and 48 × 22; booster box | unit | AC157 |
| 278 | controls(): 18 rows with both t rows; layouts from 80 × 22 and 48 × 22; `needs 48 × 22` | unit | AC157 |
| 279 | with_booster and with_state: tables, dotted keys, inline tables, missing tables added, comments kept, out of range | unit | AC158 |
| 280 | session: unsaved after a booster change and back; w writes; reload reads; a new profile copies | unit | AC158 |
| 281 | FileProfileStore.save writes the booster into a real file | unit (tmp_path) | AC158 |
| 282 | end to end: booster on, rt 0.5: RT 64 → 128 on the virtual pad; after t, 64 | e2e | AC160 |

Existing tests change with the layout and the state type: `CONTROLS`, the layout tests at 80 × 22 and
48 × 22 (Swaps panel 3 rows lower), the size messages, the e2e screen slices and resize steps; every
`ProfileState` gets `booster`. Checked outside the tests: the booster in a racing game (user); trigger values of
the real pads at rest (a value above 0 at rest is raised by the booster).

## 20t. Test list (stage 27)

| # | Test | Kind | AC |
|---|---|---|---|
| 265 | key_action: `Q` gives Quit on the main screen, `q` gives nothing; `Q` in overlays as other letters | unit | AC150 |
| 266 | controls() and render: `q  quit` below `with Shift`; the compact key line `Q quit` | unit | AC151 |

Existing tests change with the key: the `CONTROLS` list, the row of the section row in the style tests, the
compact key line, and the e2e tests quit with `Q`.

## 20s. Test list (stage 26)

| # | Test | Kind | AC |
|---|---|---|---|
| 244 | parse_windows: presets in file order, optional font, other keys ignored, default_window | unit | AC140 |
| 245 | parse_windows: each error of section 14d (types, ranges, names, 10 presets, default_window) | unit | AC140 |
| 246 | default_preset (default_window, first, built-in), find_preset, window_font | unit | AC140 |
| 247 | qt_font (Qt font text, short text, rounding, no family, size out of range) and font_text | unit | AC141 |
| 248 | default_font from the Konsole profile, from kdeglobals, the fallback, skipped values | unit (tmp_path) | AC141 |
| 249 | desktop_entry with Konsole: no presets, two presets, quoting in Name and Exec; without Konsole unchanged | unit | AC142 |
| 250 | ensure_launcher with konsole=True: Added and Updated with presets; a windows error gives LauncherFailed | unit (tmp_path) | AC142 |
| 251 | konsole_command for a preset, the built-in preset, XDG_STATE_HOME set and unset, options passed on | unit | AC143 |
| 252 | without_window_size: size, place and maximized keys of [MainWindow] removed, other keys and groups kept | unit | AC143 |
| 253 | open_window: state directory and file, execvpe arguments and environment (fake exec) | unit (tmp_path) | AC143 |
| 254 | open_window: settings error, unknown name, no konsole, exec error: notifications, fallback, exit 1 | unit (tmp_path) | AC144 |
| 255 | parse_args: --open-window with and without NAME, conflicts, --window and --window-font | unit | AC144 |
| 256 | parse_cell_answer: alone, among other bytes, partial, none; estimate_font_size | unit | AC145 |
| 257 | the TUI meter in a pseudo-terminal: query written, answer read, other bytes passed on, no answer | unit (pty) | AC145 |
| 258 | session: W box values, without window the message, ↑ / ↓ limits, Tab, typing, Esc | unit | AC146 |
| 259 | session: Enter saves with default yes and no, empty name, too many, write error | unit | AC147 |
| 260 | write_window on a real file: new file, existing preset kept comments and keys, default_window, 9 limit | unit (tmp_path) | AC147 |
| 261 | key_action in the save window box; W on the main screen | unit | AC146 |
| 262 | render: save window box wide and compact; key table with w; sizes 80 × 20 and 48 × 20 | unit | AC146, AC148 |
| 263 | end to end: --open-window with a fake konsole | e2e | AC149 |
| 264 | end to end: W and Enter with CSI 16 t answers writes the preset | e2e | AC149 |

Existing tests change with the layout and the menu entry: the layout tests move to 80 × 20 and 48 × 20, the
`CONTROLS` list gets the `w` row, the e2e screen slices move, the e2e tests set `PATH` so the menu entry they
expect does not depend on an installed Konsole. Checked outside the tests: `desktop-file-validate` on the Konsole
entry; the menu entry and its actions in KDE Plasma open Konsole with the preset; Ctrl+scroll zoom, `W` and
Enter save a preset that opens with the same font size and size (user).

## 20r. Test list (stage 25)

| # | Test | Kind | AC |
|---|---|---|---|
| 227 | make_swap for every kind of pair and every invalid pair; pair_controls, pair_names, pair_text | unit | AC132 |
| 228 | first_controls and partners: all free, a pair taken, the stick swap taken, no partner left | unit | AC132 |
| 229 | auto_label (taken labels get a number), control_name, check_label (empty, taken, stripped, own label) | unit | AC132, AC133 |
| 230 | with_state: rename, delete, add to `[[swaps]]`, to `swaps = [...]`, to `swaps = []`, delete all, comments kept | unit | AC136 |
| 231 | with_state: SwapsDiffer for other file labels; ValueError for origins out of order | unit | AC136 |
| 232 | session: e opens and closes the editor; without a profile the message | unit | AC131 |
| 233 | session: new swap through both lists, Esc back, label, enabled, shared control turned off, 9 swaps | unit | AC132, AC135 |
| 234 | session: rename, empty and taken label | unit | AC133 |
| 235 | session: delete prompt, y, n, Esc, selection after delete | unit | AC134 |
| 236 | session: engine outputs follow the list, panel and 1 … 9, unsaved and back to saved | unit | AC135 |
| 237 | session: w writes the list, reload drops it, switching asks, a new profile copies it | unit | AC136, AC137 |
| 238 | key_action in the editor, the control lists, the label entry and the swap delete prompt | unit | AC131–AC134 |
| 239 | render: editor wide and narrow, empty, control list with scrolling, label entry, delete prompt | unit | AC131–AC134 |
| 240 | key table with `e`; sizes 80 × 19 and 48 × 19, size message | unit | AC138 |
| 241 | FileProfileStore.save and create with an edited list on a real file | unit (tmp_path) | AC136 |
| 242 | parse_profile errors for pairs stay as before with make_swap | unit | AC132 |
| 243 | end to end: e, n, LB, RT, Esc, w; the file and the virtual pad | e2e | AC139 |

Existing tests change with the state type: every `ProfileState` gets `base` and `SwapState` entries; the
layout tests move to 80 × 19 and 48 × 19. Checked outside the tests: a new swap in a game (user).

## 20q. Test list (stage 24)

| # | Test | Kind | AC |
|---|---|---|---|
| 222 | controls(): the rows and their order | unit | AC125 |
| 223 | wide layout at 80 × 24 and 80 × 18: Controls panel with the section row, its styles, the message in the last row | unit | AC126, AC127 |
| 224 | Keys box in both layouts; at 48 × 18 rows 0–17 | unit | AC128 |
| 225 | size message at 48 × 17 and 47 × 18 (`needs 48 × 18`); 48 × 18 compact | unit | AC128 |
| 226 | end to end: wide screen at 80 × 24 with the new panel; resize shows the new minimum | e2e | AC127, AC128 |

The compact layout tests move from 48 × 17 to 48 × 18; the `CONTROLS` list of the view tests has the new rows;
the compact `+N more` test uses labels of 30 cells, since nine short swaps fit the 4 rows at 48 × 18.
Checked outside the tests: the colors of the section row in the user's terminal.

## 20p. Test list (stage 23)

| # | Test | Kind | AC |
|---|---|---|---|
| 210 | is_uv_tool and update_version with and without uv-receipt.toml | unit (tmp_path) | AC117 |
| 211 | find_uv: PATH, XDG_BIN_HOME, ~/.local/bin, ~/.cargo/bin, a file that is not executable, none | unit (tmp_path) | AC120 |
| 212 | upgrade_command and restart_command | unit | AC119 |
| 213 | update_and_restart: status 0, status 2, no uv, Ctrl+C, failed replacement; TerminalIO: status, 127, 130, Enter, end of input, Ctrl+C, failed exec | unit (fake UpdateIO, real processes) | AC119, AC121 |
| 214 | version_label and version_text | unit | AC123 |
| 215 | session: U opens the prompt with the version; y requests the update and quits; n and Esc close | unit | AC117, AC118 |
| 216 | session: U without an update version shows the message; the prompt blocks other keys; pad input works | unit | AC117, AC118 |
| 217 | key_action: U on the main screen; y, n, Esc in the update prompt | unit | AC118 |
| 218 | render: update prompt box in both layouts | unit | AC117 |
| 219 | key table rows; Keys box fits 48 × 17 | unit | AC122 |
| 220 | end to end: U in the development environment shows the message | e2e | AC124 |
| 221 | end to end: installed copy, fake uv, U, y, Enter, screen again with a new virtual pad | e2e | AC124 |

## 20o. Test list (stage 22)

| # | Test | Kind | AC |
|---|---|---|---|
| 206 | version_text with a commit, an editable install, no file | unit | AC114 |
| 207 | version_text with invalid JSON, JSON that is not an object, keys of other types | unit | AC114 |
| 208 | installed_version: development install with `(editable)`; a package that is not installed gives `unknown` | unit | AC114 |
| 209 | parse_args --version prints the version and exits 0 | unit | AC114 |

Checked outside the tests: `uv lock` after the bounds; `uv tool install` of `v0.2.0` from GitHub into a
separate directory and its `--version`.

## 20n. Test list (stage 21)

| # | Test | Kind | AC |
|---|---|---|---|
| 192 | desktop_entry text for a plain path | unit | AC104 |
| 193 | desktop_entry escapes in Exec and TryExec | unit | AC104 |
| 194 | desktop_entry with a control character gives ControlCharacterInPath | unit | AC104 |
| 195 | applications_dir with XDG_DATA_HOME set, unset, empty | unit | AC105 |
| 196 | ensure_launcher: Added with new directories, Updated, Unchanged, LauncherOff | unit (tmp_path) | AC106 |
| 197 | ensure_launcher: invalid settings, control character, write error | unit (tmp_path) | AC106 |
| 198 | read_launcher and write_launcher | unit (tmp_path) | AC107 |
| 199 | remove_launcher: Removed, NotPresent, other settings kept, errors | unit (tmp_path) | AC109 |
| 200 | message_command; DesktopNotifier.show with a missing program; SilentNotifier.show | unit | AC108 |
| 201 | launcher_notice for each result; update_launcher adds once, nothing for an empty path | unit | AC108 |
| 202 | parse_args --remove-launcher and its conflict; main --remove-launcher exit 0 and 2 | unit | AC109 |
| 203 | uinput_access: missing path, file without access, file with access | unit (tmp_path) | AC110 |
| 204 | virtual_pad_error texts for MISSING, NO_ACCESS, OK | unit | AC110 |
| 205 | end to end: the menu entry is written at start | e2e | AC112 |

Checked outside the tests: the entry passes `desktop-file-validate`; `uv tool install` from GitHub into a
separate directory gives a working command; the entry in the KDE Plasma menu starts the tool in a terminal
(by the user).

## 20m. Test list (stage 19)

| # | Test | Kind | AC |
|---|---|---|---|
| 187 | three swaps in one line in the wide and the compact layout | unit | AC100 |
| 188 | nine swaps wrap into lines at 80 × 18 and at 48 × 24 | unit | AC100, AC101 |
| 189 | a label longer than a whole line is shortened | unit | AC100 |
| 190 | more lines than rows: `+N more` on the last row at 48 × 17 and 80 × 18; only the marker when no swap fits beside it | unit | AC102 |
| 191 | a taller terminal shows nine one-line swaps at 80 × 24 | unit | AC101 |

## 20l. Test list (stage 18)

| # | Test | Kind | AC |
|---|---|---|---|
| 180 | big_text of ON and OFF in 3 rows | unit | AC96 |
| 181 | wide screen text at 80 × 24; waiting without a profile | unit | AC96, AC97 |
| 182 | compact screen text at 48 × 17, master off | unit | AC96, AC97 |
| 183 | Switch box styles ON and OFF | unit | AC96 |
| 184 | layout choice: 80 × 18 wide; 79 × 24 and 80 × 17 compact; 48 × 17 compact; size message at 47 × 17 and 48 × 16 | unit | AC98 |
| 185 | nine swaps at 80 × 18 and 48 × 17 above the message | unit | AC98 |
| 186 | end to end with pyte: wide screen, letter colors, NO_COLOR, resize to 100 × 30, 60 × 20, 46 × 20 | e2e | AC99 |

## 20k. Test list (stage 17)

| # | Test | Kind | AC |
|---|---|---|---|
| 168 | layout choice: 80 × 20 wide; 79 × 24 and 80 × 19 compact; 44 × 19 compact; size message at 43 × 19 and 44 × 18 | unit | AC88 |
| 169 | wide screen text at 80 × 24: connected, default, unsaved, three swaps, speed on | unit | AC89, AC91, AC92 |
| 170 | wide: nine swaps in 5 rows at 80 × 20 above the message in the last row; hold time in the key table | unit | AC89 |
| 171 | compact screen text at 44 × 19, master off; header without the title; long name and path | unit | AC90, AC91 |
| 172 | compact: nine swaps in 3 rows at 44 × 19 above the message and the key line | unit | AC90 |
| 173 | big_text of ON and OFF; switch styles ON and OFF | unit | AC91 |
| 174 | session: ShowKeys opens KeysHelp, CloseOverlay closes it, other actions do nothing; ShowKeys with another overlay does nothing | unit | AC93 |
| 175 | key_action: `?` → ShowKeys; in KeysHelp Esc and `?` → CloseOverlay, other keys None | unit | AC93 |
| 176 | key table box in both layouts | unit | AC93 |
| 177 | narrow profile list: name, marks, broken entry, selection, keys in two rows; full columns from 66 content cells | unit | AC94 |
| 178 | style_attributes and COLOR_PAIRS without the badge styles | unit | AC95 |
| 179 | end to end with pyte: wide screen at 80 × 24, green bold block letters, NO_COLOR bold, key table box, resize to 100 × 30, 60 × 20, 42 × 20 | e2e | AC95 |

## 20j. Test list (stage 16)

| # | Test | Kind | AC |
|---|---|---|---|
| 152 | cell_width: ASCII, Polish letters, wide, combining | unit | AC86 |
| 153 | render size: rows and cells for 80 × 24 and 120 × 40; size message below 80 × 20 | unit | AC77 |
| 154 | main screen text at 80 × 24: connected, default, unsaved, three swaps, speed on | unit | AC78–AC82 |
| 155 | main screen: waiting, no profile, no swaps, speed off, master off | unit | AC78–AC81 |
| 156 | header shortening: long name, long path | unit | AC78 |
| 157 | styles: badge, on-load flag, swap marks, bars, message tones, keys | unit | AC79–AC82 |
| 158 | nine swaps in three rows; a long label is shortened | unit | AC81 |
| 159 | profile list box: entries, selection style, marks, broken entry, empty list, dim main screen | unit | AC83 |
| 160 | profile list scrolling and range | unit | AC83 |
| 161 | prompts and name entry boxes, long name text | unit | AC83 |
| 162 | wide characters in a name and under an overlay; non-printable characters | unit | AC86 |
| 163 | session message tones | unit | AC84 |
| 164 | profile_file_name: free name, suffix, current name | unit | AC85 |
| 165 | session NameEntry.file for new and rename | unit | AC85 |
| 166 | style_attributes covers every style in both modes | unit | AC87 |
| 167 | end to end screen with pyte: main screen, badge color, list box, NO_COLOR, resize | e2e | AC87 |

## 21. Tooling

| Tool | Use |
|---|---|
| `uv` | environment, dependencies, running commands |
| `evdev-binary` ≥ 2.0, < 3 on x86_64, `evdev` ≥ 2.0, < 3 on other processors | runtime dependency: the same `evdev` module; `evdev-binary` has wheels only (both ship `py.typed`) |
| `tomlkit` ≥ 0.15, < 1 | runtime dependency: profile text edits that keep comments (ships `py.typed`) |
| `mypy` | strict type check of `src` and `tests` |
| `ruff` | format and lint |
| `pytest` | tests |
| `pyte` 0.8.2 | dev dependency: terminal emulator that reads the tool's screen in end-to-end tests (LGPL-3.0, ships `py.typed`) |

`pyproject.toml` settings:

```toml
[tool.mypy]
strict = true
disallow_any_explicit = true
disallow_any_unimported = true
warn_unreachable = true
enable_error_code = ["ignore-without-code", "redundant-expr", "truthy-bool",
                     "possibly-undefined", "explicit-override", "unused-awaitable"]
files = ["src", "tests"]

[tool.ruff.lint]
extend-select = ["ANN", "PGH", "B", "PT", "RUF", "I", "UP"]

[tool.pytest.ini_options]
addopts = ["--strict-markers", "--strict-config"]
xfail_strict = true
filterwarnings = ["error"]
```

The upper bounds matter for installed copies: `uv tool install` and `uv tool upgrade` resolve the
dependencies from `pyproject.toml`; `uv.lock` is not part of the package.

### Releases

1. `scripts/check.sh` passes.
2. `version` in `pyproject.toml` is raised (`0.MINOR.PATCH`, section 14c); `uv lock` updates the project
   entry in `uv.lock`.
3. Commit, then the tag `v<version>` on it: `git tag -a v<version> -m "v<version>"`.
4. `git push origin main --follow-tags` and `git push github main --follow-tags`.
5. `gh release create v<version> --repo EvenMoreH/controller-layout-swapper --title v<version> --notes-file
   <file>` with the changes since the previous release.

Known type gap: the `UInput` constructor in `evdev` 2.0.0 annotates `events` as `dict[int, Sequence[int]]`.
At runtime it also accepts `(code, AbsInfo)` pairs for axes, which the virtual pad needs. `virtual_pad.py`
contains one `# type: ignore[arg-type]` for this call. mypy reports it as unused once the annotation changes.

## 22. Plan: background process and tray (stages 30 to 32)

Overview of a planned change; not built. The work starts after the test period of `v0.5.0`; changes found in
that period come first, among them the trigger booster and trigger-as-button entries (stages 28 and 29).
Decisions so far (status.md Q46): a background process with a tray icon, the TUI
attaches to it, no start at login, the tray icon through a small pure Python D-Bus library. The open questions
at the end are answered before the stage that needs them.

### Goal

The tool keeps running when its window closes, like a program that minimizes to the tray: the virtual pad stays
for the game, and the tray icon or the menu entry opens the window again with the same state. Today closing the
window ends the tool and removes the virtual pad, and the game loses its controller.

### Behavior

| Action | Result |
|---|---|
| start the tool: menu entry, window preset action, `--open-window`, the command in a terminal | starts the background process when none runs, then the TUI attaches to it |
| close the Konsole window | the TUI ends; the background process, the virtual pad and the tray icon stay |
| left click on the tray icon | open question 2 |
| tray menu | open question 3; Quit ends the background process, the attached TUI and the virtual pad |
| Shift+q in the TUI | open question 1 |
| L3+R3, notifications | as today, from the background process |
| `--quit` | ends a running background process (the way out without a tray icon); exit status 0, also when none runs |

Konsole has no tray mode: "to the tray" means the window closes, and opening it again starts a new Konsole
window with the window preset, placed by KWin. The minimize button of Konsole minimizes to the task bar, as for
every window. Raising an open window from another process is not planned.

### Processes

```
Physical pad ──► background process ──► virtual pad ──► game
                 Session, engine, profiles, notifier, tray icon
                     ▲                │
         key actions │   unix socket  │ screen models
                     │                ▼
                 TUI: curses in Konsole or any terminal
```

- Background process: `<python> -m controller_layout_swapper --background [--profile PATH] [--device PATH |
  --name TEXT] [--no-notify]`, a hidden option that the TUI uses. It runs the main loop of today without curses:
  `select` on the physical pad, the listening socket, the TUI connection and the D-Bus connection, 50 ms tick.
  Standard input is `/dev/null`. Errors after the start go to notifications and to the message line of the
  attached TUI.
- Single instance: a Unix stream socket `$XDG_RUNTIME_DIR/controller-layout-swapper/socket` (directory mode
  0700). A background process that finds a socket that answers exits; a socket nobody answers (connection
  refused) is a leftover and is replaced. Without `XDG_RUNTIME_DIR` the tool says so and exits with status 2.
- Start: the TUI connects to the socket. Without an answer it starts the background process (new session,
  standard error to a pipe) and waits up to 5 s for the socket. When the background process ends before that
  (profile load error, no access to `/dev/uinput`), the TUI prints its standard error and exits with its exit
  status, so the messages and exit statuses of today stay.
- One TUI at a time: a new TUI takes over, the earlier one gets `close` and ends, and its window closes.
  Overlays (profile list, swap editor, boxes) are session state, so two views would share them.
- When the TUI detaches, an open overlay closes; text typed into a box is dropped.
- The TUI draws the screen model it receives and sends key actions. For `W` it measures its terminal (the
  `TerminalMeter` of today) and sends the measure; `--window` and `--window-font` go with `hello`.

### Protocol

- A message is a 4-byte big-endian length and a UTF-8 JSON object with a `type`; at most 1 MiB. Each message
  is parsed at the boundary into a typed message; an unknown or malformed message closes the connection.
- TUI → background: `hello` (version label, window name and font, terminal size), `key` (one key action),
  `measure` (columns, rows, cell size), `bye`.
- Background → TUI: `screen` (the screen model) after each change, `close` with a reason (quit, taken over,
  tray click, update), `refused` (other version, open question 6).

### Tray icon

- A StatusNotifierItem (`org.kde.StatusNotifierItem`) on the session bus, registered with
  `org.kde.StatusNotifierWatcher`; its menu through `com.canonical.dbusmenu`.
- Properties: `Id` `controller-layout-swapper`, `Title` `Controller Layout Swapper`, `Category` `Hardware`,
  `Status` `Active`, the icon (open question 4), `ToolTip` with the profile name, ON or OFF and the controller.
- `Activate` is the left click (open question 2); the right click shows the menu.
- Without a `StatusNotifierWatcher` on the bus (a desktop without tray support), the background process runs
  without the icon; the menu entry opens the window and `--quit` ends it.
- Library: chosen at the start of stage 31 by type hints (`py.typed`), maintenance, and use from the `select`
  loop without asyncio. Candidates: `jeepney`, `dbus-fast`. Tests run on a private session bus
  (`dbus-run-session`; `dbus-daemon` is installed on this machine).

### Update

`U` in the TUI: after `y` the background process quits (the virtual pad is removed, as today), `uv tool upgrade`
runs in the terminal of the TUI, and Enter starts the new version, background process and TUI. The prompt says
that the virtual pad is removed during the update.

### What stays

The engine, profiles, `settings.toml`, window presets, the menu entry text (it runs `--open-window`),
`--list-devices`, `--remove-launcher`, `--version`, the screen, the keys and the layouts (Shift+q per open
question 1).

### Stages

| Stage | Content | Result |
|---|---|---|
| 30 | `--background`, the socket and the protocol, start and attach from the TUI, single instance, take-over, start errors passed to the TUI, `W` over the protocol, the update flow, `--quit` | closing the window keeps the tool and the virtual pad; the menu entry opens the window again with the same state; Shift+q quits everything (no tray yet) |
| 31 | tray icon: StatusNotifierItem and dbusmenu, the icon and tooltip follow the state, left click, menu, Quit | the tool can be left in the tray |
| 32 | Shift+q per open question 1, `Open window` with the window presets in the tray menu, README "Background and tray", check in KDE Plasma (user) | release |

### Tests

- Protocol: every message encoded and parsed, malformed and oversized input (unit).
- Background process and TUI on a real socket in a temporary runtime directory, with the uinput test source pad
  (integration).
- End to end: a TUI in a pseudo-terminal starts the background process; closing the pseudo-terminal keeps the
  virtual pad; a second TUI shows the same state; `--quit` removes the virtual pad.
- Tray: a fake `StatusNotifierWatcher` on a private session bus; `Activate`, menu events and property changes.

### Not planned

Start at login (systemd user service, XDG autostart: status.md "Later"), raising an open window, more than one
attached TUI, terminals other than Konsole for the window (the command in any terminal still attaches).

### Open questions

1. Shift+q in an attached TUI: close the window only (Quit in the tray ends the tool), or quit everything.
2. Left click on the tray icon: open or close the window (like Steam), or switch the profile on or off.
3. Tray menu items: open window (a submenu of the window presets), switch on/off, profiles, swaps, Quit.
4. Tray icon for ON, OFF, waiting for the controller and no profile: the theme icon `input-gaming` with a state
   overlay, or icons drawn by the tool.
5. `--profile`, `--device`, `--name` or `--no-notify` given while a background process runs with other values:
   ignored with a message, applied, or refused.
6. A background process of another version (after `uv tool upgrade` outside the tool): the TUI offers to
   restart it (the virtual pad is created again), or refuses with a message.
7. A log file for errors of the background process besides notifications, for example
   `$XDG_STATE_HOME/controller-layout-swapper/background.log`.
