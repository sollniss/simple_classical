"""The plugin's options: defaults, registration and migrations, and the
labels shared by the options page, the profiles and the script variables."""

import json

from .i18n import t_
from .mbdata import ROLES

# People-like sections: each writes canonical/credited/sort tag lists and can
# split multiple people into multi-value tags or join them into one value.
# Default targets follow the names Picard maps to proper frames (artist,
# composer, movement, ...) plus the classical conventions with real player
# support: 'ensemble' and 'location' (MPD, Squeezebox), 'part' (Roon).
# composer/conductor canonical stays empty where Picard writes the standard
# tag itself; sort tags without a standard equivalent get a custom name.
SECTION_DEFAULTS = {
    # section     enabled  canonical       credited  sort              split
    "title": (False, "", "", "", False),
    "artist": (True, "artist", "", "artistsort", False),
    "albumartist": (True, "albumartist", "", "albumartistsort", False),
    "artists": (True, "artists", "", "artists_sort", True),
    "composer": (True, "composer", "", "composersort", True),
    "conductor": (True, "conductor", "", "conductorsort", True),
    "orchestra": (True, "ensemble; performer:orchestra", "", "", True),
    "ensemble": (True, "ensemble", "", "", True),
    "location": (True, "location", "", "", True),
}

# Classical-or-not detection: signals computed once per release, combined
# by user-defined rules.  A release is classical if any rule matches; a
# rule matches when all its 'require' signals hold and none of its
# 'exclude' signals does.
CLASSICAL_SIGNALS = (
    "composer",
    "conductor_orchestra",
    "composer_in_credit",
    "genre",
    "multi_movement",
    "tagged",
)

DEFAULT_CLASSICAL_RULES = json.dumps(
    [
        {"composer": "require", "conductor_orchestra": "require"},
        {"composer": "require", "composer_in_credit": "require"},
        {"genre": "require"},
    ]
)

_EXTRA_DEFAULTS = [
    # artist / album artist role rules: keep|remove|add per role
    ("artist_role_composer", "remove"),
    ("artist_role_conductor", "keep"),
    ("artist_role_orchestra", "keep"),
    ("artist_role_ensemble", "keep"),
    ("albumartist_role_composer", "remove"),
    ("albumartist_role_conductor", "keep"),
    ("albumartist_role_orchestra", "keep"),
    ("albumartist_role_ensemble", "keep"),
    # recording location: 'recorded in' areas are often just a city or
    # country, so the fallback is opt-in
    ("location_area_fallback", False),
    # translation as Picard translates its own tags; each does nothing unless
    # Picard's option for it is on (translation.REQUIRED_PICARD_OPTIONS)
    ("translate_artists", True),
    ("translate_works", True),
    # classical detection; the gate is off by default (tag every release)
    ("classical_enabled", False),
    ("classical_scope", "track"),
    ("classical_rules", DEFAULT_CLASSICAL_RULES),
    (
        "classical_genres",
        (
            "classical; opera; operetta; ballet; baroque; chamber music; choral; "
            "early music; medieval; renaissance; romanticism; impressionism; "
            "modern classical; contemporary classical; oratorio"
        ),
    ),
    # the verdict as a real tag: written to persist it, read back as the
    # 'tagged' signal.  Both sides name their tag separately so a library
    # can be moved to another tag or value in one pass.
    # 'is_classical' = 1 is what Classical Extras writes for a release it
    # considers classical (its cwp_genres_flag_tag/_text defaults), so the
    # detection side reads that out of the box
    ("classical_detect_tag", "is_classical"),
    ("classical_detect_value", "1"),
    # off by default: naming a target makes the plugin own that tag, and
    # owning it includes removing it again where the verdict says so
    ("tag_classical", ""),
    ("classical_value", "1"),
    ("classical_negative_value", ""),
    # work & movement
    ("work_enabled", True),
    ("work_write_policy", "replace"),
    ("tpl_movement", "%L1%"),
    ("tpl_grouping", "%top%"),
    ("tpl_work", "%top..L1{:: }%"),
    ("tag_movement", "movement; part"),  # 'part' is Roon's movement tag
    ("tag_grouping", "grouping"),
    ("tag_work", "work"),
    ("tag_movementnumber", "movementnumber"),
    ("tag_movementtotal", "movementtotal"),
    ("tag_showmovement", "showmovement"),
    ("part_suffix", ": (part)"),
    ("depth_overrides", "[]"),
    # key
    ("key_enabled", True),
    ("key_write_policy", "replace"),
    ("tag_key", "key"),
    # composition year
    ("workyear_enabled", True),
    ("workyear_write_policy", "replace"),
    ("tag_work_year", "work_year"),
    ("composed_suffix", " (composed)"),
    # recording date
    ("recdate_enabled", True),
    ("recdate_write_policy", "replace"),
    ("tag_recordingdate", "recordingdate"),
    ("recording_date_mode", "end"),  # end|begin|range
]


def _default_options():
    """Option name -> default value, for registration and restore defaults."""
    defaults = {}
    for key, (enabled, canonical, credited, sort, split) in SECTION_DEFAULTS.items():
        defaults[f"{key}_enabled"] = enabled
        defaults[f"{key}_canonical"] = canonical
        defaults[f"{key}_credited"] = credited
        defaults[f"{key}_sort"] = sort
        defaults[f"{key}_split"] = split
        defaults[f"{key}_write_policy"] = "replace"
    defaults.update(_EXTRA_DEFAULTS)
    return defaults


def register_options(api):
    """Register all options in the plugin's private config section.

    The option type (text/bool) is inferred from the default value.  Every
    option the dialog shows is profile-aware and carries the title the
    profiles UI needs (see _option_titles); the internal schema version and
    the three options without a widget stay plain, so that no row a user
    cannot set shows up in the profiles tree."""
    config = api.plugin_config
    config.register_option("defaults_version", 0)
    titles = _option_titles(api)
    for name, default in _default_options().items():
        title = titles.get(name)
        if title is None:
            config.register_option(name, default)
        else:
            config.register_option(name, default, title=title, in_profile=True)


# Saving the options page persists every option, freezing that release's
# defaults into the stored config.  When a default changes in a later
# release, stored values still equal to any older default are moved along;
# values the user actually customized are left alone.
_DEFAULTS_VERSION = 1
_DEFAULT_MIGRATIONS = [
    # (option, old defaults, current default)
    ("composer_enabled", (False,), True),
    ("composer_canonical", ("",), "composer"),
    ("composer_sort", ("",), "composersort"),
    ("conductor_canonical", ("",), "conductor"),
    (
        "orchestra_canonical",
        ("orchestra", "orchestra; ensemble", "ensemble"),
        "ensemble; performer:orchestra",
    ),
    ("orchestra_sort", ("orchestrasort",), ""),
    ("location_canonical", ("recordinglocation",), "location"),
    ("tag_movement", ("movement",), "movement; part"),
]


def migrate_options(config):
    if config["defaults_version"] >= _DEFAULTS_VERSION:
        return
    for option, old_defaults, new_default in _DEFAULT_MIGRATIONS:
        if option in config and config[option] in old_defaults:
            config[option] = new_default
    config["defaults_version"] = _DEFAULTS_VERSION


# Section headings; the options page puts them on its boxes and the profile
# titles start with them.
SECTION_LABELS = {
    "title": t_("section.title.label", "Title"),
    "artist": t_("section.artist.label", "Artist"),
    "albumartist": t_("section.albumartist.label", "Album artist"),
    "artists": t_("section.artists.label", "Artists"),
    "composer": t_("section.composer.label", "Composer"),
    "conductor": t_("section.conductor.label", "Conductor"),
    "orchestra": t_("section.orchestra.label", "Orchestra"),
    "ensemble": t_("section.ensemble.label", "Choir && ensemble"),
    "location": t_("section.location.label", "Recording location"),
    "translate": t_("section.translate.label", "Translation"),
    "classical": t_("section.classical.label", "Classical detection"),
    "recdate": t_("section.recdate.label", "Recording date"),
    "work": t_("section.work.label", "Work && movement"),
    "key": t_("section.key.label", "Key"),
    "workyear": t_("section.workyear.label", "Composition year"),
}

PEOPLE_UI = [
    (
        "title",
        t_(
            "section.title.note",
            "Canonical = the recording's title, credited = "
            "the track title as printed on this release.",
        ),
        False,
        False,
        False,
    ),
    (
        "artist",
        t_(
            "section.artist.note",
            "The release credit, adjusted by the role rules "
            "below (default: composers removed).",
        ),
        True,
        True,
        True,
    ),
    ("albumartist", None, True, True, True),
    (
        "artists",
        t_("section.artists.note", "The full release credit, including the composer."),
        True,
        True,
        False,
    ),
    (
        "composer",
        t_(
            "section.composer.note",
            "From the composer relationship of the "
            "performed work, written to the standard composer/composersort tags. "
            "Existing values are replaced by default; choose another policy to "
            "preserve them.",
        ),
        True,
        True,
        False,
    ),
    (
        "conductor",
        t_(
            "section.conductor.note",
            "Written to the standard 'conductor' tag. "
            "Existing values are replaced by default; choose another policy to "
            "preserve them.",
        ),
        True,
        True,
        False,
    ),
    (
        "orchestra",
        t_(
            "section.orchestra.note",
            "From the 'performing orchestra' "
            "relationship. 'ensemble' is the classical tag understood by players "
            "like MPD, Roon or Squeezebox; 'performer:orchestra' is Picard's own "
            "tag for this relationship.",
        ),
        True,
        True,
        False,
    ),
    (
        "ensemble",
        t_(
            "section.ensemble.note",
            "Choirs and chamber ensembles (e.g. a string quartet) credited as "
            "performers of the recording. Orchestras come from the orchestra "
            "section; both write 'ensemble' by default and add to each other. "
            "Picard writes these performers to its own tags already (e.g. "
            "'performer:choir vocals').",
        ),
        True,
        True,
        False,
    ),
    (
        "location",
        t_(
            "section.location.note",
            "From the recording's 'recorded at' "
            "place relationship (e.g. the church whose organ was played). "
            "'location' is understood e.g. by MPD. Needs one extra MusicBrainz "
            "request per album.",
        ),
        False,
        True,
        False,
    ),
]

# mode tables: (stored value, label)
ROLE_MODES = [
    ("keep", t_("role_mode.keep", "Keep as credited")),
    ("remove", t_("role_mode.remove", "Remove if present")),
    ("add", t_("role_mode.add", "Add if missing")),
]

WRITE_POLICIES = [
    ("replace", t_("policy.replace", "Replace existing values")),
    ("append", t_("policy.append", "Append generated values")),
    ("merge", t_("policy.merge", "Merge without duplicates")),
    ("if_empty", t_("policy.if_empty", "Write only if the tag is empty")),
]

# classical detection rule cells and signal column labels
RULE_CELL_MODES = [
    ("", t_("classical.cell.ignore", "—")),
    ("require", t_("classical.cell.require", "required")),
    ("exclude", t_("classical.cell.exclude", "must not hold")),
]

CLASSICAL_SCOPES = [
    ("track", t_("scope.track", "Each track on its own")),
    ("release", t_("scope.release", "The release as a whole")),
]

CLASSICAL_SIGNAL_LABELS = {
    "composer": t_("classical.col.composer", "Work has composer"),
    "conductor_orchestra": t_(
        "classical.col.conductor_orchestra", "Conductor/orchestra"
    ),
    "composer_in_credit": t_("classical.col.composer_in_credit", "Composer in credit"),
    "genre": t_("classical.col.genre", "Classical genre"),
    "multi_movement": t_("classical.col.multi_movement", "Multi-movement work"),
    "tagged": t_("classical.col.tagged", "Already tagged"),
}

DATE_MODES = [
    ("end", t_("date_mode.end", "Last day of the sessions")),
    ("begin", t_("date_mode.begin", "First day of the sessions")),
    ("range", t_("date_mode.range", "Full range (e.g. 1983-09-20 - 1983-09-27)")),
]

_PORTABLE_TAGS = {
    "title_canonical": "",
    "title_credited": "",
    "artist_canonical": "artist",
    "artist_credited": "",
    "artist_sort": "artistsort",
    "albumartist_canonical": "albumartist",
    "albumartist_credited": "",
    "albumartist_sort": "albumartistsort",
    "artists_canonical": "artists",
    "artists_credited": "",
    "artists_sort": "artists_sort",
    "composer_canonical": "composer",
    "composer_credited": "",
    "composer_sort": "composersort",
    "conductor_canonical": "conductor",
    "conductor_credited": "",
    "conductor_sort": "conductorsort",
    "orchestra_canonical": "ensemble; performer:orchestra",
    "orchestra_credited": "",
    "ensemble_canonical": "ensemble",
    "ensemble_credited": "",
    "location_canonical": "location",
    "location_credited": "",
    "tag_movement": "movement; part",
    "tag_grouping": "grouping",
    "tag_work": "work",
    "tag_movementnumber": "movementnumber",
    "tag_movementtotal": "movementtotal",
    "tag_showmovement": "showmovement",
    "tag_key": "key",
    "tag_work_year": "work_year",
    "tag_recordingdate": "recordingdate",
}

TAG_PRESETS = [
    ("portable", t_("preset.portable", "Portable (default)"), _PORTABLE_TAGS),
    (
        "picard",
        t_("preset.picard", "Picard-native"),
        dict(
            _PORTABLE_TAGS,
            orchestra_canonical="performer:orchestra",
            # Picard writes them to its performer:<instrument> tags itself
            ensemble_canonical="",
            tag_movement="movement",
        ),
    ),
    (
        "roon",
        t_("preset.roon", "Roon"),
        dict(
            _PORTABLE_TAGS,
            orchestra_canonical="ensemble",
            tag_movement="part",
            tag_grouping="",
            tag_showmovement="",
        ),
    ),
    (
        "mpd",
        t_("preset.mpd", "MPD"),
        dict(_PORTABLE_TAGS, orchestra_canonical="ensemble", tag_movement="movement"),
    ),
]


#
# Every option the dialog shows is profile-aware, which means Picard needs a
# human-readable title for it and, to highlight it, the name of the widget
# that edits it.  Both are derived from the labels the options page already
# puts on screen, so a title costs no string of its own.


# The role combos share one label with the section they belong to ("Composer:"
# labels both the Composer section and the composer role rule of the Artist
# section), so the rules get a title of their own.
_ROLE_TITLES = {
    "composer": t_("option.role.composer", "Composer role"),
    "conductor": t_("option.role.conductor", "Conductor role"),
    "orchestra": t_("option.role.orchestra", "Orchestra role"),
    "ensemble": t_("option.role.ensemble", "Choir/ensemble role"),
}

# Options outside the people sections: (option, section, label).
# Almost all of them reuse the key the page already puts in front of the
# widget; only the rows the dialog labels with something other than a caption
# (the section check box, the two tables, a check box legend) name a new one.
_OPTION_ROWS = [
    (
        "translate_artists",
        "translate",
        t_("option.translate_artists", "Artist names"),
    ),
    (
        "translate_works",
        "translate",
        t_("option.translate_works", "Work, movement and recording titles"),
    ),
    (
        "location_area_fallback",
        "location",
        t_("option.location_fallback", "Area fallback"),
    ),
    ("classical_enabled", "classical", t_("option.enabled", "Enabled")),
    ("classical_scope", "classical", t_("classical.scope", "Judge:")),
    ("classical_rules", "classical", t_("option.classical_rules", "Detection rules")),
    ("classical_genres", "classical", t_("classical.genres", "Genre keywords:")),
    (
        "classical_detect_tag",
        "classical",
        t_("classical.detect_tag", "Detect from tag:"),
    ),
    (
        "classical_detect_value",
        "classical",
        t_("classical.detect_value", "Detect tag value:"),
    ),
    ("tag_classical", "classical", t_("classical.write_tag", "Write verdict to:")),
    ("classical_value", "classical", t_("classical.value", "Value when classical:")),
    (
        "classical_negative_value",
        "classical",
        t_("classical.negative_value", "Value when not classical:"),
    ),
    ("recdate_enabled", "recdate", t_("option.enabled", "Enabled")),
    ("recdate_write_policy", "recdate", t_("ui.existing_tags", "Existing tags:")),
    ("tag_recordingdate", "recdate", t_("ui.write_to", "Write to:")),
    ("recording_date_mode", "recdate", t_("ui.date_style", "Date style:")),
    ("work_enabled", "work", t_("option.enabled", "Enabled")),
    ("work_write_policy", "work", t_("ui.existing_tags", "Existing tags:")),
    ("tpl_movement", "work", t_("work.movement_value", "Movement value:")),
    ("tag_movement", "work", t_("work.write_movement", "Write movement to:")),
    ("tpl_grouping", "work", t_("work.grouping_value", "Grouping value:")),
    ("tag_grouping", "work", t_("work.write_grouping", "Write grouping to:")),
    ("tpl_work", "work", t_("work.work_value", "Work value:")),
    ("tag_work", "work", t_("work.write_work", "Write work to:")),
    ("part_suffix", "work", t_("work.part_suffix", "Partial performance suffix:")),
    (
        "tag_movementnumber",
        "work",
        t_("work.write_movementnumber", "Write movement number to:"),
    ),
    (
        "tag_movementtotal",
        "work",
        t_("work.write_movementtotal", "Write movement total to:"),
    ),
    (
        "tag_showmovement",
        "work",
        t_("work.write_showmovement", "Write show movement to:"),
    ),
    ("depth_overrides", "work", t_("option.depth_overrides", "Depth overrides")),
    ("key_enabled", "key", t_("option.enabled", "Enabled")),
    ("key_write_policy", "key", t_("ui.existing_tags", "Existing tags:")),
    ("tag_key", "key", t_("ui.write_to", "Write to:")),
    ("workyear_enabled", "workyear", t_("option.enabled", "Enabled")),
    ("workyear_write_policy", "workyear", t_("ui.existing_tags", "Existing tags:")),
    ("tag_work_year", "workyear", t_("ui.write_to", "Write to:")),
    ("composed_suffix", "workyear", t_("ui.suffix", "Suffix:")),
]


def _build_option_labels():
    """Option name -> (section, label), for every option the dialog actually
    shows.

    The has_sort/has_split flags that decide whether _add_people_box builds a
    widget decide the same thing here, so the three options without one
    (title_sort, title_split, location_sort) stay out by construction: no
    widget, nothing to title, nothing a profile could override."""
    labels = {}
    for key, _note, has_sort, has_split, has_roles in PEOPLE_UI:
        rows = [
            ("enabled", t_("option.enabled", "Enabled")),
            ("write_policy", t_("ui.existing_tags", "Existing tags:")),
            ("canonical", t_("ui.write_canonical", "Write canonical to:")),
            ("credited", t_("ui.write_credited", "Write credited to:")),
        ]
        if has_sort:
            rows.append(("sort", t_("ui.write_sort", "Write sort to:")))
        if has_split:
            rows.append(("split", t_("ui.split", "Split into multiple values")))
        for suffix, label in rows:
            labels[f"{key}_{suffix}"] = (key, label)
        if has_roles:
            for role in ROLES:
                labels[f"{key}_role_{role}"] = (key, _ROLE_TITLES[role])
    for option, section, label in _OPTION_ROWS:
        labels[option] = (section, label)
    return labels


OPTION_LABELS = _build_option_labels()


def plain(text):
    """QGroupBox reads a single '&' as a mnemonic, so section labels escape it
    as '&&'.  A plain title or a tree row must not."""
    return text.replace("&&", "&")


def _option_titles(api):
    """Option name -> the title the profiles UI shows for it.

    Composed from the section heading and the row label the options page
    already shows: 'Composer' + 'Write canonical to:' becomes
    'Composer: Write canonical to'."""
    titles = {}
    for option, (section, label) in OPTION_LABELS.items():
        titles[option] = api.tr(
            "option.title",
            "{section}: {setting}",
            section=plain(api.tr(SECTION_LABELS[section])),
            setting=api.tr(label).rstrip(" :："),
        )
    return titles
