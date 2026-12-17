import numpy as np
import pytest
from PIL import Image, ImageDraw
from scipy import ndimage as ndi

from inkvector import extract, verify
from inkvector.ink import load_rgb, soft_alpha
from inkvector.lines import remove_lines
from tools.benchmark import measure
from tools.synthetic import pen


def test_pure_black_continuous_and_sized(pair):
    png, svg = pair
    with Image.open(png) as image:
        assert image.mode == "RGBA"
        assert image.height == round(9 * 600 / 25.4)
        assert image.info["dpi"] == pytest.approx((600, 600), abs=0.02)
        pixels = np.asarray(image)
        assert not pixels[:, :, :3].any()
        alpha = pixels[:, :, 3]
        assert len(np.unique(alpha)) > 150 and alpha.max() == 255
        assert not alpha[:, [0, -1]].any()
        assert not alpha[[0, -1]].any()
    assert verify(png)["width"] == verify(svg)["width"]


def test_exif_rotation_and_metadata(tmp_path):
    rotated = Image.new("RGB", (100, 150), "white")
    ImageDraw.Draw(rotated).line((50, 24, 50, 125), fill="black", width=9)
    exif = Image.Exif()
    exif[274] = 6
    exif[270] = "discard-me"
    path = tmp_path / "oriented.jpg"
    rotated.save(path, exif=exif, quality=95)
    assert load_rgb(path).shape == (100, 150, 3)
    png, svg = extract(path, tmp_path, ppi=570, height_mm=8)
    with Image.open(png) as image:
        assert image.width > image.height
        assert image.height == round(8 * 570 / 25.4)
        assert not image.getexif()
    assert b"discard-me" not in svg.read_bytes()


def test_transparent_source_and_small_speck(tmp_path):
    im = Image.new("RGBA", (150, 100))
    draw = ImageDraw.Draw(im)
    draw.rectangle((60, 20, 70, 80), fill="black")
    draw.point((120, 10), fill="black")
    im.save(tmp_path / "stroke.png")
    png, _ = extract(tmp_path / "stroke.png", tmp_path)
    assert verify(png)["width"] < 50


@pytest.mark.parametrize("color", [(231, 51, 32), (148, 32, 45), (96, 8, 12)])
def test_red_removal_protects_dark_crossings(color):
    rgb = np.full((100, 200, 3), 240)
    rgb[10:90, 56:65] = color
    rgb[45:56, :] = (32, 10, 9)
    before = soft_alpha(rgb)
    clean = soft_alpha(rgb, remove_red_stamp=True)
    assert before[20, 60] > 0.25 and clean[20, 60] < 0.05
    assert clean[50, 60] > 0.99


@pytest.mark.parametrize("rise", [-9, 0, 7])
def test_two_crossings_stay_connected(rise):
    y, x = np.mgrid[:124, :240]
    mask = abs(x - (36 + 1.3 * y)) < 4
    lines = (abs(y - 30 - rise * x / 240) <= 1.5) | (abs(y - 90) <= 2)
    alpha = (mask | lines).astype(float)
    remove_lines(alpha)
    assert ndi.label(alpha > 0.5)[1] == 1
    assert np.mean(alpha[mask] > 0.5) > 0.98
    assert not alpha[:, :24].any()


def test_short_flourish_is_preserved():
    arr = np.zeros((96, 210))
    arr[45:49, 12:118] = 1
    copy = arr.copy()
    remove_lines(arr)
    np.testing.assert_array_equal(copy, arr)


def test_demo_crossing_quality(sample):
    truth = np.asarray(pen()) / 255
    alpha = soft_alpha(load_rgb(sample), remove_red_stamp=True)
    remove_lines(alpha)
    y, x = np.indices(alpha.shape)
    band = abs(y - 203 + x * 0.017) < 3
    assert np.mean(alpha[band & (truth > 0.8)] > 0.5) > 0.96
    assert np.mean(alpha[band & (truth < 0.1)] > 0.5) < 0.01


def test_benchmark_regression():
    scores = measure()
    assert scores["Inkvector"][1] < 0.12
    assert np.all(scores["Inkvector"] < scores["Sauvola"])
    assert np.all(scores["Inkvector"] < scores["Otsu"])


@pytest.mark.parametrize(
    "kwargs", [{"ppi": 0}, {"height_mm": -2}, {"ppi": 1}, {"height_mm": float("nan")}]
)
def test_bad_scale(sample, tmp_path, kwargs):
    with pytest.raises(ValueError):
        extract(sample, tmp_path, **kwargs)


def test_empty_and_existing_output(tmp_path):
    blank = tmp_path / "paper.png"
    Image.new("RGB", (80, 80), "white").save(blank)
    with pytest.raises(ValueError, match="no usable strokes"):
        extract(blank, tmp_path)
    svg = tmp_path / "signature.svg"
    svg.write_bytes(b"keep")
    with pytest.raises(FileExistsError):
        extract(blank, tmp_path)
    assert svg.read_bytes() == b"keep"
    assert not (tmp_path / "signature.png").exists()
