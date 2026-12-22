"""The rules `picard-cli plugins translations extract` applies, checked
without needing a Picard that has the command: the English catalog is what
the code says, and every translation covers the same keys."""

import ast
import re
import tomllib

from conftest import LOCALES, ROOT, load_catalog

_PLACEHOLDER_RE = re.compile(r"\{(\w+)\}")


def _string(node):
    if isinstance(node, ast.Constant) and isinstance(node.value, str):
        return node.value
    return None


def _translation_calls(path):
    """(key, text) of the api.tr(), self.api.tr() and t_() calls the
    extractor picks up."""
    for node in ast.walk(ast.parse(path.read_text(encoding="utf-8"))):
        if not isinstance(node, ast.Call) or not node.args:
            continue
        func = node.func
        is_tr = (
            isinstance(func, ast.Attribute)
            and func.attr in {"tr", "trn"}
            and (
                (isinstance(func.value, ast.Name) and func.value.id == "api")
                or (isinstance(func.value, ast.Attribute) and func.value.attr == "api")
            )
        )
        is_marker = isinstance(func, ast.Name) and func.id == "t_"
        if is_tr or is_marker:
            text = _string(node.args[1]) if len(node.args) > 1 else None
            yield _string(node.args[0]), text, is_marker


def _translation_calls_in_plugin():
    for path in sorted(ROOT.glob("*.py")):
        yield from _translation_calls(path)


def _code_strings():
    strings = {}
    for key, text, is_marker in _translation_calls_in_plugin():
        if key is None:
            continue  # a marked table entry passed on by reference
        if text is not None or is_marker:
            strings[key] = text
    return strings


def _manifest():
    with open(ROOT / "MANIFEST.toml", "rb") as f:
        return tomllib.load(f)


def test_english_catalog_is_what_the_code_says():
    code = _code_strings()
    manifest = _manifest()
    expected = dict(code)
    for field in ("name", "description", "long_description"):
        expected[f"manifest.{field}"] = manifest[field]
    assert load_catalog("en") == expected


def test_translations_cover_the_same_keys(catalogs):
    for locale in LOCALES:
        assert set(catalogs[locale]) == set(catalogs["en"]), locale


def test_translations_are_filled_in(catalogs):
    """`translations sync` adds a new string to every locale with an empty
    value, which shows the English text until it is translated."""
    for locale in LOCALES:
        assert [key for key, value in catalogs[locale].items() if not value] == [], (
            locale
        )


def test_translations_keep_placeholders(catalogs):
    for locale in LOCALES:
        for key, value in catalogs[locale].items():
            if value:
                expected = set(_PLACEHOLDER_RE.findall(catalogs["en"][key]))
                assert set(_PLACEHOLDER_RE.findall(value)) == expected, (locale, key)


def test_manifest_translations_match_catalogs(catalogs):
    manifest = _manifest()
    for locale in LOCALES[1:]:
        for field in ("description", "long_description"):
            translated = catalogs[locale][f"manifest.{field}"]
            assert manifest[f"{field}_i18n"][locale] == translated, (locale, field)


def test_tests_add_nothing_to_the_catalog():
    for path in (ROOT / "tests").glob("*.py"):
        assert list(_translation_calls(path)) == [], path.name
