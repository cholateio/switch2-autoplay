import pytest
from synth_pack import FakeScreen, write_pack

from autoplay.cli import main
from autoplay.core.controller.dummy import DummyController
from autoplay.core.runtime.estop import EStop
from autoplay.core.tools import routine as routine_module

ROUTINES = """
from autoplay.core.pack.routines import Param, RoutineStopped, routine
from autoplay.core.runtime.estop import EmergencyStop

ORDER = []


@routine("Press A a number of times.", times=Param(int, 1, 5), side=Param(str, choices=("e", "w")))
def tap(hands, times, side):
    for _ in range(times):
        hands.press("A")
    ORDER.append("tap")
    return f"tapped {times} {side} after {len(ORDER) - 1}"


@routine("Stops.")
def stuck(hands):
    raise RoutineStopped("nothing to see", step="look")


@routine("Trips.")
def trip(hands):
    raise EmergencyStop("the emergency stop was tripped")


@routine("Go home.")
def leave(hands):
    hands.press("B")
    return "left"
"""


@pytest.fixture
def setup(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    pack = write_pack(tmp_path / "pack", routines="routines.py", on_stop="leave")
    (pack / "routines.py").write_text(ROUTINES, "utf-8")
    presses: list[str] = []

    class Pad(DummyController):
        def press(self, button, *args, **kwargs):
            presses.append(button)
            return super().press(button, *args, **kwargs)

    class Stop(EStop):
        def __init__(self):
            super().__init__(hotkey=False)

    run_log = routine_module.RunLog
    monkeypatch.setattr(
        routine_module, "open_source", lambda spec: FakeScreen("explore")
    )
    monkeypatch.setattr(routine_module, "DummyController", Pad)
    monkeypatch.setattr(routine_module, "EStop", Stop)
    monkeypatch.setattr(
        routine_module, "RunLog", lambda name: run_log(name, tmp_path / "runs")
    )
    return pack, presses


def run(pack, *calls, extra=()):
    return main(["routine", "--pack", str(pack), "--dummy", *extra, *calls])


def test_routines_run_in_order_in_one_process(setup, capsys):
    pack, presses = setup
    assert run(pack, "tap times=2 side=e", "tap times=1 side=w") == 0
    out = capsys.readouterr().out.splitlines()
    assert out == ["tap: tapped 2 e after 0", "tap: tapped 1 w after 1", "leave: left"]
    assert presses == ["A", "A", "A", "B"]


def test_a_stop_ends_the_run_with_code_1_and_still_leaves(setup, capsys):
    pack, presses = setup
    assert run(pack, "tap times=1 side=e", "stuck", "tap times=3 side=e") == 1
    out = capsys.readouterr().out.splitlines()
    assert out[1] == "stuck: STOPPED at look: nothing to see"
    assert out[2] == "leave: left"
    assert presses == ["A", "B"]


def test_no_on_stop_leaves_the_game_as_it_is(setup):
    pack, presses = setup
    assert run(pack, "tap times=1 side=e", extra=("--no-on-stop",)) == 0
    assert presses == ["A"]


@pytest.mark.parametrize(
    "call",
    [
        "jump",
        "tap times=2",
        "tap times=9 side=e",
        "tap times=two side=e",
        "tap times=1 side=e up=1",
        "tap times",
    ],
)
def test_an_unknown_routine_or_argument_sends_nothing(setup, capsys, call):
    pack, presses = setup
    assert run(pack, "tap times=1 side=e", call) == 2
    assert presses == []
    assert "ap routine:" in capsys.readouterr().err


def test_the_emergency_stop_ends_with_code_3(setup, capsys):
    pack, presses = setup
    assert run(pack, "trip", "tap times=1 side=e") == 3
    assert presses == []
    assert "emergency stop" in capsys.readouterr().out


@pytest.mark.parametrize(
    ("raises", "code"),
    [('EmergencyStop("the emergency stop was tripped")', 3), ('ValueError("no")', 1)],
)
def test_a_failure_while_leaving_is_in_the_exit_code(setup, raises, code):
    pack, _ = setup
    text = ROUTINES.replace(
        '    hands.press("B")\n    return "left"', f"    raise {raises}"
    )
    assert text != ROUTINES
    (pack / "routines.py").write_text(text, "utf-8")
    assert run(pack, "tap times=1 side=e") == code
