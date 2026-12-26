"""Fixed sequences for Pokopia, offered to the model as tools. Every recipe
and number comes from guide/ and knowledge/aim-drills.md; each step that
changes the world is checked on the picture, and a routine that cannot
confirm a step stops and says where."""

import importlib.util
import json
import os
import re
import sys
import time
from pathlib import Path

from autoplay.core.pack.guard import UnexpectedPicture
from autoplay.core.pack.loader import PackError
from autoplay.core.pack.routines import Param, RoutineStopped, routine

_spec = importlib.util.spec_from_file_location(
    "pokopia_checks", Path(__file__).with_name("checks.py")
)
checks = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(checks)
_spec = importlib.util.spec_from_file_location(
    "pokopia_position", Path(__file__).with_name("position.py")
)
position = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(position)
_spec = importlib.util.spec_from_file_location(
    "pokopia_build", Path(__file__).with_name("build.py")
)
plans = importlib.util.module_from_spec(_spec)
# Dataclasses look their module up in sys.modules while it is executed.
sys.modules[_spec.name] = plans
_spec.loader.exec_module(plans)
_spec = importlib.util.spec_from_file_location(
    "pokopia_blueprint", Path(__file__).with_name("blueprint.py")
)
blueprints = importlib.util.module_from_spec(_spec)
sys.modules[_spec.name] = blueprints
_spec.loader.exec_module(blueprints)

PITCH = {"build": 350, "mid": 650, "level": 1000}
YAW_MS = 950
STEP_MS = 200
TURN_MS = 60
RISE_MS = 300
# One ZL step of this length is one cell (about 330 steps, 2026-12-04).
CELL_MS = 150
DIRECTIONS = {"e": (1, 0), "w": (-1, 0), "n": (0, 1), "s": (0, -1)}
# A step that went through read 0.85 to 1.09 cell along its way and at most
# 0.16 off what was expected across it, with 0.45 to 1.0 of the ground
# patches agreeing; one that was blocked read 0.00 to 0.27 (86 steps replayed
# through position.moved, about 330 on the console, 2026-12-04).
STEP_OFF = 0.2
BLOCKED = 0.3
BLOCKED_SURE = 0.3
UNSURE = 0.15
# A quarter turn slid the character 0.24 to 0.44 cell; a half turn does not
# finish in one push and slid 0.51 and 0.54, which is out of the cell.
SLIDE = (0.1, 0.5)
# Walking back to the origin read 0.01 to 0.13 cell; one step short, 1.02 and 1.13.
ORIGIN_OFF = 0.25
SQUARE = 0.7
SQUARE_ROUNDS = 6
# Scores of the white lettering: the same prompt 0.99 to 1.0, another one at most 0.67.
SEEN = 0.85
# The last columns of the quantity prompt: a 1 read 0.65 to 0.97 over bright
# ground by day, a 4 or a 9 0.22 to 0.23 (2026-12-26, 30 frames each).
ONE = 0.5
STANDING = 130
# A wall decoration seen from one cell back was outlined 92 px high.
LOW = 60
# The middle of the screen, where a change of height shows. One rise step
# changed 0.07 to 0.19 of it (11 steps, two pitches); hovering in place 0.01.
HEIGHT_ROI = (560, 140, 800, 800)
RISEN = 0.04
FAINT, CALM, FAINT_RISEN = 15, 0.05, 0.1
CONFIRM_ROI = (380, 880, 760, 120)
NOTE_PP_ROI = (700, 440, 540, 240)
BERRY_ROI = (438, 195, 90, 90)


def _top(hands) -> None:
    hands.stick("R", 0.0, -1.0, 1500)
    hands.wait(500)


def _pitch(hands, value: int) -> None:
    hands.stick("R", 0.0, -1.0, 1500)
    hands.stick("R", 0.0, 1.0, value)
    hands.wait(400)


def _press_if(
    hands, button: str, require, step: str, why: str, confirm: str | None = None
) -> None:
    """Press only if `require` holds on the pictures the guard reads right
    before sending; a check made a moment earlier can already be stale."""
    try:
        hands.press(button, confirm=confirm, require=require)
    except UnexpectedPicture:
        raise RoutineStopped(f"{button} not pressed: {why}", step=step) from None


def _prompt(hands, frame, name: str) -> bool:
    return checks.prompt_score(frame, hands.template(f"prompt_{name}.png")) >= SEEN


# The last columns of the mode prompt, where its two wordings differ.
MODE_TAIL = 60


def _mode(hands, frame) -> bool | None:
    """Magnet Rise with a block in hand: True in replace mode (A puts the
    block in place of the one under the character), False in the ordinary
    mode, None when the prompt row shows neither. The prompt names the mode
    RS would change to. On its own wording a prompt scored 0.97 and above,
    on the other 0.00 (2026-12-26, 14 frames, day and dusk)."""
    for name, replace in (("mode_on", True), ("mode_off", False)):
        wanted = hands.template(f"prompt_{name}.png")
        if checks.prompt_tail_score(frame, wanted, MODE_TAIL) >= SEEN:
            return replace
    return None


def _set_mode(hands, replace: bool, step: str) -> None:
    """The mode stays as it was left through a change of form and of item."""
    for press in (1, 2):
        mode = _mode(hands, hands.frame())
        if mode is None:
            # RS is not pressed on a mode that is not known.
            raise RoutineStopped("the mode prompt cannot be read", step=step)
        if mode is replace:
            return
        if press == 1:
            hands.press("RS")
            hands.wait(900)
    raise RoutineStopped(
        f"the mode did not become {'replace' if replace else 'ordinary'}", step=step
    )


@routine(
    "Set the camera to a fixed view. top: straight down, the map view; the "
    "grid is level on screen. build: steep, for work on the ground. mid: for "
    "walls up to 4 layers and for breaking. level: for anything higher. side: "
    "turn the camera 90 degrees to the right, pitch unchanged, to see what the "
    "character hides. back: undo `side` (do it before walk_to: a step goes "
    "where the camera says east is).",
    name=Param(str, choices=("top", "build", "mid", "level", "side", "back")),
)
def view(hands, name):
    if name == "top":
        _top(hands)
    elif name == "side":
        hands.stick("R", 1.0, 0.0, YAW_MS)
    elif name == "back":
        hands.stick("R", -1.0, 0.0, YAW_MS)
    else:
        _pitch(hands, PITCH[name])
    hands.wait(300)
    return f"view {name} set"


@routine(
    "Turn the character to face away from the camera (screen up). Do it once "
    "before a job; doing it twice walks forward."
)
def face_away(hands):
    hands.stick("L", 0.0, 1.0, TURN_MS)
    hands.wait(400)
    return "facing away from the camera"


def _open_bag(hands) -> None:
    start = hands.context()
    if start == "bag":
        return
    if start not in ("explore", "placing"):
        raise RoutineStopped(
            f"the bag is opened from explore or placing, not from {start}",
            step="open the bag",
        )
    for attempt in range(4):
        if attempt == 2 and start == "explore" and hands.context() == "explore":
            # Left alone for a few minutes the human form dozes off and takes
            # no button (seen 2026-11-23); a push of the stick wakes it.
            hands.stick("L", 0.0, 1.0, TURN_MS)
            hands.wait(1500)
        if hands.context() != start:
            break
        hands.press("X")
        hands.wait(1300)
        if hands.context() == "bag":
            return
    raise RoutineStopped("the bag did not open", step="open the bag")


def _goto(hands, page: int, row: int, column: int) -> None:
    _open_bag(hands)
    shown = checks.bag_page(hands.frame())
    if shown is None:
        raise RoutineStopped(
            "cannot read which page the bag shows", step="read the page"
        )
    for _ in range((page - shown) % 4):
        hands.press("R")
        hands.wait(700)
    frame = hands.frame()
    if checks.bag_page(frame) != page:
        raise RoutineStopped(f"the bag is not on page {page}", step="turn the page")
    at = checks.bag_cursor(frame)
    if at is None:
        raise RoutineStopped("cannot find the bag cursor", step="find the cursor")
    for button, steps in (
        ("DPAD_DOWN", row - at[0]),
        ("DPAD_UP", at[0] - row),
        ("DPAD_RIGHT", column - at[1]),
        ("DPAD_LEFT", at[1] - column),
    ):
        for _ in range(max(0, steps)):
            hands.press(button)
            hands.wait(250)
    hands.wait(300)
    if checks.bag_cursor(hands.frame()) != (row, column):
        raise RoutineStopped(
            f"the cursor did not reach row {row} column {column}; the cell may be empty",
            step="move the cursor",
        )


@routine(
    "Open the bag and put the cursor on a cell (page 1-4, row 1-3, column 1-10). "
    "It does not take the item: read the name in the screenshot, then press A to "
    "take it or B to close.",
    page=Param(int, 1, 4),
    row=Param(int, 1, 3),
    column=Param(int, 1, 10),
)
def bag_goto(hands, page, row, column):
    _goto(hands, page, row, column)
    return f"bag open, cursor on page {page} row {row} column {column}"


def _in_hand(hands, frame) -> str | None:
    """one: a single block in Magnet Rise. many: a quantity above 1. human: an
    item in the human form's hand. None: nothing."""
    count = hands.template("prompt_count1.png")
    if checks.prompt_score(frame, count) >= SEEN:
        return "one" if checks.prompt_tail_score(frame, count, 30) >= ONE else "many"
    return "human" if _prompt(hands, frame, "spit") else None


@routine(
    "Place a line of blocks: one in the cell in front, step one cell sideways, "
    "the next, and so on. direction e is screen right, w screen left. Needs an "
    "item in hand, the character facing away from the camera, quantity 1, and "
    "the camera square to the grid (a row of blocks looks level on screen). Sets "
    "the mid view. After every press it opens the bag to see whether the "
    "item's count went down, and repeats a press only when it did not, once. "
    "Called again at the end of a line, in the other direction, it puts the "
    "next layer on top (up to layer 2 from the ground; rise first for more).",
    direction=Param(str, choices=("e", "w")),
    count=Param(int, 1, 9),
)
def place_line(hands, direction, count):
    _pitch(hands, PITCH["mid"])
    placed = _line(hands, direction, count, _start_count(hands))
    return f"placed {placed} going {direction}; now in front of the last one"


class _InHand:
    """Where the item in hand sits in the bag, what it looks like there, and
    the picture of its count as last seen."""

    def __init__(self, page, cell, icon, mark) -> None:
        self.page, self.cell, self.icon, self.mark = page, cell, icon, mark


def _bag_cell(hands, step: str):
    _open_bag(hands)
    frame = hands.frame()
    page, cell = checks.bag_page(frame), checks.bag_cursor(frame)
    if page is None or cell is None:
        raise RoutineStopped("cannot read the bag page or cursor", step=step)
    return frame, page, cell


def _start_count(hands) -> _InHand:
    """With an item in hand: open the bag (its cursor is on that item),
    remember the cell, the item's picture and its count, and take it again."""
    if _in_hand(hands, hands.frame()) is None:
        raise RoutineStopped("nothing is in hand", step="start")
    frame, page, cell = _bag_cell(hands, "start")
    item = _InHand(
        page, cell, checks.cell_icon(frame, cell), checks.count_mark(frame, cell)
    )
    _retake(hands, "start")
    return item


def _retake(hands, step: str) -> None:
    hands.press("A")
    hands.wait(1000)
    if hands.context() == "bag":
        raise RoutineStopped("the item was not taken out again", step=step)


def _count_changed(hands, item: _InHand, step: str) -> bool:
    """Open the bag and say whether the item's count differs from the last
    look; then take the item again. A is pressed in the bag only on the same
    cell showing the same item: with the stack used up, the cursor could be
    on something else."""
    frame, page, cell = _bag_cell(hands, step)
    if (page, cell) != (item.page, item.cell) or not checks.same_icon(
        checks.cell_icon(frame, cell), item.icon
    ):
        raise RoutineStopped(
            "the item is no longer in its bag cell (the stack may be used up); "
            "the bag is left open, nothing was taken",
            step=step,
        )
    mark = checks.count_mark(frame, cell)
    changed = not checks.same_count(mark, item.mark)
    item.mark = mark
    _retake(hands, step)
    return changed


def _still(hands):
    """A frame taken once the picture has stopped moving: after a step the
    camera follows for a moment, and a change measured across that is not the
    block's."""
    last = hands.frame()
    for _ in range(8):
        hands.wait(250)
        now = hands.frame()
        if checks.changed_fraction(last, now) < 0.01:
            return now
        last = now
    return last


def _line(hands, direction: str, count: int, item: _InHand) -> int:
    """Place `count` blocks. Whether a press placed one is decided by the
    item's count in the bag, looked at after every press: the picture in front
    of the character misses blocks when the character is off the middle of the
    screen (it read 0.005 to 0.028 for blocks that were placed)."""
    dx = 1.0 if direction == "e" else -1.0
    placed = 0
    for block in range(1, count + 1):
        if block > 1:
            hands.combo("ZL", STEP_MS, stick=("L", dx, 0.0))
            hands.wait(500)
        for attempt in (1, 2):
            before = _still(hands)
            hand = _in_hand(hands, before)
            if hand != "one" and hand != "human":
                why = (
                    "the quantity is not 1: press DPAD_UP until the prompt reads 1"
                    if hand == "many"
                    else "nothing is in hand"
                )
                raise RoutineStopped(f"{why}; {placed} placed", step=f"block {block}")
            if _mode(hands, before):
                raise RoutineStopped(
                    "replace mode is on, A would swap the block under the "
                    "character: press RS until the prompt reads 變更模式：替換; "
                    f"{placed} placed",
                    step=f"block {block}",
                )
            hands.press("A")
            hands.wait(1300)
            change = checks.changed_fraction(before, hands.frame())
            counted = _count_changed(hands, item, f"block {block}")
            hands.log(
                routine="place_line",
                block=block,
                attempt=attempt,
                change=round(change, 3),
                counted=counted,
            )
            if counted:
                break
            # The count did not move: nothing was placed, a second press is safe.
        else:
            raise RoutineStopped(
                f"two presses placed nothing (the count in the bag did not change); "
                f"{placed} placed in this line. The cell may be out of reach at this height",
                step=f"block {block}",
            )
        placed += 1
    return placed


@routine(
    "Build a wall `width` wide and `layers` high in front of you, going east "
    "(screen right) for the first layer and back for the next, and so on. Same "
    "needs as place_line. Layers 1 and 2 work in human form and right after "
    "magnet_on; layers 3 and 4 need Magnet Rise and are placed after rising a "
    "step each (do not call `ground` between magnet_on and this). Ends in front "
    "of the west end for an even number of layers, the east end for an odd one.",
    width=Param(int, 1, 6),
    layers=Param(int, 1, 4),
)
def place_wall(hands, width, layers):
    if layers > 2 and hands.context() != "placing":
        raise RoutineStopped(
            "more than 2 layers needs Magnet Rise: magnet_on, take the block, call again",
            step="start",
        )
    _pitch(hands, PITCH["mid"])
    item = _start_count(hands)
    done = 0
    for layer in range(1, layers + 1):
        if layer > 2:
            _ascend(hands, 1)
        try:
            done += _line(hands, "e" if layer % 2 else "w", width, item)
        except RoutineStopped as stop:
            raise RoutineStopped(
                f"{stop}; {done} placed in the layers before",
                step=f"layer {layer}, {stop.step}",
            ) from None
    return f"wall {width} wide, {layers} high: {done} blocks placed"


@routine(
    "Transform with Magnet Rise: selects the move if needed and presses ZR. Ends "
    "in the placing context with nothing in hand."
)
def magnet_on(hands):
    context = hands.context()
    if context == "placing":
        return "already transformed"
    if context != "explore":
        raise RoutineStopped(f"needs the explore context, not {context}", step="start")
    if _prompt(hands, hands.frame(), "spit"):
        hands.press("R")
        hands.wait(700)
    label = hands.template("move_magnet.png")
    for _ in range(9):
        if checks.label_score(hands.frame(), label, checks.MOVE_LABEL) >= SEEN:
            break
        hands.press("DPAD_RIGHT")
        hands.wait(600)
    else:
        raise RoutineStopped(
            "Magnet Rise is not among the moves", step="select the move"
        )
    # A press right after another program left the gamepad is sometimes lost.
    for _ in range(2):
        # ZR uses whichever move is selected, and other moves break things.
        _press_if(
            hands,
            "ZR",
            lambda frame: checks.label_score(frame, label, checks.MOVE_LABEL) >= SEEN,
            "ZR",
            "the selected move was no longer Magnet Rise",
        )
        for _ in range(8):
            hands.wait(500)
            if hands.context() == "placing":
                # The picture changes before the game takes inputs again.
                hands.wait(1500)
                return "transformed; nothing in hand"
    raise RoutineStopped(
        "the transformation did not start (PP may be empty)", step="ZR"
    )


def _confirm_open(hands) -> bool:
    confirm = hands.template("confirm_untransform.png")
    return checks.label_score(hands.frame(), confirm, CONFIRM_ROI) >= SEEN


def _answer_confirm(hands) -> str:
    # The question was matched and the cursor starts on the first option.
    _press_if(
        hands,
        "A",
        lambda frame: (
            checks.label_score(
                frame, hands.template("confirm_untransform.png"), CONFIRM_ROI
            )
            >= SEEN
        ),
        "confirm",
        "the question about ending the transformation was no longer on screen",
        confirm="是 (要結束變身，恢復原來的樣子嗎？)",
    )
    # The change back takes between 1.5 and 3 s.
    for _ in range(10):
        hands.wait(500)
        if hands.context() == "explore":
            return "human form again"
    raise RoutineStopped("did not return to explore", step="confirm")


def _untransform(hands) -> str:
    if _confirm_open(hands):
        # Left open by an R that was not followed up, as when a run is stopped.
        return _answer_confirm(hands)
    context = hands.context()
    if context == "bag":
        hands.press("B")
        hands.wait(900)
        context = hands.context()
    if context != "placing":
        return f"not transformed (context {context})"
    if not _prompt(hands, hands.frame(), "untransform"):
        # Something is in hand: opening and closing the bag empties it.
        _open_bag(hands)
        hands.press("B")
        hands.wait(900)
        if not _prompt(hands, hands.frame(), "untransform"):
            raise RoutineStopped(
                "the prompt row does not offer to end the transformation; the "
                "character may overlap a block: step back one cell",
                step="R",
            )
    for _ in range(2):
        hands.press("R")
        hands.wait(900)
        if _confirm_open(hands):
            return _answer_confirm(hands)
    raise RoutineStopped("the confirmation box did not appear", step="R")


@routine(
    "End Magnet Rise: empties the hand if needed, R, confirms, ends in explore. "
    "The character may face another way afterwards: call face_away before the "
    "next placing or breaking."
)
def magnet_off(hands):
    return _untransform(hands)


def _in_placing(hands, step: str) -> None:
    context = hands.context()
    if context != "placing":
        raise RoutineStopped(
            f"needs Magnet Rise (the placing context), not {context}", step=step
        )


def _descend(hands) -> None:
    for press in range(1, 5):
        _in_placing(hands, f"descend {press}")
        hands.press("L", RISE_MS)
    hands.wait(300)


def _ascend(hands, steps: int) -> None:
    """Rise `steps` times, each one seen on the picture: a press that is lost,
    or a ceiling, would shift every layer aimed at afterwards."""
    for step in range(1, steps + 1):
        _in_placing(hands, f"rise {step}")
        before = _still(hands)
        hands.wait(250)
        calm = checks.changed_fraction(before, hands.frame(), HEIGHT_ROI, FAINT)
        hands.press("B", RISE_MS)
        hands.wait(400)
        after = hands.frame()
        change = checks.changed_fraction(before, after, HEIGHT_ROI)
        faint = checks.changed_fraction(before, after, HEIGHT_ROI, FAINT)
        hands.log(
            routine="rise",
            step=step,
            change=round(change, 3),
            faint=round(faint, 3),
            calm=round(calm, 3),
        )
        # By night a rise changes little strongly (0.009 and 0.037 were read)
        # but much faintly, 0.23 to 0.45 against 0.02 while hovering. The
        # faint reading counts only when hovering just before was calm on it.
        if change < RISEN and not (calm < CALM and faint >= FAINT_RISEN):
            raise RoutineStopped(
                f"the picture did not move when rising (change {change:.3f}); "
                f"{step - 1} steps risen. The height is not what was asked for",
                step=f"rise {step}",
            )
    hands.wait(300)


@routine("Magnet Rise: descend until the character is at ground level.")
def ground(hands):
    _descend(hands)
    return "at ground level"


@routine(
    "Magnet Rise: rise by `steps` (about 0.9 layer each), each step checked on "
    "the picture. Count from ground level: call `ground` first when the height "
    "matters.",
    steps=Param(int, 1, 8),
)
def rise(hands, steps):
    _ascend(hands, steps)
    return f"rose {steps} steps"


def _gate(hands, frame=None, tall: int = STANDING) -> tuple[bool, str]:
    """Whether Y may be pressed: the break prompt and an outline at least
    `tall` high are both seen. The default is a block that stands; a flat
    ground cell and a half-hidden outline are lower."""
    frame = hands.frame() if frame is None else frame
    if not _prompt(hands, frame, "break"):
        return False, (
            "no 'Y 破壞' prompt: nothing is targeted. Usual causes: the character "
            "does not face the block (the facing changes when Magnet Rise ends: "
            "call face_away), it is not in front of the block, the height is "
            "wrong, or a Pokémon beside you has the target ('A 交談' on screen)"
        )
    box = checks.outline(frame)
    if box is None:
        return (
            False,
            "the prompt is there but no outline is visible (hidden by the character?)",
        )
    if box[3] < tall:
        return (
            False,
            f"the outline is only {box[3]} px tall: a ground cell, or half hidden",
        )
    return True, f"outline {box}"


def _note(hands) -> bool:
    """Whether the pick-up note ('<item> x N', right edge) is on screen. Only
    its 'x' is matched: the name, the count and the scene behind it vary."""
    score = checks.label_score(
        hands.frame(), hands.template("note_x.png"), checks.NOTE_ROI
    )
    return score >= 0.7


def _break(hands, step: str, tall: int = STANDING) -> None:
    # A note from the break before lingers about 3 s and would pass for this one.
    for _ in range(30):
        if not _note(hands):
            break
        hands.wait(200)
    else:
        raise RoutineStopped("the note of the last pick-up does not go away", step=step)
    for attempt in (1, 2):
        ok, why = _gate(hands, tall=tall)
        hands.log(routine="break", step=step, gate=ok, why=why)
        if not ok:
            raise RoutineStopped(f"Y not pressed: {why}", step=step)
        try:
            _press_if(
                hands,
                "Y",
                lambda frame: _gate(hands, frame, tall)[0],
                step,
                "the outline or the prompt was gone when it was about to be sent",
            )
            break
        except RoutineStopped:
            # Nothing was sent. A flicker (a puff of smoke, the follower
            # passing) can hide the outline for a frame: judge once more.
            if attempt == 2:
                raise
            hands.wait(500)
    for _ in range(23):
        hands.wait(150)
        if _note(hands):
            return
    raise RoutineStopped(
        "Y was pressed but no pick-up note followed (with PP at zero the game "
        "refuses and shows a 'PP' note instead)",
        step=step,
    )


@routine(
    "Magnet Rise, nothing in hand: break the one thing the dashed outline is on. "
    "This and break_column / break_wall are the only way to press Y while "
    "transformed. Y is sent only when the break prompt and the outline are "
    "seen, and the pick-up note must follow. shape block: the outline of a "
    "standing block (use the side view for layer 1). shape low: also a low "
    "outline, for a wall decoration seen from one cell back; a flat ground "
    "cell has a low outline too, so look first and be sure the outline is on "
    "the decoration. It cannot tell your block from one that was there before.",
    shape=Param(str, choices=("block", "low")),
)
def break_front(hands, shape):
    _in_placing(hands, "start")
    _break(hands, "break", STANDING if shape == "block" else LOW)
    return "broke 1 and picked it up"


@routine(
    "Magnet Rise, nothing in hand: break `count` blocks of the column in front, "
    "top down. Rise above the top first. It turns the camera to the side view "
    "(only the column nearest the camera, the leftmost, shows its outline: work "
    "left to right), descends until an outline shows, breaks, descends a layer, "
    "repeats, and turns the camera back. Same checks as break_front.",
    count=Param(int, 1, 8),
)
def break_column(hands, count):
    _in_placing(hands, "start")
    # From behind, the character hides the lower half of the outline.
    hands.stick("R", 1.0, 0.0, YAW_MS)
    hands.wait(300)
    try:
        for block in range(1, count + 1):
            for _ in range(7):
                if _gate(hands)[0]:
                    break
                _in_placing(hands, f"block {block}")
                hands.press("L", 150)
                hands.wait(500)
            try:
                _break(hands, f"block {block}")
            except RoutineStopped as stop:
                raise RoutineStopped(
                    f"{stop}; {block - 1} broken", step=stop.step
                ) from None
            _in_placing(hands, f"block {block}")
            hands.press("L", RISE_MS)
            hands.wait(500)
    finally:
        hands.stick("R", -1.0, 0.0, YAW_MS)
    return f"broke {count}, top down"


@routine(
    "Magnet Rise, nothing in hand: take down a wall `width` wide and `layers` "
    "high. Start in front of its west (screen left) end, facing it; it goes "
    "column by column to the east with break_column and ends in front of the "
    "east end. If it stops, it says how many columns were finished.",
    width=Param(int, 1, 6),
    layers=Param(int, 1, 4),
)
def break_wall(hands, width, layers):
    for column in range(1, width + 1):
        if column > 1:
            hands.combo("ZL", STEP_MS, stick=("L", 1.0, 0.0))
            hands.wait(500)
        _descend(hands)
        _ascend(hands, layers + 1)
        try:
            break_column(hands, layers)
        except RoutineStopped as stop:
            raise RoutineStopped(
                f"{stop}; {column - 1} columns finished",
                step=f"column {column}, {stop.step}",
            ) from None
    return f"wall taken down: {width * layers} blocks"


class _Blocked(RoutineStopped):
    """A step that met something: the character is still on its cell."""


class _Misplaced(RoutineStopped):
    """A block that appeared on `cell`, where it is logged, not where it was
    meant."""

    def __init__(self, message: str, step: str, cell: tuple[int, int, int]):
        super().__init__(message, step=step)
        self.cell = cell


class _Place:
    """Where the character is, in cells from the origin (x east, y north),
    since `mark_origin`. Kept in memory only: a stopped run starts over."""

    def __init__(self) -> None:
        self.origin = None
        self.x = self.y = 0
        # How far the character stands from the middle of its cell.
        self.off = [0.0, 0.0]
        self.facing = "n"
        self.last = "nothing measured yet"


_place = _Place()
# The origin picture the active build log belongs to. An origin marked by
# anything else since is not the build's and is replaced from the log.
_site = {"origin": None}


def _form(hands, step: str) -> str:
    context = hands.context()
    if context == "placing":
        return "magnet"
    if context == "explore":
        return "human"
    raise RoutineStopped(f"needs explore or Magnet Rise, not {context}", step=step)


def _rest(hands):
    """A top-down picture taken once the camera has stopped following."""
    last = hands.frame()
    for _ in range(10):
        hands.wait(250)
        now = hands.frame()
        if checks.changed_fraction(last, now, position.GROUND) < 0.004:
            return now
        last = now
    return last


def _square(hands) -> tuple[float, int, int]:
    _top(hands)
    angle, edges = 0.0, 0
    for reading in range(1, SQUARE_ROUNDS + 1):
        got = position.tilt(_rest(hands))
        if got is None or got[1] < 2:
            # One edge can be a shadow; a second look after the picture settles.
            hands.wait(500)
            got = position.tilt(_rest(hands))
        if got is None or got[1] < 2:
            raise RoutineStopped(
                "too few straight edges in the top-down picture to square the "
                "camera; stand where a block or the border of the grass shows",
                step=f"reading {reading}",
            )
        angle, edges = got
        hands.log(routine="square", reading=reading, tilt=round(angle, 1), edges=edges)
        if abs(angle) < SQUARE:
            return angle, edges, reading
        # A positive tilt needs a push to x=+1. Full deflection turns about
        # 110 degrees a second and cannot do less than 2 to 4 degrees; 0.6
        # turns about half as fast.
        sign = 1.0 if angle > 0 else -1.0
        if abs(angle) > 6:
            hands.stick("R", sign, 0.0, int(min(400, abs(angle) * 9)))
        else:
            hands.stick("R", 0.6 * sign, 0.0, int(max(16, abs(angle) * 18)))
        hands.wait(400)
    raise RoutineStopped(
        f"the camera is still {angle:+.1f} degrees off after {SQUARE_ROUNDS} "
        f"readings ({edges} edges)",
        step=f"reading {SQUARE_ROUNDS}",
    )


@routine(
    "Turn the camera until the grid is level on screen, under the top-down "
    "view. Reads the straight edges of blocks, or the border of the grass. "
    "Call it when a row of blocks looks tilted, and after `view side`/`back` "
    "or break_column. Leaves the top-down view on."
)
def square(hands):
    _form(hands, "start")
    angle, edges, readings = _square(hands)
    return (
        f"camera square: {angle:+.1f} degrees from {edges} edges, {readings} readings"
    )


def _measure(hands, before, form: str, step: str):
    got = position.moved(before, _rest(hands), form)
    if got is None or got[2] < UNSURE:
        # A picture caught mid-effect does not match; look once more.
        hands.wait(600)
        got = position.moved(before, _rest(hands), form)
    if got is None:
        raise RoutineStopped(
            "the character was not found in the top-down picture; the position "
            f"is unknown from here ({_where()})",
            step=step,
        )
    if got[2] < UNSURE:
        raise RoutineStopped(
            f"the ground before and after does not match (match {got[2]:.2f}), so "
            "the move cannot be measured; the position is no longer known for "
            f"sure. The program still says {_where()}. Call check_position, or "
            "mark_origin again",
            step=step,
        )
    return got


def _step(hands, direction: str, form: str, step: str, loose: bool = False) -> None:
    """One ZL step, measured. On return the character is on the next cell's
    middle and `_place` says so; otherwise RoutineStopped, with `_place` left
    at what is known."""
    dx, dy = DIRECTIONS[direction]
    before = _rest(hands)
    hands.combo("ZL", CELL_MS, stick=("L", float(dx), float(dy)))
    hands.wait(300)
    east, north, sure = _measure(hands, before, form, step)
    want = (dx - _place.off[0], dy - _place.off[1])
    along = east * dx + north * dy
    _place.last = (
        f"step {direction} read ({east:+.2f}, {north:+.2f}) cells, match {sure:.2f}"
    )
    hands.log(
        routine="walk",
        step=step,
        direction=direction,
        east=round(east, 2),
        north=round(north, 2),
        sure=round(sure, 2),
        cell=[_place.x, _place.y],
    )
    if loose or (abs(east - want[0]) <= STEP_OFF and abs(north - want[1]) <= STEP_OFF):
        if loose and not 0.5 <= along <= 1.6:
            raise RoutineStopped(
                f"the step {direction} read {along:.2f} cell; that cell may be taken",
                step=step,
            )
        _place.x, _place.y, _place.off = _place.x + dx, _place.y + dy, [0.0, 0.0]
        return
    # Off the middle and away from what blocks it, the character first covers
    # that distance (0.45 cell read once): blocked is ending inside its cell.
    ended = (_place.off[0] + east) * dx + (_place.off[1] + north) * dy
    across = abs(east * dy) + abs(north * dx)
    if ended < BLOCKED and across <= STEP_OFF and sure >= BLOCKED_SURE:
        _place.off = [_place.off[0] + east, _place.off[1] + north]
        raise _Blocked(
            f"blocked: the step {direction} moved {along:.2f} cell. Still on "
            f"({_place.x}, {_place.y})",
            step=step,
        )
    raise RoutineStopped(
        f"the step {direction} read ({east:+.2f}, {north:+.2f}) cells with a match "
        f"of {sure:.2f}, where ({want[0]:+.2f}, {want[1]:+.2f}) was expected. The "
        f"position is no longer known for sure: the program still says "
        f"({_place.x}, {_place.y}). Call check_position, or mark_origin again",
        step=step,
    )


def _empty_hand(hands, form: str) -> None:
    """An item carried over the head hides half of the hair and moves the
    reading 0.24 cell: pictures that are compared are taken empty-handed."""
    if _in_hand(hands, hands.frame()) is None:
        return
    if form == "human":
        hands.press("R")
        hands.wait(700)
    else:
        # Opening the bag puts the item back.
        _open_bag(hands)
        hands.press("B")
        hands.wait(900)
    if _in_hand(hands, hands.frame()) is not None:
        raise RoutineStopped("the item in hand was not put away", step="empty the hand")


def _ready(hands, step: str) -> str:
    """The form, at ground level under the top-down camera."""
    form = _form(hands, step)
    if form == "magnet":
        # Risen, the form looks different from above and is not found.
        _descend(hands)
    _top(hands)
    # A step goes where the camera says east is: more than a few degrees off
    # and its reading no longer fits a cell.
    got = position.tilt(_rest(hands))
    if got is not None and got[1] >= 2 and abs(got[0]) > 3:
        _square(hands)
    return form


def _need_origin(step: str) -> None:
    if _place.origin is None:
        raise RoutineStopped("no origin yet: call mark_origin first", step=step)


def _where() -> str:
    return (
        f"cell ({_place.x}, {_place.y}), facing {_place.facing}, "
        f"{abs(_place.off[0]) + abs(_place.off[1]):.2f} cell off its middle"
    )


@routine(
    "Make the cell the character stands on the origin (0, 0) of a grid: x "
    "grows to the east (screen right under the top-down view), y to the north "
    "(screen up). Squares the camera, puts away what is in hand, turns the "
    "character north and steps one cell west and back to settle on the cell's "
    "middle (the cell to the west must be free). Call it once on open ground "
    "before walk_to; the position is forgotten when the run ends."
)
def mark_origin(hands):
    form = _ready(hands, "start")
    _empty_hand(hands, form)
    _square(hands)
    _place.origin, _place.off = None, [0.0, 0.0]
    # Two pushes: one turns the character a quarter turn at most.
    for step, direction in (("settle west", "w"), ("settle east", "e")):
        hands.stick("L", 0.0, 1.0, TURN_MS)
        hands.wait(400)
        _step(hands, direction, form, step, loose=True)
    _place.origin = _rest(hands)
    _place.x = _place.y = 0
    _place.off, _place.facing = [0.0, 0.0], "n"
    return "origin marked at (0, 0), facing n; x is east, y is north"


def _free_step(hands, direction: str, form: str, step: str) -> None:
    """A step onto open ground, sent once more when it did not move: seen
    twice (2026-12-05 and 2026-12-26), and it moved the next time."""
    try:
        _step(hands, direction, form, step)
    except _Blocked:
        _step(hands, direction, form, step)


def _walk(hands, x: int, y: int, first: str, form: str) -> int:
    legs = [("x", x - _place.x), ("y", y - _place.y)]
    if first == "y":
        legs.reverse()
    taken = 0
    for axis, cells in legs:
        direction = {"x": "ew", "y": "ns"}[axis][0 if cells > 0 else 1]
        for _ in range(abs(cells)):
            taken += 1
            _free_step(hands, direction, form, f"step {taken}")
    return taken


@routine(
    "Walk to cell (x, y) of the grid set by mark_origin, one measured cell at "
    "a time: first along `first` (x or y), then along the other axis. It does "
    "not go around anything: choose `first` so that the way is free, or walk "
    "in two calls. Every step is measured on the top-down picture; a step "
    "that is blocked or reads wrong stops it, and it says which cell it is "
    "on. The character keeps facing the same way. In Magnet Rise it descends "
    "to the ground first. Leaves the top-down view on.",
    x=Param(int, -20, 20),
    y=Param(int, -20, 20),
    first=Param(str, choices=("x", "y")),
)
def walk_to(hands, x, y, first):
    _need_origin("start")
    form = _ready(hands, "start")
    taken = _walk(hands, x, y, first, form)
    return f"on ({_place.x}, {_place.y}) after {taken} steps, facing {_place.facing}"


@routine(
    "Say which cell the program has the character on, which way it faces and "
    "what the last measurement read. Sends nothing."
)
def where(hands):
    _need_origin("start")
    return f"{_where()}; {_place.last}"


@routine(
    "Check the position against the picture taken by mark_origin: walks back "
    "to (0, 0) along x then y (through (-1, 0), which must be free), puts "
    "away what is in hand, and compares. Stops when the character is more "
    "than a quarter cell from where the origin was, saying how far."
)
def check_position(hands):
    _need_origin("start")
    form = _ready(hands, "start")
    _empty_hand(hands, form)
    # The same last step as when the origin picture was taken: the camera
    # then leaves the character at the same place on screen.
    _walk(hands, -1, 0, "x", form)
    _free_step(hands, "e", form, "last step")
    got = position.moved(_place.origin, _rest(hands), form)
    if got is None or got[2] < UNSURE:
        raise RoutineStopped(
            "the picture does not match the origin's any more (more than about "
            "3 cells away, or the ground has changed)",
            step="compare",
        )
    east, north, sure = got
    hands.log(
        routine="check_position",
        east=round(east, 2),
        north=round(north, 2),
        sure=round(sure, 2),
    )
    _place.last = (
        f"origin check read ({east:+.2f}, {north:+.2f}) cells, match {sure:.2f}"
    )
    if max(abs(east), abs(north)) >= ORIGIN_OFF:
        raise RoutineStopped(
            f"the character is ({east:+.2f}, {north:+.2f}) cells from the origin "
            "while the program has it on (0, 0): the grid has slipped. Take "
            "down what was built on it and mark_origin again",
            step="compare",
        )
    return f"position confirmed: ({east:+.2f}, {north:+.2f}) cell from the origin"


def _front(frame, form: str) -> str | None:
    """Magnet Rise only: the side the game's dashed target square is on."""
    box, at = checks.outline(frame), position.character(frame, form)
    if form != "magnet" or box is None or at is None:
        return None
    east = (box[0] + box[2] / 2 - at[0]) / position.CELL
    north = -(box[1] + box[3] / 2 - at[1]) / position.CELL
    if max(abs(east), abs(north)) < 0.3:
        return None
    if abs(east) > abs(north):
        return "e" if east > 0 else "w"
    return "n" if north > 0 else "s"


def _recentre(hands, form: str, avoid=()) -> None:
    """Back onto the middle of the cell: one step away and one back, first
    behind the character, then to either side. A turn slides the character
    up to 0.44 cell; left there, a block placed in front pushed it back out
    by an amount nothing here measures (seen 2026-12-05), and a second turn
    the same way would leave the cell. `avoid`: cells not to step into, as
    nothing stops a step under a block that floats on layer 3 and the
    top-down picture loses the character there (seen 2026-12-26)."""
    turned = "nesw"
    here = turned.index(_place.facing)
    for away in (
        turned[(here + 2) % 4],
        turned[(here + 1) % 4],
        turned[(here + 3) % 4],
    ):
        dx, dy = DIRECTIONS[away]
        if (_place.x + dx, _place.y + dy) in avoid:
            continue
        try:
            _step(hands, away, form, f"recentre {away}")
        except _Blocked:
            continue
        _step(hands, turned[(turned.index(away) + 2) % 4], form, "recentre back")
        return
    raise RoutineStopped(
        "no free cell behind or beside the character to step into and back; "
        f"it stands {_where()}",
        step="recentre",
    )


def _quarter(hands, direction: str, form: str, avoid=()) -> None:
    dx, dy = DIRECTIONS[direction]
    if max(abs(_place.off[0]), abs(_place.off[1])) > 0.05:
        _recentre(hands, form, avoid)
    before = _rest(hands)
    hands.stick("L", float(dx), float(dy), TURN_MS)
    hands.wait(400)
    east, north, sure = _measure(hands, before, form, f"turn {direction}")
    along, across = east * dx + north * dy, abs(east * dy) + abs(north * dx)
    _place.last = (
        f"turn {direction} slid ({east:+.2f}, {north:+.2f}) cells, match {sure:.2f}"
    )
    hands.log(
        routine="face", direction=direction, east=round(east, 2), north=round(north, 2)
    )
    _place.off = [_place.off[0] + east, _place.off[1] + north]
    if max(abs(_place.off[0]), abs(_place.off[1])) >= SLIDE[1] or across > 0.2:
        raise RoutineStopped(
            f"the turn moved the character ({east:+.2f}, {north:+.2f}) cells, out "
            "of its cell or sideways: the position is no longer known for sure. "
            "Call check_position, or mark_origin again",
            step=f"turn {direction}",
        )
    if along < SLIDE[0]:
        raise RoutineStopped(
            f"the push {direction} did not move the character ({along:+.2f} cell): "
            "something is in the way, and whether it turned is not known",
            step=f"turn {direction}",
        )
    _place.facing = direction


@routine(
    "Turn the character to face n, e, s or w of the grid, staying on its "
    "cell. A block is placed in, and Y breaks, the cell in front. A half turn "
    "is made as two quarter turns. The turn slides the character inside its "
    "cell, so it then steps one cell away (behind it, or to a side) and back "
    "to stand on the middle again: one of those cells must be free. It puts "
    "away what is in hand before it turns: take the item afterwards. In "
    "Magnet Rise the game's dashed target square is read afterwards to "
    "confirm the side.",
    direction=Param(str, choices=("n", "e", "s", "w")),
)
def face(hands, direction):
    _need_origin("start")
    form = _ready(hands, "start")
    turned = "nesw"
    apart = (turned.index(direction) - turned.index(_place.facing)) % 4
    if apart:
        # Carried over the head, an item hides a different part of the hair
        # after the turn, and the slide read (+0.07, +0.24) for a turn west.
        _empty_hand(hands, form)
    if apart == 2:
        _quarter(hands, turned[(turned.index(_place.facing) + 1) % 4], form)
    if apart:
        _quarter(hands, direction, form)
        _recentre(hands, form)
    seen = _front(_rest(hands), form)
    if seen is not None and seen != direction:
        raise RoutineStopped(
            f"the target square is to the {seen}, not the {direction}",
            step="confirm",
        )
    confirmed = "seen on the target square" if seen else "not confirmed on the picture"
    return f"facing {direction} on ({_place.x}, {_place.y}); {confirmed}"


def _label(hands, item: str):
    try:
        wanted = hands.template(f"bag/{item.encode().hex()}.png")
    except PackError:
        raise RoutineStopped(
            f"no label picture for {item}: cut one first "
            "(fixtures/pokopia/cut_templates.py label)",
            step="start",
        ) from None
    return (wanted.max(axis=2) > 127).astype("uint8")


@routine(
    "Take an item out of the bag by its name: opens the bag on `page`, moves "
    "the cursor cell by cell and reads the name label until it matches, then "
    "presses A. If the name is not on that page it closes the bag and, when "
    "something was in hand before, takes that again. Needs a label picture of "
    "the name (kept locally). Two stacks can carry one name: it takes the "
    "first.",
    item=Param(str),
    page=Param(int, 1, 4),
)
def take(hands, item, page):
    wanted = _label(hands, item)
    held = None
    if _in_hand(hands, hands.frame()) is not None:
        # Opened with an item in hand, the bag starts on that item.
        frame, held_page, held_cell = _bag_cell(hands, "open the bag")
        held = (held_page, held_cell, checks.bag_label(frame))
    for row in (1, 2, 3):
        for column in range(1, 11):
            try:
                _goto(hands, page, row, column)
            except RoutineStopped:
                # The cursor does not enter an empty cell: the row ends here.
                break
            label = checks.bag_label(hands.frame())
            if label is not None and checks.same_label(label, wanted):
                _press_if(
                    hands,
                    "A",
                    lambda frame: (
                        (seen := checks.bag_label(frame)) is not None
                        and checks.same_label(seen, wanted)
                    ),
                    "take",
                    "the label under the cursor was no longer that name",
                )
                hands.wait(1000)
                if hands.context() == "bag" or _in_hand(hands, hands.frame()) is None:
                    raise RoutineStopped("the item was not taken out", step="take")
                return f"{item} in hand, from page {page} row {row} column {column}"
    if held is not None and held[2] is not None:
        _goto(hands, held[0], *held[1])
        again = checks.bag_label(hands.frame())
        if again is not None and checks.same_label(again, held[2]):
            _retake(hands, "take the old item again")
            raise RoutineStopped(
                f"{item} is not on page {page}; what was in hand is in hand again",
                step="search",
            )
    for _ in range(3):
        if hands.context() != "bag":
            break
        hands.press("B")
        hands.wait(900)
    raise RoutineStopped(
        f"{item} is not on page {page}; the bag is closed, nothing is in hand",
        step="search",
    )


@routine("Put away what is in hand, in either form. Nothing in hand: nothing happens.")
def put_away(hands):
    form = _form(hands, "start")
    if _in_hand(hands, hands.frame()) is None:
        return "nothing was in hand"
    _empty_hand(hands, form)
    return "put away"


@routine(
    "Human form: eat 蘋野果 from the bag (page 1, first cell) until the game "
    "says PP is full, at most `most`. Reports how many times it ate.",
    most=Param(int, 1, 10),
)
def eat_berries(hands, most):
    if hands.context() not in ("explore", "bag"):
        raise RoutineStopped("needs the human form in explore", step="start")
    _goto(hands, 1, 1, 1)
    icon = hands.template("berry.png")
    x, y, w, h = BERRY_ROI
    cell = hands.frame()[y : y + h, x : x + w]
    if checks.cv2.matchTemplate(cell, icon, checks.cv2.TM_CCOEFF_NORMED).max() < 0.8:
        raise RoutineStopped(
            "the first cell of page 1 is not 蘋野果", step="find the berries"
        )
    hands.press("A")
    hands.wait(1000)
    if not _prompt(hands, hands.frame(), "eat"):
        raise RoutineStopped(
            "the prompt does not offer to eat", step="take the berries"
        )
    full = hands.template("note_pp_full.png")
    eaten, is_full = 0, False
    while eaten < most and not is_full:
        # Checked before every press: with the berries gone, A would act on
        # whatever is in front of the character.
        if not _prompt(hands, hands.frame(), "eat"):
            raise RoutineStopped(
                f"the prompt no longer offers to eat; ate {eaten} times. The "
                "berries may have run out",
                step=f"berry {eaten + 1}",
            )
        _press_if(
            hands,
            "A",
            lambda frame: _prompt(hands, frame, "eat"),
            f"berry {eaten + 1}",
            f"the eat prompt was gone when it was about to be sent; ate {eaten} times",
        )
        eaten += 1
        for _ in range(11):
            hands.wait(150)
            if checks.label_score(hands.frame(), full, NOTE_PP_ROI) >= SEEN:
                is_full = True
        hands.wait(200)
    hands.press("R")
    hands.wait(800)
    return f"ate {eaten} times; PP full: {'yes' if is_full else 'not seen'}"


@routine(
    "Bring the game to a state it can be left in: closes the bag, leaves "
    "replace mode when the prompt shows it, ends Magnet Rise, puts away what "
    "the human form holds. Run by the program when a run ends."
)
def leave(hands):
    done = []
    for _ in range(3):
        if hands.context() != "bag":
            break
        hands.press("B")
        hands.wait(900)
        done.append("closed the bag")
    if hands.context() == "bag":
        raise RoutineStopped("the bag does not close", step="close the bag")
    if hands.context() == "placing" and _mode(hands, hands.frame()):
        # It outlasts the form: the next A in Magnet Rise would swap a block.
        _set_mode(hands, False, "leave")
        done.append("left replace mode")
    if hands.context() == "placing" or _confirm_open(hands):
        done.append(_untransform(hands))
    if hands.context() == "explore" and _prompt(hands, hands.frame(), "spit"):
        hands.press("R")
        hands.wait(700)
        done.append("put the item away")
    context = hands.context()
    if context != "explore":
        raise RoutineStopped(
            f"could not bring the game back to explore; it is in {context}",
            step="check",
        )
    return "; ".join(dict.fromkeys(done)) or "nothing to do"


# --- Building from a blueprint and taking it down again -----------------------
# Every number below was measured on the console on 2026-12-05
# (docs/DEVELOPMENT.md, "Plan D measurements").

GROUND = plans.GROUND
_T, _G = "時尚石頭地磚", "草原的草皮"
# (block, what is under it) pairs whose appearing shows in the top-down picture.
SEEN_ON = {(_T, GROUND), (_G, _T), (_T, _G)}
FACINGS = ("n", "e", "s", "w")
_BACK = {"n": "s", "s": "n", "e": "w", "w": "e"}
REACH = 3
# Above REACH a block goes on in Magnet Rise: the rises of RISE_MS from the
# ground that put it on a column of 3 and of 4 (2026-12-26, 3 blocks each).
RISES = {4: 3, 5: 5}
# What a ground cell was seen to be made of: the kinds a replaced cell is
# looked for under in the bag. Sand path only (2026-12-26, 3 cells).
GROUND = ("普通的土",)
# A piece is put down and picked up with the camera here (2026-12-26, 12 times).
PIECE_PITCH = 350
# The count of a piece before the press that puts it down or picks it up.
PIECE_COUNT = "piece-count.png"
# The view from the stand before a piece is put down.
PIECE_BEFORE = "piece-before.png"
PLACE_PITCH = {1: 650, 2: 650, 3: 1350}
# Human form, nothing under the cell down to the ground and a block of its
# layer beside it: the pitch that puts the preview on that layer (2026-12-26).
FLOAT_PITCH = {2: 1200, 3: 1350}
# A column whose lowest block is above this layer does not stop the human
# form: a push at it slides, and a step goes under it and out of sight.
STOPS = 2
# Magnet Rise from the ground up in rises of SCAN_MS: a block floating alone
# on layer 2 showed the break prompt at rise 2 or 3, on layer 3 at rise 6 to 8
# (2026-12-26). The set aims of AIM miss such a block.
SCAN_MS = 100
SCAN_RISES = 16
# The rises at which a scan first meets a block of each layer when nothing
# of the column is lower: 0 on the ground (4 scans), 2 or 3 on layer 2 (9),
# 6 on layer 3 (7), 9 or 10 on layer 4 (3), 13 on layer 5 (3). A block of
# layer 3 keeps the prompt up to rise 8, so 8 is no layer's.
SCAN_AT = {1: (0, 1), 2: (2, 4), 3: (5, 7), 4: (9, 10), 5: (12, 14)}
# Magnet Rise, from ground level: rises and pitch that target each layer of
# the column in front. Layer 4 is aimed at only to see that it is empty.
AIM = {1: (1, 350), 2: (2, 650), 3: (3, 650), 4: (4, 650)}
# The camera turn (right stick x) under which those aims were measured.
YAW = {"n": 1.0, "s": 1.0, "e": 0.0, "w": 0.0}
LANDED_OFF = 0.5
PUSH_SLIDE = 0.2
STAND_SLIDE = 0.4
OFF_CENTRE = 0.05
PP_LOW = 0.3
PP_ROI = (1570, 820, 310, 100)
PP_FULL = 4640
PP_FOOD = ("原味沙拉", 1)
BLOCK_PAGES = (4, 3, 2, 1)
ACTIVE = Path("runs") / "build" / "active"
_NAME = re.compile(r"[A-Za-z0-9_-]+")


class _Log:
    """The record of a build, one JSON line per event, each on disk before
    the next input is sent: what is taken down is what this file names."""

    def __init__(self, folder: Path) -> None:
        self.folder = folder
        self.path = folder / "log.jsonl"

    def events(self) -> list[dict]:
        if not self.path.is_file():
            return []
        lines = self.path.read_text(encoding="utf-8").splitlines()
        return [json.loads(line) for line in lines if line.strip()]

    def write(self, event: str, **fields) -> None:
        self.folder.mkdir(parents=True, exist_ok=True)
        line = {"event": event, "at": [_place.x, _place.y], "facing": _place.facing}
        line.update(fields)
        with self.path.open("a", encoding="utf-8") as out:
            out.write(json.dumps(line, ensure_ascii=False) + "\n")
            out.flush()
            os.fsync(out.fileno())

    def picture(self, name: str, frame) -> str:
        self.folder.mkdir(parents=True, exist_ok=True)
        path = self.folder / name
        # Some of these say after a restart what became of a press: on disk
        # before the log line that relies on them.
        if not checks.cv2.imwrite(str(path), frame):
            raise RoutineStopped(f"could not write {path}", step="picture")
        with open(path, "rb+") as file:
            os.fsync(file.fileno())
        return str(path)


def _blueprint(name: str):
    if not _NAME.fullmatch(name):
        raise RoutineStopped(
            "a blueprint is named by letters, digits, - and _ only", step="read"
        )
    for folder in (
        Path(__file__).with_name("blueprints"),
        Path("fixtures/pokopia/blueprints"),
    ):
        path = folder / f"{name}.yaml"
        if path.is_file():
            break
    else:
        raise RoutineStopped(f"no blueprint named {name}", step="read")
    try:
        parsed, errors = blueprints.parse(blueprints._read(path))
    except ValueError as exc:
        raise RoutineStopped(str(exc), step="read") from None
    if errors:
        raise RoutineStopped(
            f"the blueprint has errors: {'; '.join(errors[:5])}", step="read"
        )
    return parsed


def _heights(placed) -> dict:
    found: dict = {}
    for x, y, _ in placed:
        found[(x, y)] = found.get((x, y), 0) + 1
    return found


def _go(hands, goal, heights, area, log, avoid=()) -> None:
    """Walk to `goal` in the human form around what stands on the site, one
    measured step at a time, each written down."""
    way = plans.path((_place.x, _place.y), tuple(goal), heights, area, tuple(avoid))
    if way is None:
        raise RoutineStopped(
            f"no free way from ({_place.x}, {_place.y}) to {tuple(goal)}", step="walk"
        )
    for number, direction in enumerate(way, 1):
        try:
            _step(hands, direction, "human", f"walk {number}")
        except _Blocked:
            # Seen once on 2026-12-05: a step onto open ground that did not
            # move, and did the next time. A blocked step leaves the
            # character on its cell, so it can be sent again.
            log.write("blocked", toward=direction)
            _step(hands, direction, "human", f"walk {number} again")
        log.write("step")


def _push(hands, direction: str) -> None:
    """Turn toward a cell that holds a block: the block stops the slide that
    `face` measures, so the push is only required not to move the character."""
    dx, dy = DIRECTIONS[direction]
    for push in (1, 2):
        before = _rest(hands)
        hands.stick("L", float(dx), float(dy), TURN_MS)
        hands.wait(400)
        east, north, _ = _measure(hands, before, "human", f"push {direction}")
        hands.log(
            routine="push",
            direction=direction,
            east=round(east, 2),
            north=round(north, 2),
        )
        _place.off = [_place.off[0] + east, _place.off[1] + north]
        if max(abs(east), abs(north)) > PUSH_SLIDE:
            raise RoutineStopped(
                f"the push {direction} moved the character ({east:+.2f}, {north:+.2f}) "
                "cells: the cell in front does not hold the block it should",
                step=f"push {push}",
            )
    _place.facing = direction


def _nudge(hands, direction: str) -> None:
    """Turn a quarter toward a cell that holds a piece. A piece can be
    narrower than its cell: a second push, as `_push` sends it, went 0.45 cell
    into the gap before a bench (2026-12-26). One push turns; how far it slid
    is remembered for the next step."""
    dx, dy = DIRECTIONS[direction]
    before = _rest(hands)
    hands.stick("L", float(dx), float(dy), TURN_MS)
    hands.wait(400)
    east, north, _ = _measure(hands, before, "human", f"nudge {direction}")
    hands.log(
        routine="nudge", direction=direction, east=round(east, 2), north=round(north, 2)
    )
    _place.off = [_place.off[0] + east, _place.off[1] + north]
    if max(abs(_place.off[0]), abs(_place.off[1])) >= SLIDE[1]:
        raise RoutineStopped(
            f"the push {direction} moved the character ({east:+.2f}, {north:+.2f}) "
            "cells: the cell in front does not hold the piece it should",
            step=f"nudge {direction}",
        )
    _place.facing = direction


def _turn(hands, direction: str, heights, over=(), soft=()) -> None:
    """Face `direction` in the human form, by quarter turns: a slide measured
    toward open ground, a push toward a block, a single one toward a piece
    (the cells in `soft`). The columns in `over` hold a
    block that does not stop a push: toward them it is a slide too, and no
    step is taken into them."""
    turned = "nesw"
    apart = (turned.index(direction) - turned.index(_place.facing)) % 4
    if not apart:
        return
    _empty_hand(hands, "human")
    quarters = [direction]
    if apart == 2:
        quarters.insert(0, turned[(turned.index(_place.facing) + 1) % 4])
    slid = False
    for quarter in quarters:
        dx, dy = DIRECTIONS[quarter]
        front = (_place.x + dx, _place.y + dy)
        if front in soft:
            _nudge(hands, quarter)
            # Against a bench its pick-up prompt was not offered, on the
            # middle of the cell it was. A step there and back keeps the facing.
            _recentre(hands, "human", {c for c, h in heights.items() if h})
        elif heights.get(front, 0) and front not in over:
            _push(hands, quarter)
        else:
            _quarter(hands, quarter, "human", over)
            slid = True
    if slid:
        _recentre(hands, "human", over)


def _probe(hands, direction: str) -> bool:
    """Whether the cell in front is free: one step at it, and back if it was."""
    turned = "nesw"
    try:
        _step(hands, direction, "human", f"probe {direction}")
    except _Blocked:
        return False
    _step(hands, turned[(turned.index(direction) + 2) % 4], "human", "probe back")
    return True


def _centre(hands, facing: str, heights, area) -> None:
    """A step at a block ends up to a quarter cell toward it: step into a
    free neighbour and back, which ends on the middle of the cell."""
    back = {"n": "s", "s": "n", "e": "w", "w": "e"}
    for away in (back[facing], *(d for d in "nesw" if d not in (facing, back[facing]))):
        dx, dy = DIRECTIONS[away]
        there = (_place.x + dx, _place.y + dy)
        if heights.get(there, 0) or not plans.inside(there, area):
            continue
        _step(hands, away, "human", f"centre {away}")
        _step(hands, back[away], "human", "centre back")
        return


def _find_all(hands, items) -> dict[str, tuple]:
    """The first stack of each of `items`, from one pass over the bag:
    ((page, row, column), the picture of its count). Raises when one is
    missing; otherwise the bag is left open."""
    wanted = {item: _label(hands, item) for item in items}
    found: dict[str, tuple] = {}
    for page in BLOCK_PAGES:
        for row in (1, 2, 3):
            for column in range(1, 11):
                if len(found) == len(wanted):
                    return found
                try:
                    _goto(hands, page, row, column)
                except RoutineStopped:
                    break
                frame = hands.frame()
                label = checks.bag_label(frame)
                if label is None:
                    continue
                for item, lettering in wanted.items():
                    if item not in found and checks.same_label(label, lettering):
                        mark = checks.count_mark(frame, (row, column))
                        found[item] = ((page, row, column), mark)
                        break
    missing = [item for item in wanted if item not in found]
    if missing:
        _close_bag(hands)
        raise RoutineStopped(f"{', '.join(missing)} is not in the bag", step="search")
    return found


def _find(hands, item: str) -> tuple[int, int, int]:
    """The bag page, row and column of the first stack named `item`."""
    return _find_all(hands, [item])[item][0]


def _close_bag(hands) -> None:
    for _ in range(3):
        if hands.context() != "bag":
            return
        hands.press("B")
        hands.wait(900)


def _camera_ref(hands, log):
    """Keep a top-down picture of the cell the camera is about to be turned
    on, to tell afterwards how it lies."""
    _top(hands)
    frame = _rest(hands)
    log.picture("camera.png", frame)
    log.write("camera_ref")
    return frame


def _yaw(hands, log, right: float, turned: int) -> None:
    """Turn the camera a quarter (right > 0) and write down how many quarters
    to the right it then stands, before the push when turning away from
    square and after it when turning back. A process that dies in between
    leaves the camera turned, and every direction after that is a quarter
    off (2026-12-05: this is how the kill trials lost the origin)."""
    if turned:
        log.write("camera", turned=turned)
    hands.stick("R", right, 0.0, YAW_MS)
    hands.wait(400)
    if not turned:
        log.write("camera", turned=0)


def _restore_camera(hands, log) -> None:
    """In a new process: turn the camera back by as many quarters as the log
    says it was left turned. Where the kept picture was taken on this cell
    and the ground tells the sides apart, the picture decides instead."""
    events = log.events()
    turned, kept_at, moved_at = 0, -1, -1
    for index, line in enumerate(events):
        if line["event"] == "camera":
            turned = line["turned"]
        elif line["event"] == "camera_ref":
            kept_at = index
        elif line["event"] == "step":
            moved_at = index
    kept = None
    if kept_at > moved_at:
        kept = checks.cv2.imread(str(log.folder / "camera.png"))
    for attempt in (1, 2):
        _square(hands)
        seen = None
        if kept is not None:
            _top(hands)
            seen = position.quarter(kept, _rest(hands))
        hands.log(routine="restore camera", logged=turned, seen=seen)
        if seen is not None:
            if seen == 0 and turned:
                # Or the next restart, with no picture to go by, would turn
                # a square camera by the stale count.
                log.write("camera", turned=0, seen=0)
            turned = seen
        if not turned:
            return
        if attempt == 2:
            break
        for _ in range(1 if turned == 3 else turned):
            hands.stick("R", 1.0 if turned == 3 else -1.0, 0.0, YAW_MS)
            hands.wait(600)
        log.write("camera", turned=0, restored=turned)
        if kept is None:
            _square(hands)
            return
        turned = 0
    raise RoutineStopped(
        "the camera could not be turned back to how it was. Nothing was broken",
        step="restart",
    )


def _photo_stands(width: int, depth: int) -> list[tuple[str, tuple[int, int]]]:
    """Where the top-down pictures are taken from: beside the middle of the
    east side, and for a wide footprint the west side too. From the south
    the top of a third layer in the back row is cut off by the screen."""
    y = plans.BASE[1] + depth // 2
    stands = [("east", (plans.BASE[0] + width, y))]
    if width > 3:
        stands.append(("west", (plans.BASE[0] - 1, y)))
    return stands


def _photos(hands, log, name: str, width, depth, heights, area) -> list[str]:
    _empty_hand(hands, "human")
    saved = []
    for side, stand in _photo_stands(width, depth):
        _go(hands, stand, heights, area, log)
        _top(hands)
        saved.append(log.picture(f"{name}-{side}.png", _rest(hands)))
    return saved


def _origin_check(hands, log, heights, area) -> str:
    _go(hands, (0, 0), heights, area, log)
    return check_position(hands)


def _place_one(hands, log, job, held, heights, over) -> None:
    """One block, written down before A is sent. Returns when it is counted
    and seen on its cell; anything else stops, with the log saying what is
    known. The picture shows the cell, not the layer: a floating block is
    taken to be on the layer its pitch was measured for."""
    x, y, layer = job.cell
    dx, dy = DIRECTIONS[job.facing]
    step = f"cell {job.cell}"
    pitch = FLOAT_PITCH[layer] if job.floating else PLACE_PITCH[layer]
    for attempt in (1, 2):
        # The camera looks straight down here: every way into this loop ends
        # on `_top`, so the pitch is set from there without going up first.
        before = _rest(hands)
        if _in_hand(hands, before) != "human":
            raise RoutineStopped("the block is no longer in hand", step=step)
        log.write("placing", cell=list(job.cell), item=job.item, stand=list(job.stand))
        hands.stick("R", 0.0, 1.0, pitch)
        hands.wait(400)
        _press_if(
            hands,
            "A",
            lambda frame: _in_hand(hands, frame) == "human",
            step,
            "nothing was in hand when A was about to be sent",
        )
        hands.wait(1300)
        try:
            counted = _count_changed(hands, held, step)
        except RoutineStopped as stop:
            _close_bag(hands)
            raise RoutineStopped(
                f"{stop} Stopped at {step}: whether it was placed is not known; the "
                "bag is closed",
                step=step,
            ) from None
        _top(hands)
        seen = position.landed(before, _rest(hands), "human", layer)
        hands.log(
            routine="build",
            cell=list(job.cell),
            attempt=attempt,
            counted=counted,
            seen=None if seen is None else [round(seen[0], 2), round(seen[1], 2)],
        )
        if counted and seen is not None:
            off = max(abs(seen[0] - dx), abs(seen[1] - dy))
            if off < LANDED_OFF:
                log.write("placed", cell=list(job.cell), item=job.item)
                heights[(x, y)] = layer
                if job.floating and layer > STOPS:
                    over.add((x, y))
                return
            there = (_place.x + round(seen[0]), _place.y + round(seen[1]))
            wrong = [there[0], there[1], heights.get(there, 0) + 1]
            if job.floating:
                # Which layer it hangs on there is not known: logged no lower
                # than it was aimed, so that teardown searches that column
                # from the ground up.
                wrong[2] = max(wrong[2], layer)
                log.write("placed", cell=wrong, item=job.item, meant=list(job.cell))
                if not heights.get(there, 0) and wrong[2] > STOPS:
                    over.add(there)
                heights[there] = wrong[2]
                raise RoutineStopped(
                    f"the floating block for {job.cell} appeared over "
                    f"{there}; it is logged there. Call teardown",
                    step=step,
                )
            log.write("placed", cell=wrong, item=job.item, meant=list(job.cell))
            heights[there] = wrong[2]
            raise _Misplaced(
                f"the block for {job.cell} appeared on {tuple(wrong)}; it is logged "
                "there. Call teardown",
                step,
                tuple(wrong),
            )
        if not counted and seen is None:
            log.write("not_placed", cell=list(job.cell), attempt=attempt)
            continue
        raise RoutineStopped(
            f"the count {'changed' if counted else 'did not change'} but the picture "
            f"{'shows nothing new' if seen is None else 'shows a new block'}: whether "
            f"{job.cell} holds a block is not known. Call teardown",
            step=step,
        )
    raise RoutineStopped(
        f"two presses placed nothing on {job.cell}. Call teardown", step=step
    )


def _leave_form(hands, log=None) -> None:
    """After a stop in Magnet Rise, for `teardown`, which starts from the
    human form: the bag closed, the ordinary mode, down on the ground and
    changed back. Each is tried whatever became of the one before, and a stop
    in here is dropped: the one that led here is the one to report."""

    def ordinary(hands) -> None:
        if hands.context() != "placing":
            return
        mode = _mode(hands, hands.frame())
        if mode:
            _set_mode(hands, False, "stop")
        if mode is not None and log is not None:
            log.write("mode", replace=False)

    def land(hands) -> None:
        if hands.context() == "placing":
            # One `_descend` is four layers down.
            for _ in range(2):
                _descend(hands)

    for stage in (_close_bag, ordinary, land, _untransform):
        try:
            stage(hands)
        except RoutineStopped:
            continue


# Where an item was last found in the bag: tried first, and believed only
# when the name label there still reads the item.
_stacks: dict = {}


def _stack(hands, item: str):
    """Where `item` sits in the bag, the picture of its count and that of
    the item with the cursor on it: ((page, row, column), mark, icon), or
    None when the bag has none. Leaves the bag closed."""
    wanted = _label(hands, item)
    found = None
    if item in _stacks:
        _goto(hands, *_stacks[item])
        label = checks.bag_label(hands.frame())
        if label is not None and checks.same_label(label, wanted):
            found = _stacks[item]
    if found is None:
        try:
            found = _stacks[item] = _find(hands, item)
        except RoutineStopped:
            _stacks.pop(item, None)
            return None
    frame, cell = hands.frame(), tuple(found[1:])
    mark, icon = checks.count_mark(frame, cell), checks.cell_icon(frame, cell)
    _close_bag(hands)
    return tuple(found), mark, icon


def _same_stack(one, other) -> bool:
    if one is None or other is None:
        return one is other
    return one[0] == other[0] and checks.same_count(one[1], other[1])


def _hold_any(hands, kinds) -> str:
    """Either form: take a block of the first of `kinds` the bag has."""
    for kind in kinds:
        found = _stack(hands, kind)
        if found is not None:
            take(hands, kind, found[0][0])
            return kind
    raise RoutineStopped(
        f"the bag has none of {', '.join(kinds)} to take in hand", step="take"
    )


# Ground cells replaced in one change of form. A cell takes about 20 s and a
# full gauge lasts at least 6 minutes of Magnet Rise (2026-12-26).
RUN = 12
# What the gauge needs to hold for each of them, on top of PP_LOW.
PP_CELL = 0.05


def _glance(hands, marks) -> dict | None:
    """An item of `marks` in hand: the counts of all of them read off one
    look at the bag, and the item taken again. None, with the bag left open
    and nothing in hand, when one look does not tell: a kind the bag did not
    have, one on another page, or a cell that no longer shows its item."""
    if any(seen is None for seen in marks.values()):
        return None
    frame, page, cell = _bag_cell(hands, "count")
    held = next(iter(marks.values()))
    if (page, *cell) != held[0]:
        return None
    now = {}
    for kind, (at, _, icon) in marks.items():
        if at[0] != page or not checks.same_icon(checks.cell_icon(frame, at[1:]), icon):
            return None
        now[kind] = (at, checks.count_mark(frame, at[1:]), icon)
    _retake(hands, "count")
    return now


def _pictured(hands, marks) -> dict:
    """An item in hand: `marks` with the pictures as one look at the bag
    shows them, for `_glance` to compare with. The cell under the cursor is
    lit, and a picture taken with the cursor on it is not alike (5.8 grey
    levels against 0.7 at most, 2026-12-26)."""
    frame, page, _ = _bag_cell(hands, "count")
    seen = {
        kind: (at_mark[0], at_mark[1], checks.cell_icon(frame, at_mark[0][1:]))
        if at_mark is not None and at_mark[0][0] == page
        else at_mark
        for kind, at_mark in marks.items()
    }
    _retake(hands, "count")
    return seen


def _counts(hands, kinds) -> dict:
    """Where each kind sits in the bag, its count and its picture, looked up
    one by one; None for a kind the bag has none of. Nothing is in hand
    afterwards."""
    _close_bag(hands)
    return {kind: _stack(hands, kind) for kind in kinds}


def _keep_counts(log, marks) -> None:
    """For a run that is cut off after A: these say what A did."""
    for kind, seen in marks.items():
        name = f"swap-{kind.encode().hex()}.png"
        if seen is None:
            (log.folder / name).unlink(missing_ok=True)
        else:
            log.picture(name, seen[1] * 255)


def _swaps(hands, log, spots, item: str, expect, events) -> None:
    """Human form, on the first of `spots`, each beside the one before: the
    ground cells under the character become `item` one after the other, by
    Magnet Rise in replace mode and in one change of form. What came out is
    the kind of `expect` whose bag count changed. `events` names the log
    lines written before each A and after the swap is confirmed by the
    pick-up note and both counts. Ends in the human form on the last of them,
    the facing not known; the mode is ordinary again."""
    step = f"ground {tuple(spots[0])}"
    if _in_hand(hands, hands.frame()) is not None:
        put_away(hands)
    if _pp(_camera_ref(hands, log)) < PP_LOW + PP_CELL * len(spots):
        _eat(hands, *PP_FOOD, 1)
    marks = _counts(hands, (item, *expect))
    if marks[item] is None:
        raise RoutineStopped(f"{item} is not in the bag", step=step)
    magnet_on(hands)
    _place.facing = None
    try:
        _square(hands)
        take(hands, item, marks[item][0][0])
        marks = _pictured(hands, marks)
        _descend(hands)
        for number, spot in enumerate(spots):
            step = f"ground {tuple(spot)}"
            if number:
                _top(hands)
                last = spots[number - 1]
                way = (spot[0] - last[0], spot[1] - last[1])
                direction = next(d for d, by in DIRECTIONS.items() if by == way)
                _step(hands, direction, "carrying", step)
                log.write("step")
            marks = _swap(hands, log, spot, item, marks, events)
            if _in_hand(hands, hands.frame()) is None:
                # The last of the stack went into the ground. The mode prompt
                # is there only with a block: what came out is one.
                if number + 1 < len(spots):
                    _hold_any(hands, expect)
                    raise RoutineStopped(
                        f"{item} is used up after {tuple(spot)}. Call teardown",
                        step=step,
                    )
                _hold_any(hands, expect)
        _set_mode(hands, False, step)
        log.write("mode", replace=False)
        _descend(hands)
        _top(hands)
        here = _rest(hands)
    except RoutineStopped:
        _leave_form(hands, log)
        raise
    _change_back(hands, here, step, "carrying")
    _place.facing = None


def _swap(hands, log, spot, item: str, marks, events) -> dict:
    """Magnet Rise over `spot`, at ground level, `item` in hand: one cell of
    `_swaps`. Returns the counts after it."""
    before_a, after_swap = events
    cell = [spot[0], spot[1], 0]
    step = f"ground {tuple(spot)}"
    for attempt in (1, 2):
        _keep_counts(log, marks)
        _pitch(hands, PITCH["build"])
        if not _mode(hands, hands.frame()):
            # Written before RS: the mode outlasts the run, and a run that
            # ends before the line that takes it back leaves it to `teardown`.
            log.write("mode", replace=True)
            _set_mode(hands, True, step)
        for _ in range(30):
            if not _note(hands):
                break
            hands.wait(200)
        log.write(before_a, cell=cell, item=item)
        _press_if(
            hands,
            "A",
            lambda frame: _in_hand(hands, frame) == "one" and _mode(hands, frame),
            step,
            "no single block in replace mode was in hand when A was about to be sent",
        )
        noted = False
        for _ in range(27):
            hands.wait(150)
            if _note(hands):
                noted = True
                break
        hands.wait(900)
        now = _glance(hands, marks)
        glanced = now is not None
        if now is None:
            now = _counts(hands, marks)
            if now[item] is not None:
                take(hands, item, now[item][0][0])
                now = _pictured(hands, now)
        changed = [kind for kind in marks if not _same_stack(marks[kind], now[kind])]
        counted = item in changed
        came = [kind for kind in changed if kind != item]
        hands.log(
            routine="swap",
            cell=cell,
            attempt=attempt,
            noted=noted,
            counted=counted,
            came=came,
            glanced=glanced,
        )
        if noted and counted and len(came) == 1:
            log.write(after_swap, cell=cell, item=item, was=came[0])
            return now
        if not noted and not counted and not came:
            log.write("not_replaced", cell=cell, attempt=attempt)
            continue
        raise RoutineStopped(
            f"{step}: the pick-up note {'came' if noted else 'did not come'}, the "
            f"count of {item} {'changed' if counted else 'did not change'}, and of "
            f"the kinds a ground cell is known to be made of {came or 'none'} "
            "changed: what lies there is not known. Call teardown",
            step=step,
        )
    raise RoutineStopped(
        f"two presses replaced nothing on {tuple(spot)}. Call teardown", step=step
    )


def _mode_off(hands, log, kinds) -> None:
    """Human form: leave replace mode, which a run that ended inside a swap
    can have left on. The prompt that tells the mode is there only with a
    block in hand in Magnet Rise, any of `kinds` the bag still has. Ends in
    the human form, the facing not known."""
    here = _camera_ref(hands, log)
    magnet_on(hands)
    try:
        _hold_any(hands, kinds)
        _set_mode(hands, False, "mode")
        log.write("mode", replace=False)
        _descend(hands)
    except RoutineStopped:
        _leave_form(hands)
        raise
    _change_back(hands, here, "mode")
    _place.facing = None


def _refacing(hands, heights, over=()) -> None:
    """Human form on open ground, the facing not known (a swap of the ground
    leaves any): a half turn made as two quarters ends on north whatever the
    facing was."""
    _place.facing = "s"
    _turn(hands, "n", heights, over)


def _place_high(hands, log, job, page: int, heights, over) -> None:
    """One block above REACH, in Magnet Rise from the ground. Changing form
    empties the hand both ways: the item is taken after the change, and the
    picture the block is seen in is taken after the change back. Returns in
    the human form, facing the column, when the block is counted and seen on
    its cell; anything else stops, in the human form where it can, with the
    log saying what is known."""
    x, y, layer = job.cell
    dx, dy = DIRECTIONS[job.facing]
    step = f"cell {job.cell}"
    for attempt in (1, 2):
        if _in_hand(hands, hands.frame()) is not None:
            put_away(hands)
        here = _camera_ref(hands, log)
        if _pp(here) < PP_LOW:
            _eat(hands, *PP_FOOD, 1)
        magnet_on(hands)
        try:
            _square(hands)
            take(hands, job.item, page)
            held = _start_count(hands)
            _descend(hands)
            _pitch(hands, PITCH["mid"])
            _ascend(hands, RISES[layer])
            hands.wait(300)
            # In replace mode A would swap a block of the column.
            _set_mode(hands, False, step)
            log.write(
                "placing", cell=list(job.cell), item=job.item, stand=list(job.stand)
            )
            _press_if(
                hands,
                "A",
                lambda frame: _in_hand(hands, frame) == "one",
                step,
                "no single block was in hand when A was about to be sent",
            )
            hands.wait(1300)
            try:
                counted = _count_changed(hands, held, step)
            except RoutineStopped as stop:
                _close_bag(hands)
                raise RoutineStopped(
                    f"{stop} Stopped at {step}: whether it was placed is not "
                    "known; the bag is closed",
                    step=step,
                ) from None
        except RoutineStopped:
            _leave_form(hands)
            raise
        for _ in range(2):
            _descend(hands)
        after = _change_back(hands, here, step)
        # Changing back can leave another facing.
        _push(hands, job.facing)
        seen = position.landed(here, after, "human", layer)
        hands.log(
            routine="build",
            cell=list(job.cell),
            attempt=attempt,
            counted=counted,
            seen=None if seen is None else [round(seen[0], 2), round(seen[1], 2)],
        )
        if counted and seen is not None:
            if max(abs(seen[0] - dx), abs(seen[1] - dy)) < LANDED_OFF:
                log.write("placed", cell=list(job.cell), item=job.item)
                heights[(x, y)] = layer
                return
            # Which layer it is on there is not known: logged no lower than
            # the height it was let go at, so that `teardown` searches that
            # column from the ground up and stops if it is elsewhere.
            there = (_place.x + round(seen[0]), _place.y + round(seen[1]))
            wrong = [there[0], there[1], max(heights.get(there, 0) + 1, layer)]
            log.write("placed", cell=wrong, item=job.item, meant=list(job.cell))
            if not heights.get(there, 0):
                over.add(there)
            heights[there] = wrong[2]
            raise RoutineStopped(
                f"the block for {job.cell} appeared over {there}; it is logged "
                "there. Call teardown",
                step=step,
            )
        if not counted and seen is None:
            log.write("not_placed", cell=list(job.cell), attempt=attempt)
            continue
        raise RoutineStopped(
            f"the count {'changed' if counted else 'did not change'} but the picture "
            f"{'shows nothing new' if seen is None else 'shows a new block'}: whether "
            f"{job.cell} holds a block is not known. Call teardown",
            step=step,
        )
    raise RoutineStopped(
        f"two presses placed nothing on {job.cell}. Call teardown", step=step
    )


@routine(
    "Build a blueprint from blueprints/ block by block from the cell the "
    "character stands on: that cell becomes the origin (0, 0) and the "
    "footprint starts two cells east and two cells north of it. Layers 1 to 3 "
    "are placed in the human form, layers 4 and 5 in Magnet Rise (it changes "
    "form at the stand and back, and eats 原味沙拉 when PP is low). With "
    "`sunk: 1` the lowest layer is laid in the ground first: on each of its "
    "cells the ground cell is replaced in Magnet Rise's replace mode, and "
    "what it was made of is logged for `teardown`. "
    "A cell of layer 2 or 3 may have nothing under it down to the ground when "
    "a block of its layer is beside it, directly or through other such cells. "
    "Refuses before any input when a cell cannot be placed (nothing under it "
    "otherwise, on a floating block, no free cell beside it, above 5 layers), "
    "when a block lies on a kind it does not show on, when a block has no "
    "label picture, or when an earlier build was not taken down. Every block "
    "is counted in the bag and seen on its cell; a layer is photographed when "
    "it is finished. Pieces the blueprint gives to the machine are put down "
    "last, on the ground, and seen on their cells. A block that appears on another cell is broken there "
    "with Magnet Rise and placed again, once per block; a floating one or one "
    "of layer 4 or 5 stops the build. After any stop the only next step is `teardown`: do not place "
    "blocks yourself.",
    blueprint=Param(str),
)
def build(hands, blueprint):
    plan = _blueprint(blueprint)
    cells = plans.cells(plan)
    try:
        jobs = plans.build_order(
            cells,
            plan.width,
            plan.depth,
            FACINGS,
            max(RISES),
            floats=tuple(FLOAT_PITCH),
        )
    except plans.Unbuildable as exc:
        raise RoutineStopped(str(exc), step="plan") from None
    try:
        floor = plans.floor(plan)
        puts = plans.puts(plan)
    except plans.Unbuildable as exc:
        raise RoutineStopped(str(exc), step="plan") from None
    unseen = plans.unseen(cells, SEEN_ON, floor)
    if unseen:
        raise RoutineStopped(
            f"{len(unseen)} blocks lie on a kind they were never seen to show on, "
            f"the first at {unseen[0]}",
            step="plan",
        )
    items = sorted({*cells.values(), *floor.values(), *(put.item for put in puts)})
    for item in (*items, *(GROUND if floor else ())):
        _label(hands, item)
    log = _Log(ACTIVE)
    if log.path.exists():
        raise RoutineStopped(
            f"an earlier build is still on the site ({log.path}): call teardown first",
            step="plan",
        )
    if hands.context() != "explore":
        raise RoutineStopped("needs the human form in explore", step="plan")
    area = plans.site(plan.width, plan.depth)
    mark_origin(hands)
    _site["origin"] = _place.origin
    log.picture("origin.png", _place.origin)
    stock = {}
    for item, (at, mark) in _find_all(hands, items).items():
        log.picture(f"count-{item.encode().hex()}.png", mark * 255)
        stock[item] = list(at)
        # Spares `_stack` its own pass over the bag.
        _stacks[item] = at
    _close_bag(hands)
    ground = {}
    for kind in GROUND if floor else ():
        found = _stack(hands, kind)
        ground[kind] = None if found is None else list(found[0])
        if found is not None:
            log.picture(f"count-{kind.encode().hex()}.png", found[1] * 255)
    log.write(
        "start",
        blueprint=blueprint,
        width=plan.width,
        depth=plan.depth,
        stock=stock,
        ground=ground,
    )
    heights: dict = {}
    over: set = set()
    ring = [
        (1, 1),
        (plan.width + 2, 1),
        (plan.width + 2, plan.depth + 2),
        (1, plan.depth + 2),
        (1, 1),
    ]
    for corner in ring:
        _go(hands, corner, heights, area, log)
    _photos(hands, log, "before", plan.width, plan.depth, heights, area)
    if floor:
        order = plans.floor_order(floor, (_place.x, _place.y))
        for spots, item in plans.runs([(spot, floor[spot]) for spot in order], RUN):
            _go(hands, spots[0], heights, area, log)
            _swaps(hands, log, spots, item, GROUND, ("replacing", "replaced"))
        saved = _photos(hands, log, "floor", plan.width, plan.depth, heights, area)
        log.write(
            "floor", cells=len(floor), pictures=saved, expected=plans.expected(plan, -1)
        )
    held, held_item, layer = None, None, 1
    for job in jobs:
        if job.cell[2] != layer:
            _finish_layer(hands, log, plan, layer, heights, area)
            layer, held_item = job.cell[2], None
        for attempt in (1, 2):
            _go(hands, job.stand, heights, area, log, avoid=(job.cell[:2],))
            if _place.facing is None:
                # Left so by the swaps of the ground. A half turn is made as
                # two quarters, and those end on `job.facing` whatever the
                # facing was.
                _place.facing = _BACK[job.facing]
            if _place.facing != job.facing:
                _turn(hands, job.facing, heights, over)
                held_item = None
            if job.cell[2] > REACH:
                _place_high(hands, log, job, stock[job.item][0], heights, over)
                held_item = None
                break
            if held_item != job.item or _in_hand(hands, hands.frame()) != "human":
                take(hands, job.item, stock[job.item][0])
                held, held_item = _start_count(hands), job.item
            try:
                _place_one(hands, log, job, held, heights, over)
                break
            except _Misplaced as wrong:
                # Once per block: a second one in the wrong place has a cause
                # that taking it back does not remove.
                if attempt == 2:
                    raise
                _take_back(hands, log, wrong, heights, area)
                held_item = None
                # Changing back leaves a facing the program does not know. A
                # half turn is made as two quarters, and those end on
                # `job.facing` whatever the facing was.
                _place.facing = _BACK[job.facing]
    if jobs:
        _finish_layer(hands, log, plan, layer, heights, area)
    soft: set = set()
    for put in puts:
        _put(hands, log, put, heights, area, over, soft)
    if puts:
        _photos(hands, log, "pieces", plan.width, plan.depth, heights, area)
    _go(hands, (plans.BASE[0] + plan.width // 2, 0), heights, area, log)
    views = _views(hands, log)
    _go(hands, (0, 0), heights, area, log)
    if _place.facing is None:
        _refacing(hands, heights, over)
    log.write("built", blocks=len(jobs), ground=len(floor), pieces=len(puts))
    laid = f"{len(floor)} ground cells replaced, " if floor else ""
    laid += f"{len(puts)} pieces put down, " if puts else ""
    return (
        f"built {blueprint}: {laid}{len(jobs)} blocks placed and seen. Pictures of "
        f"every layer and {len(views)} side views are in {log.folder}. Take it down "
        "with teardown"
    )


def _put(hands, log, put, heights, area, over, soft) -> None:
    """One piece, written down before A is sent. It is confirmed by its count
    and by the texture of the cells it should lie on. After any stop here the
    log leaves it open, and `teardown` looks for it from the same stand."""
    step = f"{put.item} at {put.cells[0]}"
    _empty_hand(hands, "human")
    _go(hands, put.via or put.stand, heights, area, log)
    if _place.facing is None:
        _place.facing = _BACK[put.facing]
    _turn(hands, put.facing, heights, over, soft)
    side = None
    if put.via:
        side = tuple(b - a for a, b in zip(put.via, put.stand))
        toward = next(name for name, way in DIRECTIONS.items() if way == side)
        _step(hands, toward, "human", f"{step}: side step")
        log.write("step")
    before = _rest(hands)
    was = _stack(hands, put.item)
    if was is None:
        raise RoutineStopped(f"{put.item} is not in the bag. Call teardown", step=step)
    take(hands, put.item, was[0][0])
    log.picture(PIECE_COUNT, was[1] * 255)
    log.picture(PIECE_BEFORE, before)
    log.write(
        "putting",
        item=put.item,
        cells=[list(cell) for cell in put.cells],
        stand=list(put.stand),
        facing_to=put.facing,
    )
    _pitch(hands, PIECE_PITCH)
    hands.wait(400)
    _press_if(
        hands,
        "A",
        lambda frame: _in_hand(hands, frame) == "human",
        step,
        "nothing was in hand when A was about to be sent",
    )
    hands.wait(1300)
    _empty_hand(hands, "human")
    _top(hands)
    after = _rest(hands)
    counted = _differs(was, _stack(hands, put.item))
    seen = position.covered(before, after, "human")
    hands.log(
        routine="put",
        item=put.item,
        counted=counted,
        seen=None
        if seen is None
        else {f"{e},{n}": round(v, 2) for (e, n), v in seen.items()},
    )
    if not counted:
        raise RoutineStopped(
            f"the count of {put.item} did not change. Call teardown", step=step
        )
    front = DIRECTIONS[put.facing]
    there = seen is not None and seen[front] >= position.COVERED
    if there and side:
        beside = seen[(front[0] + side[0], front[1] + side[1])]
        other = seen[(front[0] - side[0], front[1] - side[1])]
        there = beside >= position.COVERED and other < beside / 2
    if not there:
        raise RoutineStopped(
            f"{put.item} left the bag but is not seen on {put.cells}. Call teardown",
            step=step,
        )
    log.write("put", item=put.item, cells=[list(cell) for cell in put.cells])
    heights.update(dict.fromkeys(put.cells, 1))
    soft.update(put.cells)


def _differs(was, now) -> bool:
    """Whether two looks of `_stack` at one kind show another count."""
    if was is None or now is None:
        return (was is None) != (now is None)
    return not checks.same_count(was[1], now[1])


def _read_pieces(log) -> list[dict]:
    """The pieces the log says may lie on the site, in the order they were put
    down: their `putting` lines, with `open` the event nothing was confirmed
    after, and `held` whether the bag had a stack of the kind before it."""
    pieces: list[dict] = []
    for line in log.events():
        if line["event"] == "putting":
            pieces.append({**line, "open": "putting", "held": True})
        elif line["event"] == "put":
            pieces[-1]["open"] = None
        elif line["event"] in ("taking", "taken"):
            at = next(i for i, p in enumerate(pieces) if p["cells"] == line["cells"])
            if line["event"] == "taken":
                pieces.pop(at)
            else:
                pieces[at].update(open="taking", held=line["held"])
    return pieces


def _settle_pieces(hands, log, pieces) -> list[dict]:
    """The pieces that lie on the site. For one the run was cut off at, the
    count kept before the press says so: what stands in its place without
    having left the bag is not the build's, and is not picked up."""
    lying = []
    for piece in pieces:
        if piece["open"]:
            saved = None
            if piece["held"]:
                saved = checks.cv2.imread(str(log.folder / PIECE_COUNT), 0)
                if saved is None:
                    raise RoutineStopped(
                        f"the count kept before {piece['item']} is missing",
                        step="settle a piece",
                    )
                saved = (None, (saved > 127).astype("uint8"))
            changed = _differs(saved, _stack(hands, piece["item"]))
            if changed == (piece["open"] == "taking"):
                log.write("taken", item=piece["item"], cells=piece["cells"], late=True)
                continue
        lying.append(piece)
    return lying


def _take_up(hands, log, piece, standing, area, over, soft) -> None:
    """One piece back into the bag, from the stand it was put down from."""
    item, cells = piece["item"], piece["cells"]
    step = f"{item} at {tuple(cells[0])}"
    _go(hands, tuple(piece["stand"]), standing, area, log)
    if _place.facing is None:
        _place.facing = _BACK[piece["facing_to"]]
    _turn(hands, piece["facing_to"], standing, over, soft)
    if piece["open"] == "putting":
        # It left the bag, but nothing has said yet that it lies here: what is
        # in front may have been there before.
        before = checks.cv2.imread(str(log.folder / PIECE_BEFORE))
        seen = None
        if before is not None:
            seen = position.covered(before, _rest(hands), "human")
        front = DIRECTIONS[piece["facing_to"]]
        if seen is None or seen[front] < position.COVERED:
            raise RoutineStopped(
                f"{step}: it left the bag, but the cell looks as it did before. "
                "Nothing was taken",
                step=step,
            )
    was = _stack(hands, item)
    _pitch(hands, PIECE_PITCH)
    hands.wait(400)
    if _prompt(hands, hands.frame(), "pickup"):
        if was is not None:
            log.picture(PIECE_COUNT, was[1] * 255)
        log.write("taking", item=item, cells=cells, held=was is not None)
        _press_if(
            hands,
            "Y",
            lambda frame: _prompt(hands, frame, "pickup"),
            step,
            "the prompt to pick up was gone",
        )
        hands.wait(1500)
        _top(hands)
        if not _differs(was, _stack(hands, item)):
            raise RoutineStopped(
                f"{step}: Y was sent but the count did not change", step=step
            )
    else:
        raise RoutineStopped(
            f"{step}: something is in the way there but nothing is offered to "
            "pick up. Nothing was taken",
            step=step,
        )
    _top(hands)
    if not _probe(hands, piece["facing_to"]):
        raise RoutineStopped(f"{step}: the cell in front is still not free", step=step)
    log.write("taken", item=item, cells=cells)
    for cell in cells:
        standing[tuple(cell)] = 0
        soft.discard(tuple(cell))


def _finish_layer(hands, log, plan, layer, heights, area) -> None:
    _empty_hand(hands, "human")
    checked = _origin_check(hands, log, heights, area)
    saved = _photos(hands, log, f"layer-{layer}", plan.width, plan.depth, heights, area)
    log.write(
        "layer",
        layer=layer,
        pictures=saved,
        expected=plans.expected(plan, layer - 1),
        origin=checked,
    )


def _views(hands, log) -> list[str]:
    """The structure from four sides: after each quarter turn the camera is
    squared on the grid again (four turns of YAW_MS drifted 16 degrees)."""
    saved = []
    _camera_ref(hands, log)
    for view in range(1, 5):
        _square(hands)
        _pitch(hands, PITCH["mid"])
        saved.append(log.picture(f"view-{view}.png", hands.frame()))
        _top(hands)
        _yaw(hands, log, 1.0, view % 4)
    _square(hands)
    return saved


def _pp(frame) -> float:
    """The share of the PP gauge that is filled: the blue arc over the move
    wheel. By night the scene behind it reads as blue too (2.68 was read), so
    a value above 1.2 says nothing."""
    x, y, w, h = PP_ROI
    hsv = checks.cv2.cvtColor(frame[y : y + h, x : x + w], checks.cv2.COLOR_BGR2HSV)
    blue = checks.cv2.inRange(hsv, (105, 60, 150), (135, 255, 255))
    return float((blue > 0).sum()) / PP_FULL


def _eat(hands, item: str, page: int, most: int) -> tuple[int, bool]:
    if hands.context() not in ("explore", "bag"):
        raise RoutineStopped("needs the human form in explore", step="start")
    wanted = _label(hands, item)

    def under_cursor(frame) -> bool:
        label = checks.bag_label(frame)
        return label is not None and checks.same_label(label, wanted)

    for row, column in ((r, c) for r in (1, 2, 3) for c in range(1, 11)):
        try:
            _goto(hands, page, row, column)
        except RoutineStopped:
            continue
        if under_cursor(hands.frame()):
            break
    else:
        _close_bag(hands)
        raise RoutineStopped(f"{item} is not on page {page}", step="search")
    _press_if(hands, "A", under_cursor, "take", "the label under the cursor changed")
    hands.wait(1000)
    full = hands.template("note_pp_full.png")
    eaten, is_full = 0, False
    while eaten < most and not is_full:
        if not _prompt(hands, hands.frame(), "eat"):
            if not eaten:
                raise RoutineStopped("the prompt does not offer to eat", step="take")
            break
        _press_if(
            hands,
            "A",
            lambda frame: _prompt(hands, frame, "eat"),
            f"portion {eaten + 1}",
            f"the eat prompt was gone when it was about to be sent; ate {eaten}",
        )
        eaten += 1
        for _ in range(11):
            hands.wait(150)
            if checks.label_score(hands.frame(), full, NOTE_PP_ROI) >= SEEN:
                is_full = True
        hands.wait(200)
    if _prompt(hands, hands.frame(), "spit") or _prompt(hands, hands.frame(), "eat"):
        hands.press("R")
        hands.wait(800)
    return eaten, is_full


@routine(
    "Human form: eat a food from the bag by its name until the game says PP is "
    "full, at most `most` portions. A is pressed only on that name and only "
    "under the eat prompt. Needs a label picture of the name.",
    item=Param(str),
    page=Param(int, 1, 4),
    most=Param(int, 1, 10),
)
def eat(hands, item, page, most):
    eaten, is_full = _eat(hands, item, page, most)
    return f"ate {eaten}; PP full: {'yes' if is_full else 'not seen'}"


def _aim(hands, log, layer: int, facing: str) -> None:
    rises, pitch = AIM[layer]
    _descend(hands)
    # Set again for every layer: aimed three times running on one setting,
    # the third found nothing targeted on a block (2026-12-05).
    _pitch(hands, PITCH["mid"])
    _ascend(hands, rises)
    if pitch != PITCH["mid"]:
        _pitch(hands, pitch)
    if YAW[facing]:
        _yaw(hands, log, YAW[facing], 1)


def _unaim(hands, log, facing: str) -> None:
    if YAW[facing]:
        _yaw(hands, log, -YAW[facing], 0)


def _targeted(hands) -> bool:
    return _prompt(hands, hands.frame(), "break")


def _zap(hands, step: str) -> bool:
    """Y on what is targeted; whether the pick-up note followed."""
    for _ in range(30):
        if not _note(hands):
            break
        hands.wait(200)
    _press_if(
        hands,
        "Y",
        lambda frame: _prompt(hands, frame, "break"),
        step,
        "the break prompt was gone when Y was about to be sent",
    )
    for _ in range(23):
        hands.wait(150)
        if _note(hands):
            return True
    return False


def _face_column(hands, facing: str, heights, over=()) -> None:
    """Human form, on the stand, the facing not known (changing back from
    Magnet Rise leaves any): face the column in front."""
    dx, dy = DIRECTIONS[facing]
    if (_place.x + dx, _place.y + dy) in over:
        # Nothing there stops a push. A half turn is made as two quarters,
        # and those end on `facing` whatever the facing was.
        _place.facing = _BACK[facing]
        _turn(hands, facing, heights, over)
    else:
        # A step does not depend on the facing; the two pushes are what face
        # the column.
        _push(hands, facing)


def _transform_at(hands, log, facing: str, heights, area, over=()):
    """On the stand, in the human form: face the column, transform and
    square the camera. Returns the picture the change back is checked with."""
    if max(abs(_place.off[0]), abs(_place.off[1])) > OFF_CENTRE:
        _centre(hands, facing, heights, area)
    _face_column(hands, facing, heights, over)
    here = _camera_ref(hands, log)
    if _pp(here) < PP_LOW:
        _eat(hands, *PP_FOOD, 1)
    magnet_on(hands)
    _square(hands)
    return here


def _change_back(hands, here, step: str, form: str = "human"):
    """`here`: the top-down picture before the change, `form` the form it
    shows. Returns the one taken after it."""
    _untransform(hands)
    _top(hands)
    after = _rest(hands)
    got = position.moved(here, after, form, "human")
    # Across two forms a pair of pictures without a match says nothing.
    lost = got is None or (form != "human" and not got[2])
    if lost or max(abs(got[0]), abs(got[1])) >= STAND_SLIDE:
        raise RoutineStopped(
            f"{step}: after changing back the character is not where it stood",
            step=step,
        )
    _place.off = [_place.off[0] + got[0], _place.off[1] + got[1]]
    return after


def _take_back(hands, log, wrong: _Misplaced, heights, area) -> None:
    """During a build: break the one block that appeared on the wrong cell,
    which is the top of its column and in the log. Anything that is not as
    expected stops, and the log then says what `teardown` needs."""
    x, y, layer = wrong.cell
    step = f"take back {wrong.cell}"
    found = None
    if layer <= REACH:
        found = plans.stand_for((x, y), heights, area, FACINGS, (_place.x, _place.y))
    if found is None:
        raise RoutineStopped(
            f"{wrong} (it cannot be taken back: "
            f"{'too high' if layer > REACH else 'no free cell beside it'})",
            step=step,
        )
    stand, facing = found
    _empty_hand(hands, "human")
    _go(hands, stand, heights, area, log)
    here = _transform_at(hands, log, facing, heights, area)
    if layer + 1 <= max(AIM):
        _aim(hands, log, layer + 1, facing)
        over = _targeted(hands)
        _unaim(hands, log, facing)
        if over:
            raise RoutineStopped(
                f"{step}: something lies on it that the log does not have. "
                "Nothing was broken, and teardown will stop at this column "
                "for the same reason: that block has to be removed by hand "
                "first",
                step=step,
            )
    _aim(hands, log, layer, facing)
    if not _targeted(hands):
        _unaim(hands, log, facing)
        raise RoutineStopped(
            f"{step}: nothing is targeted there. Nothing was broken. Call teardown",
            step=step,
        )
    log.write("breaking", column=[x, y], layer=layer)
    if not _zap(hands, step):
        _unaim(hands, log, facing)
        raise RoutineStopped(
            f"{step}: Y gave no pick-up note. Call teardown", step=step
        )
    hands.wait(600)
    if _targeted(hands):
        raise RoutineStopped(
            f"{step}: something is still targeted there after the break. Call teardown",
            step=step,
        )
    _unaim(hands, log, facing)
    log.write("removed", cell=[x, y, layer])
    heights[(x, y)] = layer - 1
    _change_back(hands, here, step)
    log.write("step")


def _take_column(hands, log, take, done: int, unsure: bool) -> None:
    """Magnet Rise, facing the column: its layers from the top down, each
    aimed at from its own height. Only the break prompt says whether a layer
    holds a block: aimed at an empty layer it never showed (61 of 61), at a
    block always (42 of 42), while the dashed outline did neither."""
    column = list(take.column)
    top = take.count + (1 if take.maybe else 0)
    broke = done
    pending = None
    # First the layer above: a block there that the log does not have would
    # be left in the air by breaking the one under it (seen 2026-12-05).
    above = top - done + 1
    if above <= max(AIM):
        _aim(hands, log, above, take.facing)
        over = _targeted(hands)
        _unaim(hands, log, take.facing)
        if over:
            raise RoutineStopped(
                f"column {tuple(column)}: layer {above} holds something the log "
                "does not have. Nothing was broken",
                step=f"column {tuple(column)} check",
            )
    for layer in range(top - done, 0, -1):
        step = f"column {tuple(column)} layer {layer}"
        doubtful = (take.maybe and layer == top) or (unsure and layer == top - done)
        _aim(hands, log, layer, take.facing)
        if not _targeted(hands):
            _unaim(hands, log, take.facing)
            if take.maybe and layer == top:
                # Written now: a later run must not count this layer again.
                log.write("absent", column=column, layer=layer)
                pending = "absent"
                continue
            if doubtful:
                log.write(
                    "broke", column=column, layer=layer, how="gone after a restart"
                )
                broke += 1
                continue
            raise RoutineStopped(
                f"{step}: the log has a block there but nothing is targeted. "
                "Nothing more was broken",
                step=step,
            )
        log.write("breaking", column=column, layer=layer)
        if not _zap(hands, step):
            _unaim(hands, log, take.facing)
            _untransform(hands)
            _eat(hands, *PP_FOOD, 1)
            # Changing back can leave another facing; without the block in
            # front again, "nothing targeted" below would not mean it is gone.
            _push(hands, take.facing)
            magnet_on(hands)
            _square(hands)
            _aim(hands, log, layer, take.facing)
            # The last line stays `breaking`: only a note may lead to `broke`,
            # and a miss of the aim reads the same as an empty layer.
            if not _targeted(hands):
                raise RoutineStopped(
                    f"{step}: Y gave no pick-up note, and after eating nothing "
                    "is targeted there. Call teardown again",
                    step=step,
                )
            if not _zap(hands, step):
                raise RoutineStopped(
                    f"{step}: Y gave no pick-up note, also after eating", step=step
                )
        hands.wait(600)
        if _targeted(hands):
            raise RoutineStopped(
                f"{step}: something is still targeted there after the break", step=step
            )
        _unaim(hands, log, take.facing)
        log.write("broke", column=column, layer=layer)
        broke += 1
        if take.maybe and layer == top:
            pending = "removed"
    log.write("emptied", column=column, k=broke, pending=pending)


def _scan(hands, log, facing: str) -> int | None:
    """Magnet Rise, facing a column: from the ground up in short rises until
    something is targeted; the rise at which it was, or None. The lowest
    block of the column is met first (a block on the ground at no rise,
    before the one floating over it)."""
    # One `_descend` is four layers down; a scan can end higher than that.
    for _ in range(3):
        _descend(hands)
    _pitch(hands, PITCH["mid"])
    if YAW[facing]:
        _yaw(hands, log, YAW[facing], 1)
    for rise in range(SCAN_RISES + 1):
        if rise:
            hands.press("B", SCAN_MS)
            hands.wait(450)
        if _targeted(hands):
            hands.log(routine="scan", found=rise)
            return rise
    hands.log(routine="scan", found=None)
    return None


def _scan_layer(rise: int) -> int | None:
    for layer, (first, last) in SCAN_AT.items():
        if first <= rise <= last:
            return layer
    return None


def _scan_column(hands, log, take, done: int, unsure: bool, heights, over) -> None:
    """Magnet Rise, facing a column that is not solid from the ground up:
    its blocks from the lowest up, each found by `_scan`, and one more scan
    that has to find nothing. Y is sent only when the rise at which the scan
    met a block is that of the lowest layer the log still has there: a block
    under it is not the build's."""
    column = list(take.column)
    cells = sorted([*take.layers, *([take.pending] if take.maybe else [])])
    left = cells[done:]
    # Layers whose block may be gone: the one never confirmed, and the one a
    # `breaking` was written for without a `broke`.
    doubt = {}
    if take.maybe and take.pending in left:
        doubt[take.pending] = "absent"
    if unsure and left:
        doubt[left[0]] = "gone"
    broke, pending, empty = done, None, False

    def give_up(layer: int) -> None:
        nonlocal broke, pending
        if doubt[layer] == "gone":
            log.write("broke", column=column, layer=layer, how="gone after a restart")
            broke += 1
        else:
            # Written now: a later run must not count this block again.
            log.write("absent", column=column, layer=layer)
            pending = "absent"

    def find(step: str) -> int | None:
        """The layer the scan met, None for nothing; stops on a rise that is
        no measured layer's."""
        rise = _scan(hands, log, take.facing)
        if rise is None:
            return None
        layer = _scan_layer(rise)
        if layer is None:
            _unaim(hands, log, take.facing)
            raise RoutineStopped(
                f"{step}: the scan met something at rise {rise}, which is no "
                "layer it was measured for. Nothing more was broken",
                step=step,
            )
        return layer

    while left:
        step = f"column {tuple(column)} layer {left[0]}"
        seen = find(step)
        if seen is None:
            _unaim(hands, log, take.facing)
            if any(layer not in doubt for layer in left):
                raise RoutineStopped(
                    f"{step}: the log has a block there but nothing is "
                    "targeted. Nothing more was broken",
                    step=step,
                )
            for layer in left:
                give_up(layer)
            empty = True
            break
        skipped = 0
        while (
            left[skipped] != seen and left[skipped] in doubt and skipped + 1 < len(left)
        ):
            skipped += 1
        if left[skipped] != seen:
            _unaim(hands, log, take.facing)
            raise RoutineStopped(
                f"{step}: the lowest block there is on layer {seen}, which the "
                "log does not have. Nothing more was broken",
                step=step,
            )
        for layer in left[:skipped]:
            give_up(layer)
        left = left[skipped:]
        layer = left.pop(0)
        step = f"column {tuple(column)} layer {layer}"
        log.write("breaking", column=column, layer=layer)
        if not _zap(hands, step):
            _unaim(hands, log, take.facing)
            _untransform(hands)
            _eat(hands, *PP_FOOD, 1)
            # Changing back can leave another facing, and the scan breaks
            # whatever is in front. With its low blocks gone the column no
            # longer stops a push.
            if layer > STOPS:
                over.add(take.column)
            _top(hands)
            _face_column(hands, take.facing, heights, over)
            magnet_on(hands)
            _square(hands)
            # The last line stays `breaking`: only a note may lead to `broke`.
            if find(step) != layer:
                raise RoutineStopped(
                    f"{step}: Y gave no pick-up note, and after eating the "
                    "scan does not meet that block. Call teardown again",
                    step=step,
                )
            if not _zap(hands, step):
                raise RoutineStopped(
                    f"{step}: Y gave no pick-up note, also after eating", step=step
                )
        hands.wait(600)
        _unaim(hands, log, take.facing)
        log.write("broke", column=column, layer=layer)
        broke += 1
        if take.maybe and layer == take.pending:
            pending = "removed"
    if not empty:
        more = _scan(hands, log, take.facing)
        _unaim(hands, log, take.facing)
        if more is not None:
            raise RoutineStopped(
                f"column {tuple(column)}: it still holds something after the "
                "blocks of the log. Nothing more was broken",
                step=f"column {tuple(column)} check",
            )
    log.write("emptied", column=column, k=broke, pending=pending)


def _scanned(take) -> bool:
    """Whether the column is taken from the ground up by `_scan_column`: one
    that is not solid, or is higher than the set aims of `_take_column`."""
    return not take.solid or take.count + (1 if take.maybe else 0) > REACH


def _lowest(take, done: int, unsure: bool = False) -> int:
    """The lowest layer on which the column surely still holds a block, or
    may when nothing there is sure; 0 when the log has nothing left there.
    `unsure`: the block a `breaking` was written for may be gone."""
    if not _scanned(take):
        return 1 if take.count + (1 if take.maybe else 0) - done > 0 else 0
    # Taken from the lowest up.
    left = sorted([*take.layers, *([take.pending] if take.maybe else [])])[done:]
    if unsure and len(left) > 1:
        left = left[1:]
    return min(left, default=0)


def _read_log(log):
    """What the log says stands on the site: confirmed cells, the cell whose
    placing was never confirmed, blocks broken per column so far, the columns
    emptied, and the column whose last line is a `breaking` without `broke`.
    Then the ground: the cells replaced and not put back, in the order they
    were replaced, as (item, what it was); and the swap whose line before A
    has nothing after it, as (event, cell, item). Last, whether replace mode
    can still be on."""
    placed, pending, broke, emptied, unsure, start = {}, None, {}, set(), None, None
    laid, swapping, mode = {}, None, False
    for line in log.events():
        event = line["event"]
        if event == "start":
            start = line
        elif event == "mode":
            mode = line["replace"]
        elif event in ("replacing", "restoring"):
            swapping = (event, tuple(line["cell"][:2]), line["item"])
        elif event == "replaced":
            laid[tuple(line["cell"][:2])] = (line["item"], line["was"])
            swapping = None
        elif event == "restored":
            laid.pop(tuple(line["cell"][:2]), None)
            swapping = None
        elif event == "not_replaced":
            swapping = None
        elif event == "placing":
            pending = tuple(line["cell"])
        elif event == "placed":
            placed[tuple(line["cell"])] = line["item"]
            pending = None
        elif event in ("not_placed", "absent"):
            pending = None
        elif event == "removed":
            # A block taken back during the build: `breaking` came before it.
            placed.pop(tuple(line["cell"]), None)
            unsure = None
        elif event == "breaking":
            unsure = tuple(line["column"])
        elif event == "broke":
            column = tuple(line["column"])
            broke[column] = broke.get(column, 0) + 1
            unsure = None
        elif event == "emptied":
            emptied.add(tuple(line["column"]))
            unsure = None
    return start, placed, pending, broke, emptied, unsure, laid, swapping, mode


def _settle_swap(hands, log, swapping, laid) -> None:
    """A swap the run was cut off in, after its line before A: the count
    pictures kept before A say whether the ground was replaced and what came
    out."""
    event, spot, item = swapping
    cell = [spot[0], spot[1], 0]

    def changed(kind: str) -> bool:
        saved = checks.cv2.imread(
            str(log.folder / f"swap-{kind.encode().hex()}.png"), 0
        )
        now = _stack(hands, kind)
        if saved is None or now is None:
            return (saved is None) != (now is None)
        return not checks.same_count(now[1], (saved > 127).astype("uint8"))

    if not changed(item):
        log.write("not_replaced", cell=cell, how="after a restart")
        return
    if event == "replacing":
        came = [kind for kind in GROUND if changed(kind)]
        if len(came) == 1:
            log.write(
                "replaced", cell=cell, item=item, was=came[0], how="after a restart"
            )
            laid[spot] = (item, came[0])
            return
    elif spot in laid and changed(laid[spot][0]):
        log.write(
            "restored", cell=cell, item=item, was=laid[spot][0], how="after a restart"
        )
        del laid[spot]
        return
    raise RoutineStopped(
        f"the swap on {spot} was cut off and the bag counts do not say what "
        "lies there now. Nothing more was done",
        step=f"ground {spot}",
    )


@routine(
    "Take down what `build` placed, from its log, and nothing else: "
    "walks in the human form to a free cell beside each column, transforms "
    "with Magnet Rise there, breaks the column from the top down (each layer "
    "aimed at from its own height, Y only under the break prompt; a column "
    "with a floating block from the ground up instead), changes "
    "back and walks into the emptied cell. Then puts back every ground cell "
    "the build replaced, as what the log says it was, last one first. Eats "
    "原味沙拉 when PP runs low. In "
    "a new run it first checks the position against the picture of the "
    "origin and breaks nothing if that fails. Ends by comparing the bag "
    "counts with those before the build."
)
def teardown(hands):
    log = _Log(ACTIVE)
    (start, placed, pending, broke, emptied, unsure, laid, swapping, mode) = _read_log(
        log
    )
    if start is None:
        raise RoutineStopped("there is no build to take down", step="read the log")
    width, depth = start["width"], start["depth"]
    area = plans.site(width, depth)
    # Where to look first: `_stack` checks the name before it trusts a place.
    for item, at in start["stock"].items():
        _stacks.setdefault(item, tuple(at))
    _close_bag(hands)
    if hands.context() == "placing" or _confirm_open(hands):
        _untransform(hands)
    if hands.context() != "explore":
        raise RoutineStopped("needs the human form in explore", step="start")
    _empty_hand(hands, "human")
    left = {c: i for c, i in placed.items() if c[:2] not in emptied}
    if pending is not None and pending[:2] in emptied:
        pending = None
    heights = _heights(left)
    for column, count in broke.items():
        if column in heights:
            heights[column] = max(0, heights[column] - count)
    if pending is not None:
        heights[pending[:2]] = heights.get(pending[:2], 0) + 1
    standing = {c: h for c, h in heights.items() if h}
    pieces = _read_pieces(log)
    for piece in pieces:
        standing.update({tuple(cell): 1 for cell in piece["cells"]})
    if _place.origin is None or _place.origin is not _site["origin"]:
        last = log.events()[-1]
        origin = checks.cv2.imread(str(log.folder / "origin.png"))
        if origin is None:
            raise RoutineStopped("the picture of the origin is missing", step="restart")
        _place.origin = _site["origin"] = origin
        (_place.x, _place.y), _place.facing = last["at"], last["facing"]
        _place.off = [0.0, 0.0]
    # Also after a stop earlier in this process: the camera is wherever the
    # aim left it, and a step is measured under the top-down view only.
    _restore_camera(hands, log)
    _ready(hands, "start")
    if mode:
        # Before the check of the position, which can end the run: with the
        # mode left on, the next A in Magnet Rise replaces a block.
        # A stack of the build can be used up, the last of it in the ground.
        _mode_off(hands, log, (*start["stock"], *(start.get("ground") or {})))
        _refacing(hands, standing)
    log.write("teardown", restart=True, check=_origin_check(hands, log, standing, area))
    order = plans.teardown_order(
        left, width, depth, FACINGS, (0, 0), pending, low=STOPS
    )
    over = {
        take.column
        for take in order
        if _lowest(take, broke.get(take.column, 0), unsure == take.column) > STOPS
    }
    lying = _settle_pieces(hands, log, pieces)
    for piece in pieces:
        if piece not in lying:
            standing.update({tuple(cell): 0 for cell in piece["cells"]})
    pieces = lying
    soft = {tuple(cell) for piece in pieces for cell in piece["cells"]}
    for piece in reversed(pieces):
        _take_up(hands, log, piece, standing, area, over, soft)
    for take in order:
        done = broke.get(take.column, 0)
        step = f"column {take.column}"
        _go(hands, take.stand, standing, area, log)
        # A step at a column in `over` would go under it and out of sight:
        # whether it holds its block is left to the scan.
        free = take.column not in over and _probe(hands, take.facing)
        if free and take.count - done > 0 and unsure != take.column:
            raise RoutineStopped(
                f"{step}: the log has {take.count - done} blocks there but the cell "
                "is free. Nothing was broken",
                step=step,
            )
        if free:
            log.write(
                "emptied",
                column=list(take.column),
                k=done,
                pending="absent" if take.maybe else None,
            )
            standing[take.column] = 0
            continue
        here = _transform_at(hands, log, take.facing, standing, area, over)
        if not _scanned(take):
            _take_column(hands, log, take, done, unsure == take.column)
        else:
            _scan_column(hands, log, take, done, unsure == take.column, standing, over)
        _change_back(hands, here, step)
        standing[take.column] = 0
        over.discard(take.column)
        if not _probe(hands, take.facing):
            raise RoutineStopped(
                f"{step}: logged as emptied but the cell cannot be walked into",
                step=step,
            )
        log.write("step")
    if swapping is not None:
        _settle_swap(hands, log, swapping, laid)
    back = len(laid)
    for spots, (item, was) in plans.runs(reversed(list(laid.items())), RUN):
        _go(hands, spots[0], standing, area, log)
        _swaps(hands, log, spots, was, (item,), ("restoring", "restored"))
    after = _photos(hands, log, "after", width, depth, {}, area)
    _go(hands, (0, 0), {}, area, log)
    if _place.facing is None:
        _refacing(hands, {})
    differ = []
    for kind in start.get("ground") or {}:
        now = _stack(hands, kind)
        saved = checks.cv2.imread(
            str(log.folder / f"count-{kind.encode().hex()}.png"), 0
        )
        if (saved is None) != (now is None) or (
            now is not None
            and not checks.same_count(now[1], (saved > 127).astype("uint8"))
        ):
            differ.append(kind)
    for item, (page, row, column) in start["stock"].items():
        _goto(hands, page, row, column)
        mark = checks.count_mark(hands.frame(), (row, column))
        saved = checks.cv2.imread(
            str(log.folder / f"count-{item.encode().hex()}.png"), 0
        )
        if saved is None or not checks.same_count(mark, (saved > 127).astype("uint8")):
            differ.append(item)
    _close_bag(hands)
    if differ:
        log.write("counts_differ", items=differ)
        raise RoutineStopped(
            f"everything logged was taken down, but the bag count of {', '.join(differ)} "
            f"is not what it was before the build. The log stays at {log.folder}",
            step="compare the counts",
        )
    log.write("done", pictures=after)
    kept = ACTIVE.with_name(f"{time.strftime('%Y%m%d-%H%M%S')}-{start['blueprint']}")
    ACTIVE.rename(kept)
    ground = f" {back} ground cells put back as they were;" if back else ""
    ground += f" {len(pieces)} pieces taken up;" if pieces else ""
    return (
        f"taken down: {len(order)} columns, every one logged as emptied;{ground} the "
        f"bag counts are what they were before the build. Log and pictures: {kept}"
    )
