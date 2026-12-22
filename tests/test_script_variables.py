from picard.tags import display_tag_name


def test_reregistering_replaces_entries(plugin, api, make_api, registered):
    other = make_api(plugin_id="other")
    other.register_script_variable("other_var", "From another plugin")

    plugin.variables.register_script_variables(api)
    assert "work_year" in registered()

    api.plugin_config["tag_work_year"] = "year_renamed"
    plugin.variables.register_script_variables(api)
    plugin.variables.register_script_variables(api)

    names = registered()
    assert "work_year" not in names
    assert "year_renamed" in names
    assert "other_var" in registered("other")
    assert api.logger.warnings == []


def test_picard_names_are_not_announced(plugin, api, registered):
    plugin.variables.register_script_variables(api)
    names = registered()
    # Picard's hidden %_artists_sort% and its performer:<role> family
    assert "artists_sort" not in names
    assert "performer:orchestra" not in names
    assert "composer" not in names
    assert api.logger.warnings == []


def test_variable_notes(plugin, api, registered):
    api.plugin_config["tag_classical"] = "classical_verdict"
    plugin.variables.register_script_variables(api)
    names = registered()
    assert names["ensemble"].is_multi_value
    assert names["ensemble"].is_from_mb
    assert names["location"].is_multi_value  # places split by default
    assert not names["recordingdate"].is_multi_value
    assert not names["classical_verdict"].is_from_mb
    assert names["sc_l1"].is_hidden


def test_tag_titles(plugin, make_api):
    api = make_api(locale="en")
    api.plugin_config["conductor_canonical"] = "conductor; myconductor"
    api.plugin_config["tag_work_year"] = "_hidden_year"
    plugin.variables.register_script_variables(api)
    assert display_tag_name("ensemble") == "Ensemble / Orchestra, Choir & ensemble"
    assert display_tag_name("myconductor") == "myconductor / Conductor"
    assert display_tag_name("conductorsort") == "Conductor Sort Order / Conductor"
    # names saying what the section does are shown once
    assert display_tag_name("location") == "Recording Location"
    assert display_tag_name("recordingdate") == "Recording Date"
    assert api.misses == []


def test_tag_shared_by_sections(plugin, api, registered):
    api.plugin_config["conductor_canonical"] = "performers"
    api.plugin_config["orchestra_canonical"] = "performers; _performers"
    api.plugin_config["conductor_split"] = False
    plugin.variables.register_script_variables(api)
    names = registered()
    assert "_performers" not in names  # same variable, hidden or not
    performers = names["performers"]
    assert display_tag_name("performers") == "performers / Conductor, Orchestra"
    assert "conductors" in performers.longdesc
    assert "orchestras" in performers.longdesc
    assert performers.is_multi_value  # the orchestra section splits
    assert api.logger.warnings == []


def test_tag_titles_translated(plugin, make_api):
    api = make_api(locale="de")
    plugin.variables.register_script_variables(api)
    assert display_tag_name("ensemble") == "Ensemble / Orchester, Chor & Ensemble"
    assert display_tag_name("location") == "Aufnahmeort"


def test_album_task_fallback(plugin):
    class Api:
        def complete_album_task(self, album, task_id):
            album.completed.append(task_id)

    class OldAlbum:
        loaded = False

        def __init__(self):
            self.completed = []
            self.finalized = 0

        def has_critical_tasks(self):
            return False

        def _finalize_loading(self, error):
            self.finalized += 1

    class NewAlbum(OldAlbum):
        def try_finalize_loading(self):
            pass

    old, new = OldAlbum(), NewAlbum()
    plugin.compat.complete_album_task(Api(), old, "work_1")
    plugin.compat.complete_album_task(Api(), new, "work_1")
    assert old.finalized == 1
    # Picard finalizes itself; doing it here too would run it twice
    assert new.finalized == 0
    assert old.completed == new.completed == ["work_1"]
