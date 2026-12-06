"""The order in which the cells of a blueprint are placed and taken down.
Pure functions on the grid; nothing here sends an input or reads a picture.

The site is a grid of ground cells, x east and y north. A blueprint's column
`c` is x = BASE[0] + c, its row `r` (row 0 is the back, to the north) is
y = BASE[1] + depth - 1 - r, and its layer `L` is the height h = L + 1 above
the ground. The character walks on cells of height 0 only, places into the
cell in front of it, and takes down the whole column in front of it."""

from collections import deque
from dataclasses import dataclass

BASE = (2, 2)
GROUND = "ground"
DIRS = {"e": (1, 0), "w": (-1, 0), "n": (0, 1), "s": (0, -1)}

Cell = tuple[int, int, int]
Spot = tuple[int, int]


@dataclass(frozen=True)
class Job:
    """One block: stand on `stand`, face `facing`, place `item` into `cell`."""

    cell: Cell
    item: str
    stand: Spot
    facing: str


@dataclass(frozen=True)
class Take:
    """One column to take down from `stand`: `count` blocks are known to be
    there, and one more may be when `maybe` (a cell whose placing was never
    confirmed)."""

    stand: Spot
    facing: str
    column: Spot
    count: int
    maybe: bool = False


class Unbuildable(ValueError):
    """Cells that cannot be placed; `cells` maps each to the reason."""

    def __init__(self, cells: dict[Cell, str]):
        self.cells = dict(cells)
        listed = "; ".join(f"{cell}: {why}" for cell, why in sorted(cells.items()))
        super().__init__(f"{len(cells)} cells cannot be placed: {listed}")


def cells(blueprint) -> dict[Cell, str]:
    """Every block of the blueprint on the site: (x, y, h) -> item name."""
    found = {}
    for index, layer in enumerate(blueprint.layers):
        for row, line in enumerate(layer.rows):
            for col, symbol in enumerate(line):
                if symbol in blueprint.palette:
                    spot = (
                        BASE[0] + col,
                        BASE[1] + blueprint.depth - 1 - row,
                        index + 1,
                    )
                    found[spot] = blueprint.palette[symbol]
    return found


def site(width: int, depth: int) -> tuple[int, int, int, int]:
    """The cells the character may use, inclusive: (x0, y0, x1, y1). One ring
    around the footprint, and the origin two cells out from its corner."""
    return (-1, 0, width + 2, depth + 2)


def inside(spot: Spot, area: tuple[int, int, int, int]) -> bool:
    return area[0] <= spot[0] <= area[2] and area[1] <= spot[1] <= area[3]


def path(
    start: Spot,
    goal: Spot,
    heights: dict[Spot, int],
    area: tuple[int, int, int, int],
    avoid: tuple[Spot, ...] = (),
) -> list[str] | None:
    """The shortest walk from `start` to `goal` over cells of height 0 inside
    `area` that are not in `avoid`, as directions; None when there is none."""
    if start == goal:
        return []
    seen = {start: None}
    queue = deque([start])
    while queue:
        here = queue.popleft()
        for name, (dx, dy) in DIRS.items():
            there = (here[0] + dx, here[1] + dy)
            if there in seen or there in avoid or not inside(there, area):
                continue
            if heights.get(there, 0):
                continue
            seen[there] = (here, name)
            if there == goal:
                steps = []
                while seen[there] is not None:
                    there, name = seen[there]
                    steps.append(name)
                return steps[::-1]
            queue.append(there)
    return None


def _stands(column, heights, area, facings, here, facing, avoid=(), spare=False):
    """The free cells beside `column` it can be faced from, each with the
    walk to it from `here`: (steps, turns, stand, facing), nearest first."""
    found = []
    for name in facings:
        dx, dy = DIRS[name]
        stand = (column[0] - dx, column[1] - dy)
        if not inside(stand, area) or heights.get(stand, 0):
            continue
        if spare and not any(
            inside(n, area) and n != column and not heights.get(n, 0)
            for n in ((stand[0] + ax, stand[1] + ay) for ax, ay in DIRS.values())
        ):
            continue
        # A walk may end on a cell it must not cross: read the other way
        # round, it starts there.
        walk = path(here, stand, heights, area, tuple(a for a in avoid if a != stand))
        if walk is not None:
            found.append((len(walk), name != facing, stand, name))
    return sorted(found)


def stand_for(
    column: Spot,
    heights: dict[Spot, int],
    area: tuple[int, int, int, int],
    facings: tuple[str, ...],
    start: Spot,
) -> tuple[Spot, str] | None:
    """The nearest free cell beside `column` that can be walked to from
    `start`, and the facing toward the column from it; None when there is
    none."""
    found = _stands(column, heights, area, facings, start, "")
    return (found[0][2], found[0][3]) if found else None


def teardown_order(
    placed: dict[Cell, str],
    width: int,
    depth: int,
    facings: tuple[str, ...],
    start: Spot,
    pending: Cell | None = None,
) -> list[Take]:
    """The columns of `placed` in the order to take them down, each from a
    free cell the character can walk to: always the nearest, and of those one
    that needs no turn. `pending` is a cell that may or may not hold a block;
    its column is visited even when nothing else stands there. Raises
    Unbuildable for columns no free cell reaches."""
    area = site(width, depth)
    heights: dict[Spot, int] = {}
    for x, y, _ in placed:
        heights[(x, y)] = heights.get((x, y), 0) + 1
    confirmed = dict(heights)
    if pending is not None:
        heights.setdefault(pending[:2], 0)
        heights[pending[:2]] += 1
    here, facing, order = start, "", []
    left = {column for column, count in heights.items() if count}
    while left:
        best = None
        for column in sorted(left):
            for found in _stands(column, heights, area, facings, here, facing):
                if best is None or found[:2] < best[0][:2]:
                    best = (found, column)
                break
        if best is None:
            raise Unbuildable(
                {(*c, heights[c]): "no free cell to stand on" for c in left}
            )
        (_, _, stand, facing), column = best
        maybe = pending is not None and pending[:2] == column
        order.append(Take(stand, facing, column, confirmed.get(column, 0), maybe))
        heights[column] = 0
        left.discard(column)
        here = stand
    return order


def build_order(
    cells: dict[Cell, str],
    width: int,
    depth: int,
    facings: tuple[str, ...],
    reach: int,
    start: Spot = (0, 0),
) -> list[Job]:
    """One Job per cell, a layer finished before the next: the cells taken
    away one by one from the top layer down, each from the nearest free cell,
    and that order reversed. Raises Unbuildable for cells that float, are
    above `reach`, or have no free cell to be placed from."""
    area = site(width, depth)
    bad: dict[Cell, str] = {}
    for x, y, h in cells:
        if h > reach:
            bad[(x, y, h)] = f"above the reach of {reach} layers"
        elif h > 1 and (x, y, h - 1) not in cells:
            bad[(x, y, h)] = "nothing under it"
    if bad:
        raise Unbuildable(bad)
    heights: dict[Spot, int] = {}
    for x, y, h in cells:
        heights[(x, y)] = max(heights.get((x, y), 0), h)
    here, facing, last, taken = None, "", (), []
    for layer in range(max((h for _, _, h in cells), default=0), 0, -1):
        left = {c for c in cells if c[2] == layer}
        while left:
            best = None
            for cell in sorted(left):
                column = cell[:2]
                heights[column] -= 1
                origin = here if here is not None else start
                for found in _stands(
                    column, heights, area, facings, origin, facing, last, True
                ):
                    if here is None:
                        found = (0, False, *found[2:])
                    if best is None or found[:2] < best[0][:2]:
                        best = (found, cell)
                    break
                heights[column] += 1
            if best is None:
                # Go on without them, so that every cell that cannot be
                # placed is named, not only the top layer's.
                for cell in left:
                    bad[cell] = "no free cell to place it from"
                    heights[cell[:2]] -= 1
                break
            (_, _, stand, facing), cell = best
            heights[cell[:2]] -= 1
            taken.append(Job(cell, cells[cell], stand, facing))
            left.discard(cell)
            here = stand
            # Built in reverse, the walk to the next stand happens while this
            # cell is still open ground and must not cross it.
            last = (cell[:2],) if layer == 1 else ()
    if bad:
        raise Unbuildable(bad)
    jobs = taken[::-1]
    if jobs and path(start, jobs[0].stand, {}, area, (jobs[0].cell[:2],)) is None:
        raise Unbuildable({jobs[0].cell: "its stand cannot be reached from the origin"})
    return jobs


def unseen(cells: dict[Cell, str], seen_on: set[tuple[str, str]]) -> list[Cell]:
    """The cells whose kind, on what lies under them, was never seen to show
    in the top-down picture: (item, item under it or GROUND) not in `seen_on`."""
    found = []
    for (x, y, h), item in sorted(cells.items()):
        under = cells.get((x, y, h - 1), GROUND) if h > 1 else GROUND
        if (item, under) not in seen_on:
            found.append((x, y, h))
    return found


def expected(blueprint, layer: int) -> list[str]:
    """What the top-down picture should show once `layer` (0 is the bottom)
    is finished: the topmost block of every column, north at the top, with
    the site's x along the top and y down the side."""
    symbols = {item: symbol for symbol, item in blueprint.palette.items()}
    upto = {c: item for c, item in cells(blueprint).items() if c[2] <= layer + 1}
    xs = range(BASE[0], BASE[0] + blueprint.width)
    lines = ["y\\x " + " ".join(f"{x:<2}" for x in xs).rstrip()]
    for y in range(BASE[1] + blueprint.depth - 1, BASE[1] - 1, -1):
        row = []
        for x in xs:
            tops = [h for (cx, cy, h) in upto if (cx, cy) == (x, y)]
            row.append(
                symbols[upto[(x, y, max(tops))]] + str(max(tops)) if tops else ". "
            )
        lines.append(f"{y:>3} " + " ".join(row).rstrip())
    return lines
