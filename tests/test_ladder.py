"""ladder_for(): rungs at or below the source height, plus a source-height rung."""

from modules.ladder import RUNGS, ladder_for


def _heights(rungs):
    return [rung["height"] for rung in rungs]


def test_rung_table_matches_the_reference_ladder():
    assert _heights(RUNGS) == [360, 720, 1080]


def test_1080p_source_gets_every_rung():
    assert _heights(ladder_for(1080)) == [360, 720, 1080]


def test_480p_source_gets_360p_plus_a_source_rung():
    assert _heights(ladder_for(480)) == [360, 480]


def test_a_source_between_rungs_gets_a_rung_capped_at_480p():
    assert _heights(ladder_for(900)) == [360, 480, 720]


def test_a_source_below_every_rung_still_gets_one_rung():
    assert _heights(ladder_for(240)) == [240]


def test_a_source_exactly_on_a_rung_gets_no_extra_rung():
    assert _heights(ladder_for(720)) == [360, 720]


def test_a_portrait_1080p_source_is_measured_by_height():
    assert _heights(ladder_for(1920)) == [360, 720, 1080]


def test_rungs_are_sorted_lowest_first():
    heights = _heights(ladder_for(1080))
    assert heights == sorted(heights)


def test_rung_names_are_unique():
    names = [rung["name"] for rung in ladder_for(1080)]
    assert len(set(names)) == len(names)


def test_every_rung_carries_a_name_and_a_bitrate():
    rungs = ladder_for(480)
    assert [rung["name"] for rung in rungs] == ["360p", "480p"]
    assert [rung["bitrate"] for rung in rungs] == [800, 800]


def test_a_source_height_rung_borrows_the_closest_ceiling():
    rungs = ladder_for(700)
    assert [rung["height"] for rung in rungs] == [360, 480]
    assert rungs[-1]["bitrate"] == 800          # closest to 360p
