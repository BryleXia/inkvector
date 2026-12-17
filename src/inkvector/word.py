"""Insert floating SVG pictures with a conventional PNG fallback."""

from io import BytesIO
from pathlib import Path

from lxml import etree as ET

from ._xml import parse
from .assets import check_pair
from .package import (
    DOC,
    NS,
    OFFICE,
    RELS,
    SETTINGS_TYPE,
    TYPES,
    add_relation,
    content_type,
    ensure_type,
    no_compression,
    pack,
    read_package,
    resolve,
    save_xml,
    settings_part,
    tag,
)

EXTENSION = "{96DAC541-7B7A-43D3-8B79-37D633B846F1}"
EMU_PER_MM = 36_000


def _paragraph(document, text, occurrence):
    needle = "".join(text.split())
    if not needle:
        raise ValueError("anchor text cannot be blank")
    matches = []
    for p in document.iter(tag("w:p")):
        # Never match a nested text box as part of the surrounding paragraph.
        if any(parent.tag == tag("w:txbxContent") for parent in p.iterancestors()):
            continue
        visible = "".join(
            t.text or "" for t in p.iter(tag("w:t")) if next(t.iterancestors(tag("w:p"))) is p
        )
        if needle in "".join(visible.split()):
            matches.append(p)
    if not matches:
        raise ValueError("anchor text not found in the document body")
    if occurrence is None:
        if len(matches) > 1:
            raise ValueError("multiple matching paragraphs, specify --occurrence (1-based)")
        return matches[0]
    if not 1 <= occurrence <= len(matches):
        raise ValueError("occurrence out of range")
    return matches[occurrence - 1]


def _drawing(index, png_id, svg_id, cx, cy, dx, dy):
    # Only generated identifiers, integers and fixed namespace URIs enter this XML.
    declarations = " ".join(
        f'xmlns:{k}="{NS[k]}"' for k in ("w", "wp", "a", "pic", "r", "asvg")
    )
    xml = f"""
    <w:r {declarations}>
      <w:drawing>
        <wp:anchor distT="0" distB="0" distL="0" distR="0" simplePos="0"
                   relativeHeight="{251658240 + index}" behindDoc="0" locked="0"
                   layoutInCell="1" allowOverlap="1">
          <wp:simplePos x="0" y="0"/>
          <wp:positionH relativeFrom="column"><wp:posOffset>{dx}</wp:posOffset></wp:positionH>
          <wp:positionV relativeFrom="paragraph"><wp:posOffset>{dy}</wp:posOffset></wp:positionV>
          <wp:extent cx="{cx}" cy="{cy}"/>
          <wp:effectExtent l="0" t="0" r="0" b="0"/>
          <wp:wrapNone/>
          <wp:docPr id="{index}" name="Inkvector {index}"/>
          <wp:cNvGraphicFramePr><a:graphicFrameLocks noChangeAspect="1"/></wp:cNvGraphicFramePr>
          <a:graphic>
            <a:graphicData uri="{NS["pic"]}">
              <pic:pic>
                <pic:nvPicPr><pic:cNvPr id="{index}" name="Inkvector"/><pic:cNvPicPr/></pic:nvPicPr>
                <pic:blipFill>
                  <a:blip r:embed="{png_id}" cstate="none">
                    <a:extLst><a:ext uri="{EXTENSION}">
                      <asvg:svgBlip r:embed="{svg_id}"/>
                    </a:ext></a:extLst>
                  </a:blip>
                  <a:stretch><a:fillRect/></a:stretch>
                </pic:blipFill>
                <pic:spPr>
                  <a:xfrm><a:off x="0" y="0"/><a:ext cx="{cx}" cy="{cy}"/></a:xfrm>
                  <a:prstGeom prst="rect"><a:avLst/></a:prstGeom>
                  <a:noFill/><a:ln><a:noFill/></a:ln>
                </pic:spPr>
              </pic:pic>
            </a:graphicData>
          </a:graphic>
        </wp:anchor>
      </w:drawing>
    </w:r>"""
    return ET.fromstring(xml.encode(), ET.XMLParser(remove_blank_text=True))


def _next_index(document, parts):
    used = {node.get("id") for node in document.iter(tag("wp:docPr"))}
    index = 1
    while str(index) in used or any(
        f"word/media/inkvector-{index}.{ext}" in parts for ext in ("png", "svg")
    ):
        index += 1
    return index


def embed(
    source: str | Path,
    sig_png: str | Path,
    sig_svg: str | Path,
    output: str | Path,
    *,
    anchor_text: str = "签字",
    occurrence: int | None = None,
    height_mm: float = 9.0,
    x_mm: float = 0.0,
    y_mm: float = 0.0,
) -> Path:
    """Add a floating picture to one body paragraph and write a new DOCX."""
    target = Path(output)
    if target.exists():
        raise FileExistsError("choose a new DOCX output path")
    if not 0 < height_mm <= 500 or not all(abs(v) <= 1000 for v in (x_mm, y_mm)):
        raise ValueError("invalid height or offset")
    png, svg = Path(sig_png).read_bytes(), Path(sig_svg).read_bytes()
    width, height = check_pair(png, svg)
    cy = round(height_mm * EMU_PER_MM)
    cx = round(cy * width / height)
    if min(cx, cy) <= 0 or max(cx, cy) > 27_273_042:
        raise ValueError("picture dimensions outside Word range")
    parts = read_package(source)
    if any(name.startswith("_xmlsignatures/") for name in parts):
        raise ValueError("editing would invalidate an existing digital signature")
    document, types = parse(parts[DOC]), parse(parts[TYPES])
    rels = (
        parse(parts[RELS])
        if RELS in parts
        else ET.Element(tag("rel:Relationships"), nsmap={None: NS["rel"]})
    )
    paragraph = _paragraph(document, anchor_text, occurrence)
    index = _next_index(document, parts)
    ids = []
    for ext, mime, data in (("png", "image/png", png), ("svg", "image/svg+xml", svg)):
        path = f"media/inkvector-{index}.{ext}"
        parts["word/" + path] = data
        ids.append(add_relation(rels, "image", path))
        ensure_type(types, "word/" + path, mime)
    paragraph.append(
        _drawing(index, *ids, cx, cy, round(x_mm * EMU_PER_MM), round(y_mm * EMU_PER_MM))
    )
    no_compression(parts, settings_part(parts, rels, types))
    for name, root in ((DOC, document), (RELS, rels), (TYPES, types)):
        save_xml(parts, name, root)
    result = pack(parts)
    check_docx(BytesIO(result))
    target.parent.mkdir(parents=True, exist_ok=True)
    with target.open("xb") as stream:
        stream.write(result)
    return target


def check_docx(source) -> int:
    """Check the package and each Inkvector anchor. Return the number of pairs."""
    parts = read_package(source)
    if RELS not in parts:
        raise ValueError("no document relationships")
    types = parse(parts[TYPES])
    rels = {r.get("Id"): r for r in parse(parts[RELS]).findall("rel:Relationship", NS)}
    settings = [
        r
        for r in rels.values()
        if r.get("Type") == OFFICE + "/settings" and r.get("TargetMode") != "External"
    ]
    if len(settings) != 1:
        raise ValueError("missing or duplicate settings relationship")
    name = resolve(RELS, settings[0].get("Target"))
    flags = parse(parts[name]).findall("w:doNotAutoCompressPictures", NS)
    if (
        content_type(types, name) != SETTINGS_TYPE
        or len(flags) != 1
        or flags[0].get(tag("w:val"), "1") not in ("1", "true", "on")
    ):
        raise ValueError("automatic picture compression is not disabled")

    def asset(node, mime):
        rel = rels.get(node.get(tag("r:embed"))) if node is not None else None
        if (
            rel is None
            or rel.get("Type") != OFFICE + "/image"
            or rel.get("TargetMode") == "External"
        ):
            raise ValueError("missing or invalid embedded image relationship")
        part = resolve(RELS, rel.get("Target"))
        if content_type(types, part) != mime:
            raise ValueError("incorrect image content type")
        return parts[part]

    count = 0
    document = parse(parts[DOC])
    for anchor in document.iter(tag("wp:anchor")):
        props = anchor.find("wp:docPr", NS)
        if props is None or not props.get("name", "").startswith("Inkvector "):
            continue
        blip = anchor.find(".//pic:blipFill/a:blip", NS)
        svg = anchor.find(f".//a:blip/a:extLst/a:ext[@uri='{EXTENSION}']/asvg:svgBlip", NS)
        w, h = check_pair(asset(blip, "image/png"), asset(svg, "image/svg+xml"))
        size = anchor.find("wp:extent", NS)
        shape = anchor.find(".//pic:spPr/a:xfrm/a:ext", NS)
        if (
            size is None
            or shape is None
            or shape.attrib != size.attrib
            or anchor.find("wp:wrapNone", NS) is None
        ):
            raise ValueError("missing or inconsistent anchor geometry")
        cx, cy = int(size.get("cx", "0")), int(size.get("cy", "0"))
        if min(cx, cy) < 1 or abs(cx - cy * w / h) > 1:
            raise ValueError("invalid picture aspect ratio")
        count += 1
    if not count:
        raise ValueError("no Inkvector anchors found")
    return count
