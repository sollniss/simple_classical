"""Reading MusicBrainz JSON: works, performances, credits, roles and
relationship dates.  Plain data in, plain data out."""

import re

_ARRANGER_REL_TYPES = {
    "arranger",
    "instrument arranger",
    "vocal arranger",
    "orchestrator",
}


def _work_rels(entity, reltype=None, direction=None, target="work"):
    for rel in entity.get("relations") or []:
        if rel.get("target-type") != target:
            continue
        if reltype and rel.get("type") != reltype:
            continue
        if direction and rel.get("direction") != direction:
            continue
        yield rel


def _is_arrangement(work):
    """True if the work is itself an arrangement of another work
    (e.g. Liszt's piano transcriptions of Beethoven symphonies)."""
    for _ in _work_rels(work, "arrangement", "backward"):
        return True
    for rel in _work_rels(work, target="artist"):
        if rel.get("type") in _ARRANGER_REL_TYPES:
            return True
    return False


def _pick_rel(rels, score):
    """The highest-scoring relationship, or None if there is no candidate.

    score(rel) returns a number, or None for a relationship to skip.  Ties
    keep the one MusicBrainz listed first, so an unscored field never
    reshuffles what the plugin used to pick.
    """
    best, best_score = None, None
    for rel in rels:
        value = score(rel)
        if value is None:
            continue
        if best_score is None or value > best_score:
            best, best_score = rel, value
    return best


def _performance_score(rel):
    """Recordings are sometimes linked to several works (typically the
    original plus an arrangement of it).  Prefer non-arrangements and
    relationships that carry performance dates."""
    if not rel.get("work"):
        return None
    score = 0
    if _is_arrangement(rel["work"]):
        score -= 10
    if rel.get("begin") or rel.get("end"):
        score += 2
    if "cover" in (rel.get("attributes") or []):
        score -= 1
    return score


def pick_performance(recording):
    """Pick the most plausible performance relationship of a recording."""
    return _pick_rel(_work_rels(recording, "performance"), _performance_score)


# Work types that inherently have parts.  A parent typed this way is more
# likely to be the real hierarchy than an untyped work that merely collects
# pieces together.
_CONTAINER_WORK_TYPES = {
    "Ballet",
    "Cantata",
    "Concerto",
    "Mass",
    "Musical",
    "Opera",
    "Operetta",
    "Oratorio",
    "Partita",
    "Quartet",
    "Sonata",
    "Song-cycle",
    "Suite",
    "Symphony",
    "Zarzuela",
}


def parent_rel(work):
    """Pick the 'part of' parent to climb to when a work has several.

    A work can sit in more than one hierarchy (a movement of a symphony
    that is also part of a compilation work), and MusicBrainz lists those
    parents in no meaningful order.  Prefer the parent whose title really
    prefixes this work's title, then one that numbers this work as one of
    its parts, then one typed as a multi-movement container.

    Only the fields MusicBrainz inlines on the parent stub can be used;
    scoring an arrangement parent down would need its own relationships,
    which would cost one request per candidate before the climb even
    starts.
    """
    title = work.get("title") or ""

    def score(rel):
        parent = rel.get("work") or {}
        if not parent.get("id"):
            return None
        parent_title = parent.get("title") or ""
        value = 0
        if parent_title and strip_parent_title(title, parent_title) != title:
            value += 3
        if rel.get("ordering-key") is not None:
            value += 2
        if parent.get("type") in _CONTAINER_WORK_TYPES:
            value += 1
        return value

    return _pick_rel(_work_rels(work, "parts", "backward"), score)


def composer_rels(work):
    for rel in _work_rels(work, target="artist"):
        if rel.get("type") == "composer":
            yield rel


# One separator between the parent title and the part: punctuation with
# optional whitespace around it (': ', ', ', '. ', ' - ', ' / ', ':') or
# plain whitespace.  The punctuation branch must come first so ' - ' is
# consumed entirely, not just its leading space.
_PARENT_SEP_RE = re.compile(r"^\s*[:,;./\-–—]\s*|^\s+")


def strip_parent_title(title, parent_title):
    """'Symphony no. 9 ...: IV. Finale' -> 'IV. Finale' given the parent.

    Exactly one separator is consumed, so an ellipsis after ': ' survives.
    Without any separator the prefix merely continues a word ('Der
    Wanderer' / 'Der Wanderers Lied') and the title is kept whole.
    """
    if parent_title and title.startswith(parent_title):
        rest = title[len(parent_title) :]
        match = _PARENT_SEP_RE.match(rest)
        if match:
            rest = rest[match.end() :].strip()
            if rest:
                return rest
    return title


def key_attribute(work):
    for attr in work.get("attributes") or []:
        if attr.get("type") == "Key" and attr.get("value"):
            return attr["value"]
    return None


def year_span(rels):
    """'1822-1824' (or '1808') from the begin/end dates of relationships."""
    begins = sorted(r["begin"][:4] for r in rels if r.get("begin"))
    ends = sorted(r["end"][:4] for r in rels if r.get("end"))
    first = begins[0] if begins else (ends[0] if ends else None)
    last = ends[-1] if ends else (begins[-1] if begins else None)
    if not first:
        return None
    return first if first == last else f"{first}-{last}"


def iter_release_works(release):
    for medium in release.get("media") or []:
        for track in medium.get("tracks") or []:
            recording = track.get("recording") or {}
            for rel in _work_rels(recording, "performance"):
                if rel.get("work"):
                    yield rel["work"]


def credit_entries(credits, indexes):
    """Entries for artist-credit members; 'join' is the string used before
    the *next* entry when writing a single joined value (the credit's own
    join phrase where the credits are still adjacent, otherwise '; ')."""
    entries = []
    for position, index in enumerate(indexes):
        credit = credits[index]
        artist = credit["artist"]
        join = None
        if position < len(indexes) - 1:
            adjacent = indexes[position + 1] == index + 1
            join = (credit.get("joinphrase") or "; ") if adjacent else "; "
        entries.append(
            {
                "id": artist["id"],
                "name": artist["name"],
                "credit": credit.get("name") or artist["name"],
                "sort": artist.get("sort-name") or artist["name"],
                "join": join,
                # what translate_names goes by: aliases and sort name
                "artist": artist,
            }
        )
    return entries


def _rel_entry(rel, node, is_artist=True):
    return {
        "id": node["id"],
        "name": node["name"],
        "credit": rel.get("target-credit") or node["name"],
        "sort": node.get("sort-name") or node["name"],
        "join": "; ",
        # places and areas are not translated
        "artist": node if is_artist else None,
    }


def rel_entries(entity, target, reltype):
    """Entries for the targets of relationships of one type, deduplicated.
    Works for artists, places and areas (places have no sort name; the
    plain name is used then)."""
    entries, seen = [], set()
    for rel in _work_rels(entity, reltype, target=target):
        node = rel.get(target)
        if not node or node["id"] in seen:
            continue
        seen.add(node["id"])
        entries.append(_rel_entry(rel, node, target == "artist"))
    return entries


# The performer relationships an ensemble can be credited with.  A choir is
# a 'vocal' performer with the 'choir vocals' attribute, a string quartet an
# 'instrument' performer playing 'string quartet' (its members are credited
# with their own instruments alongside).
_PERFORMER_REL_TYPES = ("instrument", "vocal", "performer")
_ENSEMBLE_ARTIST_TYPES = {"Orchestra", "Choir"}


def _is_ensemble(rel, artist):
    """Choirs, orchestras and groups playing an instrument.  Any other group
    is left out: pop bands are credited as 'performer' or for backing vocals
    as groups too."""
    if artist.get("type") in _ENSEMBLE_ARTIST_TYPES:
        return True
    if "choir vocals" in (rel.get("attributes") or []):
        return True
    return rel.get("type") == "instrument" and artist.get("type") == "Group"


def ensemble_entries(recording):
    """Choirs and chamber ensembles performing the recording, apart from the
    orchestras its 'performing orchestra' relationships already name."""
    seen = {
        entry["id"]
        for entry in rel_entries(recording, "artist", "performing orchestra")
    }
    entries = []
    for rel in _work_rels(recording, target="artist"):
        artist = rel.get("artist")
        if rel.get("type") not in _PERFORMER_REL_TYPES or not artist:
            continue
        if artist["id"] in seen or not _is_ensemble(rel, artist):
            continue
        seen.add(artist["id"])
        entries.append(_rel_entry(rel, artist))
    return entries


def location_entries(found, area_fallback):
    """'recorded at' places of a recording_locations entry, optionally
    falling back to its 'recorded in' areas."""
    entries = (found or {}).get("place") or []
    if not entries and area_fallback:
        entries = (found or {}).get("area") or []
    return entries


ROLES = ("composer", "conductor", "orchestra", "ensemble")


def collect_release_roles(release):
    """Release-wide role data ({role: {"ids", "entries"}}): conductors,
    orchestras and ensembles from all recordings, composers from all
    performed works."""
    entries = {role: [] for role in ROLES}
    seen = {role: set() for role in ROLES}

    def collect(role, found):
        for entry in found:
            if entry["id"] not in seen[role]:
                seen[role].add(entry["id"])
                entries[role].append(entry)

    for medium in release.get("media") or []:
        for track in medium.get("tracks") or []:
            recording = track.get("recording") or {}
            collect("conductor", rel_entries(recording, "artist", "conductor"))
            collect(
                "orchestra", rel_entries(recording, "artist", "performing orchestra")
            )
            collect("ensemble", ensemble_entries(recording))
    for work in iter_release_works(release):
        collect("composer", rel_entries(work, "artist", "composer"))
    return {role: {"ids": seen[role], "entries": entries[role]} for role in ROLES}


def track_roles(release_roles, recording, work):
    """Role data for one track's artist rules: removal matches release-wide
    role members, additions use this track's own performers and the
    performed work's composers."""
    return {
        "composer": {
            "ids": release_roles["composer"]["ids"],
            "entries": (rel_entries(work, "artist", "composer") if work else []),
        },
        "conductor": {
            "ids": release_roles["conductor"]["ids"],
            "entries": rel_entries(recording, "artist", "conductor"),
        },
        "orchestra": {
            "ids": release_roles["orchestra"]["ids"],
            "entries": rel_entries(recording, "artist", "performing orchestra"),
        },
        "ensemble": {
            "ids": release_roles["ensemble"]["ids"],
            "entries": ensemble_entries(recording),
        },
    }


def collect_movement_groups(release):
    """Map track id -> (movementnumber, movementtotal).

    Tracks on the same medium that belong to the same parent work form one
    group; each track is one 'movement'.  This intentionally counts tracks
    rather than using the work's ordering key, so a movement split over two
    tracks (a partial performance) yields two movements.
    """
    groups = {}
    for medium in release.get("media") or []:
        members = {}  # group id -> [track ids in order]
        for track in sorted(
            medium.get("tracks") or [], key=lambda t: t.get("position") or 0
        ):
            rel = pick_performance(track.get("recording") or {})
            if not rel:
                continue
            parent = parent_rel(rel["work"])
            group = parent["work"]["id"] if parent else rel["work"]["id"]
            members.setdefault(group, []).append(track["id"])
        for track_ids in members.values():
            for number, track_id in enumerate(track_ids, 1):
                groups[track_id] = (number, len(track_ids))
    return groups


# The hierarchy is climbed to its top, so the usable levels (%L1%, %L2%, …)
# follow the data.  This is only a backstop against runaway request chains
# from absurdly deep hierarchies; cycles are caught separately.
MAX_DEPTH = 32


def next_parent_id(document, chain):
    """The work to climb to after document, or None at the end of the climb.

    The climb ends at a work without a parent, at a work already in the
    chain ('part of' cycles do occur in the data) or at the depth backstop.
    document is expected to be the last entry of chain."""
    if len(chain) >= MAX_DEPTH:
        return None
    parent = parent_rel(document)
    if not parent:
        return None
    parent_id = parent["work"]["id"]
    if any(doc.get("id") == parent_id for doc in chain):
        return None
    return parent_id


def levels_from_docs(docs, translate=None):
    """Bottom-up relative titles: each level stripped of its parent's title,
    the topmost level keeping its full title.

    translate(doc) -> translated title or None.  Each level is translated on
    its own; a translated title is stripped of its parent's translated title
    or, failing that, of the original one ('Snow Storm: 1. Troika' and
    'Метель: 1. Тройка' both lose their parent 'Snow Storm'/'Метель')."""
    originals = [doc.get("title") or "" for doc in docs]
    shown = [
        (translate(doc) if translate else None) or original
        for doc, original in zip(docs, originals)
    ]
    levels = []
    for position, title in enumerate(shown):
        if position + 1 < len(docs):
            stripped = strip_parent_title(title, shown[position + 1])
            if stripped == title:
                stripped = strip_parent_title(title, originals[position + 1])
            title = stripped
        levels.append(title)
    return levels


def credit_artist_ids(release):
    return {credit["artist"]["id"] for credit in release.get("artist-credit") or []}


def date_value(setting, begin, end):
    mode = setting["recording_date_mode"]
    if mode == "begin":
        return begin or end
    if mode == "range" and begin and end and begin != end:
        return f"{begin} - {end}"
    return end or begin  # "end"


def span_score(begin, end):
    """Precision/completeness of a date span: day-precise endpoints score
    higher than month- or year-only ones, and two endpoints beat one."""
    return len(begin or "") + len(end or "")


# both endpoints day-precise ('YYYY-MM-DD'): no other span can score higher
FULL_SPAN_SCORE = 20


def performance_span(performance):
    if not performance:
        return (None, None)
    return (performance.get("begin"), performance.get("end"))


def best_span(performance_span, place_span):
    """The more precise of the two spans; the performance relationship (the
    canonical recording date) wins ties."""
    if span_score(*place_span) > span_score(*performance_span):
        return place_span
    return performance_span


def recording_date_span(recording):
    """(begin, end) from the recording's 'recorded at'/'recorded in'
    relationship dates.

    Session dates are often entered on the place relationship rather than
    the performance relationship.  Several dated relationships span from
    the earliest begin to the latest end."""
    for target, reltype in (("place", "recorded at"), ("area", "recorded in")):
        rels = [
            rel
            for rel in _work_rels(recording, reltype, target=target)
            if rel.get("begin") or rel.get("end")
        ]
        if rels:
            begins = sorted(rel["begin"] for rel in rels if rel.get("begin"))
            ends = sorted(rel["end"] for rel in rels if rel.get("end"))
            return (begins[0] if begins else None, ends[-1] if ends else None)
    return (None, None)


def recording_locations(recordings):
    """{recording id: {"place", "area", "dates"}}: the 'recorded at' places,
    'recorded in' areas and their dated span, for the recordings that have
    any of them."""
    found = {}
    for recording in recordings:
        places = rel_entries(recording, "place", "recorded at")
        areas = rel_entries(recording, "area", "recorded in")
        dates = recording_date_span(recording)
        if places or areas or dates != (None, None):
            found[recording["id"]] = {"place": places, "area": areas, "dates": dates}
    return found
