"""The Pokopia pack's top-down measurements, on drawn frames only."""

import importlib.util
from pathlib import Path

import cv2
import numpy as np
import pytest

from autoplay.core.pack.loader import PackError
from autoplay.core.pack.routines import RoutineStopped, load_routines

PACK = Path(__file__).parents[2] / "game_packs" / "pokopia"
_spec = importlib.util.spec_from_file_location(
    "pokopia_position_t", PACK / "position.py"
)
position = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(position)

GRASS = (70, 150, 80)
SOIL = (190, 150, 170)
BODY = {"human": (90, 30, 200), "magnet": (235, 190, 150)}


def ground(seed: int = 5, size: int = 3000) -> np.ndarray:
    """A large patch of grass with soft blotches, to cut frames out of."""
    rng = np.random.default_rng(seed)
    small = rng.integers(-28, 28, (size // 24, size // 24)).astype(np.float32)
    blotches = cv2.resize(small, (size, size), interpolation=cv2.INTER_CUBIC)
    out = np.empty((size, size, 3), np.float32)
    for channel, value in enumerate(GRASS):
        out[..., channel] = value + blotches
    return np.clip(out, 0, 255).astype(np.uint8)


def frame(world: np.ndarray, left: int = 500, top: int = 900) -> np.ndarray:
    return world[top : top + 1080, left : left + 1920].copy()


def with_character(picture: np.ndarray, x: int, y: int, form: str) -> np.ndarray:
    cv2.circle(picture, (x, y), 32, BODY[form], -1)
    return picture


def turned(picture: np.ndarray, degrees: float) -> np.ndarray:
    """The picture turned so that level edges fall to the right by `degrees`."""
    spin = cv2.getRotationMatrix2D((960, 540), -degrees, 1.0)
    return cv2.warpAffine(picture, spin, (1920, 1080), borderMode=cv2.BORDER_REFLECT)


def blocks(picture: np.ndarray) -> np.ndarray:
    for x, y in ((500, 300), (617, 300), (734, 300), (1000, 600), (1000, 717)):
        cv2.rectangle(picture, (x, y), (x + 117, y + 117), (120, 125, 130), -1)
        cv2.rectangle(picture, (x, y), (x + 117, y + 117), (60, 60, 60), 2)
    return picture


def bordered(picture: np.ndarray) -> np.ndarray:
    """Grass with a stepped patch of other ground whose border wobbles."""
    for x0, y0, x1, y1 in ((0, 760, 1920, 1080), (1200, 420, 1920, 760)):
        cv2.rectangle(picture, (x0, y0), (x1, y1), SOIL, -1)
    for x in range(0, 1920, 6):
        wobble = int(4 * np.sin(x / 9))
        cv2.circle(picture, (x, 760 + wobble), 5, SOIL if x < 1200 else GRASS, -1)
    return picture


@pytest.mark.parametrize("degrees", [12.0, -7.0])
def test_tilt_reads_the_angle_of_block_edges(degrees):
    angle, edges = position.tilt(turned(blocks(frame(ground())), degrees))
    assert abs(angle - degrees) < 1 and edges >= 4


def test_tilt_is_zero_for_square_blocks():
    angle, _ = position.tilt(blocks(frame(ground())))
    assert abs(angle) < 0.7


def test_tilt_falls_back_to_the_border_between_grass_and_other_ground():
    angle, edges = position.tilt(turned(bordered(frame(ground())), 15.0))
    assert abs(angle - 15.0) < 2 and edges >= 2


def test_tilt_is_none_on_plain_ground():
    assert position.tilt(frame(ground())) is None


@pytest.mark.parametrize("form", ["human", "magnet"])
def test_the_character_is_found_in_either_form(form):
    picture = with_character(frame(ground()), 1040, 500, form)
    x, y = position.character(picture, form)
    assert abs(x - 1040) < 3 and abs(y - 500) < 3


def test_no_character_gives_none():
    picture = frame(ground())
    assert position.character(picture, "human") is None
    assert position.character(picture, "magnet") is None


def test_a_deeper_blue_block_beside_the_magnet_form_is_not_the_character():
    picture = with_character(frame(ground()), 1040, 520, "magnet")
    cv2.rectangle(picture, (880, 400), (997, 517), (230, 120, 100), -1)
    x, y = position.character(picture, "magnet")
    assert abs(x - 1040) < 3 and abs(y - 520) < 3


def test_a_patch_of_the_colour_far_from_the_middle_is_not_the_character():
    picture = with_character(frame(ground()), 1800, 100, "magnet")
    assert position.character(picture, "magnet") is None


@pytest.mark.parametrize("form", ["human", "magnet"])
@pytest.mark.parametrize(
    ("ground_px", "cell_px", "want"),
    [((-70, 0), (47, 0), (1.0, 0.0)), ((0, 70), (0, -47), (0.0, 1.0))],
)
def test_moved_counts_cells_when_the_camera_follows_only_part_of_the_way(
    form, ground_px, cell_px, want
):
    world = ground()
    # The character stands above the ground, so it moves further on screen
    # than its cell does.
    head = position.HEAD[form]
    before = with_character(frame(world), 960, 540, form)
    after = with_character(
        frame(world, 500 - ground_px[0], 900 - ground_px[1]),
        960 + round(cell_px[0] * head),
        540 + round(cell_px[1] * head),
        form,
    )
    east, north, sure = position.moved(before, after, form)
    assert abs(east - want[0]) < 0.05 and abs(north - want[1]) < 0.05
    assert sure > 0.2


def test_a_step_that_went_nowhere_reads_zero():
    world = ground()
    picture = with_character(frame(world), 960, 540, "magnet")
    east, north, _ = position.moved(picture, picture.copy(), "magnet")
    assert abs(east) < 0.02 and abs(north) < 0.02


def test_moved_is_none_without_a_character():
    world = ground()
    seen = with_character(frame(world), 960, 540, "human")
    assert position.moved(seen, frame(world), "human") is None
    assert position.moved(frame(world), seen, "human") is None


class Console:
    """Scripted hands under the top-down camera. `walks`: the camera follows
    every ZL step fully, so the ground moves one cell and the character stays
    put on screen. Otherwise the picture never changes."""

    def __init__(self, picture=None, walks=False, context="explore"):
        self.world, self.at, self.walks = ground(), [500, 900], walks
        self.picture, self.state, self.sent = picture, context, []

    def context(self):
        return self.state

    def frame(self):
        if self.picture is not None:
            return self.picture.copy()
        return with_character(frame(self.world, *self.at), 960, 540, "human")

    def combo(self, held, ms, button=None, stick=None):
        self.sent.append(("combo", held, stick))
        if self.walks:
            self.at[0] += round(stick[1] * position.CELL)
            self.at[1] -= round(stick[2] * position.CELL)

    def press(self, *args, **kwargs):
        self.sent.append(("press", *args))

    def stick(self, *args):
        self.sent.append(("stick", *args))

    def wait(self, ms):
        pass

    def log(self, **fields):
        pass

    def template(self, name):
        if name.startswith("bag/"):
            raise PackError(f"{name} is missing")
        # No prompt matches a blank picture: nothing is in hand.
        return np.zeros((44, 150, 3), np.uint8)


def loaded(origin=True):
    routines = load_routines(PACK / "routines.py")
    place = routines["where"].run.__globals__["_place"]
    if origin:
        place.origin = with_character(frame(ground()), 960, 540, "human")
    return routines, place


@pytest.mark.parametrize(
    ("name", "args"),
    [
        ("walk_to", {"x": 2, "y": 0, "first": "x"}),
        ("where", {}),
        ("check_position", {}),
        ("face", {"direction": "e"}),
    ],
)
def test_walking_needs_an_origin(name, args):
    routines, _ = loaded(origin=False)
    hands = Console()
    with pytest.raises(RoutineStopped, match="mark_origin"):
        routines[name].run(hands, **args)
    assert hands.sent == []


def test_walk_to_counts_the_cells_it_measured():
    routines, place = loaded()
    hands = Console(walks=True)
    said = routines["walk_to"].run(hands, x=2, y=1, first="y")
    assert said.startswith("on (2, 1) after 3 steps")
    steps = [sent[2] for sent in hands.sent if sent[0] == "combo"]
    assert steps == [("L", 0.0, 1.0), ("L", 1.0, 0.0), ("L", 1.0, 0.0)]
    assert (place.x, place.y) == (2, 1)
    assert "cell (2, 1)" in routines["where"].run(hands)


def test_a_step_that_reads_zero_stops_and_keeps_the_cell():
    routines, place = loaded()
    hands = Console(walks=False)
    with pytest.raises(RoutineStopped, match="blocked") as stop:
        routines["walk_to"].run(hands, x=3, y=0, first="x")
    assert stop.value.step == "step 1"
    # Sent once more before it counts as blocked.
    assert len([sent for sent in hands.sent if sent[0] == "combo"]) == 2
    assert (place.x, place.y) == (0, 0)
    assert "cell (0, 0)" in routines["where"].run(hands)


def test_a_step_without_a_character_stops():
    routines, place = loaded()
    hands = Console(picture=frame(ground()))
    with pytest.raises(RoutineStopped, match="not found"):
        routines["walk_to"].run(hands, x=1, y=0, first="x")
    assert (place.x, place.y) == (0, 0)


def test_a_step_to_the_side_of_where_it_was_sent_is_not_counted():
    routines, place = loaded()
    hands = Console(walks=True)
    turned = hands.combo

    def sideways(held, ms, button=None, stick=None):
        turned(held, ms, button, (stick[0], stick[2], stick[1]))

    hands.combo = sideways
    with pytest.raises(RoutineStopped, match="no longer known"):
        routines["walk_to"].run(hands, x=1, y=0, first="x")
    assert (place.x, place.y) == (0, 0)


def test_square_gives_up_after_six_rounds():
    routines, _ = loaded(origin=False)
    hands = Console(picture=turned(blocks(frame(ground())), 12.0))
    with pytest.raises(RoutineStopped, match=r"still \+1[12]\.\d degrees off"):
        routines["square"].run(hands)
    pushes = [sent for sent in hands.sent if sent[:2] == ("stick", "R") and sent[2]]
    assert len(pushes) == 6 and all(push[2] > 0 for push in pushes)


def test_square_is_done_at_once_when_the_grid_is_level():
    routines, _ = loaded(origin=False)
    hands = Console(picture=blocks(frame(ground())))
    assert routines["square"].run(hands).startswith("camera square")
    assert not [sent for sent in hands.sent if sent[:2] == ("stick", "R") and sent[2]]


def test_view_top_is_offered():
    routines, _ = loaded(origin=False)
    assert "top" in routines["view"].params["name"].choices


def test_take_without_a_label_picture_sends_nothing():
    routines, _ = loaded(origin=False)
    hands = Console()
    with pytest.raises(RoutineStopped, match="no label picture"):
        routines["take"].run(hands, item="草原的草皮", page=4)
    assert hands.sent == []


def test_a_turn_that_cannot_be_measured_stops_and_keeps_what_is_known():
    routines, place = loaded()
    hands = Console()
    pushed = hands.stick

    def another_place(which, x, y, ms):
        pushed(which, x, y, ms)
        if which == "L":
            hands.world = ground(seed=11)

    hands.stick = another_place
    with pytest.raises(RoutineStopped, match="cannot be measured") as stop:
        routines["face"].run(hands, direction="e")
    assert stop.value.step == "turn e"
    assert place.facing == "n" and place.off == [0.0, 0.0]
    assert (place.x, place.y) == (0, 0)
    assert not [sent for sent in hands.sent if sent[0] == "combo"]


def test_a_step_that_cannot_be_measured_is_not_counted():
    routines, place = loaded()
    hands = Console()
    stepped = hands.combo

    def another_place(held, ms, button=None, stick=None):
        stepped(held, ms, button, stick)
        hands.world = ground(seed=11)

    hands.combo = another_place
    with pytest.raises(RoutineStopped, match="cannot be measured"):
        routines["walk_to"].run(hands, x=1, y=0, first="x")
    assert (place.x, place.y) == (0, 0)


@pytest.mark.parametrize("tint", [(150, 190, 235), (200, 120, 60)])
def test_the_carrying_character_is_found_whatever_colour_the_preview_gives_it(tint):
    """The item's preview lies over the cell: the body is found by its
    outline, also beside a tile of the form's own colour."""

    def carrying(picture, x, y):
        out = picture.copy()
        cv2.rectangle(out, (x - 180, y - 58), (x - 62, y + 58), (230, 120, 80), -1)
        cv2.rectangle(out, (x - 60, y - 60), (x + 60, y + 60), tint, -1)
        cv2.circle(out, (x, y), 41, (245, 235, 240), -1)
        return out

    a = carrying(frame(ground()), 960, 540)
    b = carrying(frame(ground(), 500 + 60), 960 + 63, 540)
    at = position.character(b, "carrying")
    assert at is not None and max(abs(at[0] - 1023), abs(at[1] - 540)) <= 4
    east, north, _ = position.moved(a, b, "carrying")
    assert abs(east - 1.0) < 0.06 and abs(north) < 0.06
    assert position.character(frame(ground()), "carrying") is None


def test_covered_tells_the_cells_of_a_piece_from_the_free_ones():
    world = ground()
    before = with_character(frame(world), 960, 540, "human")
    after = with_character(frame(world, left=510), 960, 540, "human")
    # Two cells wide, in front and to the east, in a hue close to the ground's.
    for x in range(905, 1135, 12):
        cv2.line(after, (x, 380), (x, 470), (35, 100, 40), 4)
    seen = position.covered(before, after, "human")
    on = {cell for cell, share in seen.items() if share >= position.COVERED}
    assert on == {(0, 1), (1, 1)}


def test_covered_needs_the_character():
    world = ground()
    assert position.covered(frame(world), frame(world), "human") is None
