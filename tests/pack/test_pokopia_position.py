"""The Pokopia pack's top-down measurements, on drawn frames only."""

import importlib.util
from pathlib import Path

import cv2
import numpy as np
import pytest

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
