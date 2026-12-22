"""The people-like sections (artist, composer, conductor, orchestra,
location, ...): credits adjusted by the role rules and written as
canonical, credited and sort names."""

from .mbdata import ROLES, credit_entries
from .taglists import write_tags


def adjust_credit(setting, section, credits, roles):
    """Apply the section's per-role keep/remove/add rules to the release
    artist credit.

    roles maps each role to {"ids": artist ids used for removal, "entries":
    entries used for addition}.
    """
    remove_ids, additions = set(), []
    present = {credit["artist"]["id"] for credit in credits}
    for role in ROLES:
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
    return credit_entries(credits, indexes) + additions


def _join_entries(entries, field):
    parts = []
    for position, entry in enumerate(entries):
        parts.append(entry[field])
        if position < len(entries) - 1:
            parts.append(entry.get("join") or "; ")
    return "".join(parts)


def people_values(setting, key, entries):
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


def apply_people(setting, metadata, key, entries, written=None):
    if not setting[f"{key}_enabled"] or not entries:
        return
    canonical, credited, sort_names = people_values(setting, key, entries)
    policy = setting[f"{key}_write_policy"]
    write_tags(metadata, setting[f"{key}_canonical"], canonical, policy, written)
    write_tags(metadata, setting[f"{key}_credited"], credited, policy, written)
    write_tags(metadata, setting[f"{key}_sort"], sort_names, policy, written)


def apply_location(setting, metadata, recording_id, locations, written=None):
    found = locations.get(recording_id) or {}
    entries = found.get("place") or []
    if not entries and setting["location_area_fallback"]:
        entries = found.get("area") or []
    apply_people(setting, metadata, "location", entries, written)
