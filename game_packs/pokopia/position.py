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
GRASS_HUE = 27
# The Magnet Rise form is pale (mean saturation 52 to 96 over its patch); the
# highlights of a blue stone tile beside it pass the range above but are
# deeper (122 to 147) and were taken for it once.
PALEST = {"human": 255, "magnet": 110}
# What stands above the ground is drawn further from the middle of the screen
# than the cell under it. For every px the cell moved, the human form's hair
# moved 1.14 px (28 steps) and the Magnet Rise form 1.10 px (16 positions
# against one reference picture), 2026-12-04.
HEAD = {"human": 1.14, "magnet": 1.10}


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
    to the right. The edges are those of blocks and the border between grass
    and other ground, taken together: either kind alone came out as one or
    two edges on some pictures and none on the next. None without any edge."""
    x, y, w, h = EDGES
    area = top[y : y + h, x : x + w]
    grey = cv2.GaussianBlur(cv2.cvtColor(area, cv2.COLOR_BGR2GRAY), (5, 5), 0)
    sharp = cv2.HoughLinesP(
        cv2.Canny(grey, 40, 120), 1, np.pi / 720, 60, minLineLength=100, maxLineGap=10
    )
    hsv = cv2.cvtColor(area, cv2.COLOR_BGR2HSV)
    # Grass is hue 35 and up by day and 28 to 35 in evening light, where sand
    # is 16 to 22; without the border, a block's long shadow led the reading.
    grass = cv2.inRange(hsv, np.array((GRASS_HUE, 40, 40)), np.array((90, 255, 255)))
    # The border is wavy at the scale of a few pixels; only its run matters.
    kernel = np.ones((25, 25), np.uint8)
    grass = cv2.morphologyEx(grass, cv2.MORPH_OPEN, kernel)
    grass = cv2.morphologyEx(grass, cv2.MORPH_CLOSE, kernel)
    border = cv2.HoughLinesP(
        cv2.Canny(grass, 50, 150), 1, np.pi / 360, 40, minLineLength=80, maxLineGap=25
    )
    found = [lines.reshape(-1, 4) for lines in (sharp, border) if lines is not None]
    if not found:
        return None
    return _fold(np.concatenate(found))


def character(top: np.ndarray, form: str) -> tuple[float, float] | None:
    """Where the character is on screen (x, y): the middle of the largest
    patch of its colour near the centre. `form` is human or magnet. A block
    of the same colour next to the character can still be taken for it."""
    low, high = COLOURS[form]
    x, y, w, h = NEAR
    hsv = cv2.cvtColor(top[y : y + h, x : x + w], cv2.COLOR_BGR2HSV)
    mask = cv2.inRange(hsv, np.array(low), np.array(high))
    count, labels, stats, centres = cv2.connectedComponentsWithStats(mask)
    best = None
    for i in range(1, count):
        area = stats[i, cv2.CC_STAT_AREA]
        if area < SMALLEST or (
            best is not None and area <= stats[best, cv2.CC_STAT_AREA]
        ):
            continue
        if hsv[..., 1][labels == i].mean() <= PALEST[form]:
            best = i
    if best is None:
        return None
    return float(centres[best][0]) + x, float(centres[best][1]) + y


PATCH = 160
SPACING = 110
REACH = 330
# Patches are taken around the character, where the ground is the ground it
# stands on: lower ground and water further out move less on screen (92 px
# where the character's ground moved 115) and outvoted it.
RING = (130, 520)
AGREE = 6


def _fine(picture: np.ndarray) -> np.ndarray:
    """The fine texture only. The character carries a wide soft shadow that
    stays put on screen; matched as it is, it votes for no move."""
    grey = cv2.cvtColor(picture, cv2.COLOR_BGR2GRAY).astype(np.float32)
    return grey - cv2.GaussianBlur(grey, (0, 0), 12)


def ground_shift(a: np.ndarray, b: np.ndarray, form: str) -> tuple[float, float, float]:
    """How far the ground under the character moved on screen from `a` to
    `b`, in pixels (x, y), and how sure that is (0 to 1): the share of the
    ground patches around the character that were found again and agree on
    one move. Plain ground matches nowhere in particular and does not vote."""
    x0, y0, w, h = GROUND
    fine_a, fine_b = _fine(a), _fine(b)
    at = character(a, form) or (960.0, 540.0)
    moves = []
    tried = 0
    for top in range(y0, y0 + h - PATCH + 1, SPACING):
        for left in range(x0, x0 + w - PATCH + 1, SPACING):
            away = max(abs(left + PATCH / 2 - at[0]), abs(top + PATCH / 2 - at[1]))
            if not RING[0] + PATCH / 2 <= away <= RING[1]:
                continue
            tried += 1
            patch = fine_a[top : top + PATCH, left : left + PATCH]
            if patch.std() < 1.5:
                continue
            x1, y1 = max(x0, left - REACH), max(y0, top - REACH)
            x2 = min(x0 + w, left + PATCH + REACH)
            y2 = min(y0 + h, top + PATCH + REACH)
            scores = cv2.matchTemplate(
                fine_b[y1:y2, x1:x2], patch, cv2.TM_CCOEFF_NORMED
            )
            _, best, _, (mx, my) = cv2.minMaxLoc(scores)
            if best >= 0.5:
                moves.append((x1 + mx - left, y1 + my - top))
    if not moves:
        return 0.0, 0.0, 0.0
    moves = np.array(moves, float)
    close = np.abs(moves[:, None, :] - moves[None, :, :]).max(axis=2) <= AGREE
    centre = int(close.sum(axis=1).argmax())
    group = moves[close[centre]]
    if len(group) < 3:
        return 0.0, 0.0, 0.0
    dx, dy = group.mean(axis=0)
    return float(dx), float(dy), len(group) / tried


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
