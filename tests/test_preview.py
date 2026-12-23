def _recorded_at(name, begin=None, end=None):
    return {
        "target-type": "place",
        "type": "recorded at",
        "begin": begin,
        "end": end,
        "place": {"id": name, "name": name},
    }


def _release(relations):
    recording = {"id": "r1", "title": "Kyrie", "relations": relations}
    return {
        "artist-credit": [],
        "media": [{"tracks": [{"id": "t1", "recording": recording}]}],
    }


def _sections(plugin, api, release, **kwargs):
    track = release["media"][0]["tracks"][0]
    sections, _pending = plugin.preview.preview_sections(
        api.plugin_config, release, track, lambda work_id: (True, None), **kwargs
    )
    return sections


def test_recording_locations(plugin):
    recordings = [
        {"id": "r1", "relations": [_recorded_at("St John's", "1985-03", "1985-04")]},
        {"id": "r2", "relations": []},
    ]
    found = plugin.mbdata.recording_locations(recordings)
    assert list(found) == ["r1"]
    assert [e["name"] for e in found["r1"]["place"]] == ["St John's"]
    assert found["r1"]["dates"] == ("1985-03", "1985-04")


def test_preview_locations(plugin, api):
    release = _release([_recorded_at("St John's", "1985-03-01", "1985-03-03")])
    # read off the release's own relationships
    sections = _sections(plugin, api, release)
    assert sections["location"]["canonical"] == ["St John's"]
    assert sections["recordingdate"] == "1985-03-03"

    # browsed separately, the way an album loaded in Picard has them
    browsed = plugin.mbdata.recording_locations(
        [{"id": "r1", "relations": [_recorded_at("Abbey Road", "1990")]}]
    )
    sections = _sections(plugin, api, _release([]), locations=browsed)
    assert sections["location"]["canonical"] == ["Abbey Road"]
    assert sections["recordingdate"] == "1990"

    sections = _sections(plugin, api, release, locations={})
    assert sections["location"] is None
