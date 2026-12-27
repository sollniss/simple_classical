"""The options page; the only module using Qt."""

import json
from typing import ClassVar

from picard.plugin3.api import OptionsPage, PageOptionConfigs
from PyQt6 import QtCore, QtWidgets

from .classical import unavailable_signals
from .fetching import BROWSE_LIMIT, PLACE_INC, WORK_INC
from .i18n import t_
from .loaded import album_data, loaded_albums, selected_album
from .mbdata import ROLES, recording_locations
from .preview import MBID_RE, PREVIEW_INC, preview_sections
from .settings import (
    CLASSICAL_SCOPES,
    CLASSICAL_SIGNAL_LABELS,
    CLASSICAL_SIGNALS,
    DATE_MODES,
    OPTION_LABELS,
    PEOPLE_UI,
    ROLE_MODES,
    RULE_CELL_MODES,
    SECTION_LABELS,
    TAG_PRESETS,
    WRITE_POLICIES,
)
from .translation import (
    PICARD_OPTIONS,
    REQUIRED_PICARD_OPTIONS,
    picard_value,
    translation_from,
)
from .variables import register_script_variables

# Row labels of the preview.
_FIELD_LABELS = {
    "canonical": t_("field.canonical", "canonical"),
    "credited": t_("field.credited", "credited"),
    "sort": t_("field.sort", "sort"),
    "movement": t_("field.movement", "movement"),
    "grouping": t_("field.grouping", "grouping"),
    "work": t_("field.work", "work"),
}

# sections with a "Write sort to" field; the preview shows no sort row for
# the others (e.g. location - places have no sort names)
_SORT_SECTIONS = {key for key, _note, has_sort, _split, _roles in PEOPLE_UI if has_sort}

_TEMPLATE_HELP = t_(
    "work.template_help",
    "Templates: %L1% = performed work (deepest level), %L2%… = its "
    "parents, %top% = topmost work. Ranges join several levels: "
    "%top..L1{:: }% renders them in the written order, glued with the "
    "separator in braces (default '; '). Missing levels render as "
    "nothing. Tag lists may name several tags separated by ';'. The "
    "hierarchy is also available to Picard scripts as %_sc_l1%…, "
    "%_sc_top%, %_sc_depth% and %_sc_partial%.",
)

# Picard's own options the translation options need, by the name Picard
# shows for them.
_PICARD_OPTION_NAMES = {
    "translate_artist_names": t_(
        "picard.translate_artist_names", "Translate artist names"
    ),
    "translate_track_titles": t_(
        "picard.translate_track_titles", "Translate track titles"
    ),
}

# The label in front of each role combo of a people section.
_ROLE_LABELS = {
    "composer": t_("role.composer", "Composer:"),
    "conductor": t_("role.conductor", "Conductor:"),
    "orchestra": t_("role.orchestra", "Orchestra:"),
    "ensemble": t_("role.ensemble", "Choir/ensemble:"),
}


# The two tables are QAbstractItemView subclasses, and Picard skips those when
# highlighting (a stylesheet breaks checkable item rendering).  They stay
# profile-aware, they just get no widget to mark.
_UNSTYLED_OPTIONS = frozenset({"classical_rules", "depth_overrides"})


def _page_options():
    """OPTIONS for the options page: the widget Picard marks when a profile
    tracks or overrides an option.  Every option-bearing widget is named after
    its option (see SimpleClassicalOptionsPage.__init__), so the mapping is
    the identity."""
    options: PageOptionConfigs = {}
    for option in OPTION_LABELS:
        options[option] = {} if option in _UNSTYLED_OPTIONS else {"widgets": [option]}
    return options


class SimpleClassicalOptionsPage(OptionsPage):
    NAME = "simple_classical"
    TITLE = "Simple Classical"
    OPTIONS: ClassVar[PageOptionConfigs] = _page_options()

    def __init__(self, parent=None):
        super().__init__(parent)
        self._checks = {}  # option name -> widget with setChecked
        self._texts = {}  # option name -> QLineEdit
        self._modes = {}  # option name -> QComboBox with data values
        self._previews = {}  # preview key -> (container, layout, label pairs)

        # preview state; the alive flag lets pending network callbacks
        # detect that the page has been destroyed
        self._preview_release = None
        self._preview_works = {}
        self._preview_inflight = set()
        # recording_locations data, None while it is read off the release
        self._preview_locations = None
        self._preview_rows = {}  # preview key -> rows currently shown
        self._pending_loaded = None  # release response not yet shown
        self._preview_track_wanted = None  # track id to select once loaded
        # the album picked from Picard's selection, so that coming back to
        # the page does not undo a release picked by hand
        self._preview_auto = None
        # bumped on every load; responses for an earlier load are dropped
        self._preview_generation = 0
        # release id while the preview shows data read from Picard
        self._preview_from_picard = None
        self._alive = {"value": True}
        self.destroyed.connect(
            lambda *args, alive=self._alive: alive.update(value=False)
        )

        # All preview updates go through this timer so that asynchronous
        # network responses never relayout the page while a popup, menu or
        # tooltip is up.  Moving the widget under a live popup makes Qt
        # reposition the popup's Wayland surface, which some compositors
        # (cosmic-comp) mishandle; the broken popup state then makes every
        # popup in the application close right after opening.
        self._preview_refresh_timer = QtCore.QTimer(self)
        self._preview_refresh_timer.setSingleShot(True)
        self._preview_refresh_timer.timeout.connect(self._refresh_preview)

        outer = QtWidgets.QVBoxLayout(self)
        scroll = QtWidgets.QScrollArea(self)
        scroll.setWidgetResizable(True)
        scroll.setFocusPolicy(QtCore.Qt.FocusPolicy.NoFocus)
        content = QtWidgets.QWidget()
        self._layout = QtWidgets.QVBoxLayout(content)
        self._layout.setSizeConstraint(
            QtWidgets.QLayout.SizeConstraint.SetMinAndMaxSize
        )
        scroll.setWidget(content)
        outer.addWidget(scroll)

        self._add_preset_box()
        self._add_preview_box()
        self._add_classical_box()
        self._add_translate_box()
        for key, note, has_sort, has_split, has_roles in PEOPLE_UI:
            self._add_people_box(key, note, has_sort, has_split, has_roles)
        # everything read straight off the release/recording first (people,
        # location above, date here), then the work-derived sections
        # (hierarchy, key, composition year share the work lookups)
        self._add_recdate_box()
        self._add_work_box()
        self._add_simple_box(
            "key_enabled",
            self.api.tr(SECTION_LABELS["key"]),
            [(self.api.tr("ui.write_to", "Write to:"), "tag_key")],
            "key",
        )
        self._add_simple_box(
            "workyear_enabled",
            self.api.tr(SECTION_LABELS["workyear"]),
            [
                (self.api.tr("ui.write_to", "Write to:"), "tag_work_year"),
                (self.api.tr("ui.suffix", "Suffix:"), "composed_suffix"),
            ],
            "work_year",
        )
        self._layout.addStretch()

        # Profile highlighting: Picard looks a tracked option's widget up as
        # an attribute of the page and then styles it through an object-name
        # selector, so an option-bearing widget needs both, named after its
        # option (see OPTIONS).  The two tables are left out - Picard skips
        # item views, and they are reached through self.rules_table /
        # self.overrides_table anyway.
        for widgets in (self._checks, self._texts, self._modes):
            for option, widget in widgets.items():
                widget.setObjectName(option)
                setattr(self, option, widget)

        # Recompute the preview whenever an option that affects its
        # generated values changes. Write policies only affect existing file
        # metadata, which the release preview does not have.
        for widget in self._checks.values():
            widget.toggled.connect(self._schedule_preview_refresh)
        for widget in self._texts.values():
            widget.textChanged.connect(self._schedule_preview_refresh)
        for option, combo in self._modes.items():
            if not option.endswith("_write_policy"):
                combo.currentIndexChanged.connect(self._schedule_preview_refresh)
        self.overrides_table.cellChanged.connect(self._schedule_preview_refresh)

    # -- section builders ------------------------------------------------

    def _add_preset_box(self):
        box = QtWidgets.QGroupBox(self.api.tr("preset.box", "Tagging preset"))
        self._layout.addWidget(box)
        form = QtWidgets.QFormLayout(box)
        self._preset_combo = QtWidgets.QComboBox()
        for key, label, _values in TAG_PRESETS:
            self._preset_combo.addItem(self.api.tr(label), key)
        apply_button = QtWidgets.QPushButton(
            self.api.tr("preset.apply", "Apply preset")
        )
        apply_button.clicked.connect(self._apply_preset)
        row = QtWidgets.QHBoxLayout()
        row.addWidget(self._preset_combo)
        row.addWidget(apply_button)
        form.addRow(row)
        self._note_row(
            form,
            self.api.tr(
                "preset.note",
                "Presets change output tag fields only. Enabled sections, "
                "templates and existing-tag policies remain unchanged, and every "
                "field stays editable.",
            ),
        )

    def _apply_preset(self):
        selected = self._preset_combo.currentData()
        for key, _label, values in TAG_PRESETS:
            if key != selected:
                continue
            for option, value in values.items():
                edit = self._texts.get(option)
                if edit is not None:
                    edit.setText(value)
            break

    def _add_preview_box(self):
        box = QtWidgets.QGroupBox(self.api.tr("preview.box", "Preview"))
        self._layout.addWidget(box)
        form = QtWidgets.QFormLayout(box)
        row = QtWidgets.QHBoxLayout()
        self._preview_input = QtWidgets.QComboBox()
        self._preview_input.setEditable(True)
        self._preview_input.setInsertPolicy(QtWidgets.QComboBox.InsertPolicy.NoInsert)
        self._preview_input.setSizeAdjustPolicy(
            QtWidgets.QComboBox.SizeAdjustPolicy.AdjustToMinimumContentsLengthWithIcon
        )
        self._preview_input.setSizePolicy(
            QtWidgets.QSizePolicy.Policy.Expanding,
            QtWidgets.QSizePolicy.Policy.Fixed,
        )
        # Enter on a listed album emits both signals; the timer makes it one load
        self._preview_load_timer = QtCore.QTimer(self)
        self._preview_load_timer.setSingleShot(True)
        self._preview_load_timer.setInterval(0)
        self._preview_load_timer.timeout.connect(self._load_preview)
        self._preview_input.activated.connect(self._preview_load_timer.start)
        line_edit = self._preview_input.lineEdit()
        if line_edit is not None:
            line_edit.setPlaceholderText(
                self.api.tr(
                    "preview.placeholder",
                    "An album loaded in Picard, or a MusicBrainz release URL or MBID",
                )
            )
            line_edit.returnPressed.connect(self._preview_load_timer.start)
        load_button = QtWidgets.QPushButton(self.api.tr("preview.load", "Load"))
        load_button.clicked.connect(self._preview_load_timer.start)
        row.addWidget(self._preview_input)
        row.addWidget(load_button)
        form.addRow(row)
        self._preview_tracks = QtWidgets.QComboBox()
        self._preview_tracks.currentIndexChanged.connect(self._schedule_preview_refresh)
        form.addRow(self.api.tr("preview.track", "Track:"), self._preview_tracks)
        self._preview_status = QtWidgets.QLabel(
            self.api.tr(
                "preview.hint",
                "Pick an album loaded in Picard or paste a release to see, "
                "next to each section, the values it produces with the "
                "current (unsaved) settings.",
            )
        )
        self._preview_status.setWordWrap(True)
        form.addRow(self._preview_status)

    def _add_classical_box(self):
        form = self._add_box(
            "classical_enabled", self.api.tr(SECTION_LABELS["classical"])
        )
        self._note_row(
            form,
            self.api.tr(
                "section.classical.note",
                "Decides per release whether the plugin tags it at all: the "
                "release counts as classical if any rule row matches, and a "
                "row matches when every signal set to 'required' holds and "
                "none set to 'must not hold' does. With this section "
                "disabled nothing is detected: every release is tagged, and "
                "no verdict is exported or written. While it is enabled the "
                "verdict is exported to Picard scripts as %_sc_classical% "
                "(single signals as %_sc_sig_...%). The genre signal needs "
                "'Use genres from MusicBrainz' enabled in Picard's options.",
            ),
        )
        self._mode_row(
            form,
            self.api.tr("classical.scope", "Judge:"),
            "classical_scope",
            CLASSICAL_SCOPES,
        )
        self._note_row(
            form,
            self.api.tr(
                "classical.scope_note",
                "Per track, each track is judged on its own recording and "
                "work, so a mixed box set tags only the classical part of "
                "it. Two signals cannot be split that way: the genre is a "
                "property of the release, and a file only counts towards "
                "its own track if it carries MusicBrainz ids.",
            ),
        )
        self._text_row(
            form, self.api.tr("classical.genres", "Genre keywords:"), "classical_genres"
        )
        self._text_row(
            form,
            self.api.tr("classical.detect_tag", "Detect from tag:"),
            "classical_detect_tag",
        )
        self._text_row(
            form,
            self.api.tr("classical.detect_value", "Detect tag value:"),
            "classical_detect_value",
        )
        self.rules_table = QtWidgets.QTableWidget(0, len(CLASSICAL_SIGNALS))
        self.rules_table.setHorizontalHeaderLabels(
            [
                self.api.tr(CLASSICAL_SIGNAL_LABELS[signal])
                for signal in CLASSICAL_SIGNALS
            ]
        )
        horizontal_header = self.rules_table.horizontalHeader()
        assert horizontal_header is not None
        horizontal_header.setSectionResizeMode(
            QtWidgets.QHeaderView.ResizeMode.ResizeToContents
        )
        horizontal_header.setStretchLastSection(True)
        form.addRow(self.rules_table)
        buttons = QtWidgets.QHBoxLayout()
        add_button = QtWidgets.QPushButton(
            self.api.tr("classical.add_rule", "Add rule")
        )
        remove_button = QtWidgets.QPushButton(
            self.api.tr("classical.remove_selected", "Remove selected")
        )
        add_button.clicked.connect(self._add_rule_row)
        remove_button.clicked.connect(self._remove_rule_row)
        buttons.addWidget(add_button)
        buttons.addWidget(remove_button)
        buttons.addStretch()
        form.addRow(buttons)
        self._note_row(
            form,
            self.api.tr(
                "classical.marker_note",
                "Writing the verdict to a tag lets a later run pick it up "
                "again through the 'already tagged' signal, together with "
                "releases tagged by hand or by another plugin. Detection "
                "and writing name their tag separately, so a library can be "
                "moved to a new tag or value in one pass. An empty detect "
                "value matches any value. Naming a target tag hands it to "
                "the plugin: an empty value for a verdict means the tag "
                "does not belong on the file and is removed from it. The "
                "verdict is written even when this section gates all other "
                "tags away.",
            ),
        )
        self._text_row(
            form,
            self.api.tr("classical.write_tag", "Write verdict to:"),
            "tag_classical",
        )
        self._text_row(
            form,
            self.api.tr("classical.value", "Value when classical:"),
            "classical_value",
        )
        self._text_row(
            form,
            self.api.tr("classical.negative_value", "Value when not classical:"),
            "classical_negative_value",
        )
        self._preview_row(form, "classical")

    def _add_translate_box(self):
        box = QtWidgets.QGroupBox(self.api.tr(SECTION_LABELS["translate"]))
        self._layout.addWidget(box)
        form = QtWidgets.QFormLayout(box)
        self._note_row(
            form,
            self.api.tr(
                "section.translate.note",
                "Translates names and titles the way Picard translates its own "
                "tags, following the translation locales and script exceptions "
                "in Picard's Metadata options. Each option below only works "
                "while the Picard option it names is on as well. Credited "
                "names and recording locations always stay as they are.",
            ),
        )
        for option, text in (
            (
                "translate_artists",
                t_(
                    "translate.artists",
                    "Translate artist names (canonical and sort names; needs "
                    "Picard's “Translate artist names”)",
                ),
            ),
            (
                "translate_works",
                t_(
                    "translate.works",
                    "Translate work, movement and recording titles (needs "
                    "Picard's “Translate track titles”)",
                ),
            ),
        ):
            check = QtWidgets.QCheckBox(self.api.tr(text))
            # clicked: only the user's own clicks, not load() or a preset
            check.clicked.connect(
                lambda checked, option=option: self._offer_picard_option(
                    option, checked
                )
            )
            self._checks[option] = check
            form.addRow(check)
        self._translate_status = QtWidgets.QLabel()
        self._translate_status.setWordWrap(True)
        form.addRow(self._translate_status)
        self._note_row(
            form,
            self.api.tr(
                "translate.limitations",
                "Known limitations:\n"
                "• Only artists in the release credit have aliases to "
                "translate to. Composers, conductors, orchestras and "
                "ensembles can only be translated from their sort names, "
                "which needs Picard's “Use artist sort name for translation” "
                "and only helps where the sort name is in Latin script.\n"
                "• Picard does not translate work titles itself; here they "
                "are translated from the works' aliases. Many works, "
                "movements in particular, have no alias in your language, "
                "and works have no sort names to fall back to. Each level of "
                "the hierarchy is translated on its own, so the work tag can "
                "mix languages (e.g. “Snow Storm:: 1. Тройка”).\n"
                "• Translating movement titles takes one extra MusicBrainz "
                "request per performed movement, about a second each while "
                "the album loads.\n"
                "• Albums already loaded keep their names until they are "
                "refreshed.",
            ),
        )

    # -- Picard's own translation options --------------------------------
    #
    # Picard's Metadata page writes all of its options when the dialog is
    # accepted, so changing the config behind its back would be undone: a
    # required option is switched on through the page's own check box
    # instead, which OK saves and Cancel discards like any other change.
    # The page and its widgets are not plugin API; without them the user is
    # told where to find the option.

    def _picard_metadata_page(self, load):
        """Picard's Metadata options page of this dialog, or None.  load
        creates and loads it first; otherwise only a page already loaded (and
        so possibly changed) is returned."""
        dialog = getattr(self, "dialog", None)
        if dialog is None:
            return None
        try:
            if load:
                loader = getattr(dialog, "_load_page", None)
                page = loader("metadata") if loader else dialog.get_page("metadata")
            else:
                page = getattr(dialog, "_page_instances", {}).get("metadata")
        except Exception as error:  # noqa: BLE001 - not plugin API, see above
            self.api.logger.debug("Picard's Metadata page not found: %r", error)
            return None
        if page is None or not getattr(page, "loaded", False):
            return None
        return page if getattr(page, "ui", None) is not None else None

    def _picard_settings(self):
        """Picard's translation options as the dialog currently has them:
        unsaved changes on its Metadata page included."""
        setting = getattr(self.api.global_config, "setting", None)
        values = {name: picard_value(setting, name) for name in PICARD_OPTIONS}
        page = self._picard_metadata_page(load=False)
        if page is not None:
            for name in PICARD_OPTIONS:
                widget = getattr(page.ui, name, None)
                if isinstance(widget, QtWidgets.QAbstractButton):
                    values[name] = widget.isChecked()
            for name, attribute in (
                ("translation_locales", "current_locales"),
                ("script_exceptions", "current_scripts"),
            ):
                if isinstance(getattr(page, attribute, None), list):
                    values[name] = getattr(page, attribute)
        return values

    def _set_picard_option(self, name):
        page = self._picard_metadata_page(load=True)
        widget = getattr(page.ui, name, None) if page is not None else None
        if not isinstance(widget, QtWidgets.QAbstractButton):
            return False
        widget.setChecked(True)
        return True

    def _offer_picard_option(self, option, checked):
        required = REQUIRED_PICARD_OPTIONS[option]
        if not checked or self._picard_settings().get(required):
            return
        name = self.api.tr(_PICARD_OPTION_NAMES[required])
        title = self.api.tr("translate.dialog_title", "Simple Classical")
        answer = QtWidgets.QMessageBox.question(
            self,
            title,
            self.api.tr(
                "translate.offer",
                "This only works while Picard's “{option}” is on, and it is "
                "off. Turn it on as well? It is saved with the other options "
                "when you click OK.",
                option=name,
            ),
            QtWidgets.QMessageBox.StandardButton.Yes
            | QtWidgets.QMessageBox.StandardButton.No,
            QtWidgets.QMessageBox.StandardButton.Yes,
        )
        if answer != QtWidgets.QMessageBox.StandardButton.Yes:
            return
        if not self._set_picard_option(required):
            QtWidgets.QMessageBox.information(
                self,
                title,
                self.api.tr(
                    "translate.manual",
                    "Picard's “{option}” could not be turned on from here. "
                    "You find it under Options → Metadata.",
                    option=name,
                ),
            )
        self._update_translate_status()
        self._schedule_preview_refresh()

    def _update_translate_status(self):
        values = self._picard_settings()
        on = self.api.tr("translate.on", "on")
        off = self.api.tr("translate.off", "off")
        self._translate_status.setText(
            self.api.tr(
                "translate.status",
                "In Picard, “Translate artist names” is currently {artists} "
                "and “Translate track titles” {titles}.",
                artists=on if values["translate_artist_names"] else off,
                titles=on if values["translate_track_titles"] else off,
            )
        )

    def _add_rule_row(self, values=None):
        row = self.rules_table.rowCount()
        self.rules_table.insertRow(row)
        values = values if isinstance(values, dict) else {}
        for column, signal in enumerate(CLASSICAL_SIGNALS):
            combo = QtWidgets.QComboBox()
            for value, label in RULE_CELL_MODES:
                combo.addItem(self.api.tr(label), value)
            combo.setCurrentIndex(max(combo.findData(values.get(signal) or ""), 0))
            combo.currentIndexChanged.connect(self._schedule_preview_refresh)
            self.rules_table.setCellWidget(row, column, combo)

    def _remove_rule_row(self):
        row = self.rules_table.currentRow()
        if row >= 0:
            self.rules_table.removeRow(row)
            self._schedule_preview_refresh()

    def _load_rules(self, text):
        self.rules_table.setRowCount(0)
        try:
            rows = json.loads(text or "[]")
        except ValueError:
            rows = []
        if not isinstance(rows, list):
            rows = []
        for row in rows:
            self._add_rule_row(row)

    def _save_rules(self):
        rules = []
        for row in range(self.rules_table.rowCount()):
            rule = {}
            for column, signal in enumerate(CLASSICAL_SIGNALS):
                combo = self.rules_table.cellWidget(row, column)
                value = (
                    combo.currentData()
                    if isinstance(combo, QtWidgets.QComboBox)
                    else ""
                )
                if value:
                    rule[signal] = value
            rules.append(rule)
        return json.dumps(rules)

    def _preview_row(self, form, key):
        """Add a lightweight, non-interactive field/value preview."""
        container = QtWidgets.QWidget()
        layout = QtWidgets.QGridLayout(container)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setColumnStretch(1, 1)
        container.hide()
        self._previews[key] = (container, layout, [])
        form.addRow(container)

    def _add_box(self, enabled_option, label):
        box = QtWidgets.QGroupBox(label)
        box.setCheckable(True)
        self._checks[enabled_option] = box
        self._layout.addWidget(box)
        form = QtWidgets.QFormLayout(box)
        return form

    def _text_row(self, form, label, option):
        edit = QtWidgets.QLineEdit()
        self._texts[option] = edit
        form.addRow(label, edit)

    def _note_row(self, form, note):
        widget = QtWidgets.QLabel(note)
        widget.setWordWrap(True)
        form.addRow(widget)

    def _mode_row(self, form, row_label, option, modes):
        combo = QtWidgets.QComboBox()
        for value, label in modes:
            combo.addItem(self.api.tr(label), value)
        self._modes[option] = combo
        form.addRow(row_label, combo)

    def _add_people_box(self, key, note, has_sort, has_split, has_roles):
        form = self._add_box(f"{key}_enabled", self.api.tr(SECTION_LABELS[key]))
        if note:
            self._note_row(form, self.api.tr(note))
        self._mode_row(
            form,
            self.api.tr("ui.existing_tags", "Existing tags:"),
            f"{key}_write_policy",
            WRITE_POLICIES,
        )
        if has_roles:
            for role in ROLES:
                self._mode_row(
                    form,
                    self.api.tr(_ROLE_LABELS[role]),
                    f"{key}_role_{role}",
                    ROLE_MODES,
                )
        self._text_row(
            form,
            self.api.tr("ui.write_canonical", "Write canonical to:"),
            f"{key}_canonical",
        )
        self._text_row(
            form,
            self.api.tr("ui.write_credited", "Write credited to:"),
            f"{key}_credited",
        )
        if has_sort:
            self._text_row(
                form, self.api.tr("ui.write_sort", "Write sort to:"), f"{key}_sort"
            )
        if has_split:
            check = QtWidgets.QCheckBox(
                self.api.tr("ui.split", "Split into multiple values")
            )
            check.setToolTip(
                self.api.tr(
                    "ui.split_tooltip",
                    "Unchecked: one value joined with the credited join "
                    "phrases (e.g. “A & B”), or '; ' where none exist.",
                )
            )
            self._checks[f"{key}_split"] = check
            form.addRow(check)
        if key == "location":
            check = QtWidgets.QCheckBox(
                self.api.tr(
                    "ui.location_fallback",
                    "Fall back to the “recorded in” area if no “recorded at” "
                    "place is linked",
                )
            )
            check.setToolTip(
                self.api.tr(
                    "ui.location_fallback_tooltip",
                    "Areas are often just a city or country; leave unchecked "
                    "to write the tag only for an actual venue.",
                )
            )
            self._checks["location_area_fallback"] = check
            form.addRow(check)
        self._preview_row(form, key)

    def _add_work_box(self):
        form = self._add_box("work_enabled", self.api.tr(SECTION_LABELS["work"]))
        self._note_row(form, self.api.tr(_TEMPLATE_HELP))
        self._mode_row(
            form,
            self.api.tr("ui.existing_tags", "Existing tags:"),
            "work_write_policy",
            WRITE_POLICIES,
        )
        self._text_row(
            form, self.api.tr("work.movement_value", "Movement value:"), "tpl_movement"
        )
        self._text_row(
            form,
            self.api.tr("work.write_movement", "Write movement to:"),
            "tag_movement",
        )
        self._text_row(
            form, self.api.tr("work.grouping_value", "Grouping value:"), "tpl_grouping"
        )
        self._text_row(
            form,
            self.api.tr("work.write_grouping", "Write grouping to:"),
            "tag_grouping",
        )
        self._text_row(form, self.api.tr("work.work_value", "Work value:"), "tpl_work")
        self._text_row(
            form, self.api.tr("work.write_work", "Write work to:"), "tag_work"
        )
        self._text_row(
            form,
            self.api.tr("work.part_suffix", "Partial performance suffix:"),
            "part_suffix",
        )
        self._text_row(
            form,
            self.api.tr("work.write_movementnumber", "Write movement number to:"),
            "tag_movementnumber",
        )
        self._text_row(
            form,
            self.api.tr("work.write_movementtotal", "Write movement total to:"),
            "tag_movementtotal",
        )
        self._text_row(
            form,
            self.api.tr("work.write_showmovement", "Write show movement to:"),
            "tag_showmovement",
        )

        self._note_row(
            form,
            self.api.tr(
                "work.overrides_note",
                "Depth-specific overrides (empty cell = use the general value above):",
            ),
        )
        self.overrides_table = QtWidgets.QTableWidget(0, 4)
        self.overrides_table.setHorizontalHeaderLabels(
            [
                self.api.tr("work.col_depth", "Depth"),
                self.api.tr("work.col_movement", "Movement"),
                self.api.tr("work.col_grouping", "Grouping"),
                self.api.tr("work.col_work", "Work"),
            ]
        )
        horizontal_header = self.overrides_table.horizontalHeader()
        assert horizontal_header is not None
        horizontal_header.setStretchLastSection(True)
        form.addRow(self.overrides_table)
        buttons = QtWidgets.QHBoxLayout()
        add_button = QtWidgets.QPushButton(
            self.api.tr("work.add_override", "Add override")
        )
        remove_button = QtWidgets.QPushButton(
            self.api.tr("work.remove_selected", "Remove selected")
        )
        add_button.clicked.connect(self._add_override_row)
        remove_button.clicked.connect(self._remove_override_row)
        buttons.addWidget(add_button)
        buttons.addWidget(remove_button)
        buttons.addStretch()
        form.addRow(buttons)
        self._preview_row(form, "work")

    def _add_simple_box(self, enabled_option, label, rows, preview_key=None):
        form = self._add_box(enabled_option, label)
        policy_option = enabled_option.removesuffix("_enabled") + "_write_policy"
        self._mode_row(
            form,
            self.api.tr("ui.existing_tags", "Existing tags:"),
            policy_option,
            WRITE_POLICIES,
        )
        for row_label, option in rows:
            self._text_row(form, row_label, option)
        if preview_key:
            self._preview_row(form, preview_key)

    def _add_recdate_box(self):
        form = self._add_box("recdate_enabled", self.api.tr(SECTION_LABELS["recdate"]))
        self._note_row(
            form,
            self.api.tr(
                "section.recdate.note",
                "From the performance relationship's dates or the “recorded "
                "at”/“recorded in” relationship dates, whichever is more "
                "precise (the performance relationship wins ties). Checking "
                "the place dates needs one extra MusicBrainz request per album "
                "(shared with the recording location section), skipped when "
                "the performance dates are already day-precise.",
            ),
        )
        self._mode_row(
            form,
            self.api.tr("ui.existing_tags", "Existing tags:"),
            "recdate_write_policy",
            WRITE_POLICIES,
        )
        self._text_row(
            form, self.api.tr("ui.write_to", "Write to:"), "tag_recordingdate"
        )
        self._mode_row(
            form,
            self.api.tr("ui.date_style", "Date style:"),
            "recording_date_mode",
            DATE_MODES,
        )
        self._preview_row(form, "recordingdate")

    # -- preview ---------------------------------------------------------

    def showEvent(self, event):
        super().showEvent(event)
        # Picard's Metadata page may have been changed in the meantime
        self._update_translate_status()
        self._schedule_preview_refresh()
        self._refresh_album_list()
        target = selected_album(self.api)
        if target is None or target == self._preview_auto:
            return
        self._preview_auto = target
        release_id, track_id = target
        index = self._preview_input.findData(release_id)
        if index >= 0:
            self._preview_input.setCurrentIndex(index)
            self._start_preview(release_id, track_id)

    def _refresh_album_list(self):
        """List the albums loaded in Picard, keeping what is typed in."""
        combo = self._preview_input
        text = combo.currentText()
        combo.blockSignals(True)
        combo.clear()
        for release_id, label in loaded_albums(self.api):
            combo.addItem(label, release_id)
        combo.setCurrentIndex(combo.findText(text) if text else -1)
        combo.setEditText(text)
        combo.blockSignals(False)

    def _load_preview(self):
        combo = self._preview_input
        text = combo.currentText().strip()
        index = combo.currentIndex()
        if index >= 0 and combo.itemText(index) == text:
            self._start_preview(combo.itemData(index))
            return
        match = MBID_RE.search(text)
        if not match or ("musicbrainz.org" in text and "/release/" not in text):
            self._preview_status.setText(
                self.api.tr(
                    "preview.invalid",
                    "Please paste a release link or MBID (other entities are "
                    "not supported).",
                )
            )
            return
        self._start_preview(match.group(0).lower())

    def _start_preview(self, release_id, track_id=None, use_loaded=True):
        """Show release_id: from the data Picard already holds when the album
        is loaded there, otherwise fetched from MusicBrainz."""
        self._preview_generation += 1
        generation = self._preview_generation
        self._preview_release = None
        self._preview_works = {}
        self._preview_inflight = set()
        self._preview_locations = None
        self._pending_loaded = None
        self._preview_track_wanted = track_id
        self._preview_from_picard = None
        self._preview_tracks.blockSignals(True)
        self._preview_tracks.clear()
        self._preview_tracks.blockSignals(False)

        loaded = album_data(self.api, release_id) if use_loaded else None
        if loaded is not None:
            self._preview_from_picard = release_id
            release, works, locations = loaded
            self._preview_works = dict(works)
            if locations is None:
                # the album was tagged without its locations, so browse them
                self._preview_locations = {}
                self._fetch_preview_locations(release_id, 0)
            else:
                self._preview_locations = locations
            self._preview_loaded(release, None)
            return

        self._preview_status.setText(self.api.tr("preview.loading", "Loading release…"))
        alive = self._alive

        def handler(document, reply, error):
            if alive["value"] and generation == self._preview_generation:
                self._preview_loaded(document, error)

        self.api.mb_api.get(
            "/release/" + release_id,
            handler,
            unencoded_queryargs={"inc": PREVIEW_INC},
        )

    def _fetch_preview_locations(self, release_id, offset):
        alive = self._alive
        generation = self._preview_generation

        def handler(document, reply, error):
            if not alive["value"] or generation != self._preview_generation:
                return
            locations = self._preview_locations
            if locations is None:
                return
            recordings = [] if error else (document or {}).get("recordings") or []
            locations.update(recording_locations(recordings))
            next_offset = offset + len(recordings)
            total = 0 if error else (document or {}).get("recording-count") or 0
            if recordings and next_offset < total:
                self._fetch_preview_locations(release_id, next_offset)
            self._schedule_preview_refresh()

        self.api.mb_api.get(
            "/recording",
            handler,
            unencoded_queryargs={
                "release": release_id,
                "inc": PLACE_INC,
                "limit": str(BROWSE_LIMIT),
                "offset": str(offset),
            },
        )

    def _preview_loaded(self, document, error):
        # network callback: no widget updates here, only once it is safe
        self._pending_loaded = (document, error)
        self._schedule_preview_refresh()

    def _apply_pending_loaded(self):
        if self._pending_loaded is None:
            return
        document, error = self._pending_loaded
        self._pending_loaded = None
        if error or not document:
            self._preview_status.setText(
                self.api.tr("preview.failed", "Could not load the release.")
            )
            return
        self._preview_release = document
        self._preview_tracks.blockSignals(True)
        for medium_index, medium in enumerate(document.get("media") or []):
            for track_index, track in enumerate(medium.get("tracks") or []):
                self._preview_tracks.addItem(
                    "{}-{} {}".format(
                        medium.get("position") or medium_index + 1,
                        track.get("number") or track_index + 1,
                        track.get("title") or "",
                    ),
                    (medium_index, track_index),
                )
                if track.get("id") and track.get("id") == self._preview_track_wanted:
                    self._preview_tracks.setCurrentIndex(
                        self._preview_tracks.count() - 1
                    )
        self._preview_track_wanted = None
        self._preview_tracks.blockSignals(False)
        artist = "".join(
            (credit.get("name") or "") + (credit.get("joinphrase") or "")
            for credit in document.get("artist-credit") or []
        )
        self._preview_status.setText(
            "{} — {}".format(artist, document.get("title") or "")
        )

    def _preview_get_work(self, work_id):
        if work_id in self._preview_works:
            return True, self._preview_works[work_id]
        return False, None

    def _fetch_preview_work(self, work_id):
        if work_id in self._preview_inflight:
            return
        self._preview_inflight.add(work_id)
        alive = self._alive

        def handler(document, reply, error):
            if not alive["value"]:
                return
            self._preview_works[work_id] = None if error else document
            self._preview_inflight.discard(work_id)
            self._schedule_preview_refresh()

        self.api.mb_api.get(
            "/work/" + work_id, handler, unencoded_queryargs={"inc": WORK_INC}
        )

    def _ui_settings(self):
        """The option values as currently shown in the dialog (unsaved)."""
        setting = {}
        for option, widget in self._checks.items():
            setting[option] = widget.isChecked()
        for option, widget in self._texts.items():
            setting[option] = widget.text()
        for option, combo in self._modes.items():
            setting[option] = combo.currentData()
        setting["depth_overrides"] = self._save_overrides()
        setting["classical_rules"] = self._save_rules()
        return setting

    def _set_preview(self, key, rows):
        """Fill a lightweight preview with (field, value) label pairs."""
        if rows == self._preview_rows.get(key):
            return  # unchanged: do not touch widgets, do not relayout
        self._preview_rows[key] = rows
        container, layout, labels = self._previews[key]
        while len(labels) < len(rows):
            row = len(labels)
            field_label = QtWidgets.QLabel()
            field_label.setAlignment(
                QtCore.Qt.AlignmentFlag.AlignLeft | QtCore.Qt.AlignmentFlag.AlignTop
            )
            value_label = QtWidgets.QLabel()
            value_label.setTextInteractionFlags(
                QtCore.Qt.TextInteractionFlag.TextSelectableByMouse
            )
            value_label.setWordWrap(True)
            layout.addWidget(field_label, row, 0)
            layout.addWidget(value_label, row, 1)
            labels.append((field_label, value_label))
        for row, (field_label, value_label) in enumerate(labels):
            visible = row < len(rows)
            if visible:
                field, value = rows[row]
                field_label.setText(field)
                value_label.setText(value)
            field_label.setVisible(visible)
            value_label.setVisible(visible)
        container.setVisible(bool(rows))

    def _schedule_preview_refresh(self, *args):
        self._preview_refresh_timer.start(150)

    def _refresh_preview(self):
        # Wait for a quiet moment: no popup/menu, no tooltip (not covered
        # by activePopupWidget) and no held mouse button (a combo box may
        # be between press and popup-show).
        app = QtWidgets.QApplication
        if (
            app.activePopupWidget() is not None
            or app.mouseButtons() != QtCore.Qt.MouseButton.NoButton
            or QtWidgets.QToolTip.isVisible()
        ):
            self._preview_refresh_timer.start(150)
            return

        self._apply_pending_loaded()
        release = self._preview_release
        position = self._preview_tracks.currentData()
        if release is None or position is None:
            return
        medium_index, track_index = position
        use_genres = bool(self.api.global_config.setting["use_genres"])
        # a release fetched for the preview has every relationship, but a
        # real run only has them when Picard is set to fetch them, so it is
        # shown the way a run would see it
        unavailable = unavailable_signals(self.api.global_config.setting)
        settings = self._ui_settings()
        track = {}
        try:
            track = release["media"][medium_index]["tracks"][track_index]
            sections, pending = preview_sections(
                settings,
                release,
                track,
                self._preview_get_work,
                use_genres,
                unavailable,
                self._preview_locations,
                translation_from(settings, self._picard_settings()),
            )
        except Exception as error:
            # data read from Picard in a shape this plugin does not know (see
            # loaded.py): fetch the release instead
            if self._preview_from_picard is None:
                raise
            self.api.logger.debug("cannot preview Picard's release data: %r", error)
            track_id = track.get("id") if isinstance(track, dict) else None
            self._start_preview(self._preview_from_picard, track_id, use_loaded=False)
            return
        for work_id in pending:
            self._fetch_preview_work(work_id)

        def fmt(value):
            return "; ".join(value) if isinstance(value, list) else value

        nothing_found = self.api.tr("preview.nothing_found", "(nothing found)")

        info = sections.get("classical")
        if info:
            if not info["judged"]:
                verdict = self.api.tr(
                    "preview.classical_unjudged",
                    "No verdict — every rule needs a signal Picard is not "
                    "fetching, so nothing is gated",
                )
            elif info["rule"] is not None:
                verdict = self.api.tr(
                    "preview.classical_yes",
                    "Classical — rule {n} matched",
                    n=info["rule"] + 1,
                )
            else:
                verdict = self.api.tr(
                    "preview.classical_no", "Not classical — no rule matched"
                )
            yes = self.api.tr("preview.signal_yes", "yes")
            no = self.api.tr("preview.signal_no", "no")
            classical_rows = [("", verdict)]
            for signal in CLASSICAL_SIGNALS:
                value = yes if info["signals"][signal] else no
                if signal in unavailable:
                    value = self.api.tr(
                        "preview.signal_unavailable",
                        "unknown (Picard is not fetching this data)",
                    )
                elif signal == "tagged":
                    value = self.api.tr(
                        "preview.tagged_unavailable",
                        "not checked (the preview has no files)",
                    )
                classical_rows.append(
                    (
                        self.api.tr(CLASSICAL_SIGNAL_LABELS[signal]),
                        value,
                    )
                )
            self._set_preview("classical", classical_rows)
        for key in (
            "title",
            "artist",
            "albumartist",
            "artists",
            "composer",
            "conductor",
            "orchestra",
            "ensemble",
            "location",
        ):
            data = sections.get(key)
            fields = (
                ("canonical", "credited", "sort")
                if key in _SORT_SECTIONS
                else ("canonical", "credited")
            )
            if not data:
                rows = [("", nothing_found)]
            else:
                rows = [
                    (self.api.tr(_FIELD_LABELS[field]), fmt(data[field]))
                    for field in fields
                    if fmt(data.get(field))
                ]
            self._set_preview(key, rows or [("", nothing_found)])

        values = sections.get("work")
        if values == "pending":
            work_rows = [
                ("", self.api.tr("preview.loading_works", "(loading work hierarchy…)"))
            ]
            key_value = year_value = self.api.tr("preview.loading_short", "(loading…)")
        elif not values:
            no_work = self.api.tr("preview.no_work", "(no linked work)")
            work_rows = [("", no_work)]
            key_value = year_value = no_work
        else:
            work_rows = [
                (self.api.tr(_FIELD_LABELS[name]), values[name])
                for name in ("movement", "grouping", "work")
                if values[name]
            ]
            if values["movement"] and values["numbering"]:
                work_rows.append(
                    (
                        self.api.tr("preview.movement_no", "movement no."),
                        self.api.tr(
                            "preview.movement_of",
                            "{number} of {total}",
                            number=values["numbering"][0],
                            total=values["numbering"][1],
                        ),
                    )
                )
            work_rows = work_rows or [("", self.api.tr("preview.empty", "(empty)"))]
            none_value = self.api.tr("preview.none", "(none)")
            key_value = values["key"] or none_value
            year_value = values["work_year"] or none_value
        self._set_preview("work", work_rows)
        self._set_preview("key", [("", key_value)])
        self._set_preview("work_year", [("", year_value)])
        self._set_preview(
            "recordingdate",
            [
                (
                    "",
                    sections.get("recordingdate")
                    or self.api.tr("preview.no_date", "(no date)"),
                )
            ],
        )

    # -- overrides table -------------------------------------------------

    def _add_override_row(self, values=None):
        row = self.overrides_table.rowCount()
        self.overrides_table.insertRow(row)
        for column, value in enumerate(values or ("", "", "", "")):
            self.overrides_table.setItem(row, column, QtWidgets.QTableWidgetItem(value))

    def _remove_override_row(self):
        row = self.overrides_table.currentRow()
        if row >= 0:
            self.overrides_table.removeRow(row)

    def _load_overrides(self, text):
        self.overrides_table.setRowCount(0)
        try:
            rows = json.loads(text or "[]")
        except ValueError:
            rows = []
        for row in rows:
            self._add_override_row(
                (
                    str(row.get("depth", "")),
                    row.get("movement", "") or "",
                    row.get("grouping", "") or "",
                    row.get("work", "") or "",
                )
            )

    def _save_overrides(self):
        def cell(row, column):
            item = self.overrides_table.item(row, column)
            return item.text().strip() if item else ""

        rows = []
        for row in range(self.overrides_table.rowCount()):
            try:
                depth = int(cell(row, 0))
            except ValueError:
                continue
            rows.append(
                {
                    "depth": depth,
                    "movement": cell(row, 1),
                    "grouping": cell(row, 2),
                    "work": cell(row, 3),
                }
            )
        return json.dumps(rows)

    # -- load/save -------------------------------------------------------

    def load(self):
        setting = self.api.plugin_config
        for option, widget in self._checks.items():
            widget.setChecked(setting[option])
        for option, widget in self._texts.items():
            widget.setText(setting[option])
        for option, combo in self._modes.items():
            combo.setCurrentIndex(max(combo.findData(setting[option]), 0))
        self._load_overrides(setting["depth_overrides"])
        self._load_rules(setting["classical_rules"])
        self._update_translate_status()

    def save(self):
        setting = self.api.plugin_config
        for option, widget in self._checks.items():
            setting[option] = widget.isChecked()
        for option, widget in self._texts.items():
            setting[option] = widget.text()
        for option, combo in self._modes.items():
            setting[option] = combo.currentData()
        setting["depth_overrides"] = self._save_overrides()
        setting["classical_rules"] = self._save_rules()
        # A tag name may have changed; announce the variables under the names
        # now configured rather than the ones from when the plugin was enabled.
        register_script_variables(self.api)
