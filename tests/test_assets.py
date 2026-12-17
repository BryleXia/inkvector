import pytest
from lxml import etree as ET
from PIL import Image, ImageDraw

from inkvector import verify
from inkvector.assets import check_pair, check_svg, vectorize


def test_layers_and_holes():
    alpha = Image.new("L", (70, 70))
    draw = ImageDraw.Draw(alpha)
    draw.ellipse((5, 5, 65, 65), fill=255)
    draw.ellipse((18, 18, 52, 52), fill=0)
    alpha.putpixel((2, 2), 212)  # tiny high-level contour collapses after rounding
    svg = vectorize(alpha)
    assert check_svg(svg) == (70, 70)
    root = ET.fromstring(svg)
    assert [float(node.get("fill-opacity")) for node in root] == [0.24, 0.33, 0.49, 1.0]
    for node in root:
        assert node.get("fill-rule") == "evenodd" and node.get("fill") == "#000000"
        assert node.get("d").count("Z") == node.get("d").count("M") >= 2


def test_hidden_color_rejected(tmp_path, pair):
    path = tmp_path / "modified.png"
    with Image.open(pair[0]) as image:
        image.putpixel((0, 0), (0, 1, 0, 0))
        image.save(path)
    with pytest.raises(ValueError, match="RGB"):
        verify(path)


@pytest.mark.parametrize(
    "mutation", ["paint", "open", "flat", "script", "bounds", "layers", "dtd"]
)
def test_bad_svg(pair, mutation):
    root = ET.fromstring(pair[1].read_bytes())
    if mutation == "paint":
        root[0].set("fill", "#010101")
    elif mutation == "open":
        root[0].set("d", "M1,1 3,3 4,2")
    elif mutation == "flat":
        root[0].set("d", "M1,1 2,2 3,3Z")
    elif mutation == "bounds":
        root[0].set("d", "M1,1 2,2 3,9999Z")
    elif mutation == "script":
        ET.SubElement(root[0], "script")
    elif mutation == "layers":
        root.remove(root[0])
    data = ET.tostring(root)
    if mutation == "dtd":
        data = b"<!DOCTYPE svg>" + data
    with pytest.raises(ValueError):
        check_svg(data)


def test_wrong_pair_even_if_same_dimensions(pair):
    with Image.open(pair[0]) as im:
        alpha = Image.new("L", im.size)
    ImageDraw.Draw(alpha).rectangle((10, 10, 25, 25), fill=255)
    with pytest.raises(ValueError, match="same extraction"):
        check_pair(pair[0].read_bytes(), vectorize(alpha))
