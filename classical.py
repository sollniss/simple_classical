"""Classical-or-not detection: the signals of a release or track, the
user's rules, and the verdict an album's tracks wait for."""

import json

from .fetching import _album_cache, _release_roles
from .mbdata import (
    _credit_artist_ids,
    _iter_release_works,
    _parent_rel,
    _pick_performance,
    _rel_entries,
)
from .settings import _CLASSICAL_SIGNALS, _DEFAULT_CLASSICAL_RULES
from .taglists import _parse_taglist

# Signals read from relationships, which Picard only fetches with 'Use track
# and release relationships' enabled.  Without it they are not false, they
# are unknown, and a rule naming one cannot be judged at all.
_RELATIONSHIP_SIGNALS = frozenset(
    {"composer", "conductor_orchestra", "composer_in_credit", "multi_movement"}
)


def _genre_keywords(setting):
    return {
        part.strip().lower()
        for part in (setting["classical_genres"] or "").split(";")
        if part.strip()
    }


def _genre_names(release):
    """Lowercased genre and folksonomy tag names of the release and its
    release group.  Picard only requests them when 'Use genres from
    MusicBrainz' is enabled; without it the sets are simply empty."""
    names = set()
    for node in (release, release.get("release-group") or {}):
        for key in ("genres", "tags", "user-genres", "user-tags"):
            for item in node.get(key) or []:
                name = (item.get("name") or "").strip().lower()
                if name:
                    names.add(name)
    return names


def _carries_tag(metadata, tags, wanted):
    """True if metadata holds one of the tags, at the wanted value if given
    (an empty value matches any non-empty one)."""
    for tag in tags:
        for item in metadata.getall(tag):
            item = (item or "").strip()
            if item and (not wanted or item.lower() == wanted):
                return True
    return False


# The ids Picard writes for the track and the recording; a file that has
# been tagged before names the track it belongs to through them.
_FILE_ID_TAGS = ("musicbrainz_trackid", "musicbrainz_recordingid")


def _tagged_files(album, taglist, value):
    """Which files heading into this album already carry the marker tag.

    Returns (ids, unplaceable): the MusicBrainz track and recording ids
    those files name in their own tags, and whether any of them named none
    at all.  Picard matches files to tracks only after every metadata
    processor has run, so its own matching cannot be used here; going by
    the ids the files already carry places them without it.  A marker file
    without ids cannot be placed and counts for the whole release instead.

    orig_metadata is what the file holds on disk, not what this session has
    already written to it.
    """
    tags = _parse_taglist(taglist)
    iterfiles = getattr(album, "iterfiles", None)
    if not tags or iterfiles is None:
        return set(), False
    wanted = (value or "").strip().lower()
    ids, unplaceable = set(), False
    for file in iterfiles():
        metadata = getattr(file, "orig_metadata", None)
        if metadata is None or not _carries_tag(metadata, tags, wanted):
            continue
        found = {
            item.strip()
            for tag in _FILE_ID_TAGS
            for item in metadata.getall(tag)
            if (item or "").strip()
        }
        if found:
            ids |= found
        else:
            unplaceable = True
    return ids, unplaceable


def _unavailable_signals(global_setting):
    """Signals whose source data Picard was not asked to fetch.

    Both switches live in Picard's own Options > Metadata, and without them
    the data never reaches the plugin, so the signals that read it say
    nothing about the release either way.
    """
    unavailable = set()
    if not global_setting["track_ars"]:
        unavailable |= _RELATIONSHIP_SIGNALS
    if not global_setting["use_genres"]:
        unavailable.add("genre")
    return frozenset(unavailable)


def _track_signals(track, credit_ids, genre, tagged):
    """The signals judged from one track's own recording and work.

    'genre' is release-level (MusicBrainz has no per-track genres) and so is
    passed down unchanged; 'tagged' is decided per track by the caller.
    """
    recording = track.get("recording") or {}
    performance = _pick_performance(recording)
    work = performance["work"] if performance else None
    composer_ids = (
        {entry["id"] for entry in _rel_entries(work, "artist", "composer")}
        if work
        else set()
    )
    return {
        "composer": bool(composer_ids),
        "conductor_orchestra": bool(
            _rel_entries(recording, "artist", "conductor")
            or _rel_entries(recording, "artist", "performing orchestra")
        ),
        "composer_in_credit": bool(credit_ids & composer_ids),
        "genre": genre,
        "multi_movement": bool(work and _parent_rel(work)),
        "tagged": tagged,
    }


def _release_track_signals(release, genre, tagged_ids, unplaceable):
    """{track id: signals}, each track judged on its own."""
    credit_ids = _credit_artist_ids(release)
    result = {}
    for medium in release.get("media") or []:
        for track in medium.get("tracks") or []:
            recording = track.get("recording") or {}
            own = {track.get("id"), recording.get("id")} - {None}
            result[track.get("id")] = _track_signals(
                track, credit_ids, genre, bool(own & tagged_ids) or unplaceable
            )
    return result


def _classical_signals(release, roles, keywords, with_genres=True, tagged=False):
    """The per-release detection signals, all computed from the release
    document (no extra requests).

    'tagged' is the exception: it comes from the files being matched rather
    than from MusicBrainz, so it is passed in - the options preview has no
    files to look at and leaves it False.
    """
    credit_ids = _credit_artist_ids(release)
    return {
        "composer": bool(roles["composer"]["ids"]),
        "conductor_orchestra": bool(
            roles["conductor"]["ids"] or roles["orchestra"]["ids"]
        ),
        "composer_in_credit": bool(credit_ids & roles["composer"]["ids"]),
        "genre": bool(keywords & _genre_names(release)) if with_genres else False,
        "multi_movement": any(
            _parent_rel(work) for work in _iter_release_works(release)
        ),
        "tagged": tagged,
    }


def _classical_rules(setting, logger=None):
    """The rule rows as a list of {signal: 'require'|'exclude'} dicts;
    rows without any constraint are dropped (they would match anything)."""
    try:
        rows = json.loads(setting["classical_rules"] or "[]")
    except ValueError:
        rows = None
    if not isinstance(rows, list):
        if logger is not None:
            logger.warning("invalid classical detection rules; using the defaults")
        rows = json.loads(_DEFAULT_CLASSICAL_RULES)
    rules = []
    for row in rows:
        if not isinstance(row, dict):
            continue
        rule = {
            signal: mode
            for signal, mode in row.items()
            if signal in _CLASSICAL_SIGNALS and mode in ("require", "exclude")
        }
        if rule:
            rules.append(rule)
    return rules


def _match_classical_rule(rules, signals):
    """Index of the first matching rule, or None."""
    for index, rule in enumerate(rules):
        if all(
            signals.get(signal, False) == (mode == "require")
            for signal, mode in rule.items()
        ):
            return index
    return None


# All tag writing is deferred: each track (and the album itself) registers a
# finisher once its asynchronous data (work chains, locations) has arrived.
# When the last track is ready the classical verdict is decided once per
# release and every finisher runs with it.  The async fetches hold blocking
# album tasks, so all writes still land before the album finishes loading.


def _start_album(setting, album, release_node, unavailable=()):
    """Reset the per-load coordinator (track count, signals, finishers).

    A disabled section detects nothing at all: the signals are left unread,
    which leaves no verdict to gate with, to export or to persist.  Reading
    them here rather than at decide time also keeps one album load
    consistent if the option is toggled while it runs.

    Per-track scope judges every track of the release on its own, computed
    here because the release document holds them all; the release-wide
    signals stay alongside for the album's own decisions.
    """
    expected = 0
    for medium in release_node.get("media") or []:
        expected += len(medium.get("tracks") or [])
        expected += len(medium.get("data-tracks") or [])
        if medium.get("pregap"):
            expected += 1
    signals = track_signals = None
    if setting["classical_enabled"]:
        tagged_ids, unplaceable = _tagged_files(
            album,
            setting["classical_detect_tag"],
            setting["classical_detect_value"],
        )
        signals = _classical_signals(
            release_node,
            _release_roles(album, release_node),
            _genre_keywords(setting),
            tagged=bool(tagged_ids) or unplaceable,
        )
        if setting["classical_scope"] == "track":
            track_signals = _release_track_signals(
                release_node, signals["genre"], tagged_ids, unplaceable
            )
    coord = {
        "expected": expected,
        "done": 0,
        "signals": signals,
        "track_signals": track_signals,
        "unavailable": frozenset(unavailable),
        "finishers": [],
        "decided": None,
        "track_decided": None,
    }
    _album_cache(album)["coord"] = coord
    return coord


def _decide_album(setting, coord, logger=None):
    """Decide the verdicts once, then release every finisher.

    A verdict of None means nothing was judged, so nothing is gated and
    neither the script variables nor the marker tag are written.  That
    covers a disabled section and, just as importantly, a ruleset that
    cannot be evaluated because Picard never fetched the data it names:
    calling such a release 'not classical' would gate all tagging away on
    evidence the plugin never had.
    """
    rules = _classical_rules(setting, logger) if coord["signals"] is not None else []
    usable = [rule for rule in rules if not (coord["unavailable"] & set(rule))]
    if coord["signals"] is None or (rules and not usable):
        if rules and not usable and logger is not None:
            logger.warning(
                "classical detection: every rule needs a signal Picard did "
                "not fetch (%s); no verdict is made and every release is "
                "tagged",
                ", ".join(sorted(coord["unavailable"])),
            )
        coord["decided"] = (True, None)
    else:
        coord["decided"] = _decision(usable, coord["signals"])
        if coord["track_signals"] is not None:
            coord["track_decided"] = {
                track_id: _decision(usable, signals)
                for track_id, signals in coord["track_signals"].items()
            }
    for finisher, track_id in coord["finishers"]:
        finisher(*_decision_for(coord, track_id))
    coord["finishers"] = []


def _decision(rules, signals):
    """(write, verdict) for one set of signals; the gate follows the verdict."""
    verdict = _match_classical_rule(rules, signals) is not None
    return (verdict, verdict)


def _decision_for(coord, track_id):
    """The decision that applies to one track, or the release's own."""
    per_track = coord["track_decided"]
    if per_track is not None and track_id in per_track:
        return per_track[track_id]
    return coord["decided"]


def _signals_for(coord, track_id):
    """The signals behind that decision, for the script variables."""
    per_track = coord["track_signals"]
    if per_track is not None and track_id in per_track:
        return per_track[track_id]
    return coord["signals"]


def _when_decided(
    setting, coord, finisher, track_done=False, logger=None, track_id=None
):
    """Run finisher(write, verdict) once the verdict that applies is known.

    track_id picks the track's own verdict under per-track scope; the
    release's is used for the album itself and whenever there is none.
    Without a coordinator (no release node) tags are written
    unconditionally and no verdict is available."""
    if coord is None:
        finisher(True, None)
        return
    if track_done:
        coord["done"] += 1
    if coord["decided"] is not None:
        finisher(*_decision_for(coord, track_id))
        return
    coord["finishers"].append((finisher, track_id))
    if coord["done"] >= coord["expected"]:
        _decide_album(setting, coord, logger)


def _write_verdict_vars(metadata, signals, verdict):
    metadata["~sc_classical"] = "1" if verdict else "0"
    for name, value in signals.items():
        metadata["~sc_sig_" + name] = "1" if value else "0"


def _write_classical_tag(setting, metadata, verdict):
    """Keep the marker tag in step with the verdict, so a later run can read
    it back as the 'tagged' signal.

    Written whatever the verdict decided about the other tags: a release
    ruled out is exactly when the negative marker is worth having.  No value
    configured for the verdict at hand means the tag should not be on the
    file, and that has to be an explicit delete - unless 'Clear existing
    tags' is on, Picard merges the tags it writes into the ones the file
    already has, so a marker nobody writes any more would survive on disk
    and keep confirming itself.
    """
    targets = _parse_taglist(setting["tag_classical"])
    if not targets:
        return
    value = (
        setting["classical_value"] if verdict else setting["classical_negative_value"]
    )
    for tag in targets:
        if value:
            metadata[tag] = value
        else:
            del metadata[tag]
