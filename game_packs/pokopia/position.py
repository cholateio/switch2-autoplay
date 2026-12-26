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
# "carrying" is the Magnet Rise form with an item in hand.
HEAD = {"human": 1.14, "magnet": 1.10, "carrying": 1.10}
# The form's round body from above at ground level, in px.
BODY = (34, 46)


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


def _body(area: np.ndarray, x: int, y: int) -> tuple[float, float] | None:
    """The clearest circle of the body's size. The preview of the item in
    hand lies over the character's cell and tints it: with soil in hand over
    a blue tile the colour found nothing, or a piece 0.3 cell off the middle
    (2026-12-26). Blocks standing about can hold such circles too."""
    grey = cv2.medianBlur(cv2.cvtColor(area, cv2.COLOR_BGR2GRAY), 5)
    found = cv2.HoughCircles(
        grey,
        cv2.HOUGH_GRADIENT,
        1.5,
        30,
        param1=90,
        param2=22,
        minRadius=BODY[0],
        maxRadius=BODY[1],
    )
    if found is None:
        return None
    return float(found[0][0][0]) + x, float(found[0][0][1]) + y


def character(top: np.ndarray, form: str) -> tuple[float, float] | None:
    """Where the character is on screen (x, y): the middle of the largest
    patch of its colour near the centre. `form` is human, magnet or
    carrying. A block of the same colour next to the character can still be
    taken for it."""
    x, y, w, h = NEAR
    if form == "carrying":
        return _body(top[y : y + h, x : x + w], x, y)
    low, high = COLOURS[form]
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


def moved(
    a: np.ndarray, b: np.ndarray, form: str, form_b: str | None = None
) -> tuple[float, float, float] | None:
    """How many cells the character moved over the ground from `a` to `b`:
    (east, north, how sure). The camera follows only part of the way, so it
    is the character's place on screen, brought down to the ground by HEAD,
    minus the ground's. `form_b` when `b` shows another form than `a`. None
    when the character is not found in either picture."""
    form_b = form_b or form
    before, after = character(a, form), character(b, form_b)
    if before is None or after is None:
        return None
    dx, dy, response = ground_shift(a, b, form)

    def ground(at, who):
        return 960 + (at[0] - 960) / HEAD[who], 540 + (at[1] - 540) / HEAD[who]

    (x0, y0), (x1, y1) = ground(before, form), ground(after, form_b)
    return (x1 - x0 - dx) / CELL, -(y1 - y0 - dy) / CELL, response


# How much further from the middle of the screen the top of a block on layer
# 1, 2, 3 is drawn than the ground cell under it (2026-12-05, 63 blocks).
# Layers 4 and 5 continue the same camera height; two blocks each were read
# 1.08 to 1.26 cells from the stand, along its facing (2026-12-26).
RAISED = {1: 1.06, 2: 1.16, 3: 1.28, 4: 1.42, 5: 1.60}
REACH_PX = 320
APPEARED = 5000


def landed(
    before: np.ndarray, after: np.ndarray, form: str, layer: int = 1
) -> tuple[float, float] | None:
    """Where the block that appeared between two top-down pictures is, in
    cells (east, north) from the character's cell; `layer` is the layer it
    was placed on. It is the largest patch whose colour changed within
    REACH_PX of the character: brightness is left out, because the block's
    shadow and passing cloud shadows change it as much. None when nothing
    that large changed, or the character is not found."""
    at = character(after, form)
    if at is None:
        return None
    # Changing the pitch and back can leave the camera a whole cell away
    # (seen facing south): the first picture is laid on the second.
    dx, dy, sure = ground_shift(before, after, form)
    if sure > 0 and max(abs(dx), abs(dy)) > 2:
        shift = np.float32([[1, 0, dx], [0, 1, dy]])
        size = (before.shape[1], before.shape[0])
        before = cv2.warpAffine(before, shift, size, borderMode=cv2.BORDER_REPLICATE)
    lab_a = cv2.cvtColor(before, cv2.COLOR_BGR2LAB).astype(np.int16)
    lab_b = cv2.cvtColor(after, cv2.COLOR_BGR2LAB).astype(np.int16)
    mask = (np.abs(lab_a[..., 1:] - lab_b[..., 1:]).max(axis=2) > 18).astype(np.uint8)
    near = np.zeros_like(mask)
    x0, x1 = int(max(0, at[0] - REACH_PX)), int(min(1920, at[0] + REACH_PX))
    y0, y1 = int(max(0, at[1] - REACH_PX)), int(min(1000, at[1] + REACH_PX))
    near[y0:y1, x0:x1] = 1
    mask &= near
    mask = cv2.morphologyEx(mask, cv2.MORPH_OPEN, np.ones((7, 7), np.uint8))
    mask = cv2.morphologyEx(mask, cv2.MORPH_CLOSE, np.ones((15, 15), np.uint8))
    count, _, stats, centres = cv2.connectedComponentsWithStats(mask)
    best = None
    for i in range(1, count):
        area = stats[i, cv2.CC_STAT_AREA]
        if area >= APPEARED and (best is None or area > stats[best, cv2.CC_STAT_AREA]):
            best = i
    if best is None:
        return None
    cx, cy = centres[best]
    # The block's top and the character's head are both drawn further from
    # the middle of the screen than the ground cells under them.
    gx, gy = 960 + (cx - 960) / RAISED[layer], 540 + (cy - 540) / RAISED[layer]
    px, py = 960 + (at[0] - 960) / HEAD[form], 540 + (at[1] - 540) / HEAD[form]
    return (gx - px) / CELL, -(gy - py) / CELL


# The share of a cell whose fine texture changed. On 7 pictures by night
# (2026-12-26) the cells under a crate, a bench, a pole and two windows read
# 0.27 to 0.67, untouched ones at most 0.02, a shadow beside the piece 0.17.
COVERED = 0.2
TEXTURE = 8


def covered(before: np.ndarray, after: np.ndarray, form: str) -> dict | None:
    """How much of each cell around the character changed between two top-down
    pictures: (east, north) from its cell -> 0 to 1. For pieces, whose colour
    can be that of the ground (`landed` found none of four by night). None
    when the character or the ground is not found."""
    at = character(after, form)
    dx, dy, sure = ground_shift(before, after, form)
    if at is None or sure == 0:
        return None
    size = (before.shape[1], before.shape[0])
    before = cv2.warpAffine(
        before,
        np.float32([[1, 0, dx], [0, 1, dy]]),
        size,
        borderMode=cv2.BORDER_REPLICATE,
    )
    apart = np.abs(_fine(before) - _fine(after)) > TEXTURE
    share = cv2.GaussianBlur(apart.astype(np.float32), (0, 0), 6)
    px, py = 960 + (at[0] - 960) / HEAD[form], 540 + (at[1] - 540) / HEAD[form]
    half = int(CELL * 0.42)
    found = {}
    for east in (-1, 0, 1):
        for north in (-1, 0, 1):
            x, y = int(px + east * CELL), int(py - north * CELL)
            found[(east, north)] = float(
                share[y - half : y + half, x - half : x + half].mean()
            )
    return found


QUARTER_SIDE = 150
QUARTER_REACH = 24
QUARTER_SURE = 0.85
QUARTER_CLEAR = 0.08


def _layout(bgr: np.ndarray) -> np.ndarray:
    """Where grass is, in the middle square of a top-down picture, small."""
    hsv = cv2.cvtColor(bgr[90:990, 510:1410], cv2.COLOR_BGR2HSV)
    grass = (cv2.inRange(hsv, (35, 60, 40), (85, 255, 255)) > 0).astype(np.float32)
    return cv2.resize(grass, (QUARTER_SIDE, QUARTER_SIDE), interpolation=cv2.INTER_AREA)


def quarter(before: np.ndarray, after: np.ndarray) -> int | None:
    """How many quarter turns to the right the camera made between two
    top-down pictures taken on the same cell: 0 to 3. The layouts of grass
    and other ground are laid on each other in the four ways, the camera
    allowed to lag a cell; None when no way is clearly the best (plain
    ground looks the same from every side). Measured 2026-12-05 on eight
    pictures: the right way 0.86 to 0.98, the best wrong way at most 0.77."""
    side = QUARTER_SIDE
    weight = np.ones((side, side), np.float32)
    cv2.circle(weight, (side // 2, side // 2), 28, 0, -1)
    first, second = _layout(before), _layout(after)
    scores = []
    for turns in range(4):
        # A camera turned right shows the ground turned left.
        turned = np.ascontiguousarray(np.rot90(second, (4 - turns) % 4))
        best = 0.0
        for dx in range(-QUARTER_REACH, QUARTER_REACH + 1, 2):
            for dy in range(-QUARTER_REACH, QUARTER_REACH + 1, 2):
                x0, x1 = max(0, dx), min(side, side + dx)
                y0, y1 = max(0, dy), min(side, side + dy)
                seen = (
                    weight[y0:y1, x0:x1] * weight[y0 - dy : y1 - dy, x0 - dx : x1 - dx]
                )
                apart = np.abs(
                    first[y0:y1, x0:x1] - turned[y0 - dy : y1 - dy, x0 - dx : x1 - dx]
                )
                best = max(best, 1.0 - float((apart * seen).sum() / seen.sum()))
        scores.append(best)
    order = sorted(range(4), key=lambda turns: scores[turns], reverse=True)
    if scores[order[0]] < QUARTER_SURE:
        return None
    if scores[order[0]] - scores[order[1]] < QUARTER_CLEAR:
        return None
    return order[0]
