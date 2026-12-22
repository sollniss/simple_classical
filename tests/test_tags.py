from picard.metadata import Metadata


def test_parse_taglist(plugin):
    assert plugin.taglists._parse_taglist("work; _hidden, part") == [
        "work",
        "~hidden",
        "part",
    ]
    assert plugin.taglists._parse_taglist("") == []
    assert plugin.taglists._parse_taglist(None) == []
    assert plugin.taglists._parse_taglist(" ; ,") == []


def test_write_tags_policies(plugin):
    metadata = Metadata()
    metadata["work"] = "old"
    plugin.taglists._write_tags(metadata, "work", "new", "if_empty")
    assert metadata.getall("work") == ["old"]
    plugin.taglists._write_tags(metadata, "work", ["old", "new"], "merge")
    assert metadata.getall("work") == ["old", "new"]
    plugin.taglists._write_tags(metadata, "work", "new", "append")
    assert metadata.getall("work") == ["old", "new", "new"]
    plugin.taglists._write_tags(metadata, "work; _hidden", "only", "replace")
    assert metadata.getall("work") == ["only"]
    assert metadata.getall("~hidden") == ["only"]


def test_render_template(plugin):
    levels = ["Allegro", "Symphony No. 5", "Symphonies"]  # bottom-up
    assert plugin.taglists._render_template("%L1%", levels) == "Allegro"
    assert plugin.taglists._render_template("%top%", levels) == "Symphonies"
    assert (
        plugin.taglists._render_template("%top..L1{: }%", levels)
        == "Symphonies: Symphony No. 5: Allegro"
    )
    assert plugin.taglists._render_template("%L1..top%", levels) == (
        "Allegro; Symphony No. 5; Symphonies"
    )
    assert plugin.taglists._render_template("%L5%", levels) == ""


def test_year_span(plugin):
    assert (
        plugin.mbdata._year_span([{"begin": "1822-01-01", "end": "1824"}])
        == "1822-1824"
    )
    assert plugin.mbdata._year_span([{"begin": "1808"}]) == "1808"
    assert plugin.mbdata._year_span([{}]) is None
