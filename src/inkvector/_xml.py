from lxml import etree as ET


def parse(data: bytes):
    parser = ET.XMLParser(resolve_entities=False, no_network=True, load_dtd=False)
    root = ET.fromstring(data, parser)
    if root.getroottree().docinfo.doctype:
        raise ValueError("DTD declarations are unsupported")
    return root
