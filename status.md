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
| 8 | Stick speed with dead zone compensation and its own toggle, TUI speed keys, profile reload (design.md section 6a, "Stage 8" in sections 18–20d) | done |
| 9 | `factor` as share of the range above the dead zone; right stick keys `c` / `v`; dead zone keys with Shift (design.md section 6a, AC47–AC48, section 20e) | done; tested in SnowRunner with the BIGBIG WON dongle |
| 10 | `factor` step 0.05 for `z` / `x` / `c` / `v` (design.md AC49, section 20f) | done |
| 11 | Key `w` writes the stick speed into the profile file, keeping comments (design.md section 10 "Saving stick speed", AC50–AC55, section 20g) | done |
| 12 | Key `w` also writes the master switch and the swap toggles (design.md section 10 "Saving the profile state", AC56–AC60, section 20h) | done |
| 13 | Profile directory `profiles/`, `settings.toml` with the default profile, move of the earlier `profile.toml` (design.md section 10a, AC61–AC65a) | done |
| 14 | Profiles in the session: on-load flag, unsaved changes, profile list, switch, default, new profile, rename, delete (AC66–AC72a) | done |
| 15 | Profile list in the TUI, start profile in `main`, end to end (AC73–AC76) | done |
| 16 | TUI look: panels, colors, overlays as boxes (design.md section 14b, AC77–AC87, section 20j) | done |
| 17 | Two layouts (wide with the key table, compact for large fonts), block letters for the master switch, `?` key table (design.md section 14b, AC88–AC95, section 20k) | done |
| 18 | `Switch` box between `Profile` and `Controls`, 3-row block letters (design.md section 14b, AC96–AC99, section 20l) | done |
| 19 | Swaps in lines from left to right, `+N more` when the rows run out (design.md section 14b, AC100–AC102, section 20m) | done |
| 20 | Test of stages 14–19 with the real pads | done; no fixes needed |
| 21 | Installation: `evdev-binary` on x86_64, menu entry that adds itself, `--remove-launcher`, help for `/dev/uinput` errors, README "Installation" (design.md section 14c, AC103–AC112, section 20n) | done; checked in KDE Plasma |
| 22 | Versions and updates: upper bounds, `--version`, release 0.2.0 with tag and GitHub release, README "Update" and `git` (design.md section 14c, AC113–AC116, section 20o) | done; release `v0.2.0` |
| 23 | Update key `U` in the TUI: prompt, close, `uv tool upgrade`, start again (design.md section 14c, AC117–AC124, section 20p) | done; release `v0.3.0`; `U` checked by the user |
| 24 | Controls panel with a `with Shift` section, lower case letters; compact layout from 48 × 18 (design.md section 14b, AC125–AC130, section 20q) | done; checked by the user in the installed tool |
| 25 | Swap editor in the TUI: `e` opens the swap list; new swap, label, delete with a prompt; `w` writes the list (design.md sections 10 and 14, AC131–AC139, section 20r) | done; checked by the user in the installed tool; release `v0.4.0` |
| 26 | Window presets: `--open-window` starts Konsole with a preset font and size from `settings.toml`; menu entry actions per preset; `W` saves the current window (design.md section 14d, AC140–AC149, section 20s) | done; checked by the user in KDE Plasma; release `v0.5.0` |
| 27 | Quit with Shift+q: `Q` quits, `q` does nothing; `q  quit` below `with Shift` (design.md sections 14 and 14b, AC150–AC151, section 20t) | done; checked by the user; release `v0.5.0` |
| 28 | Trigger booster: `[booster]` in the profile, `t` toggle, `T` box, `Trigger booster` panel, `w`; minimum 80 × 22 and 48 × 22 (design.md section 6b, AC152–AC160, section 20u) | done; checked by the user in a racing game; release `v0.6.0` |
| 29 | Trigger as button: `as_button` entries in the swap list, threshold per entry, ← / → in the swap editor, `w` (design.md section 6, AC161–AC169, section 20v); then release `v0.6.0` | done; checked by the user in a racing game; release `v0.6.0` |
| 29a | Path in the `U` message outside a `uv tool` installation: `Not a uv tool install: <sys.prefix>`, home as `~` (design.md section 14c, AC170, section 20w) | done; not released |
| 30 | Background process: the TUI attaches over a Unix socket; closing the window keeps the tool and the virtual pad (design.md section 22) | planned |
| 31 | Tray icon: StatusNotifierItem and menu over D-Bus (design.md section 22) | planned |
| 32 | Background and tray finished: Shift+q, tray `Open window`, README (design.md section 22) | planned |

## Handoff (2026-11-30)

`v0.6.0` (stages 28 and 29: trigger booster and trigger as button, checked by the user in a racing game) is
released; the user installs it with `U`. Stage 29a (path in the `U` message, found in the test period of
`v0.6.0`: `U` in the repository `.venv` showed the message without saying which copy runs) is done and not
released. Next is stage 30 (design.md section 22: overview, stages 30 to 32 and open questions 1 to 7; the open questions are
asked before the stage that needs them, after a short picture of the behavior).

State:

- `main` is pushed to both remotes; nothing is in progress.
- Release `v0.6.0` (commit `35b187a`, stages 28 and 29): tag on both remotes, GitHub release
  `https://github.com/EvenMoreH/controller-layout-swapper/releases/tag/v0.6.0`. `uv tool install` from GitHub
  into a separate directory gives `controller-layout-swapper 0.6.0 (35b187a)`.
- Release `v0.5.0` (commit `1533b1e`, stages 26 and 27): tag on both remotes, GitHub release
  `https://github.com/EvenMoreH/controller-layout-swapper/releases/tag/v0.5.0`. `uv tool install` from GitHub
  into a separate directory gives `controller-layout-swapper 0.5.0 (1533b1e)`.
- Release `v0.4.0` (commit `423aa52`, stages 24 and 25): tag on both remotes, GitHub release
  `https://github.com/EvenMoreH/controller-layout-swapper/releases/tag/v0.4.0`. `uv tool install` from GitHub
  into a separate directory gives `controller-layout-swapper 0.4.0 (423aa52)`.
- Release `v0.3.0` (commit `01327e4`): tag on both remotes, GitHub release
  `https://github.com/EvenMoreH/controller-layout-swapper/releases/tag/v0.3.0`.
- The tool on this machine was updated with `uv tool upgrade`; `U` in it works (checked by the user).
- Remote `github` is `https://github.com/EvenMoreH/controller-layout-swapper.git` (public; `gh` credential
  helper over HTTPS). `main` is pushed to both remotes.
- `uv tool install git+https://github.com/EvenMoreH/controller-layout-swapper.git` into a separate directory
  installs `evdev-binary` without a build and gives a working command.
- `scripts/check.sh`: format, lint and strict type check clean; 1313 tests pass (unit, integration with a
  uinput test source pad, end to end in a pseudo-terminal read with `pyte`; one end to end test installs a copy
  with `uv tool install --offline` into a temporary directory and runs `U` with a fake `uv`; the window preset
  end to end tests use a fake `konsole` on `PATH` and answer `CSI 16 t` from the test terminal).
- Stages 14–19 work with the real pads (stage 20).
- Installed on this machine with `uv tool install` from GitHub; the KDE Plasma menu lists the entry and it
  starts the tool, as does the command in a terminal (checked by the user). The entry runs
  `~/.local/share/uv/tools/controller-layout-swapper/bin/python`.
- `uv tool upgrade` from a git source installs a new commit of the default branch while the version stays
  `0.1.0` (checked with a local clone); the tool environment keeps its path, so the menu entry stays valid.
  Without a new commit it reports `Nothing to upgrade`.

Facts for stage 26 (Konsole 26.08.3, KDE Plasma on Wayland; design.md section 14d):

- `--separate` is needed; `-p Font=`, `-p TerminalColumns=` and `-p TerminalRows=` apply only when
  `konsolestaterc` holds no window size (keys like `2 screens: Height=669`), which Konsole writes on close.
  A separate `XDG_STATE_HOME` keeps that state apart from the user's other Konsole windows.
- OSC 50 is ignored and there is no D-Bus call for the font. `CSI 16 t` gives `CSI 6 ; h ; w t`. Ctrl+scroll
  changes the font by 1 point per step. Hack 10 has 15 × 8 pixel cells, Noto Sans Mono 10 18 × 8; the zoom
  probe gave cell heights 23, 27, 28 and 32 for 13, 15, 16 and 17 points, so the estimate can be one point
  off (32 pixels gives 18).
- An earlier `-qwindowgeometry` probe changed `~/.local/state/konsolestaterc` (`2 screens`); it was set back
  to Height=840, Width=1432.
- `desktop-file-validate` accepts the Konsole entry without presets and with two presets (a path with a space,
  a name with `"`, `$`, `\` and `%`).

Facts for stages 21 to 23:

- `uv tool install` and `uv tool upgrade` from a git URL need the `git` program (`Git executable not found`
  without it).
- The installed tool environment has `uv-receipt.toml` in `sys.prefix`; the package metadata has
  `direct_url.json` with `vcs_info.commit_id` (this machine: `ff23b7c`).

- `evdev` 2.0.0 is a source package on PyPI: it builds with a C compiler and the kernel headers
  (`linux/input.h`). `evdev-binary` 2.0.0 has x86_64 wheels only (manylinux_2_34 and musllinux_1_2, CPython
  3.11–3.15), ships `py.typed` and the same `evdev` module.
- `uv tool install .` into a separate directory gives a working `controller-layout-swapper` command (Python
  3.12.15); with the stage 21 dependencies it installs `evdev-binary` without a build. The test suite passed on
  Python 3.14.10 before stage 21 (650 tests).
- `desktop-file-validate` accepts the entry for a plain path and for a path with a space, `"`, `$`, `` ` ``,
  `\`, `%` and non-ASCII letters.
- `/dev/uinput` on this machine has the udev property `DEVNAME=/dev/uinput` and the tags `seat`, `uaccess`.
- Windows: `evdev`, uinput, `select` on standard input, `curses`, `notify-send` and the XDG paths are Linux or
  Unix only. `controls`, `engine`, `events`, `normalize`, `profile`, `profile_edit` and `speed` hold no Linux
  calls; `app` imports `device.Disconnected` (`device` imports `evdev`) and `profile_dir` (XDG paths), and
  `view` imports `app`.
- "Later" items. The tool exits with status 2 without a terminal on standard input and output, so a systemd
  user service needs a run mode without the TUI. A tray icon in KDE Plasma uses StatusNotifierItem over D-Bus.

Resume: `uv run controller-layout-swapper` (README "Usage"); layout and keys in design.md sections 14 and 14b;
test lists in design.md section 20 and its stage sections.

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
  `find_pads` integration tests compare paths of `PadInfo` entries. `--list-devices` with both real pads on
  lists both pads; `--list-devices --name` lists the matching one.

- Stage 8: `speed.py` (`shape`), `[speed]` in the profile format and the default profile text,
  `Engine.set_speed_enabled`, `set_stick_speed`, `set_profile`, `speed`; keys `s`, `z`, `x`, `n`, `m`, `r`;
  speed line in the TUI; the help text is two lines. 310 tests pass. The TUI render tests and the e2e test
  changed with the screen layout and a shared start-up helper.

- Stage 8 game test in SnowRunner with the 8BitDo dongle: with `deadzone = 0`, `factor = 0.3` gives no
  response, `factor = 0.4` gives slowed response. Keys should sit under the left hand.

- Stage 9: `shape` scales the range above the dead zone; `deadzone` no longer has to be below `factor`;
  keys `c` / `v` (right factor), `Z` / `X` / `C` / `V` (dead zone, step 0.05); `n` and `m` have no action.
  324 tests pass. Expected values of the stage 8 speed tests with a dead zone changed with the formula.

- Stage 9 game test in SnowRunner with the BIGBIG WON dongle: with `deadzone = 0.35`, the game responds to
  `factor = 0.1`. The values were set with the TUI keys, Shift keys included, in a real terminal.

- Stage 10: `SPEED_STEP` is 0.05. The stage 8 and 9 session tests of factor steps expect 0.05 steps.

- The Ascent: the game uses only the virtual pad; stick speed works.

- Stage 11: `profile_edit.py` (`with_speed`, `tomlkit`), `config.save_speed`, `SaveSpeed`, `Saved`, `Saver`,
  key `w`; 351 tests pass. The TUI help line shows `w: save speed`; `Session` takes the saver. The e2e tests
  ignore virtual pads that exist before the tool starts.

- Stage 12: `ProfileState`, `with_switches`, `with_state`, `SwapsDiffer`; `config.save_state`,
  `SwapsChanged`, `describe_save_error` (replace `save_speed`); `SaveProfile` (replaces `SaveSpeed`); TUI help
  `w: save`, message `Profile saved: <path>`. The stage 11 save tests changed with the renamed functions and
  the saver argument; the e2e save test checks the parsed file.

- Stage 13: `profile_dir.py` (`ConfigDir`, `config_dir`, `trash_dir`, `prepare_profiles`, `list_profiles`,
  `read_default`, `write_default`, `profile_slug`, `create_profile`, `rename_profile`, `trash_profile`,
  `FileProfileStore`), `profile_edit.with_name`; `ProfileState.master` renamed to `on_load`;
  `config.replace_file` and `config.os_reason` are public. Not used by `main` yet.

- Stage 14: `Session` takes a `StartProfile` (`Loaded` or `NoProfile`) and a `ProfileStore`; `Reloader`,
  `Saver` and `Saved` are removed. On-load flag (`o`), unsaved changes, profile list with switch, default,
  new profile, rename and delete, unsaved prompt and delete prompt. `w` writes the on-load flag instead of the
  master switch state; the stage 12 save tests changed to that.
- Stage 15: `key_action(key, overlay)` reads `get_wch` keys (non-ASCII letters in the name entry); Escape
  delay 25 ms; file line, third help line and overlay lines in `render`. `main` uses `start_profile`:
  `--profile`, or the prepared profile directory and its default profile. `config.default_profile_path` and
  the `create_default` argument of `load_profile` are removed, with their tests. 518 tests pass. Checked in a
  pseudo-terminal: a name with Polish letters gives `zazolc-gesla.toml`; rename and delete to the trash work.

- Stage 16: `view.py` (`Style`, `Span`, `cell_width`, `render(model, width, height)`): panels, colors,
  overlays as boxes in the middle, wide characters; `tui.py` draws the spans with `style_attributes` and
  `COLOR_PAIRS`, `NO_COLOR`, redraw at the new size after a resize. `Tone` for every message;
  `NameEntry.file` from `profile_dir.profile_file_name`. `pyte` dev dependency for end-to-end screen tests.
  The `render` tests of `test_tui.py` are replaced by `test_view.py`; the name entry tests gained the `file`
  field. 608 tests pass. With `NO_COLOR` the terminal background stays (found by the end-to-end test).

- Stage 17: wide layout from 80 × 20 (panels on the left, `Controls` key table on the right, message in the
  last row) and compact layout from 44 × 19 (one column, one key line, `?` opens the `Keys` box); master switch
  state in 2-row block letters (`big_text`); stick speed in one row per stick; narrow profile list without the
  file column and with the list keys in two rows. `Style.BADGE_ON` / `BADGE_OFF` and the black-on-green color
  pair are removed. `KeysHelp` overlay and `ShowKeys` action in the session. Existing tests changed with the
  layout: the screen texts, row numbers and styles in `test_view.py`, the color tables in `test_tui.py`, the
  screen, colors and resize sizes in the end-to-end tests.

- Stage 18: `Switch` panel (18 cells, `ON` / `OFF` in 3-row block letters, centered) between `Profile` and
  `Controls`; `Profile` with 3 content rows; wide layout from 80 × 18, compact layout from 48 × 17 with
  `Profile` and `Switch` side by side. Existing tests changed with the layout: screen texts, row numbers and
  sizes in `test_view.py` and in the end-to-end tests.

- Stage 19: swaps in lines from left to right, 3 spaces apart, wrapping to the next line; the Swaps panel takes
  the rows above the message line, and `+N more` on the last row counts the swaps that do not fit. Layout sizes
  unchanged (80 × 18, 48 × 17). Existing tests changed with the layout: the swap rows in the screen texts and
  the nine-swap tests in `test_view.py`.

- Stage 20: test with the real pads in the terminal of Zed (KDE Plasma). Each item works: start without
  `--profile` with the default profile and the `Switch` box colors; master switch with space and with L3 + R3;
  profile list (switch, unsaved prompt, default, new profile, rename, delete to the trash); swaps, stick speed
  keys with Shift, `w` and `r`, with the effect in the game; compact layout, size message, `?` box and redraw
  after a resize; pad unplugged and plugged in again. A pad of another model connected in place of the first
  one was picked up and the tool went on.

- Stage 21: `evdev-binary` on x86_64 and `evdev` on other processors; `launcher.py` (`applications_dir`,
  `desktop_entry`, `ensure_launcher`, `remove_launcher`); `profile_dir.data_home`, `read_launcher`,
  `write_launcher` (`write_default` and `write_launcher` share one settings writer, which creates the
  configuration directory); `Notifier.show` and `notify.message_command`; `virtual_pad.uinput_access`;
  `__main__.update_launcher`, `launcher_notice`, `virtual_pad_error`, option `--remove-launcher`; the notifier
  is created before the virtual pad. README "Installation", "Menu entry" and the `/dev/uinput` commands. 705
  tests pass. The unit tests of `main` set `XDG_DATA_HOME`. In the plan, `LineBreakInPath` became
  `ControlCharacterInPath`: a tab or another control character cannot be written in a desktop entry value
  either.

- Stage 22: upper bounds `evdev`/`evdev-binary` `<3`, `tomlkit` `<1`; `version.py` (`version_text`,
  `installed_version`), option `--version`; README: `git` in the requirements, "Update" section; release steps
  in design.md section 21; version `0.2.0`, tag `v0.2.0`, GitHub release. 720 tests pass.
- Stage 23: `update.py` (`is_uv_tool`, `update_version`, `find_uv`, `upgrade_command`, `restart_command`,
  `update_and_restart`, `TerminalIO`); `version_label`, `installed_label`; `RequestUpdate`, `ConfirmUpdate`,
  `UpdatePrompt`, `Session(update_version=…)`, `update_requested`; key `U`; key table rows `w r` and `U`;
  README "Update" and "Keys". The `CONTROLS` list of the view tests has the new rows. 769 tests pass.
- Stage 24: `KeyRow`, `SectionRow`, `ControlRow`; `controls()` lists the Shift keys in lower case below the
  `with Shift` row (`BORDER` lines, `TITLE` text); compact minimum 48 × 18 (`MIN_HEIGHT`). README: Shift +
  key notation, 48 × 18. Existing tests changed with the layout: `CONTROLS`, the compact tests at 48 × 18 (the
  compact `+N more` test uses 30-cell labels), the size messages, the e2e screen slices. 774 tests pass.
- Stage 25: `swaps.py` (control names, pairs, partner lists, labels); `make_swap` in `profile.py` (the parser
  uses it); `SwapState`, `ProfileState.base`, `saved_state`, `with_swaps` (replaces `with_switches`); session
  swap list with origins, `OpenSwaps`, `NewSwap`, `ChooseSelected`, overlays `SwapEditor`, `ControlPicker`,
  `LabelEntry`, `SwapDeletePrompt`; keys `e`, editor and control list maps; key table row `e`; minimum 80 × 19
  and 48 × 19. README "Swap editor", sizes, `w`. Existing tests changed with the state type and the layout:
  every `ProfileState` gets `base` and `SwapState` entries, the `with_switches` tests use `with_swaps`, the
  layout tests at 80 × 19 and 48 × 19 (swap panel tests have one more row), the e2e screen slices. 919 tests
  pass.
- Stage 26: `windows.py` (presets, the Konsole command, `konsolestaterc` text, the `CSI 16 t` answer, the font
  size estimate); `konsole.py` (default font, the Konsole state directory, `open_window`, `FileWindowStore`);
  `read_windows`, `write_window`, `config_home`, `state_home` in `profile_dir.py`; the Konsole menu entry with
  one action per preset; `--open-window`, `--window`, `--window-font`; `TerminalMeter` in `tui.py`; key `W`
  and the box `Save window`; key table row `w`; minimum 80 × 20 and 48 × 20. README "Window presets", sizes,
  `--open-window`, Shift + `w`. Existing tests changed with the layout and the new key: `CONTROLS`, the layout
  tests at 80 × 20 and 48 × 20 and the row numbers of boxes in the compact layout, the size messages, the
  e2e screen slices and the 48 × 19 resize step; `W` is no longer an unmapped key in `test_tui.py`; the e2e
  tool runs with `PATH` set to an empty directory unless a test sets it. 1115 tests pass.
- Stage 27: `Q` quits instead of `q`; `q  quit` is the last row of the key table, below `with Shift`; the
  compact key line ends with `Q quit`. README "Keys". Existing tests changed with the key: `CONTROLS`, the
  section row in the style tests one row up, the compact key line, the overlay key tests use `Q`, `q` is an
  unmapped key, and the e2e tests quit with `Q`. 1115 tests pass.
- Stage 28: `booster.py` (`boost`); `[booster]` in the profile (`BoosterSettings`, `full_at` 0.1 to 1.0,
  errors with their key path); the engine boosts each game trigger from the control that drives it and
  recomputes both triggers on a booster change without a release; `t`, `T` and the booster box (↑ ↓ ← → `t`
  Esc `T`); the `Trigger booster` panel (rows 10–12, the Swaps panel 3 rows lower); `t` rows in the key table
  (18 rows); minimum 80 × 22 and 48 × 22; `w`, reload, `● unsaved` and a new profile carry the booster;
  `percent` in `swaps.py`. README "Trigger booster", keys and sizes. Existing tests changed with the layout
  and the state type: `CONTROLS`, the layout tests at 80 × 22 and 48 × 22, the size messages, the overlay rows
  at 48 × 22, the control list scroll test with 17 names (15 controls fit at 48 × 22), the e2e screen slices
  and resize steps, `ProfileState` with `booster`. The end to end booster test fails with `boost` broken and
  with `t` unmapped. 1229 tests pass.
- Stage 29: `TriggerAsButton` (`as_button`, `threshold` 0.05 to 0.95, default 0.1) in the swap list, with
  `MixedSwap`, `UnknownKey` for `threshold` with `pair`, `WrongType` for another `as_button`, `OutOfRange`
  and `ActiveOverlap` for two enabled entries of one trigger (`ButtonMode` as its shared control); the engine
  gives the game trigger 255 from the threshold and 0 below half of it, after the pair swaps and before the
  booster; `set_threshold` recomputes without a state change; `As button` ends the partner list of LT and RT;
  ← / → step the threshold in the swap editor; editor keys in two rows below 50 content cells and the
  threshold at the end of narrow rows; `w` writes a changed threshold and appends entries. README "Trigger as
  button" and the swap editor. The end to end test fails with the levels off and with a wrong `as_button` in
  the file. 1309 tests pass.
- Stage 29a: `update.py` `UvTool`, `OtherInstall`, `Installation`, `home_relative`, `installation` (replaces
  `update_version`); `Session(installation=…)`; `U` outside a `uv tool` installation shows
  `Not a uv tool install: <sys.prefix>` with the home directory as `~`. The unit test of the message and the end
  to end test fail with the path left out. 1313 tests pass.
- tomlkit: a table appended to `[[swaps]]` after a table that ends the file follows it without an empty line,
  so the tool adds one; deleting every `[[swaps]]` table gives `swaps = []` before the other top-level keys.

## Next

- Test period of `v0.6.0` (user); changes found in it come first.
- Question for the user: window presets accept `rows` from 20 (design.md section 14d), while the screen now
  needs 22 rows; a preset with 20 or 21 rows opens the size message. Raising the range to 22 makes existing
  files with 20 or 21 rows invalid.
- Then stages 30 to 32, background process and tray (design.md section 22, overview and open questions),
  starting with stage 30, the split into the background process and the TUI.

## Later

- Start at login (systemd user service or XDG autostart); not part of stages 30 to 32.
- Steam Input test in SnowRunner with Steam Input on (user), when the other features are done; until then
  README "Games" tells users to turn Steam Input off.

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
| Q8 | Tuning while the game runs | TUI keys step the factor, `w` writes it, `r` reloads the profile file |
| Q9 | TUI keys | under the left hand: `z`/`x` left, `c`/`v` right, Shift for the dead zone |
| Q10 | Meaning of `factor` | share of the range above the game's dead zone |
| Q11 | `factor` key step | 0.05, the same as the dead zone step |
| Q12 | Lowest `factor` | 0.1 |
| Q13 | Saving stick speed | key `w`; writes `speed.enabled`, `factor`, `deadzone`; comments stay; `tomlkit` |
| Q14 | What `w` writes | the whole state of the tool: master switch, swap toggles, stick speed (changed by Q15) |
| Q15 | "On at load" | per profile: the `enabled` key; applies at start and at a switch; `o` flips it; `w` writes it instead of the current master state |
| Q16 | Switch with unsaved changes | prompt: `w` save and switch, `n` discard and switch, Esc stay |
| Q17 | Profile files | `profiles/*.toml` and `settings.toml`; the earlier `profile.toml` moves into `profiles/` |
| Q18 | New profile | copy of the active profile from the TUI with a typed name |
| Q19 | Rename and delete | in the TUI; rename changes `name` and the file name; delete moves the file to the XDG trash; the active profile cannot be deleted |
| Q20 | TUI look | curses; panels in boxes; profile list and prompts as boxes in the middle; all keys on screen |
| Q21 | Screen check in tests | `pyte` as a dev dependency |
| Q22 | Public repository | `https://github.com/EvenMoreH/controller-layout-swapper.git`; full history pushed after stage 21 |
| Q23 | Menu entry | added by the tool at start; written again when its text differs |
| Q24 | Menu entry feedback | desktop notification when added and when writing fails |
| Q25 | Turning the menu entry off | `--remove-launcher` deletes it and sets `launcher = false` in `settings.toml` |
| Q26 | Swap editor | key `e`; delete asks first; its own stage (25) |
| Q27 | Update from the TUI | key `U` (Shift+u) with a prompt; the TUI closes, `uv tool upgrade` runs in the terminal, Enter starts the tool again with the same options; its own stage (23) |
| Q28 | Versions | `0.MINOR.PATCH`; first release `0.2.0` with tag `v0.2.0` and a GitHub release |
| Q29 | Dependency bounds | `evdev-binary` and `evdev` `<3`, `tomlkit` `<1` |
| Q30 | Room for `U` in the key table | `w` and `r` share a row; layout sizes unchanged |
| Q31 | After the update | Enter starts the tool again, also after a successful update |
| Q32 | Shift keys in the Controls panel | lower case letters; Shift keys below a `with Shift` section row; stage 24, before the swap editor |
| Q33 | Keys box with 14 rows | compact minimum 48 × 18; the box keeps its separator and `Esc close` |
| Q34 | Key `e` in the key table | its own row after `1-9`; minimum 80 × 19 and 48 × 19 |
| Q35 | State of an added swap | enabled; enabled swaps that share a control turn off (Q1) |
| Q36 | Terminal size and font presets | Konsole only: the tool starts Konsole itself with `-p Font`, `TerminalColumns`, `TerminalRows` |
| Q37 | Number of window presets | named presets in `settings.toml`, one default; each preset is an action of the menu entry |
| Q38 | Saving the current window | key `W` (Shift+w); font size estimated from the cell size that Konsole reports; ↑ / ↓ correct it |
| Q39 | Without presets | the menu entry opens a built-in preset: the default Konsole font, 100 × 30 |
| Q40 | Window size at each launch | always the preset size: the remembered size of the tool's Konsole state is removed before the launch |
| Q41 | Monitor of the window | not handled by the tool (KWin decides) |
| Q42 | Default preset when saving | `Default` row in the save window box, Tab flips it |
| Q43 | Room for `w  save window` in the key table | its own row; minimum 80 × 20 and 48 × 20 |
| Q44 | Quit key | Shift+q (`Q`); `q` does nothing; Ctrl+C still quits; the compact key line shows `Q quit` |
| Q45 | Steam Input | README tells users to turn it off for the game; the test with Steam Input on waits until the other features are done |
| Q46 | Background and tray | like a program that minimizes to the tray: a background process holds the pads and the tray icon, the TUI attaches to it, no start at login, a small pure Python D-Bus library; plan in design.md section 22 |
| Q47 | Trigger booster | per game trigger, `full_at`: full output at X % of the travel (10 … 100 %, step 5 %); its own toggle, independent of the master switch, like stick speed |
| Q48 | Trigger as button | an entry of the swap list, toggled with `1` … `9` and applied only with the master switch on; 255 from the threshold, 0 below half of it |
| Q49 | Trigger as button with a swap of the same trigger | combined: the entry acts on the game trigger, whichever control drives it |
| Q50 | Threshold of a trigger-as-button entry | per entry, default 10 %, ← / → in the swap editor within 5 … 95 % |
| Q51 | Booster keys | `t` flips the booster, `T` (Shift+t) opens the box `Trigger booster` |

## Needs hardware

- Trigger values of the real pads at rest (a value above 0 at rest is raised by the booster).
