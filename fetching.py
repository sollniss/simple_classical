"""Per-album caches and the extra MusicBrainz lookups (works, recording
places) an album waits for."""

from functools import partial
from weakref import WeakKeyDictionary

from .compat import complete_album_task
from .mbdata import (
    collect_movement_groups,
    collect_release_roles,
    next_parent_id,
    recording_locations,
)

# Keyed weakly by Album so entries disappear with the album and nothing is
# stored on Picard's own objects.
_ALBUM_CACHES = WeakKeyDictionary()


def album_cache(album):
    cache = _ALBUM_CACHES.get(album)
    if cache is None:
        cache = {"works": {}, "roles": None, "groups": None, "locations": None}
        _ALBUM_CACHES[album] = cache
    return cache


def fetched_album_data(album):
    """(works, locations) already fetched for album: {work id: document} for
    the work lookups that succeeded, and the recording_locations data or None
    when it was not fetched.  Creates no cache entry."""
    cache = _ALBUM_CACHES.get(album)
    if cache is None:
        return {}, None
    works = {
        work_id: entry["data"]
        for work_id, entry in cache["works"].items()
        if entry.get("data") is not None
    }
    locations = cache["locations"]
    return works, (locations.get("data") if locations else None)


def release_roles(album, release):
    """collect_release_roles, computed once per album."""
    cache = album_cache(album)
    if cache["roles"] is None:
        cache["roles"] = collect_release_roles(release)
    return cache["roles"]


def movement_groups(album, release):
    """collect_movement_groups, computed once per album."""
    cache = album_cache(album)
    if cache["groups"] is None:
        cache["groups"] = collect_movement_groups(release)
    return cache["groups"]


# aliases for translating the work titles (see translation.translate_title)
WORK_INC = "aliases+artist-rels+work-rels"


def fetch_work(api, album, work_id, callback):
    """Fetch a work (once per album), then call callback(work_json_or_None).

    A blocking album task holds the album open until the response arrives, so
    the tags are in place before the album finishes loading; creating the
    request through the task's request_factory lets Picard abort it on album
    removal or timeout.
    """
    works = album_cache(album)["works"]
    entry = works.get(work_id)
    if entry is None:
        works[work_id] = {"callbacks": [callback]}
        task_id = "work_" + work_id
        handler = partial(_work_response, api, album, work_id, task_id)
        api.add_album_task(
            album,
            task_id,
            "Loading work data",
            blocking=True,
            timeout=25,
            request_factory=lambda: api.mb_api.get(
                "/work/" + work_id,
                handler,
                unencoded_queryargs={"inc": WORK_INC},
                priority=True,
                important=True,
            ),
        )
    elif "data" in entry:
        callback(entry["data"])
    else:
        entry["callbacks"].append(callback)


def _work_response(api, album, work_id, task_id, document, reply, error):
    try:
        if error:
            api.logger.warning("error loading work %s", work_id)
            document = None
        entry = album_cache(album)["works"][work_id]
        entry["data"] = document
        for callback in entry.pop("callbacks", []):
            callback(document)
    finally:
        complete_album_task(api, album, task_id)


PLACE_INC = "place-rels+area-rels"
BROWSE_LIMIT = 100


def fetch_locations(api, album, release_id, callback):
    """Fetch the recording locations of a release (once per album), then call
    callback({recording id: entries}).

    Picard's own release request does not include place/area relationships,
    so they are browsed separately: one request per 100 recordings.
    """
    cache = album_cache(album)
    entry = cache["locations"]
    if entry is None:
        cache["locations"] = {"callbacks": [callback]}
        _request_locations(api, album, release_id, 0, {})
    elif "data" in entry:
        callback(entry["data"])
    else:
        entry["callbacks"].append(callback)


def _request_locations(api, album, release_id, offset, collected):
    task_id = f"locations_{offset}"
    handler = partial(
        _locations_response, api, album, release_id, offset, collected, task_id
    )
    api.add_album_task(
        album,
        task_id,
        "Loading recording locations",
        blocking=True,
        timeout=25,
        request_factory=lambda: api.mb_api.get(
            "/recording",
            handler,
            unencoded_queryargs={
                "release": release_id,
                "inc": PLACE_INC,
                "limit": str(BROWSE_LIMIT),
                "offset": str(offset),
            },
            priority=True,
            important=True,
        ),
    )


def _locations_response(
    api, album, release_id, offset, collected, task_id, document, reply, error
):
    try:
        recordings, total = [], 0
        if error:
            api.logger.warning(
                "error loading recording locations for release %s", release_id
            )
        else:
            recordings = (document or {}).get("recordings") or []
            total = (document or {}).get("recording-count") or 0
        collected.update(recording_locations(recordings))
        next_offset = offset + len(recordings)
        if not error and recordings and next_offset < total:
            _request_locations(api, album, release_id, next_offset, collected)
        else:
            entry = album_cache(album)["locations"]
            entry["data"] = collected
            for callback in entry.pop("callbacks", []):
                callback(collected)
    finally:
        complete_album_task(api, album, task_id)


def resolve_chain(api, album, work_id, callback, _chain=None):
    """Fetch work_id and climb 'part of' parents to the top, then call
    callback(chain); chain[0] is work_id's data, chain[-1] the topmost
    fetched work."""
    chain = _chain if _chain is not None else []

    def _done(document):
        if document is None:
            callback(chain)
            return
        chain.append(document)
        parent_id = next_parent_id(document, chain)
        if parent_id:
            resolve_chain(api, album, parent_id, callback, chain)
        else:
            callback(chain)

    fetch_work(api, album, work_id, _done)
