"""The Pokopia pack's reading of the bag's name label and of a cell's
picture beside a changing count, on drawn frames only."""

import cv2
import numpy as np
from test_pokopia_checks import bag, bag_with_count, checks, scene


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
