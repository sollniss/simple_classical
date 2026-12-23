"""Albums already loaded in Picard: the list, the current selection and the
release data they were tagged from.

Only api.tagger belongs to the plugin API; what is read from it here are
Picard internals.  So every function returns an empty result rather than
raising when one of them is missing or behaves differently, and the
preview then fetches from MusicBrainz instead."""

from .fetching import fetched_album_data
from .preview import MBID_RE


def _guarded(api, what, read, fallback):
    try:
        return read()
    except Exception as error:  # noqa: BLE001 - deliberate, see the module docstring
        api.logger.debug("cannot read %s from Picard: %r", what, error)
        return fallback


def _albums(api):
    albums = getattr(api.tagger, "albums", None)
    return albums if isinstance(albums, dict) else {}


def _label(api, album_id, album):
    def read():
        metadata = album.metadata
        parts = [str(metadata["album"] or ""), str(metadata["albumartist"] or "")]
        return " – ".join(part for part in parts if part) or album_id

    return _guarded(api, "an album title", read, album_id)


def loaded_albums(api):
    """[(release id, label)] of the albums loaded in Picard."""

    def read():
        return [
            (album_id, _label(api, album_id, album))
            for album_id, album in list(_albums(api).items())
            # skips pseudo albums such as the one for standalone recordings
            if isinstance(album_id, str) and MBID_RE.fullmatch(album_id)
        ]

    return _guarded(api, "the loaded albums", read, [])


def _album_of(albums, item):
    """(release id, track id or None) of a selected album, track or file."""
    if albums.get(getattr(item, "id", None)) is item:
        return item.id, None
    # a track or a cluster of an album's unmatched files names its album; a
    # file sits in one of the two
    for candidate in (item, getattr(item, "parent_item", None)):
        if candidate is None:
            continue
        album = getattr(candidate, "album", None)
        if album is not None and albums.get(getattr(album, "id", None)) is album:
            # none for a cluster
            metadata = getattr(candidate, "metadata", None) or {}
            track_id = metadata.get("musicbrainz_trackid") or None
            return album.id, track_id
    return None


def selected_album(api):
    """(release id, track id or None) for the first album, track or file
    selected in Picard's main window, or None."""

    def read():
        albums = _albums(api)
        window = getattr(api.tagger, "window", None)
        for item in list(getattr(window, "selected_objects", None) or []):
            found = _album_of(albums, item)
            if found:
                return found
        return None

    return _guarded(api, "the selection", read, None)


def _has_tracks(release):
    media = release.get("media")
    return isinstance(media, list) and all(
        isinstance(medium, dict)
        and isinstance(medium.get("tracks") or [], list)
        and all(isinstance(track, dict) for track in medium.get("tracks") or [])
        for medium in media
    )


def album_data(api, album_id):
    """(release, works, locations) a loaded album was tagged from, or None.

    release is the release JSON Picard keeps after loading; works and
    locations are the plugin's own lookups for the album (see
    fetched_album_data)."""

    def read():
        album = _albums(api).get(album_id)
        if album is None:
            return None
        release = getattr(album, "_release_node_cache", None)
        if not isinstance(release, dict) or not _has_tracks(release):
            return None
        works, locations = fetched_album_data(album)
        return release, works, locations

    return _guarded(api, "an album's release data", read, None)
