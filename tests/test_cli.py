import json
import os
import subprocess
import sys
from pathlib import Path

from inkvector.cli import main


def test_entrypoint():
    env = os.environ.copy()
    env["PYTHONUTF8"] = "1"
    env["PYTHONPATH"] = str(Path(__file__).resolve().parents[1] / "src")
    run = subprocess.run(
        [sys.executable, "-m", "inkvector", "--help"], env=env, capture_output=True
    )
    assert run.returncode == 0 and b"extract" in run.stdout


def test_pipeline(tmp_path, sample, form, capsys):
    assert (
        main(
            [
                "extract",
                str(sample),
                "-o",
                str(tmp_path),
                "--remove-red-stamp",
                "--remove-hline",
                "--ppi",
                "570",
            ]
        )
        == 0
    )
    png, svg = capsys.readouterr().out.splitlines()
    output = str(tmp_path / "placed.docx")
    assert (
        main(
            [
                "embed",
                str(form),
                "--sig-png",
                png,
                "--sig-svg",
                svg,
                "-o",
                output,
                "--occurrence",
                "2",
                "--x-mm",
                "11",
                "--y-mm",
                "-1",
            ]
        )
        == 0
    )
    capsys.readouterr()
    for path, kind in [(png, "png"), (svg, "svg"), (output, "docx")]:
        assert main(["verify", path]) == 0
        assert json.loads(capsys.readouterr().out)["format"] == kind


def test_error_messages(tmp_path, capsys):
    for ext in ("png", "svg", "docx", "txt"):
        path = tmp_path / f"broken.{ext}"
        path.write_bytes(b"broken")
        assert main(["verify", str(path)]) == 1
        err = capsys.readouterr().err
        assert "inkvector:" in err and "Traceback" not in err
