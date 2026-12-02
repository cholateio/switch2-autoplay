"""A Pokopia blueprint from a build video. `ap blueprint from-video` calls
`watch` and `design`, `ap blueprint revise` calls `revise`.

The pictures of the video are the source: the design is drawn and held
against them until it looks like the building they show. What the video says
in words counts only where it states a number or names an item. Each function
gets `ask(role, system, parts)`, which puts one question to a model and
returns the JSON object it answers with; `role` is "watch" (many cheap looks)
or "design" (few hard ones), and `parts` are texts and pictures."""

import importlib.util
import json
import sys
from pathlib import Path

import cv2
import numpy as np
import yaml

from autoplay.core.agent.ask import OverBudget, UnreadableReply
from autoplay.core.capture.sampling import Picture

_spec = importlib.util.spec_from_file_location(
    "pokopia_blueprint", Path(__file__).with_name("blueprint.py")
)
bp = importlib.util.module_from_spec(_spec)
# Dataclasses look their module up in sys.modules while it is executed.
sys.modules[_spec.name] = bp
_spec.loader.exec_module(bp)

# Pictures per look at the video.
SEGMENT = 15
REPAIRS = 3
# Of the pictures a look marked, how many of each kind the designer gets, and
# how many of the finished building are held against each drawing.
VIEWS = {"finished": 16, "plan": 12}
COMPARE = 8
# How many of the finished building a stage of following is shown.
GOAL = 4
# Without marked pictures the designer gets every this many.
DESIGN_EVERY = 6

WATCH = """You are watching a build tutorial for a block-based sandbox game (Pokopia), a few \
seconds at a time. The frames are numbered and in time order. You get the build log so far and the \
next frames. A designer will rebuild the building from the frames you pick, so picking them well \
matters more than describing them.

Reply with one JSON object only:
{"views": [{"frame": int,       // number of a frame worth giving to the designer
            "kind": "finished|plan"}],
 "steps": [{"what": str,        // what was added or changed in these frames
            "item": str,        // item/block name: from subtitles or HUD if readable, else a description
            "kind": "block|panel|stairs|furniture|plant|decoration|terrain|other",
            "count": str}],     // number of cells or pieces if it can be counted, else "unknown"
 "facts": [str],                // ONLY what subtitles, on-screen text or the HUD state outright:
                                // a number, a size, an item's name. Quote it. Usually empty.
 "subtitles": [str]}            // every distinct subtitle line you can read, verbatim
"finished" is a frame that shows the completed building, or most of it, from outside or inside; \
pick each distinct angle once. "plan" is a frame during building, seen from above or nearly so, in \
which the cells of the footprint, a wall run or a floor can be counted; pick the clearest of each \
stage. Leave out blurred frames, transitions and close-ups of one item. Do not describe where the \
camera or the builder is; that is of no use later. Frames in which nothing is placed (title, \
showcase of the finished building) give "steps": []."""

FOLLOW = """You are following the build as it happens, a stretch of the video at a time. Bring \
the blueprint to the state of the building at the end of these frames. Add what was placed where \
it was placed: count the blocks along each run as they go down, and keep the coordinates of what \
is already there (x and y may go below 0 if the building grows that way). Do not build ahead: \
nothing goes in that these frames or earlier ones have not shown placed, not to finish a wall and \
not to close a roof, and for now the blueprint may be unfinished. If the frames show that \
something placed earlier stands elsewhere or is shaped otherwise than the blueprint has it, \
correct it. Reply with the full JSON object, or with {"ok": true} if these frames add nothing."""

REPAIR = """Here is your blueprint expanded by the program, layer by layer (bottom first; each row \
is one string, row 0 is the back, '.' is empty), with the program's errors and warnings, and a \
drawing of it seen from its four corners and level from its four sides (there, what stands \
further in is darker, and white is open air). The colours only tell the blocks apart. Blocks "with \
nothing beneath" are normal for roof overhangs and wrong for walls.

Hold the drawing against the pictures of the video, if any follow, and against your "features". \
Look for what a viewer would notice first: the silhouette, which sides are open and which are \
walled, posts where the video has posts, the outline of the roof and how tall it is next to the \
walls, the proportions of width, depth and height, what lies inside and where, which material is \
where. Then check that it can be built: nothing hangs that should stand, pieces are inside the \
grid. Reply with the full corrected JSON object, with one more key "differences": [str] naming \
what you found and changed; or with {"ok": true} if someone who knows the video would take the \
drawing for its building."""


_WHOLE = """Only where no picture shows a part (a wall never in frame, an exact count that cannot \
be read) do you fill it in, in the style of the rest, and say so in "filled_in". The result must \
be complete and buildable."""
_STAGED = """You follow the build a stretch of the video at a time, so the blueprint stays \
unfinished until the video finishes it: put in only what the frames so far have shown placed, and \
fill in nothing they have not."""


def _system(staged: bool = False) -> str:
    """The designer's standing instructions; `staged` for following a build
    in progress, where nothing unseen may be filled in."""
    catalog = yaml.safe_load(bp.CATALOG_FILE.read_text(encoding="utf-8"))
    form = bp.__doc__[bp.__doc__.index("Instead of `size`") :]
    pieces = "\n".join(
        f"{kind}: " + "、".join(names) for kind, names in catalog["pieces"].items()
    )
    return f"""You rebuild a building from a build video of a block-based sandbox game (Pokopia), \
as a blueprint a machine can build block by block. You get pictures of the video in time order, or \
a blueprint you wrote before together with what its owner wants changed.

The pictures are your source, and the goal is the building they show, as close as whole blocks \
allow. Pictures marked "finished" show the result: take from them the silhouette, which sides are \
open and which are walled, where posts or pillars stand instead of walls, the outline of the roof \
(its slopes, valleys and ridges, and where it stops), what lies inside, and which material is \
where. Pictures marked "plan" are taken from above during building: count the cells in them, block \
by block along each run, to get the footprint and where each wall, floor and pit lies. The \
character is about one block wide and helps as a scale. Before anything else, name the features \
that make this building itself, and design to them.

The build log that comes with the pictures is a rough index, written by someone who saw only a \
few seconds at a time. Its "facts" quote numbers and item names the video states and can be \
trusted; everything else in it yields to what you see.

Do not make the building more regular than it is: do not wall up a side that is open, do not turn \
posts into walls, do not replace an irregular roof by a simple one, do not add walls or windows for \
symmetry. {_STAGED if staged else _WHOLE}

How building looks in this game. One block fills one cell, and the character is about one cell \
wide and one to two cells tall: use it as the scale. Blocks are set down one at a time, or a 3x3 \
square at a time when the HUD shows "Number to Place 9"; a translucent outline shows where the next \
one goes. Walls are one block thick unless a picture shows them thicker. A thick slab resting on \
posts or on the ends of walls, with air under it, is a lintel: the side under it is open, not a \
wall with windows. Sloped roof tiles, ridge caps, beams, brackets, posts, rails, furniture and \
plants are pieces, not blocks: they never move a block, and a roof of sloped tiles is drawn as \
full blocks stepping up one layer per cell.

You write construction operations; a program expands them into cells. Format:

{form}
Coordinates: x is the column (0 = left, seen from the entrance side), y is the row (0 = back), z \
is the layer (0 = the floor layer). Whatever does not fill a whole cell (doors, window panes, \
fences, furniture, plants, lamps) goes in "pieces": \
{{"item", "kind": "panel|door|furniture|plant|decoration|beam|other", "layer": z, \
"cells": [[y, x], ...] or "area": {{"x": [..], "y": [..], "ring": true|false}}, "facing", \
"confidence": "seen|inferred|guess"}}. Leave an opening (`clear`) where a door or a window goes.

The game's items (Traditional Chinese names). Palette names MUST be taken from the blocks; piece \
items from the pieces. Pick the closest in material and look. Roofs are built from full blocks \
(there are sloped roof pieces too, but the machine places only blocks). Blocks marked paintable \
can take any colour, so say the colour in "filled_in" when it matters. Give each part of the \
building its own palette symbol (walls, roof, floor, and any other part an owner might want in \
another material), even where two parts use the same block: the owner changes a material by \
editing the palette, and one symbol shared by two parts cannot be changed for one of them.
Blocks: {"、".join(bp.block_colours())}
Paintable blocks: {"、".join(catalog["paintable_blocks"])}
Pieces:
{pieces}

Reply with one JSON object only:
{{"reading": str,              // 3-5 sentences: the building, and which pictures gave the size
 "features": [str],           // 4-8 traits that make it this building, each checkable in the layers
 "palette": {{symbol: name}},   // one character per block
 "ops": [...],
 "pieces": [...],
 "filled_in": [str]}}          // what no picture showed and you had to make up"""


def _stamp(seconds: float) -> str:
    return f"t={seconds:.0f}s"


def watch(pictures, ask, say) -> dict:
    """The build log of a video: the pictures worth designing from (`views`,
    by their seconds), what was built step by step, the facts stated outright
    and the subtitles read. A look whose answer cannot be read is left out
    and said so."""
    log = {"views": [], "facts": [], "steps": [], "subtitles": []}
    for start in range(0, len(pictures), SEGMENT):
        chunk = pictures[start : start + SEGMENT]
        so_far = {"facts": log["facts"], "steps": log["steps"]}
        parts = [
            "Build log so far:\n"
            + json.dumps(so_far, ensure_ascii=False)
            + "\n\nNext frames:"
        ]
        for number, picture in enumerate(chunk, 1):
            parts += [f"frame {number} ({_stamp(picture.seconds)})", picture]
        at = round(chunk[0].seconds)
        try:
            got = ask("watch", WATCH, parts)
        except UnreadableReply as exc:
            say(f"t={at}s: skipped, {exc}")
            continue
        steps = [step for step in got.get("steps") or [] if isinstance(step, dict)]
        log["steps"] += [{"t": at, **step} for step in steps]
        log["facts"] += [
            fact for fact in got.get("facts") or [] if fact not in log["facts"]
        ]
        log["subtitles"] += [
            {"t": at, "line": line} for line in got.get("subtitles") or []
        ]
        views = [
            {"t": chunk[view["frame"] - 1].seconds, "kind": view["kind"]}
            for view in got.get("views") or []
            if isinstance(view, dict)
            and view.get("kind") in VIEWS
            and type(view.get("frame")) is int
            and 1 <= view["frame"] <= len(chunk)
        ]
        log["views"] += views
        say(f"t={at}s: {len(steps)} step(s), {len(views)} view(s)")
    return log


def _spread(items: list, count: int) -> list:
    if len(items) <= count:
        return list(items)
    step = (len(items) - 1) / (count - 1)
    return [items[round(index * step)] for index in range(count)]


def _chosen(log: dict, pictures) -> list[tuple[str, Picture]]:
    """The pictures the log marks, at most VIEWS[kind] of each kind, in time
    order with their kind; a log that marks none gives every DESIGN_EVERY-th."""
    by_time = {round(picture.seconds, 3): picture for picture in pictures}
    chosen = []
    for kind, most in VIEWS.items():
        marked = sorted(
            {
                round(view["t"], 3)
                for view in log.get("views") or []
                if view.get("kind") == kind and round(view["t"], 3) in by_time
            }
        )
        chosen += [(kind, by_time[t]) for t in _spread(marked, most)]
    if not chosen:
        return [("", picture) for picture in pictures[::DESIGN_EVERY]]
    return sorted(chosen, key=lambda pair: pair[1].seconds)


def _shown(chosen: list[tuple[str, Picture]]) -> list:
    parts = []
    for kind, picture in chosen:
        parts += [f"{_stamp(picture.seconds)} {kind}".strip(), picture]
    return parts


_CORNERS = ("front-right", "back-right", "back-left", "front-left")
_SIDES = ("front", "right", "back", "left")


def _corner(cubes: list, width: int, depth: int, half: int, levels: int):
    # Same projection as the preview page: the eye is beyond the largest u and
    # v, so of each cube the top, the +v and the +u faces can show.
    rise = half
    taken = {(u, v, z) for u, v, z, _ in cubes}
    left, top = depth * half + 8, levels * rise + 28
    tile = np.full(
        (
            (width + depth) * half // 2 + levels * rise + 40,
            (width + depth) * half + 16,
            3,
        ),
        250,
        np.uint8,
    )
    for u, v, z, colour in sorted(cubes, key=lambda c: (c[0] + c[1] + c[2], c[2])):
        x = left + (u - v) * half
        y = top + (u + v) * half // 2 - z * rise
        h = half // 2
        faces = (
            (
                (u, v, z + 1),
                1.12,
                [
                    (x, y - rise),
                    (x + half, y - rise + h),
                    (x, y - rise + half),
                    (x - half, y - rise + h),
                ],
            ),
            (
                (u, v + 1, z),
                0.85,
                [
                    (x - half, y - rise + h),
                    (x, y - rise + half),
                    (x, y + half),
                    (x - half, y + h),
                ],
            ),
            (
                (u + 1, v, z),
                0.68,
                [
                    (x, y - rise + half),
                    (x + half, y - rise + h),
                    (x + half, y + h),
                    (x, y + half),
                ],
            ),
        )
        for beyond, light, points in faces:
            if beyond in taken:
                continue
            shape = np.array(points, np.int32)
            shade = tuple(min(255, int(part * light)) for part in colour)
            cv2.fillPoly(tile, [shape], shade)
            cv2.polylines(tile, [shape], True, (60, 60, 60), 1, cv2.LINE_AA)
    return tile


def _side(cubes: list, width: int, depth: int, cell: int, levels: int):
    # Looking level at the side of the largest v: of each column and layer the
    # nearest cube shows, the darker the further in it stands.
    tile = np.full((levels * cell + 40, width * cell + 16, 3), 250, np.uint8)
    nearest = {}
    for u, v, z, colour in cubes:
        if (u, z) not in nearest or v > nearest[u, z][0]:
            nearest[u, z] = (v, colour)
    for (u, z), (v, colour) in nearest.items():
        light = 1.0 - 0.6 * (depth - 1 - v) / max(1, depth - 1)
        x, y = 8 + u * cell, 28 + (levels - 1 - z) * cell
        shade = tuple(int(part * light) for part in colour)
        cv2.rectangle(tile, (x, y), (x + cell, y + cell), shade, -1)
        cv2.rectangle(tile, (x, y), (x + cell, y + cell), (60, 60, 60), 1)
    return tile


def _sheet(tiles: list, names: tuple) -> Picture:
    high = max(tile.shape[0] for tile in tiles)
    wide = max(tile.shape[1] for tile in tiles)
    sheet = np.full((2 * high, 2 * wide, 3), 250, np.uint8)
    for index, (tile, name) in enumerate(zip(tiles, names, strict=True)):
        cv2.putText(
            tile,
            f"seen from the {name}",
            (8, 18),
            cv2.FONT_HERSHEY_SIMPLEX,
            0.5,
            (0, 0, 0),
            1,
            cv2.LINE_AA,
        )
        y, x = (index // 2) * high, (index % 2) * wide
        sheet[y : y + tile.shape[0], x : x + tile.shape[1]] = tile
    ok, data = cv2.imencode(".jpg", sheet, [cv2.IMWRITE_JPEG_QUALITY, 90])
    if not ok:
        raise ValueError("cannot encode a drawing")
    return Picture(seconds=0.0, jpeg=data.tobytes())


def _drawing(blueprint) -> list[Picture]:
    """The blocks of a blueprint in two pictures, from its four corners and
    level from its four sides; none if it has no block."""
    colours = {
        symbol: tuple(int(colour[i : i + 2], 16) for i in (5, 3, 1))
        for symbol, colour in bp._colours(blueprint).items()
    }
    cubes = [
        (col, row, level, colours[symbol])
        for level, layer in enumerate(blueprint.layers)
        for row, line in enumerate(layer.rows)
        for col, symbol in enumerate(line)
        if symbol != bp.EMPTY
    ]
    if not cubes:
        return []
    width, depth, levels = blueprint.width, blueprint.depth, len(blueprint.layers)
    half = max(6, min(24, 560 // (width + depth)))
    corners, sides = [], []
    for _ in _CORNERS:
        corners.append(_corner(cubes, width, depth, half, levels))
        sides.append(_side(cubes, width, depth, 2 * half, levels))
        # A quarter turn: what was the right comes to stand where the front was.
        cubes = [(depth - 1 - v, u, z, colour) for u, v, z, colour in cubes]
        width, depth = depth, width
    return [_sheet(corners, _CORNERS), _sheet(sides, _SIDES)]


def _as_blueprint(plan: dict, name: str, source: str) -> dict:
    return {
        "name": name,
        "axes": dict(bp.AXES),
        "source": source,
        "palette": plan.get("palette", {}),
        "ops": plan.get("ops", []),
        "pieces": plan.get("pieces", []),
        "unsure": [f"by convention: {line}" for line in plan.get("filled_in") or []],
    }


def _findings(data: dict) -> tuple[str, list[str], list[Picture]]:
    blueprint, errors = bp.parse(data)
    x, y, z = blueprint.origin
    lines = [f"origin: grid [row 0, col 0], layer 0 is x={x}, y={y}, z={z}"]
    for index, layer in enumerate(blueprint.layers):
        lines.append(f"layer {index}:")
        lines += layer.rows
    lines += [f"error: {error}" for error in errors]
    lines += [f"warning: {warning}" for warning in bp.warnings_of(blueprint)]
    catalog = yaml.safe_load(bp.CATALOG_FILE.read_text(encoding="utf-8"))
    known = {name for names in catalog["pieces"].values() for name in names}
    strange = sorted({p.item for p in blueprint.pieces if p.item not in known})
    if strange:
        lines.append("warning: not among the game's pieces: " + ", ".join(strange))
    return "\n".join(lines), errors, _drawing(blueprint)


def _settle(plan: dict, ask, say, wish: str = "", video=()) -> tuple[dict, int]:
    """Show the model its plan as the program expands and draws it, beside
    the pictures `video` (question parts), until it has nothing to change,
    REPAIRS times at most; `wish` is asked for in the first round. Returns
    the plan and how often it was rewritten."""
    system = _system()
    rounds = 0
    for _ in range(REPAIRS):
        view, errors, drawing = _findings(_as_blueprint(plan, "draft", ""))
        text = f"Your blueprint:\n{json.dumps(plan, ensure_ascii=False)}\n\n{view}\n\n"
        if wish:
            text += (
                f"The owner has seen it and asks for this change: {wish}\n"
                "Make it, keep the rest, and reply with the full corrected JSON object."
            )
        else:
            text += REPAIR
        parts = [text]
        if drawing:
            parts += ["Your blueprint, drawn:", *drawing]
        if video:
            parts += ["The video:", *video]
        try:
            fixed = ask("design", system, parts)
        except (OverBudget, UnreadableReply) as exc:
            say(f"stopped revising: {exc}")
            break
        if fixed.get("ok"):
            if errors:
                say(f"left with {len(errors)} error(s) the model did not mend")
            break
        found = fixed.pop("differences", None) or []
        plan, rounds, wish = fixed, rounds + 1, ""
        say(f"rewritten ({rounds})" + "".join(f"\n  - {line}" for line in found))
    return plan, rounds


def _stages(log: dict, pictures) -> list[list[Picture]]:
    """The stretches of the video, as `watch` cut them, in which the log has
    something being built."""
    times = {step.get("t") for step in log.get("steps") or [] if isinstance(step, dict)}
    chunks = [pictures[at : at + SEGMENT] for at in range(0, len(pictures), SEGMENT)]
    return [chunk for chunk in chunks if round(chunk[0].seconds) in times]


def _follow(stages: list, goal: list, ask, say) -> dict | None:
    """The blueprint grown stage by stage as the video builds it, each time
    from the blueprint so far, drawn, and the stage's pictures; `goal` are
    question parts showing where it is heading. None if no stage gave one."""
    system = _system(staged=True)
    plan = None
    for number, chunk in enumerate(stages, 1):
        if plan is None:
            parts = ["Nothing is built yet."]
        else:
            view, _, drawing = _findings(_as_blueprint(plan, "draft", ""))
            parts = [
                f"The blueprint so far:\n{json.dumps(plan, ensure_ascii=False)}\n\n{view}",
                *drawing,
            ]
        if goal:
            parts += ["The finished building, to know where this is heading:", *goal]
        parts.append(f"Stage {number} of {len(stages)}, the next frames:")
        for picture in chunk:
            parts += [_stamp(picture.seconds), picture]
        parts.append(FOLLOW)
        try:
            got = ask("design", system, parts)
        except UnreadableReply as exc:
            say(f"stage {number}: skipped, {exc}")
            continue
        except OverBudget as exc:
            say(f"stopped following: {exc}")
            break
        if got.get("ok"):
            say(f"stage {number}: nothing added")
            continue
        plan = got
        say(
            f"stage {number}: {len(plan.get('ops') or [])} operation(s), "
            f"{len(plan.get('pieces') or [])} piece(s)"
        )
    return plan


def design(log: dict, pictures, ask, name: str, say) -> dict:
    """A blueprint, as the mapping blueprint.py reads, from the pictures of a
    video and its build log. Where the log tells when something was built,
    the building is followed stage by stage; otherwise, or if that gives
    nothing, it is designed in one go from the pictures the log marks."""
    chosen = _chosen(log, pictures)
    finished = [pair for pair in chosen if pair[0] != "plan"]
    # Unmarked pictures may show any state of the build: no goal for a stage.
    goal = [pair for pair in chosen if pair[0] == "finished"]
    plan = _follow(_stages(log, pictures), _shown(_spread(goal, GOAL)), ask, say)
    if plan is None:
        parts = [
            "Build log:\n"
            + json.dumps(
                {"facts": log.get("facts", []), "steps": log.get("steps", [])},
                ensure_ascii=False,
            ),
            "The video:",
            *_shown(chosen),
            "Design the building.",
        ]
        plan = ask("design", _system(), parts)
        say("designed")
    plan, rounds = _settle(plan, ask, say, video=_shown(_spread(finished, COMPARE)))
    features = [str(line) for line in plan.get("features") or []]
    source = (
        f"Designed by a model from the pictures of a build video ({rounds} repair "
        "round(s)). " + str(plan.get("reading", ""))
    )
    if features:
        source += " Features: " + "; ".join(features)
    return _as_blueprint(plan, name, source)


def revise(data: dict, wish: str, ask, say) -> dict:
    """The blueprint `data` with the change its owner asks for in `wish`.
    Raises ValueError unless it is given as operations."""
    if not data.get("ops"):
        raise ValueError("only a blueprint given as operations can be revised")
    plan = {
        "palette": data.get("palette", {}),
        "ops": data["ops"],
        "pieces": data.get("pieces", []),
        "filled_in": [
            str(line).removeprefix("by convention: ")
            for line in data.get("unsure") or []
        ],
    }
    revised, rounds = _settle(plan, ask, say, wish)
    if not rounds:
        raise ValueError("the model changed nothing")
    source = f"{data.get('source', '')} Revised on request: {wish}".strip()
    return _as_blueprint(revised, str(data.get("name", "")), source)
