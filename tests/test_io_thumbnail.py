import pytest

from openforge.data import io


@pytest.fixture
def stubbed(tmp_path, monkeypatch):
    def fake_stl_thumb(src, dst, *args):
        open(dst, "wb").close()

    sprite = tmp_path / "sprite.png"

    def fake_sprite_sheet(stl_path):
        sprite.write_bytes(b"")
        return str(sprite), {"grid_rows": 2}

    monkeypatch.setattr(io.sh, "stl_thumb", fake_stl_thumb, raising=False)
    monkeypatch.setattr(io, "create_sprite_sheet", fake_sprite_sheet)
    monkeypatch.setattr(io, "upload_file", lambda *a, **k: "key")
    stl = tmp_path / "rough_stone#floor.1x1.openforge.stl"
    stl.write_bytes(b"")
    return stl, sprite


@pytest.mark.parametrize("use_sprites", [True, False])
def test_upload_leaves_sidecar_thumb_beside_stl(stubbed, use_sprites):
    stl, sprite = stubbed
    io.create_and_upload_thumbnail(
        {"md5": "abc"},
        str(stl),
        None,
        set(),
        {"FILE_DOMAIN": "https://x"},
        use_sprites=use_sprites,
    )
    assert (stl.parent / "rough_stone#floor.1x1.openforge-thumb.png").exists()
    assert not sprite.exists()
