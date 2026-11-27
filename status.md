# Status

## Stages

| # | Stage | State |
|---|---|---|
| 1 | Project skeleton: `pyproject.toml`, strict tooling, `scripts/check.sh`, one trivial test, README, `.gitignore` | done |
| 2 | Engine and profile (pure logic, test-first): design.md sections 5–10, 18–20 | done |
| 3 | Hardware probe of both dongles (design.md section 15); device and virtual pad adapters; integration tests with a uinput test source pad | done |
| 4 | TUI, chord wiring, notifications, main loop, profile file, command line (stages 4 and 5 of the first plan) | done |
| 5 | merged into stage 4 | — |
| 6 | Test in SnowRunner (Proton) with both dongles; double input check; README usage and udev section | done with the BIGBIG WON dongle |
| 7 | Device selection by name, `--list-devices`, `SYN_DROPPED` resync, pad state on open, terminal check (design.md "Stage 7" in sections 18–20c) | done |
| 8 | Stick speed with dead zone compensation and its own toggle, TUI speed keys, profile reload (design.md section 6a, "Stage 8" in sections 18–20d) | done; values in games not tested |

## Done

- design.md written from idea.md.
- Environment checked: Python 3.14.10, uv 0.13.10, `evdev` 2.0.0 installs and ships `py.typed`; `notify-send`
  present; `/dev/uinput` and joystick event nodes have `uaccess` ACLs for the session user.

- Plan approved.
- Stage 1: uv project (`uv_build`), `evdev` runtime dependency, mypy strict, ruff, pytest; `scripts/check.sh`
  passes. uv selects Python 3.12 for the project environment.

- Stage 2: `normalize.py`, `controls.py`, `events.py`, `profile.py` (model and parser), `engine.py`.
  82 unit tests; `scripts/check.sh` passes; no type escapes.

- Remote `origin` is `ssh://git@192.168.1.133:30009/EvenMoreH/controller-layout-swapper.git`. `idea.md` is
  not tracked by git.
- Hardware probe of both dongles recorded in design.md section 15.
- Stick swap includes L3 ↔ R3. 84 unit tests pass.

- Stage 3: `evdev_codes.py`, `device.py` (`is_candidate`, `find_pads`, `find_pad`, `PhysicalPad`),
  `virtual_pad.py` (`create_uinput`, `VirtualPad`). 135 unit and 8 integration tests pass. One type
  suppression: `virtual_pad.py`, `UInput` events argument (design.md section 21). `find_pads()` on this
  machine lists `/dev/input/event26` (BIGBIG WON) and `/dev/input/event28` (8BitDo).

- Stage 4: `config.py`, `notify.py`, `app.py` (`Session`), `tui.py`, `__main__.py`. 204 tests pass (unit,
  integration, one end-to-end test in a pseudo-terminal with a uinput test source pad). The stage 1 placeholder
  test `test_entry_point.py` is removed; `tests/devices.py` holds the test source pad and read helpers.

- Stage 6: SnowRunner with the BIGBIG WON dongle works; the game uses only the virtual pad without launch
  options. The BIGBIG WON pad is now `/dev/input/event28` (event numbers change between connections).

- Stage 7: `PadInfo`, `matching_pads`, `describe_pad`, `PacketFilter`, `PhysicalPad.state`; `--name`,
  `--list-devices`; pad state passed to the engine on open; exit 2 without a terminal. 225 tests pass. The
  `find_pads` integration tests compare paths of `PadInfo` entries. `--list-devices --name` with the real pads
  is not run yet: both pads were off (dongles in idle mode).

- Stage 8: `speed.py` (`shape`), `[speed]` in the profile format and the default profile text,
  `Engine.set_speed_enabled`, `set_stick_speed`, `set_profile`, `speed`; keys `s`, `z`, `x`, `n`, `m`, `r`;
  speed line in the TUI; the help text is two lines. 310 tests pass. The TUI render tests and the e2e test
  changed with the screen layout and a shared start-up helper.

## Next

- Stick speed values in the two games without a speed setting; game test with the 8BitDo dongle.

## Later

- Multiple profiles, tray icon, systemd user service.

## Resolved questions

| # | Question | Answer |
|---|---|---|
| Q1 | Turning on a swap that shares a control with an enabled swap | the other swap is turned off |
| Q2 | Rumble pulse on master switch change | none; feedback is notification and TUI |
| Q3 | Physical controls held across a state change | muted until they reach rest |
| Q4 | Device selection | `--name` substring ignoring case, `--list-devices` |
| Q5 | Stick speed belongs to | the game stick: it follows a stick swap |
| Q6 | Stick speed on/off | its own toggle, initial state in the profile, independent of the master switch |
| Q7 | Game dead zone | compensated (`deadzone` per game stick) |
| Q8 | Tuning while the game runs | TUI keys step the factor (not saved) and `r` reloads the profile file |

## Needs hardware

- Game test with the 8BitDo dongle.
- Stage 8: stick speed values in the two games without a speed setting.
