"""A Pokopia blueprint from a build video. `ap blueprint from-video` calls
`watch` and `design`, `ap blueprint revise` calls `revise`.

The video is a reference, not a specification: what it leaves unclear is
filled in by building convention, and the result is held to the checks of
blueprint.py, never compared with the video cell by cell. Each function gets
`ask(role, system, parts)`, which puts one question to a model and returns
the JSON object it answers with; `role` is "watch" (many cheap looks) or
"design" (few hard ones), and `parts` are texts and pictures."""

import importlib.util
import json
import sys
from pathlib import Path

import yaml

from autoplay.core.agent.ask import OverBudget, UnreadableReply

_spec = importlib.util.spec_from_file_location(
    "pokopia_blueprint", Path(__file__).with_name("blueprint.py")
)
bp = importlib.util.module_from_spec(_spec)
# Dataclasses look their module up in sys.modules while it is executed.
sys.modules[_spec.name] = bp
_spec.loader.exec_module(bp)

# Pictures per look at the video, and every how many pictures the designer sees.
SEGMENT = 15
DESIGN_EVERY = 6
REPAIRS = 3

WATCH = """You are watching a narrated build tutorial for a block-based sandbox game \
(Pokopia), a few seconds at a time. Frames are in time order; burned-in subtitles or on-screen \
text (any language), if present, carry the narration; the HUD may name the item in hand. You get \
the build log so far and the next frames.

Reply with one JSON object only:
{"subtitles": [str],            // every distinct subtitle line you can read, verbatim
 "steps": [{"what": str,        // what was added or changed in these frames
            "item": str,        // item/block name: from subtitles or HUD if readable, else a description
            "kind": "block|panel|stairs|furniture|plant|decoration|terrain|other",
            "where": str,       // position relative to the footprint, floor and earlier steps
            "count": str,       // number of cells or pieces, or "unknown"
            "evidence": "subtitle|seen placed|seen finished|inferred"}],
 "facts": [str]}                // sizes, floor counts, materials stated or clearly visible
Report only what these frames show. Showcase shots with nothing being built give "steps": []."""

REPAIR = """Here is your blueprint expanded by the program, layer by layer (bottom first; each row \
is one string, row 0 is the back, '.' is empty), with the program's errors and warnings. Blocks \
"with nothing beneath" are normal for roof overhangs and wrong for walls. Check that the result is \
the building you meant: closed walls and roof, openings where the doors and windows are, pieces \
inside the grid. Reply with the full corrected JSON object, or with {"ok": true} if nothing needs \
to change."""


def _system() -> str:
    catalog = yaml.safe_load(bp.CATALOG_FILE.read_text(encoding="utf-8"))
    form = bp.__doc__[bp.__doc__.index("Instead of `size`") :]
    pieces = "\n".join(
        f"{kind}: " + "、".join(names) for kind, names in catalog["pieces"].items()
    )
    return f"""You design a building for a block-based sandbox game (Pokopia). Your reference is \
a build video, given as its build log and frames in time order, or a blueprint you wrote before \
together with what its owner wants changed.

The video is a reference, not a specification. Take from it what it states or shows clearly: the \
footprint, the height, the materials, the overall shape and style, and how each component is \
started. Wherever it is ambiguous, hidden or unclear, do not guess at what the author did: build \
it the way such a building is conventionally built and in the style of the rest. A wall keeps its \
height along its run, a roof goes all the way round and closes at the top, a floor fills its room, \
a fence encloses its field, windows are spaced evenly. The result must be a complete, sensible \
building that someone could build, not a transcript of the video.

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
can take any colour, so say the colour in "filled_in" when it matters.
Blocks: {"、".join(bp.block_colours())}
Paintable blocks: {"、".join(catalog["paintable_blocks"])}
Pieces:
{pieces}

Reply with one JSON object only:
{{"reading": str,              // 3-5 sentences: the building, and where the size came from
 "palette": {{symbol: name}},   // one character per block
 "ops": [...],
 "pieces": [...],
 "filled_in": [str]}}          // what you decided by convention rather than saw"""


def _stamp(seconds: float) -> str:
    return f"t={seconds:.0f}s"


def watch(pictures, ask, say) -> dict:
    """The build log of a video: what was built step by step, the facts
    stated and the subtitles read. A look whose answer cannot be read is left
    out and said so."""
    log = {"facts": [], "steps": [], "subtitles": []}
    for start in range(0, len(pictures), SEGMENT):
        chunk = pictures[start : start + SEGMENT]
        so_far = {"facts": log["facts"], "steps": log["steps"]}
        parts = [
            "Build log so far:\n"
            + json.dumps(so_far, ensure_ascii=False)
            + "\n\nNext frames:"
        ]
        for picture in chunk:
            parts += [_stamp(picture.seconds), picture]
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
        say(f"t={at}s: {len(steps)} step(s)")
    return log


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


def _findings(data: dict) -> tuple[str, list[str]]:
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
    return "\n".join(lines), errors


def _settle(plan: dict, ask, say, wish: str = "") -> tuple[dict, int]:
    """Show the model its plan as the program expands it until it has nothing
    to change, REPAIRS times at most; `wish` is asked for in the first round.
    Returns the plan and how often it was rewritten."""
    system = _system()
    rounds = 0
    for _ in range(REPAIRS):
        view, errors = _findings(_as_blueprint(plan, "draft", ""))
        text = f"Your blueprint:\n{json.dumps(plan, ensure_ascii=False)}\n\n{view}\n\n"
        if wish:
            text += (
                f"The owner has seen it and asks for this change: {wish}\n"
                "Make it, keep the rest, and reply with the full corrected JSON object."
            )
        else:
            text += REPAIR
        try:
            fixed = ask("design", system, [text])
        except (OverBudget, UnreadableReply) as exc:
            say(f"stopped revising: {exc}")
            break
        if fixed.get("ok"):
            if errors:
                say(f"left with {len(errors)} error(s) the model did not mend")
            break
        plan, rounds, wish = fixed, rounds + 1, ""
        say(f"rewritten ({rounds})")
    return plan, rounds


def design(log: dict, pictures, ask, name: str, say) -> dict:
    """A blueprint, as the mapping blueprint.py reads, from the build log of
    a video and its pictures."""
    parts = [
        "Build log:\n"
        + json.dumps(
            {"facts": log.get("facts", []), "steps": log.get("steps", [])},
            ensure_ascii=False,
        )
    ]
    for picture in pictures[::DESIGN_EVERY]:
        parts += [_stamp(picture.seconds), picture]
    parts.append("Design the building.")
    plan = ask("design", _system(), parts)
    say("designed")
    plan, rounds = _settle(plan, ask, say)
    source = (
        f"Designed by a model from a build video ({rounds} repair round(s)); the "
        "video is a reference, not copied cell by cell. " + str(plan.get("reading", ""))
    )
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
