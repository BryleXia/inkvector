"""Minimal, in-memory handling of transitional WordprocessingML packages."""

import posixpath
from io import BytesIO
from urllib.parse import unquote
from zipfile import ZIP_DEFLATED, ZipFile

from lxml import etree as ET

from ._xml import parse

OFFICE = "http://schemas.openxmlformats.org/officeDocument/2006/relationships"
OPC = "http://schemas.openxmlformats.org/package/2006"
NS = {
    "w": "http://schemas.openxmlformats.org/wordprocessingml/2006/main",
    "wp": "http://schemas.openxmlformats.org/drawingml/2006/wordprocessingDrawing",
    "a": "http://schemas.openxmlformats.org/drawingml/2006/main",
    "pic": "http://schemas.openxmlformats.org/drawingml/2006/picture",
    "r": OFFICE,
    "asvg": "http://schemas.microsoft.com/office/drawing/2016/SVG/main",
    "rel": OPC + "/relationships",
    "ct": OPC + "/content-types",
}
DOC = "word/document.xml"
RELS = "word/_rels/document.xml.rels"
TYPES = "[Content_Types].xml"
SETTINGS = "word/settings.xml"
SETTINGS_TYPE = "application/vnd.openxmlformats-officedocument.wordprocessingml.settings+xml"
MAIN_TYPE = "application/vnd.openxmlformats-officedocument.wordprocessingml.document.main+xml"


def tag(name):
    prefix, local = name.split(":")
    return f"{{{NS[prefix]}}}{local}"


def resolve(rels_path, target):
    base = posixpath.dirname(posixpath.dirname(rels_path))
    path = unquote(target.split("#", 1)[0])
    return posixpath.normpath(posixpath.join(base, path)).lstrip("/")


def content_type(types, part):
    for node in types.findall("ct:Override", NS):
        if node.get("PartName") == "/" + part:
            return node.get("ContentType")
    for node in types.findall("ct:Default", NS):
        if node.get("Extension", "").lower() == part.rsplit(".", 1)[-1]:
            return node.get("ContentType")
    return None


def ensure_type(types, part, mime):
    if content_type(types, part) == mime:
        return
    if any(n.get("PartName") == "/" + part for n in types):
        raise ValueError("conflicting content type")
    extension = part.rsplit(".", 1)[-1]
    if extension in {"png", "svg"} and content_type(types, part) is None:
        types.insert(0, ET.Element(tag("ct:Default"), Extension=extension, ContentType=mime))
    else:
        ET.SubElement(types, tag("ct:Override"), PartName="/" + part, ContentType=mime)


def add_relation(rels, kind, target):
    used = {r.get("Id") for r in rels}
    index = 1
    while f"rId{index}" in used:
        index += 1
    rid = f"rId{index}"
    ET.SubElement(
        rels, tag("rel:Relationship"), Id=rid, Type=OFFICE + "/" + kind, Target=target
    )
    return rid


def read_package(source):
    """Check CRCs, XML, relationship IDs and internal targets without extracting files."""
    with ZipFile(source) as archive:
        entries = [item for item in archive.infolist() if not item.is_dir()]
        if len({item.filename for item in entries}) != len(entries):
            raise ValueError("duplicate ZIP entries")
        if sum(item.file_size for item in entries) > 256 * 1024**2:
            raise ValueError("DOCX exceeds 256 MiB uncompressed")
        parts = {item.filename: archive.read(item) for item in entries}
    if not {DOC, TYPES, "_rels/.rels"} <= parts.keys():
        raise ValueError("missing DOCX package parts")
    for name, data in parts.items():
        if name.endswith(".xml"):
            parse(data)
        if not name.endswith(".rels"):
            continue
        root = parse(data)
        seen = set()
        if root.tag != tag("rel:Relationships"):
            raise ValueError("invalid relationship part")
        for rel in root.findall("rel:Relationship", NS):
            rid, target = rel.get("Id"), rel.get("Target")
            if not rid or rid in seen or not target or not rel.get("Type"):
                raise ValueError("invalid or duplicate relationship")
            seen.add(rid)
            if rel.get("TargetMode") != "External" and resolve(name, target) not in parts:
                raise ValueError("missing internal relationship target")
    roots = parse(parts["_rels/.rels"])
    if not any(
        r.get("Type") == OFFICE + "/officeDocument"
        and r.get("TargetMode") != "External"
        and resolve("_rels/.rels", r.get("Target")) == DOC
        for r in roots
    ):
        raise ValueError("unsupported main document location")
    if content_type(parse(parts[TYPES]), DOC) != MAIN_TYPE:
        raise ValueError("expected a standard DOCX main document")
    if parse(parts[DOC]).find("w:body", NS) is None:
        raise ValueError("expected a transitional Word document")
    return parts


def save_xml(parts, name, root):
    parts[name] = ET.tostring(root, encoding="UTF-8", xml_declaration=True, standalone=True)


def pack(parts):
    out = BytesIO()
    with ZipFile(out, "w", compression=ZIP_DEFLATED) as archive:
        for name, data in parts.items():
            archive.writestr(name, data)
    return out.getvalue()


def settings_part(parts, rels, types):
    for r in rels:
        if r.get("Type") == OFFICE + "/settings":
            if r.get("TargetMode") == "External":
                raise ValueError("external settings unsupported")
            return resolve(RELS, r.get("Target"))
    if SETTINGS not in parts:
        save_xml(parts, SETTINGS, ET.Element(tag("w:settings"), nsmap={"w": NS["w"]}))
    add_relation(rels, "settings", "settings.xml")
    ensure_type(types, SETTINGS, SETTINGS_TYPE)
    return SETTINGS


def no_compression(parts, name):
    root = parse(parts[name])
    if root.tag != tag("w:settings"):
        raise ValueError("invalid settings root")
    flags = root.findall("w:doNotAutoCompressPictures", NS)
    if flags:
        flag = flags[0]
        for duplicate in flags[1:]:
            root.remove(duplicate)
    else:
        flag = ET.Element(tag("w:doNotAutoCompressPictures"))
        # CT_Settings has a fixed element sequence.
        tail = {
            "forceUpgrade",
            "captions",
            "readModeInkLockDown",
            "smartTagType",
            "schemaLibrary",
            "shapeDefaults",
            "doNotEmbedSmartTags",
            "decimalSymbol",
            "listSeparator",
            "AlternateContent",
        }
        for i, child in enumerate(root):
            if isinstance(child.tag, str) and ET.QName(child).localname in tail:
                root.insert(i, flag)
                break
        else:
            root.append(flag)
    flag.set(tag("w:val"), "1")
    save_xml(parts, name, root)
