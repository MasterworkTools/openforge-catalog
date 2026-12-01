import hashlib
import json
from unittest.mock import MagicMock, patch

import yaml

from openforge.data.incremental import IncrementalScanner, parse_files_incremental

CONTENT = b"solid test\nendsolid"


def _library(tmp_path):
    floors = tmp_path / "tiles" / "dungeon_stone" / "floors"
    floors.mkdir(parents=True)
    (floors / "test.stl").write_bytes(CONTENT)
    (floors / "metadata.yaml").write_text(
        yaml.dump(
            {
                "test.stl": {
                    "auto": False,
                    "tags": ["shape|floor", "size|width|1", "size|depth|1"],
                }
            }
        )
    )
    image = {"image_name": "thumbnail", "image_url": "https://x/sprites/old.png"}
    fixture = tmp_path / "fixture.json"
    fixture.write_text(
        json.dumps(
            [
                {
                    "type": "model",
                    "file_metadata": {
                        "full_name": "tiles/dungeon_stone/floors/test.stl",
                        "file": "test.stl",
                        "md5": hashlib.md5(CONTENT).hexdigest(),
                        "size": len(CONTENT),
                        "file_modified_at": "2021-01-29T10:18:16.709604",
                    },
                    "tags": ["shape|floor", "size|width|1", "size|depth|1"],
                    "config": {},
                    "images": [image],
                }
            ]
        )
    )
    return fixture, image


def test_upload_scan_skips_render_for_same_content_new_mtime(tmp_path):
    fixture, image = _library(tmp_path)
    render = MagicMock()

    with (
        patch("openforge.data.incremental.get_s3_client"),
        patch("openforge.data.incremental.upload_file", return_value="models/k"),
        patch("openforge.data.incremental.create_and_upload_thumbnail", render),
    ):
        results = parse_files_incremental(
            str(tmp_path),
            ["tiles/dungeon_stone/floors/test.stl"],
            IncrementalScanner(str(fixture)),
            verbose=False,
            upload=True,
            config={"FILE_DOMAIN": "https://x"},
            dry_run=True,
            incremental=False,
        )

    render.assert_not_called()
    live = [r for r in results if not r.get("deprecated")]
    assert len(live) == 1
    assert live[0]["images"] == [image]
