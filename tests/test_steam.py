from pathlib import Path

import pytest

from cartridges.importer.steam_source import local_cover
from cartridges.utils.steam import SteamFileHelper, SteamInvalidManifestError, library_folders, unescape_vdf

LIBRARY_FOLDERS = r'''"libraryfolders"
{
	"0"
	{
		"path"		"/home/user/.local/share/Steam"
		"label"		""
	}
	"1"
	{
		"path"		"D:\\Games\\Steam \"Fast\""
	}
}
'''


def test_library_folders_unescapes_windows_paths():
    assert library_folders(LIBRARY_FOLDERS) == ["/home/user/.local/share/Steam", 'D:\\Games\\Steam "Fast"']


def test_unescape_vdf():
    assert unescape_vdf(r"C:\\a\"b") == 'C:\\a"b'


@pytest.mark.parametrize("newline", ["\n", "\r\n"])
def test_manifest(tmp_path: Path, newline: str):
    manifest = tmp_path / "appmanifest_70.acf"
    manifest.write_text(newline.join(['"AppState"', "{", '\t"appid"\t\t"70"', '\t"name"\t\t"Half-Life"',
                                      '\t"StateFlags"\t\t"4"', "}", ""]), newline="")
    data = SteamFileHelper().get_manifest_data(manifest)
    assert data == {"name": "Half-Life", "appid": "70", "stateflags": "4"}


def test_manifest_without_name_is_invalid(tmp_path: Path):
    manifest = tmp_path / "appmanifest_70.acf"
    manifest.write_text('"AppState" { "appid" "70" "StateFlags" "4" }')
    with pytest.raises(SteamInvalidManifestError):
        SteamFileHelper().get_manifest_data(manifest)


@pytest.mark.parametrize("relative", ["70/library_600x900.jpg", "70/abc123/library_600x900.jpg",
                                      "70_library_600x900.jpg"])
def test_local_cover_in_every_layout(tmp_path: Path, relative: str):
    cover = tmp_path / relative
    cover.parent.mkdir(parents=True, exist_ok=True)
    cover.write_bytes(b"jpg")
    assert local_cover(tmp_path, "70") == cover


def test_no_local_cover(tmp_path: Path):
    assert local_cover(tmp_path, "70") is None
