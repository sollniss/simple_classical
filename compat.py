"""Workarounds for older Picard 3 releases; each says when it can go."""


def _complete_album_task(api, album, task_id):
    """complete_album_task, making sure the album still finishes loading.

    This plugin's blocking tasks are created while the album is being
    finalized, so completing the last one has to re-attempt finalization or
    the album stays 'loading'.  Where Album.try_finalize_loading exists,
    complete_album_task does that itself and finalizing here too would run
    it twice.

    Compatibility shim for Picard < 3.0.3 (PICARD-3513); drop it together
    with support for those versions.
    """
    api.complete_album_task(album, task_id)
    if hasattr(album, "try_finalize_loading"):
        return
    if not getattr(album, "loaded", True) and not album.has_critical_tasks():
        album._finalize_loading(error=False)
