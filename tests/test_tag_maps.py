"""``pulse-ep-tag-maps``: the name, data and coordinate layers on stub maps.

Pins the results of the release before the sub-region series token was given
a neutral name in the source (0.7.0), so the renaming cannot change a tag.
"""

from __future__ import annotations

import types

import numpy as np

from pulse_ep.cli import tag_maps

TOKEN = tag_maps._SERIES_TOKEN
PACE_VALUES = [[-90.0, 1.0], [-60.0, 2.0]]  # the legacy act_bip array of a CARTO pace map
OFFSET_LATERAL = np.array([[20.0, 0.0, 0.0], [22.0, 0.0, 0.0]])


def _attributes(name, act_bip=PACE_VALUES, reference=None, xyz=None):
    stub = types.SimpleNamespace(map_name=name, study_name="S", act_bip=act_bip)
    return tag_maps.build_attributes(stub, reference, xyz=xyz)


def test_a_series_map_is_left_atrial_and_not_tagged_as_pace_map_from_its_values():
    attributes, reason, _ = _attributes(f"2-{TOKEN} Dach")
    assert attributes == {"atrium": "LA", "part": "roof"}
    assert "in [0,100]" in reason  # the values looked like scores, and were not used


def test_the_series_reference_is_the_full_map_and_is_never_placed_by_coordinates():
    attributes, _, coord_part = _attributes(
        f"1-{TOKEN} ALLES", reference=np.zeros(3), xyz=OFFSET_LATERAL
    )
    assert attributes == {"atrium": "LA", "part": "full"}
    assert coord_part is None
    assert tag_maps._SERIES_REFERENCE.search(f"1-{TOKEN} ALLES")
    assert not tag_maps._SERIES_REFERENCE.search(f"2-{TOKEN} DACH")


def test_a_series_map_without_a_region_in_its_name_is_placed_by_its_offset():
    attributes, _, coord_part = _attributes(
        f"3-{TOKEN} B", reference=np.zeros(3), xyz=OFFSET_LATERAL
    )
    assert coord_part == "lateral wall"
    assert attributes["atrium"] == "LA"


def test_other_maps_use_the_name_and_the_legacy_array():
    assert _attributes("4-LA PaceMap")[0] == {
        "atrium": "LA",
        "type": "pacemapping",
        "pacemap": True,
    }
    assert _attributes("5-Sinus")[0] == {"type": "activation-SR", "pacemap": False}
    # No keyword in the name: negative values within [-100, 0] decide.
    assert _attributes("6-Remap")[0]["pacemap"] is True
    assert tag_maps.data_is_pacemapping(None) == (None, "no act_bip data")


def test_the_token_is_a_whole_word():
    assert tag_maps.name_detect_atrium(f"{TOKEN}NDA", "S") is None
    assert tag_maps.name_detect_atrium(f"x {TOKEN.lower()} y", "S") == "LA"
