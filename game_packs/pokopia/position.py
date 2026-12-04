"""Measurements on the top-down picture (camera pitch 0), where the grid is
level and one ground cell is CELL pixels. Pure functions on 1920x1080 BGR
frames; every number was measured on the console (docs/DEVELOPMENT.md,
"Positioning experiments for plan C")."""

import cv2
import numpy as np

CELL = 117.0
# No HUD in here: the prompts sit left and below, the move wheel bottom right.
GROUND = (230, 60, 1270, 800)
EDGES = (100, 40, 1400, 960)
# The camera keeps the character within about 100 px of the middle (seen 870
# to 1052 across, 465 to 635 down), so it is looked for there only: water
# further out has the Magnet Rise form's colour and was taken for it twice.
NEAR = (700, 300, 520, 480)
# HSV ranges: the human form's red hair, the Magnet Rise form's pale blue body.
COLOURS = {
    "human": ((160, 120, 90), (180, 255, 255)),
    "magnet": ((95, 40, 180), (130, 200, 255)),
}
SMALLEST = 600
# What stands above the ground is drawn further from the middle of the screen
# than the cell under it. For every px the cell moved, the human form's hair
# moved 1.14 px (28 steps) and the Magnet Rise form 1.10 px (16 positions
# against one reference picture), 2026-12-04.
HEAD = {"human": 1.14, "magnet": 1.10}
BLANK = 150
_WINDOW = cv2.createHanningWindow((GROUND[2], GROUND[3]), cv2.CV_32F)


def _fold(lines: np.ndarray) -> tuple[float, int]:
    ends = lines.reshape(-1, 4).astype(float)
    angles = np.degrees(np.arctan2(ends[:, 3] - ends[:, 1], ends[:, 2] - ends[:, 0]))
    angles %= 90
    angles[angles > 45] -= 90
    lengths = np.hypot(ends[:, 2] - ends[:, 0], ends[:, 3] - ends[:, 1])
    order = np.argsort(angles)
    total = np.cumsum(lengths[order])
    middle = int(np.searchsorted(total, total[-1] / 2))
    return float(angles[order][middle]), len(angles)


def tilt(top: np.ndarray) -> tuple[float, int] | None:
    """How far the grid is turned on screen, in degrees within (-45, 45], and
    how many straight edges said so; 0 is square, positive is edges falling
    to the right. Block edges are used when there are at least four; otherwise
    the border between grass and other ground. None without any edge."""
    x, y, w, h = EDGES
    area = top[y : y + h, x : x + w]
    grey = cv2.GaussianBlur(cv2.cvtColor(area, cv2.COLOR_BGR2GRAY), (5, 5), 0)
    lines = cv2.HoughLinesP(
        cv2.Canny(grey, 40, 120), 1, np.pi / 720, 60, minLineLength=100, maxLineGap=10
    )
    if lines is not None and len(lines) >= 4:
        return _fold(lines)
    hsv = cv2.cvtColor(area, cv2.COLOR_BGR2HSV)
    grass = cv2.inRange(hsv, np.array((35, 40, 40)), np.array((90, 255, 255)))
    # The border is wavy at the scale of a few pixels; only its run matters.
    kernel = np.ones((25, 25), np.uint8)
    grass = cv2.morphologyEx(grass, cv2.MORPH_OPEN, kernel)
    grass = cv2.morphologyEx(grass, cv2.MORPH_CLOSE, kernel)
    lines = cv2.HoughLinesP(
        cv2.Canny(grass, 50, 150), 1, np.pi / 360, 50, minLineLength=110, maxLineGap=25
    )
    if lines is None:
        return None
    return _fold(lines)


def character(top: np.ndarray, form: str) -> tuple[float, float] | None:
    """Where the character is on screen (x, y): the middle of the largest
    patch of its colour near the centre. `form` is human or magnet."""
    low, high = COLOURS[form]
    x, y, w, h = NEAR
    hsv = cv2.cvtColor(top[y : y + h, x : x + w], cv2.COLOR_BGR2HSV)
    mask = cv2.inRange(hsv, np.array(low), np.array(high))
    count, _, stats, centres = cv2.connectedComponentsWithStats(mask)
    if count < 2:
        return None
    best = 1 + int(np.argmax(stats[1:, cv2.CC_STAT_AREA]))
    if stats[best, cv2.CC_STAT_AREA] < SMALLEST:
        return None
    return float(centres[best][0]) + x, float(centres[best][1]) + y


def _ground(top: np.ndarray, form: str) -> np.ndarray:
    x, y, w, h = GROUND
    grey = cv2.cvtColor(top, cv2.COLOR_BGR2GRAY).astype(np.float32)[
        y : y + h, x : x + w
    ]
    at = character(top, form)
    if at is not None:
        cx, cy = int(at[0]) - x, int(at[1]) - y
        grey[max(0, cy - BLANK) : cy + BLANK, max(0, cx - BLANK) : cx + BLANK] = float(
            grey.mean()
        )
    return grey


def ground_shift(a: np.ndarray, b: np.ndarray, form: str) -> tuple[float, float, float]:
    """How far the ground moved on screen from `a` to `b`, in pixels (x, y),
    and how sure the match is (0 to 1). The character is blanked out first.
    Reliable up to about three cells."""
    (dx, dy), response = cv2.phaseCorrelate(_ground(a, form), _ground(b, form), _WINDOW)
    return float(dx), float(dy), float(response)


def moved(a: np.ndarray, b: np.ndarray, form: str) -> tuple[float, float, float] | None:
    """How many cells the character moved over the ground from `a` to `b`:
    (east, north, how sure). The camera follows only part of the way, so it
    is the character's move on screen, brought down to the ground by HEAD,
    minus the ground's. None when the character is not found in either
    picture."""
    before, after = character(a, form), character(b, form)
    if before is None or after is None:
        return None
    dx, dy, response = ground_shift(a, b, form)
    east = ((after[0] - before[0]) / HEAD[form] - dx) / CELL
    north = -((after[1] - before[1]) / HEAD[form] - dy) / CELL
    return east, north, response
