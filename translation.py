"""Artist names and titles translated the way Picard translates its own
tags, following the options under Options → Metadata.

Picard's translation (mbjson._translate_artist_node, the recording title in
track_to_metadata) is private, and its signature already differs between
releases, so the steps are repeated here on top of the option names and the
two helpers that have stayed put.  Only artist credits carry aliases in the
release data; relationship artists (composers, conductors, ...) have their
sort name to go by, for Picard as much as for this plugin.

Picard does not translate work titles at all.  Works are translated here
under its 'Translate track titles', from their aliases the same way as a
recording title; the aliases come from the plugin's own work lookups.
"""

from typing import NamedTuple

# Not part of picard.plugin3.api.  Should either move, names are left as they
# are (translate_from_sortname) or translated regardless of script
# (detect_script_weighted) rather than the plugin failing to load.
try:
    from picard.util import translate_from_sortname
except ImportError:  # pragma: no cover - depends on the Picard version
    translate_from_sortname = None
try:
    from picard.util.script_detector_weighted import detect_script_weighted
except ImportError:  # pragma: no cover - depends on the Picard version
    detect_script_weighted = None

# MusicBrainz alias types (picard.const ALIAS_TYPE_*_ID)
_ALIAS_TYPE_ARTIST_NAME = "894afba6-2816-3c24-8072-eadb66bd04bc"
_ALIAS_TYPE_LEGAL_NAME = "d4dcd0c0-b341-3612-a332-c0ce797b25cf"
_ALIAS_TYPE_RECORDING_NAME = "5d564c8f-97de-3572-94bb-7f40ad661499"


class Translation(NamedTuple):
    artists: bool
    titles: bool
    locales: tuple
    from_sortname: bool
    script_exceptions: tuple  # (script id, threshold percent); empty: none


# plugin option -> the Picard option it needs to do anything
REQUIRED_PICARD_OPTIONS = {
    "translate_artists": "translate_artist_names",
    "translate_works": "translate_track_titles",
}


# Picard's options the translation reads, with Picard's defaults
PICARD_OPTIONS = {
    "translate_artist_names": False,
    "translate_track_titles": False,
    "translate_from_sortname": False,
    "translate_artist_names_script_exception": False,
    "script_exceptions": [],
    "translation_locales": ["en"],
}


def picard_value(global_setting, name):
    """One of PICARD_OPTIONS, or its default where Picard has none."""
    try:
        value = global_setting[name]
    except (KeyError, TypeError):
        value = None
    return PICARD_OPTIONS[name] if value is None else value


def translation_from(setting, global_setting):
    """The translation to apply, or None where nothing is translated.  Artist
    names need both the plugin's option and Picard's 'Translate artist
    names', titles the plugin's option and Picard's 'Translate track
    titles'."""
    if global_setting is None:
        return None
    artists, titles = (
        bool(setting[option] and picard_value(global_setting, required))
        for option, required in REQUIRED_PICARD_OPTIONS.items()
    )
    if not artists and not titles:
        return None
    exceptions = ()
    if picard_value(global_setting, "translate_artist_names_script_exception"):
        exceptions = tuple(
            (script, weight)
            for script, weight in picard_value(global_setting, "script_exceptions")
        )
    return Translation(
        artists=artists,
        titles=titles,
        locales=tuple(picard_value(global_setting, "translation_locales")),
        from_sortname=bool(picard_value(global_setting, "translate_from_sortname")),
        script_exceptions=exceptions,
    )


def _skip_for_script(name, exceptions):
    """Picard leaves a name untranslated when its script is one of the
    selected exceptions, at or above the selected share of its letters."""
    if not name or not exceptions or detect_script_weighted is None:
        return False
    detected = detect_script_weighted(name)
    return any(
        script in detected and detected[script] >= weight / 100
        for script, weight in exceptions
    )


def _alias_locales(aliases):
    """locale -> (score, (name, sort name)) for the primary aliases, both
    under their full locale (en_GB) and their language (en), scored the way
    Picard does: a full match beats a language match, an artist name alias
    beats a legal name."""
    locales = {}
    for alias in aliases or []:
        full = alias.get("locale")
        if not alias.get("primary") or not full:
            continue
        type_id = alias.get("type-id")
        if type_id in {_ALIAS_TYPE_ARTIST_NAME, _ALIAS_TYPE_RECORDING_NAME}:
            type_score = 0.8
        elif type_id == _ALIAS_TYPE_LEGAL_NAME:
            type_score = 0.5
        else:
            type_score = 0.0
        root_score = 0.4 if "_" in full else 0.8
        value = (alias.get("name") or "", alias.get("sort-name") or "")
        for locale, score in (
            (full, (0.8 + type_score) / 2),
            (full.split("_")[0], (root_score + type_score) / 2),
        ):
            if locale not in locales or score > locales[locale][0]:
                locales[locale] = (score, value)
    return locales


def _localized_alias(aliases, preferred):
    """(name, sort name) of the alias for the first preferred locale, then for
    the language of the first preferred full locale; None without one."""
    locales = _alias_locales(aliases)
    roots = [locale.split("_")[0] for locale in preferred if "_" in locale]
    for locale in list(preferred) + roots:
        if locale in locales:
            return locales[locale][1]
    return None


def translate_names(entries, translation):
    """The entries with the canonical and sort names of their artists
    translated.  Other entries (places, areas) and credited names stay."""
    if translation is None or not translation.artists:
        return entries
    return [_translate_entry(entry, translation) for entry in entries]


def translate_title(node, translation):
    """The title of a recording or work in the preferred locale, as Picard
    translates a recording title: the name of its localized alias, unless
    the title's script is one of the exceptions.  None where it stays."""
    if translation is None or not translation.titles or not node:
        return None
    if _skip_for_script(node.get("title") or "", translation.script_exceptions):
        return None
    found = _localized_alias(node.get("aliases"), translation.locales)
    return (found[0] or None) if found else None


def _translate_entry(entry, translation):
    node = entry.get("artist")
    if not node:
        return entry
    name = node.get("name") or ""
    if _skip_for_script(name, translation.script_exceptions):
        return entry
    found = _localized_alias(node.get("aliases"), translation.locales)
    if found:
        new_name, new_sort = found
    else:
        new_sort = node.get("sort-name") or ""
        new_name = name
        if translation.from_sortname and translate_from_sortname is not None:
            new_name = translate_from_sortname(name, new_sort)
    if not new_name:
        return entry
    return dict(entry, name=new_name, sort=new_sort or new_name)
