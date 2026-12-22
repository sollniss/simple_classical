"""Script variables: what the plugin announces to the script editor, the
scripting documentation and the metadata box."""

# Not re-exported through picard.plugin3.api, but a plain module-level name in
# Picard.  Announcing the configured tag names needs to know which names
# Picard (or another plugin) already provides (see _tag_variables).
from picard.tags import script_variable_tag_names

from .i18n import t_
from .mbdata import MAX_DEPTH
from .settings import (
    CLASSICAL_SIGNAL_LABELS,
    CLASSICAL_SIGNALS,
    OPTION_LABELS,
    SECTION_LABELS,
    plain,
)
from .taglists import parse_taglist

# Levels announced to the script completer.  Every level up to MAX_DEPTH is
# exported, but hierarchies deeper than a handful are rare and listing all of
# them would bury both the completer and the scripting documentation under
# near-identical entries.  The ones listed say so in their documentation.
_SCRIPT_VAR_LEVELS = 6


_PEOPLE_FIELDS = ("_canonical", "_credited", "_sort")


def _is_tag_target(option):
    """Options holding a tag list the plugin writes to."""
    return option.startswith("tag_") or option.endswith(_PEOPLE_FIELDS)


# What the value in a tag actually is, in the style of Picard's own variable
# documentation: the content, not the option that produced it.
_TAG_VAR_DESCRIPTIONS = {
    "title_canonical": t_("var.tag.title_canonical", "The recording's title."),
    "title_credited": t_(
        "var.tag.title_credited",
        "The track title as printed on this release.",
    ),
    "artist_canonical": t_(
        "var.tag.artist_canonical",
        "The track artists after the role rules are applied (composers are "
        "removed by default), under their canonical MusicBrainz names.",
    ),
    "artist_credited": t_(
        "var.tag.artist_credited",
        "The track artists after the role rules are applied, as credited on "
        "this release.",
    ),
    "artist_sort": t_(
        "var.tag.artist_sort",
        "The sort names of the track artists after the role rules are applied.",
    ),
    "albumartist_canonical": t_(
        "var.tag.albumartist_canonical",
        "The release artists after the role rules are applied (composers are "
        "removed by default), under their canonical MusicBrainz names.",
    ),
    "albumartist_credited": t_(
        "var.tag.albumartist_credited",
        "The release artists after the role rules are applied, as credited on "
        "this release.",
    ),
    "albumartist_sort": t_(
        "var.tag.albumartist_sort",
        "The sort names of the release artists after the role rules are applied.",
    ),
    "artists_canonical": t_(
        "var.tag.artists_canonical",
        "The full release credit including the composer, under their "
        "canonical MusicBrainz names.",
    ),
    "artists_credited": t_(
        "var.tag.artists_credited",
        "The full release credit including the composer, as credited on this release.",
    ),
    "artists_sort": t_(
        "var.tag.artists_sort",
        "The sort names of the full release credit, including the composer.",
    ),
    "composer_canonical": t_(
        "var.tag.composer_canonical",
        "The composers of the performed work, under their canonical MusicBrainz names.",
    ),
    "composer_credited": t_(
        "var.tag.composer_credited",
        "The composers of the performed work, as credited on this release.",
    ),
    "composer_sort": t_(
        "var.tag.composer_sort",
        "The sort names of the composers of the performed work.",
    ),
    "conductor_canonical": t_(
        "var.tag.conductor_canonical",
        "The conductors of the recording, under their canonical MusicBrainz names.",
    ),
    "conductor_credited": t_(
        "var.tag.conductor_credited",
        "The conductors of the recording, as credited on this release.",
    ),
    "conductor_sort": t_(
        "var.tag.conductor_sort",
        "The sort names of the conductors of the recording.",
    ),
    "orchestra_canonical": t_(
        "var.tag.orchestra_canonical",
        "The orchestras performing the recording, under their canonical "
        "MusicBrainz names.",
    ),
    "orchestra_credited": t_(
        "var.tag.orchestra_credited",
        "The orchestras performing the recording, as credited on this release.",
    ),
    "orchestra_sort": t_(
        "var.tag.orchestra_sort",
        "The sort names of the orchestras performing the recording.",
    ),
    "ensemble_canonical": t_(
        "var.tag.ensemble_canonical",
        "The choirs and chamber ensembles performing the recording, under "
        "their canonical MusicBrainz names.",
    ),
    "ensemble_credited": t_(
        "var.tag.ensemble_credited",
        "The choirs and chamber ensembles performing the recording, as "
        "credited on this release.",
    ),
    "ensemble_sort": t_(
        "var.tag.ensemble_sort",
        "The sort names of the choirs and chamber ensembles performing the recording.",
    ),
    "location_canonical": t_(
        "var.tag.location_canonical",
        "The place the recording was made, under its canonical MusicBrainz name.",
    ),
    "location_credited": t_(
        "var.tag.location_credited",
        "The place the recording was made, as credited on this release.",
    ),
    "tag_movement": t_(
        "var.tag.movement",
        "The movement, rendered from the work hierarchy through the movement "
        "template (by default the performed work), with the partial "
        "performance suffix where one applies.",
    ),
    "tag_grouping": t_(
        "var.tag.grouping",
        "The grouping, rendered from the work hierarchy through the grouping "
        "template (by default the topmost work).",
    ),
    "tag_work": t_(
        "var.tag.work",
        "The work, rendered from the work hierarchy through the work template "
        "(by default every level from the topmost work down to the performed "
        "one).",
    ),
    "tag_movementnumber": t_(
        "var.tag.movementnumber",
        "The position of this track among the tracks of its parent work on this disc.",
    ),
    "tag_movementtotal": t_(
        "var.tag.movementtotal",
        "The number of tracks belonging to that parent work on this disc.",
    ),
    "tag_showmovement": t_(
        "var.tag.showmovement",
        "Set to 1 whenever a movement was produced, so that players "
        "supporting it show the work and movement instead of the track title.",
    ),
    "tag_key": t_(
        "var.tag.key",
        "The key of the performed work, taken from the nearest level of the "
        "hierarchy that names one.",
    ),
    "tag_work_year": t_(
        "var.tag.work_year",
        "The year or span in which the work was composed, from the composer "
        "relationship dates, followed by the configured suffix.",
    ),
    "tag_recordingdate": t_(
        "var.tag.recordingdate",
        "The dates of the recording sessions, in the configured date style.",
    ),
    "tag_classical": t_(
        "var.tag.classical",
        "The classical detection verdict for the release or track, written as "
        "the configured value for classical or for not classical.",
    ),
}


def _is_multi_value(setting, option):
    """A people section writes one value per person while 'Split into
    multiple values' is on and one joined value otherwise; every other
    section writes a single value."""
    for suffix in _PEOPLE_FIELDS:
        if option.endswith(suffix):
            return bool(setting[f"{option.removesuffix(suffix)}_split"])
    return False


def _tag_variables(setting):
    """Configured tag name -> the options that write it, in page order.

    Names Picard or another plugin already provides (composer, work,
    movement, ...) are left out: registering one would add a second
    documentation entry for it and log a duplicate warning.  This plugin's own
    entries must be cleared before this is called, or every name it announced
    before would count as taken.  A target naming a hidden variable is
    announced the way a script spells it, with '_' rather than '~'.

    Picard tells variables apart by the name without the hidden '_', so
    that is what is compared: Picard's hidden %_artists_sort% already claims
    the name the default artists sort target 'artists_sort' would take.  A
    name with a description after a colon belongs to the family of the name
    before it: 'performer:orchestra' is one of Picard's %performer:...%."""
    system = {_bare_name(name) for name in script_variable_tag_names()}
    found = {}
    names = {}  # bare name -> the name it was announced under
    for option in OPTION_LABELS:
        if not _is_tag_target(option):
            continue
        for tag in parse_taglist(setting[option]):
            name = "_" + tag[1:] if tag.startswith("~") else tag
            bare = _bare_name(name)
            family = bare.split(":", 1)[0]
            if bare in system or family in system:
                continue
            # a second option writing the same tag joins the first one; the
            # hidden status is the first one's
            options = found.setdefault(names.setdefault(bare, name), [])
            if option not in options:
                options.append(option)
    return found


def _bare_name(name):
    """A variable name without the one leading '_' marking it hidden."""
    return name.removeprefix("_")


# Readable names for the tags the defaults and presets write that Picard does
# not name itself.  Keyed by tag, not by section: the name describes the tag,
# whichever section the user points at it.  See _tag_title.
_TAG_TITLES = {
    "conductorsort": t_("tagtitle.conductorsort", "Conductor Sort Order"),
    "ensemble": t_("tagtitle.ensemble", "Ensemble"),
    "location": t_("tagtitle.location", "Recording Location"),
    "part": t_("tagtitle.part", "Part"),
    "recordingdate": t_("tagtitle.recordingdate", "Recording Date"),
    "work_year": t_("tagtitle.work_year", "Composition Year"),
}


def _tag_title(api, tag, sections):
    """What Picard shows in place of a visible tag's name (metadata box, "Tags
    from file names"): the tag and the sections writing it, so that a tag the
    plugin adds is told apart from Picard's own - 'Ensemble / Orchestra'.

    A tag without a readable name keeps its own ('myorch / Orchestra'); one
    whose name already says what its one section does is shown once."""
    section_title = api.tr("tagtitle.section_separator", ", ").join(
        plain(api.tr(SECTION_LABELS[section])) for section in sections
    )
    tag_title = api.tr(_TAG_TITLES[tag]) if tag in _TAG_TITLES else tag
    if tag_title.casefold() == section_title.casefold():
        return tag_title
    return api.tr(
        "tagtitle.format", "{tag} / {section}", tag=tag_title, section=section_title
    )


def _tag_documentation(api, option):
    """What one tag target holds, for the scripting documentation."""
    if option in _TAG_VAR_DESCRIPTIONS:
        return api.tr(_TAG_VAR_DESCRIPTIONS[option])
    # A tag target without a description of its own: say which section it
    # belongs to rather than nothing at all.
    section, _label = OPTION_LABELS[option]
    return api.tr(
        "var.tag",
        "Tag Simple Classical is configured to write the “{section}” "
        "section to. The tag name can be changed in Options > Plugins > "
        "Simple Classical.",
        section=plain(api.tr(SECTION_LABELS[section])),
    )


# Tag targets whose value need not come from MusicBrainz: the classical
# verdict can be read back from an existing tag instead of being judged.
_TAGS_NOT_FROM_MB = frozenset({"tag_classical"})


def register_script_variables(api):
    """Announce the variables the plugin writes to the script completer and
    the scripting documentation.

    Called again whenever the options are saved, so that a tag the user has
    renamed is announced under its new name without a restart.  All entries
    are cleared first: registering a name again replaces it, but a tag the
    user removed or renamed would otherwise stay announced under its old
    name."""
    api.unregister_all_script_variables()
    api.register_script_variable(
        "_sc_classical",
        api.tr(
            "var.classical",
            "Whether the release (or track) was judged classical: 1 or 0. "
            "Only set while classical detection is enabled.",
        ),
    )
    for signal in CLASSICAL_SIGNALS:
        api.register_script_variable(
            "_sc_sig_" + signal,
            api.tr(
                "var.signal",
                "Classical-detection signal “{label}”: 1 when it holds, "
                "0 when it does not.",
                label=api.tr(CLASSICAL_SIGNAL_LABELS[signal]),
            ),
            is_from_mb=True,
        )
    api.register_script_variable(
        "_sc_depth",
        api.tr(
            "var.depth",
            "Number of levels in the performed work's hierarchy; 1 means a "
            "standalone work.",
        ),
        is_from_mb=True,
    )
    api.register_script_variable(
        "_sc_top",
        api.tr(
            "var.top",
            "The topmost work of the hierarchy, the same value the %top% "
            "template token renders.",
        ),
        is_from_mb=True,
    )
    api.register_script_variable(
        "_sc_partial",
        api.tr(
            "var.partial",
            "1 when the recording is a partial performance of the work, 0 otherwise.",
        ),
        is_from_mb=True,
    )
    for level in range(1, _SCRIPT_VAR_LEVELS + 1):
        api.register_script_variable(
            f"_sc_l{level}",
            api.tr(
                "var.level",
                "Level {n} of the work hierarchy: 1 is the performed work "
                "itself, higher numbers are its parents up to %_sc_top%. "
                "%_sc_depth% gives the number of levels a track has, at "
                "most {max}.",
                n=level,
                max=MAX_DEPTH,
            ),
            is_from_mb=True,
        )
    setting = api.plugin_config
    for tag, options in _tag_variables(setting).items():
        sections = list(dict.fromkeys(OPTION_LABELS[option][0] for option in options))
        documentation = " ".join(
            dict.fromkeys(_tag_documentation(api, option) for option in options)
        )
        try:
            api.register_script_variable(
                tag,
                documentation,
                # Hidden variables are never shown by name, so need no title.
                title=None if tag.startswith("_") else _tag_title(api, tag, sections),
                # Picard lists both in the variable's "Notes" line.
                is_multi_value=any(_is_multi_value(setting, o) for o in options),
                is_from_mb=any(o not in _TAGS_NOT_FROM_MB for o in options),
            )
        except ValueError:
            # A tag name is not necessarily a legal variable name; Picard
            # allows letters, digits, underscores and colons.  It also
            # refuses a name another plugin registered with the other hidden
            # status (foo vs. _foo).  The tag is still written, it just
            # cannot be announced.
            continue
