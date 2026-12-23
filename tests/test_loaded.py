"""Reading what Picard has loaded, against stand-ins for Picard's objects,
and the fallbacks when those objects are missing or behave differently."""

from importlib import import_module

import pytest

RELEASE_ID = "99e8f0f2-aece-41f2-80e2-f47296d840c3"
OTHER_ID = "25f8f591-9620-4188-a93a-a0685d65a0c0"
RELEASE = {"id": RELEASE_ID, "media": [{"tracks": []}]}


class _Album:
    def __init__(self, album_id, title, artist, release=None):
        self.id = album_id
        self.metadata = {"album": title, "albumartist": artist}
        if release is not None:
            self._release_node_cache = release


class _Track:
    def __init__(self, album, track_id):
        self.album = album
        self.metadata = {"musicbrainz_trackid": track_id}


class _File:
    def __init__(self, parent_item):
        self.parent_item = parent_item


class _Cluster:
    def __init__(self, album):
        self.album = album
        self.metadata = {}


class _Window:
    def __init__(self, selected):
        self.selected_objects = selected


class _Tagger:
    def __init__(self, albums, selected=()):
        self.albums = {album.id: album for album in albums}
        self.window = _Window(list(selected))


@pytest.fixture
def loaded(plugin):
    return import_module(plugin.__name__ + ".loaded")


@pytest.fixture
def mass():
    return _Album(RELEASE_ID, "Mass in B minor", "Bach; Gardiner", RELEASE)


@pytest.fixture
def quartets():
    return _Album(OTHER_ID, "String Quartets", "Bartók")


def test_loaded_albums(loaded, api, mass, quartets):
    api.tagger = _Tagger([mass, quartets, _Album("NATS", "Standalone", "")])
    assert loaded.loaded_albums(api) == [
        (RELEASE_ID, "Mass in B minor – Bach; Gardiner"),
        (OTHER_ID, "String Quartets – Bartók"),
    ]


def test_selected_album(loaded, api, mass, quartets):
    track = _Track(mass, "t1")
    for selected, expected in [
        ([], None),
        ([quartets, mass], (OTHER_ID, None)),
        ([track], (RELEASE_ID, "t1")),
        ([_File(track)], (RELEASE_ID, "t1")),
        ([_File(_Cluster(quartets))], (OTHER_ID, None)),
        ([_File(_Cluster(None)), mass], (RELEASE_ID, None)),
    ]:
        api.tagger = _Tagger([mass, quartets], selected)
        assert loaded.selected_album(api) == expected


def test_album_data(plugin, loaded, api, mass, quartets):
    api.tagger = _Tagger([mass, quartets])
    cache = plugin.fetching.album_cache(mass)
    cache["works"] = {"w1": {"data": {"id": "w1"}}, "w2": {"data": None}}
    assert loaded.album_data(api, RELEASE_ID) == (
        RELEASE,
        {"w1": {"id": "w1"}},
        None,
    )
    # no stored release, or not loaded at all: fetch instead
    assert loaded.album_data(api, OTHER_ID) is None
    assert loaded.album_data(api, "missing") is None


class _Broken:
    def __getattr__(self, name):
        raise RuntimeError(name)


def test_picard_internals_changed(loaded, api, mass):
    for tagger in [None, _Broken(), _Tagger([mass], [_Broken()])]:
        api.tagger = tagger
        assert loaded.selected_album(api) is None
        assert loaded.album_data(api, "missing") is None
    api.tagger = _Tagger([_Album(RELEASE_ID, "", "")])
    api.tagger.albums[RELEASE_ID].metadata = _Broken()
    assert loaded.loaded_albums(api) == [(RELEASE_ID, RELEASE_ID)]
    for release in ["not a release", {"media": None}, {"media": [{"tracks": [1]}]}]:
        api.tagger.albums[RELEASE_ID]._release_node_cache = release
        assert loaded.album_data(api, RELEASE_ID) is None


def test_no_tagger(loaded, api):
    # the test api has no tagger attribute at all
    assert loaded.loaded_albums(api) == []
    assert loaded.selected_album(api) is None
    assert loaded.album_data(api, RELEASE_ID) is None
