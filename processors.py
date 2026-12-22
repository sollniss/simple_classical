"""Picard's album and track metadata processors: where the sections are
written."""

from .classical import (
    signals_for,
    start_album,
    unavailable_signals,
    when_decided,
    write_classical_tag,
    write_verdict_vars,
)
from .fetching import (
    album_cache,
    fetch_locations,
    movement_groups,
    release_roles,
    resolve_chain,
)
from .mbdata import (
    FULL_SPAN_SCORE,
    best_span,
    composer_rels,
    credit_entries,
    date_value,
    ensemble_entries,
    key_attribute,
    levels_from_docs,
    parent_rel,
    performance_span,
    pick_performance,
    rel_entries,
    span_score,
    strip_parent_title,
    track_roles,
    year_span,
)
from .people import adjust_credit, apply_location, apply_people
from .taglists import depth_overrides, render_template, write_tags


def process_album(api, album, metadata, release_node):
    setting = api.plugin_config
    if not api.global_config.setting["track_ars"]:
        api.logger.warning(
            "'Use track and release relationships' is disabled in "
            "Options > Metadata; work and movement tags cannot be created, "
            "and classical detection has no relationship data to judge from."
        )
    if release_node is None:
        return
    coord = start_album(
        setting,
        album,
        release_node,
        unavailable_signals(api.global_config.setting),
    )
    credits = release_node.get("artist-credit") or []
    entries = adjust_credit(
        setting, "albumartist", credits, release_roles(album, release_node)
    )

    def finisher(write, verdict):
        if verdict is not None:
            write_verdict_vars(metadata, coord["signals"], verdict)
        if write:
            apply_people(setting, metadata, "albumartist", entries)

    when_decided(setting, coord, finisher, logger=api.logger)


def process_track(api, track, metadata, track_node, release_node=None):
    setting = api.plugin_config
    album = track.album
    recording = track_node.get("recording") or track_node
    coord = album_cache(album).get("coord") if release_node is not None else None

    performance = pick_performance(recording)
    work = performance["work"] if performance else None
    parent = parent_rel(work) if work else None

    # -- everything synchronous, gathered up front ----------------------
    title_canonical = recording.get("title") or ""
    title_credited = track_node.get("title") or title_canonical

    artist_entries = albumartist_entries = artists_entries = None
    numbering = None
    if release_node is not None:
        credits = release_node.get("artist-credit") or []
        album_roles = release_roles(album, release_node)
        roles = track_roles(album_roles, recording, work)
        artist_entries = adjust_credit(setting, "artist", credits, roles)
        # tracks copy the album metadata before the deferred album write
        # happens, so the album artist is applied per track as well
        albumartist_entries = adjust_credit(
            setting, "albumartist", credits, album_roles
        )
        artists_entries = credit_entries(credits, list(range(len(credits))))
        numbering = movement_groups(album, release_node).get(track_node.get("id"))

    conductor_entries = rel_entries(recording, "artist", "conductor")
    orchestra_entries = rel_entries(recording, "artist", "performing orchestra")
    ensembles = ensemble_entries(recording)
    composer_entries = rel_entries(work, "artist", "composer") if work else []
    span = performance_span(performance)

    # -- asynchronous needs ----------------------------------------------
    # release id for the locations browse; None when browsing is not possible
    browse_id = None
    if release_node is not None and recording.get("id"):
        browse_id = release_node.get("id")
    # a less-than-day-precise performance span may be beaten by dates on
    # the 'recorded at'/'recorded in' relationships, which only the
    # locations browse carries
    need_locations = bool(browse_id) and (
        setting["location_enabled"]
        or (setting["recdate_enabled"] and span_score(*span) < FULL_SPAN_SCORE)
    )
    need_chain = work is not None and (
        setting["work_enabled"] or setting["key_enabled"] or setting["workyear_enabled"]
    )

    results = {"locations": None, "chain": None}

    def finisher(write, verdict):
        if verdict is not None:
            write_verdict_vars(
                metadata, signals_for(coord, track_node.get("id")), verdict
            )
            write_classical_tag(setting, metadata, verdict)
        values = None
        if results["chain"] is not None:
            values = work_values(
                setting,
                work,
                performance,
                parent,
                numbering,
                results["chain"],
                api.logger,
            )
            # the hierarchy script variables are exported regardless of the
            # verdict, so gating scripts can still see the work data
            _write_hierarchy_vars(metadata, values)
        if not write:
            return
        # sections pointed at the same tag add to each other (see write_tags)
        written = set()
        if setting["title_enabled"]:
            policy = setting["title_write_policy"]
            if title_canonical:
                write_tags(
                    metadata,
                    setting["title_canonical"],
                    title_canonical,
                    policy,
                    written,
                )
            if title_credited:
                write_tags(
                    metadata, setting["title_credited"], title_credited, policy, written
                )
        apply_people(setting, metadata, "artist", artist_entries or [], written)
        apply_people(
            setting, metadata, "albumartist", albumartist_entries or [], written
        )
        apply_people(setting, metadata, "artists", artists_entries or [], written)
        apply_people(setting, metadata, "conductor", conductor_entries, written)
        apply_people(setting, metadata, "orchestra", orchestra_entries, written)
        apply_people(setting, metadata, "ensemble", ensembles, written)
        apply_people(setting, metadata, "composer", composer_entries, written)
        if results["locations"] is not None:
            apply_location(
                setting, metadata, recording["id"], results["locations"], written
            )
        if setting["recdate_enabled"]:
            if results["locations"] is not None:
                _apply_recording_date_browsed(
                    setting,
                    metadata,
                    recording["id"],
                    span,
                    results["locations"],
                    written,
                )
            else:
                _write_recording_date(
                    setting, metadata, date_value(setting, *span), written
                )
        if values is not None:
            _write_work_tags(setting, metadata, values, numbering, written)

    # one guard step so the finisher cannot fire before all fetches are
    # even requested; each async need adds one more step
    pending = {"count": 1}

    def step_done(*_args):
        pending["count"] -= 1
        if pending["count"] == 0:
            when_decided(
                setting,
                coord,
                finisher,
                track_done=True,
                logger=api.logger,
                track_id=track_node.get("id"),
            )

    if need_locations:
        pending["count"] += 1

        def on_locations(locations):
            results["locations"] = locations
            step_done()

        fetch_locations(api, album, browse_id, on_locations)

    if work is not None and need_chain:
        pending["count"] += 1
        start_id = parent["work"]["id"] if parent else work["id"]

        def on_chain(chain):
            results["chain"] = chain
            step_done()

        resolve_chain(api, album, start_id, on_chain)

    step_done()


def work_values(setting, work, performance, parent, numbering, chain, logger=None):
    """Everything derived from the fetched work hierarchy: levels, partial
    flag, key, work_year (with suffix), and the rendered movement (with
    suffix)/grouping/work template values."""
    if parent:
        if chain:
            levels = [
                strip_parent_title(work.get("title") or "", chain[0].get("title") or "")
            ] + levels_from_docs(chain)
        else:  # lookup failed: fall back to the parent title we already have
            parent_title = parent["work"].get("title") or ""
            levels = [
                strip_parent_title(work.get("title") or "", parent_title),
                parent_title,
            ]
    else:
        levels = levels_from_docs(chain) if chain else [work.get("title") or ""]
    depth = len(levels)
    partial_performance = "partial" in (performance.get("attributes") or [])

    key = None
    for doc in [work] + chain:
        key = key_attribute(doc)
        if key:
            break

    span = year_span(list(composer_rels(work)))
    if not span:
        for doc in chain:
            span = year_span(list(composer_rels(doc)))
            if span:
                break

    overrides = depth_overrides(setting, logger).get(depth) or {}

    def template(field):
        return overrides.get(field) or setting["tpl_" + field]

    # a standalone work (depth 1) has no movement unless an override says so
    movement_template = (
        template("movement") if depth >= 2 else overrides.get("movement") or ""
    )
    movement_value = render_template(movement_template, levels)
    if movement_value and partial_performance:
        movement_value += setting["part_suffix"]

    return {
        "levels": levels,
        "partial": partial_performance,
        "key": key,
        "work_year": span + setting["composed_suffix"] if span else None,
        "movement": movement_value,
        "grouping": render_template(template("grouping"), levels),
        "work": render_template(template("work"), levels),
        "numbering": numbering,
    }


def _write_hierarchy_vars(metadata, values):
    """The hierarchy variables for Picard scripting."""
    levels = values["levels"]
    metadata["~sc_depth"] = str(len(levels))
    metadata["~sc_top"] = levels[-1]
    metadata["~sc_partial"] = "1" if values["partial"] else "0"
    for position, value in enumerate(levels, 1):
        metadata[f"~sc_l{position}"] = value


def _write_work_tags(setting, metadata, values, numbering, written=None):
    """The tags derived from the fetched work hierarchy."""
    if setting["key_enabled"] and values["key"]:
        write_tags(
            metadata,
            setting["tag_key"],
            values["key"],
            setting["key_write_policy"],
            written,
        )
    if setting["workyear_enabled"] and values["work_year"]:
        write_tags(
            metadata,
            setting["tag_work_year"],
            values["work_year"],
            setting["workyear_write_policy"],
            written,
        )

    if not setting["work_enabled"]:
        return
    policy = setting["work_write_policy"]
    if values["work"]:
        write_tags(metadata, setting["tag_work"], values["work"], policy, written)
    if values["grouping"]:
        write_tags(
            metadata, setting["tag_grouping"], values["grouping"], policy, written
        )
    if values["movement"]:
        write_tags(
            metadata, setting["tag_movement"], values["movement"], policy, written
        )
        write_tags(metadata, setting["tag_showmovement"], "1", policy, written)
        if numbering:
            write_tags(
                metadata,
                setting["tag_movementnumber"],
                str(numbering[0]),
                policy,
                written,
            )
            write_tags(
                metadata,
                setting["tag_movementtotal"],
                str(numbering[1]),
                policy,
                written,
            )


def _write_recording_date(setting, metadata, value, written=None):
    if value:
        write_tags(
            metadata,
            setting["tag_recordingdate"],
            value,
            setting["recdate_write_policy"],
            written,
        )


def _apply_recording_date_browsed(
    setting, metadata, recording_id, span, locations, written=None
):
    place_span = (locations.get(recording_id) or {}).get("dates") or (None, None)
    begin, end = best_span(span, place_span)
    _write_recording_date(setting, metadata, date_value(setting, begin, end), written)
