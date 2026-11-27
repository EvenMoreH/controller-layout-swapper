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

### Out of scope

- Macros, turbo, combos, sequences.
- Keyboard and mouse emulation.
- Gyro, per-game auto-switching, cloud sync.
- Force feedback of any kind: no rumble passthrough from the game, no rumble on the physical pad.
- D-pad swaps (the D-pad is passed through unchanged).
- Saving toggle changes back to the profile file.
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

A swap is a pair of controls. While a swap is active, input from either control is emitted as the other.

| Kind | Pair | Behavior |
|---|---|---|
| Button ↔ button | any two different buttons | press/release of A is emitted as press/release of B, and B as A |
| Stick ↔ stick | `left_stick`, `right_stick` | the whole stick: `ABS_X` ↔ `ABS_RX`, `ABS_Y` ↔ `ABS_RY`, `l3` ↔ `r3`; values unchanged |
| Trigger ↔ trigger | `lt`, `rt` | `ABS_Z` ↔ `ABS_RZ`; values unchanged |
| Trigger ↔ button | one trigger, one button | see below |

Trigger ↔ button:

- Physical trigger → output button: the button is pressed when the trigger value rises to `press × 255` or more,
  and released when it falls below `release × 255`. Output is emitted only when the button state changes.
- Physical button → output trigger: press emits 255, release emits 0.

A stick swap covers `left_stick`, `right_stick`, `l3` and `r3`, so it shares a control with every swap that uses
`l3` or `r3`.

Controls not covered by an active swap pass through unchanged. The engine emits an output event only when the
value of that virtual pad output changes. A stick can only be swapped with the other stick.
A control cannot be swapped with itself.

### Shared controls

Two swaps share a control when the same control appears in both, for example `lb ↔ rb` and `rt ↔ rb`. At most
one swap per control is enabled at a time. Turning a swap on turns off every enabled swap that shares a control
with it. Both changes form one state change. In the profile file, two enabled swaps that share a control are a
parse error (`ActiveOverlap`).

### Master switch

When the master switch is off, every event passes through unchanged and the swap toggles keep their values.
When it is on, the active swaps are the enabled ones.

## 7. State change transition

A state change is a master switch change, or a swap toggle change while the master switch is on. A swap toggle
change while the master switch is off only updates the toggles. On every state change the engine:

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

## 10. Profile file

Location: `$XDG_CONFIG_HOME/controller-layout-swapper/profile.toml` (`~/.config/...` when `XDG_CONFIG_HOME` is
unset), or the path given with `--profile PATH`. When the file does not exist at the default location, the tool
writes the default profile there and loads it.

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

Control names: `a`, `b`, `x`, `y`, `lb`, `rb`, `back`, `start`, `guide`, `l3`, `r3`, `lt`, `rt`, `left_stick`,
`right_stick`.

Optional keys and defaults: `enabled` (top level) = `false`, `chord.hold_ms` = 1000, `trigger.press` = 0.5,
`trigger.release` = 0.4, `swaps[].enabled` = `false`. Required keys: `name`, `swaps`, `swaps[].label`,
`swaps[].pair`. At most 9 swaps.

Parse errors. Each one names the key path, for example `swaps[2].pair`:

| Error | Cause |
|---|---|
| `TomlSyntaxError` | file is not valid TOML (line and column) |
| `MissingKey` | required key absent |
| `UnknownKey` | key not listed above |
| `WrongType` | value of the wrong type |
| `UnknownControl` | control name not in the list |
| `InvalidPair` | pair kinds not in the table in section 6, or not exactly two items |
| `SelfSwap` | both items are the same control |
| `DuplicateLabel` | two swaps with the same label |
| `OutOfRange` | `hold_ms`, `press`, `release` outside their ranges, or more than 9 swaps |
| `ActiveOverlap` | two enabled swaps share a control |

### Load errors

| Error | Cause | Message |
|---|---|---|
| `ProfileNotFound` | `--profile PATH` names a file that does not exist | `<path>: file not found` |
| `ProfileUnreadable` | the file or its directory cannot be read or written | `<path>: <OS error text>` |
| `ProfileInvalid` | the file content has a parse error from the table above | `<path>: <key path>: <description>` |

On a load error the tool prints the message to stderr and exits with status 2, before creating the virtual pad.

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
- `--device PATH` selects a device. Otherwise the first candidate in event number order is used.
- The device is grabbed with `EVIOCGRAB`. While grabbed, the kernel delivers its events only to the tool: other
  evdev readers and the joydev interface (`/dev/input/js*`) receive nothing.
- Disconnect: `PhysicalPad.read` returns `Disconnected`, or raises `OSError`. The engine release (section 7) is
  written to the virtual pad, the device is closed, and the TUI shows `Controller disconnected` (with the error
  text for `OSError`).
- While no pad is open, the tool tries to open one every 1000 ms: the `--device` path when given, otherwise
  `find_pad()`. A failed open shows `Cannot open <path>: <error text>` and is retried on the next attempt. A
  successful open shows `Controller connected: <name>`.

## 13. Permissions

The tool needs read/write access to `/dev/uinput` and read access to the controller's `/dev/input/event*` node.
No root.

- On systemd systems, joystick event nodes receive a `uaccess` ACL for the logged-in user from
  `70-uaccess.rules`.
- Steam installs `60-steam-input.rules`, which gives `/dev/uinput` a `uaccess` ACL.
- Without these, a udev rule is needed (documented in README).

## 14. TUI

curses, standard library. The screen is redrawn after every input batch, key and tick. Lines longer than the
terminal width are cut; lines below the terminal height are not drawn.

| Key | Action |
|---|---|
| space | flip the master switch |
| `1` … `9` | flip the toggle of swap 1 … 9; keys without a swap do nothing |
| `q` | quit |

On quit, SIGINT or SIGTERM the tool writes the engine release to the virtual pad, closes the physical pad and
removes the virtual pad. Exit status 0.

## 14a. Command line

```
controller-layout-swapper [--profile PATH] [--device PATH] [--no-notify]
python -m controller_layout_swapper [same options]
```

| Option | Effect |
|---|---|
| `--profile PATH` | profile file; default `$XDG_CONFIG_HOME/controller-layout-swapper/profile.toml` |
| `--device PATH` | event node of the physical pad; default: first candidate from `find_pad()` |
| `--no-notify` | no desktop notifications |

| Exit status | Cause |
|---|---|
| 0 | quit by key or signal |
| 1 | the virtual pad cannot be created (message on stderr, for example missing access to `/dev/uinput`) |
| 2 | profile load error, or invalid command line |

```
Controller Layout Swapper
Device:  <name> (<path>) | waiting for controller
Profile: One-hand (right)  Master: ON
  1 [x] Sticks
  2 [x] LT / RB
  3 [x] LB / RT
Hold L3 + R3 for 1.0 s to switch.
space: master  1-9: toggle swap  q: quit
<message>
```

A profile without swaps shows `  (no swaps in profile)` in place of the swap lines. Message line texts:
`Controller connected: <name>`, `Controller disconnected`, `Controller disconnected: <error text>`,
`Cannot open <path>: <error text>`, `Profile ON`, `Profile OFF`, `Swap <n> <label>: on|off`.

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

`SDL_JOYSTICK_HIDAPI=0` turns off SDL's hidraw access. Whether the game reads the 8BitDo vendor hidraw node is
checked in stage 6.

## 17. Module layout

```
src/controller_layout_swapper/
  __init__.py
  __main__.py        entry point: python -m controller_layout_swapper
  controls.py        Button, Trigger, Stick, StickAxis, DpadAxis, ranges, rest state
  events.py          PadEvent types
  normalize.py       raw → virtual pad range
  profile.py         TOML → Profile or ProfileError; default profile text
  engine.py          mapping, swaps, master switch, transition, chord
  evdev_codes.py     Control ↔ evdev code
  device.py          discovery, grab, read, disconnect (evdev)
  virtual_pad.py     uinput device (evdev)
  notify.py          notify-send
  tui.py             curses UI
  app.py             main loop
tests/
  unit/              pure modules
  integration/       uinput: a test source pad created with uinput, grabbed by the tool, read back from
                     the virtual pad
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
def default_profile_path(env: Mapping[str, str]) -> Path: ...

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

def load_profile(path: Path, *, create_default: bool) -> Profile | LoadError: ...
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
- **AC21** `load_profile` returns the parsed profile; with `create_default` and a missing file it writes
  `DEFAULT_PROFILE_TEXT` (creating directories) and returns the default profile; without `create_default` a
  missing file is `ProfileNotFound`; OS errors are `ProfileUnreadable`; parse errors are `ProfileInvalid`.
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
its events with deadlines.

Integration tests create uinput devices: a test source pad with the section 15 capabilities and the virtual
pad. They need read/write access to `/dev/uinput` and run as part of `scripts/check.sh`. They wait for device
nodes by polling with a deadline. They do not write `BTN_MODE`.

## 21. Tooling

| Tool | Use |
|---|---|
| `uv` | environment, dependencies, running commands |
| `evdev` ≥ 2.0 | runtime dependency (ships `py.typed`) |
| `mypy` | strict type check of `src` and `tests` |
| `ruff` | format and lint |
| `pytest` | tests |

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

Known type gap: the `UInput` constructor in `evdev` 2.0.0 annotates `events` as `dict[int, Sequence[int]]`.
At runtime it also accepts `(code, AbsInfo)` pairs for axes, which the virtual pad needs. `virtual_pad.py`
contains one `# type: ignore[arg-type]` for this call. mypy reports it as unused once the annotation changes.
