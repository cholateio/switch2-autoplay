"""Building a Pokopia blueprint and taking it down: the order of what is
done, what is written down and when it stops. The game is a small model of
the site; the picture-level helpers the routines call are replaced by it."""

import json
from pathlib import Path
from types import SimpleNamespace

import numpy as np
import pytest
import yaml
from test_pokopia_position import frame, ground, with_character

from autoplay.core.pack.routines import RoutineStopped, load_routines

PACK = Path(__file__).parents[2] / "game_packs" / "pokopia"
T, G, SALAD = "時尚石頭地磚", "草原的草皮", "原味沙拉"
SOIL = "普通的土"
DIRS = {"e": (1, 0), "w": (-1, 0), "n": (0, 1), "s": (0, -1)}
PICTURE = np.zeros((8, 8, 3), np.uint8)


class Hands:
    def __init__(self, world):
        self.world = world

    def context(self):
        return self.world.context or (
            "explore" if self.world.form == "human" else "placing"
        )

    def frame(self):
        return PICTURE

    def press(self, button, *args, **kwargs):
        self.world.inputs.append(button)
        if button == "RS":
            self.world.mode = not self.world.mode

    def stick(self, which, x, y, ms):
        self.world.inputs.append(f"stick {which}")
        if which == "R" and y:
            self.world.pitch = ms
        if which == "R" and x and not self.world.stuck:
            self.world.turned = (self.world.turned + (1 if x > 0 else -1)) % 4

    def combo(self, *args, **kwargs):
        self.world.inputs.append("combo")

    def wait(self, ms):
        pass

    def log(self, **fields):
        pass

    def template(self, name):
        return PICTURE


BENCH, CRATE = "木長椅", "木箱"
COLUMNS = {T: 2, G: 4, SOIL: 10, BENCH: 6, CRATE: 8}


class World:
    """The site as the game would have it, and what the routines did to it."""

    def __init__(self, tmp_path, blueprint="floor-wall-3"):
        self.routines = load_routines(PACK / "routines.py")
        self.g = g = self.routines["build"].run.__globals__
        self.place = g["_place"]
        self.blocks: dict = {}
        # Blocks with nothing under them: (x, y, layer) -> item.
        self.floats: dict = {}
        self.pitch, self.scans, self.recentres = None, [], []
        self.roofed = False
        # Magnet Rise: the rises since the last descent, the quantity the
        # prompt shows, and (cell, rises) of every block placed in that form.
        self.rises, self.quantity, self.high = 0, 1, []
        # Replace mode, which outlasts a change of form; the ground cells that
        # are no longer what they were; the stacks no blueprint names; and
        # whether the last A brought a pick-up note.
        self.mode, self.ground, self.spare = False, {}, {SOIL: 34}
        self.noted, self.glances = False, 0
        self.stock = {T: 70, G: 99}
        # Pieces that are no blocks: their cells, front first, -> item. BENCH
        # is two cells wide and falls to the side of the last step sideways.
        self.pieces: dict = {}
        self.came, self.falls = (0, 0), "came"
        self.form, self.hand, self.context = "human", None, None
        self.inputs, self.seen, self.aims, self.transforms = [], None, [], []
        self.at_press: list = []
        self.pp, self.gauge, self.eaten = True, 1.0, 0
        self.drop = "front"
        self.count_error = False
        self.slipped = False
        self.push_slide = 0.0
        self.ghost: set = set()
        self.sticky = False
        self.kill_at = None
        self.turned, self.readable, self.stuck = 0, True, False
        self.blueprint = blueprint
        g["ACTIVE"] = tmp_path / "build" / "active"
        self.log_path = g["ACTIVE"] / "log.jsonl"
        patches = {
            "mark_origin": self.mark_origin,
            "check_position": self.check_position,
            "_step": self.step,
            "_quarter": self.quarter,
            "_recentre": lambda hands, form, avoid=(): self.recentres.append(
                (self.at(), tuple(avoid))
            ),
            "_measure": lambda hands, before, form, step: (self.push_slide, 0.0, 1.0),
            "_rest": lambda hands: PICTURE,
            "_top": lambda hands: None,
            "_pitch": lambda hands, value: None,
            "_ready": lambda hands, step: "human",
            "_square": lambda hands: (0.0, 5, 1),
            "_empty_hand": self.empty_hand,
            "_in_hand": self.in_hand,
            "put_away": self.empty_hand,
            "_ascend": self.ascend,
            "_descend": self.descend,
            "_mode": self.read_mode,
            "_note": lambda hands: self.noted,
            "_prompt": lambda hands, frame, name: (
                name == "pickup" and self.piece_at(self.front()) is not None
            ),
            "_stack": self.stack,
            "_glance": self.glance,
            "_pictured": lambda hands, marks: marks,
            "take": self.take,
            "_start_count": lambda hands: object(),
            "_count_changed": self.count_changed,
            "_press_if": self.press_if,
            "_label": lambda hands, item: None,
            "_find": self.find,
            "_find_all": lambda hands, items: {
                item: (self.find(hands, item), self.mark()) for item in items
            },
            "_goto": self.goto,
            "_close_bag": self.close_bag,
            "magnet_on": self.magnet_on,
            "_untransform": self.untransform,
            "_confirm_open": lambda hands: False,
            "_aim": self.aim,
            "_unaim": lambda hands, log, facing: None,
            "_targeted": self.targeted,
            "_scan": self.scan,
            "_zap": self.zap,
            "_eat": self.eat,
            "_pp": lambda frame: self.gauge,
        }
        g.update(patches)
        g["checks"].count_mark = lambda frame, cell: self.mark()
        g["position"].landed = lambda before, after, form, layer=1: self.seen
        g["position"].covered = lambda before, after, form: self.covered()
        g["position"].moved = lambda a, b, form, form_b=None: (0.0, 0.0, 1.0)
        g["position"].quarter = lambda kept, now: self.turned if self.readable else None
        self.place.origin = None
        self.place.x = self.place.y = 0
        self.place.off, self.place.facing = [0.0, 0.0], "n"
        self.cursor = None

    # --- the picture-level helpers, as the model of the site answers them
    def height(self, column):
        return len(self.blocks.get(tuple(column), []))

    def at(self):
        return (self.place.x, self.place.y)

    def hung(self, column):
        """The layers of the blocks floating in a column, lowest first."""
        return sorted(h for (x, y, h) in self.floats if (x, y) == tuple(column))

    def stops(self, column):
        """Whether the human form cannot enter the cell: a block on the
        ground, or one floating on layer 2."""
        return (
            bool(self.height(column))
            or 2 in self.hung(column)
            or self.piece_at(column) is not None
        )

    def piece_at(self, column):
        return next((c for c in self.pieces if tuple(column) in c), None)

    def covered(self):
        around = {(e, n): 0.0 for e in (-1, 0, 1) for n in (-1, 0, 1)}
        for east, north in around:
            if self.piece_at((self.place.x + east, self.place.y + north)):
                around[(east, north)] = 0.4
        return around

    def holds(self, column, layer):
        column = tuple(column)
        return self.height(column) >= layer or (*column, layer) in self.floats

    def front(self):
        dx, dy = DIRS[self.place.facing]
        return (self.place.x + dx, self.place.y + dy)

    def last_line(self):
        lines = self.log_path.read_text(encoding="utf-8").splitlines()
        return json.loads(lines[-1])

    def events(self, kind=None):
        if not self.log_path.is_file():
            return []
        lines = [
            json.loads(x)
            for x in self.log_path.read_text(encoding="utf-8").splitlines()
        ]
        return [x for x in lines if kind is None or x["event"] == kind]

    def events_kept(self, out, kind):
        """The lines of one kind in the log a finished teardown kept."""
        folder = Path(out.rsplit("Log and pictures: ", 1)[1])
        lines = (folder / "log.jsonl").read_text(encoding="utf-8").splitlines()
        return [x for x in map(json.loads, lines) if x["event"] == kind]

    def mark_origin(self, hands):
        self.place.origin = PICTURE
        self.place.x = self.place.y = 0
        self.place.off, self.place.facing = [0.0, 0.0], "n"
        return "origin"

    def check_position(self, hands):
        if self.slipped:
            raise RoutineStopped("the grid has slipped", step="compare")
        return "position confirmed"

    def step(self, hands, direction, form, step, loose=False):
        shown = "carrying" if self.form == "magnet" and self.hand else self.form
        assert shown == form, "a step read for another form"
        assert form == "human" or not (any(self.blocks.values()) or self.rises), (
            "walked in Magnet Rise with blocks about or off the ground"
        )
        dx, dy = DIRS[direction]
        there = (self.place.x + dx, self.place.y + dy)
        if self.stops(there) or there in self.ghost:
            raise self.g["_Blocked"]("blocked", step=step)
        assert self.roofed or not self.hung(there), "walked under a floating block"
        self.place.x, self.place.y = there
        self.came = (dx, dy)

    def quarter(self, hands, direction, form, avoid=()):
        dx, dy = DIRS[direction]
        assert not self.stops((self.place.x + dx, self.place.y + dy)), (
            "slid into a block"
        )
        self.place.facing = direction

    def empty_hand(self, hands, form=None):
        self.hand = None

    def in_hand(self, hands, frame):
        if not self.hand:
            return None
        if self.form == "human":
            return "human"
        return "one" if self.quantity == 1 else "many"

    def read_mode(self, hands, frame):
        """The prompt is there only with a block in hand in Magnet Rise."""
        return self.mode if self.hand and self.form == "magnet" else None

    def count(self, item):
        return self.stock.get(item, self.spare.get(item, 0))

    def add(self, item, by):
        held = self.stock if item in self.stock else self.spare
        held[item] = held.get(item, 0) + by

    def stack(self, hands, item):
        if not self.count(item):
            return None
        self.cursor = item
        self.hand = None
        return (4, 1, COLUMNS[item]), self.mark(), None

    def glance(self, hands, marks):
        """One look tells while every stack was and is there."""
        if None in marks.values() or not all(map(self.count, marks)):
            self.context, self.hand = "bag", None
            return None
        self.glances += 1
        held, now = self.hand, {}
        for kind in marks:
            now[kind] = self.stack(hands, kind)
        self.hand = held
        return now

    def ascend(self, hands, steps):
        assert self.form == "magnet"
        self.rises += steps

    def descend(self, hands):
        if self.context == "bag":
            raise RoutineStopped("the bag is open", step="descend")
        self.rises = 0

    def close_bag(self, hands):
        if self.context:
            self.inputs.append("close bag")
            self.context = None

    def take(self, hands, item, page):
        if item in self.spare and not self.count(item):
            raise RoutineStopped(f"{item} is not on page {page}", step="search")
        self.hand = item
        return "taken"

    def find(self, hands, item):
        self.cursor = item
        return 4, 1, COLUMNS[item]

    def goto(self, hands, page, row, column):
        self.cursor = {at: item for item, at in COLUMNS.items()}.get(column)

    def mark(self):
        # A picture per number, as unlike the next number's as lettering is:
        # `same_count` allows for a move of one pixel.
        count = self.count(self.cursor or T)
        return np.random.default_rng(count).integers(0, 2, (32, 32), np.uint8)

    def press_if(self, hands, button, require, step, why, confirm=None):
        if not require(PICTURE):
            raise RoutineStopped(why, step=step)
        if button == "Y":
            self.inputs.append("Y")
            self.at_press.append(self.last_line())
            self.add(self.pieces.pop(self.piece_at(self.front())), 1)
            if self.kill_at == "Y after":
                raise KeyboardInterrupt
            return
        assert button == "A"
        self.inputs.append("A")
        self.at_press.append(self.last_line())
        if self.kill_at == "A":
            raise KeyboardInterrupt
        self.seen, self.placed_now, self.noted = None, False, False
        if self.drop is None:
            return
        if self.hand in (BENCH, CRATE):
            cells = [self.front()]
            if self.hand == BENCH:
                side = self.came if self.falls == "came" else self.falls
                cells.append((cells[0][0] + side[0], cells[0][1] + side[1]))
            assert not any(map(self.stops, cells)), "put down on something"
            self.pieces[tuple(cells)] = self.hand
            self.stock[self.hand] -= 1
            if self.kill_at == "A after":
                raise KeyboardInterrupt
            return
        if self.form == "magnet" and self.mode:
            # The cell under the character takes the block in hand.
            out = self.ground.get(self.at(), SOIL)
            self.ground[self.at()] = self.hand
            self.add(self.hand, -1)
            self.add(out, 1)
            self.placed_now = self.noted = True
            if self.kill_at == "A after":
                raise KeyboardInterrupt
            return
        dx, dy = DIRS[self.place.facing]
        cell = (
            self.front()
            if self.drop == "front"
            else (self.place.x + 2 * dx, self.place.y + 2 * dy)
        )
        if self.form == "magnet":
            layer = {3: 4, 5: 5}.get(self.rises)
            assert layer, "placed in Magnet Rise from a height nothing was measured at"
            self.high.append((cell, self.rises))
            if self.drop == "front":
                assert self.height(cell) == layer - 1, (
                    "the rise does not fit the column"
                )
                self.blocks[cell].append(self.hand)
            else:
                # With nothing in front it stays at the height it was let go.
                self.floats[(*cell, layer)] = self.hand
            self.stock[self.hand] -= 1
            self.placed_now = True
            self.seen = (cell[0] - self.place.x, cell[1] - self.place.y)
            return
        layer = {1200: 2, 1350: 3}.get(self.pitch)
        beside = [(cell[0] + ax, cell[1] + ay) for ax, ay in DIRS.values()]
        if self.height(cell) or layer is None:
            assert not self.hung(cell), "placed under or onto a floating block"
            self.blocks.setdefault(cell, []).append(self.hand)
        elif self.drop != "front" or any(self.holds(c, layer) for c in beside):
            # Nothing under it: it hangs beside a block of its layer. Sent
            # elsewhere by a test it hangs all the same, on the layer the
            # routine takes it to be on.
            self.floats[(*cell, layer)] = self.hand
        else:
            return
        self.stock[self.hand] -= 1
        self.placed_now = True
        self.seen = (cell[0] - self.place.x, cell[1] - self.place.y)

    def count_changed(self, hands, held, step):
        if self.count_error:
            self.context = "bag"
            raise RoutineStopped("the item is no longer in its bag cell", step=step)
        if self.form == "magnet" and self.mode and not self.count(self.hand):
            # The stack is used up: its cell is gone and nothing is in hand.
            self.context, self.hand = "bag", None
            raise RoutineStopped("the item is no longer in its bag cell", step=step)
        return self.placed_now

    def magnet_on(self, hands):
        self.form, self.hand = "magnet", None
        self.transforms.append(("on", (self.place.x, self.place.y)))

    def untransform(self, hands):
        self.form, self.hand = "human", None
        self.transforms.append(("off", (self.place.x, self.place.y)))
        return "human form again"

    def aim(self, hands, log, layer, facing):
        assert self.form == "magnet"
        self.aimed = layer
        self.aims.append((self.front(), layer))

    def targeted(self, hands):
        return self.height(self.front()) >= self.aimed or (
            self.sticky and "Y" in self.inputs
        )

    def scan(self, hands, log, facing):
        assert self.form == "magnet"
        assert self.place.facing == facing, "scanned without facing the column"
        self.scans.append(self.front())
        self.aimed = "scan"
        lowest = (
            1 if self.height(self.front()) else min(self.hung(self.front()), default=0)
        )
        return {1: 0, 2: 2, 3: 6, 4: 9, 5: 13}.get(lowest)

    def zap(self, hands, step):
        self.inputs.append("Y")
        self.at_press.append(self.last_line())
        if self.kill_at == "Y before":
            raise KeyboardInterrupt
        if not self.pp:
            return False
        column = self.front()
        if self.aimed == "scan":
            # The lowest block of the column is the one met first.
            if self.height(column):
                # What stood on it stays where it is, in the air.
                item, *rest = self.blocks[column]
                self.blocks[column] = []
                for layer, other in enumerate(rest, start=2):
                    self.floats[(*column, layer)] = other
            else:
                item = self.floats.pop((*column, self.hung(column)[0]))
            self.stock[item] += 1
            if self.kill_at == "Y after":
                raise KeyboardInterrupt
            return True
        assert self.height(column) == self.aimed, (
            "broke a layer that is not the top one"
        )
        item = self.blocks[column].pop()
        self.stock[item] += 1
        if self.kill_at == "Y after":
            raise KeyboardInterrupt
        return True

    def eat(self, hands, item, page, most):
        assert self.form == "human"
        self.eaten += 1
        self.pp = True
        return 1, True

    # --- running
    def build(self, name=None):
        return self.routines["build"].run(Hands(self), blueprint=name or self.blueprint)

    def teardown(self):
        return self.routines["teardown"].run(Hands(self))

    def restart(self):
        """A new process: the position is gone, the log and the site stay."""
        self.place.origin = None
        self.place.x = self.place.y = 0
        self.kill_at = None
        self.form = "human"


@pytest.fixture
def world(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    return World(tmp_path)


def use_blueprint(world, tmp_path, layers, sunk=0, pieces=()):
    folder = tmp_path / "fixtures" / "pokopia" / "blueprints"
    folder.mkdir(parents=True, exist_ok=True)
    data = {
        "name": "t",
        "size": {
            "width": len(layers[0][0]),
            "depth": len(layers[0]),
            "layers": len(layers),
        },
        "axes": {"row0": "back", "col0": "left", "layer0": "bottom"},
        "palette": {"T": T, "G": G},
        "layers": [{"rows": rows} for rows in layers],
        "sunk": sunk,
        "pieces": [
            {
                "item": item,
                "kind": "furniture",
                "layer": sunk,
                "cells": cells,
                "facing": facing,
                "by": "machine",
            }
            for item, cells, facing in pieces
        ],
    }
    (folder / "t.yaml").write_text(yaml.safe_dump(data, allow_unicode=True), "utf-8")
    world.blueprint = "t"


def test_build_places_every_cell_and_teardown_empties_every_column(world):
    assert "15 blocks" in world.build()
    assert sum(len(v) for v in world.blocks.values()) == 15
    assert world.blocks[(2, 4)] == [T, G, T]
    assert [e["layer"] for e in world.events("layer")] == [1, 2, 3]
    assert world.events("layer")[0]["expected"][1] == "  4 T1 T1 T1"
    assert "taken down: 9 columns" in world.teardown()
    assert not any(world.blocks.values())
    assert world.stock == {T: 70, G: 99}
    assert not world.log_path.exists()
    kept = list((world.log_path.parent.parent).glob("*-floor-wall-3/log.jsonl"))
    assert len(kept) == 1
    lines = [json.loads(x) for x in kept[0].read_text(encoding="utf-8").splitlines()]
    emptied = [x for x in lines if x["event"] == "emptied"]
    assert sorted(x["k"] for x in emptied) == [1] * 6 + [3] * 3


@pytest.mark.parametrize("why", ["unplaceable", "no label", "old log", "own kind"])
def test_build_refuses_before_any_input(world, tmp_path, why):
    if why == "unplaceable":
        use_blueprint(world, tmp_path, [["TTT", "TTT", "TTT"], ["TTT", "TTT", "TTT"]])
    if why == "own kind":
        use_blueprint(world, tmp_path, [["T"], ["T"]])
    if why == "no label":

        def missing(hands, item):
            raise RoutineStopped("no label picture", step="start")

        world.g["_label"] = missing
    if why == "old log":
        world.log_path.parent.mkdir(parents=True)
        world.log_path.write_text("", "utf-8")
    with pytest.raises(RoutineStopped):
        world.build()
    assert world.inputs == [] and not world.blocks


def test_a_blueprint_name_with_a_path_in_it_is_refused(world):
    with pytest.raises(RoutineStopped, match="letters, digits"):
        world.build("../floor-wall-3")
    assert world.inputs == []


def test_placing_is_on_disk_before_a_is_sent(world):
    world.build()
    assert len(world.at_press) == 15
    for line in world.at_press:
        assert line["event"] == "placing"
    placed = [tuple(e["cell"]) for e in world.events("placed")]
    assert [tuple(line["cell"]) for line in world.at_press] == placed


def test_a_block_whose_count_does_not_change_is_logged_as_not_placed(world):
    world.drop = None
    with pytest.raises(RoutineStopped, match="two presses placed nothing"):
        world.build()
    assert len(world.events("not_placed")) == 2 and world.events("placed") == []
    assert world.inputs.count("A") == 2


def test_a_stack_used_up_by_the_press_leaves_the_cell_pending(world):
    world.count_error = True
    with pytest.raises(RoutineStopped, match="not known"):
        world.build()
    assert world.events()[-1]["event"] == "placing"
    assert world.inputs[-1] == "close bag"
    world.count_error, world.context = False, None
    assert "taken down: 1 columns" in world.teardown()
    assert not any(world.blocks.values())


def test_a_block_seen_in_another_cell_is_logged_where_it_was_seen(world):
    world.drop = "beyond"
    with pytest.raises(RoutineStopped, match="appeared on"):
        world.build()
    # The first was taken back and placed again; the second stops the build.
    first, placed = world.events("placed")
    assert first["cell"] == placed["cell"] == world.events("removed")[0]["cell"]
    (column,) = [c for c, items in world.blocks.items() if items]
    assert tuple(placed["cell"]) == (*column, 1) and "meant" in placed
    world.teardown()
    assert not any(world.blocks.values())
    assert world.stock == {T: 70, G: 99}


def misplace(world, number, where="beyond"):
    """Have the press numbered `number` (from 1) put its block elsewhere."""
    count = {"n": 0}
    old = world.press_if

    def press(*args, **kwargs):
        count["n"] += 1
        world.drop = where if count["n"] == number else "front"
        return old(*args, **kwargs)

    world.g["_press_if"] = press


def test_a_misplaced_block_with_no_free_cell_beside_it_stops_the_build(world):
    # The eleventh lands on the middle of the finished floor.
    misplace(world, 11)
    with pytest.raises(RoutineStopped, match="no free cell beside it"):
        world.build()
    assert world.events("removed") == [] and world.transforms == []
    assert world.events("placed")[-1]["cell"] == [3, 3, 2]
    world.teardown()
    assert not any(world.blocks.values()) and world.stock == {T: 70, G: 99}


@pytest.mark.parametrize("number", [1, 5])
def test_a_misplaced_block_is_taken_back_and_placed_again(world, number):
    misplace(world, number)
    assert "15 blocks" in world.build()
    assert sum(len(v) for v in world.blocks.values()) == 15
    assert world.blocks[(2, 4)] == [T, G, T]
    (removed,) = world.events("removed")
    wrong = world.events("placed")[number - 1]
    assert wrong["cell"] == removed["cell"] and "meant" in wrong
    # One transformation, on a free cell beside the wrong block.
    (on, at), (off, back) = world.transforms
    assert (on, off) == ("on", "off") and at == back
    assert abs(at[0] - removed["cell"][0]) + abs(at[1] - removed["cell"][1]) == 1
    assert world.inputs.count("Y") == 1
    assert "taken down: 9 columns" in world.teardown()
    assert not any(world.blocks.values()) and world.stock == {T: 70, G: 99}


def test_breaking_is_on_disk_before_a_block_is_taken_back(world):
    misplace(world, 3)
    world.build()
    (line,) = [x for x in world.at_press if x["event"] == "breaking"]
    assert [line["column"], line["layer"]] == [
        world.events("removed")[0]["cell"][:2],
        world.events("removed")[0]["cell"][2],
    ]


@pytest.mark.parametrize("point", ["Y before", "Y after"])
def test_a_restart_while_a_block_was_being_taken_back(world, point):
    misplace(world, 3)
    world.kill_at = point
    with pytest.raises(KeyboardInterrupt):
        world.build()
    assert world.events()[-1]["event"] == "breaking"
    world.restart()
    world.teardown()
    assert not any(world.blocks.values()) and world.stock == {T: 70, G: 99}


def test_something_on_the_misplaced_block_is_left_to_a_person(world):
    misplace(world, 3)
    transform = world.magnet_on

    def covered(hands):
        column = tuple(world.events("placed")[-1]["cell"][:2])
        world.blocks[column].append("not ours")
        transform(hands)

    world.g["magnet_on"] = covered
    with pytest.raises(RoutineStopped, match="removed by hand"):
        world.build()
    assert "Y" not in world.inputs
    world.g["magnet_on"] = transform
    with pytest.raises(RoutineStopped, match="the log does not have"):
        world.teardown()
    wrong = next(e for e in world.events("placed") if "meant" in e)["cell"]
    column = tuple(wrong[:2])
    assert world.blocks[column] == [T, "not ours"]
    world.blocks[column].pop()
    world.teardown()
    assert not any(world.blocks.values()) and world.stock == {T: 70, G: 99}


def test_a_block_that_cannot_be_taken_back_stops_the_build(world):
    misplace(world, 3)
    world.pp = False
    with pytest.raises(RoutineStopped, match="no pick-up note"):
        world.build()
    assert world.events("removed") == []
    world.pp = True
    world.teardown()
    assert not any(world.blocks.values()) and world.stock == {T: 70, G: 99}


def test_teardown_breaks_only_logged_cells(world):
    world.build()
    world.blocks[(6, 1)] = [G]
    world.stock[G] -= 1
    with pytest.raises(RoutineStopped, match="bag count of"):
        world.teardown()
    assert world.blocks[(6, 1)] == [G]
    assert sum(len(v) for v in world.blocks.values()) == 1
    assert world.log_path.exists() and world.events()[-1]["event"] == "counts_differ"


def stop_after(world, blocks):
    """Build until `blocks` blocks stand, then have the process die at the next A."""
    count = {"n": 0}
    old = world.press_if

    def press(*args, **kwargs):
        if count["n"] == blocks:
            world.kill_at = "A"
        count["n"] += 1
        return old(*args, **kwargs)

    world.g["_press_if"] = press
    with pytest.raises(KeyboardInterrupt):
        world.build()
    world.g["_press_if"] = old
    world.restart()


@pytest.mark.parametrize("there", [True, False])
def test_a_pending_cell_above_a_placed_one(world, there):
    stop_after(world, 10)
    pending = tuple(world.events("placing")[-1]["cell"])
    assert pending[2] == 2
    if there:
        world.blocks[pending[:2]].append(G)
        world.stock[G] -= 1
    world.teardown()
    assert not any(world.blocks.values()) and world.stock == {T: 70, G: 99}


@pytest.mark.parametrize("there", [True, False])
def test_a_pending_only_column(world, there):
    stop_after(world, 0)
    pending = tuple(world.events("placing")[-1]["cell"])
    if there:
        world.blocks[pending[:2]] = [T]
        world.stock[T] -= 1
    world.inputs.clear()
    world.teardown()
    assert not any(world.blocks.values())
    assert world.inputs.count("Y") == (1 if there else 0)
    assert bool(world.transforms) == there


def test_a_column_that_gives_a_wrong_number_stops(world):
    world.build()
    gone = world.blocks[(2, 4)].pop()
    world.stock[gone] += 1
    with pytest.raises(RoutineStopped, match="nothing is targeted"):
        world.teardown()
    assert world.log_path.exists()


def test_something_above_the_logged_blocks_stops(world, tmp_path):
    use_blueprint(world, tmp_path, [["T"]])
    world.build()
    world.blocks[(2, 2)].append(G)
    with pytest.raises(RoutineStopped):
        world.teardown()
    assert "emptied" not in [e["event"] for e in world.events()]


def test_each_layer_is_aimed_at_from_its_own_height(world):
    world.build()
    world.teardown()
    column = [layer for cell, layer in world.aims if cell == (2, 4)]
    assert column == [4, 3, 2, 1]
    single = [layer for cell, layer in world.aims if cell == (2, 2)]
    assert single == [2, 1]


def test_a_column_is_walked_to_and_left_in_human_form(world):
    world.build()
    world.teardown()
    assert len(world.transforms) == 18
    for on, off in zip(world.transforms[::2], world.transforms[1::2], strict=True):
        assert on[0] == "on" and off[0] == "off" and on[1] == off[1]


def test_a_logged_column_that_can_be_walked_into_stops(world, tmp_path):
    use_blueprint(world, tmp_path, [["T"]])
    world.build()
    world.blocks[(2, 2)].pop()
    with pytest.raises(RoutineStopped, match="the cell is free"):
        world.teardown()
    assert world.inputs.count("Y") == 0


def test_an_emptied_column_that_cannot_be_walked_into_stops(world, tmp_path):
    use_blueprint(world, tmp_path, [["T"]])
    world.build()
    world.ghost.add((2, 2))
    with pytest.raises(RoutineStopped, match="cannot be walked into"):
        world.teardown()


def test_a_turn_toward_a_block_needs_no_slide(world, tmp_path):
    use_blueprint(world, tmp_path, [["T"]])
    world.build()
    world.push_slide = 0.3
    with pytest.raises(RoutineStopped, match="moved the character"):
        world.teardown()
    assert world.inputs.count("Y") == 0


def test_a_low_gauge_eats_at_the_stand_before_transforming(world, tmp_path):
    use_blueprint(world, tmp_path, [["T"]])
    world.build()
    world.gauge = 0.1
    world.teardown()
    assert world.eaten == 1


def test_breaking_is_on_disk_before_y_is_sent(world):
    world.build()
    before = len(world.at_press)
    world.teardown()
    for line in world.at_press[before:]:
        assert line["event"] == "breaking"
    broke = [(tuple(e["column"]), e["layer"]) for e in world.events("broke")]
    assert broke == []  # the log was renamed away; read the kept one below
    kept = next(world.log_path.parent.parent.glob("*-floor-wall-3/log.jsonl"))
    lines = [json.loads(x) for x in kept.read_text(encoding="utf-8").splitlines()]
    order = [(tuple(x["column"]), x["layer"]) for x in lines if x["event"] == "broke"]
    sent = [(tuple(x["column"]), x["layer"]) for x in world.at_press[before:]]
    assert sent == order and len(order) == 15


@pytest.mark.parametrize("point", ["Y before", "Y after"])
def test_a_restart_after_breaking_without_broke(world, point):
    world.build()
    world.kill_at = point
    with pytest.raises(KeyboardInterrupt):
        world.teardown()
    assert world.events()[-1]["event"] == "breaking"
    world.restart()
    world.teardown()
    assert not any(world.blocks.values()) and world.stock == {T: 70, G: 99}


@pytest.mark.parametrize("left_turned", [1, 2, 3])
def test_a_camera_left_turned_by_a_killed_process_is_turned_back(world, left_turned):
    world.build()
    world.kill_at = "Y before"
    with pytest.raises(KeyboardInterrupt):
        world.teardown()
    world.restart()
    world.turned = left_turned
    world.teardown()
    assert world.turned == 0 and not any(world.blocks.values())


def killed_while_aiming(world, logged):
    world.build()
    world.kill_at = "Y before"
    with pytest.raises(KeyboardInterrupt):
        world.teardown()
    last = world.events()[-1]
    line = {
        "event": "camera",
        "at": last["at"],
        "facing": last["facing"],
        "turned": logged,
    }
    with world.log_path.open("a", encoding="utf-8") as out:
        out.write(json.dumps(line) + "\n")
    world.restart()


def test_on_ground_that_looks_the_same_all_round_the_log_says_how_to_turn_back(world):
    killed_while_aiming(world, 1)
    world.turned, world.readable = 1, False
    world.teardown()
    assert world.turned == 0 and not any(world.blocks.values())


def test_the_picture_overrules_a_log_line_written_before_the_turn_was_made(world):
    killed_while_aiming(world, 1)
    world.turned = 0
    world.teardown()
    assert world.turned == 0 and not any(world.blocks.values())


def test_a_camera_that_does_not_turn_back_breaks_nothing(world):
    killed_while_aiming(world, 1)
    world.turned, world.stuck = 1, True
    presses = world.inputs.count("Y")
    with pytest.raises(RoutineStopped, match="could not be turned back"):
        world.teardown()
    assert world.inputs.count("Y") == presses


def test_a_restart_between_columns_does_not_turn_the_camera(world):
    world.build()
    world.restart()
    world.readable = False
    world.inputs.clear()
    world.teardown()
    assert "stick R" not in world.inputs and not any(world.blocks.values())


def test_teardown_called_again_in_one_process_squares_the_camera_first(world, tmp_path):
    use_blueprint(world, tmp_path, [["T"]])
    world.build()
    world.sticky = True
    with pytest.raises(RoutineStopped, match="still targeted"):
        world.teardown()
    world.sticky = False
    ready = []
    world.g["_ready"] = lambda hands, step: ready.append(step) or "human"
    world.teardown()
    assert ready == ["start"] and not any(world.blocks.values())


def test_broke_lines_before_a_restart_are_counted(world):
    world.build()
    count = {"n": 0}
    old = world.zap

    def zap(hands, step):
        count["n"] += 1
        if count["n"] == 3:
            world.kill_at = "Y before"
        return old(hands, step)

    world.g["_zap"] = zap
    with pytest.raises(KeyboardInterrupt):
        world.teardown()
    world.g["_zap"] = old
    assert len(world.events("broke")) == 2
    world.restart()
    world.teardown()
    assert not any(world.blocks.values()) and world.stock == {T: 70, G: 99}


def test_broke_is_written_only_after_the_layer_reads_empty(world, tmp_path):
    use_blueprint(world, tmp_path, [["T"]])
    world.build()
    world.sticky = True
    with pytest.raises(RoutineStopped, match="still targeted"):
        world.teardown()
    assert world.events()[-1]["event"] == "breaking" and world.events("broke") == []


def test_a_break_without_a_note_refills_once_then_stops(world, tmp_path):
    use_blueprint(world, tmp_path, [["T"]])
    world.build()
    world.pp = False
    world.g["_eat"] = lambda hands, item, page, most: (1, True)
    with pytest.raises(RoutineStopped, match="also after eating"):
        world.teardown()
    assert world.inputs.count("Y") == 2 and world.events("broke") == []


def test_a_break_without_a_note_goes_on_after_eating(world, tmp_path):
    use_blueprint(world, tmp_path, [["T"]])
    world.build()
    world.pp = False
    world.teardown()
    assert world.eaten == 1 and not any(world.blocks.values())


def kept_log(world, kind):
    """The lines of the one finished build, whose folder teardown renamed."""
    (path,) = (p for p in world.log_path.parent.parent.glob("*/log.jsonl"))
    lines = [json.loads(x) for x in path.read_text(encoding="utf-8").splitlines()]
    return [x for x in lines if x["event"] == kind]


def test_an_aim_that_misses_after_eating_is_not_logged_as_broke(world, tmp_path):
    use_blueprint(world, tmp_path, [["T"], ["G"]])
    world.build()
    world.pp = False
    targeted, missed = world.g["_targeted"], []

    def misses_once(hands):
        if world.eaten and not missed:
            missed.append(True)
            return False
        return targeted(hands)

    world.g["_targeted"] = misses_once
    with pytest.raises(RoutineStopped, match="nothing is targeted"):
        world.teardown()
    assert world.events()[-1]["event"] == "breaking" and world.events("broke") == []
    assert world.inputs.count("Y") == 1 and sum(map(len, world.blocks.values())) == 2


def test_a_pending_cell_found_absent_is_not_counted_by_the_next_run(world):
    stop_after(world, 10)
    column = tuple(world.events("placing")[-1]["cell"][:2])
    aim = world.g["_aim"]

    def fails_after_the_verdict(hands, log, layer, facing):
        if world.events("absent"):
            raise RoutineStopped("the rise failed", step="aim")
        return aim(hands, log, layer, facing)

    world.g["_aim"] = fails_after_the_verdict
    with pytest.raises(RoutineStopped, match="the rise failed"):
        world.teardown()
    assert [tuple(line["column"]) for line in world.events("absent")] == [column]
    world.g["_aim"] = aim
    world.restart()
    world.teardown()
    assert not any(world.blocks.values()) and world.stock == {T: 70, G: 99}


def test_a_picture_that_overrules_the_log_is_logged(world):
    killed_while_aiming(world, 1)
    world.turned = 0
    world.teardown()
    cameras = kept_log(world, "camera")
    assert [line["turned"] for line in cameras[-2:]] == [1, 0]


def test_an_origin_marked_after_the_build_is_not_the_builds(world):
    world.build()
    world.place.origin = object()
    world.place.x, world.place.y = 3, 3
    world.teardown()
    assert not any(world.blocks.values())
    assert kept_log(world, "teardown")[-1]["at"] == [0, 0]


def test_a_restart_with_a_stale_position_breaks_nothing(world):
    world.build()
    world.restart()
    world.slipped = True
    with pytest.raises(RoutineStopped, match="slipped"):
        world.teardown()
    assert "Y" not in world.inputs and sum(len(v) for v in world.blocks.values()) == 15


def test_teardown_without_a_build_sends_nothing(world):
    with pytest.raises(RoutineStopped, match="no build"):
        world.teardown()
    assert world.inputs == []


def test_landed_reads_the_cell_of_what_appeared():
    import importlib.util

    spec = importlib.util.spec_from_file_location(
        "pokopia_position_w", PACK / "position.py"
    )
    position = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(position)
    plain = with_character(frame(ground()), 960, 540, "human")
    for (east, north), layer in (((1, 0), 1), ((0, 1), 1), ((-1, 0), 3)):
        after = plain.copy()
        scale = position.RAISED[layer]
        cx = 960 + east * position.CELL * scale
        cy = 540 - north * position.CELL * scale
        half = int(position.CELL * scale / 2) - 4
        after[int(cy) - half : int(cy) + half, int(cx) - half : int(cx) + half] = (
            150,
            120,
            130,
        )
        got = position.landed(plain, after, "human", layer)
        assert got is not None
        assert abs(got[0] - east) < 0.2 and abs(got[1] - north) < 0.2
    assert position.landed(plain, plain.copy(), "human") is None


def test_quarter_reads_how_far_the_camera_was_turned():
    import importlib.util

    import cv2

    spec = importlib.util.spec_from_file_location(
        "pokopia_position_q", PACK / "position.py"
    )
    position = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(position)
    plain = frame(ground())
    assert position.quarter(plain, plain.copy()) is None
    site = plain.copy()
    site[90:420, 510:1410] = (190, 150, 170)
    site[420:700, 1100:1410] = (190, 150, 170)
    assert position.quarter(site, site.copy()) == 0
    for turns in (1, 2, 3):
        # A camera turned right shows the ground turned left.
        spin = cv2.getRotationMatrix2D((960, 540), 90 * turns, 1.0)
        seen = cv2.warpAffine(site, spin, (1920, 1080), borderMode=cv2.BORDER_REFLECT)
        assert position.quarter(site, seen) == turns


def test_eat_presses_only_under_the_eat_prompt(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    routines = load_routines(PACK / "routines.py")
    g = routines["eat"].run.__globals__
    state = {"prompt": None, "presses": [], "portions": 2}

    class Mouth(Hands):
        def __init__(self):
            pass

        def context(self):
            return "explore"

        def press(self, button, *args, require=None, **kwargs):
            if require is not None and not require(PICTURE):
                raise g["UnexpectedPicture"]("not that picture")
            state["presses"].append((button, state["prompt"]))
            if button == "A" and len(state["presses"]) == 1:
                state["prompt"] = "eat"
            elif button == "A" and state["prompt"] == "eat":
                state["portions"] -= 1
                if state["portions"] == 0:
                    state["prompt"] = None

    g["_label"] = lambda hands, item: np.ones((4, 4), np.uint8)
    g["_goto"] = lambda hands, page, row, column: None
    g["_close_bag"] = lambda hands: None
    g["checks"].bag_label = lambda frame: np.ones((4, 4), np.uint8)
    g["checks"].same_label = lambda a, b: True
    g["checks"].label_score = lambda frame, template, roi: 0.0
    g["_prompt"] = lambda hands, frame, name: state["prompt"] == name
    out = routines["eat"].run(Mouth(), item=SALAD, page=1, most=5)
    assert out.startswith("ate 2")
    assert state["presses"] == [("A", None), ("A", "eat"), ("A", "eat")]


# One pillar three high; a block floating on layer 2 west of it and one on
# layer 3 east of it.
FLOATS = [[".T."], ["TG."], [".TT"]]


def test_floating_blocks_are_placed_and_taken_down_by_a_scan(world, tmp_path):
    use_blueprint(world, tmp_path, FLOATS)
    assert "5 blocks" in world.build()
    assert world.blocks == {(3, 2): [T, G, T]}
    assert world.floats == {(2, 2, 2): T, (4, 2, 3): T}
    placed = [tuple(e["cell"]) for e in world.events("placed")]
    assert placed.index((2, 2, 2)) > placed.index((3, 2, 2))
    assert placed[-1] == (4, 2, 3)
    assert "taken down: 3 columns" in world.teardown()
    assert not world.floats and not any(world.blocks.values())
    assert world.stock == {T: 70, G: 99}
    # Each floating column: one scan that finds its block, one that finds
    # nothing. The pillar: the set aims.
    assert sorted(world.scans) == [(2, 2), (2, 2), (4, 2), (4, 2)]
    assert {column for column, _ in world.aims} == {(3, 2)}
    assert world.inputs.count("Y") == 5


def test_no_step_is_taken_under_a_block_floating_on_layer_three(world, tmp_path):
    use_blueprint(world, tmp_path, FLOATS)
    world.build()
    world.recentres.clear()
    world.teardown()
    # `World.step` fails on a step under a floating block. Facing the column
    # of (4, 2) took a turn by its slide, and the step back onto the middle
    # of the cell was told to keep out of that column.
    assert any((4, 2) in avoid for _, avoid in world.recentres)
    assert all((2, 2) not in avoid for _, avoid in world.recentres)


def test_a_floating_block_that_does_not_appear_is_placed_again(world, tmp_path):
    use_blueprint(world, tmp_path, FLOATS)
    misplace(world, 4, None)
    assert "5 blocks" in world.build()
    assert len(world.events("not_placed")) == 1
    assert world.floats == {(2, 2, 2): T, (4, 2, 3): T}
    world.teardown()
    assert world.stock == {T: 70, G: 99}


def test_a_floating_block_on_another_cell_stops_the_build(world, tmp_path):
    use_blueprint(world, tmp_path, FLOATS)
    misplace(world, 5)
    with pytest.raises(RoutineStopped, match="floating block for .* appeared over"):
        world.build()
    assert world.transforms == [] and world.events("removed") == []
    wrong = world.events("placed")[-1]
    assert wrong["meant"] == [4, 2, 3] and wrong["cell"][2] == 3
    assert "taken down: 3 columns" in world.teardown()
    assert not world.floats and not any(world.blocks.values())
    assert world.stock == {T: 70, G: 99}


@pytest.mark.parametrize("when", ["Y before", "Y after"])
def test_a_scan_cut_off_at_its_break_is_finished_by_the_next_run(world, tmp_path, when):
    use_blueprint(world, tmp_path, FLOATS)
    world.build()
    zap = world.zap

    def cut(hands, step):
        world.kill_at = when if world.front() == (4, 2) else None
        return zap(hands, step)

    world.g["_zap"] = cut
    with pytest.raises(KeyboardInterrupt):
        world.teardown()
    assert world.last_line()["event"] == "breaking"
    world.g["_zap"] = zap
    world.restart()
    assert "taken down" in world.teardown()
    assert not world.floats and not any(world.blocks.values())
    assert world.stock == {T: 70, G: 99}
    (kept,) = [p for p in (tmp_path / "build").iterdir() if p.name != "active"]
    lines = (kept / "log.jsonl").read_text(encoding="utf-8").splitlines()
    gone = [e for e in map(json.loads, lines) if e.get("how")]
    assert [e["column"] for e in gone] == ([[4, 2]] if when == "Y after" else [])


def test_a_scan_without_a_note_eats_and_faces_the_column_again(world, tmp_path):
    use_blueprint(world, tmp_path, FLOATS)
    world.build()
    world.pp = False
    world.teardown()
    assert world.eaten == 1
    assert not world.floats and world.stock == {T: 70, G: 99}


def test_a_block_under_a_logged_float_is_not_broken(world, tmp_path):
    use_blueprint(world, tmp_path, FLOATS)
    world.build()
    world.blocks[(2, 2)] = [G]
    with pytest.raises(RoutineStopped, match="on layer 1, which the log does not have"):
        world.teardown()
    assert world.blocks[(2, 2)] == [G] and world.floats.get((2, 2, 2)) == T
    assert world.inputs.count("Y") == 0


def test_a_block_over_a_logged_float_is_left_and_stops_the_teardown(world, tmp_path):
    use_blueprint(world, tmp_path, FLOATS)
    world.build()
    world.floats[(2, 2, 3)] = G
    with pytest.raises(RoutineStopped, match="still holds something"):
        world.teardown()
    assert (2, 2, 2) not in world.floats and world.floats[(2, 2, 3)] == G
    assert world.inputs.count("Y") == 1


def test_a_float_that_hangs_higher_than_logged_does_not_stop_the_step_at_it(
    world, tmp_path
):
    use_blueprint(world, tmp_path, FLOATS)
    world.build()
    world.floats[(2, 2, 3)] = world.floats.pop((2, 2, 2))
    world.roofed = True
    with pytest.raises(RoutineStopped, match="is free. Nothing was broken"):
        world.teardown()
    assert world.inputs.count("Y") == 0


def test_a_float_that_hangs_much_higher_than_logged_is_not_broken(world, tmp_path):
    use_blueprint(world, tmp_path, FLOATS)
    world.build()
    world.floats[(4, 2, 4)] = world.floats.pop((4, 2, 3))
    with pytest.raises(RoutineStopped, match="on layer 4, which the log does not have"):
        world.teardown()
    assert world.floats[(4, 2, 4)] == T


def test_a_scan_at_a_rise_of_no_measured_layer_stops(world, tmp_path):
    use_blueprint(world, tmp_path, FLOATS)
    world.build()
    world.g["_scan"] = lambda hands, log, facing: 8
    with pytest.raises(RoutineStopped, match="no layer it was measured for"):
        world.teardown()
    assert world.inputs.count("Y") == 0


TOWER = [["TT"], ["GG"], ["T."], ["G."], ["T."]]


def test_layers_4_and_5_go_on_in_magnet_rise_and_come_down_by_a_scan(world, tmp_path):
    use_blueprint(world, tmp_path, TOWER)
    assert "7 blocks placed and seen" in world.build()
    assert world.blocks[(2, 2)] == [T, G, T, G, T] and world.blocks[(3, 2)] == [T, G]
    assert world.high == [((2, 2), 3), ((2, 2), 5)]
    stand = world.transforms[0][1]
    assert world.transforms == [("on", stand), ("off", stand)] * 2
    assert world.form == "human" and world.hand is None and world.eaten == 0
    assert "taken down: 2 columns" in world.teardown()
    assert world.scans.count((2, 2)) == 6 and (3, 2) not in world.scans
    assert not world.floats and not any(world.blocks.values())
    assert world.stock == {T: 70, G: 99}


def test_a_low_gauge_is_filled_before_each_change_of_form(world, tmp_path):
    use_blueprint(world, tmp_path, TOWER)
    world.gauge = 0.1
    world.build()
    assert world.eaten == 2


def test_a_high_block_that_does_not_appear_is_placed_again(world, tmp_path):
    use_blueprint(world, tmp_path, TOWER)
    misplace(world, 6, None)
    assert "7 blocks" in world.build()
    assert len(world.events("not_placed")) == 1
    assert world.blocks[(2, 2)] == [T, G, T, G, T]
    assert [how for how, _ in world.transforms] == ["on", "off"] * 3


def test_a_high_block_on_another_cell_stops_the_build_and_is_taken_down(
    world, tmp_path
):
    use_blueprint(world, tmp_path, TOWER)
    misplace(world, 6)
    with pytest.raises(RoutineStopped, match="appeared over"):
        world.build()
    wrong = world.events("placed")[-1]
    assert wrong["meant"] == [2, 2, 4] and wrong["cell"][2] == 4
    assert world.form == "human"
    assert "taken down: 2 columns" in world.teardown()
    assert not world.floats and not any(world.blocks.values())
    assert world.stock == {T: 70, G: 99}


def test_a_quantity_that_is_not_one_stops_before_the_press(world, tmp_path):
    use_blueprint(world, tmp_path, TOWER)
    world.quantity = 4
    with pytest.raises(RoutineStopped, match="no single block was in hand"):
        world.build()
    assert world.inputs.count("A") == 5 and world.form == "human"
    assert world.blocks[(2, 2)] == [T, G, T]
    assert world.events()[-1]["event"] == "placing"
    assert "taken down: 2 columns" in world.teardown()
    assert world.stock == {T: 70, G: 99}


def test_a_tall_column_cut_off_half_way_is_finished_by_the_next_run(world, tmp_path):
    use_blueprint(world, tmp_path, TOWER)
    world.build()
    breaks = {"n": 0}
    old = world.zap

    def zap(hands, step):
        if world.front() == (2, 2):
            breaks["n"] += 1
            if breaks["n"] == 4:
                world.kill_at = "Y after"
        return old(hands, step)

    world.g["_zap"] = zap
    with pytest.raises(KeyboardInterrupt):
        world.teardown()
    assert world.hung((2, 2)) == [5]
    world.restart()
    world.g["_zap"] = old
    world.teardown()
    assert not world.floats and not any(world.blocks.values())
    assert world.stock == {T: 70, G: 99}


def test_a_tall_column_with_no_note_half_way_is_faced_by_turning(world, tmp_path):
    use_blueprint(world, tmp_path, [["T"], ["G"], ["T"], ["G"], ["T"]])
    world.build()
    breaks = {"n": 0}
    old = world.zap

    def zap(hands, step):
        breaks["n"] += 1
        world.pp = breaks["n"] != 4
        return old(hands, step)

    world.g["_zap"] = zap
    world.teardown()
    assert world.eaten == 1
    assert not world.floats and not any(world.blocks.values())
    assert world.stock == {T: 70, G: 99}


@pytest.mark.parametrize("failing", ["take", "_start_count"])
def test_a_stop_in_the_bag_while_transformed_ends_in_the_human_form(
    world, tmp_path, failing
):
    use_blueprint(world, tmp_path, TOWER)
    old = world.g[failing]

    def fail(hands, *args):
        if world.form == "magnet":
            world.context = "bag"
            raise RoutineStopped("the bag cursor cannot be read", step="bag")
        return old(hands, *args)

    world.g[failing] = fail
    with pytest.raises(RoutineStopped, match="the bag cursor cannot be read"):
        world.build()
    assert world.form == "human" and Hands(world).context() == "explore"
    world.g[failing] = old
    assert "taken down: 2 columns" in world.teardown()
    assert world.stock == {T: 70, G: 99}


def test_a_descent_that_fails_while_transformed_still_changes_back(world, tmp_path):
    use_blueprint(world, tmp_path, TOWER)

    def fail(hands):
        raise RoutineStopped("the placing context is gone", step="descend 1")

    world.g["_descend"] = fail
    with pytest.raises(RoutineStopped, match="the placing context is gone"):
        world.build()
    assert world.form == "human" and world.transforms[-1][0] == "off"


FLOOR = [["TT"], ["G."]]


def test_a_sunk_layer_replaces_the_ground_and_teardown_puts_it_back(world, tmp_path):
    use_blueprint(world, tmp_path, FLOOR, sunk=1)
    assert "2 ground cells replaced, 1 blocks placed" in world.build()
    assert world.ground == {(2, 2): T, (3, 2): T} and world.blocks[(2, 2)] == [G]
    assert world.spare == {SOIL: 36} and world.stock == {T: 68, G: 98}
    assert world.mode is False and world.form == "human"
    assert [line["was"] for line in world.events("replaced")] == [SOIL, SOIL]
    # Both cells in one change of form, from the end nearest the stand of the
    # picture taken before.
    assert world.transforms == [("on", (3, 2)), ("off", (2, 2))]
    world.transforms.clear()
    assert "2 ground cells put back as they were" in world.teardown()
    assert world.ground == {(2, 2): SOIL, (3, 2): SOIL}
    assert world.spare == {SOIL: 34} and world.stock == {T: 70, G: 99}
    assert world.mode is False and world.form == "human"
    # The block first, then the ground in the reverse of the order it was laid.
    assert world.transforms[-2:] == [("on", (2, 2)), ("off", (3, 2))]


def test_a_blueprint_of_ground_cells_alone_is_built_and_put_back(world, tmp_path):
    use_blueprint(world, tmp_path, [["TG"]], sunk=1)
    assert "2 ground cells replaced, 0 blocks placed" in world.build()
    assert world.ground == {(2, 2): T, (3, 2): G} and world.place.facing == "n"
    assert "taken down: 0 columns" in world.teardown()
    assert set(world.ground.values()) == {SOIL}
    assert world.spare == {SOIL: 34} and world.stock == {T: 70, G: 99}


def test_what_cannot_be_laid_is_refused_before_any_input(world, tmp_path):
    use_blueprint(world, tmp_path, [["T"], ["T"], ["G"]], sunk=2)
    with pytest.raises(RoutineStopped, match="deeper than one layer in the ground"):
        world.build()
    use_blueprint(world, tmp_path, [["T"], ["T"]], sunk=1)
    with pytest.raises(RoutineStopped, match="never seen to show"):
        world.build()
    assert world.inputs == [] and world.ground == {}


def test_a_swap_that_does_nothing_is_done_again(world, tmp_path):
    use_blueprint(world, tmp_path, FLOOR, sunk=1)
    misplace(world, 1, None)
    assert "2 ground cells replaced" in world.build()
    assert len(world.events("not_replaced")) == 1
    assert world.ground == {(2, 2): T, (3, 2): T}


def test_ground_of_a_kind_that_is_not_known_stops_the_build(world, tmp_path):
    use_blueprint(world, tmp_path, FLOOR, sunk=1)
    world.ground[(3, 2)] = "岩石"
    with pytest.raises(RoutineStopped, match="what lies there is not known"):
        world.build()
    assert [x["event"] for x in world.events()[-3:]] == ["mode", "replacing", "mode"]
    assert world.events("replaced") == []
    assert world.form == "human" and world.mode is False
    assert world.inputs.count("A") == 1
    with pytest.raises(RoutineStopped, match="do not say what lies there now"):
        world.teardown()
    assert world.inputs.count("A") == 1


@pytest.mark.parametrize("when", ["A", "A after"])
def test_a_swap_cut_off_is_settled_by_the_counts_kept_before_it(world, tmp_path, when):
    use_blueprint(world, tmp_path, FLOOR, sunk=1)
    world.kill_at = when
    with pytest.raises(KeyboardInterrupt):
        world.build()
    assert world.events()[-1]["event"] == "replacing"
    world.restart()
    out = world.teardown()
    settled = "replaced" if when == "A after" else "not_replaced"
    assert world.events_kept(out, settled)[0]["how"] == "after a restart"
    assert ("1 ground cells put back" in out) == (when == "A after")
    assert set(world.ground.values()) <= {SOIL}
    assert world.spare == {SOIL: 34} and world.stock == {T: 70, G: 99}
    assert world.mode is False


def test_a_swap_back_cut_off_is_not_done_twice(world, tmp_path):
    use_blueprint(world, tmp_path, FLOOR, sunk=1)
    world.build()
    world.kill_at = "A after"
    with pytest.raises(KeyboardInterrupt):
        world.teardown()
    assert world.ground == {(2, 2): SOIL, (3, 2): T}
    world.restart()
    presses = world.inputs.count("A")
    out = world.teardown()
    assert world.events_kept(out, "restored")[0]["how"] == "after a restart"
    assert world.inputs.count("A") == presses + 1
    assert set(world.ground.values()) == {SOIL}
    assert world.spare == {SOIL: 34} and world.stock == {T: 70, G: 99}


def test_a_stop_in_replace_mode_leaves_the_ordinary_mode(world, tmp_path):
    use_blueprint(world, tmp_path, FLOOR, sunk=1)
    world.quantity = 4
    with pytest.raises(RoutineStopped, match="no single block in replace mode"):
        world.build()
    assert world.mode is False and world.form == "human" and world.ground == {}
    world.quantity = 1
    assert "taken down: 0 columns" in world.teardown()
    assert world.spare == {SOIL: 34} and world.stock == {T: 70, G: 99}


def test_replace_mode_left_on_is_put_right_before_a_high_block(world, tmp_path):
    use_blueprint(world, tmp_path, TOWER)
    world.mode = True
    assert "7 blocks placed and seen" in world.build()
    assert world.mode is False and world.ground == {}
    assert world.blocks[(2, 2)] == [T, G, T, G, T]


def test_replace_mode_left_by_a_cut_off_run_is_left_before_the_position_check(
    world, tmp_path, monkeypatch
):
    use_blueprint(world, tmp_path, FLOOR, sunk=1)
    world.kill_at = "A after"
    with pytest.raises(KeyboardInterrupt):
        world.build()
    assert world.mode is True
    world.restart()

    def lost(hands):
        raise RoutineStopped("the origin is not in sight", step="check")

    monkeypatch.setitem(
        world.routines["teardown"].run.__globals__, "check_position", lost
    )
    with pytest.raises(RoutineStopped, match="the origin is not in sight"):
        world.teardown()
    assert world.mode is False and world.form == "human"
    assert world.events("mode")[-1]["replace"] is False
    assert world.ground == {(3, 2): T}


def test_an_empty_deep_layer_does_not_pass_for_a_floor(world, tmp_path):
    use_blueprint(world, tmp_path, [["."], ["T"], ["G"]], sunk=2)
    with pytest.raises(RoutineStopped, match="one layer in the ground at most"):
        world.build()
    assert world.inputs == [] and world.ground == {}


def test_a_line_is_not_placed_in_replace_mode(world, monkeypatch):
    scope = world.routines["build"].run.__globals__
    monkeypatch.setitem(scope, "_still", lambda hands: PICTURE)
    line = scope["_line"]
    world.form, world.hand, world.mode = "magnet", T, True
    with pytest.raises(RoutineStopped, match="replace mode is on"):
        line(Hands(world), "e", 1, object())
    assert "A" not in world.inputs


def test_the_last_block_of_a_stack_goes_into_the_ground_and_comes_back(world, tmp_path):
    """With exactly what the floor needs, and no soil before the build: the
    last swap each way empties a stack, and the mode is left with the other
    kind in hand."""
    use_blueprint(world, tmp_path, [["TT"]], sunk=1)
    world.spare = {T: 2, SOIL: 0}
    del world.stock[T]
    assert "2 ground cells replaced" in world.build()
    assert world.spare == {T: 0, SOIL: 2} and world.mode is False
    assert world.ground == {(2, 2): T, (3, 2): T}
    assert "2 ground cells put back as they were" in world.teardown()
    assert world.spare == {T: 2, SOIL: 0} and world.mode is False
    assert set(world.ground.values()) == {SOIL}


def test_a_run_cut_off_on_the_last_block_of_a_stack_is_settled(world, tmp_path):
    use_blueprint(world, tmp_path, [["T"]], sunk=1)
    world.spare = {T: 1, SOIL: 34}
    del world.stock[T]
    world.kill_at = "A after"
    with pytest.raises(KeyboardInterrupt):
        world.build()
    assert world.spare == {T: 0, SOIL: 35} and world.mode is True
    world.restart()
    out = world.teardown()
    assert world.events_kept(out, "replaced")[0]["how"] == "after a restart"
    assert "1 ground cells put back as they were" in out
    assert world.spare == {T: 1, SOIL: 34} and world.mode is False
    assert world.ground == {(2, 2): SOIL}


def test_a_floor_is_laid_in_runs_of_one_kind_and_a_limited_length(world, tmp_path):
    use_blueprint(world, tmp_path, [["TTTTTTTG", "TTTTTTTG"]], sunk=1)
    world.g["RUN"] = 4
    assert "16 ground cells replaced" in world.build()
    on = [at for how, at in world.transforms if how == "on"]
    # Seven T as four and three, the two G at the turn, seven T again.
    assert len(on) == 5 and world.glances == 16
    assert sorted(world.ground.values()) == sorted([T] * 14 + [G] * 2)
    assert "16 ground cells put back as they were" in world.teardown()
    assert set(world.ground.values()) == {SOIL}
    assert world.spare == {SOIL: 34} and world.stock == {T: 70, G: 99}


def test_a_run_cut_off_on_its_second_cell_is_settled(world, tmp_path):
    use_blueprint(world, tmp_path, [["TTT"]], sunk=1)
    real = world.g["_keep_counts"]
    kept = []

    def keep(log, marks):
        real(log, marks)
        kept.append(1)
        if len(kept) == 2:
            world.kill_at = "A after"

    world.g["_keep_counts"] = keep
    with pytest.raises(KeyboardInterrupt):
        world.build()
    assert len(world.ground) == 2
    world.restart()
    world.g["_keep_counts"] = real
    out = world.teardown()
    assert len(world.events_kept(out, "replaced")) == 2
    assert "2 ground cells put back as they were" in out
    assert set(world.ground.values()) == {SOIL}
    assert world.spare == {SOIL: 34} and world.stock == {T: 70, G: 99}


def test_a_stack_used_up_inside_a_run_stops_and_is_taken_back(world, tmp_path):
    use_blueprint(world, tmp_path, [["TTT"]], sunk=1)
    world.spare = {T: 2, SOIL: 34}
    del world.stock[T]
    with pytest.raises(RoutineStopped, match="is used up after"):
        world.build()
    assert len(world.ground) == 2
    assert world.mode is False and world.form == "human"
    assert "2 ground cells put back as they were" in world.teardown()
    assert world.spare == {T: 2, SOIL: 34}


def test_a_glance_compares_with_pictures_taken_with_the_cursor_where_it_is(monkeypatch):
    """The cell under the cursor is lit: the ground's picture from a look-up
    of its own is not alike with what one look at the held item shows."""
    scope = load_routines(PACK / "routines.py")["build"].run.__globals__
    count = [70, 34]
    cells = {(1, 2): (T, 0), (1, 10): (SOIL, 1)}

    def icon(frame, cell):
        picture = np.arange(64, dtype=np.uint8).reshape(8, 8) * (
            2 if cell[1] == 2 else 3
        )
        return picture + (40 if cell == frame else 0)

    def mark(frame, cell):
        number = count[cells[cell][1]]
        return np.random.default_rng(number).integers(0, 2, (32, 32), np.uint8)

    monkeypatch.setattr(scope["checks"], "cell_icon", icon)
    monkeypatch.setattr(scope["checks"], "count_mark", mark)
    # The frame stands for where the cursor is: on the held item.
    monkeypatch.setitem(scope, "_bag_cell", lambda hands, step: ((1, 2), 4, (1, 2)))
    monkeypatch.setitem(scope, "_retake", lambda hands, step: None)
    looked_up = {
        kind: ((4, *cell), mark(cell, cell), icon(cell, cell))
        for cell, (kind, _) in cells.items()
    }
    assert scope["_glance"](None, looked_up) is None
    marks = scope["_pictured"](None, looked_up)
    count[:] = [69, 35]
    now = scope["_glance"](None, marks)
    assert [scope["_same_stack"](marks[k], now[k]) for k in (T, SOIL)] == [False, False]
    count[:] = [69, 35]
    again = scope["_glance"](None, now)
    assert [scope["_same_stack"](now[k], again[k]) for k in (T, SOIL)] == [True, True]


FURNISHED = [["T..", "...", "..."]]


def furnish(world, tmp_path, pieces):
    world.stock.update({BENCH: 4, CRATE: 1})
    use_blueprint(world, tmp_path, FURNISHED, pieces=pieces)


@pytest.mark.parametrize(
    "cells, facing",
    [
        ([[2, 0], [2, 1]], "n"),
        ([[2, 1], [2, 2]], "s"),
        ([[1, 2], [2, 2]], "e"),
        ([[1, 1], [2, 1]], "w"),
    ],
)
def test_pieces_are_put_down_after_the_blocks_and_taken_up_first(
    world, tmp_path, cells, facing
):
    furnish(world, tmp_path, [(BENCH, cells, facing), (CRATE, [[0, 2]], "w")])
    out = world.build()
    assert "2 pieces put down" in out
    spots = {(2 + col, 2 + 2 - row) for row, col in cells}
    assert {frozenset(c): i for c, i in world.pieces.items()} == {
        frozenset(spots): BENCH,
        frozenset({(4, 4)}): CRATE,
    }
    # The last crate of the bag was used: no stack is left to compare.
    assert world.stock[CRATE] == 0
    kinds = [x["event"] for x in world.events()]
    assert kinds.index("putting") > kinds.index("placed")
    out = world.teardown()
    assert "2 pieces taken up" in out
    assert not world.pieces and world.stock[BENCH] == 4 and world.stock[CRATE] == 1


def test_a_piece_on_the_wrong_side_stops_and_is_taken_up(world, tmp_path):
    furnish(world, tmp_path, [(BENCH, [[2, 0], [2, 1]], "n")])
    world.falls = (-1, 0)
    # The planned stand is entered eastward, so west is the wrong side.
    with pytest.raises(RoutineStopped, match="is not seen on"):
        world.build()
    world.restart()
    assert "1 pieces taken up" in world.teardown()
    assert not world.pieces and world.stock[BENCH] == 4


@pytest.mark.parametrize("point", ["A", "A after", "Y after"])
def test_a_piece_cut_off_at_its_press_is_settled_by_the_next_run(
    world, tmp_path, point
):
    furnish(world, tmp_path, [(BENCH, [[2, 0], [2, 1]], "n")])
    if point.startswith("A"):
        real = world.g["_put"]

        def put(*args):
            world.kill_at = point
            return real(*args)

        world.g["_put"] = put
        with pytest.raises(KeyboardInterrupt):
            world.build()
        assert world.at_press[-1]["event"] == "putting"
    else:
        world.build()
        world.kill_at = point
        with pytest.raises(KeyboardInterrupt):
            world.teardown()
        assert world.at_press[-1]["event"] == "taking"
    world.restart()
    world.teardown()
    assert not world.pieces and world.stock[BENCH] == 4


@pytest.mark.parametrize(
    "cells, why",
    [([[0, 0]], "shares a column"), ([[1, 0]], None)],
)
def test_a_piece_that_cannot_be_put_down_is_refused_before_any_input(
    world, tmp_path, cells, why
):
    furnish(world, tmp_path, [(CRATE, cells, "n")])
    if why is None:
        assert "1 pieces put down" in world.build()
        return
    with pytest.raises(RoutineStopped, match=why):
        world.build()
    assert not world.inputs and not world.events()


def test_one_pass_over_the_bag_finds_every_item(tmp_path):
    g = load_routines(PACK / "routines.py")["build"].run.__globals__
    bag = {(4, 1, 1): "a", (4, 1, 2): "b", (3, 1, 1): "b", (3, 1, 2): "c"}
    looks = []

    def goto(hands, page, row, column):
        looks.append((page, row, column))
        if (page, row, column) not in bag:
            raise RoutineStopped("empty", step="goto")

    closed = []
    g.update(
        _goto=goto,
        _label=lambda hands, item: item,
        _close_bag=lambda hands: closed.append(1),
    )
    g["checks"].bag_label = lambda frame: bag[looks[-1]]
    g["checks"].same_label = lambda a, b: a == b
    g["checks"].count_mark = lambda frame, cell: cell
    hands = SimpleNamespace(frame=lambda: None)
    found = g["_find_all"](hands, ["c", "b"])
    assert found == {"b": ((4, 1, 2), (1, 2)), "c": ((3, 1, 2), (1, 2))}
    assert len(looks) == len(set(looks)) and not closed
    with pytest.raises(RoutineStopped, match="d is not in the bag"):
        g["_find_all"](hands, ["b", "d"])
    assert closed


def test_a_piece_narrower_than_its_cell_is_faced_with_one_push(world, tmp_path):
    furnish(world, tmp_path, [(BENCH, [[2, 0], [2, 1]], "n")])
    world.build()
    world.place.facing = "e"
    # More than a push against a block may slide, less than out of the cell.
    world.push_slide = 0.45
    faced = []
    real = world.g["_nudge"]
    world.g["_nudge"] = lambda hands, way: (
        faced.append(way),
        real(hands, way),
        # Only the push at the bench finds a gap.
        setattr(world, "push_slide", 0.0),
    )
    assert "1 pieces taken up" in world.teardown()
    assert faced == ["n"]
    # Back on the middle of the cell before the prompt is read, and not by a
    # step into the bench.
    assert any({(2, 2), (3, 2)} <= set(avoid) for _, avoid in world.recentres)


def test_what_stood_there_before_a_piece_was_let_go_is_not_picked_up(world, tmp_path):
    furnish(world, tmp_path, [(CRATE, [[0, 2]], "w")])
    real = world.g["_put"]

    def put(*args):
        world.kill_at = "A"
        return real(*args)

    world.g["_put"] = put
    with pytest.raises(KeyboardInterrupt):
        world.build()
    # Not the build's: the crate of the log never left the bag.
    world.pieces[((4, 4),)] = CRATE
    world.restart()
    # It is in the way of the last pictures, and stays.
    with pytest.raises(RoutineStopped, match="blocked"):
        world.teardown()
    assert world.pieces == {((4, 4),): CRATE}
    assert world.stock[CRATE] == 1


def test_a_material_for_the_machine_is_refused_before_any_input(world, tmp_path):
    use_blueprint(world, tmp_path, FURNISHED, pieces=[("水泥", [[0, 2]], "w")])
    with pytest.raises(RoutineStopped, match="knows only"):
        world.build()
    assert not world.inputs and not world.events()


def test_changing_back_on_ground_without_a_match_is_no_stop_in_one_form(world):
    world.g["position"].moved = lambda a, b, form, form_b=None: (0.1, 0.0, 0.0)
    world.g["_change_back"](Hands(world), PICTURE, "step")
    with pytest.raises(RoutineStopped, match="not where it stood"):
        world.g["_change_back"](Hands(world), PICTURE, "step", "carrying")


def test_a_piece_that_left_the_bag_for_another_cell_is_not_confused(world, tmp_path):
    furnish(world, tmp_path, [(CRATE, [[0, 2]], "w")])
    unchanged = {(e, n): 0.0 for e in (-1, 0, 1) for n in (-1, 0, 1)}
    world.g["position"].covered = lambda before, after, form: unchanged
    with pytest.raises(RoutineStopped, match="is not seen on"):
        world.build()
    world.restart()
    # A crate is offered in front, but the cell looks as it did before.
    with pytest.raises(RoutineStopped, match="looks as it did before"):
        world.teardown()
    assert "Y" not in world.inputs and world.stock[CRATE] == 0


def test_a_picture_that_is_not_written_stops_before_the_press(world, tmp_path):
    furnish(world, tmp_path, [(CRATE, [[0, 2]], "w")])
    cv2 = world.g["checks"].cv2
    lost = SimpleNamespace(
        **{name: getattr(cv2, name) for name in ("imread",)},
        imwrite=lambda path, frame: (
            "piece-before" not in path and cv2.imwrite(path, frame)
        ),
    )
    world.g["checks"].cv2 = lost
    with pytest.raises(RoutineStopped, match="could not write"):
        world.build()
    assert not world.events("putting") and not world.pieces
