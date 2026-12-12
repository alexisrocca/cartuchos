from pathlib import Path

import pytest
from PIL import Image

from cartridges import covers

from conftest import shared


def image(mode: str = "RGB") -> Image.Image:
    return Image.new(mode, (30, 45), (200, 30, 30, 128) if mode == "RGBA" else (200, 30, 30))


def compression(path: Path) -> str:
    with Image.open(path) as opened:
        return opened.info.get("compression")


def test_opaque_covers_are_jpeg_tiff(tmp_path: Path):
    covers.write_static(image(), tmp_path / "a.tiff")
    assert compression(tmp_path / "a.tiff") == "jpeg"


@pytest.mark.parametrize("mode,high_quality", [("RGBA", False), ("RGB", True)])
def test_transparent_or_high_quality_covers_are_lossless(tmp_path: Path, mode: str, high_quality: bool):
    covers.write_static(image(mode), tmp_path / "a.tiff", high_quality)
    assert compression(tmp_path / "a.tiff") == "tiff_adobe_deflate"


def test_save_find_and_delete(tmp_path: Path):
    static, animated = tmp_path / "x.tiff", tmp_path / "x.gif"
    covers.write_static(image(), static)
    image().save(animated)

    covers.save("steam_1", static)
    assert covers.find("steam_1") == shared.covers_dir / "steam_1.tiff"
    covers.save("steam_1", animated)
    assert covers.find("steam_1") == shared.covers_dir / "steam_1.gif"
    assert not (shared.covers_dir / "steam_1.tiff").exists()  # one cover per game
    assert not list(shared.covers_dir.glob(".*"))  # no temporary files left

    covers.save("steam_1", None)
    assert covers.find("steam_1") is None


def test_webp_covers_are_rewritten(tmp_path: Path):
    shared.covers_dir.mkdir(parents=True)
    webp = shared.covers_dir / "steam_1.tiff"
    try:
        image().save(webp, format="TIFF", compression="webp")
    except (OSError, ValueError):
        pytest.skip("this libtiff writes no WebP")
    covers.write_static(image(), shared.covers_dir / "steam_2.tiff")

    assert covers.is_webp_tiff(webp)
    assert covers.migrate_webp_covers() == 1
    assert compression(webp) == "jpeg"
    assert covers.migrate_webp_covers() == 0
    assert sorted(path.name for path in shared.covers_dir.iterdir()) == ["steam_1.tiff", "steam_2.tiff"]


def test_is_stretchable():
    cover = covers.ImageSize(300, 450)
    assert covers.is_stretchable(covers.ImageSize(600, 900), cover)
    assert covers.is_stretchable(covers.ImageSize(600, 850), cover)  # a bit wide: stretched
    assert not covers.is_stretchable(covers.ImageSize(920, 430), cover)  # landscape: composited
