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

    uploads = []

    def fake_upload(file_metadata, path, s3_client, folder, *args):
        uploads.append((path, folder))
        return f"{folder}/key"

    monkeypatch.setattr(io.sh, "stl_thumb", fake_stl_thumb, raising=False)
    monkeypatch.setattr(io, "create_sprite_sheet", fake_sprite_sheet)
    monkeypatch.setattr(io, "upload_file", fake_upload)
    stl = tmp_path / "rough_stone#floor.1x1.openforge.stl"
    stl.write_bytes(b"")
    return stl, sprite, uploads


def _run(stl, use_sprites):
    return io.create_and_upload_thumbnail(
        {"md5": "abc"},
        str(stl),
        None,
        set(),
        {"FILE_DOMAIN": "https://x"},
        use_sprites=use_sprites,
    )


@pytest.mark.parametrize(
    "use_sprites,folder", [(True, "sprites"), (False, "thumbnails")]
)
def test_upload_leaves_sidecar_thumb_beside_stl(stubbed, use_sprites, folder):
    stl, sprite, uploads = stubbed
    sidecar = stl.parent / "rough_stone#floor.1x1.openforge-thumb.png"

    image = _run(stl, use_sprites)

    assert sidecar.exists()
    assert not sprite.exists()
    uploaded = str(sprite) if use_sprites else str(sidecar)
    assert uploads == [(uploaded, folder)]
    assert image["image_url"] == f"https://x/{folder}/key"


def test_sidecar_failure_still_uploads_sprite(stubbed, monkeypatch, capsys):
    stl, sprite, uploads = stubbed

    def broken_stl_thumb(*args):
        raise RuntimeError("no display")

    monkeypatch.setattr(io.sh, "stl_thumb", broken_stl_thumb, raising=False)

    image = _run(stl, use_sprites=True)

    assert image["image_url"] == "https://x/sprites/key"
    assert "sidecar thumbnail failed" in capsys.readouterr().err
