"""Marker for the translatable strings in the option tables."""


def t_(key: str, text: str) -> str:
    """Mark a string for `picard-cli plugins translations extract`.

    Returns the key; api.tr(key) then finds the text in locale/en.toml, which
    the extractor generates from these markers.  Same as picard.plugin3.api.t_
    without a plural form, typed so that the result passes as a str."""
    return key
