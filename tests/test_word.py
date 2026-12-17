from zipfile import ZipFile

import pytest
from docx import Document
from lxml import etree as ET

from inkvector import embed, verify
from inkvector.package import (
    DOC,
    NS,
    OFFICE,
    RELS,
    SETTINGS,
    TYPES,
    pack,
    read_package,
    save_xml,
    tag,
)


def test_table_placement_preserves_existing_document(form, pair, tmp_path):
    before = form.read_bytes()
    out = embed(form, *pair, tmp_path / "new.docx", occurrence=2, x_mm=14, y_mm=-2)
    assert form.read_bytes() == before
    assert verify(out) == {"format": "docx", "anchors": 1}
    assert Document(out).tables[0].cell(0, 1).text == "签 字"
    src, dest = read_package(form), read_package(out)
    for name in src.keys() - {DOC, RELS, SETTINGS, TYPES}:
        assert dest[name] == src[name]
    doc = ET.fromstring(dest[DOC])
    anchor = doc.find(".//w:tc/w:p/w:r/w:drawing/wp:anchor", NS)
    assert anchor.get("layoutInCell") == "1" and anchor.get("behindDoc") == "0"
    assert anchor.find("wp:positionH/wp:posOffset", NS).text == str(14 * 36000)
    assert anchor.find("wp:positionV/wp:posOffset", NS).text == str(-2 * 36000)
    assert anchor.find("wp:extent", NS).get("cy") == str(9 * 36000)
    assert anchor.find(".//a:blip", NS).get("cstate") == "none"
    assert anchor.find(".//asvg:svgBlip", NS) is not None
    assert dest["word/media/inkvector-2.png"] == pair[0].read_bytes()
    assert dest["word/media/inkvector-2.svg"] == pair[1].read_bytes()
    run = anchor.getparent().getparent()
    run.getparent().remove(run)
    assert ET.tostring(doc, method="c14n") == ET.tostring(
        ET.fromstring(src[DOC]), method="c14n"
    )
    with ZipFile(out) as archive:
        assert archive.testzip() is None


def test_repeat_keeps_both(signed, pair, tmp_path):
    out = embed(signed, *pair, tmp_path / "twice.docx", occurrence=1)
    assert verify(out)["anchors"] == 2
    document = ET.fromstring(read_package(out)[DOC])
    ids = document.xpath("//wp:docPr/@id", namespaces=NS)
    assert len(ids) == len(set(ids)) == 3


@pytest.mark.parametrize(
    "opts",
    [
        {},
        {"occurrence": 3},
        {"occurrence": 0},
        {"anchor_text": "missing"},
        {"anchor_text": "   "},
        {"height_mm": 0},
        {"y_mm": float("inf")},
    ],
)
def test_refuse_ambiguous_or_invalid(form, pair, tmp_path, opts):
    target = tmp_path / "out.docx"
    with pytest.raises(ValueError):
        embed(form, *pair, target, **opts)
    assert not target.exists()


def test_same_path(form, pair):
    before = form.read_bytes()
    with pytest.raises(FileExistsError):
        embed(form, *pair, form, occurrence=1)
    assert form.read_bytes() == before


@pytest.mark.parametrize("missing", [False, True])
def test_settings_and_missing_relationships(form, pair, tmp_path, missing):
    if missing:
        doc = Document()
        doc.add_paragraph("签字")
        doc.save(form)
    parts = read_package(form)
    if missing:
        del parts[SETTINGS], parts[RELS]
        types = ET.fromstring(parts[TYPES])
        for node in list(types):
            if node.get("PartName") == "/" + SETTINGS:
                types.remove(node)
        save_xml(parts, TYPES, types)
    else:
        settings = ET.fromstring(parts[SETTINGS])
        for node in settings.findall("w:doNotAutoCompressPictures", NS):
            node.set(tag("w:val"), "0")
        ET.SubElement(settings, tag("w:doNotAutoCompressPictures")).set(tag("w:val"), "0")
        save_xml(parts, SETTINGS, settings)
    form.write_bytes(pack(parts))
    out = embed(form, *pair, tmp_path / "fixed.docx", occurrence=1)
    parts = read_package(out)
    nodes = ET.fromstring(parts[SETTINGS]).findall("w:doNotAutoCompressPictures", NS)
    assert len(nodes) == 1 and nodes[0].get(tag("w:val")) == "1"
    assert verify(out)["anchors"] == 1


@pytest.mark.parametrize(
    "breaking", ["png", "svg", "link", "size", "flag", "target", "mime", "id"]
)
def test_detect_broken_package(signed, breaking):
    parts = read_package(signed)
    doc = ET.fromstring(parts[DOC])
    rels = ET.fromstring(parts[RELS])
    if breaking in {"png", "svg"}:
        del parts[f"word/media/inkvector-2.{breaking}"]
    elif breaking == "link":
        doc.find(".//asvg:svgBlip", NS).set(tag("r:embed"), "unknown")
    elif breaking == "size":
        doc.find(".//wp:anchor/wp:extent", NS).set("cy", "2")
    elif breaking == "flag":
        settings = ET.fromstring(parts[SETTINGS])
        settings.find("w:doNotAutoCompressPictures", NS).set(tag("w:val"), "0")
        save_xml(parts, SETTINGS, settings)
    elif breaking == "target":
        item = next(
            r
            for r in rels
            if r.get("Type") == OFFICE + "/image" and r.get("Target").endswith(".svg")
        )
        item.set("TargetMode", "External")
    elif breaking == "mime":
        parts[TYPES] = parts[TYPES].replace(b"image/svg+xml", b"image/png")
    elif breaking == "id":
        rels[0].set("Id", rels[1].get("Id"))
    save_xml(parts, DOC, doc)
    save_xml(parts, RELS, rels)
    signed.write_bytes(pack(parts))
    with pytest.raises(ValueError):
        verify(signed)
