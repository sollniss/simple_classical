from picard.metadata import Metadata


def test_parse_taglist(plugin):
    assert plugin.taglists.parse_taglist("work; _hidden, part") == [
        "work",
        "~hidden",
        "part",
    ]
    assert plugin.taglists.parse_taglist("") == []
    assert plugin.taglists.parse_taglist(None) == []
    assert plugin.taglists.parse_taglist(" ; ,") == []


def test_write_tags_policies(plugin):
    metadata = Metadata()
    metadata["work"] = "old"
    plugin.taglists.write_tags(metadata, "work", "new", "if_empty")
    assert metadata.getall("work") == ["old"]
    plugin.taglists.write_tags(metadata, "work", ["old", "new"], "merge")
    assert metadata.getall("work") == ["old", "new"]
    plugin.taglists.write_tags(metadata, "work", "new", "append")
    assert metadata.getall("work") == ["old", "new", "new"]
    plugin.taglists.write_tags(metadata, "work; _hidden", "only", "replace")
    assert metadata.getall("work") == ["only"]
    assert metadata.getall("~hidden") == ["only"]


def test_write_tags_sections_sharing_a_tag(plugin):
    metadata = Metadata()
    metadata["ensemble"] = "from picard"
    metadata["grouping"] = "from picard"
    written = set()
    plugin.taglists.write_tags(metadata, "ensemble", ["A", "B"], "replace", written)
    # a second section adds to what the first wrote, whatever its policy
    plugin.taglists.write_tags(metadata, "ensemble", ["B", "C"], "replace", written)
    assert metadata.getall("ensemble") == ["A", "B", "C"]
    # an if_empty section that left a tag alone has not written it
    plugin.taglists.write_tags(metadata, "grouping", "X", "if_empty", written)
    assert "grouping" not in written
    plugin.taglists.write_tags(metadata, "grouping", "Y", "replace", written)
    assert metadata.getall("grouping") == ["Y"]


def test_render_template(plugin):
    levels = ["Allegro", "Symphony No. 5", "Symphonies"]  # bottom-up
    assert plugin.taglists.render_template("%L1%", levels) == "Allegro"
    assert plugin.taglists.render_template("%top%", levels) == "Symphonies"
    assert (
        plugin.taglists.render_template("%top..L1{: }%", levels)
        == "Symphonies: Symphony No. 5: Allegro"
    )
    assert plugin.taglists.render_template("%L1..top%", levels) == (
        "Allegro; Symphony No. 5; Symphonies"
    )
    assert plugin.taglists.render_template("%L5%", levels) == ""


def test_year_span(plugin):
    assert (
        plugin.mbdata.year_span([{"begin": "1822-01-01", "end": "1824"}]) == "1822-1824"
    )
    assert plugin.mbdata.year_span([{"begin": "1808"}]) == "1808"
    assert plugin.mbdata.year_span([{}]) is None


def _performer(reltype, name, artist_type, *attributes):
    return {
        "target-type": "artist",
        "type": reltype,
        "attributes": list(attributes),
        "artist": {"id": name, "name": name, "sort-name": name, "type": artist_type},
    }


def test_ensemble_entries(plugin):
    recording = {
        "relations": [
            _performer("performing orchestra", "English Baroque Soloists", "Orchestra"),
            _performer("vocal", "Monteverdi Choir", "Choir", "choir vocals"),
            _performer(
                "instrument", "Emerson String Quartet", "Group", "string quartet"
            ),
            _performer("instrument", "Eugene Drucker", "Person", "violin"),
            _performer("vocal", "Nancy Argenta", "Person", "soprano vocals"),
            # pop groups: a band as performer, backing vocals by a group
            _performer("performer", "Coldplay", "Group"),
            _performer("vocal", "The Matrix", "Group", "additional"),
            # a choir without an artist type, an orchestra linked as performer
            _performer("vocal", "Some Choir", None, "choir vocals"),
            _performer("performer", "Wiener Philharmoniker", "Orchestra"),
            # already named by the orchestra section
            _performer("performer", "English Baroque Soloists", "Orchestra"),
        ]
    }
    names = [entry["name"] for entry in plugin.mbdata.ensemble_entries(recording)]
    assert names == [
        "Monteverdi Choir",
        "Emerson String Quartet",
        "Some Choir",
        "Wiener Philharmoniker",
    ]
