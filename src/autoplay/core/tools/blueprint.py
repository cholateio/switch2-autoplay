import argparse
import base64
import importlib.util
import itertools
import json
import math
import sys
from pathlib import Path

import yaml

from autoplay.core.agent.ask import Asker, AskError, OverBudget
from autoplay.core.agent.budget import PRICES
from autoplay.core.capture.base import CaptureError
from autoplay.core.capture.sampling import sample_video
from autoplay.core.pack.loader import MANIFEST
from autoplay.core.tools.play import ENV_FILE, KEY_NAME, find_api_key

# The file in a game pack that knows the game's blueprint format. It exposes
# `check(path)`, returning an object with `errors`, `warnings` and `summary`
# (lists of lines), and `preview(path)`, returning one HTML page as text. Both
# raise ValueError for a file that cannot be read.
PACK_MODULE = "blueprint.py"
# The optional file that writes blueprints with a model. It exposes
# `watch(pictures, ask, say)`, returning the build log of a video as a JSON
# mapping, `design(log, pictures, ask, name, say)` and
# `revise(data, wish, ask, say)`, both returning a blueprint as the mapping
# the pack's format stores. `ask(role, system, parts)` puts one question to
# the model of that role, "watch" or "design", and `say(line)` reports progress.
VIDEO_MODULE = "blueprint_video.py"
ROLES = {"watch": "claude-sonnet-5-5", "design": "claude-opus-5-5"}
MAX_USD = 3.0
BUDGET_EXIT = 4
# Stills of the video in a preview page, so that the likeness can be judged;
# the markers let a revision carry them over without the video.
STILLS = ("<!-- stills -->", "<!-- /stills -->")
STILL_COUNT = 8
_ids = itertools.count()


class BlueprintToolError(Exception):
    """The pack or its blueprint module cannot be used."""


def find_pack(blueprint: Path) -> Path:
    """The pack directory a blueprint file lies in: its nearest ancestor that
    holds a manifest."""
    for parent in Path(blueprint).resolve().parents:
        if (parent / MANIFEST).is_file():
            return parent
    raise BlueprintToolError(
        f"{blueprint} is not inside a game pack; name the pack with --pack"
    )


def load_module(pack: Path, file: str = PACK_MODULE, needs=("check", "preview")):
    """Import a blueprint module of the pack and make sure it has the
    functions in `needs`."""
    path = Path(pack) / file
    if not path.is_file():
        raise BlueprintToolError(f"the pack {pack} has no {file}")
    spec = importlib.util.spec_from_file_location(f"_pack_blueprint_{next(_ids)}", path)
    if spec is None or spec.loader is None:
        raise BlueprintToolError(f"{path}: not a Python file")
    module = importlib.util.module_from_spec(spec)
    # Dataclasses look their module up in sys.modules while it is executed.
    sys.modules[spec.name] = module
    try:
        spec.loader.exec_module(module)
    except Exception as exc:
        del sys.modules[spec.name]
        raise BlueprintToolError(f"{path}: {type(exc).__name__}: {exc}") from exc
    for name in needs:
        if not callable(getattr(module, name, None)):
            raise BlueprintToolError(f"{path}: has no function {name}")
    return module


def make_asker(max_usd: float, api_key: str) -> Asker:
    return Asker(max_usd, api_key=api_key)


def _report(module, file: Path) -> int:
    report = module.check(file)
    for line in report.summary:
        print(line)
    for line in report.warnings:
        print(f"warning: {line}")
    for line in report.errors:
        print(f"error: {line}")
    if report.errors:
        print(f"FAILED: {len(report.errors)} error(s)")
        return 1
    print(f"OK: {len(report.warnings)} warning(s)")
    return 0


def _crop(text: str) -> tuple[int, int, int, int]:
    try:
        x, y, w, h = (int(part) for part in text.split(","))
    except ValueError:
        raise argparse.ArgumentTypeError("expected X,Y,WIDTH,HEIGHT") from None
    return x, y, w, h


def _stills(pictures: list) -> str:
    """The marked block of a preview page that shows STILL_COUNT pictures
    spread evenly over the video."""
    last = len(pictures) - 1
    count = min(STILL_COUNT, len(pictures))
    chosen = [pictures[round(i * last / max(1, count - 1))] for i in range(count)]
    figures = "".join(
        f'<figure style="margin:0"><img alt="{p.seconds:.0f} s" style="width:100%" '
        f'src="data:image/jpeg;base64,{base64.standard_b64encode(p.jpeg).decode()}">'
        f"<figcaption>{p.seconds:.0f} s</figcaption></figure>"
        for p in chosen
    )
    grid = (
        "display:grid;grid-template-columns:repeat(auto-fill,minmax(300px,1fr));gap:8px"
    )
    return (
        f'{STILLS[0]}<section><h2>The video</h2><div style="{grid}">{figures}</div>'
        f"</section>{STILLS[1]}"
    )


def _kept_stills(page: Path) -> str:
    """The stills block of an earlier preview page, or nothing."""
    try:
        text = page.read_text(encoding="utf-8")
    except (OSError, UnicodeDecodeError):
        return ""
    start, end = text.find(STILLS[0]), text.find(STILLS[1])
    return text[start : end + len(STILLS[1])] if 0 <= start < end else ""


def _with_stills(page: str, stills: str) -> str:
    head, close, tail = page.rpartition("</body>")
    return head + stills + close + tail if close else page + stills


def _same_file(one: Path, other: Path) -> bool:
    """Whether two paths name one file, by another name or link as well."""
    try:
        return one.samefile(other)
    except OSError:
        return one.resolve() == other.resolve()


def _write(args: argparse.Namespace) -> int:
    """`from-video` and `revise`: a blueprint written by a model."""

    def say(line: str) -> None:
        print(line, flush=True)

    pack = Path(args.pack) if args.pack else find_pack(args.file)
    module = load_module(pack)
    video = load_module(pack, VIDEO_MODULE, ("watch", "design", "revise"))
    out = args.out or args.file
    page = out.with_suffix(".preview.html")
    log_file = out.with_suffix(".log.json")
    video_made = args.action == "from-video"

    def inside(path: Path) -> bool:
        return pack.resolve() in path.resolve().parents

    # The repo is public: what was made from somebody's video never enters
    # the pack, neither directly nor by revising a file from outside into it.
    if inside(out) and (video_made or not inside(args.file)):
        raise BlueprintToolError(
            f"{out} lies inside the pack; a blueprint made from somebody's video "
            "is kept out of it"
        )
    read = [args.file] + ([args.log] if video_made and args.log else [])
    written = [page] + ([out] if video_made else [])
    if video_made and not args.log:
        written.append(log_file)
    for target in written:
        for source in read:
            if _same_file(target, source):
                raise BlueprintToolError(f"{target} would overwrite the input {source}")
    roles = {"watch": args.watch_model, "design": args.model}
    for model in roles.values():
        if model not in PRICES:
            raise BlueprintToolError(
                f"no price is known for model {model!r}; known models: {', '.join(PRICES)}"
            )
    if not (math.isfinite(args.max_usd) and args.max_usd > 0):
        raise BlueprintToolError("--max-usd must be a number above zero")
    api_key = find_api_key()
    if api_key is None:
        raise BlueprintToolError(
            f"no API key: set {KEY_NAME} in the environment or in {ENV_FILE} "
            "(see .env.example)"
        )
    asker = make_asker(args.max_usd, api_key)

    def ask(role: str, system: str, parts: list) -> dict:
        return asker.ask(roles[role], system, parts)

    try:
        if args.action == "revise":
            data = yaml.safe_load(args.file.read_text(encoding="utf-8"))
            if not isinstance(data, dict):
                raise ValueError(f"{args.file}: not a mapping")
            data = video.revise(data, args.wish, ask, say)
            stills = _kept_stills(args.file.with_suffix(".preview.html"))
        else:
            pictures = sample_video(
                args.file, every_s=args.every, width=args.width, crop=args.crop
            )
            say(f"{len(pictures)} picture(s) of {args.file}")
            stills = _stills(pictures)
            if args.log:
                log = json.loads(args.log.read_text(encoding="utf-8"))
            else:
                log = video.watch(pictures, ask, say)
                # Kept at once: watching is the dearer half, and a failed
                # design can start again from it with --log.
                log_file.write_text(
                    json.dumps(log, ensure_ascii=False, indent=1), encoding="utf-8"
                )
                say(f"wrote {log_file}")
            data = video.design(log, pictures, ask, args.name or out.stem, say)
    finally:
        say(f"spent US${asker.spent_usd:.2f} in {asker.calls} model call(s)")
    out.write_text(
        yaml.safe_dump(data, allow_unicode=True, sort_keys=False, width=200),
        encoding="utf-8",
    )
    say(f"wrote {out}")
    code = _report(module, out)
    page.write_text(_with_stills(module.preview(out), stills), encoding="utf-8")
    say(f"wrote {page}")
    return code


def _handle(args: argparse.Namespace) -> int:
    try:
        if args.action in ("from-video", "revise"):
            return _write(args)
        module = load_module(Path(args.pack) if args.pack else find_pack(args.file))
        if args.action == "preview":
            page = module.preview(args.file)
            out = args.out or args.file.with_suffix(".preview.html")
            out.write_text(page, encoding="utf-8")
            print(f"wrote {out}")
            return 0
        return _report(module, args.file)
    except OverBudget as exc:
        print(f"ap blueprint: {exc}", file=sys.stderr)
        return BUDGET_EXIT
    except (BlueprintToolError, AskError, CaptureError, ValueError, OSError) as exc:
        print(f"ap blueprint: {exc}", file=sys.stderr)
        return 1


def register(sub) -> None:
    p = sub.add_parser(
        "blueprint",
        help="check or draw a blueprint file of a game pack",
        description=(
            "A blueprint describes a structure to build, in a format its game "
            "pack defines. `check` prints the size, the materials and what is "
            "wrong; `preview` writes one local HTML page. `from-video` has a "
            "model write one from a build video and `revise` has it change one; "
            "both call a paid API and stop before passing --max-usd."
        ),
    )
    actions = p.add_subparsers(dest="action", metavar="action", required=True)

    def common(parser) -> None:
        parser.add_argument("file", type=Path, help="the blueprint file")
        parser.add_argument(
            "--pack",
            help="game pack directory (default: the pack the file lies in)",
        )
        parser.set_defaults(func=_handle)

    common(actions.add_parser("check", help="print the materials and the errors"))
    preview_p = actions.add_parser("preview", help="write a local HTML preview")
    common(preview_p)
    preview_p.add_argument(
        "-o",
        "--out",
        type=Path,
        help="where to write the page (default: FILE with .preview.html)",
    )

    def paid(parser) -> None:
        parser.add_argument(
            "--max-usd",
            type=float,
            default=MAX_USD,
            help=f"spending limit of this run in US dollars (default: {MAX_USD:g})",
        )
        parser.add_argument(
            "--model",
            default=ROLES["design"],
            help=f"the model that writes the blueprint (default: {ROLES['design']})",
        )
        parser.add_argument(
            "--watch-model",
            default=ROLES["watch"],
            help=f"the model that watches the video (default: {ROLES['watch']})",
        )

    video_p = actions.add_parser(
        "from-video",
        help="have a model write a blueprint from a build video",
        description=(
            "The pictures of the video are the source: only what none of them "
            "shows is filled in. Writes the blueprint, the build log "
            "beside it (.log.json) and a preview page, then checks it."
        ),
    )
    video_p.add_argument("file", type=Path, metavar="video", help="the video file")
    video_p.add_argument("--pack", required=True, help="game pack directory")
    video_p.add_argument(
        "-o",
        "--out",
        type=Path,
        required=True,
        help="the blueprint file to write, outside the pack",
    )
    video_p.add_argument("--name", help="its name (default: the file name)")
    video_p.add_argument(
        "--log",
        type=Path,
        help="a build log from an earlier run; the video is not watched again",
    )
    video_p.add_argument(
        "--every",
        type=float,
        default=2.0,
        help="seconds between two pictures (default: 2)",
    )
    video_p.add_argument(
        "--width",
        type=int,
        default=1280,
        help="pictures wider than this are scaled down to it (default: 1280)",
    )
    video_p.add_argument(
        "--crop",
        type=_crop,
        metavar="X,Y,W,H",
        help="the part of the picture to use, in the video's pixels",
    )
    paid(video_p)
    video_p.set_defaults(func=_handle)
    revise_p = actions.add_parser(
        "revise",
        help="have a model change a blueprint as one sentence asks",
        description="Rewrites the file in place unless -o names another.",
    )
    common(revise_p)
    revise_p.add_argument("wish", help="the change, in a sentence")
    revise_p.add_argument("-o", "--out", type=Path, help="write here instead")
    paid(revise_p)
