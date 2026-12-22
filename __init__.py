"""Simple Classical

Lightweight classical-music tagging with a simple, customizable mapping
interface.  See MANIFEST.toml and README.md for details.
"""

from picard.plugin3.api import PluginApi

from .options_page import SimpleClassicalOptionsPage
from .processors import process_album, process_track
from .settings import _migrate_options, _register_options
from .variables import _register_script_variables


def enable(api: PluginApi) -> None:
    """Called when the plugin is enabled."""
    _register_options(api)
    _migrate_options(api.plugin_config)
    _register_script_variables(api)
    api.register_album_metadata_processor(process_album)
    api.register_track_metadata_processor(process_track)
    api.register_options_page(SimpleClassicalOptionsPage)


def disable() -> None:
    """Called when the plugin is disabled; Picard unregisters the extension
    points registered through the api automatically."""
