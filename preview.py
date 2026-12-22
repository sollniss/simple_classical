"""What the options page preview shows for a release, computed the way the
processors do it."""

import re
from typing import Any

from .classical import (
    _classical_rules,
    _classical_signals,
    _genre_keywords,
    _match_classical_rule,
    _track_signals,
)
from .mbdata import (
    _best_span,
    _collect_movement_groups,
    _collect_release_roles,
    _credit_artist_ids,
    _credit_entries,
    _date_value,
    _location_entries,
    _next_parent_id,
    _parent_rel,
    _performance_span,
    _pick_performance,
    _recording_date_span,
    _rel_entries,
    _track_roles,
)
from .people import _adjust_credit, _people_values
from .processors import _work_values

# Same relationship data Picard requests for an album, plus the place/area
# rels the plugin otherwise browses separately and the genres/tags for the
# classical detection preview.
_PREVIEW_INC = (
    "artist-credits+recordings+artist-rels+work-rels"
    "+recording-level-rels+work-level-rels+place-rels+area-rels"
    "+release-groups+genres+tags"
)

_MBID_RE = re.compile(
    r"[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}", re.IGNORECASE
)


def _preview_sections(
    setting, release, track, get_work, use_genres=True, unavailable=()
):
    """Values every section would produce for one track, computed with the
    given (possibly unsaved) option values.

    get_work(work_id) -> (known, doc): known is False while the work is not
    fetched yet.  Returns (sections, pending) where pending lists work ids
    still needed to finish the hierarchy.

    sections: people keys map to {"canonical", "credited", "sort"} (None
    for no data), "work" maps to the _work_values dict (or "pending"/None)
    and "recordingdate" to the date string.
    """
    recording = track.get("recording") or {}
    performance = _pick_performance(recording)
    work = performance["work"] if performance else None
    credits = release.get("artist-credit") or []
    release_roles = _collect_release_roles(release)
    roles = _track_roles(release_roles, recording, work)

    signals = _classical_signals(
        release, release_roles, _genre_keywords(setting), with_genres=use_genres
    )
    if setting["classical_scope"] == "track":
        # the preview shows one track, so under per-track scope it has to
        # show that track's own signals rather than the release's
        signals = _track_signals(
            track, _credit_artist_ids(release), signals["genre"], False
        )
    # a rule naming a signal Picard is not fetching cannot be judged; with
    # none left to judge, a real run makes no verdict at all
    rules = _classical_rules(setting)
    usable = [rule for rule in rules if not (set(unavailable) & set(rule))]
    judged = not (rules and not usable)
    sections: dict[str, Any] = {
        "classical": {
            "signals": signals,
            "rule": _match_classical_rule(usable, signals) if judged else None,
            "judged": judged,
        },
        "title": {
            "canonical": recording.get("title") or "",
            "credited": track.get("title") or recording.get("title") or "",
        },
    }

    def people(key, entries):
        if not entries:
            sections[key] = None
            return
        canonical, credited, sort_names = _people_values(setting, key, entries)
        sections[key] = {
            "canonical": canonical,
            "credited": credited,
            "sort": sort_names,
        }

    people("artist", _adjust_credit(setting, "artist", credits, roles))
    people(
        "albumartist", _adjust_credit(setting, "albumartist", credits, release_roles)
    )
    people("artists", _credit_entries(credits, list(range(len(credits)))))
    people("composer", _rel_entries(work, "artist", "composer") if work else [])
    people("conductor", _rel_entries(recording, "artist", "conductor"))
    people("orchestra", _rel_entries(recording, "artist", "performing orchestra"))
    people("location", _location_entries(recording, setting["location_area_fallback"]))

    pending = []
    sections["work"] = None
    begin, end = _best_span(
        _performance_span(performance), _recording_date_span(recording)
    )
    sections["recordingdate"] = _date_value(setting, begin, end)
    if performance and work:
        parent = _parent_rel(work)
        chain, missing = [], None
        work_id = parent["work"]["id"] if parent else work["id"]
        while work_id:
            known, doc = get_work(work_id)
            if not known:
                missing = work_id
                break
            if doc is None:
                break
            chain.append(doc)
            work_id = _next_parent_id(doc, chain)
        if missing:
            pending.append(missing)
            sections["work"] = "pending"
        else:
            numbering = _collect_movement_groups(release).get(track.get("id"))
            sections["work"] = _work_values(
                setting, work, performance, parent, numbering, chain
            )
    return sections, pending
