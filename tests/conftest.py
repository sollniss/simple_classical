"""Test harness: the plugin loaded the way Picard loads it, against the Picard
pinned in the dev shell, with just enough of the application stubbed out.

The test files are scanned by `picard-cli plugins translations extract` like
any other file in the plugin directory, so they must not call the
translation functions themselves (see test_translations)."""

import importlib.util
import os
import sys
import tomllib
from pathlib import Path

import pytest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

# picard.plugin3.api first, as the plugin does: importing picard.tags (via
# the extension points) on its own runs into a circular import.
from picard.plugin3.api_impl import PluginApi  # noqa: I001
from picard import extension_points
import picard.ui.options as ui_options
from picard.extension_points.script_variables import (
    ext_point_script_variables,
)
from PyQt6 import QtWidgets

ROOT = Path(__file__).resolve().parent.parent
MODULE_NAME = "picard.plugins.simple_classical"
LOCALES = ("en", "de", "ja")

# No configuration and no running Tagger: every registered extension counts,
# and options pages can be built on their own.
extension_points.get_config = lambda: None
ui_options.tagger_instance = lambda: None


def load_catalog(locale):
    with open(ROOT / "locale" / f"{locale}.toml", "rb") as f:
        return tomllib.load(f)


@pytest.fixture(scope="session")
def plugin():
    spec = importlib.util.spec_from_file_location(MODULE_NAME, ROOT / "__init__.py")
    assert spec and spec.loader
    module = importlib.util.module_from_spec(spec)
    sys.modules[MODULE_NAME] = module
    spec.loader.exec_module(module)
    return module


@pytest.fixture(scope="session")
def catalogs():
    return {locale: load_catalog(locale) for locale in LOCALES}


@pytest.fixture(scope="session")
def qapp():
    return QtWidgets.QApplication.instance() or QtWidgets.QApplication([])


class _Manifest:
    def name_i18n(self):
        return "Simple Classical"


class RecordingLogger:
    def __init__(self):
        self.warnings = []

    def warning(self, msg, *args):
        self.warnings.append(msg % args if args else msg)

    def __getattr__(self, name):
        return lambda *args, **kwargs: None


class FakeApi:
    """The parts of PluginApi the plugin uses, with Picard's own script
    variable registration and Picard's translation lookup order: the
    current locale, then the source locale (en), then the text passed in,
    then the key.  Lookups that end at the key are recorded as misses."""

    register_script_variable = PluginApi.register_script_variable
    unregister_all_script_variables = PluginApi.unregister_all_script_variables

    def __init__(self, plugin, catalogs, locale="en", plugin_id="simple_classical"):
        self.module_path = f"picard.plugins.{plugin_id}"
        self.plugin_id = plugin_id
        self.manifest = _Manifest()
        self.logger = RecordingLogger()
        self.catalogs = catalogs
        self.locale = locale
        self.misses = []
        self.plugin_config = dict(plugin.settings._default_options())
        self.plugin_config["defaults_version"] = plugin.settings._DEFAULTS_VERSION
        self.global_config = None

    def tr(self, key, text=None, **kwargs):
        value = (
            self.catalogs[self.locale].get(key) or self.catalogs["en"].get(key) or text
        )
        if value is None:
            self.misses.append(key)
            value = key
        return value.format(**kwargs) if kwargs else value


@pytest.fixture
def make_api(plugin, catalogs):
    created = []

    def make(**kwargs):
        api = FakeApi(plugin, catalogs, **kwargs)
        created.append(api)
        return api

    yield make
    for api in created:
        api.unregister_all_script_variables()


@pytest.fixture
def api(make_api):
    return make_api()


@pytest.fixture
def registered(plugin):
    """The plugin's currently registered script variables by name."""

    def get(plugin_id="simple_classical"):
        return {
            v.name: v for v in ext_point_script_variables if v.plugin_id == plugin_id
        }

    return get
