"""Tag lists ('work; _hidden') and the work hierarchy templates."""

import json
import re


def parse_taglist(text):
    """'work; _hidden' -> ['work', '~hidden'].  Empty text -> []."""
    tags = []
    for name in re.split(r"[;,]", text or ""):
        name = name.strip()
        if not name:
            continue
        if name.startswith("_"):
            name = "~" + name[1:]
        tags.append(name)
    return tags


def write_tags(metadata, taglist, value, policy="replace", written=None):
    """Write a value to each target according to its section's policy.

    written collects the tags written so far while tagging one track or
    album.  A tag another section has already written gets this value added
    without duplicates whatever the policy says: the policy is about the
    values the tag had before, not about what a sibling section put there."""
    values = value if isinstance(value, list) else [value]
    for tag in parse_taglist(taglist):
        if written is not None and tag in written:
            for item in values:
                metadata.add_unique(tag, item)
            continue
        if policy == "if_empty":
            if metadata.getall(tag):
                continue
            metadata[tag] = value
        elif policy == "append":
            for item in values:
                metadata.add(tag, item)
        elif policy == "merge":
            for item in values:
                metadata.add_unique(tag, item)
        else:
            metadata[tag] = value
        if written is not None:
            written.add(tag)


_TEMPLATE_RE = re.compile(r"%(L\d+|top)(?:\.\.(L\d+|top))?(?:\{([^}]*)\})?%")


def render_template(template, levels):
    """Render a hierarchy template.

    levels is bottom-up: levels[0] is the performed work (%L1%), levels[-1]
    the topmost work (%top%).  Ranges like %top..L1{:: }% join the levels in
    the written order with the separator in braces (default '; ').  Levels
    outside the available depth render as nothing.
    """
    depth = len(levels)

    def index(token):
        return depth - 1 if token == "top" else int(token[1:]) - 1

    def sub(match):
        first, second = match.group(1), match.group(2)
        start = index(first)
        end = index(second) if second else start
        separator = match.group(3) if match.group(3) is not None else "; "
        # Direction follows the syntax: %Ln..top% climbs up, %top..Ln% goes
        # down.  With a fixed 'top' endpoint this matters when the hierarchy
        # is shallower than the fixed level (the range is then empty, not
        # reversed).
        if second and first == "top":
            step = -1
        elif second == "top":
            step = 1
        else:
            step = 1 if end >= start else -1
        indexes = [i for i in range(start, end + step, step) if 0 <= i < depth]
        return separator.join(levels[i] for i in indexes)

    return _TEMPLATE_RE.sub(sub, template or "")


def depth_overrides(setting, logger=None):
    """{depth: {'movement'|'grouping'|'work': template}} from the options."""
    try:
        rows = json.loads(setting["depth_overrides"] or "[]")
    except ValueError:
        if logger:
            logger.warning("cannot parse depth overrides")
        return {}
    result = {}
    for row in rows:
        try:
            depth = int(row.get("depth"))
        except (TypeError, ValueError):
            continue
        result[depth] = {
            field: (row.get(field) or "") for field in ("movement", "grouping", "work")
        }
    return result
