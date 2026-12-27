from types import SimpleNamespace

import pytest
from PyQt6 import QtWidgets


@pytest.fixture
def page(plugin, api, qapp):
    plugin.options_page.SimpleClassicalOptionsPage.api = api
    page = plugin.options_page.SimpleClassicalOptionsPage()
    page.load()
    yield page
    page.deleteLater()


def _texts(page):
    """Every string the page puts on screen."""
    for widget in page.findChildren(QtWidgets.QWidget):
        if isinstance(widget, QtWidgets.QGroupBox):
            yield widget.title()
        elif isinstance(widget, (QtWidgets.QLabel, QtWidgets.QAbstractButton)):
            yield widget.text()
        elif isinstance(widget, QtWidgets.QComboBox):
            yield from (widget.itemText(i) for i in range(widget.count()))
        elif isinstance(widget, QtWidgets.QTableWidget):
            for column in range(widget.columnCount()):
                item = widget.horizontalHeaderItem(column)
                if item is not None:
                    yield item.text()
        if widget.toolTip():
            yield widget.toolTip()


def test_every_string_is_translated(page, api, catalogs):
    keys = set(catalogs["en"])
    shown = [text for text in _texts(page) if text]
    assert shown
    assert [text for text in shown if text in keys] == []
    assert api.misses == []


def test_profile_highlighting_widgets_exist(plugin, page):
    for (
        option,
        config,
    ) in plugin.options_page.SimpleClassicalOptionsPage.OPTIONS.items():
        for name in config.get("widgets", []):
            widget = getattr(page, name)
            assert widget.objectName() == name, option


def test_profile_titles(plugin, api, catalogs):
    titles = plugin.settings._option_titles(api)
    assert set(titles) == set(plugin.settings.OPTION_LABELS)
    assert titles["composer_canonical"] == "Composer: Write canonical to"
    keys = set(catalogs["en"])
    assert [t for t in titles.values() if t in keys or "{" in t] == []


def test_load_save_round_trip(page, api):
    before = dict(api.plugin_config)
    page.save()
    assert api.plugin_config == before


class _MetadataPage:
    """The parts of Picard's Metadata options page the translation box uses."""

    def __init__(self, **checked):
        self.loaded = False
        self.ui = SimpleNamespace()
        for name in ("translate_artist_names", "translate_track_titles"):
            check = QtWidgets.QCheckBox()
            check.setChecked(checked.get(name, False))
            setattr(self.ui, name, check)
        self.current_locales = ["en"]
        self.current_scripts = []

    def load(self):
        self.loaded = True


class _Dialog:
    def __init__(self, metadata):
        self._page_instances = {}
        self.metadata = metadata

    def _load_page(self, name):
        assert name == "metadata"
        self._page_instances[name] = self.metadata
        if not self.metadata.loaded:
            self.metadata.load()
        return self.metadata


@pytest.fixture
def answers(monkeypatch):
    """Records the questions asked and gives the answer set in it."""
    box = QtWidgets.QMessageBox
    asked = {"question": [], "information": [], "answer": box.StandardButton.Yes}

    def question(_parent, _title, text, *_args):
        asked["question"].append(text)
        return asked["answer"]

    monkeypatch.setattr(box, "question", question)
    monkeypatch.setattr(
        box, "information", lambda _p, _t, text: asked["information"].append(text)
    )
    return asked


def _click(check):
    check.setChecked(False)
    check.click()
    assert check.isChecked()


def test_offer_picard_option(page, answers):
    metadata = _MetadataPage()
    page.dialog = _Dialog(metadata)

    _click(page.translate_artists)
    assert len(answers["question"]) == 1
    assert "“Translate artist names”" in answers["question"][0]
    # switched on through Picard's own page, which OK saves
    assert metadata.loaded
    assert metadata.ui.translate_artist_names.isChecked()
    assert not metadata.ui.translate_track_titles.isChecked()
    assert "currently on" in page._translate_status.text()

    # already on: nothing to ask
    _click(page.translate_artists)
    assert len(answers["question"]) == 1

    # declined: Picard's option stays off, the plugin's stays on
    answers["answer"] = QtWidgets.QMessageBox.StandardButton.No
    _click(page.translate_works)
    assert len(answers["question"]) == 2
    assert "“Translate track titles”" in answers["question"][1]
    assert not metadata.ui.translate_track_titles.isChecked()
    assert page.translate_works.isChecked()
    assert answers["information"] == []


def test_offer_picard_option_without_its_page(page, answers):
    """Outside Picard's dialog (or with a Picard that changed it) the user
    is told where the option is."""
    _click(page.translate_artists)
    assert len(answers["question"]) == 1
    assert len(answers["information"]) == 1
    assert "Options → Metadata" in answers["information"][0]


def test_preview_sees_unsaved_picard_changes(page):
    metadata = _MetadataPage(translate_track_titles=True)
    page.dialog = _Dialog(metadata)
    assert not page._picard_settings()["translate_track_titles"]  # not loaded yet
    page.dialog._load_page("metadata")
    settings = page._picard_settings()
    assert settings["translate_track_titles"]
    assert not settings["translate_artist_names"]
