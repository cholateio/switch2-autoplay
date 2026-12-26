"""The order of placing and taking down a Pokopia blueprint (pure logic)."""

import importlib.util
import sys
from pathlib import Path

import pytest
import yaml

from autoplay.core.tools.blueprint import load_module

PACK = Path(__file__).parents[2] / "game_packs" / "pokopia"
bp = load_module(PACK)
_spec = importlib.util.spec_from_file_location("_pokopia_build", PACK / "build.py")
build = importlib.util.module_from_spec(_spec)
sys.modules[_spec.name] = build
_spec.loader.exec_module(build)

T, G = "時尚石頭地磚", "草原的草皮"
ALL = ("n", "e", "s", "w")


def blueprint(name: str):
    data = yaml.safe_load(
        (PACK / "blueprints" / f"{name}.yaml").read_text(encoding="utf-8")
    )
    parsed, errors = bp.parse(data)
    assert errors == []
    return parsed


def custom(rows_per_layer: list[list[str]], sunk: int = 0):
    data = {
        "sunk": sunk,
        "name": "t",
        "size": {
            "width": len(rows_per_layer[0][0]),
            "depth": len(rows_per_layer[0]),
            "layers": len(rows_per_layer),
        },
        "axes": {"row0": "back", "col0": "left", "layer0": "bottom"},
        "palette": {"T": T, "G": G},
        "layers": [{"rows": rows} for rows in rows_per_layer],
    }
    parsed, errors = bp.parse(data)
    assert errors == []
    return parsed


def test_cells_follow_the_fixed_mapping():
    cells = build.cells(blueprint("floor-wall-3"))
    assert cells[(2, 4, 2)] == G
    assert cells[(2, 2, 1)] == T
    assert len(cells) == 15


def test_every_job_stands_on_a_free_cell_it_can_walk_to():
    cells = build.cells(blueprint("floor-wall-5"))
    jobs = build.build_order(cells, 5, 5, ALL, 3)
    assert len(jobs) == 35
    assert {job.cell for job in jobs} == set(cells)
    area = build.site(5, 5)
    heights, here = {}, (0, 0)
    for job in jobs:
        x, y, h = job.cell
        assert heights.get(job.stand, 0) == 0
        assert build.path(here, job.stand, heights, area, (job.cell[:2],)) is not None
        dx, dy = build.DIRS[job.facing]
        assert (job.stand[0] + dx, job.stand[1] + dy) == (x, y)
        assert heights.get((x, y), 0) == h - 1
        spare = [
            (job.stand[0] + ax, job.stand[1] + ay)
            for ax, ay in build.DIRS.values()
            if (job.stand[0] + ax, job.stand[1] + ay) != (x, y)
        ]
        assert any(
            area[0] <= sx <= area[2]
            and area[1] <= sy <= area[3]
            and not heights.get((sx, sy), 0)
            for sx, sy in spare
        )
        heights[(x, y)] = h
        here = job.stand


def test_a_layer_is_finished_before_the_next():
    jobs = build.build_order(build.cells(blueprint("floor-wall-5")), 5, 5, ALL, 3)
    layers = [job.cell[2] for job in jobs]
    assert layers == sorted(layers)


def test_facing_north_only_still_fills_a_floor():
    cells = build.cells(blueprint("floor-wall-5"))
    floor = {c: item for c, item in cells.items() if c[2] == 1}
    assert len(build.build_order(floor, 5, 5, ("n",), 3)) == 25
    with pytest.raises(build.Unbuildable) as caught:
        build.build_order(cells, 5, 5, ("n",), 3)
    assert set(caught.value.cells) == {c for c in cells if c[2] > 1}
    assert len(caught.value.cells) == 10


def test_a_floating_cell_a_roof_cell_and_a_cell_above_reach_are_refused():
    floating = custom([["T.."], ["..T"]])
    with pytest.raises(build.Unbuildable) as caught:
        build.build_order(build.cells(floating), 3, 1, ALL, 3)
    assert caught.value.cells == {(4, 2, 2): "nothing under it"}
    assert "(4, 2, 2)" in str(caught.value)

    roof = custom([["TTT", "TTT", "TTT"], ["TTT", "TTT", "TTT"]])
    with pytest.raises(build.Unbuildable) as caught:
        build.build_order(build.cells(roof), 3, 3, ALL, 3)
    assert (3, 3, 2) in caught.value.cells
    assert "no free cell" in caught.value.cells[(3, 3, 2)]

    tall = custom([["T"], ["T"], ["T"], ["T"]])
    with pytest.raises(build.Unbuildable) as caught:
        build.build_order(build.cells(tall), 1, 1, ALL, 3)
    assert caught.value.cells == {(2, 2, 4): "above the reach of 3 layers"}


def simulate(cells, jobs, area):
    """Walk the jobs in order on a model of the site: every stand is free
    and reachable, and a floating cell has one of its layer beside it."""
    standing, here = set(), (0, 0)
    for job in jobs:
        x, y, h = job.cell
        heights = {}
        for cx, cy, _ in standing:
            heights[(cx, cy)] = heights.get((cx, cy), 0) + 1
        assert not heights.get(job.stand, 0)
        assert build.path(here, job.stand, heights, area, (job.cell[:2],)) is not None
        dx, dy = build.DIRS[job.facing]
        assert (job.stand[0] + dx, job.stand[1] + dy) == (x, y)
        under = [(x, y, k) in standing for k in range(1, h)]
        assert job.floating == (h > 1 and not any(under))
        if job.floating:
            assert any(
                (x + ax, y + ay, h) in standing for ax, ay in build.DIRS.values()
            )
        else:
            assert all(under)
        standing.add(job.cell)
        here = job.stand
    assert standing == set(cells)


def test_a_floating_cell_is_placed_beside_one_of_its_layer():
    # An eave: the front row hangs on the second layer of the back row.
    eave = custom([["TTT", "..."], ["GGG", "TTT"]])
    cells = build.cells(eave)
    with pytest.raises(build.Unbuildable) as caught:
        build.build_order(cells, 3, 2, ALL, 3)
    assert set(caught.value.cells.values()) == {"nothing under it"}
    jobs = build.build_order(cells, 3, 2, ALL, 3, floats=(2, 3))
    assert [job.floating for job in jobs] == [False] * 6 + [True] * 3
    simulate(cells, jobs, build.site(3, 2))


def test_floating_cells_go_outward_from_what_holds_them():
    # One pillar three high, an arm of three cells on its top layer.
    arm = custom([["T..."], ["G..."], ["TTTT"]])
    cells = build.cells(arm)
    jobs = build.build_order(cells, 4, 1, ALL, 3, floats=(2, 3))
    assert [job.cell for job in jobs[-3:]] == [(3, 2, 3), (4, 2, 3), (5, 2, 3)]
    simulate(cells, jobs, build.site(4, 1))
    # A ring of floats around a pillar: every one is held when its turn comes.
    ring = custom([[".....", "..T..", "....."], [".TTT.", ".TGT.", ".TTT."]])
    cells = build.cells(ring)
    jobs = build.build_order(cells, 5, 3, ALL, 3, floats=(2, 3))
    simulate(cells, jobs, build.site(5, 3))


def test_floating_cells_that_were_never_measured_are_refused():
    alone = custom([["T.."], ["..T"]])
    with pytest.raises(build.Unbuildable) as caught:
        build.build_order(build.cells(alone), 3, 1, ALL, 3, floats=(2, 3))
    assert caught.value.cells == {(4, 2, 2): "no block of its layer holds it"}

    stacked = custom([["T."], ["GT"], [".T"]])
    with pytest.raises(build.Unbuildable) as caught:
        build.build_order(build.cells(stacked), 2, 1, ALL, 3, floats=(2, 3))
    assert caught.value.cells == {
        (3, 2, 3): "it lies on a floating block: not measured"
    }

    gap = custom([["TT"], ["G."], ["TT"]])
    with pytest.raises(build.Unbuildable) as caught:
        build.build_order(build.cells(gap), 2, 1, ALL, 3, floats=(2, 3))
    assert caught.value.cells == {
        (3, 2, 3): "nothing under it, and a block lower in its column"
    }

    third = custom([["T."], ["G."], ["TT"]])
    with pytest.raises(build.Unbuildable) as caught:
        build.build_order(build.cells(third), 2, 1, ALL, 3, floats=(2,))
    assert caught.value.cells == {(3, 2, 3): "nothing under it"}


def test_teardown_knows_which_columns_float():
    placed = {(2, 2, 1): T, (2, 2, 2): G, (3, 2, 2): T, (4, 2, 3): T}
    order = build.teardown_order(placed, 3, 1, ALL, (0, 0), pending=(4, 2, 2))
    by_column = {t.column: t for t in order}
    solid, low, high = (by_column[(x, 2)] for x in (2, 3, 4))
    assert (solid.layers, solid.solid, solid.lowest) == ((1, 2), True, 1)
    assert (low.layers, low.solid, low.lowest) == ((2,), False, 2)
    assert (high.layers, high.maybe, high.pending) == ((3,), True, 2)
    assert (high.solid, high.lowest) == (False, 2)
    # A pending cell on top of a solid column leaves it solid.
    order = build.teardown_order(placed, 3, 1, ALL, (0, 0), pending=(2, 2, 3))
    assert {t.column: t for t in order}[(2, 2)].solid


def test_a_column_that_stops_nothing_needs_a_stand_to_turn_on():
    # (3, 3) floats on layer 3 over a pocket: its stand (3, 2) is walled in
    # on every other side, so there is no cell to step into and back after
    # the turn until one of those is taken down.
    placed = {(x, y, 1): T for x, y in ((2, 2), (4, 2), (3, 1))}
    placed[(3, 3, 3)] = T
    order = build.teardown_order(placed, 3, 3, ("n", "e", "w"), (3, 2))
    assert order[0].column != (3, 3)
    assert next(t for t in order if t.column == (3, 3)).stand == (3, 2)
    with pytest.raises(build.Unbuildable):
        build.teardown_order(placed, 3, 3, ("n",), (3, 2))
    # A block on the ground there stops a push, and no turn is needed.
    placed[(3, 3, 1)] = placed.pop((3, 3, 3))
    order = build.teardown_order(placed, 3, 3, ("n",), (3, 2))
    assert order[0].column == (3, 3)


def test_teardown_takes_a_column_from_one_stand():
    cells = build.cells(blueprint("floor-wall-5"))
    order = build.teardown_order(cells, 5, 5, ALL, (0, 0))
    assert len(order) == 25
    assert sorted(t.count for t in order) == [1] * 20 + [3] * 5
    assert {t.column for t in order if t.count == 3} == {(x, 6) for x in range(2, 7)}
    heights = {}
    for x, y, _ in cells:
        heights[(x, y)] = heights.get((x, y), 0) + 1
    for take in order:
        assert heights.get(take.stand, 0) == 0
        dx, dy = build.DIRS[take.facing]
        assert (take.stand[0] + dx, take.stand[1] + dy) == take.column
        assert heights[take.column] == take.count
        heights[take.column] = 0
    assert not any(heights.values())


def test_teardown_of_a_half_built_log():
    jobs = build.build_order(build.cells(blueprint("floor-wall-5")), 5, 5, ALL, 3)
    placed = {job.cell: job.item for job in jobs[:11]}
    order = build.teardown_order(placed, 5, 5, ALL, jobs[10].stand)
    assert {t.column for t in order} == {c[:2] for c in placed}
    assert sum(t.count for t in order) == 11


def test_a_column_with_a_pending_cell_may_hold_one_more():
    placed = {(2, 2, 1): T, (3, 2, 1): T}
    order = build.teardown_order(placed, 3, 3, ALL, (0, 0), pending=(2, 2, 2))
    by_column = {t.column: t for t in order}
    assert (by_column[(2, 2)].count, by_column[(2, 2)].maybe) == (1, True)
    assert (by_column[(3, 2)].count, by_column[(3, 2)].maybe) == (1, False)
    order = build.teardown_order(placed, 3, 3, ALL, (0, 0), pending=(4, 4, 1))
    by_column = {t.column: t for t in order}
    assert (by_column[(4, 4)].count, by_column[(4, 4)].maybe) == (0, True)


def test_a_stand_with_no_free_cell_but_the_target_is_not_used():
    # A pocket: (3, 3) is open ground walled in on three sides; a block for
    # it would have to be placed from (3, 2), whose only other neighbours
    # are blocks or the target itself.
    cells = {(x, y, 1): T for x in (2, 3, 4) for y in (2, 3, 4) if (x, y) != (3, 2)}
    jobs = build.build_order(cells, 3, 3, ALL, 3)
    centre = next(job for job in jobs if job.cell == (3, 3, 1))
    heights = {job.cell[:2]: 1 for job in jobs[: jobs.index(centre)]}
    others = [
        (centre.stand[0] + ax, centre.stand[1] + ay)
        for ax, ay in build.DIRS.values()
        if (centre.stand[0] + ax, centre.stand[1] + ay) != (3, 3)
    ]
    assert any(not heights.get(spot, 0) for spot in others)


def test_unseen_names_a_block_on_its_own_kind():
    cells = {(2, 2, 1): T, (2, 2, 2): T, (3, 2, 1): T, (3, 2, 2): G}
    seen = {(T, build.GROUND), (G, T), (T, G)}
    assert build.unseen(cells, seen) == [(2, 2, 2)]
    assert build.unseen(build.cells(blueprint("floor-wall-5")), seen) == []


def test_path_goes_around_blocks_and_stays_in_the_site():
    area = build.site(3, 3)
    heights = {(1, y): 1 for y in range(5)}
    walk = build.path((0, 0), (2, 0), heights, area)
    assert walk is not None and len(walk) == 12
    heights[(1, 5)] = 1
    assert build.path((0, 0), (2, 0), heights, area) is None
    assert build.path((0, 0), (0, 0), heights, area) == []
    around = build.path((0, 0), (0, 2), {}, area, avoid=((0, 1),))
    assert len(around) == 4 and around[0] in "ew"


def test_the_two_acceptance_blueprints_pass_the_blueprint_check():
    for name in ("floor-wall-3", "floor-wall-5"):
        report = bp.check(PACK / "blueprints" / f"{name}.yaml")
        assert report.errors == []


def test_expected_shows_the_top_block_of_every_column():
    small = blueprint("floor-wall-3")
    assert build.expected(small, 0) == [
        "y\\x 2  3  4",
        "  4 T1 T1 T1",
        "  3 T1 T1 T1",
        "  2 T1 T1 T1",
    ]
    assert build.expected(small, 2)[1] == "  4 T3 T3 T3"
    assert build.expected(small, 1)[1:3] == ["  4 G2 G2 G2", "  3 T1 T1 T1"]


def test_stand_for_is_the_nearest_free_cell_beside_a_column():
    area = build.site(3, 3)
    heights = {(2, 2): 1, (3, 2): 1, (4, 2): 1, (3, 3): 1}
    assert build.stand_for((3, 3), heights, area, ALL, (0, 0)) == ((2, 3), "e")
    assert build.stand_for((3, 3), heights, area, ALL, (5, 3)) == ((4, 3), "w")
    # Walled in on all four sides: nowhere to stand.
    heights.update({(2, 3): 1, (4, 3): 1, (3, 4): 1})
    assert build.stand_for((3, 3), heights, area, ALL, (0, 0)) is None


def test_a_column_goes_as_high_as_the_reach_and_floats_only_where_measured():
    tower = custom([["T"], ["G"], ["T"], ["G"], ["T"]])
    jobs = build.build_order(build.cells(tower), 1, 1, ALL, 5, floats=(2, 3))
    assert [job.cell for job in jobs] == [(2, 2, layer) for layer in range(1, 6)]
    assert len({(job.stand, job.facing) for job in jobs}) == 1
    (take,) = build.teardown_order([job.cell for job in jobs], 1, 1, ALL, (0, 0))
    assert take.solid and take.layers == (1, 2, 3, 4, 5)

    with pytest.raises(build.Unbuildable) as caught:
        build.build_order(build.cells(tower), 1, 1, ALL, 4, floats=(2, 3))
    assert caught.value.cells == {(2, 2, 5): "above the reach of 4 layers"}

    high = custom([["T."], ["G."], ["T."], ["GT"]])
    with pytest.raises(build.Unbuildable) as caught:
        build.build_order(build.cells(high), 2, 1, ALL, 5, floats=(2, 3))
    assert caught.value.cells == {(3, 2, 4): "nothing under it"}


def test_a_sunk_layer_is_the_ground_and_the_next_one_stands_on_it():
    shop = custom([["TT", "T."], ["G.", ".."]], sunk=1)
    assert build.floor(shop) == {(2, 3): T, (3, 3): T, (2, 2): T}
    assert build.cells(shop) == {(2, 3, 1): G}
    assert build.unseen(build.cells(shop), {(G, T)}, build.floor(shop)) == []
    assert build.unseen(build.cells(shop), {(G, build.GROUND)}, build.floor(shop)) == [
        (2, 3, 1)
    ]
    assert build.expected(shop, -1) == ["y\\x 2  3", "  3 T0 T0", "  2 T0 ."]
    assert build.expected(shop, 0) == ["y\\x 2  3", "  3 G1 T0", "  2 T0 ."]

    with pytest.raises(build.Unbuildable) as caught:
        build.floor(custom([["T"], ["G"], ["T"]], sunk=2))
    assert caught.value.cells == {
        (2, 2, -1): "deeper than one layer in the ground",
        (2, 2, 0): "sunk is 2: one layer in the ground at most",
    }
    # An empty or sparse deep layer does not make it a floor of one layer.
    for layers in ([["."], ["T"], ["G"]], [["T."], ["TT"], ["G."]], [["."], ["."]]):
        with pytest.raises(build.Unbuildable, match="one layer"):
            build.floor(custom(layers, sunk=2))
    assert build.floor(custom([["T"]])) == {}


def test_the_ground_is_replaced_row_by_row_from_the_near_end():
    spots = [(x, y) for x in (2, 3, 4) for y in (2, 3)]
    assert build.floor_order(spots, (1, 1)) == [
        (2, 2),
        (3, 2),
        (4, 2),
        (4, 3),
        (3, 3),
        (2, 3),
    ]
    assert build.floor_order([(2, 2), (3, 2)], (5, 1)) == [(3, 2), (2, 2)]


def test_runs_are_cut_by_distance_kind_and_length():
    cells = [((2, 2), T), ((3, 2), T), ((3, 3), T), ((2, 3), G), ((5, 3), G)]
    assert build.runs(cells, 12) == [
        ([(2, 2), (3, 2), (3, 3)], T),
        ([(2, 3)], G),
        ([(5, 3)], G),
    ]
    assert [spots for spots, _ in build.runs(cells[:3], 2)] == [
        [(2, 2), (3, 2)],
        [(3, 3)],
    ]
    assert build.runs([], 12) == []
