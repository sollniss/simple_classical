"""What the options page preview shows for a release, computed the way the
processors do it."""

import re
from typing import Any

from .classical import (
    classical_rules,
    classical_signals,
    genre_keywords,
    match_classical_rule,
    track_signals,
)
from .mbdata import (
    best_span,
    collect_movement_groups,
    collect_release_roles,
    credit_artist_ids,
    credit_entries,
    date_value,
    ensemble_entries,
    location_entries,
    next_parent_id,
    parent_rel,
    performance_span,
    pick_performance,
    recording_locations,
    rel_entries,
    track_roles,
)
from .people import adjust_credit, people_values
from .processors import work_values
from .translation import translate_title

# Same relationship data Picard requests for an album, plus the place/area
# rels the plugin otherwise browses separately and the genres/tags for the
# classical detection preview.  Aliases, as Picard requests them, for
# translating the artist credit.
PREVIEW_INC = (
    "aliases+artist-credits+recordings+artist-rels+work-rels"
    "+recording-level-rels+work-level-rels+place-rels+area-rels"
    "+release-groups+genres+tags"
)

MBID_RE = re.compile(
    r"[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}", re.IGNORECASE
)


def preview_sections(
    setting,
    release,
    track,
    get_work,
    use_genres=True,
    unavailable=(),
    locations=None,
    translation=None,
):
    """Values every section would produce for one track, computed with the
    given (possibly unsaved) option values.

    get_work(work_id) -> (known, doc): known is False while the work is not
    fetched yet.  locations is the recording_locations data of the release;
    None reads it off the track's own relationships.  translation is the
    artist name translation (see translation_from).  Returns (sections,
    pending) where pending lists work ids still needed to finish the
    hierarchy.

    sections: people keys map to {"canonical", "credited", "sort"} (None
    for no data), "work" maps to the _work_values dict (or "pending"/None)
    and "recordingdate" to the date string.
    """
    recording = track.get("recording") or {}
    performance = pick_performance(recording)
    work = performance["work"] if performance else None
    credits = release.get("artist-credit") or []
    release_roles = collect_release_roles(release)
    roles = track_roles(release_roles, recording, work)

    signals = classical_signals(
        release, release_roles, genre_keywords(setting), with_genres=use_genres
    )
    if setting["classical_scope"] == "track":
        # the preview shows one track, so under per-track scope it has to
        # show that track's own signals rather than the release's
        signals = track_signals(
            track, credit_artist_ids(release), signals["genre"], False
        )
    # a rule naming a signal Picard is not fetching cannot be judged; with
    # none left to judge, a real run makes no verdict at all
    rules = classical_rules(setting)
    usable = [rule for rule in rules if not (set(unavailable) & set(rule))]
    judged = not (rules and not usable)
    sections: dict[str, Any] = {
        "classical": {
            "signals": signals,
            "rule": match_classical_rule(usable, signals) if judged else None,
            "judged": judged,
        },
        "title": {
            "canonical": translate_title(recording, translation)
            or recording.get("title")
            or "",
            "credited": track.get("title") or recording.get("title") or "",
        },
    }

    def people(key, entries):
        if not entries:
            sections[key] = None
            return
        canonical, credited, sort_names = people_values(
            setting, key, entries, translation
        )
        sections[key] = {
            "canonical": canonical,
            "credited": credited,
            "sort": sort_names,
        }

    people("artist", adjust_credit(setting, "artist", credits, roles))
    people("albumartist", adjust_credit(setting, "albumartist", credits, release_roles))
    people("artists", credit_entries(credits, list(range(len(credits)))))
    people("composer", rel_entries(work, "artist", "composer") if work else [])
    people("conductor", rel_entries(recording, "artist", "conductor"))
    people("orchestra", rel_entries(recording, "artist", "performing orchestra"))
    people("ensemble", ensemble_entries(recording))
    if locations is None:
        locations = recording_locations([recording]) if recording.get("id") else {}
    found = locations.get(recording.get("id"))
    people("location", location_entries(found, setting["location_area_fallback"]))

    pending = []
    sections["work"] = None
    begin, end = best_span(
        performance_span(performance), (found or {}).get("dates") or (None, None)
    )
    sections["recordingdate"] = date_value(setting, begin, end)
    if performance and work:
        parent = parent_rel(work)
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
            work_id = next_parent_id(doc, chain)
        # a movement's own aliases, as process_track looks them up
        performed = None
        if (
            not missing
            and parent
            and setting["work_enabled"]
            and translation is not None
            and translation.titles
        ):
            known, performed = get_work(work["id"])
            if not known:
                missing = work["id"]
        if missing:
            pending.append(missing)
            sections["work"] = "pending"
        else:
            numbering = collect_movement_groups(release).get(track.get("id"))
            sections["work"] = work_values(
                setting,
                work,
                performance,
                parent,
                numbering,
                chain,
                translation=translation,
                performed=performed,
            )
    return sections, pending
