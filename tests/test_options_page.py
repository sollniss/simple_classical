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
    assert set(titles) == set(plugin.settings._OPTION_LABELS)
    assert titles["composer_canonical"] == "Composer: Write canonical to"
    keys = set(catalogs["en"])
    assert [t for t in titles.values() if t in keys or "{" in t] == []


def test_load_save_round_trip(page, api):
    before = dict(api.plugin_config)
    page.save()
    assert api.plugin_config == before
