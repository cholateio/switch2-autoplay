"""The Pokopia pack's picture checks, on drawn frames only."""

import importlib.util
from pathlib import Path

import cv2
import numpy as np
import pytest

from autoplay.core.pack.routines import load_routines

PACK = Path(__file__).parents[2] / "game_packs" / "pokopia"
_spec = importlib.util.spec_from_file_location("pokopia_checks_t", PACK / "checks.py")
checks = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(checks)


def scene(seed: int = 3) -> np.ndarray:
    """A mid-grey frame with mild noise, like grass at night."""
    rng = np.random.default_rng(seed)
    return rng.integers(70, 95, (1080, 1920, 3), dtype=np.uint8)


def dashed_box(frame: np.ndarray, x: int, y: int, w: int, h: int) -> None:
    def dash_line(x1, y1, x2, y2):
        steps = int(np.hypot(x2 - x1, y2 - y1) // 12)
        for i in range(steps):
            a, b = i / steps, (i + 0.55) / steps
            start = (int(x1 + (x2 - x1) * a), int(y1 + (y2 - y1) * a))
            end = (int(x1 + (x2 - x1) * b), int(y1 + (y2 - y1) * b))
            cv2.line(frame, start, end, (235, 235, 235), 2)

    for x1, y1, x2, y2 in (
        (x, y, x + w, y),
        (x + w, y, x + w, y + h),
        (x + w, y + h, x, y + h),
        (x, y + h, x, y),
    ):
        dash_line(x1, y1, x2, y2)


def test_no_outline_in_a_plain_scene():
    assert checks.outline(scene()) is None


def test_a_standing_block_outline_is_found_tall():
    frame = scene()
    dashed_box(frame, 900, 400, 124, 162)
    box = checks.outline(frame)
    assert box is not None
    x, y, w, h = box
    assert abs(x - 900) <= 8 and abs(y - 400) <= 8 and abs(w - 124) <= 12
    assert h >= 130


def test_a_ground_cell_outline_is_found_flat():
    frame = scene()
    dashed_box(frame, 890, 450, 112, 88)
    box = checks.outline(frame)
    assert box is not None and box[3] < 130


def test_an_outline_far_from_the_centre_is_ignored():
    frame = scene()
    dashed_box(frame, 100, 300, 124, 162)
    assert checks.outline(frame) is None


def test_solid_lines_are_not_an_outline():
    frame = scene()
    cv2.rectangle(frame, (900, 400), (1024, 562), (235, 235, 235), 2)
    assert checks.outline(frame) is None


def lettering(text: str, size=(46, 150)) -> np.ndarray:
    patch = np.full((*size, 3), 90, np.uint8)
    cv2.putText(patch, text, (4, 34), cv2.FONT_HERSHEY_SIMPLEX, 1.0, (255, 255, 255), 2)
    return patch


def with_prompt(text: str, x: int, shade: int = 80) -> np.ndarray:
    frame = np.full((1080, 1920, 3), shade, np.uint8)
    frame[1018 : 1018 + 46, x : x + 150] = lettering(text)[:, :, :] // 90 * shade
    mask = lettering(text).min(axis=2) >= 200
    frame[1018 : 1018 + 46, x : x + 150][mask] = 255
    return frame


def test_a_prompt_is_found_wherever_it_sits_and_whatever_is_behind_it():
    template = lettering("Y BREAK")
    assert checks.prompt_score(with_prompt("Y BREAK", 600), template) > 0.95
    assert checks.prompt_score(with_prompt("Y BREAK", 1100, shade=170), template) > 0.95
    assert checks.prompt_score(with_prompt("R AWAY", 600), template) < 0.7
    assert checks.prompt_score(scene(), template) == 0.0


def test_the_tail_tells_one_quantity_from_another():
    template = lettering("COUNT:1")
    assert checks.prompt_tail_score(with_prompt("COUNT:1", 700), template, 30) > 0.9
    assert checks.prompt_score(with_prompt("COUNT:4", 700), template) > 0.8
    assert checks.prompt_tail_score(with_prompt("COUNT:4", 700), template, 30) < 0.7
    assert checks.prompt_tail_score(scene(), template, 30) == 0.0


def test_changed_fraction_sees_a_block_appear_and_not_noise():
    before = scene(1)
    noisy = scene(2)
    assert checks.changed_fraction(before, noisy) < 0.03
    placed = before.copy()
    x, y, _w, _h = checks.FRONT_ROI
    placed[y + 60 : y + 220, x + 40 : x + 180] = (60, 140, 90)
    assert checks.changed_fraction(before, placed) > 0.09


def bag(page: int, cursor: tuple[int, int] | None) -> np.ndarray:
    frame = np.full((1080, 1920, 3), 235, np.uint8)
    for i, (x, y) in enumerate(checks.BAG_DOTS):
        colour = (40, 150, 245) if i + 1 == page else (200, 200, 200)
        cv2.circle(frame, (x, y), 9, colour, 4 if i + 1 == page else -1)
    if cursor is not None:
        row, column = cursor
        centre = (checks.BAG_COLUMNS[column - 1], checks.BAG_ROWS[row - 1])
        cv2.circle(frame, centre, 44, (40, 225, 250), -1)
        cv2.rectangle(
            frame,
            (centre[0] - 30, centre[1] - 30),
            (centre[0] + 30, centre[1] + 30),
            (90, 160, 110),
            -1,
        )
    return frame


@pytest.mark.parametrize("page", [1, 2, 3, 4])
def test_the_bag_page_is_the_orange_dot(page):
    assert checks.bag_page(bag(page, (1, 1))) == page


def test_no_page_outside_the_bag():
    assert checks.bag_page(scene()) is None and checks.bag_cursor(scene()) is None


@pytest.mark.parametrize("cursor", [(1, 1), (1, 4), (2, 10), (3, 1)])
def test_the_bag_cursor_is_the_cell_with_the_yellow_disc(cursor):
    assert checks.bag_cursor(bag(4, cursor)) == cursor


def test_the_routines_file_loads_and_names_what_the_guide_names():
    routines = load_routines(PACK / "routines.py")
    assert set(routines) == {
        "view",
        "face_away",
        "bag_goto",
        "place_line",
        "place_wall",
        "break_wall",
        "magnet_on",
        "magnet_off",
        "ground",
        "rise",
        "break_front",
        "break_column",
        "eat_berries",
        "leave",
        "square",
        "mark_origin",
        "walk_to",
        "where",
        "check_position",
        "face",
        "take",
        "put_away",
    }
    assert routines["leave"].params == {}


def bag_with_count(text: str) -> np.ndarray:
    frame = bag(4, (1, 4))
    x, y = checks.BAG_COLUMNS[3], checks.BAG_ROWS[0]
    cv2.putText(
        frame, text, (x + 16, y + 52), cv2.FONT_HERSHEY_SIMPLEX, 0.9, (90, 90, 90), 2
    )
    return frame


def test_the_count_beside_a_cell_tells_same_from_changed_without_reading_it():
    cell = (1, 4)
    ninety_nine = checks.count_mark(bag_with_count("99"), cell)
    again = checks.count_mark(bag_with_count("99"), cell)
    ninety_eight = checks.count_mark(bag_with_count("98"), cell)
    assert ninety_nine.any()
    assert checks.same_count(ninety_nine, again)
    assert not checks.same_count(ninety_nine, ninety_eight)


def test_a_cell_picture_tells_the_same_item_from_another_and_from_an_empty_cell():
    x, y = checks.BAG_COLUMNS[3], checks.BAG_ROWS[0]

    def with_item() -> np.ndarray:
        frame = bag(4, (1, 4))
        cv2.line(frame, (x - 20, y - 12), (x + 20, y - 12), (60, 220, 90), 6)
        return frame

    grass = with_item()
    icon = checks.cell_icon(grass, (1, 4))
    assert checks.same_icon(icon, checks.cell_icon(with_item(), (1, 4)))
    # Same shape in a slightly different green: correlation would call it the
    # same item, the pixel difference does not.
    alike = bag(4, (1, 4))
    cv2.line(alike, (x - 20, y - 12), (x + 20, y - 12), (60, 200, 110), 6)
    assert not checks.same_icon(icon, checks.cell_icon(alike, (1, 4)))
    other = grass.copy()
    cv2.circle(other, (x, y), 22, (40, 40, 200), -1)
    assert not checks.same_icon(icon, checks.cell_icon(other, (1, 4)))
    empty = np.full((1080, 1920, 3), 235, np.uint8)
    assert not checks.same_icon(icon, checks.cell_icon(empty, (1, 4)))


class WrongPlace:
    """Hands in a context where a height or break routine has no business."""

    def __init__(self, context):
        self._context, self.sent = context, []

    def context(self):
        return self._context

    def press(self, *args, **kwargs):
        self.sent.append(("press", args))

    def stick(self, *args, **kwargs):
        self.sent.append(("stick", args))

    def combo(self, *args, **kwargs):
        self.sent.append(("combo", args))

    def wait(self, ms):
        pass

    def log(self, **fields):
        pass


@pytest.mark.parametrize("context", ["explore", "bag", None])
@pytest.mark.parametrize(
    ("name", "args"),
    [
        ("ground", {}),
        ("rise", {"steps": 2}),
        ("break_front", {"shape": "block"}),
        ("break_column", {"count": 2}),
        ("break_wall", {"width": 2, "layers": 1}),
    ],
)
def test_height_and_break_routines_send_nothing_outside_magnet_rise(
    context, name, args
):
    from autoplay.core.pack.routines import RoutineStopped

    routines = load_routines(PACK / "routines.py")
    hands = WrongPlace(context)
    with pytest.raises(RoutineStopped, match="needs Magnet Rise"):
        routines[name].run(hands, **args)
    assert hands.sent == []


def test_a_count_that_changes_its_first_digit_leaves_the_cell_picture_alone():
    cell = (1, 4)
    thirty = checks.cell_icon(bag_with_count("30"), cell)
    twenty_nine = checks.cell_icon(bag_with_count("29"), cell)
    assert checks.same_icon(thirty, twenty_nine)
    assert not checks.same_count(
        checks.count_mark(bag_with_count("30"), cell),
        checks.count_mark(bag_with_count("29"), cell),
    )


def bag_with_label(text: str, cursor: tuple[int, int], shift: int = 0) -> np.ndarray:
    """The bag with a name bubble above the cursor's cell, `shift` px off
    the cell's middle, as the game draws it near the bag's edge."""
    frame = bag(4, cursor)
    x = checks.BAG_COLUMNS[cursor[1] - 1] + shift
    y = checks.BAG_ROWS[cursor[0] - 1]
    cv2.rectangle(frame, (x - 100, y - 142), (x + 100, y - 78), (250, 250, 250), -1)
    cv2.rectangle(frame, (x - 100, y - 142), (x + 100, y - 78), (90, 170, 245), 4)
    cv2.putText(
        frame, text, (x - 80, y - 98), cv2.FONT_HERSHEY_SIMPLEX, 0.9, (70, 60, 60), 2
    )
    return frame


def test_a_name_label_is_the_same_wherever_the_cursor_is():
    here = checks.bag_label(bag_with_label("GRASS A", (1, 4)))
    assert here is not None
    for cursor, shift in (((1, 1), 0), ((1, 10), -16), ((3, 5), 0)):
        there = checks.bag_label(bag_with_label("GRASS A", cursor, shift))
        assert there is not None and checks.same_label(here, there)


def test_another_name_is_another_label():
    grass = checks.bag_label(bag_with_label("GRASS A", (1, 4)))
    for other in ("GRASS B", "HILLS A", "SOIL"):
        label = checks.bag_label(bag_with_label(other, (1, 4)))
        assert label is not None and not checks.same_label(grass, label)


def test_no_label_without_a_bag_or_a_bubble():
    assert checks.bag_label(scene()) is None
    assert checks.bag_label(bag(4, (1, 4))) is None
