import argparse
import contextlib
import sys
from pathlib import Path

from autoplay.core.capture.base import CaptureError
from autoplay.core.capture.factory import SOURCE_FORMS, open_source
from autoplay.core.controller.base import ControllerError
from autoplay.core.controller.dummy import DummyController
from autoplay.core.controller.serial_backend import SerialController
from autoplay.core.pack.guard import InputGuard
from autoplay.core.pack.hands import Hands
from autoplay.core.pack.loader import GamePack, PackError, load_pack
from autoplay.core.pack.routines import Routine, RoutineStopped
from autoplay.core.runtime.estop import HOTKEY, EmergencyStop, EStop
from autoplay.core.runtime.runlog import RunLog
from autoplay.core.tools.play import EXIT_CODES


def parse_call(pack: GamePack, text: str) -> tuple[Routine, dict]:
    """Read `name key=value ...` as a call of one of the pack's routines, the
    values typed and checked as the routine declares them. Raises ValueError."""
    words = text.split()
    if not words:
        raise ValueError("an empty routine call")
    name, pairs = words[0], words[1:]
    routine = pack.routines.get(name)
    if routine is None:
        known = ", ".join(pack.routines) or "none"
        raise ValueError(f"no routine {name!r} in this pack; it has: {known}")
    raw: dict = {}
    for pair in pairs:
        key, sep, value = pair.partition("=")
        if not sep or not key:
            raise ValueError(f"routine {name}: {pair!r} is not key=value")
        if key in raw:
            raise ValueError(f"routine {name}: {key!r} is given twice")
        param = routine.params.get(key)
        if param is not None and param.kind is not str:
            try:
                raw[key] = int(value) if param.kind is int else float(value)
            except ValueError:
                raise ValueError(
                    f"routine {name}: `{key}` must be a number, got {value!r}"
                ) from None
        else:
            raw[key] = value
    return routine, routine.check_args(raw)


def _handle(args: argparse.Namespace) -> int:
    def fail(message: object, code: int) -> int:
        print(f"ap routine: {message}", file=sys.stderr)
        return code

    if bool(args.port) == args.dummy:
        return fail("give exactly one of --port and --dummy", 2)
    try:
        source = open_source(args.source)
    except ValueError as exc:
        return fail(exc, 2)
    try:
        pack = load_pack(Path(args.pack))
    except PackError as exc:
        return fail(exc, 1)
    try:
        # Every call is read before the first one runs: a mistake in the
        # third must not leave the first two done.
        calls = [parse_call(pack, text) for text in args.calls]
    except ValueError as exc:
        return fail(exc, 2)
    reason = "done"
    with contextlib.ExitStack() as stack:
        try:
            stack.callback(source.close)
            source.start()
            pad = DummyController() if args.dummy else SerialController(args.port)
            stack.callback(pad.close)
            estop = EStop()
            stack.callback(estop.close)
            pad.attach_estop(estop)
            log = RunLog("routine")
            stack.callback(log.close)
        except (CaptureError, ControllerError, OSError) as exc:
            return fail(exc, 1)
        hands = Hands(pack, InputGuard(pack, source, pad, log), pad, source, log)
        print(f"ap routine: logging to {log.dir}; {HOTKEY} stops", file=sys.stderr)
        try:
            for routine, arguments in calls:
                try:
                    print(
                        f"{routine.name}: {routine.run(hands, **arguments)}", flush=True
                    )
                except RoutineStopped as stop:
                    print(f"{routine.name}: STOPPED at {stop.step}: {stop}", flush=True)
                    reason = "error"
                    break
        except EmergencyStop:
            print("the emergency stop was tripped", flush=True)
            reason = "estop"
        except (Exception, KeyboardInterrupt) as exc:  # noqa: BLE001
            print(f"failed: {type(exc).__name__}: {exc}", flush=True)
            reason = "error"
        if pack.on_stop is not None and not args.no_on_stop and reason != "estop":
            try:
                print(
                    f"{pack.on_stop}: {pack.routines[pack.on_stop].run(hands)}",
                    flush=True,
                )
            except EmergencyStop:
                print("the emergency stop was tripped", flush=True)
                reason = "estop"
            except (Exception, KeyboardInterrupt) as exc:  # noqa: BLE001
                print(
                    f"{pack.on_stop}: failed: {type(exc).__name__}: {exc}", flush=True
                )
                reason = "error"
        with contextlib.suppress(Exception, KeyboardInterrupt):
            pad.release_all()
    return EXIT_CODES[reason]


def register(sub) -> None:
    p = sub.add_parser(
        "routine",
        help="run routines of a game pack one after another, without a model",
        description=(
            "Runs the named routines of a game pack in one process, in order, "
            "and stops at the first that stops. The pack's on_stop routine runs "
            "at the end. Exit code: 0 all done, 1 a routine stopped or failed, "
            "2 a bad call, 3 emergency stop."
        ),
    )
    p.add_argument("--pack", required=True, help="game pack directory")
    p.add_argument("--port", help="serial port of the firmware, such as COM4")
    p.add_argument(
        "--dummy",
        action="store_true",
        help="no gamepad: inputs are only recorded (for a video or image source)",
    )
    p.add_argument(
        "--source",
        default="device:0",
        help=f"frame source: {SOURCE_FORMS} (default device:0)",
    )
    p.add_argument(
        "--no-on-stop",
        action="store_true",
        help="do not run the pack's on_stop routine",
    )
    p.add_argument(
        "calls",
        nargs="+",
        metavar="CALL",
        help='a routine call, quoted: "name key=value ..."',
    )
    p.set_defaults(func=_handle)
