"""The people-like sections (artist, composer, conductor, orchestra,
location, ...): credits adjusted by the role rules and written as
canonical, credited and sort names."""

from .mbdata import _ROLES, _credit_entries
from .taglists import _write_tags


def _adjust_credit(setting, section, credits, roles):
    """Apply the section's per-role keep/remove/add rules to the release
    artist credit.

    roles maps each role to {"ids": artist ids used for removal, "entries":
    entries used for addition}.
    """
    remove_ids, additions = set(), []
    present = {credit["artist"]["id"] for credit in credits}
    for role in _ROLES:
        action = setting[f"{section}_role_{role}"]
        role_data = roles.get(role) or {}
        if action == "remove":
            remove_ids |= role_data.get("ids") or set()
        elif action == "add":
            for entry in role_data.get("entries") or []:
                if entry["id"] not in present:
                    present.add(entry["id"])
                    additions.append(entry)
    indexes = [
        i
        for i, credit in enumerate(credits)
        if credit["artist"]["id"] not in remove_ids
    ]
    return _credit_entries(credits, indexes) + additions


def _join_entries(entries, field):
    parts = []
    for position, entry in enumerate(entries):
        parts.append(entry[field])
        if position < len(entries) - 1:
            parts.append(entry.get("join") or "; ")
    return "".join(parts)


def _people_values(setting, key, entries):
    """The (canonical, credited, sort) values a people section produces."""
    if setting[f"{key}_split"]:
        return (
            [e["name"] for e in entries],
            [e["credit"] for e in entries],
            [e["sort"] for e in entries],
        )
    return (
        _join_entries(entries, "name"),
        _join_entries(entries, "credit"),
        _join_entries(entries, "sort"),
    )


def _apply_people(setting, metadata, key, entries):
    if not setting[f"{key}_enabled"] or not entries:
        return
    canonical, credited, sort_names = _people_values(setting, key, entries)
    policy = setting[f"{key}_write_policy"]
    _write_tags(metadata, setting[f"{key}_canonical"], canonical, policy)
    _write_tags(metadata, setting[f"{key}_credited"], credited, policy)
    _write_tags(metadata, setting[f"{key}_sort"], sort_names, policy)


def _apply_location(setting, metadata, recording_id, locations):
    found = locations.get(recording_id) or {}
    entries = found.get("place") or []
    if not entries and setting["location_area_fallback"]:
        entries = found.get("area") or []
    _apply_people(setting, metadata, "location", entries)
