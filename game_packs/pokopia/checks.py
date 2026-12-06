"""Picture checks for the Pokopia routines. Pure functions on 1920x1080 BGR
frames; every number in here was measured on the console (see
knowledge/aim-drills.md)."""

import cv2
import numpy as np

# The row of button prompts at the bottom of the screen.
PROMPT_ROW = (250, 1005, 1300, 70)
# The pick-up note that slides in at the right edge after a break.
NOTE_ROI = (1560, 675, 360, 65)
# Mid view, character facing away from the camera: where a block placed in the
# cell in front shows up.
FRONT_ROI = (940, 260, 220, 380)
# The bag: icon centres, and the dots that show the page.
BAG_COLUMNS = tuple(483 + 106 * i for i in range(10))
BAG_ROWS = (240, 345, 448)
BAG_DOTS = ((912, 520), (944, 520), (976, 520), (1008, 520))
# The label of the selected move, bottom right.
MOVE_LABEL = (1640, 1012, 170, 50)


def _crop(bgr: np.ndarray, roi: tuple[int, int, int, int]) -> np.ndarray:
    x, y, w, h = roi
    return bgr[y : y + h, x : x + w]


def text_mask(bgr: np.ndarray) -> np.ndarray:
    """White where the picture is the white of the on-screen lettering. The
    lettering sits on a see-through bar, so matching on colour would follow
    the scene behind it and the time of day."""
    return (bgr.min(axis=2) >= 200).astype(np.uint8) * 255


def prompt_score(bgr: np.ndarray, template: np.ndarray) -> float:
    """How well a prompt (a crop of the prompt row) is found anywhere in the
    row, 0 to 1. A prompt moves sideways when others come and go."""
    row = text_mask(_crop(bgr, PROMPT_ROW))
    wanted = text_mask(template)
    if wanted.max() == 0 or row.max() == 0:
        return 0.0
    return float(cv2.matchTemplate(row, wanted, cv2.TM_CCOEFF_NORMED).max())


def prompt_tail_score(bgr: np.ndarray, template: np.ndarray, tail: int) -> float:
    """Find the prompt as `prompt_score` does, then compare only its last
    `tail` columns at that place. For a prompt that ends in a number: the
    whole prompt matches whatever the number is, the tail does not."""
    row = text_mask(_crop(bgr, PROMPT_ROW))
    wanted = text_mask(template)
    if wanted.max() == 0 or row.max() == 0:
        return 0.0
    scores = cv2.matchTemplate(row, wanted, cv2.TM_CCOEFF_NORMED)
    _, best, _, (x, y) = cv2.minMaxLoc(scores)
    if best < 0.8:
        return 0.0
    h, w = wanted.shape
    seen, want = row[y : y + h, x + w - tail : x + w], wanted[:, w - tail :]
    if seen.max() == 0 or seen.shape != want.shape:
        return 0.0
    return float(cv2.matchTemplate(seen, want, cv2.TM_CCOEFF_NORMED).max())


def label_score(
    bgr: np.ndarray, template: np.ndarray, roi: tuple[int, int, int, int]
) -> float:
    """The same lettering match inside `roi`."""
    area = text_mask(_crop(bgr, roi))
    wanted = text_mask(template)
    if wanted.max() == 0 or area.max() == 0:
        return 0.0
    if wanted.shape[0] > area.shape[0] or wanted.shape[1] > area.shape[1]:
        return 0.0
    return float(cv2.matchTemplate(area, wanted, cv2.TM_CCOEFF_NORMED).max())


def _dashes(bgr: np.ndarray) -> np.ndarray:
    gray = cv2.cvtColor(bgr, cv2.COLOR_BGR2GRAY)
    top = cv2.morphologyEx(
        gray, cv2.MORPH_TOPHAT, cv2.getStructuringElement(cv2.MORPH_RECT, (5, 5))
    )
    mask = (top >= 28).astype(np.uint8)
    # The target is next to the character, which the camera keeps near the centre.
    mask[:140, :] = 0
    mask[940:, :] = 0
    mask[:, :560] = 0
    mask[:, 1360:] = 0
    count, labels, stats, _ = cv2.connectedComponentsWithStats(mask, connectivity=8)
    keep = np.zeros_like(mask)
    for i in range(1, count):
        _, _, w, h, area = stats[i]
        if 3 <= area <= 80 and max(w, h) <= 30 and min(w, h) <= 5:
            keep[labels == i] = 1
    return keep


def outline(bgr: np.ndarray) -> tuple[int, int, int, int] | None:
    """The bounding box (x, y, w, h) of the dashed outline around what Y would
    break, or None. Found as straight chains of evenly spaced short dashes. A
    block standing on the ground is outlined about 120 x 160; a ground cell is
    a flat 110 x 90; an outline half hidden by the character comes out shorter."""
    keep = _dashes(bgr)
    segments = cv2.HoughLinesP(
        keep * 255, 1, np.pi / 180, threshold=18, minLineLength=45, maxLineGap=12
    )
    if segments is None:
        return None
    found = []
    for x1, y1, x2, y2 in segments.reshape(-1, 4):
        n = int(np.hypot(x2 - x1, y2 - y1))
        along = keep[
            np.linspace(y1, y2, n).astype(int), np.linspace(x1, x2, n).astype(int)
        ]
        runs = int(((along[1:] == 1) & (along[:-1] == 0)).sum()) + int(along[0])
        if runs >= 4 and 0.25 <= along.mean() <= 0.85:
            found.append((x1, y1, x2, y2))
    total = sum(float(np.hypot(x2 - x1, y2 - y1)) for x1, y1, x2, y2 in found)
    if len(found) < 2 or total < 100:
        return None
    ends = np.array(found)
    xs = np.concatenate([ends[:, 0], ends[:, 2]])
    ys = np.concatenate([ends[:, 1], ends[:, 3]])
    return (
        int(xs.min()),
        int(ys.min()),
        int(xs.max() - xs.min()),
        int(ys.max() - ys.min()),
    )


def changed_fraction(
    before: np.ndarray,
    after: np.ndarray,
    roi: tuple[int, int, int, int] = FRONT_ROI,
    over: int = 40,
) -> float:
    """The share of pixels in `roi` that changed by more than `over`. Measured
    in the mid view at 40: a placed block 0.09 to 0.15, a press that placed
    nothing or just waiting at most 0.03."""
    diff = np.abs(_crop(before, roi).astype(np.int16) - _crop(after, roi)).max(axis=2)
    return float((diff > over).mean())


def count_mark(bgr: np.ndarray, cell: tuple[int, int]) -> np.ndarray:
    """The dark lettering of the count beside the bag cell (row, column), as a
    mask. Two marks of the same cell tell whether the count changed; nothing
    here reads the digits."""
    row, column = cell
    x, y = BAG_COLUMNS[column - 1], BAG_ROWS[row - 1]
    gray = cv2.cvtColor(bgr[y + 8 : y + 62, x + 10 : x + 80], cv2.COLOR_BGR2GRAY)
    return (gray < 150).astype(np.uint8)


def same_count(a: np.ndarray, b: np.ndarray) -> bool:
    """Whether two count marks show the same number. The lettering of the
    cell under the cursor comes to rest one pixel left, right, up or down of
    where it was at another time (2026-12-06: the same 70 differed in 85 and
    136 pixels), while what lies around it stays. Counted are the pixels
    that differ and that no such move of one mark onto the other explains:
    5 at most for the same number, 35 at least for one less (99 and 98)."""

    def unexplained(one: np.ndarray, other: np.ndarray) -> int:
        differ = one != other
        return min(
            int((differ & (np.roll(one, (dy, dx), (0, 1)) != other)).sum())
            for dy in (-1, 0, 1)
            for dx in (-1, 0, 1)
        )

    return max(unexplained(a, b), unexplained(b, a)) < 16


def cell_icon(bgr: np.ndarray, cell: tuple[int, int]) -> np.ndarray:
    """The item picture in the bag cell (row, column), down to where the
    count begins: the count's first digit is drawn over the picture's lower
    right corner, and 30 turning into 29 made the whole picture differ by
    1.96 grey levels, more than another item is allowed to."""
    row, column = cell
    x, y = BAG_COLUMNS[column - 1], BAG_ROWS[row - 1]
    return bgr[y - 28 : y + 6, x - 28 : x + 28].copy()


def same_icon(a: np.ndarray, b: np.ndarray) -> bool:
    """Whether two cell pictures show the same item. The bag is a still
    picture, so the same item in the same cell differs by 0.05 to 0.16 grey
    levels on average, whatever its count and the time of day; other blocks
    by 20 or more, and the most alike one seen, another grass block, by 2.8
    (on the picture including the corner the count covers). Correlation alone
    is not enough: it scored two different blocks 0.907."""
    if a.shape != b.shape or a.std() < 1 or b.std() < 1:
        return False
    return float(np.abs(a.astype(np.int16) - b).mean()) < 1.0


def bag_page(bgr: np.ndarray) -> int | None:
    """The page the bag shows, 1 to 4: the dot drawn as an orange ring."""
    hsv = cv2.cvtColor(bgr, cv2.COLOR_BGR2HSV)
    scores = []
    for x, y in BAG_DOTS:
        patch = hsv[y - 12 : y + 12, x - 12 : x + 12]
        scores.append(
            float(
                (
                    (patch[..., 0] > 8)
                    & (patch[..., 0] < 28)
                    & (patch[..., 1] > 120)
                    & (patch[..., 2] > 180)
                ).mean()
            )
        )
    best = int(np.argmax(scores))
    return best + 1 if scores[best] > 0.08 else None


def bag_cursor(bgr: np.ndarray) -> tuple[int, int] | None:
    """The (row, column) of the selected cell, both from 1: the cell with the
    yellow disc behind its icon."""
    hsv = cv2.cvtColor(bgr, cv2.COLOR_BGR2HSV)
    best, where = 0.0, None
    for r, y in enumerate(BAG_ROWS):
        for c, x in enumerate(BAG_COLUMNS):
            patch = hsv[y - 45 : y + 45, x - 45 : x + 45]
            yellow = float(
                (
                    (patch[..., 0] > 24)
                    & (patch[..., 0] < 34)
                    & (patch[..., 1] > 150)
                    & (patch[..., 2] > 200)
                ).mean()
            )
            if yellow > best:
                best, where = yellow, (r + 1, c + 1)
    return where if best > 0.1 else None


# The name of the item under the cursor, in a bubble with an orange border
# drawn above the cell; near the bag's edge it is not centred on the cell.
LABEL_REACH = 260


def bag_label(bgr: np.ndarray) -> np.ndarray | None:
    """The lettering of the name label above the bag's cursor, as a mask cut
    to the lettering; None when no label is shown (no bag, an empty cell, or
    a stack lifted for a swap)."""
    cursor = bag_cursor(bgr)
    if cursor is None:
        return None
    x, y = BAG_COLUMNS[cursor[1] - 1], BAG_ROWS[cursor[0] - 1]
    left = max(0, x - LABEL_REACH)
    area = bgr[y - 160 : y - 50, left : x + LABEL_REACH]
    hsv = cv2.cvtColor(area, cv2.COLOR_BGR2HSV)
    # The bubble is found by its white inside. Its orange border has the hue
    # of sand and of grass in evening light, and ran into both.
    white = cv2.inRange(hsv, np.array((0, 0, 235)), np.array((180, 40, 255)))
    count, _, stats, _ = cv2.connectedComponentsWithStats(white)
    bubble = None
    for i in range(1, count):
        _, top, w, h, _ = stats[i]
        if top + h >= area.shape[0] - 2:
            continue
        if w >= 78 and 40 <= h <= 80 and (bubble is None or w > stats[bubble][2]):
            bubble = i
    if bubble is None:
        return None
    bx, by, bw, bh, _ = stats[bubble]
    inside = area[by + 2 : by + min(bh, 52), bx + 6 : bx + bw - 6]
    dark = (cv2.cvtColor(inside, cv2.COLOR_BGR2GRAY) < 140).astype(np.uint8)
    count, labels, stats, _ = cv2.connectedComponentsWithStats(dark)
    for i in range(1, count):
        if stats[i][4] < 10:
            dark[labels == i] = 0
    ys, xs = np.nonzero(dark)
    if len(xs) < 30:
        return None
    return dark[ys.min() : ys.max() + 1, xs.min() : xs.max() + 1]


def same_label(a: np.ndarray, b: np.ndarray) -> bool:
    """Whether two label masks spell the same name. The same name scored
    0.996 to 1.0 (four columns, day and night); ten other names at most 0.351
    (草原的草皮 against 山岳的草皮). Names one character apart were not on
    that page, so the bar sits just under the lowest same-name score."""
    if abs(a.shape[0] - b.shape[0]) > 3 or abs(a.shape[1] - b.shape[1]) > 3:
        return False
    h, w = min(a.shape[0], b.shape[0]), min(a.shape[1], b.shape[1])
    a, b = a[:h, :w] > 0, b[:h, :w] > 0
    return float((a & b).sum() / max(1, (a | b).sum())) >= 0.95
