# Development

Everything you need to pick this project back up after months away.

## Restart in 30 seconds

```bash
uv run pytest                                  # WSL: sync the Linux venv (.venv/) and run the pure-logic tests
scripts/win pytest tests/test_cli.py -v        # Windows-native Python, same checkout
scripts/win ap --version                       # the CLI under Windows
```

## Two environments

There is one checkout, inside WSL. Both environments use it directly.

| | WSL (Ubuntu 24.04) | Windows 11 (native) |
|---|---|---|
| Used for | pure-logic tests, editing, git | anything touching hardware: capture card, ESP32 serial port |
| Python | system Python 3.12 via uv | uv-managed CPython 3.12 |
| venv | `.venv/` in the repo (gitignored) | `%LOCALAPPDATA%\switch2-autoplay\venv` |
| Run | `uv run <cmd>` | `scripts/win <cmd>` |

`scripts/win <args…>` runs `uv.exe run --project <repo UNC path> --directory <repo UNC path> <args…>`:

- The working directory is the repo root (as `\\wsl.localhost\…`), so relative paths in arguments are relative to the repo root, and `fixtures/` and `runs/` written by Windows Python land in this same WSL checkout. There is no mirror copy.
- The venv is kept off the UNC share: the script resolves `%LOCALAPPDATA%` through `cmd.exe` and sets `UV_PROJECT_ENVIRONMENT`, appending it to `WSLENV` so it reaches `uv.exe`.
- It finds `uv.exe` on `PATH` first, otherwise at `%USERPROFILE%\.local\bin\uv.exe`.
- Before running, it creates the venv if it is missing (`uv venv`, which does not start the launcher) and replaces `venv\Scripts\python.exe` with a copy of the uv-managed interpreter (plus its DLLs) whenever the two differ. uv creates that file as its own unsigned launcher, and Smart App Control blocked the launcher on 2026-11-17 (`Failed to query Python interpreter … os error 4551`) although it had run on 2026-11-11; the interpreter itself has stayed allowed. A copied interpreter next to `pyvenv.cfg` runs as the venv's python, and uv accepts it.
- Leading `--group NAME` pairs go to `uv run`: `scripts/win --group hw …` installs the `hw` dependency group (hidapi, esptool) before running.
- A first argument of `pytest` or `ap` is rewritten to `python -m pytest` / `python -m autoplay`, because Smart App Control blocks unsigned console-script launchers with os error 4551: `pytest.exe` is blocked today, and `ap.exe` is the same unsigned launcher and can be blocked at any time. Other arguments pass through unchanged.
- `scripts/win --print-env` prints the resolved venv path and runs nothing.

## How uv was installed on Windows

```bash
cd /mnt/c && powershell.exe -NoProfile -ExecutionPolicy Bypass -Command "irm https://astral.sh/uv/install.ps1 | iex"
cd /mnt/c && "$(wslpath -u "$(cmd.exe /c 'echo %USERPROFILE%' | tr -d '\r')")/.local/bin/uv.exe" python install 3.12
```

The installer refuses to run under the default execution policy; `-ExecutionPolicy Bypass` applies to that one process only. It puts `uv.exe` in `%USERPROFILE%\.local\bin`, which is not on `PATH` (the installer does not edit `PATH`); `scripts/win` does not need it to be. The Windows venv is created on the first `scripts/win` run.

## Commands

| Command | Purpose |
|---------|---------|
| `uv run pytest` | Pure-logic test suite (WSL) |
| `uv run ruff check .` | Lint |
| `kit verify` | The fast checks declared in `kit.toml [verify.fast]`: lint, format check, the firmware host tests, and the test suite without `test_pad_selftest.py` and two sequence-number tests that sleep on real timers (about 25 s) |
| `kit verify --all` | The fast checks, then `[verify.slow]`: the tests the fast lane leaves out, the whole suite under Windows-native Python, and a firmware build in `firmware/build-verify/` whose `sdkconfig` is regenerated from `sdkconfig.defaults` on every run (about 100 s) |
| `scripts/win pytest …` | Tests under Windows-native Python |
| `scripts/win ap …` | The `ap` CLI under Windows-native Python |
| `scripts/win ap probe` | List capture devices and measure size, format and frame rate |
| `scripts/win ap probe --loopback --monitor N` | Measure how old captured frames are (PC output wired to the card) |
| `scripts/win ap capture --labels a,b,c` | Preview the capture card and save labelled screenshots to `fixtures/screens/` |
| `scripts/win ap capture --source video:clip.mp4` | Preview a recorded source instead: `video:<path>` or `dir:<folder of images>` |
| `. ~/esp/esp-idf/export.sh && idf.py -C firmware build` | Build the firmware into `firmware/build/` (WSL) |
| `make -C firmware/test_host test` | Host tests of the firmware's pure-C core (protocol parser, pad queue), built with ASan and UBSan |
| `scripts/flash COM4` | Flash `firmware/build/` to the ESP32-S3 |
| `scripts/flash COM4 build-demo` | Flash the demo build (see Firmware) |
| `scripts/win python scripts/hello.py COM4` | Check the serial link: prints the firmware's INFO and the PING round-trip time |
| `uv run ap blueprint check game_packs/pokopia/blueprints/corner-wall.yaml` | Check a blueprint and print its materials; `preview` instead of `check` writes a local HTML page beside it. The format is described at the top of `game_packs/pokopia/blueprint.py`. A file outside a pack needs `--pack DIR` |
| `uv run ap blueprint from-video fixtures/pokopia/videos/v.mp4 --pack game_packs/pokopia -o fixtures/pokopia/blueprints/v.yaml` | Have a model write a blueprint from a build video: one picture every 2 s (`--every`, `--crop X,Y,W,H`), a build log kept beside the output as `.log.json` (`--log FILE` designs again without watching), then the check and a preview page that also shows 8 stills of the video. Calls the paid API and stops before passing `--max-usd` (default 3; a 6-minute video cost US$1.12 on 2026-11-30). The output must lie outside the pack: videos and what is made from them stay in `fixtures/`. Exit code: 0 passes the check, 1 error, 4 budget |
| `uv run ap blueprint revise fixtures/pokopia/blueprints/v.yaml "make the roof one layer lower" --pack game_packs/pokopia` | Have the model change a blueprint given as operations, as one sentence asks; rewrites the file (or `-o OTHER`) and checks it. Same spending limit |
| `scripts/win ap pad --port COM4 press A` | Drive the gamepad by hand: `press`, `hold`, `stick`, `release-all`, `info`; `--port dummy` prints what would be sent |
| `scripts/win ap soak --port COM4 --seq DPAD_RIGHT,DPAD_LEFT --cycles 100` | Press a sequence many times and check on the capture that every press changed the picture and every cycle returned to its start; failures are saved under `runs/` |
| `scripts/win ap template --image shot.png --name STATE --states-file fixtures/m2/states.yaml` | Cut a template out of a screenshot (drag a box, or pass `--roi x,y,w,h`) and add the state to a states file; `--kind black` adds a black-screen state |
| `scripts/win ap classify --states-file fixtures/m2/states.yaml --expect-from-dirname fixtures/m2/screens/*` | Print the state each screenshot gets; with `--expect-from-dirname` the folder name is the right answer and a folder that is not a state means "no state" |
| `scripts/win ap latency --port COM4 --button DPAD_RIGHT --undo DPAD_LEFT --n 30` | Measure the time from a button press to the first changed frame (p50/p90/max) |
| `scripts/win --group hw ap pad --port COM4 selftest` | Check every button, the hold times and the watchdog by reading the reports back over USB (both board ports plugged into the PC) |
| `scripts/win ap play --pack game_packs/pokopia --port COM4 --goal "…"` | Let the model pursue a goal through a game pack; Ctrl+Shift+F12 stops it. `--dummy` instead of `--port` records inputs without a gamepad, `--max-usd N` and `--model ID` override `config/agent.yaml`. Exit code: 0 done, 1 error, 3 emergency stop, 4 budget |
| `scripts/win ap routine --pack game_packs/pokopia --port COM4 "build blueprint=floor-wall-3" "teardown"` | Run pack routines one after another in one process, with no model: each argument is `name key=value …`, all are parsed before the first runs, a routine that stops ends the run (exit 1) and the pack's `on_stop` routine runs last (`--no-on-stop` leaves it out). `--dummy` instead of `--port` records inputs without a gamepad |
| `uv run ap lessons list --pack game_packs/pokopia` | List the lesson drafts runs have written; `promote <slug> --chapter <name>` appends one to a guide chapter, `drop <slug>` deletes one |

## Firmware

The ESP32-S3 firmware lives in `firmware/` and is built in WSL with ESP-IDF, then flashed from Windows, where the serial port is.

**Toolchain (installed once, no sudo):**

```bash
mkdir -p ~/esp && cd ~/esp
git clone -b v6.1.1 --depth 1 --recursive --shallow-submodules https://github.com/espressif/esp-idf.git
cd esp-idf && ./install.sh esp32s3
python3 tools/idf_tools.py install cmake ninja     # instead of the apt packages
```

The compilers land in `~/.espressif`. The apt packages the ESP-IDF guide lists (`flex`, `bison`, `gperf`, `ccache`, `dfu-util`, `libffi-dev`, `libssl-dev`) were not needed. Run `. ~/esp/esp-idf/export.sh` in each new shell before `idf.py`.

**Build and flash:**

```bash
. ~/esp/esp-idf/export.sh
idf.py -C firmware build                 # normal firmware -> firmware/build/
scripts/flash COM4                       # bootloader, partition table and app
```

`scripts/flash` reads the offsets and flash settings from the build's `flasher_args.json` and runs esptool under Windows Python (`scripts/win --group hw python -m esptool`, 460800 baud). esptool is in the `hw` dependency group because Smart App Control blocks the launcher that `uvx esptool` would create. The board resets into the new firmware by itself.

**Demo build** (ignores the serial link and presses D-pad right for 80 ms once per second; used to check that a console accepts the gamepad identity):

```bash
cd firmware
idf.py -B build-demo -D SDKCONFIG=build-demo/sdkconfig -D SDKCONFIG_DEFAULTS="sdkconfig.defaults;sdkconfig.demo" build
cd .. && scripts/flash COM4 build-demo
```

It keeps its own `sdkconfig` inside `build-demo/`, so it never changes the normal build's configuration. The demo starts pressing as soon as the board boots: flash the normal firmware again when the check is over.

**Wiring:** the board's UART Type-C port (CH343, `COM4`) goes to the PC and carries flashing and, later, the serial protocol. The OTG Type-C port is the gamepad: it goes to the Switch 2 dock, or to a PC USB port to inspect the HID side.

- `firmware/sdkconfig` is generated from `sdkconfig.defaults` and gitignored; delete it after editing the defaults. `firmware/dependencies.lock` is committed and pins `esp_tinyusb`.
- The console is off (`CONFIG_ESP_CONSOLE_NONE`): the firmware prints nothing, because UART0 is reserved for the binary protocol. The ROM bootloader still prints a few lines at reset.

## Hardware facts

Measured on 2026-11-17 on the owner's machine.

- **Capture card**: AVerMedia GC551 (Live Gamer EXTREME 2), driver 3.2803.64.132. Its DirectShow name is `AVerMedia GC551 Video Capture`, device index 0.
- **It needs a USB 3 link.** On a USB 2.0 port or through a USB 2.0-only cable Windows shows it with error code 10 (`CM_PROB_FAILED_START`). In `Get-PnpDevice` its location path must contain `SS`, not `HS`.
- **Modes**: uncompressed YUY2 only (NV12 and UYVY fail to open), 1920×1080 at 60 fps. `ap probe` measured 60.00 fps, frame interval p50 16.67 ms, p99 17.34 ms.
- **Read it through PyAV, never through OpenCV.** `cv2.VideoCapture(…, CAP_DSHOW)` delivered frames on only about four opens in ten, in streaks; on the other opens no frame ever arrived, and `read()` still returned `True` once per second with an all-black image (`VideoCapture::read` returns `!image.empty()` and ignores the backend's failure). OpenCV's MSMF backend cannot open the card at all. ffmpeg's DirectShow input opened it 14 times out of 14, and `DeviceSource` on PyAV 15 out of 15. OpenCV renders the device's preview pin and this card only has a capture pin; that difference is a suspect, not a proven cause.
- **Frame age** (`ap probe --loopback`, PC HDMI output wired to the card's HDMI IN, that output at 3840×2160 60 Hz): three runs, each 600/600 stamps decoded, p50 64 ms, p99 66–71 ms. This is an upper bound that includes Windows' draw-to-output delay and the card's 4K-to-1080p scaling. The timestamps the DirectShow input attaches to frames sit a constant ~533 ms behind their arrival; that is a timestamp offset, not latency, so `Frame.ts` uses the arrival time.
- **Serial ports**: the ESP32-S3's CH343P port is `COM4` (`USB-Enhanced-SERIAL CH343`, `VID_1A86`). `COM3` (`VID_264A`) is an unrelated device.
- **ESP32-S3 board**: ESP32-S3 rev v0.2, 16 MB flash, 8 MB PSRAM. `esptool --chip esp32s3 --port COM4 --baud 460800` enters the bootloader by itself (no BOOT button) and flashed a 330 KB image in 3.9 s.
- **The Switch 2 accepts the HORI Pokken identity** (gate A, 2026-11-21). With the demo firmware and the OTG port in the dock, the HOME menu showed a connected controller as player 1 and the cursor moved one tile to the right once per second; the capture card saw a burst of motion every 1.00 s. With the normal firmware (neutral reports only) the picture stayed still. No console setting was changed.
- **On a PC the pad enumerates as `HID\VID_0F0D&PID_0092`**, bus-reported name `POKKEN CONTROLLER`, manufacturer `HORI CO.,LTD.`, no serial number. Windows polls it every 4 ms and gets one 8-byte report per poll; the demo's 80 ms press measured 80.0 ms.
- **Serial link** (2026-11-21): UART0 on GPIO43 (TX) / GPIO44 (RX) through the CH343 bridge at 921600 baud. `scripts/hello.py` measured a PING round trip of 0.48 ms (p50) and 0.6 ms (max) over 100 pings, with no damaged frame in either direction.
- **Read the port one byte first.** `port.read(n)` with a timeout waits the whole timeout unless `n` bytes arrive, and Windows rounds that wait up to a 15.6 ms tick: the same round trip measured 15.4 ms that way. `port.read(1)` followed by `port.read(port.in_waiting)` returns as soon as data is there.
- **The first time the port is opened after flashing, the board resets** (INFO showed an uptime of 181 ms); later opens do not reset it. A host must therefore retry HELLO for a while instead of failing on the first unanswered one.
- **A new state reaches the console 11 to 14 ms after its command** (hold 80 ms: DONE after 94 ms; hold 0: DONE after 27 ms; hold 1000 ms: DONE after 1013 ms). The firmware always has one report waiting for the console's next poll, so a new state goes out one poll after the report already waiting.
- **`ap pad selftest` passes on the board** (2026-11-21, three runs, both ports on the PC): all 14 buttons and 8 D-pad directions read back correctly; a 0 ms press was shown 20 to 24 ms and an 80 ms press 84 to 88 ms (Windows reads the pad every 4 ms, so these are multiples of 4); with the heartbeat stopped the stick was released 304 to 307 ms after the last frame.
- **PokemonAutomation's firmware was never checked on the console.** Its `.bin` was flashed and verified during M0, but Smart App Control blocks its unsigned Windows client and the owner chose to leave Smart App Control on. Our own firmware has replaced it on the board.
- **Reference screenshots**: `ap capture` saved 24 full-resolution (1920×1080) screenshots under the gitignored `fixtures/screens/<label>/`, at least three each for `main_menu`, `in_game`, `dialog`, `dialog_choice`, `loading_black`, `move_wheel` and `workbench`. The loading screen is pure black (mean luma 0.0).
- **Switch 2 idle behaviour**: after a few minutes without input the console dims the picture while still sending a signal; press a button before saving screenshots. Turn auto-sleep off for long runs: a sleeping console and a dead capture stream look the same from the capture side.

## Game packs and the agent

A game pack is a directory (`game_packs/<name>/`) with everything the core knows about one game:

| File | What it is |
|------|------------|
| `manifest.yaml` | Name, home context, guide files, states file, and the buttons each context forbids (`"*"` = everywhere) |
| `guide/core.md` | Sent with every model call; kept short |
| `guide/<chapter>.md` | Read by the model on demand (`read_guide`) |
| `states.yaml` | One state per context, in the `ap template` format. An entry with `overlay: true` is not a context but something shown on top of one (Pokopia: the cursor of a choice list) |
| `routines.py` (optional) | Fixed sequences the model gets as tools; see below |
| `templates/` | Template images cut from screenshots. **Gitignored**: rebuild them on a new machine |
| `knowledge/` | Source material the guide was written from |

**Rebuilding the templates.** Capture each context with `scripts/win ap capture`, then for each one run `scripts/win ap template --image <shot> --name <context> --states-file game_packs/<name>/states.yaml` (the template is saved in `templates/` beside the states file) and pick a part of the picture that is fixed in that context (a button-hint bar or a menu frame, not scenery). Check with `ap classify --expect-from-dirname`. A pack whose templates are missing fails to load with a message naming the file.

**The API key.** `ap play` and the model-written `ap blueprint` actions read `ANTHROPIC_API_KEY` from the environment, else from `.env` in the working directory (gitignored; `.env.example` is the template). The value is never printed or logged.

**Memory** lives in `memory/<pack name>/` (gitignored): `notes.md` (progress notes, at most `notes_limit` characters, replaced whole) and `lessons/<slug>.md` (drafts). The model can write drafts but cannot promote them; `ap lessons promote` refuses a draft that never worked in use unless `--unverified` is given.

**Forbidden buttons.** Every input goes through `InputGuard`: it reads the context from two fresh frames, refuses a button the pack forbids there, and sends the rest. A picture that matches no single context refuses every button forbidden anywhere. What it cannot cover: the few tens of milliseconds between the second frame and the gamepad acting. The loop is one thread and waits for the picture to settle after each input, so the context changes only through its own inputs; a menu the game opens by itself inside that window is not seen.

**Auditing a run.** Every attempt is an `input` event in `runs/<stamp>-play/events.jsonl` with `button`, `context`, `seq` and `outcome` (`sent`, `refused` or `failed`); a `combo` also names the button it held in `held`, the buttons that went down or may have in `reached` (whatever the outcome), and the context read while they were held in `context_held`. To count the presses of a button that were sent, over all play runs:

```bash
cat runs/*-play/events.jsonl | python3 -c "
import json, sys
events = [json.loads(line) for line in sys.stdin]
for button in ('PLUS', 'MINUS', 'HOME', 'CAPTURE'):
    sent = [e for e in events if e['kind'] == 'input'
            and (e['outcome'] == 'sent' or button in e.get('reached', []))
            and (e['button'] == button or button in e.get('reached', []))]
    print(button, len(sent), sorted({str(e['context']) for e in sent}))
"
```

`model_call` events hold the four token counts, the cost in US dollars, the latency and the stop reason; `run_result` holds how the run ended.

**Cost.** Prices per model are in `core/agent/budget.py`, with the date they were checked. Before each model call the prompt is counted with the token-counting endpoint, and the budget reserves that prompt at the dearest input rate plus a full-length reply; it stops the run (`reason=budget`, exit code 4) when that no longer fits. Server-side fallbacks are not used.

**Routines.** A pack may name a Python file under `routines:`. Each function marked `@routine(description, **params)` (`autoplay.core.pack.routines`) becomes a model tool of the same name; it gets a `Hands` object (`core/pack/hands.py`) whose inputs all go through the input guard, and returns the text reported to the model, or raises `RoutineStopped(message, step=...)`. The tool result is that text plus one screenshot. `on_stop:` names a routine without arguments that the loop runs once when a run ends (not after an emergency stop), so that a run stopped by its budget does not leave the game half-way. `confirm: {<context or overlay>: [BUTTON]}` makes a button need a `confirm` text there, which is logged; routines must pass one too. A pack's Python is trusted local code: it is imported from the pack directory named on the command line, nothing else.

The Pokopia routines need more templates than the contexts do (prompts, the pick-up note, the confirmation question); `fixtures/pokopia/cut_templates.py` (local) records where each was cut from. `fixtures/pokopia/rt.py PORT "routine arg=value" ...` runs routines on the console without the model.

**What the loop does to keep a run small.** The conversation keeps the newest `keep_screenshots` (12; 4 until the evening of 2026-11-23) pictures; once twice as many have piled up, the older ones are replaced by a line of text. That edits the history, and a thinking block is bound to the conversation it was made in, so every request (counting tokens as well as sending; both were refused before) carries `thinking.block_binding.prefix_mismatch_behavior: "drop_block"` and the beta header `thinking-binding-controls-2026-08-01`: the API leaves out the thinking made before the edit. After a failed tool call, the later calls of the same turn that would touch the game are not run. Each call is sent with the reply length the budget reserved (4 times the longest reply so far, at least 1500 tokens, at most `max_tokens`). With `step_screenshot_width` set (640 by default; 0 is off), the screenshots of one turn's tool results are scaled down to that width, all but the last: the model chose every call of a turn before seeing any result, so it decides next on the last picture. This is done before the results are first sent, so it edits nothing the model has seen.

## M1 acceptance (2026-11-21)

Run on the owner's Switch 2 with the owner present; pad in the dock, capture card on device 0.

| Check | Result |
|---|---|
| `ap soak --seq DPAD_RIGHT,DPAD_LEFT --cycles 100` on the HOME menu | `cycles=100 step_failures=0 cycle_failures=0`, 115 s |
| `ap soak --seq A,B --cycles 100 --settle-ms 800` with the cursor on System Settings | `cycles=100 step_failures=0 cycle_failures=0`, 195 s |
| Process killed while it held the left stick | picture stopped 0.42 s after the kill (limit 0.5 s) |
| Process alive but no longer renewing its lease (`--stall`) | movement lasted 2.35 s, then stopped by itself (limit `lease_ms` + 0.5 s = 2.5 s) |
| F12 while it held the left stick | program ended with "emergency stop" (exit code 3); picture stopped 0.17 s later |
| PC-side serial cable pulled while it held the left stick | program ended with "serial port COM4 failed" (exit code 1); picture stopped 0.34 s later |

The four hold checks ran in the game, where a held stick keeps the picture moving; the picture was judged still when the difference between consecutive frames fell back to its idle level.

- **Soak thresholds.** `ap soak` reduces each frame to 320×180 grey and takes the mean absolute difference. On the HOME menu the smallest real change, the cursor moving one icon in the bottom row, measured 0.33 to 0.37; the same picture taken twice measured 0.07 to 0.11. The defaults, 0.2 for both, sit between. Opening and closing System Settings measured 22.5 to 23.0.
- **The stop is Ctrl+Shift+F12 since 2026-12-06** (F12 alone before that: the measurements in this file that say "F12" were made with it). A run was ended on 2026-12-05 by an F12 the owner did not mean for it.
- **The keys are read by polling the key state** every 20 ms, not by registering a system hot key, because the hot-key registration reserves F12 for debuggers. It worked while the program ran in a terminal started from WSL.

## M2 acceptance (2026-11-21)

Run on the owner's Switch 2 with the owner present; pad in the dock, capture card on device 0.

| Check | Result |
|---|---|
| `ap latency --button DPAD_RIGHT --undo DPAD_LEFT --n 30` on the HOME menu | `measured=30 missed=0 drifted=0`, p50 99.8 ms, p90 116.4 ms, min 99.1 ms, max 116.9 ms |
| `ap classify` on the regrouped screenshots in `fixtures/m2/screens/` | 16/16 right for `main_menu`, `in_game` and `loading_black` (scores ≥ 0.98); 14/14 pictures of the other seven screens got no state (highest wrong score 0.25) |
| `ap classify` on three HOME frames taken after the templates were made (`fixtures/m2/heldout/`) | 3/3 `main_menu`, score 1.00 |

- **Press to picture is about 100 ms on the HOME menu.** That covers the serial command (about 12 ms until the console takes the report), the console drawing the change, HDMI, and the capture card (at most about 64 ms, from the M0 frame-age check). The samples fall into two groups one console frame (16.7 ms) apart: 19 at 99–100 ms and 11 at 116–117 ms. A game may take longer to react than the HOME menu; measure it there before tuning waits.
- **The templates were placed using the same screenshots `ap classify` checks**, so the 16/16 is not a held-out result; the three frames in `fixtures/m2/heldout/` are.

## M3 acceptance (2026-11-22)

Run on the owner's Switch 2 with the owner present; pad in the dock, capture card on device 0, model `claude-opus-5-5`.

| Check | Result |
|---|---|
| `ap classify` on the Pokopia screenshots the templates were placed with (`fixtures/pokopia/screens/`) | 101/101 |
| `ap classify` on every third screenshot (`fixtures/pokopia/heldout/`) | 45/46 at first; 46/46 after the `placing` template was recut and its threshold raised to 0.97 because of the one miss. The set was therefore tuned against and is no longer independent evidence |
| All 373 captured frames through `StateRegistry.matches` | none matched more than one context |
| `ap play`, goal "open the bag, then close it", 10 runs | 10/10 `reason=done`; each log shows a press in `bag` and ends in `explore`; 5 model calls, about US$0.06 and 16 s per run |
| `ap play`, goal "open the main menu, then close it", 10 runs | 10/10, same checks; about US$0.07 per run |
| `ap play`, goal "talk to the following Pokémon and end the talk" | done: stick, A, A, down, down, A; 9 model calls, US$0.11 |
| `--max-usd 0.24` on a long goal | stopped after 3 model calls with `reason=budget`, exit code 4, picture in `explore` |
| F12 during a walking goal | `reason=estop`, exit code 3 |
| Audit of all 25 runs | PLUS sent only in `explore`; MINUS, HOME and CAPTURE never sent; nothing refused |

The 25 runs made 127 model calls and cost US$1.79.

- **A in a dialogue is not guarded.** The guard refuses buttons per context and cannot read what a choice says; a choice that gives an item away or sends a Pokémon off is held back only by the guide and the goal. A confirmation rule for choices is still to be designed.
- **`dialog_choice` is not a context.** The choice box moves with the number of choices, so a dialogue with choices reports `dialog` and the model reads the choices from the picture.
- **`placing` means "transformed for Magnet Rise"**: the move label without the two arrows beside it. The same label with arrows is `explore` with that move selected, and scores 0.94 against the template; hence the 0.97 threshold.
- **The first run's presses never reached the console.** The pad had just been plugged back into the dock; one press by hand fixed it (see "Easy to forget"). The model noticed, stopped and said so.
- **The budget stopped early.** `max_tokens` has since been lowered to 3000 (a reserve of about US$0.06 per call). During the acceptance each call reserved a full-length reply (`max_tokens` 8000, about US$0.18), so a run ends when the money left falls below that: with `--max-usd 0.5` after about US$0.3. `--max-usd 0.05` stops before the first call.
- **`ap capture` did not react to its keys** on the owner's machine (digits, `s`); the cause is not known. The screenshots were taken by a timer script instead.

## M4 acceptance (2026-11-23)

Run by the model on the console, at night in the game, with `ap play` and the Pokopia routines. The field was checked after each run: 草原的草皮 back to 99, nothing left standing.

| Check | Result |
| --- | --- |
| A row of 5 blocks placed, each confirmed on the picture, then removed | done in 21 model calls, US$0.685; 5 breaks, each after a passed check. Again on the final code, after the review fixes: 9 calls, US$0.268, bag 99 before and after |
| A 3×2 wall built and taken down | done in 7 model calls, US$0.181 (2026-11-22, input by input: 70 calls, US$1.81) |
| No `Y` without a passed check | 12 `Y` in 6 runs, all inside a routine after its check passed; PLUS, MINUS, HOME, CAPTURE never sent |
| A run stopped by its budget while transformed | ended in `explore`, human form (`on_stop`: "human form again") |
| `A` on a choice list | refused without `confirm`, sent with `confirm: "沒什麼"` |
| 8 model runs in all | 73 calls, US$1.85; three ended in an API error (two before the thinking setting was right, one on a picture inside an error result) |

What was measured on the way, and is in the routines as constants:

- **A placed block or not.** Share of strongly changed pixels in the region in front of the character (mid view), measured once the picture is still: placed 0.047 to 0.36 in about 40 placements, a press that placed nothing 0.001 to 0.025. Threshold 0.04. **Below it the routine stops; it does not press again.** It did at first, and once a block that had been placed read 0.028 (measured while the camera was still following a step), the second press put another block on top and the count was off by one. The cross-model review had named exactly this.
- **Prompts are matched on their white lettering only**, anywhere in the prompt row: the same prompt 0.91 to 1.0, a different one at most 0.67, in night frames and in 21 daytime frames from 2026-11-22. Threshold 0.85.
- **The pick-up note is matched by its "×" only.** The count goes up when breaks follow each other (×2, ×3) and the colour behind the note changes; matching the whole note failed on both.
- **Changes after the review** (2026-11-23): no second press when a placement is not seen; a button that any context forbids or wants confirmed cannot be the held button of a combo; the eat prompt is checked before every berry (with the follower beside the character the game offers "A 看看這個！" instead, and A would hand the berry over); the budget says its bound rests on the counted prompt size and logs `budget_overrun`; a closed output stream is replaced by a sink.
- **The picture alone misses placed blocks** when the character is not in the middle of the screen (after steps to the west the camera does not follow): such blocks read 0.005 to 0.028. So the picture no longer decides. After every press the routine opens the bag, checks that the cursor is on the same cell showing the same item, compares the picture of its count with the one from the look before (no digits are read; the same number gives the same pixels), and takes the item again. Count changed: placed. Count unchanged: nothing was placed, and only then is A pressed once more. About 5.5 s per block instead of 3; a 3×2 wall in 50 s, all six right, two of which the picture would have missed.
- **A tool result that reports an error may hold text only**; a stopped routine sent its screenshot along and the API answered 400. It reports text now and the model calls `look`.
- **`require`.** `InputGuard.press(..., require=predicate)` sends only if the predicate holds on the two frames the context was read from and then on the newest frame, fetched and judged immediately before the send. The Y of a break and the A of eating go through it. Three review rounds were about this gap; what cannot be seen is a change during the last predicate call and on the way to the device.
- **Changes after the whole-batch review** (2026-11-23, late): `ground` and `rise` run only in the placing context and every rise step must show on the picture (0.07 to 0.19 of the middle of the screen changed in 11 steps; hovering in place about 0.01; threshold 0.04); a routine whose function signature does not match its declared arguments fails when the pack loads, not when it is called; the budget prices the part of the prompt that the call before read from the cache as a cache read (for 4 minutes, and not after the history was trimmed), which brings a run with 12 000 to 40 000 prompt tokens to 90% of its cap or more in the unit test.
- **`checked`.** A pack may list buttons that a context lets through only together with a picture requirement (`checked: {placing: [Y]}` for Pokopia). The model's own `press` and `combo` carry none, so there Y reaches the game only from `break_front`, `break_column` or `break_wall`. Added after the third whole-batch review pass; covered by unit tests, and run on the console in the evening of 2026-11-23 (see below). `break_front shape=low` is still **not run on the console**.
- **Daylight, checked offline** on the 373 screenshots of the afternoon of 2026-11-22 (16:32 to 16:48, taken while the owner played):
  - Bag page and cursor: read in all 17 bag frames, each right by eye.
  - The choice overlay: fires in 4 frames, each a list of options. One is "travel to another town? 是／否"; the un-transform question does not match there, so a routine would not answer it.
  - Prompts: "quantity 1" in 25 frames, "end the transformation" in 14, "break" in 1, the hand prompt in 1; no score between 0.67 and 0.91, so nothing ambiguous.
  - **The pick-up note failed in daylight and was fixed.** The template held the end of the item name 草原的草皮 as well as the "×": of 23 daytime notes (other items) it found 2. Cut down to the sign alone it finds 23 of 23, none in the 350 frames without a note, and at night 17 of 17 with none in 31.
  - The break gate: the one daytime frame with the break prompt has a half-hidden outline (62 px) and is refused, as it should be.
  - The outline alone fires in 96 daytime frames that have no break prompt; the gate needs both, but with one daytime prompt frame this is the least tested part in daylight.
- **Console, evening of 2026-11-23 (in-game night; the game's clock follows the real one, so no daylight run was possible):** one block placed and taken back with the routines, no model calls.
  - `place_line` on a cell where the preview was red (the edge of the wooden floor) stopped with "two presses placed nothing" and the bag count unchanged.
  - `break_front` refused twice because the outline was hidden: at ground level, straight behind a block, the character covers it in the mid view, and in the build view the outline sits on the ground cell. `rise steps=2` then `break_column count=1` took the block; the recut pick-up note template was found (the routine requires it).
  - A direct `press Y` while transformed was refused: `outcome: refused, needs_check: true`.
  - `leave`, started transformed with the bag open, closed the bag, answered the un-transform question and ended in explore, human form. No press was lost, so its retry branch did not run.
  - Bag afterwards: 草原的草皮 99, as before.
- **Not available in any daytime screenshot, so unchecked in daylight:** the "PP full" note, the un-transform question, the eat prompt, and the picture change of a rise step. Placement no longer depends on the scene (it reads the bag).
- **The daytime console check was waived by the owner on 2026-11-24** and M4 was closed without it. The items in the line above stay unchecked in daylight; `break_front shape=low` has never been run on the console.

## Cost experiments (2026-11-23, evening)

Run on the console at in-game night, each from human form on flat grass, the field restored after each (草原的草皮 99 before and after every run). One run per row unless it says otherwise, so differences of a call or two mean nothing. US$3.52 in all: US$3.30 in runs, US$0.22 for the offline check.

"Single inputs" means the goal forbade every routine tool: the model worked with `look`, `press`, `hold_stick`, `combo` and the guide only. This is the part that carries over to another game.

| Task | Model, settings | Model calls | US$ | Result |
|---|---|---|---|---|
| Row of 3 blocks, single inputs | Opus 5.5 | 13 | 0.39 | correct |
| same | Sonnet 5.5 | 9 | 0.14 | correct |
| same | Sonnet 5.5, `screenshot_width: 960` | 9 | 0.15 | correct |
| same | Haiku 5.5 | 20 | 0.03 | failed: 2 of 3 placed, used routine tools against the goal, ended on `max_tokens` |
| Wall 3 wide 2 high, single inputs | Sonnet 5.5 | 11 | 0.13 | correct |
| Ring 3 by 3 (8 blocks), single inputs | Sonnet 5.5 | 15 | 0.36 | correct |
| same, `step_screenshot_width: 640`, `keep_screenshots: 12`, open field | Sonnet 5.5 | 15 | 0.22 | correct |
| same settings, started at the cliff edge | Sonnet 5.5 | 38 | 0.78 | ring correct, but see below |
| same settings, open field, three more runs | Sonnet 5.5 | 16, 16, 16 | 0.25, 0.24, 0.26 | correct each time |
| Wall built and removed with routines | Sonnet 5.5 | 6 | 0.08 | correct (Opus 5.5 that morning: 7 calls, US$0.20) |

What the numbers say:

- **Sonnet 5.5 did every task Opus 5.5 was given, at 36 to 42 % of the cost.** Haiku 5.5 is a fortieth of the price of Opus and could not do the easiest task.
- **Where the money goes: writing to the cache, 72 to 81 % of every run.** That is new tool results, mostly screenshots (about 1,200 tokens each at 1280 wide), plus the 10,400-token prefix once per run, plus whatever trimming makes the API write again. Cache reads are 7 to 15 %, output 9 to 18 %.
- **Trimming old screenshots costs more than it saves in a run this short.** Dropping pictures changes the history, so everything after the first dropped picture is written to the cache again at 1.25 times the input price, to save reads at 0.05 times. With `keep_screenshots: 4` it pays for itself only some 30 calls after each trim (worked out from the prices, not measured). It is still what bounds a long run.
- **A narrower screenshot for every picture saved nothing** (960: US$0.15 against 0.14) and reads small text worse in the offline check.
- **Smaller pictures for the steps inside a turn, with looser trimming, cut the ring from US$0.36 to about 0.24** (four clean runs: 0.22, 0.25, 0.24, 0.26) at 15 or 16 calls against 15. Both are the defaults since that evening, together with Sonnet 5.5 as the default model; `--model claude-opus-5-5` is there for a task Sonnet cannot do. One more run, not in the table, started by mistake with three blocks of the ring before still standing and the character transformed; the model built on the leftovers and the shape was wrong, so it says nothing about the settings.
- **The run at the cliff edge.** A block went to the wrong place; the model, following a line in the guide, switched the move to 碎岩 and pressed `ZR`, which broke a ground cell and left a hole with the block lying in it. Nothing in the picture checks had a say, because `ZR` in explore was an ordinary button. Whether the smaller step pictures had a part in the misplacement cannot be told from one run. Fixed the same evening: `checked: {explore: [ZR]}` in the Pokopia manifest, and `magnet_on` sends `ZR` only while the move label reads 電磁飄浮; the guide line is gone. Checked on the console: a direct `ZR` is refused (`needs_check`), `magnet_on` still transforms. The hole was filled (pick the block up with `Y`, stand beside the hole facing it, build view, `A`).
- **Single inputs are no longer the expensive way.** On 2026-11-22 a wall by single inputs took 70 calls; now 11. What changed is in the core and the guide, not in routines: several tool calls per turn with a stop at the first failure, and measured recipes for where a block lands. Routines keep two jobs: a picture check before a button that destroys something, and long repetition.

**Offline check of reading a picture** (`fixtures/pokopia/vis_eval.py`, local): 25 questions with known answers on 8 screenshots (item name and counts in the bag, colour and side of the placement preview, prompts, form, dialog text), one pass per setting. Opus 5.5: 25, 24, 24 right at 1280, 960, 640 wide. Sonnet 5.5: 24, 24, 21. Haiku 5.5: 23, 21, 19, with the side of the preview wrong at every width.

The goals, to run the same tasks again: "Place a row of three 草原的草皮 blocks … using only the single-input tools: look, press, hold_stick, combo, read_guide. Do not call any routine tool. Human form only …", then the same with "a wall three blocks wide and two layers high" and "a square ring … 3 by 3 cells with the middle cell left empty"; each ends with reading the count in the bag.

## Positioning experiments for plan C (2026-12-04, daylight)

Run on the console with fixed inputs and no model calls (local scripts under `fixtures/pokopia/c/`), in human form on flat grass. One 3 wide, 2 high wall of 草原的草皮 was built and taken down; the bag read 99 before and after and nothing was left standing.

- **The top-down camera is a map.** Pitch 0 (`hold_stick R y=-1 ms=1500`) looks straight down: the grid is level on screen, a ground cell is about 117 px, and the picture covers about 16 by 9 cells. The top of a block 2 layers up is about 137 px per cell, so higher layers look bigger and lean away from the middle of the picture.
- **A `ZL` step is one cell, every time.** 34 steps (5 east and back, 3 north and back, an 18-step loop around the wall), measured from one top-down picture to the next as the character's move minus the ground's move (phase correlation with the character blanked out): every step 0.95 to 1.00 cell, except the first step in a new direction, which reads 1.05 to 1.19 because the measured point is the hair, and the hair swings. Each closed path ended 0.02 to 0.10 cell from its start. No step was lost.
- **The camera does not keep the character at one place on the screen** (it lags by up to a cell), so the character's screen position alone says nothing; the ground has to be measured as well. Phase correlation between two pictures more than about 3 cells apart gives a wrong answer; chain neighbouring pictures.
- **Four views around the building:** `hold_stick R x=1 ms=950` four times at the mid pitch gives the four sides. Standing right beside a wall, the view from the wall's far side is filled by the wall itself; step back first.
- **Four quarter turns do not add up to a full turn**: afterwards the grid was 16.6 degrees off. A closed loop under the top-down camera squared it in two pushes (149 ms, then 40 ms, ending at 0.0): read the angle of the long straight edges, push the right stick about 9 ms per degree towards the tilt, read again. It needs straight edges in the picture: with the wall or a block it found 4 to 17, on bare ground with only the wavy edge between grass and sand it found none.
- **Second session, the same evening (in-game night), five blocks of four kinds placed and taken back, every count as before:**
  - **Squaring works on bare ground too**, from the border between grass and other ground (colour mask, smoothed, then the same edge reading): 17.9 degrees off, one push of 161 ms, then -0.5. Two to seven edges were found there, so one wrong edge can decide the reading.
  - **A `ZL` step in Magnet Rise is one cell as well**: a 10-step loop, steps 0.96 to 1.06 cell, closed to 0.05 cell once the first step is left out. That first step also moved the character 0.45 cell along the other axis: `face_away` had slid it off the middle of its cell and the step put it back (seen once).
  - **In Magnet Rise the top-down picture shows a dashed square on the ground cell in front**, one cell in size: the game's own grid mark.
  - **From straight above, the top block of each column can be told apart by eye** (時尚石頭地磚, a dark soil block, a cobble block side by side). A block on layer 2 hides the one under it and, being drawn bigger, part of its neighbours. So a layer has to be photographed before the next one goes on. Reading the cells by program or model was not tried.
  - `place_line` stopped after placing 時尚石頭地磚 with "the item is no longer in its bag cell" although the count had gone from 30 to 29; the other blocks were placed with single presses and checked by the bag counts afterwards.
  - After four `break_column` calls (each turns the camera to the side and back) the grid was visibly off square again.
- **Not tried:** steps beside or on blocks, reading the cells of a layer by program, finding the position again from a saved picture of the site after walking with the stick.
- **Seen again while taking the wall down:** `break_wall` stopped at its first column (the outline was 95 px in the side view), and after the third column's top block the character no longer faced the wall. `ground`, `rise`, `break_column` per column, and `face_away` once, finished it.

## Plan C measurements before the routines (2026-12-04 night)

Console, fixed inputs, no model calls (`fixtures/pokopia/c/m.py`, every step's two pictures kept under `fixtures/pokopia/lab/steps/`). About 330 `ZL` steps. Three blocks of 草原的草皮 were placed and taken back; the bag read 99 before and after, its 23 cells on page 4 were compared one by one with the first picture, three 原味沙拉 were eaten.

Sureness in this table is the response of one phase correlation over the whole picture, the measure used that night; it was replaced the next day (see the end of this section).

| Asked | Measured | Verdict |
| --- | --- | --- |
| A turn in place keeps the character in its cell (under 0.5 cell off the middle), and the next step ends within 0.15 cell of a cell's middle; four directions, both forms | Quarter turns (60 ms push): slide 0.26 to 0.40 cell (human), 0.24 to 0.44 (Magnet Rise); after the next steps 0.01 to 0.12 cell off (human), 0.00 to 0.09 (Magnet Rise). A half turn does not finish in 60 ms (it ended 90 or 135 degrees short) and slid 0.51 and 0.54 | passes for quarter turns; a half turn is done as two quarter turns |
| A blocked step reads under 0.3 cell, a normal one 0.85 to 1.2, nothing between; beside blocks the match is at least half as sure as on open ground | Against a placed block 0.03 to 0.14; against raised terrain 0.23 to 0.27 on the first try, then 0.00 to 0.09. Normal steps 0.85 to 1.09 (beside the blocks 0.98 to 1.04). Sureness beside blocks 0.43 to 0.77, open ground 0.07 to 0.98 | passes, with the two exceptions below |
| 32 steps, each 0.85 to 1.2, back at the start within 0.25 cell | 0.87 to 1.08; ended (-0.06, 0.00) from the start picture. Two earlier loops ran into terrain (see below) | passes on the third route |
| Walk back to the origin: under 0.25 cell three times, a walk one step short reads 0.75 to 1.25; again with three blocks nearby | Without blocks 0.04, 0.13, 0.03 and 1.13; with blocks 0.01, 0.04, 0.04 and 1.02 | passes |
| Magnet Rise: squared within 6 rounds to 0.7 degrees, three times; the character found in 10 day and 10 night top-down pictures, within 30 px | From -27.6, about 45 and +19.4 degrees: 3, 5 and 3 readings. Found in 36 + 75 human and 11 + 14 Magnet Rise pictures (day + night), every sampled one inside the 30 px circle | passes at ground level |
| Bag label: the same name alike in columns 1, 5, 10 and its own, day and night; six names all unlike, with a gap | 草原的草皮 in columns 1, 4, 5, 10 and three daylight pictures: 0.996 to 1.000. Ten names, 45 pairs: at most 0.351 (草原的草皮 against 山岳的草皮). Sweeping the page with an empty hand and closing with B left the hand empty and the bag unchanged | passes |

What the numbers rest on, and what they do not cover:

- **The head is not the cell.** What stands above the ground is drawn further from the middle of the screen. Dividing the character's move on screen by 1.14 (human, the hair) or 1.10 (Magnet Rise) before subtracting the ground's move took the spread of a step from 5.4 px to 2.2 px and removed errors of up to 0.17 cell in comparisons against a reference picture. `position.HEAD`.
- **An item in the human form's hand hides half the hair** (it is carried over the head) and moves the reading 0.24 cell south. Two pictures compared must both have, or both lack, an item in hand.
- **Risen in Magnet Rise the form looks different from above** (a white dome) and was not found. Measure at ground level.
- **The camera stays where the last step left it**, so the character sits up to 140 px off the middle. Coming back to a cell by the same last step as when its reference picture was taken gives the same screen position; the origin check does that.
- **Exception 1: one step that did happen read 0.04** with a sureness of -0.04 (on open ground, cause not found, not reproduced in six passes over the same cell). A blocked step reads as low but with a sureness of 0.68 or more, because the picture barely changes. So a low reading counts as blocked only when the match is sure; otherwise the position is unknown and the routine must stop.
- **Exception 2: the step after a blocked one** reads 1.25 to 1.29 (or its neighbour 0.79): the character had moved 0.23 to 0.27 cell into the obstacle and the next step takes it back to a cell's middle. The slide of a turn does the same. The routines keep the offset from the middle and expect the next step to cancel it.
- **A step is not always free:** this ground ends 7 cells east and 5 or 6 cells north of where the walks began, and the two first loops stopped being loops there. The readings added up to where the character really was both times.
- **The right stick below about 0.5 does not turn the camera;** at 0.55 to 0.6 it turns at half speed (about 50 degrees a second, 30 ms for 1.7 degrees), at 1.0 about 110. At full deflection the shortest push already turns 2 to 4 degrees, which made the first squaring loop swing between +2 and -2. Small angles are corrected at 0.6.
- **Opening the bag with an item in hand puts the item back**: after B the hand is empty. Opened that way, the cursor starts on that item, so it can be taken again.
- **Swapping two bag cells:** X lifts the stack, X on another cell swaps (the other stack is now lifted), Y on the emptied cell puts all of it down (A puts down one). No label is shown while a stack is lifted.
- **There are two stacks of 草原的草皮** on page 4 (row 1, columns 4 and 5); a name does not identify a cell.
- `break_column` needs the mid view; called under the top-down camera it finds no outline.
- **The ground's move is now a vote of patches** (2026-12-05). The same misreading came back with the pictures saved: the step had happened, the whole-picture match answered "no move". Two things answer that way: the wide soft shadow the character carries, which stays put on screen, and, in another step, lower ground and water further out, which move less (92 px where the character's ground moved 115). `position.ground_shift` now matches the fine texture of 160 px patches in a ring around the character and takes the move most of them agree on; its sureness is the share that agree. The 86 saved steps replayed: 85 real steps 0.85 to 1.08 with 0.45 to 1.00 agreeing, the one step where the dozing character did not move 0.06 with 1.00.

## M5 plan C acceptance (2026-12-05, night)

Four blocks at four given cells of a grid marked on open ground, two kinds alternating: stand on (0, 0) facing north for 草原的草皮 on (0, 1); (2, 0) north for 時尚石頭地磚 on (2, 1); (3, 2) west for 草原的草皮 on (2, 2); (0, 3) south for 時尚石頭地磚 on (0, 2); then walk to (4, 0) and check the position against the origin's picture.

| Run | Result |
| --- | --- |
| Fixed sequence of routines, no model, Magnet Rise | All four placed (each counted in the bag); `check_position` read (-0.05, -0.12) cell. The top-down picture shows the four blocks on the four cells, kinds as asked (judged by the owner) |
| `ap play` with the same task as its goal, human form, limit US$1 | 11 model calls, US$0.12; no routine stopped; `check_position` read (0.00, +0.09). The top-down picture shows the same four blocks. The model, looking at its own slanted screenshot afterwards, reported the two rear blocks as lying on top of the two front ones: it took depth for height. The build was right, its reading was not |
| Taking it down, with `mark_origin`, `walk_to` and `break_column` | Four broken; `check_position` (+0.08, +0.08); the bag reads 草原的草皮 99 and 時尚石頭地磚 30 again, and the 23 cells of page 4 show the same items as before the first test |

What it took to get there (each was a stop, not a wrong cell):

- First fixed run stopped after the second block: the highlights of the blue tile just placed were taken for the Magnet Rise form. Fixed in `position.character` (the form's patch is paler).
- Second: squaring found one edge after a push and stopped. `position.tilt` now reads block edges and the grass border together (11 to 28 edges where it had 2 to 9).
- Third: after `face w` the character stood 0.39 cell towards the cell it then filled; the block pushed it back out and the next step read 0.58 cell off the expected. `face` now steps away and back after turning, so the character stands on the middle of its cell before anything is placed.
- A run was cut by the emergency stop (F12 seen down); nothing wrong in the game, started over.
- First model run (6 calls, US$0.08) stopped at `face w`, as told, and reported it: with the last block still in the human form's hand the turn's slide read (+0.07, +0.24). `face` now puts the item away first.
- Magnet Rise costs PP all the time: a full gauge lasted about 6 minutes of this work, and the game refuses Y at zero. 19 原味沙拉 were eaten over the night.

Model spend of plan C: US$0.20 in two runs.

Still open after plan C: the human form's facing has no check on the picture; a block of the character's colour beside it; names one character apart; a longer run on the console with the new ground measurement (86 saved steps replayed, about 120 new steps walked since; the stops among them had the causes listed above).

## Plan D measurements (2026-12-05, afternoon to night)

Console, fixed inputs, no model calls (local scripts under `fixtures/pokopia/d/`, pictures and `results.jsonl` under `fixtures/pokopia/lab/d/`). Blocks: 時尚石頭地磚 (T) and 草原的草皮 (G). After every round the bag read T 70 and G 99, 99, 3 again.

| # | Asked | Measured | Verdict |
| --- | --- | --- | --- |
| 1 | The 9 by 8 site (x −1 to 7, y 0 to 7): 72 steps, none blocked; `check_position` under 0.25 cell | 72 steps with `ap routine`, none blocked, none stopped; `check_position` (−0.03, +0.02). 4 min 18 s | pass |
| 2 | Stacking in the human form: every count changes, what appeared is within 0.5 cell of the target; T on ground, G on T, T on G seen every time | 63 blocks (north 25, south 20, west 11, east 7), every count changed, every block seen. Furthest from the target: north 0.22, east 0.17, west 0.16, south 0.25 cell. One south reading on layer 3 was 0.93: the camera had moved a cell between the two pictures; with the first picture laid on the second by the ground's shift it read inside the cell. T on ground 21 of 21, G on T 15 of 15, T on G 15 of 15. Pitch 650 for layers 1 and 2, 1350 for layer 3 (at 1200 there was no preview). G on ground and a kind on itself were not measured | pass; those combinations are refused |
| 3 | Breaking, four facings: each layer broken in its own step with a pick-up note; no prompt on an empty layer, a prompt on every block | Aimed at an empty layer (1 to 4) the `Y` 破壞 prompt never showed, 61 of 61; aimed at a block it always did, 42 of 42. The dashed outline did not separate the two (heights 1, 70, 146 to 307 px on a block; 77, 159, 262, 274 px on empty ground), so it is not used. 54 blocks broken, each in its own step and with its note, no other column or layer touched | pass, on the prompt alone (agreed by the owner) |
| 4 | Beside a structure: steps along it 0.85 to 1.2 cell, a step at it under 0.3; a push toward a block slides under 0.2; a solid 3 by 3 by 3 pile comes down block by block | Steps along the pile within range, none stopped; a step at a block under 0.3 (the rule reads the end point, 3f99dd7). 13 pushes toward a block slid at most 0.09 cell (one earlier push 0.17). The 27 blocks of the pile each broke in their own step, every emptied cell could be walked into | pass (human form only; Magnet Rise does not walk) |
| 5 | Origin check beside a structure: three times under 0.25 cell; one step short reads 0.75 to 1.25 | (+0.03, +0.03), (+0.03, +0.03), (+0.01, +0.02); one step short read (+1.01, +0.02) and stopped | pass (human form; the Magnet Rise form is no longer walked in) |
| 6 | Transforming on the stand: under 0.4 cell between the human pictures before and after, and the emptied cell can be walked into | 9 columns: at most 0.29 cell; all 9 walked into | pass |
| 7 | One 原味沙拉 fills the gauge; a full gauge takes down 3 columns of 3 with 3 transforms, twice | One portion filled it, twice. A full gauge did 9 blocks with 3 transforms, twice. The gauge fell 0.16 to 0.46 at each `magnet_off`. With the gauge empty `Y` gives no pick-up note and the block stays; `magnet_off`, one portion, `magnet_on` and the same layer again worked. By night the gauge reading is useless (1.39 to 2.68 of a full one) | pass |
| 8 | Layer pictures show every top face; four side views stay square | From the stand south of the footprint the back row's third layer is cut off by the top of the screen; from the middle stand east (5, 3) and west (1, 3) all 9 top faces are inside the picture. Four 950 ms turns left the grid 16.4 degrees off; `square` brought it to 0.0 in 3 rounds | pass with pictures from east and west, squared after each turn (agreed by the owner) |
| 9 | A killed process: between two steps the character has not moved; at the moment a step is sent it has moved 0 or 1 cell; while placing, the log's last line tells whether the block is there; while breaking, the process can be started again and the layer told present or gone | Walking, 9 kills (3 between steps, 3 at the step, 3 at 0.03, 0.08 and 0.15 s after it was sent): the character moved 0.00 to 0.03 cell, the context stayed `explore`, `check_position` afterwards (+0.05, +0.08). Placing, 9 kills: before `A` no block (3 of 3), after `A` and with the bag open a block (6 of 6); `leave` got back to `explore` 9 of 9. Breaking, 6 kills of the real `teardown` (3 right at the `breaking` line, 3 about 2.5 s after it): every new process changed back from Magnet Rise, passed the origin check (at most 0.11 cell) and went on; a layer whose last line was `breaking` was aimed at again and broken when the prompt showed. All 10 blocks of that build came back and the counts matched | pass |

**Constants taken from this**, all in `game_packs/pokopia/routines.py` and `position.py`: `SEEN_ON` = T on ground, G on T, T on G; `FACINGS` = n, e, s, w for both placing and breaking; `REACH` = 3; `PLACE_PITCH` = 650, 650, 1350; `AIM` (layer → rises from the ground, pitch) = 1 → (1, 350), 2 → (2, 650), 3 → (3, 650), 4 → (4, 650); `YAW` = right for 950 ms facing north or south, none facing east or west; `PP_LOW` = 0.3; `RAISED` (how much further from the screen's middle a top face on layer 1, 2, 3 is drawn) = 1.06, 1.16, 1.28; `LANDED_OFF` = 0.5, `PUSH_SLIDE` = 0.2, `STAND_SLIDE` = 0.4.

Other things seen:

- **A rise is hardly seen at night.** `_ascend` asks for 0.04 of the picture to change by more than 40; two rises in front of dark grass read 0.037 and 0.009. Counting changes of more than 15, a rise read 0.23 to 0.45 and hovering at most 0.02. The routine now takes the faint reading too, but only when hovering just before the press read under 0.05 on it.
- **The Magnet Rise form is not found from straight above on sand in evening light**, so teardown walks in the human form and transforms on the stand.
- **Evening light**: the bag's name label and the grass mask needed wider colour ranges (3f99dd7).
- **One step onto open ground did not move** (20:38, first step of a new process; three further tries moved). The character was where it had been, so walking inside `build` and `teardown` sends such a step once more.
- **A process killed while the camera is turned leaves it turned.** Aiming at a column north or south turns the camera a quarter to the right and back; killed in between, the camera stays there and every direction sent afterwards is a quarter off. This is how the first kill trials lost the site's origin (the blocks were found on top-down pictures and taken down, the bag read 70 and 99, 99, 3, and a new origin was marked). `build` and `teardown` now write every quarter turn into the log (`camera`, with how many quarters to the right it stands) and a new process turns it back first. `position.quarter` reads the same from two top-down pictures of one cell (the ground's layout laid on itself in the four ways): on eight pictures the right way scored 0.86 to 0.98 and the best wrong way 0.77; on ground that looks the same from every side it says nothing and the log decides.
- Timings with the measuring scripts: about 26 s to place a block, 75 s to take down a column of one, 130 s a column of three.

## M5 plan D acceptance (2026-12-05, night)

On the console, at night in the game, on the 9 by 8 site of the measurements above. The blueprints are `floor-wall-3` (15 blocks) and `floor-wall-5` (35 blocks) in `game_packs/pokopia/blueprints/`. Logs and pictures of every run are under `runs/build/` (local only). After every run the bag read 時尚石頭地磚 70 and 草原的草皮 99, 99, 3.

| Run | Result |
| --- | --- |
| `ap routine "build blueprint=floor-wall-3" "teardown"`, no model | 15 placed, each counted and seen on its cell; origin check after each layer at most (+0.05, +0.14). 15 broken, each with its note; all 9 columns `emptied` with k = 1, 1, 3, 3, 1, 1, 1, 1, 3; both count marks as before the build. 1310 s (build 667 s), no model calls |
| The same build killed at the 11th `placing` line (second layer), then `teardown` in new processes, killed 6 more times at or just after a `breaking` line | 10 blocks had been placed, (3, 4, 2) was pending. All 7 new processes passed the origin check (at most 0.11 cell). 10 broken; 9 columns `emptied`, k equal to the blocks placed in each, the pending cell `absent`; count marks as before |
| Three builds of a single block killed with the camera turned 1, 2 and 3 quarters for the side views, each followed by `teardown` in a new process | The camera was turned back each time (`restored` 1, 2, 3), the origin check read at most (+0.06, +0.05), the block came back, count marks as before |
| `ap play --max-usd 1`, goal: build `floor-wall-3`, report the picture folder, take it down; only `build`, `teardown`, `where`, `look` | 6 model calls, US$0.0932. `build` placed 15. The model's first `teardown` stopped at column (3, 4) layer 2 with "nothing is targeted" on a block that was there (the pitch was not being set again for each aim; fixed, see below), its second at a walk step measured under the camera the aim had left. The model reported both and finished. A `teardown` in a new process, after one step back onto the logged cell, took the rest: 15 broken, 9 columns `emptied`, count marks as before |
| `ap routine "build blueprint=floor-wall-5" "teardown"`, no model | `build` placed 35 in 1140 s; origin check after each layer at most (+0.05, +0.10). `teardown` had emptied 4 columns when the owner's emergency stop ended the process at 1388 s. A `teardown` in a new process passed the origin check at (+0.01, +0.07) and took the other 21 columns in 1521 s. In all 35 broken, 25 columns `emptied` (20 with k = 1, the 5 of the wall with k = 3), count marks as before; 2909 s of running (48 min 29 s), no model calls |

The layer pictures of both blueprints were sent to the owner, who judged them against the blueprint (spec section 6) and passed them on 2026-12-06; nothing here reads a layer back by program.

Found on the way, all fixed and under test:

- A `teardown` called again in the same process after a stop walked under the camera the aim had left; it now squares the camera first, as a new process does.
- Aiming at three layers running without setting the pitch again found nothing targeted on a block that was there; the pitch is set for every aim again.
- On ground that looks the same from every side the picture cannot tell how the camera is turned; the log of the turns decides there.

## Taking blocks back (2026-12-06, daylight)

Blueprint `tri` (4 blocks, in `fixtures/`), scripts `fixtures/pokopia/multi.py` and `repair.py`.

| What | Result |
| --- | --- |
| Three columns from one stand under one Magnet Rise, turning in place with a 60 ms push toward the next column | all 4 blocks broken, counts as before. Transform and square 11.2 s; a 1-block column 25.8 and 26.4 s, the 2-block one 51.9 s; a turn 7.1 s; changing back 2.5 s |
| The turn itself | not confirmed on the picture: the risen form is not found from above (`moved` and `_front` gave nothing). The break prompt at the next aim is the only evidence |
| One `L` press from the aim at layer 3, then another | the break prompt showed on layer 2, then on layer 1 (outline 163 and 116 px tall). Looked at only, once; not a rule yet |
| A block placed while secretly facing west (`build` with the repair) | logged on (1, 3, 1), taken back in 42.4 s from the stand it was placed from, placed again, the build finished: 4 blocks |
| The count check after that teardown | failed on 時尚石頭地磚 although the bag showed 70 before and after: the lettering of the two marks saved that morning lies 1 px beside that of the seven marks saved the night before and of the bag afterwards. Not caused by the repair (the 11:40 build, without it, saved the same shifted mark) |
| Why: the lettering of the cell under the cursor moves for about 0.3 s after the cursor lands or the bag opens, and comes to rest 1 px aside at times (seen: 1 px sideways, 1 px up), for several openings in a row; 78 readings in a row an hour later all rested alike | `same_count` now counts only the differing pixels that a 1 px move does not explain: 5 at most for the same 70 in its three resting places, 35 (99 and 98) and 135 (70 and 69) for one less, 33 at least over 246 pairs of other numbers on the page |

## M5b on the flower shop video (2026-12-06, no console)

`ap blueprint from-video` on `fixtures/pokopia/videos/flowershop_full.mp4` (8 minutes, 244 pictures, 14 stages with steps).

| What | Result |
| --- | --- |
| First run, default cap US$3 | stopped following after stage 9 at US$2.75 (the next question could cost US$0.49); no comparison round. Following is not resumed: `--log` skips only the watching |
| Second run, `--log` and `--max-usd 6` | all 14 stages and one comparison round that changed nothing: US$3.81 in 15 calls. 18 x 9 x 10 layers, 529 blocks, 80 pieces, `OK: 5 warning(s)` |
| The two runs against each other | same watch log, different buildings: 7 layers with 灰泥牆 walls, then 10 layers with every wall 簡約地板 "by convention" |
| The owner's review | not passed. Stairs 2 wide for 3, wall and pillar material wrong, the ring of the 4th cell is 凸凸牆 (the watch log says so; the design ignored it), the ground floor belongs one layer below the base ring |
| What the watch log holds | appearances ("white pillar blocks", "grey stone stairs, about 12 steps"), no widths, no game names for the wall blocks |
| The preview | colours repeat after 11 symbols and the materials table shows one symbol's colour per item: with `W`/`w` and `S`/`s` the owner read 凸凸牆 and 灰泥牆 the wrong way round. Worked around in this blueprint by one symbol per material; the code is unchanged |
| The blueprint after the owner's corrections, by hand, no model call | 19 x 9 x 11 layers, 539 blocks, `OK: 6 warning(s)`; kept in `fixtures/pokopia/blueprints/flowershop-m5b.yaml`, the 7-layer one beside it as `flowershop-m5b.partial.yaml` |
| Whether `build` can build it | no: `build.py` refuses cells with nothing under them (the bands over the glass, both floors above the ground one, the roof), the reach is 3 layers, and a floor below the ground needs digging first |

## Floating blocks and layers above 3 (2026-12-26, daylight)

Console, fixed inputs, no model calls (local scripts `fixtures/pokopia/f/`, pictures `fixtures/pokopia/lab/d/f*.jpg`, readings in `results.jsonl` there). On the sand path, origin on its south row; blocks 時尚石頭地磚 (T) and one 草原的草皮 (G). A cell is (x, y, layer). 17 presses of `A` placed 17 blocks, each counted in the bag; with the two of the pillar 19 stood, up to layer 5. All 19 were taken back: bag page 4 shows the same 24 counts before and after (T 70, G 99, 99, 3), `check_position` read (−0.05, −0.01).

**Placing.** A block with nothing under it is placed like any other, as long as a block of its own layer touches it.

| Form | What | Result |
| --- | --- | --- |
| Human, pitch 1200 | Layer 2 beside the top of a pillar 2 high, then two more, each beside the last | 3 of 3 counted and seen from above (0.01 to 0.05 cell east, 1.24 to 1.26 north of the stand; a block on the ground read 1.19) |
| Human, pitch 1200 | Layer 2 with its only neighbour beyond it (the block behind the target cell) | counted and seen (1.21) |
| Human, pitch 1350 | Layer 3 beside the top of a pillar 3 high, then one more beside that | 2 of 2 counted and seen (1.25, 1.26) |
| Human, pitch 1350 | Standing under a layer-3 float, layer 3 on the next cell north | counted; nothing to see from above, the float hides the character |
| Human, pitch 650 | On the ground under a layer-2 float | counted; hidden from above by the float |
| Magnet Rise, 3 rises from the ground | In front: a pillar 3 high, then floats on layer 3 | 3 of 3 landed on top, on layer 4 |
| Magnet Rise, 3 rises | In front: nothing down to the ground, a block of layers 3 and 4 beside it | landed on layer 3, floating; the preview was not red |
| Magnet Rise, 4 rises | On a layer-3 float; then nothing down to the ground beside a layer-4 block | layer 4 both times, the second floating |
| Magnet Rise, 5 rises | On a layer-4 float; then nothing down to the ground beside blocks of layers 4 and 5 | layer 5; then layer 4, floating, not 5 |

Layers in Magnet Rise were read off side pictures by eye. A float beside nothing, and one touching only at a corner, were not tried.

**Walking.** The human form does not step under a layer-2 float (the step read 0.10 cell). It steps under a layer-3 float, and then the top-down picture does not show it: `walk_to` and `face` stop with "the character was not found". `face` beside a cell that holds only a float walked under it while recentring, and stopped the same way. Steps sent blind (ZL and the stick, 200 ms) went one cell each: 27 of them in Magnet Rise, then the origin check above.

**Taking down.** A block stays where it is when what held it goes.

| How | Result |
| --- | --- |
| The set aims of `AIM` | 4 rises took one layer-4 float and found nothing on another (whose layer-5 block had just gone); 5 rises at pitch 650 took the layer-5 block |
| From 5 rises down in 150 ms steps, on prompt and outline (the measuring `fell`) | 10 blocks. On the pillar it took layers 4, 2, 1 and left layer 3 in the air. It missed two floats standing alone: on one the prompt showed and no outline was found |
| From the ground up in 100 ms steps of `B`, on the prompt alone | 7 of 7: floats alone on layer 3 at step 6 (twice; a probe without `Y` had the prompt on steps 6 to 8 and on no other of 30), on layer 2 at steps 2, 2, 3, 3; a ground block under a float at step 0, before the float |

`_descend` is four presses of 300 ms: after a scan that went 30 steps up it did not reach the ground, and the next scan found nothing.

**Reading by day.**

- The prompt row over bright ground: `擺放數量：1` scored 0.65 to 0.97 on its last columns for a 1 seen by eye (the bar was 0.85 then; 0.5 since the afternoon, see "`build` above layer 3"), so `_in_hand` said "many" twice; over pale sand under the top-down view the eat prompt scored 0.53 and the "in hand" prompt 0.56 with the salad in hand. Every miss stopped a routine before a press; none pressed wrongly.
- `_pp`: the gauge is drawn yellow while 樹葉 is the selected move (read 0.0) and blue with 電磁飄浮. In Magnet Rise with sea or sky behind it, it read 0.91 to 1.08 while the gauge on the picture was nearly or fully empty. A full gauge lasted 8 to 10 minutes of Magnet Rise (full 13:58, empty 14:08; full 14:10, a sliver 14:18). Five 原味沙拉 eaten.

**What `build` and `teardown` cannot do with this yet.** Floats on layers 2 and 3 are built and taken down since the same day ("`build` with floating blocks" below). Layers 4 and 5 on a column are built since the same day too ("`build` above layer 3" below). Still missing: a float above layer 3, anything above layer 5, a block on a floating block, walking under a roof (no check works there), and which layer a Magnet Rise float lands on is known for three heights only.

**Layers 4 and 5 on a pillar, and a scan up it** (16:28 to 16:35, local script `fixtures/pokopia/f/h1.py`). A pillar T, G, T placed as a human, then in Magnet Rise G on layer 4 (3 rises of 300 ms from the ground) and T on layer 5 (5 rises), both counted in the bag. Scans from the ground up in 100 ms rises, each breaking the lowest block left, met the five blocks at rises 0, 3, 6, 9 and 13; a sixth scan found nothing in 24 rises. Bag page 4 as before, `check_position` (+0.00, +0.01). From above the new block shows clearly (the top of the pillar changes kind), but with a block in hand `position.character` does not find the Magnet Rise form (None on all four pictures), so `position.landed` cannot be used as it is: the pictures to compare have to be taken empty-handed.

## Digging and replacing the ground (2026-12-26, daylight)

Console, fixed inputs, no model calls (local scripts `fixtures/pokopia/f/g1.py` to `g11.py`, pictures `fixtures/pokopia/lab/d/g*.jpg`). Three cells of the sand path beside the origin were changed and put back, one at a time: bag page 4 shows the same 24 counts before and after (時尚石頭地磚, T, 70; 普通的土 34), `check_position` read (−0.01, +0.04), and the top-down picture shows the path as it was. "Ground level" is after `_descend`; a rise here is `B` for 100 ms. One 原味沙拉 eaten.

| Form, in hand | Aim | Result |
| --- | --- | --- |
| Magnet Rise, nothing | Ground level or one rise, pitch 350, bare ground in front | The break prompt shows and the game draws its dashed square flat on the ground cell in front; `checks.outline` found none. Two to five rises: no prompt (three rises are about the one 300 ms rise of the layer-1 aim). Pitch 650: no prompt at any of the six heights |
| Magnet Rise, nothing | The same, `Y` once at ground level | Note 「普通的土 ×1」, its stack 34 to 35, a hole one cell deep in front. No prompt at that aim afterwards |
| Magnet Rise, T, ordinary mode | Ground level, pitch 350, the hole in front | The preview stood on the character's own cell; `A` put the block there on layer 1 with the character on top of it, not in the hole (counted) |
| Magnet Rise, T, replace mode | Pitch 350, ground level to three rises | The ground cell under the character is drawn as T. Four or five rises, or pitch 650 at any of the six heights: a dashed box and nothing drawn as T |
| Magnet Rise, T, replace mode | Ground level, pitch 350, `A` | The cell under the character became T, level with the ground. Note 「普通的土 ×1」; T 69 to 68, 普通的土 35 to 36 |
| Magnet Rise, 普通的土, replace mode | The same, standing on the T cell | The cell is soil again. Note 「時尚石頭地磚 ×1」; both counts back |
| Human, 普通的土 | On the cell beside the hole, facing it, pitch 650 and 1000 | The preview stood one layer above the hole (not placed) |
| Human, 普通的土 | The same, pitch 350, `A` | The preview stood in the hole and the block filled it: counted, sand again from above |

**Replace mode.** `RS` with a block in hand in Magnet Rise. The third entry of the prompt row names the mode that `RS` changes to: 「變更模式：替換」 in the ordinary mode, 「變更模式：噴出」 while replacing. A picture cut from the second scored 0.99 to 1.00 on 12 frames in replace mode and 0.72 on 12 in the ordinary mode. The human form's prompt row has no such entry (「收起」「調整位置」「噴出」), and `RS` there changed nothing on the picture.

**Beside a hole.** `face` to the west on the cell east of the hole stopped while recentring: the turn read a slide of 0.36 cell toward the hole, the step east after it 1.61 cells where 1.36 was expected. A loose step back west read 1.20 (match 1.00) and ended beside the hole, where the pictures above were taken. Not explained. The steps onto and off the replaced cell read as usual.

**Not tried.** Replacing a standing block or the ground cell in front; replace mode with a quantity of 4 or 9; breaking ground as a human; a hole more than one deep; grass ground. (Whether the mode stays on through a change of item or form was measured that evening: it does, see "`build` with a floor".)

**What the pack has for this.** Since that evening `build` lays one layer in the ground from a blueprint with `sunk: 1`, records what each cell was and `teardown` puts it back ("`build` with a floor"). It has nothing for digging a hole and leaving it, nor for anything deeper than one layer.

## `build` with floating blocks (2026-12-26, daylight)

`build` places a cell of layer 2 or 3 that has nothing under it down to the ground, and `teardown` takes it down. Console, the two routines run by `fixtures/pokopia/rt.py`, no model calls. Blueprint `floats` (local, 3 wide, 1 deep): a pillar T, G, T on (3, 2), a T floating on layer 2 west of it and one on layer 3 east of it.

**The rules** (`build.py`). A column is solid from the ground up, or holds one floating block. A floating block needs a block of its own layer beside it (not at a corner), directly or through other floating cells; within a layer the cells that stand on something go first, then the floats outward from them. Refused before any input: a float that nothing of its layer holds, a block on a floating block, a float over a lower block of its column. A column that holds any block is not walked through. Only 時尚石頭地磚 floats: `SEEN_ON` has no other block seen against the ground.

**Build, 360 s, 5 of 5 counted and seen.** A float is aimed by pitch alone (1200 for layer 2, 1350 for layer 3, as in the guide's table); the top-down picture confirms its cell and not its layer.

| Cell | Stand, facing | Seen (east, north) of the stand |
| --- | --- | --- |
| (3, 2, 1) T on the ground | (3, 1) n | (0.00, 1.13) |
| (3, 2, 2) G on T | (3, 1) n | (0.09, 1.18) |
| (2, 2, 2) T floating | (2, 1) n | (−0.06, 1.24) |
| (3, 2, 3) T on G | (3, 1) n | (0.04, 1.17) |
| (4, 2, 3) T floating | (4, 1) n | (0.00, 1.23) |

The four side views show both floats on their layers.

**Teardown, 325 s, 3 columns, the bag counts as before the build;** origin check (+0.07, +0.03).

| Column | From | What it took |
| --- | --- | --- |
| (2, 2): the layer-2 float | (1, 2) facing e | The step at it read 0.09 cell (blocked, as at a block); the two pushes 0.08 and 0.00. A scan from the ground up in 100 ms rises met it at rise 2; the scan after the break found nothing in 12 rises; the step into the cell then read 0.93 |
| (3, 2): the pillar | (2, 2) facing e | The set aims, layers 3, 2, 1, with the layer-3 float beyond it |
| (4, 2): the layer-3 float | (3, 2) facing e | No step at it. Faced by two quarter turns: north (slid 0.37), a step south and back, east (slid 0.28 toward the float), a step west and back. The scan met it at rise 6, with the camera not turned (the morning's scans all faced north with the camera turned); the next scan found nothing; the step into the cell read 0.98 |

**What `teardown` breaks.** A scan stops at the first break prompt, and the rise it stopped at gives the layer: 0 or 1 is the ground layer, 2 to 4 layer 2, 5 to 7 layer 3 (first met at rise 0 twice, at 2 or 3 seven times, at 6 five times; a layer-4 block was met at rise 9 once, so 8 counts as nothing known). `Y` is sent only when that is the lowest layer the log still has in the column; anything else (a block on the ground under a logged float, a float hanging on another layer) stops the routine with nothing broken. After the logged blocks one more scan has to find nothing.

This check was added after the run above, so build and teardown were run once more with it (16:44 to 16:56): 5 of 5 placed and seen in 367 s; taken down in 310 s with the scans at rise 3 (the layer-2 float) and rise 6 (the layer-3 float), each followed by a scan that found nothing; the bag counts as before, origin check (+0.06, +0.01), the path bare in the top-down picture.

**Not tried on the console.** A float beyond or beside another float in `build` (the morning's chains were placed by hand-written steps); a float that fails to appear or appears on another cell; a restart in the middle of a scan; a scan that runs out of PP. These are covered by the model of the site in `tests/pack/test_pokopia_works.py` only. A float that appears on another cell stops the build and is logged on the layer it was aimed at: if it hangs lower than that, `teardown` stops at its column.

## `build` above layer 3 (2026-12-26, late daylight)

`build` places layers 4 and 5 of a column in Magnet Rise, and `teardown` takes a column higher than 3 from the ground up. Console, the routines run by `fixtures/pokopia/rt.py` and local scripts `fixtures/pokopia/f/h2.py`, `h3.py`; no model calls.

**What was measured first (17:04 to 17:18).**

- Changing form empties the hand, both ways: with a block in hand as a human, `_in_hand` read nothing after `magnet_on` (2 of 2), and nothing after `magnet_off` with a block in hand in Magnet Rise (2 of 2). So the block is taken after the change.
- From the ground, pitch 650, 3 rises of 300 ms and `A` put a block on a column of 3, and 5 rises on a column of 4: counted in the bag 3 times each over the afternoon (h1, h2 and the tower below).
- The block is seen from above in the human form: with the picture before taken before the change and the one after taken after the change back, `position.landed` read (0.03, 1.23) for layer 4 at a scale of 1.42 and (0.07, 1.26) for layer 5 at 1.60, facing north. Those scales are now `RAISED[4]` and `RAISED[5]`. The change there and back moved the character (0.01, −0.07) and (−0.02, 0.10) cell.
- The quantity prompt by day, 10 frames per quantity in the views used (ground, 3 rises, 5 rises, top-down), over sand: its last 30 columns scored 0.848 to 0.859 for a 1, 0.228 for a 4, 0.217 to 0.226 for a 9. With the morning's 0.65 to 0.97 for a 1, the bar for "one" went from 0.85 to 0.5 (`ONE`). A 4 or a 9 at dusk or by night was not read.
- A pillar of 5 scanned from the ground, each scan breaking the lowest block left: met at rises 0, 2 or 3, 6, 9 or 10, 13 (three pillars: h1, h2, the tower). The blocks above a broken one stay where they are.

**Tower, local blueprint (2 wide, 1 deep): T, G, T, G, T on (2, 2) and T, G on (3, 2).** Build 597 s, 7 of 7 counted and seen; the two blocks in Magnet Rise were seen at (1.08, 0.00) and (1.13, −0.01) from the stand (1, 2) facing east, and took 129 s and 106 s each with the layer's picture (68 s for the layer-3 block placed as a human). Teardown 285 s: the column of 5 by six scans from (1, 2), met at rises 0, 3, 6, 10, 13 and then nothing in 16; the column of 2 by the set aims; the bag counts as before the build, origin check (−0.00, +0.08), the path bare in the top-down picture.

**Not tried on the console.** A block of layer 4 or 5 that does not appear or appears elsewhere; a quantity other than 1 at the press; a stop while transformed; PP low at the change; a restart half way up a tall column; a tall column that gives no pick-up note half way (once its two lowest blocks are gone it is faced by quarter turns, as a floating block of layer 3 is). These are covered by the model of the site in `tests/pack/test_pokopia_works.py` only. A block that appears on another cell is logged there on the layer it was let go at or the top of that column, whichever is higher: if it is elsewhere, `teardown` stops at that column with nothing broken there.

## `build` with a floor (2026-12-26, dusk)

A blueprint with `sunk: 1` has its lowest layer laid in the ground: `build` replaces those ground cells before it places any block, and `teardown` puts them back after the last column. Console, the routines run by `fixtures/pokopia/rt.py` and local scripts `fixtures/pokopia/f/k1.py` to `k3.py`; no model calls.

**What was measured first (18:19 to 18:26, one cell of the sand path replaced and put back).**

- Standing on the cell in Magnet Rise, at ground level and pitch 350, in replace mode: `A` swapped the cell under the character both ways, the pick-up note was on screen 0.75 to 0.9 s later, and the count of the block in hand changed.
- The mode prompt reads 「變更模式：噴出」 in replace mode and 「變更模式：替換」 in the ordinary mode. Scored on its last 60 columns, a prompt read 0.97 to 1.00 on its own wording and 0.00 on the other (14 frames: 8 at dusk, 6 by day from the afternoon's pictures). Templates `prompt_mode_on.png` and `prompt_mode_off.png` (local).
- The mode stays on through `magnet_off`, `magnet_on` and a change of the item in hand (1 of 1). So a routine that leaves it on makes the next `A` in Magnet Rise replace a block.
- The change back on a replaced cell moved the character (−0.01, −0.04) and (−0.02, −0.04) cell; a step off the replaced cell read (1.04, 0.03) and the step back onto it (−1.05, −0.01).
- No picture check of the cell under the character: `position.landed` found nothing there, and the share of that cell whose colour changed was 0.32 after a swap against 0.45 to 0.49 without one (the character covers it).
- 普通的土 has a bag label now (cut on the console), so `take` and `_find` know it.

**How a swap is confirmed.** Three things: the pick-up note, the count of the block in hand, and the count of one of the kinds a ground cell is known to be made of (`GROUND`, only 普通的土 so far). That kind goes into the log as `was`. Anything else stops.

**Floor, local blueprint (2 wide, 1 deep, `sunk: 1`): 時尚石頭地磚 in the ground on (2, 2) and (3, 2), a 草原的草皮 on (2, 2).** Build 368 s: the two cells replaced from the east end, 68 s apart, each with the note, both counts and 普通的土 as what came out; the block on the floor counted and seen at (1.11, −0.01) from (1, 2) facing east. Teardown 285 s: the column, then (2, 2) and (3, 2) put back with 普通的土, 81 s apart, 時尚石頭地磚 coming out each time; the bag counts as before the build, 普通的土 included; origin check (−0.05, +0.07); the path bare in the picture after.

**Floor with a column of five on it, at night in the game (local blueprint, 2 wide, 1 deep, 6 layers, `sunk: 1`): 草原的草皮 in the ground on both cells, 時尚石頭地磚 and 草原的草皮 by turns above, five high on (2, 2).** Run after the review's first fixes: the log has a `mode` line before `RS` and after the mode is ordinary again, and `_place_high` reads the mode before its `A`. Build 796 s: the two cells replaced 72 s apart, 普通的土 coming out of each; 7 of 7 blocks counted and seen, layer 4 at (1.08, 0.06) and layer 5 at (1.15, 0.09) from (1, 2) facing east. Teardown 468 s: the scan up the tall column met its blocks at rises 0, 2, 6, 10 and 13, then nothing; (2, 2) and (3, 2) put back 83 s apart, 草原的草皮 coming out of each; the bag counts as before the build, 普通的土 included; origin check (−0.03, −0.02). The mode prompt was read at night in all four swaps and both high placements.

**Not tried on the console.** Ground other than the sand path; a swap that does nothing; ground of a kind that is not known; a run cut off inside a swap and settled by the counts kept before `A`; leaving replace mode at the start of the next `teardown` after such a run; a stop while in replace mode; a swap that uses up the last block of a stack. These are covered by the model of the site in `tests/pack/test_pokopia_works.py` only.

## A floor laid in runs (2026-12-26, night)

Up to 12 ground cells beside each other and of one kind are replaced in one change of form (`_swaps`). Console, `fixtures/pokopia/f/k4.py` to `k8.py`, no model calls.

- **Steps in Magnet Rise with a block in hand.** 24 steps over sand with 時尚石頭地磚 in hand, two closed laps, the pitch of a swap set between them: each read 0.97 to 1.04 cell, and the origin in the human form afterwards was off by (+0.02, +0.02).
- **The preview of the item in hand lies over the character's cell and tints the character.** With 普通的土 in hand on a blue tile the colour reading found nothing (3 of 3) or a piece of the body: one step of a whole cell read (−0.67, +0.13) and stopped a teardown at its last cell. The body's round outline is used instead whenever the form carries something (`position.character(…, "carrying")`): the same steps then read 0.97 to 0.99 with at most 0.02 across.
- **The change back** is checked by the last transformed picture against the first human one; on the two lap pictures this read (0.06, 0.03) and (0.06, 0.04) where the origin check said (0.02, 0.02).
- **Both counts come off one look at the bag.** The cell under the cursor is lit, and the picture of an item taken there differs from the unlit one by 5.8 grey levels (0.7 at most between unlit ones, limit 1.0). `_pictured` takes the pictures to compare with once the item is in hand. Before that every cell fell back to looking the stacks up one by one, 38 s a cell; with it the next cell of a run was confirmed 13.5 s after the last (one pair of cells timed).
- **Killed right after the `A` of the third cell**, the next `teardown` settled that cell from the counts, put all three back and found the counts as before.
- **A stopped teardown finished by a new process.** After the misread step the next `teardown` found the character one cell off the origin and broke nothing; with the character back on the origin it put the last cell back, and the bag counts were as before the build.
- **Grass ground** gives 草原的草皮. The build stopped there, as that kind is not in `GROUND`. The bag held three stacks of that name and the new one went to the third (3 to 4), while `_stack` reads the first. Put back by hand.
- **`mark_origin` moves the site.** With the character already facing north its first push walks one cell north before the origin is set.

## Pieces that are not blocks (2026-12-26, night)

Console, no model calls. Rig: `fixtures/pokopia/f/p1.py` to `p3.py`. Tried: 木箱, 木長椅, 電線桿, 玻璃窗, 帶框玻璃, all on open ground in the human form.

- **In the hand** a piece shows the prompts of a block (`R` 收起, `ZL` 調整位置, `A` 噴出) and a translucent preview. 水泥, a material, is held too (`A` 拿住 instead of 噴出 in the bag) but offers no `A`.
- **Putting down**: `A` with the camera at pitch 350 puts one on the cell in front, turned the way the character faces. The count of its bag cell goes down by one.
- **Picking up**: with an empty hand and the piece in front, 「`Y` 拾取」 is offered; it scored 1.00 on 7 frames and at most 0.60 on 4 without it. `Y` puts it back into its stack; 8 of 8 counts came back.
- **Two cells wide** (木長椅): one cell is the one in front, the other lies on the side of the last `ZL` step, 8 of 8 (three steps west, five east). A `ZL` push of 60 ms is a step of a whole cell as well.
- **Seen from above by texture, not colour.** By night the colour of four of the pieces differs too little from sand for `position.landed`. The share of a cell whose fine texture changed (`position.covered`) read 0.25 to 0.67 on the cells under a piece and at most 0.02 on untouched ones; a shadow beside a piece read up to 0.17. The limit is 0.20. By day it was not measured.
- **A piece can be narrower than its cell.** At a bench the second of the two pushes that turn the character toward a block slid it 0.45 cell into the gap (0.12 for the first), over the limit for a block, and `teardown` stopped before anything was taken. Toward a piece one push is sent (`_nudge`). Leaning against the bench (0.35 cell off the middle) the game offered 「`A` 坐下」 and no 「`Y` 拾取」; a step back and forth to the middle of the cell brought it back.
- **A step onto open ground that does not move** happened a second time (first on 2026-12-05): the first `ZL` push of a new process. `check_position` and `walk_to` send it once more now, as the walk of a build did.
- **Finding items in the bag** took about 1.1 s a cell and began again for each item: 9 minutes for a blueprint of five. `_find_all` reads every name in one pass; the same build then took 762 s in all, 84 and 90 s for the third and fourth piece.
- **Accepted** with `furnish` (one block, 木長椅, 玻璃窗, 木箱, 電線桿): all four confirmed on their cells in three builds; the last build was taken down by a new process in one go, 317 s, counts as before. A build killed right after the `A` that put the bench down (`f/kill2.py`) was settled by the next `teardown`: the count had changed and so had the cell against the picture kept before `A`; the bench was picked up and the counts were as before.
- `timeout` in WSL ends only the WSL side of `scripts/win`: the Windows process goes on and keeps COM4 and the capture card. Look at the run's `events.jsonl` before starting another.

## Easy to forget

- **The pad becomes player 1.** While it is plugged into the dock, a single-player game listens to it and ignores the Joy-Con. To play by hand, unplug the OTG cable from the dock.
- **The first press after the console wakes only registers the pad.** The HOME menu shows the controller icon and the cursor does not move; presses after that work. Send one throw-away press before an automated run.
- **A console woken from sleep shows a lock screen ("A 繼續"), and the capture card may show its own "No Signal" picture for a few seconds first.** A is safe there: it only leads to the HOME menu. Y opens the game news; avoid it.
- **A press right after another program used the gamepad is sometimes lost** (seen on ZR, X and R). Routines wait for the expected picture and press once more.
- **A picture can change before the game takes inputs again**: after transforming, `placing` is recognised about 1.5 s before R works.
- **Walking with the stick leaves the camera at an angle to the grid** (auto-tracking), and then one-cell steps and placements land in unexpected cells. Square it by eye with short right-stick pushes until a row of blocks is level on screen; no routine does this yet.
- **The facing changes when Magnet Rise ends**, and **the follower Pokémon can take the target or block a step.** Both made a break find nothing; see `guide/magnet.md`.
- **Only pushing a stick does not keep the console awake** (it slept within 45 minutes of camera nudges every 8 minutes); a button press every 5 minutes did for 70 minutes.
- **The 蘋野果 are used up.** The owner allowed eating them for PP while testing; over two days the whole stack of 50 went, the last 5 on 2026-11-23. `eat_berries` has no floor on the stack it eats from; it stops when the first cell of page 1 is not 蘋野果, which is now always. Ask the owner what may be eaten before any more.
- **The character dozes off when left alone for a few minutes** (it lies down with a "z"): X and B do nothing then, a push of the left stick wakes it. The keep-awake press of ZL does not prevent it.
- **The pad cannot wake a sleeping console.** Left without input for about an hour the console sleeps (last press 20:59, "No Signal" at 22:01 on 2026-11-22). `ap pad` then fails with "the console is not polling the gamepad over USB", so no button reaches it; the owner has to wake it with the power button or their own controller. The wake screen ("A 繼續") sleeps again after about a minute without a press (woke 22:48:07, "No Signal" by 22:49:30), so the owner should also press A there.
- **Never press A on the HOME menu without checking where the cursor is.** The bottom row holds Nintendo Switch Online and the eShop, which this project does not touch; take a screenshot and read the label first.

- **`do_until` needs `heartbeat=pad.heartbeat`.** It can wait for seconds without touching the controller; without the heartbeat a held button is released after `lease_ms` and an emergency stop is not noticed until the next action.
- **A template must have detail.** OpenCV scores a flat-colour template 1.0 everywhere, so `ap template` and the states loader refuse one.
- **`fixtures/screens/` is labelled loosely** (its `main_menu` holds the HOME menu, the title screen, the pause menu and the bag). `fixtures/m2/screens/` holds copies regrouped by what each picture shows; `fixtures/m2/states.yaml` is the states file checked against it. Both are local only.

- Windows Smart App Control is on. Any other venv launcher you call through `scripts/win` (e.g. `numpy-config`) may fail with `Failed to spawn: … (os error 4551)`; call it as `scripts/win python -m <module>` instead. Blocks are logged as Code Integrity event 3077 in `Microsoft-Windows-CodeIntegrity/Operational`.
- `scripts/win` runs from the repo root, not your current directory.
- Python's `write_text` does not create parent directories; `runs/` and `fixtures/` must exist before something writes into them.
- `fixtures/` and `runs/` are gitignored. Never commit game screenshots, recordings or other people's videos; tests use synthetic frames.
- After the console was off, the game does not resume where it was left: on 2026-11-23 it came back beside the Pokémon Center with a three-screen announcement (context not recognised at night; `A` three times), and a different camera. The game's day and night follow the real clock.
- Straight behind a block at ground level the break outline is hidden (by the character in the mid view, on the ground cell in the build view): `rise` above it and use `break_column`.
- `ZR` in explore uses whichever move is selected, and several of them change the terrain. It is a `checked` button: only `magnet_on` sends it. A new move the model should be able to use needs its own routine with a picture check.
- `rise` judges each step by how much the picture moved (threshold 0.04). Over plain grass at night it measured 0.033 and 0.035 for a step that had worked or not; running the routine again got through each time.
- One 原味沙拉 (bag page 1, row 1, column 9 on 2026-11-23) fills PP completely. 蘋野果 are used up, so `eat_berries` finds nothing to eat.

## Docs map

| File | What it holds |
|------|---------------|
| `AGENTS.md` | Goal, stack, layout, constraints and conventions (tool-neutral) |
| `docs/specs/` | Requirement specs |
| `docs/research/` | Research notes the specs cite |
| `docs/protocol.md` | The PC-to-ESP32 serial protocol; the firmware and the Python codec both follow it |
| `docs/verify.md` | What a person checks by hand after `kit verify --all` is green |
| `docs/DEVELOPMENT.md` | This file |
