"""The order in which the cells of a blueprint are placed and taken down.
Pure functions on the grid; nothing here sends an input or reads a picture.

The site is a grid of ground cells, x east and y north. A blueprint's column
`c` is x = BASE[0] + c, its row `r` (row 0 is the back, to the north) is
y = BASE[1] + depth - 1 - r, and its layer `L` is the height h = L + 1 above
the ground. The character walks on cells of height 0 only, places into the
cell in front of it, and takes down the whole column in front of it.

A column is solid (blocks from the ground up without a gap) or holds one
floating block with nothing under it. A floating block is placed beside a
block of its own layer that already stands."""

from collections import deque
from dataclasses import dataclass

BASE = (2, 2)
GROUND = "ground"
DIRS = {"e": (1, 0), "w": (-1, 0), "n": (0, 1), "s": (0, -1)}

Cell = tuple[int, int, int]
Spot = tuple[int, int]


@dataclass(frozen=True)
class Job:
    """One block: stand on `stand`, face `facing`, place `item` into `cell`.
    `floating`: nothing is under the cell, down to the ground."""

    cell: Cell
    item: str
    stand: Spot
    facing: str
    floating: bool = False


@dataclass(frozen=True)
class Take:
    """One column to take down from `stand`: `count` blocks are known to be
    there, on `layers`, and one more may be when `maybe` (a cell whose placing
    was never confirmed, on layer `pending`)."""

    stand: Spot
    facing: str
    column: Spot
    count: int
    maybe: bool = False
    layers: tuple[int, ...] = ()
    pending: int | None = None

    @property
    def solid(self) -> bool:
        """The blocks stand on each other from the ground up."""
        every = sorted({*self.layers, *([self.pending] if self.maybe else [])})
        return every == list(range(1, len(every) + 1))

    @property
    def lowest(self) -> int:
        every = [*self.layers, *([self.pending] if self.maybe else [])]
        return min(every) if every else 0


@dataclass(frozen=True)
class Put:
    """One piece that is no block: from `stand`, facing `facing`, onto
    `cells`, the first of which is the cell in front. The second lies on the
    side the character last stepped to, so `stand` is entered from `via`."""

    item: str
    cells: tuple[Spot, ...]
    stand: Spot
    facing: str
    via: Spot | None = None


class Unbuildable(ValueError):
    """Cells that cannot be placed; `cells` maps each to the reason."""

    def __init__(self, cells: dict[Cell, str]):
        self.cells = dict(cells)
        listed = "; ".join(f"{cell}: {why}" for cell, why in sorted(cells.items()))
        super().__init__(f"{len(cells)} cells cannot be placed: {listed}")


def _all(blueprint) -> dict[Cell, str]:
    """Every block of the blueprint: (x, y, h) -> item name, h 1 the layer
    that stands on the ground and h 0 and below the layers in it."""
    found = {}
    for index, layer in enumerate(blueprint.layers):
        for row, line in enumerate(layer.rows):
            for col, symbol in enumerate(line):
                if symbol in blueprint.palette:
                    spot = (
                        BASE[0] + col,
                        BASE[1] + blueprint.depth - 1 - row,
                        index + 1 - blueprint.sunk,
                    )
                    found[spot] = blueprint.palette[symbol]
    return found


def cells(blueprint) -> dict[Cell, str]:
    """Every block of the blueprint that stands on the site: (x, y, h) ->
    item name."""
    return {cell: item for cell, item in _all(blueprint).items() if cell[2] > 0}


def floor(blueprint) -> dict[Spot, str]:
    """The ground cells the blueprint replaces: (x, y) -> item name. Raises
    Unbuildable for blocks deeper than the one layer a ground cell is."""
    if blueprint.sunk > 1:
        # Whether or not the deeper layers hold a block: with them empty the
        # blueprint would be read as one it is not.
        raise Unbuildable(
            {
                cell: "deeper than one layer in the ground"
                if cell[2] < 0
                else f"sunk is {blueprint.sunk}: one layer in the ground at most"
                for cell in _all(blueprint)
                if cell[2] <= 0
            }
            or {(BASE[0], BASE[1], 0): f"sunk is {blueprint.sunk}: one layer at most"}
        )
    return {cell[:2]: item for cell, item in _all(blueprint).items() if cell[2] == 0}


def puts(blueprint, start: Spot = (0, 0)) -> list[Put]:
    """The pieces the machine places once every block stands, in the order of
    the blueprint. Raises Unbuildable for one that is not on the ground, has
    a block or another piece in its columns, or cannot be reached. After each
    piece there is a way back to (0, 0): they are taken up in reverse, which
    starts there."""
    area = site(blueprint.width, blueprint.depth)
    taken = {cell[:2]: 1 for cell in cells(blueprint)}
    order: list[Put] = []
    wrong: dict[Cell, str] = {}
    for piece in blueprint.pieces:
        if piece.by != "machine":
            continue
        spots = [
            (BASE[0] + col, BASE[1] + blueprint.depth - 1 - row)
            for row, col in piece.cells
        ]
        height = piece.layer + 1 - blueprint.sunk
        if height != 1:
            wrong[(*spots[0], height)] = f"{piece.item} is not on the ground"
            continue
        if any(spot in taken for spot in spots):
            wrong[(*spots[0], height)] = f"{piece.item} shares a column"
            continue
        after = {**taken, **dict.fromkeys(spots, 1)}
        dx, dy = DIRS[piece.facing]
        for front, *rest in (spots, spots[::-1])[: len(spots)]:
            stand = (front[0] - dx, front[1] - dy)
            via = None
            if rest:
                # From the far side, so that the step is toward the second cell.
                via = (2 * front[0] - rest[0][0] - dx, 2 * front[1] - rest[0][1] - dy)
            if not all(
                inside(spot, area) and spot not in after
                for spot in (stand, via)
                if spot is not None
            ):
                continue
            if (
                path(start, via or stand, taken, area) is None
                or path(stand, (0, 0), after, area) is None
            ):
                continue
            order.append(Put(piece.item, (front, *rest), stand, piece.facing, via))
            taken, start = after, stand
            break
        else:
            wrong[(*spots[0], height)] = f"no free way to a stand for {piece.item}"
    if wrong:
        raise Unbuildable(wrong)
    return order


def floor_order(spots, start: Spot = (0, 0)) -> list[Spot]:
    """The ground cells in the order they are replaced: row by row from the
    row nearest `start`, each row from the end the last one stopped at."""
    order: list[Spot] = []
    at = start
    for y in sorted({spot[1] for spot in spots}, key=lambda y: (abs(y - start[1]), y)):
        row = sorted(spot for spot in spots if spot[1] == y)
        if abs(row[-1][0] - at[0]) < abs(row[0][0] - at[0]):
            row.reverse()
        order += row
        at = row[-1]
    return order


def runs(cells, most: int) -> list[tuple[list[Spot], object]]:
    """`cells`, pairs of a spot and what is to be done there, cut where the
    next spot is not beside the last one or wants something else, and after
    `most`: (spots, what)."""
    found: list[tuple[list[Spot], object]] = []
    for spot, what in cells:
        if found:
            spots, same = found[-1]
            apart = abs(spot[0] - spots[-1][0]) + abs(spot[1] - spots[-1][1])
            if same == what and apart == 1 and len(spots) < most:
                spots.append(spot)
                continue
        found.append(([spot], what))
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
    low: int = 2,
) -> list[Take]:
    """The columns of `placed` in the order to take them down, each from a
    free cell the character can walk to: always the nearest, and of those one
    that needs no turn. `pending` is a cell that may or may not hold a block;
    its column is visited even when nothing else stands there. A column whose
    lowest block is above `low` does not stop the character, which then needs
    a second free cell beside the stand to turn on. Raises Unbuildable for
    columns no free cell reaches."""
    area = site(width, depth)
    heights: dict[Spot, int] = {}
    layers: dict[Spot, list[int]] = {}
    for x, y, h in placed:
        heights[(x, y)] = heights.get((x, y), 0) + 1
        layers.setdefault((x, y), []).append(h)
    confirmed = dict(heights)
    if pending is not None:
        heights.setdefault(pending[:2], 0)
        heights[pending[:2]] += 1
    here, facing, order = start, "", []
    left = {column for column, count in heights.items() if count}
    while left:
        best = None
        for column in sorted(left):
            maybe = pending is not None and pending[:2] == column
            lowest = min([*layers.get(column, ()), *([pending[2]] if maybe else [])])
            for found in _stands(
                column, heights, area, facings, here, facing, spare=lowest > low
            ):
                if best is None or found[:2] < best[0][:2]:
                    best = (found, column)
                break
        if best is None:
            raise Unbuildable(
                {(*c, heights[c]): "no free cell to stand on" for c in left}
            )
        (_, _, stand, facing), column = best
        maybe = pending is not None and pending[:2] == column
        order.append(
            Take(
                stand,
                facing,
                column,
                confirmed.get(column, 0),
                maybe,
                tuple(sorted(layers.get(column, ()))),
                pending[2] if maybe else None,
            )
        )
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
    floats: tuple[int, ...] = (),
) -> list[Job]:
    """One Job per cell, a layer finished before the next: the cells taken
    away one by one from the top layer down, each from the nearest free cell,
    and that order reversed. On the layers in `floats` a cell may have nothing
    under it down to the ground: it is placed after the layer's other cells,
    beside one of its layer that stands by then. Raises Unbuildable for cells
    that float otherwise, are above `reach`, or have no free cell to be placed
    from."""
    area = site(width, depth)
    bad: dict[Cell, str] = {}
    floating: set[Cell] = set()
    for x, y, h in cells:
        under = [(x, y, k) in cells for k in range(1, h)]
        if h > reach:
            bad[(x, y, h)] = f"above the reach of {reach} layers"
        elif all(under):
            continue
        elif not under[-1] and (h not in floats or not any(under)):
            if h in floats:
                floating.add((x, y, h))
            else:
                bad[(x, y, h)] = "nothing under it"
        elif under[-1]:
            bad[(x, y, h)] = "it lies on a floating block: not measured"
        else:
            bad[(x, y, h)] = "nothing under it, and a block lower in its column"
    for cell in floating - _held(floating, set(cells) - floating - set(bad)):
        bad[cell] = "no block of its layer holds it"
    if bad:
        raise Unbuildable(bad)
    heights: dict[Spot, int] = {}
    for x, y, _ in cells:
        heights[(x, y)] = heights.get((x, y), 0) + 1
    here, facing, last, taken = None, "", (), []
    for layer in range(max((h for _, _, h in cells), default=0), 0, -1):
        left = {c for c in cells if c[2] == layer}
        while left:
            best = None
            hung = left & floating
            # A float goes while the others of its layer still hang on
            # something; the cells that stand on the ground go last.
            free = {
                c for c in hung if _held(hung - {c}, left - hung) == hung - {c}
            } or left
            for cell in sorted(free):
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
            taken.append(Job(cell, cells[cell], stand, facing, cell in floating))
            left.discard(cell)
            here = stand
            # Built in reverse, the walk to the next stand happens while this
            # cell is still open ground and must not cross it.
            last = () if heights[cell[:2]] else (cell[:2],)
    if bad:
        raise Unbuildable(bad)
    jobs = taken[::-1]
    if jobs and path(start, jobs[0].stand, {}, area, (jobs[0].cell[:2],)) is None:
        raise Unbuildable({jobs[0].cell: "its stand cannot be reached from the origin"})
    return jobs


def _held(floating: set[Cell], standing: set[Cell]) -> set[Cell]:
    """The cells of `floating` that hang on a cell of `standing` of their own
    layer, side by side, directly or through other floating cells."""
    held, edge = set(), set(standing)
    while edge:
        x, y, h = edge.pop()
        for dx, dy in DIRS.values():
            beside = (x + dx, y + dy, h)
            if beside in floating and beside not in held:
                held.add(beside)
                edge.add(beside)
    return held


def unseen(
    cells: dict[Cell, str],
    seen_on: set[tuple[str, str]],
    floor: dict[Spot, str] | None = None,
) -> list[Cell]:
    """The cells whose kind, on what lies under them, was never seen to show
    in the top-down picture: (item, item under it or GROUND) not in `seen_on`.
    Under a cell of layer 1 lies the block of `floor` there, when it has one."""
    found = []
    for (x, y, h), item in sorted(cells.items()):
        under = (
            cells.get((x, y, h - 1), GROUND)
            if h > 1
            else (floor or {}).get((x, y), GROUND)
        )
        if (item, under) not in seen_on:
            found.append((x, y, h))
    return found


def expected(blueprint, layer: int) -> list[str]:
    """What the top-down picture should show once the site's layer
    `layer` + 1 is finished (-1: the ground cells replaced): the topmost
    block of every column, north at the top, with the site's x along the top
    and y down the side."""
    symbols = {item: symbol for symbol, item in blueprint.palette.items()}
    upto = {c: item for c, item in _all(blueprint).items() if c[2] <= layer + 1}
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
