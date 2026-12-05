"""A Pokopia blueprint written by a model from a build video, with the model
replaced by scripted answers."""

import json
from pathlib import Path

import cv2
import numpy as np
import pytest
import yaml

from autoplay.cli import main
from autoplay.core.agent.ask import OverBudget, UnreadableReply
from autoplay.core.capture.sampling import Picture
from autoplay.core.tools import blueprint as tool
from autoplay.core.tools.blueprint import VIDEO_MODULE, load_module

PACK = Path(__file__).parents[2] / "game_packs" / "pokopia"
video = load_module(PACK, VIDEO_MODULE, ("watch", "design", "revise"))
bp = video.bp
HUT = yaml.safe_load((PACK / "blueprints" / "hut.yaml").read_text(encoding="utf-8"))
OK = {"ok": True}


def plan(**changes) -> dict:
    base = {
        "reading": "A small hut.",
        "palette": HUT["palette"],
        "ops": HUT["ops"],
        "pieces": [],
        "filled_in": ["the roof closes at the ridge"],
    }
    return {**base, **changes}


class Script:
    """Answers questions in order; an exception in the script is raised."""

    def __init__(self, *answers):
        self.answers, self.asked, self.said = list(answers), [], []

    def ask(self, role, system, parts):
        self.asked.append((role, system, parts))
        answer = self.answers.pop(0)
        if isinstance(answer, Exception):
            raise answer
        return answer

    def texts(self, call: int) -> str:
        return "\n".join(p for p in self.asked[call][2] if isinstance(p, str))


def pictures(count: int) -> list[Picture]:
    return [Picture(seconds=2.0 * i, jpeg=b"jpeg") for i in range(count)]


def test_watching_goes_through_the_video_in_segments_and_keeps_a_log():
    step = {"what": "floor", "item": "木地板", "kind": "block"}
    script = Script(
        {"steps": [step], "facts": ["5 wide"], "subtitles": ["first"]},
        {"steps": [step, "junk"], "facts": ["5 wide", "two floors"]},
    )
    log = video.watch(pictures(video.SEGMENT + 3), script.ask, script.said.append)
    assert [role for role, _, _ in script.asked] == ["watch", "watch"]
    assert [
        len([p for p in parts if isinstance(p, Picture)])
        for _, _, parts in script.asked
    ] == [
        video.SEGMENT,
        3,
    ]
    assert log["steps"] == [{"t": 0, **step}, {"t": 2 * video.SEGMENT, **step}]
    assert log["facts"] == ["5 wide", "two floors"]
    assert log["subtitles"] == [{"t": 0, "line": "first"}]
    # The second look is told what the first one found.
    assert '"5 wide"' in script.texts(1)
    assert f"t={2 * video.SEGMENT}s" in script.texts(1)


def test_a_look_that_cannot_be_read_is_left_out_and_said():
    script = Script(
        UnreadableReply("the reply was cut off"), {"steps": [{"what": "wall"}]}
    )
    log = video.watch(pictures(video.SEGMENT + 1), script.ask, script.said.append)
    assert [step["what"] for step in log["steps"]] == ["wall"]
    assert script.said[0] == "t=0s: skipped, the reply was cut off"


def test_a_design_the_model_is_content_with_is_written_as_operations():
    script = Script(plan(), OK)
    log = {"facts": ["5 by 4"], "steps": [{"what": "floor"}], "subtitles": ["not sent"]}
    data = video.design(log, pictures(13), script.ask, "hut", script.said.append)
    assert [role for role, _, _ in script.asked] == ["design", "design"]
    first = script.asked[0][2]
    assert len([p for p in first if isinstance(p, Picture)]) == 3
    assert '"5 by 4"' in script.texts(0)
    assert "not sent" not in script.texts(0)
    # The check round shows the expanded layers, the blueprint drawn, and
    # the same pictures of the video again.
    assert "layer 0:" in script.texts(1)
    second = [p for p in script.asked[1][2] if isinstance(p, Picture)]
    for drawn in second[:2]:
        assert cv2.imdecode(np.frombuffer(drawn.jpeg, np.uint8), 1) is not None
    assert [p.seconds for p in second[2:]] == [0.0, 12.0, 24.0]
    assert data["ops"] == HUT["ops"]
    assert data["name"] == "hut"
    assert data["axes"] == dict(bp.AXES)
    assert data["unsure"] == ["by convention: the roof closes at the ridge"]
    assert "0 repair round(s)" in data["source"]
    assert bp.parse(data)[1] == []


def test_watching_marks_the_pictures_worth_designing_from():
    script = Script(
        {
            "views": [
                {"frame": 2, "kind": "plan"},
                {"frame": 3, "kind": "finished"},
                {"frame": 99, "kind": "plan"},
                {"frame": 1, "kind": "pretty"},
                {"frame": "1", "kind": "plan"},
                "junk",
            ]
        }
    )
    log = video.watch(pictures(3), script.ask, script.said.append)
    assert log["views"] == [{"t": 2.0, "kind": "plan"}, {"t": 4.0, "kind": "finished"}]
    assert "frame 2 (t=2s)" in script.texts(0)
    assert script.said == ["t=0s: 0 step(s), 2 view(s)"]


def test_the_designer_gets_the_marked_pictures_and_compares_with_the_finished():
    views = [{"t": 2.0 * i, "kind": "finished"} for i in range(10, 40)]
    views += [{"t": 2.0 * i, "kind": "plan"} for i in range(5)]
    views += [{"t": 4.0, "kind": "plan"}, {"t": 999.0, "kind": "plan"}]
    script = Script(plan(), OK)
    video.design({"views": views}, pictures(40), script.ask, "hut", print)
    first = script.asked[0][2]
    shown = [p.seconds for p in first if isinstance(p, Picture)]
    assert shown == sorted(shown)
    assert shown[:5] == [0.0, 2.0, 4.0, 6.0, 8.0]
    assert len(shown) == 5 + video.VIEWS["finished"]
    assert (shown[5], shown[-1]) == (20.0, 78.0)
    assert "t=4s plan" in script.texts(0)
    assert "t=20s finished" in script.texts(0)
    again = [p.seconds for p in script.asked[1][2] if isinstance(p, Picture)][2:]
    assert len(again) == video.COMPARE
    assert set(again) <= set(shown[5:])
    assert "t=4s plan" not in script.texts(1)


def test_the_drawings_show_the_blueprint_from_four_corners_and_four_sides():
    boxes = [([0, 3], 0, 0), (0, [0, 2], 0), (0, 0, [0, 2])]
    lone = {
        **HUT,
        "ops": [
            {"op": "fill", "item": "S", "x": x, "y": y, "z": z} for x, y, z in boxes
        ],
    }
    blueprint, errors = bp.parse(lone)
    assert errors == []
    drawings = video._drawing(blueprint)
    assert len(drawings) == 2
    for drawn in drawings:
        sheet = cv2.imdecode(np.frombuffer(drawn.jpeg, np.uint8), 1)
        high, wide = sheet.shape[0] // 2, sheet.shape[1] // 2
        tiles = [
            sheet[y : y + high, x : x + wide] for y in (0, high) for x in (0, wide)
        ]
        # Every view shows the blocks, and no two views show them alike.
        inked = [tile[30:].min(axis=2) < 200 for tile in tiles]
        assert all(mask.sum() > 50 for mask in inked)
        assert all(
            (inked[i] != inked[j]).sum() > 50 for i in range(4) for j in range(i)
        )
    empty, _ = bp.parse({**HUT, "ops": []})
    assert video._drawing(empty) == []


def test_what_the_model_found_different_is_said_and_not_kept():
    script = Script(plan(), plan(differences=["the front is open"]), OK)
    said = []
    data = video.design({}, pictures(1), script.ask, "hut", said.append)
    assert said[-1] == "rewritten (1)\n  - the front is open"
    assert "differences" not in script.texts(2).split("layer 0:")[0]
    assert "1 repair round(s)" in data["source"]


def test_a_building_the_log_times_is_followed_stage_by_stage():
    count = 3 * video.SEGMENT
    seconds = [2.0 * video.SEGMENT * stage for stage in range(3)]
    log = {
        "steps": [{"t": round(seconds[0])}, {"t": round(seconds[2])}],
        "views": [{"t": seconds[1], "kind": "finished"}],
    }
    floor = plan(ops=HUT["ops"][:1])
    script = Script(floor, plan(), OK)
    said = []
    data = video.design(log, pictures(count), script.ask, "hut", said.append)
    assert [role for role, _, _ in script.asked] == ["design"] * 3
    # The first stage starts from nothing and sees its frames and the goal.
    assert "Nothing is built yet." in script.texts(0)
    first = [p.seconds for p in script.asked[0][2] if isinstance(p, Picture)]
    assert first == [seconds[1], *(2.0 * i for i in range(video.SEGMENT))]
    assert "Stage 1 of 2" in script.texts(0)
    assert "Do not build ahead" in script.texts(0)
    # The stretch without a step is passed over; the next stage starts from
    # the blueprint so far, drawn.
    assert "Stage 2 of 2" in script.texts(1)
    assert json.dumps(floor["ops"]) in script.texts(1)
    second = [p.seconds for p in script.asked[1][2] if isinstance(p, Picture)]
    assert second[3:] == [seconds[2] + 2.0 * i for i in range(video.SEGMENT)]
    assert said[:2] == [
        "stage 1: 1 operation(s), 0 piece(s)",
        f"stage 2: {len(HUT['ops'])} operation(s), 0 piece(s)",
    ]
    assert "designed" not in said
    assert data["ops"] == HUT["ops"]
    # Only the last question, on the whole building, asks for it complete.
    assert ["complete and buildable" in system for _, system, _ in script.asked] == [
        False,
        False,
        True,
    ]
    assert "fill in nothing" in script.asked[0][1]


def test_a_stage_is_shown_no_goal_when_no_picture_is_marked_finished():
    log = {"steps": [{"t": 0}], "views": [{"t": 2.0, "kind": "plan"}]}
    for views in (log["views"], []):
        script = Script(plan(), OK)
        video.design({**log, "views": views}, pictures(13), script.ask, "hut", print)
        assert "The finished building" not in script.texts(0)
        shown = [p for p in script.asked[0][2] if isinstance(p, Picture)]
        assert len(shown) == 13


def test_following_keeps_what_it_has_when_a_stage_fails_or_adds_nothing():
    count = 4 * video.SEGMENT
    log = {"steps": [{"t": 2 * video.SEGMENT * stage} for stage in range(4)]}
    script = Script(
        plan(), UnreadableReply("cut off"), OK, OverBudget("US$5 spent"), OK
    )
    said = []
    data = video.design(log, pictures(count), script.ask, "hut", said.append)
    assert said[1:4] == [
        "stage 2: skipped, cut off",
        "stage 3: nothing added",
        "stopped following: US$5 spent",
    ]
    assert data["ops"] == HUT["ops"]
    assert script.answers == []


def test_a_following_that_gives_nothing_falls_back_to_designing_in_one_go():
    log = {"steps": [{"t": 0}]}
    script = Script(OK, plan(), OK)
    said = []
    data = video.design(log, pictures(2), script.ask, "hut", said.append)
    assert said[:2] == ["stage 1: nothing added", "designed"]
    assert data["ops"] == HUT["ops"]


def test_the_system_text_gives_the_format_and_the_games_own_names():
    script = Script(plan(), OK)
    video.design({}, pictures(1), script.ask, "hut", script.said.append)
    system = script.asked[0][1]
    assert "op: roof" in system
    assert "石磚" in system
    assert "Paintable blocks:" in system
    assert "its own palette symbol" in system
    assert "家具:" in system


def test_errors_of_the_checks_go_back_to_the_model_until_it_mends_them():
    broken = plan(palette={**HUT["palette"], "Q": "no such block"})
    script = Script(broken, plan(), OK)
    data = video.design({}, pictures(1), script.ask, "hut", script.said.append)
    assert "error: palette" in script.texts(1)
    assert "no such block" in script.texts(1)
    assert "1 repair round(s)" in data["source"]
    assert bp.parse(data)[1] == []


def test_a_piece_the_game_does_not_have_is_pointed_out():
    odd = {"item": "flying carpet", "kind": "furniture", "layer": 1, "cells": [[2, 2]]}
    script = Script(plan(pieces=[odd]), OK)
    video.design({}, pictures(1), script.ask, "hut", script.said.append)
    assert "warning: not among the game's pieces: flying carpet" in script.texts(1)


def test_the_rewriting_stops_after_its_rounds():
    broken = plan(palette={"Q": "no such block"})
    script = Script(*[broken] * (video.REPAIRS + 1))
    data = video.design({}, pictures(1), script.ask, "hut", script.said.append)
    assert script.answers == []
    assert bp.parse(data)[1] != []


def test_running_out_of_money_while_checking_keeps_the_design():
    script = Script(plan(), OverBudget("US$2.9 spent"))
    data = video.design({}, pictures(1), script.ask, "hut", script.said.append)
    assert data["ops"] == HUT["ops"]
    assert script.said[-1] == "stopped revising: US$2.9 spent"


def test_a_wish_is_put_to_the_model_with_the_blueprint_and_then_checked():
    taller = plan(
        ops=[*HUT["ops"], {"op": "fill", "item": "S", "x": 0, "y": 0, "z": 9}]
    )
    script = Script(taller, OK)
    data = video.revise(dict(HUT), "add a chimney", script.ask, script.said.append)
    assert "asks for this change: add a chimney" in script.texts(0)
    assert "asks for this change" not in script.texts(1)
    assert data["ops"] == taller["ops"]
    assert data["name"] == HUT["name"]
    assert data["source"].endswith("Revised on request: add a chimney")


def test_revising_needs_operations_and_a_change():
    grid = yaml.safe_load(
        (PACK / "blueprints" / "row.yaml").read_text(encoding="utf-8")
    )
    with pytest.raises(ValueError, match="given as operations"):
        video.revise(grid, "taller", Script().ask, print)
    with pytest.raises(ValueError, match="changed nothing"):
        video.revise(dict(HUT), "taller", Script(OK).ask, print)


class FakeAsker:
    def __init__(self, script):
        self.script, self.models = script, []
        self.spent_usd, self.calls = 0.0, 0

    def ask(self, model, system, parts):
        self.models.append(model)
        self.calls += 1
        self.spent_usd += 0.25
        return self.script.ask(model, system, parts)


@pytest.fixture
def asker(monkeypatch):
    def install(*answers):
        fake = FakeAsker(Script(*answers))
        fake.limits = []
        monkeypatch.setattr(
            tool, "make_asker", lambda max_usd, key: fake.limits.append(max_usd) or fake
        )
        monkeypatch.setattr(tool, "find_api_key", lambda: "key")
        return fake

    return install


def clip(path: Path) -> Path:
    writer = cv2.VideoWriter(str(path), cv2.VideoWriter_fourcc(*"MJPG"), 10, (64, 48))
    for _ in range(30):
        writer.write(np.zeros((48, 64, 3), np.uint8))
    writer.release()
    return path


def test_cli_writes_the_blueprint_its_log_and_a_preview(tmp_path, asker, capsys):
    fake = asker({"steps": [{"what": "floor"}], "facts": ["small"]}, plan(), OK)
    out = tmp_path / "hut.yaml"
    args = [
        "blueprint",
        "from-video",
        str(clip(tmp_path / "v.avi")),
        "--pack",
        str(PACK),
    ]
    assert main([*args, "-o", str(out), "--max-usd", "1.5"]) == 0
    assert fake.limits == [1.5]
    assert fake.models == ["claude-sonnet-5-5", "claude-opus-5-5", "claude-opus-5-5"]
    assert yaml.safe_load(out.read_text(encoding="utf-8"))["ops"] == HUT["ops"]
    log = json.loads((tmp_path / "hut.log.json").read_text(encoding="utf-8"))
    assert log["facts"] == ["small"]
    page = (tmp_path / "hut.preview.html").read_text(encoding="utf-8")
    assert "<html" in page
    # Both pictures of the clip, before the end of the page.
    assert page.count("data:image/jpeg;base64,") == 2
    assert page.index(tool.STILLS[1]) < page.index("</body>")
    printed = capsys.readouterr().out
    assert "2 picture(s)" in printed
    assert "spent US$0.75 in 3 model call(s)" in printed
    assert "hut: 7 wide, 6 deep" in printed
    assert "OK:" in printed


def test_cli_designs_again_from_a_kept_log_without_watching(tmp_path, asker):
    fake = asker(plan(), OK)
    # The log of an earlier run of the same output: read, and left as it is.
    log = tmp_path / "again.log.json"
    log.write_text(json.dumps({"facts": ["kept"], "steps": []}), encoding="utf-8")
    out = tmp_path / "again.yaml"
    args = [
        "blueprint",
        "from-video",
        str(clip(tmp_path / "v.avi")),
        "--pack",
        str(PACK),
    ]
    assert (
        main([*args, "-o", str(out), "--log", str(log), "--model", "claude-sonnet-5-5"])
        == 0
    )
    assert fake.models == ["claude-sonnet-5-5"] * 2
    assert '"kept"' in fake.script.texts(0)
    assert json.loads(log.read_text(encoding="utf-8"))["facts"] == ["kept"]


def test_cli_keeps_the_log_and_says_the_spending_when_the_design_fails(
    tmp_path, asker, capsys
):
    asker({"steps": []}, OverBudget("no room for the design"))
    out = tmp_path / "hut.yaml"
    args = [
        "blueprint",
        "from-video",
        str(clip(tmp_path / "v.avi")),
        "--pack",
        str(PACK),
    ]
    assert main([*args, "-o", str(out)]) == tool.BUDGET_EXIT
    assert (tmp_path / "hut.log.json").exists()
    assert not out.exists()
    captured = capsys.readouterr()
    assert "spent US$0.50 in 2 model call(s)" in captured.out
    assert "no room for the design" in captured.err


def test_cli_refuses_before_spending(tmp_path, asker, capsys, monkeypatch):
    fake = asker()
    video_file = str(clip(tmp_path / "v.avi"))
    base = ["blueprint", "from-video", video_file, "--pack", str(PACK)]
    inside = PACK / "blueprints" / "stolen.yaml"
    assert main([*base, "-o", str(inside)]) == 1
    assert "lies inside the pack" in capsys.readouterr().err
    assert not inside.exists()
    out = str(tmp_path / "x.yaml")
    assert main([*base, "-o", out, "--model", "gpt"]) == 1
    assert "no price is known" in capsys.readouterr().err
    for limit in ("0", "nan", "inf", "-inf"):
        assert main([*base, "-o", out, f"--max-usd={limit}"]) == 1
        assert "--max-usd must be a number above zero" in capsys.readouterr().err
    assert main([*base, "-o", video_file]) == 1
    assert "would overwrite the input" in capsys.readouterr().err
    for name in ("link.yaml", "other.log.json", "third.preview.html"):
        (tmp_path / name).hardlink_to(video_file)
        assert main([*base, "-o", str(tmp_path / (name.split(".")[0] + ".yaml"))]) == 1
        assert "would overwrite the input" in capsys.readouterr().err
    assert Path(video_file).stat().st_size > 1000
    derived = tmp_path / "derived.yaml"
    derived.write_text(yaml.safe_dump(HUT, allow_unicode=True), encoding="utf-8")
    revise = ["blueprint", "revise", str(derived), "taller", "--pack", str(PACK)]
    assert main([*revise, "-o", str(inside)]) == 1
    assert "lies inside the pack" in capsys.readouterr().err
    assert not inside.exists()
    assert (
        main(
            [
                "blueprint",
                "from-video",
                str(tmp_path / "none.mp4"),
                *base[3:],
                "-o",
                out,
            ]
        )
        == 1
    )
    assert "not found" in capsys.readouterr().err
    monkeypatch.setattr(tool, "find_api_key", lambda: None)
    assert main([*base, "-o", out]) == 1
    assert "no API key" in capsys.readouterr().err
    assert fake.calls == 0


def test_cli_revises_a_blueprint_in_place(tmp_path, asker, capsys):
    taller = plan(
        ops=[*HUT["ops"], {"op": "fill", "item": "S", "x": 0, "y": 0, "z": 9}]
    )
    asker(taller, OK)
    path = tmp_path / "hut.yaml"
    path.write_text(yaml.safe_dump(HUT, allow_unicode=True), encoding="utf-8")
    assert (
        main(["blueprint", "revise", str(path), "add a chimney", "--pack", str(PACK)])
        == 0
    )
    assert yaml.safe_load(path.read_text(encoding="utf-8"))["ops"] == taller["ops"]
    assert "spent US$0.50 in 2 model call(s)" in capsys.readouterr().out


def test_revising_keeps_the_stills_of_the_video_in_the_preview(tmp_path, asker):
    asker({"steps": []}, plan(), OK)
    out = tmp_path / "hut.yaml"
    args = [
        "blueprint",
        "from-video",
        str(clip(tmp_path / "v.avi")),
        "--pack",
        str(PACK),
    ]
    assert main([*args, "-o", str(out)]) == 0
    page = tmp_path / "hut.preview.html"
    before = page.read_text(encoding="utf-8")
    taller = plan(
        ops=[*HUT["ops"], {"op": "fill", "item": "S", "x": 0, "y": 0, "z": 9}]
    )
    asker(taller, OK)
    assert (
        main(["blueprint", "revise", str(out), "add a chimney", "--pack", str(PACK)])
        == 0
    )
    after = page.read_text(encoding="utf-8")
    assert after != before
    assert after.count("data:image/jpeg;base64,") == 2


def test_the_stills_are_spread_over_the_whole_video():
    block = tool._stills(pictures(100))
    assert block.count("<img") == tool.STILL_COUNT
    assert 'alt="0 s"' in block
    assert 'alt="198 s"' in block
    assert tool._stills(pictures(1)).count("<img") == 1
