import pytest
from docx import Document
from docx.shared import Mm

from inkvector import embed, extract
from tools.synthetic import photo


@pytest.fixture(scope="session")
def sample(tmp_path_factory):
    path = tmp_path_factory.mktemp("input") / "paper.png"
    photo().save(path)
    return path


@pytest.fixture(scope="session")
def pair(sample, tmp_path_factory):
    return extract(
        sample, tmp_path_factory.mktemp("pair"), remove_red_stamp=True, remove_hline=True
    )


@pytest.fixture
def form(tmp_path, pair):
    document = Document()
    document.add_paragraph("签字")
    table = document.add_table(1, 2)
    table.cell(0, 0).paragraphs[0].add_run().add_picture(str(pair[0]), width=Mm(10))
    p = table.cell(0, 1).paragraphs[0]
    p.add_run("签 ").bold = True
    p.add_run("字").italic = True
    path = tmp_path / "form.docx"
    document.save(path)
    return path


@pytest.fixture
def signed(tmp_path, form, pair):
    return embed(form, *pair, tmp_path / "output.docx", occurrence=2, x_mm=14, y_mm=-2)
