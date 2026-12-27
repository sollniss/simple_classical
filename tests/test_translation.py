"""Artist names translated the way Picard translates its own artist tags."""

import inspect
from types import SimpleNamespace

import pytest
from picard import mbjson

ARTIST_NAME = "894afba6-2816-3c24-8072-eadb66bd04bc"
LEGAL_NAME = "d4dcd0c0-b341-3612-a332-c0ce797b25cf"
SEARCH_HINT = "1937e404-b981-3cb7-8151-4c86ebfc8d8e"


def _alias(name, sort, locale, type_id=ARTIST_NAME, primary=True):
    return {
        "name": name,
        "sort-name": sort,
        "locale": locale,
        "type-id": type_id,
        "primary": primary,
    }


TCHAIKOVSKY = {
    "id": "tchaikovsky",
    "name": "Пётр Ильич Чайковский",
    "sort-name": "Tchaikovsky, Pyotr Ilyich",
    "aliases": [
        _alias("Pyotr Ilyich Tchaikovsky", "Tchaikovsky, Pyotr Ilyich", "en"),
        _alias("Peter Iljitsch Tschaikowski", "Tschaikowski, Peter Iljitsch", "de"),
        _alias("Pierre Tchaïkovski", "Tchaïkovski, Pierre", "fr", primary=False),
        _alias("P. I. Tchaikovsky", "Tchaikovsky, P. I.", "en_GB", SEARCH_HINT),
    ],
}
BALTSA = {"id": "baltsa", "name": "Aγνή Mπάλτσα", "sort-name": "Baltsa, Agnes"}
KARAJAN = {
    "id": "karajan",
    "name": "Herbert von Karajan",
    "sort-name": "Karajan, Herbert von",
}


def _global(**changes):
    setting = {
        "translate_artist_names": True,
        "translate_track_titles": True,
        "translate_artist_names_script_exception": False,
        "script_exceptions": [],
        "translation_locales": ["en"],
        "translate_from_sortname": False,
    }
    setting.update(changes)
    return setting


def _names(plugin, node, **changes):
    translation = plugin.translation.translation_from(
        {"translate_artists": True, "translate_works": True}, _global(**changes)
    )
    entry = {
        "id": node["id"],
        "name": node["name"],
        "credit": "as credited",
        "sort": node["sort-name"],
        "artist": node,
    }
    (translated,) = plugin.translation.translate_names([entry], translation)
    assert translated["credit"] == "as credited"
    return translated["name"], translated["sort"]


BOTH = {"translate_artists": True, "translate_works": True}


def test_translation_follows_the_options(plugin):
    translation_from = plugin.translation.translation_from

    def parts(setting, **changes):
        found = translation_from(setting, _global(**changes))
        return None if found is None else (found.artists, found.titles)

    assert parts(BOTH) == (True, True)
    # each plugin option needs the Picard option it names
    assert parts(BOTH, translate_artist_names=False) == (False, True)
    assert parts(BOTH, translate_track_titles=False) == (True, False)
    assert parts(dict(BOTH, translate_works=False)) == (True, False)
    assert parts(dict(BOTH, translate_artists=False)) == (False, True)
    assert (
        parts(BOTH, translate_artist_names=False, translate_track_titles=False) is None
    )
    assert parts({"translate_artists": False, "translate_works": False}) is None
    assert translation_from(BOTH, None) is None
    # script exceptions only count while their checkbox is on
    found = translation_from(BOTH, _global(script_exceptions=[("CYRILLIC", 50)]))
    assert found.script_exceptions == ()


def test_alias_in_preferred_locale(plugin):
    assert _names(plugin, TCHAIKOVSKY) == (
        "Pyotr Ilyich Tchaikovsky",
        "Tchaikovsky, Pyotr Ilyich",
    )
    assert _names(plugin, TCHAIKOVSKY, translation_locales=["de", "en"]) == (
        "Peter Iljitsch Tschaikowski",
        "Tschaikowski, Peter Iljitsch",
    )
    # without an alias for the full locale, one for its language
    assert _names(plugin, TCHAIKOVSKY, translation_locales=["en_US"])[0] == (
        "Pyotr Ilyich Tchaikovsky"
    )
    # only primary aliases count
    assert _names(plugin, TCHAIKOVSKY, translation_locales=["fr"]) == (
        "Пётр Ильич Чайковский",
        "Tchaikovsky, Pyotr Ilyich",
    )


def test_sort_name_fallback(plugin):
    assert _names(plugin, BALTSA) == ("Aγνή Mπάλτσα", "Baltsa, Agnes")
    assert _names(plugin, BALTSA, translate_from_sortname=True) == (
        "Agnes Baltsa",
        "Baltsa, Agnes",
    )
    # Latin names stay as they are
    assert _names(plugin, KARAJAN, translate_from_sortname=True) == (
        "Herbert von Karajan",
        "Karajan, Herbert von",
    )


def test_script_exceptions(plugin):
    exception = {
        "translate_artist_names_script_exception": True,
        "script_exceptions": [("CYRILLIC", 50)],
    }
    assert _names(plugin, TCHAIKOVSKY, **exception)[0] == "Пётр Ильич Чайковский"
    assert _names(plugin, BALTSA, translate_from_sortname=True, **exception) == (
        "Agnes Baltsa",
        "Baltsa, Agnes",
    )


def test_places_are_not_translated(plugin):
    recording = {
        "relations": [
            {
                "target-type": "place",
                "type": "recorded at",
                "place": {"id": "p", "name": "Большой зал", "sort-name": "Hall, Big"},
            }
        ]
    }
    entries = plugin.mbdata.rel_entries(recording, "place", "recorded at")
    translation = plugin.translation.translation_from(
        {"translate_artists": True, "translate_works": True},
        _global(translate_from_sortname=True),
    )
    assert plugin.translation.translate_names(entries, translation) == entries


@pytest.mark.parametrize("node", [TCHAIKOVSKY, BALTSA, KARAJAN])
@pytest.mark.parametrize(
    "changes",
    [
        {},
        {"translation_locales": ["de", "en"]},
        {"translation_locales": ["en_GB"]},
        {"translation_locales": ["en_US"]},
        {"translation_locales": ["fr"], "translate_from_sortname": True},
        {"translate_from_sortname": True},
        {
            "translate_artist_names_script_exception": True,
            "script_exceptions": [("CYRILLIC", 50)],
            "translate_from_sortname": True,
        },
    ],
)
def test_same_as_picard(plugin, node, changes):
    """Checked against the Picard pinned in the dev shell.  Its translation
    is private; a Picard that changed its signature is not compared."""
    translate = getattr(mbjson, "_translate_artist_node", None)
    if translate is None or "config" not in inspect.signature(translate).parameters:
        pytest.skip("Picard's artist translation changed its signature")
    picard = translate(node, config=SimpleNamespace(setting=_global(**changes)))
    assert _names(plugin, node, **changes) == (picard.name, picard.sort_name)


def test_preview_translates(plugin, api):
    composer = {
        "target-type": "artist",
        "type": "composer",
        "artist": {
            "id": "c",
            "name": "Дмитрий Шостакович",
            "sort-name": "Shostakovich, Dmitri",
        },
    }
    recording = {
        "id": "r1",
        "title": "Allegro",
        "relations": [
            {
                "target-type": "work",
                "type": "performance",
                "work": {"id": "w1", "title": "Allegro", "relations": [composer]},
            }
        ],
    }
    release = {
        "artist-credit": [{"name": "Чайковский", "artist": TCHAIKOVSKY}],
        "media": [{"tracks": [{"id": "t1", "recording": recording}]}],
    }
    track = release["media"][0]["tracks"][0]
    setting = api.plugin_config
    translation = plugin.translation.translation_from(
        setting, _global(translate_from_sortname=True)
    )
    sections, _pending = plugin.preview.preview_sections(
        setting, release, track, lambda work_id: (True, None), translation=translation
    )
    assert sections["artists"] == {
        "canonical": ["Pyotr Ilyich Tchaikovsky"],
        "credited": ["Чайковский"],
        "sort": ["Tchaikovsky, Pyotr Ilyich"],
    }
    assert sections["composer"]["canonical"] == ["Dmitri Shostakovich"]

    setting["translate_artists"] = False
    sections, _pending = plugin.preview.preview_sections(
        setting,
        release,
        track,
        lambda work_id: (True, None),
        translation=plugin.translation.translation_from(setting, _global()),
    )
    assert sections["composer"]["canonical"] == ["Дмитрий Шостакович"]


def _work_alias(name, locale="en", primary=True):
    return {"name": name, "sort-name": name, "locale": locale, "primary": primary}


SNOWSTORM = {
    "id": "metel",
    "title": "Метель",
    "aliases": [_work_alias("Snow Storm"), _work_alias("The Blizzard", primary=False)],
    "relations": [],
}


def _movement(title, aliases=()):
    parent = {"id": SNOWSTORM["id"], "title": SNOWSTORM["title"]}
    return {
        "id": "troika",
        "title": title,
        "aliases": list(aliases),
        "relations": [
            {
                "target-type": "work",
                "type": "parts",
                "direction": "backward",
                "work": parent,
            }
        ],
    }


def _titles(plugin, **changes):
    return plugin.translation.translation_from(BOTH, _global(**changes))


def test_translate_title(plugin):
    translate_title = plugin.translation.translate_title
    recording = {"title": "Метель: Тройка", "aliases": [_work_alias("Troika")]}
    assert translate_title(recording, _titles(plugin)) == "Troika"
    assert (
        translate_title(recording, _titles(plugin, translate_track_titles=False))
        is None
    )
    assert (
        translate_title(recording, _titles(plugin, translation_locales=["de"])) is None
    )
    exception = _titles(
        plugin,
        translate_artist_names_script_exception=True,
        script_exceptions=[("CYRILLIC", 50)],
    )
    assert translate_title(recording, exception) is None
    assert translate_title({"title": "Метель"}, _titles(plugin)) is None


def test_levels_translated_one_by_one(plugin):
    levels_from_docs = plugin.mbdata.levels_from_docs
    translation = _titles(plugin)

    def translate(doc):
        return plugin.translation.translate_title(doc, translation)

    movement = _movement("Метель: 1. Тройка", [_work_alias("Snow Storm: 1. Troika")])
    assert levels_from_docs([movement, SNOWSTORM]) == ["1. Тройка", "Метель"]
    assert levels_from_docs([movement, SNOWSTORM], translate) == [
        "1. Troika",
        "Snow Storm",
    ]
    # no alias: the original, still stripped of the original parent title
    bare = _movement("Метель: 1. Тройка")
    assert levels_from_docs([bare, SNOWSTORM], translate) == ["1. Тройка", "Snow Storm"]
    # an alias naming the parent differently keeps it
    other = _movement("Метель: 1. Тройка", [_work_alias("The Blizzard: I. Troika")])
    assert levels_from_docs([other, SNOWSTORM], translate) == [
        "The Blizzard: I. Troika",
        "Snow Storm",
    ]


def _work_release(movement_in_release):
    recording = {
        "id": "r1",
        "title": "Метель: 1. Тройка",
        "aliases": [_work_alias("The Snowstorm: I. Troika")],
        "relations": [
            {
                "target-type": "work",
                "type": "performance",
                "work": movement_in_release,
            }
        ],
    }
    return {
        "artist-credit": [],
        "media": [
            {"tracks": [{"id": "t1", "title": "Тройка", "recording": recording}]}
        ],
    }


def test_preview_translates_works(plugin, api):
    # the release has the movement without aliases, as MusicBrainz sends it
    in_release = _movement("Метель: 1. Тройка")
    looked_up = _movement("Метель: 1. Тройка", [_work_alias("Snow Storm: 1. Troika")])
    release = _work_release(in_release)
    track = release["media"][0]["tracks"][0]
    works = {"metel": SNOWSTORM}

    def get_work(work_id):
        return (work_id in works, works.get(work_id))

    setting = api.plugin_config
    translation = plugin.translation.translation_from(setting, _global())
    preview = plugin.preview.preview_sections

    # the movement's own lookup is asked for before the hierarchy is shown
    sections, pending = preview(
        setting, release, track, get_work, translation=translation
    )
    assert pending == ["troika"]
    assert sections["work"] == "pending"

    works["troika"] = looked_up
    sections, pending = preview(
        setting, release, track, get_work, translation=translation
    )
    assert pending == []
    assert sections["work"]["levels"] == ["1. Troika", "Snow Storm"]
    assert sections["work"]["work"] == "Snow Storm:: 1. Troika"
    assert sections["title"] == {
        "canonical": "The Snowstorm: I. Troika",
        "credited": "Тройка",
    }

    # without the plugin option no lookup is needed and nothing changes
    setting["translate_works"] = False
    del works["troika"]
    translation = plugin.translation.translation_from(setting, _global())
    sections, pending = preview(
        setting, release, track, get_work, translation=translation
    )
    assert pending == []
    assert sections["work"]["levels"] == ["1. Тройка", "Метель"]
    assert sections["title"]["canonical"] == "Метель: 1. Тройка"
