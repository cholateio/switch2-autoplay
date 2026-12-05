"""Fixed sequences for Pokopia, offered to the model as tools. Every recipe
and number comes from guide/ and knowledge/aim-drills.md; each step that
changes the world is checked on the picture, and a routine that cannot
confirm a step stops and says where."""

import importlib.util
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
STANDING = 130
# A wall decoration seen from one cell back was outlined 92 px high.
LOW = 60
# The middle of the screen, where a change of height shows. One rise step
# changed 0.07 to 0.19 of it (11 steps, two pitches); hovering in place 0.01.
HEIGHT_ROI = (560, 140, 800, 800)
RISEN = 0.04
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
        return "one" if checks.prompt_tail_score(frame, count, 30) >= SEEN else "many"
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
        hands.press("B", RISE_MS)
        hands.wait(400)
        change = checks.changed_fraction(before, hands.frame(), HEIGHT_ROI)
        hands.log(routine="rise", step=step, change=round(change, 3))
        if change < RISEN:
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


def _walk(hands, x: int, y: int, first: str, form: str) -> int:
    legs = [("x", x - _place.x), ("y", y - _place.y)]
    if first == "y":
        legs.reverse()
    taken = 0
    for axis, cells in legs:
        direction = {"x": "ew", "y": "ns"}[axis][0 if cells > 0 else 1]
        for _ in range(abs(cells)):
            taken += 1
            _step(hands, direction, form, f"step {taken}")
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
    _step(hands, "e", form, "last step")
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


def _recentre(hands, form: str) -> None:
    """Back onto the middle of the cell: one step away and one back, first
    behind the character, then to either side. A turn slides the character
    up to 0.44 cell; left there, a block placed in front pushed it back out
    by an amount nothing here measures (seen 2026-12-05), and a second turn
    the same way would leave the cell."""
    turned = "nesw"
    here = turned.index(_place.facing)
    for away in (
        turned[(here + 2) % 4],
        turned[(here + 1) % 4],
        turned[(here + 3) % 4],
    ):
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


def _quarter(hands, direction: str, form: str) -> None:
    dx, dy = DIRECTIONS[direction]
    if max(abs(_place.off[0]), abs(_place.off[1])) > 0.05:
        _recentre(hands, form)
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
    "Bring the game to a state it can be left in: closes the bag, ends Magnet "
    "Rise, puts away what the human form holds. Run by the program when a run ends."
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
