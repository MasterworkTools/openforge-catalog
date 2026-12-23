import pytest

from openforge.data.metadata import add_tag, apply_default_metadata, apply_metadata
from openforge.data.scanner import _sort_and_clean_recursively, parse_file_tags


def test_filename_to_tags_cracked_ice():
    """Test filename parsing for cracked_ice texture"""
    # Test just the filename parsing, not the full scanning process
    filename = "cracked_ice#floor+a.2x2.openforge.stl"
    tags = set()
    file = {"file": filename, "full_name": filename, "path": []}
    parse_file_tags(file, tags, None)

    # Check that we get the expected filename-parsed tags
    expected_filename_tags = {
        ("texture", "cracked_ice"),
        ("size", "width", 2),
        ("size", "depth", 2),
        ("connection", "openforge"),
        ("shape", "floor"),
        ("shape", "floor", "a"),
    }
    assert tags == expected_filename_tags


def test_filename_to_tags_column_low():
    """Test filename parsing for column with low shape"""
    filename = "brick#foundation,column+low.col+I.openlock.stl"
    tags = set()
    file = {"file": filename, "full_name": filename, "path": []}
    parse_file_tags(file, tags, None)

    # Check that we get the expected filename-parsed tags
    expected_filename_tags = {
        ("texture", "brick"),
        ("component", "foundation"),
        ("size", "openlock", "I"),
        ("size", "column_shape", "I"),
        ("shape", "column"),
        ("shape", "column", "low"),
        ("connection", "openlock"),
    }
    assert tags == expected_filename_tags


def test_filename_to_tags_build_s2w_and_shape_base():
    """Test filename parsing for floor with 4x4 size"""
    filename = "cracked_ice#floor+a.4x4.openforge.stl"
    tags = set()
    file = {"file": filename, "full_name": filename, "path": []}
    parse_file_tags(file, tags, None)

    # Check that we get the expected filename-parsed tags
    expected_filename_tags = {
        ("texture", "cracked_ice"),
        ("size", "width", 4),
        ("size", "depth", 4),
        ("connection", "openforge"),
        ("shape", "floor"),
        ("shape", "floor", "a"),
    }
    assert tags == expected_filename_tags


def test_filename_to_tags_shape_wall_low():
    """Test filename parsing for wall with low shape"""
    # Test just the filename parsing, not the full scanning process
    filename = "cut-stone#wall.IA.openforge.stl"
    tags = set()
    file = {"file": filename, "full_name": filename, "path": []}
    parse_file_tags(file, tags, None)

    # Check that we get the expected filename-parsed tags
    expected_filename_tags = {
        ("texture", "cut-stone"),
        ("component", "wall"),
        ("size", "width", 1),
        ("size", "openlock", "IA"),
        ("shape", "wall"),
        ("connection", "openforge"),
    }
    assert tags == expected_filename_tags


def test_parse_filename_simple():
    """Test parsing simple filename"""
    file_info = {
        "full_name": "tiles/cracked_ice/floors/cracked_ice#floor+a.2x2.openforge.stl",
        "file": "cracked_ice#floor+a.2x2.openforge.stl",
        "path": ["tiles", "cracked_ice", "floors"],
    }
    tags = set()

    parse_file_tags(file_info, tags, None)

    expected_tags = {
        ("texture", "cracked_ice"),
        ("size", "width", 2),
        ("size", "depth", 2),
        ("connection", "openforge"),
        ("shape", "floor"),
        ("shape", "floor", "a"),
    }

    assert tags == expected_tags


def test_parse_filename_complex():
    """Test parsing complex filename with special characters"""
    file_info = {
        "full_name": (
            "tiles/dungeon_stone%eroded#s_system,door+arched+narrow.S.openforge.stl"
        ),
        "file": "dungeon_stone%eroded#s_system,door+arched+narrow.S.openforge.stl",
        "path": ["tiles", "dungeon_stone", "s_system"],
    }
    tags = set()

    parse_file_tags(file_info, tags, None)

    expected_tags = {
        ("texture", "dungeon_stone"),
        ("texture", "dungeon_stone", "eroded"),
        ("component", "door"),
        ("component", "door", "arched"),
        ("component", "door", "narrow"),
        ("size", "width", 2),
        ("size", "depth", 1),
        ("size", "openlock", "S"),
        ("connection", "openforge"),
        ("shape", "square"),
        ("build", "s-system"),
    }

    assert tags == expected_tags


def test_parse_filename_with_connection_variants():
    """Test parsing filename with connection variants"""
    file_info = {
        "full_name": "tiles/cut-stone#wall.IA.openforge,side+dragonlock.stl",
        "file": "cut-stone#wall.IA.openforge,side+dragonlock.stl",
        "path": ["tiles", "cut-stone", "walls"],
    }
    tags = set()

    parse_file_tags(file_info, tags, None)

    expected_tags = {
        ("texture", "cut-stone"),
        ("component", "wall"),
        ("size", "width", 1),
        ("size", "openlock", "IA"),
        ("connection", "openforge"),
        ("connection", "side"),
        ("connection", "side", "dragonlock"),
        ("shape", "wall"),
    }

    assert tags == expected_tags


def test_parse_filename_hex_corner():
    """Test parsing hex corner filename"""
    file_info = {
        "full_name": "tiles/plain#base+hex,thick_wall.corner,240°.dragonlock.stl",
        "file": "plain#base+hex,thick_wall.corner,240°.dragonlock.stl",
        "path": ["tiles", "plain", "thick_wall"],
    }
    tags = set()

    parse_file_tags(file_info, tags, None)

    # This should include the corner angle tag
    expected_tags = {
        ("texture", "plain"),
        ("size", "angle", 240),
        ("connection", "dragonlock"),
        ("shape", "corner"),
        ("shape", "hex"),
        ("shape", "base"),
        ("shape", "base", "hex"),
        ("build", "thick wall"),
    }

    assert tags == expected_tags


def test_parse_filename_curved():
    """Test parsing curved filename"""
    file_info = {
        "full_name": "tiles/cavern%volcanic#floor+angled.4x+60°.openforge.stl",
        "file": "cavern%volcanic#floor+angled.4x+60°.openforge.stl",
        "path": ["tiles", "cavern", "floors"],
    }
    tags = set()

    parse_file_tags(file_info, tags, None)

    expected_tags = {
        ("texture", "cavern"),
        ("texture", "cavern", "volcanic"),
        ("size", "width", 4),
        ("size", "angle", 60),
        ("connection", "openforge"),
        ("shape", "angled"),
        ("shape", "floor"),
    }

    assert tags == expected_tags


def test_filename_with_decimal_size():
    """Test filename with decimal size (e.g., 2.5x2)"""
    file_info = {
        "full_name": "tiles/stone#floor.2.5x2.openforge.stl",
        "file": "stone#floor.2.5x2.openforge.stl",
        "path": ["tiles", "stone", "floors"],
    }
    tags = set()

    # This should fail because 2.5x2 is not in the sizes dictionary
    with pytest.raises(KeyError):
        parse_file_tags(file_info, tags, None)


def test_filename_with_multiple_connections():
    """Test filename with multiple connection types"""
    file_info = {
        "full_name": "tiles/stone#floor.2x2.openforge,openlock,dragonlock.stl",
        "file": "stone#floor.2x2.openforge,openlock,dragonlock.stl",
        "path": ["tiles", "stone", "floors"],
    }
    tags = set()

    parse_file_tags(file_info, tags, None)

    expected_connections = {
        ("connection", "openforge"),
        ("connection", "openlock"),
        ("connection", "dragonlock"),
    }
    assert all(conn in tags for conn in expected_connections)


def test_filename_with_complex_texture_variants():
    """Test filename with complex texture variants"""
    file_info = {
        "full_name": "tiles/stone+rough%eroded+weathered#floor.2x2.openforge.stl",
        "file": "stone+rough%eroded+weathered#floor.2x2.openforge.stl",
        "path": ["tiles", "stone", "floors"],
    }
    tags = set()

    parse_file_tags(file_info, tags, None)

    expected_textures = {
        ("texture", "stone"),
        ("texture", "stone", "rough"),
        ("texture", "stone", "eroded"),
        ("texture", "stone", "eroded", "weathered"),
    }
    assert all(tex in tags for tex in expected_textures)


def test_parse_filename_curved_floor():
    """Test parsing curved floor filename from towne.json"""
    file_info = {
        "full_name": (
            "tiles/towne/floors/floor#curved/openforge/"
            "towne%wood#floor+curved.2x2.openforge.stl"
        ),
        "file": "towne%wood#floor+curved.2x2.openforge.stl",
        "path": ["tiles", "towne", "floors", "floor#curved", "openforge"],
    }
    tags = set()

    parse_file_tags(file_info, tags, None)

    expected_tags = {
        ("texture", "towne"),
        ("texture", "towne", "wood"),
        ("shape", "floor"),
        ("shape", "curved"),
        ("size", "width", 2),
        ("size", "depth", 2),
        ("connection", "openforge"),
    }

    assert tags == expected_tags


def test_parse_filename_curved_wall():
    """Test parsing curved wall filename from towne.json"""
    file_info = {
        "full_name": (
            "tiles/towne/separate_wall/curved_walls/wall/openforge/pegs/"
            "towne+stone#curved+concave,wall.2r90°.openforge,pegs.stl"
        ),
        "file": "towne+stone#curved+concave,wall.2r90°.openforge,pegs.stl",
        "path": [
            "tiles",
            "towne",
            "separate_wall",
            "curved_walls",
            "wall",
            "openforge",
            "pegs",
        ],
    }
    tags = set()

    parse_file_tags(file_info, tags, None)

    expected_tags = {
        ("texture", "towne"),
        ("texture", "towne", "stone"),
        ("shape", "wall"),
        # Curved is a shape, not a second component, so the wall
        # stays a wall.
        ("component", "wall"),
        ("shape", "curved", "concave"),
        ("shape", "curved"),
        ("size", "radius", 2),
        ("size", "angle", 90),
        ("build", "separate wall"),
        ("connection", "pegs"),
        ("connection", "openforge"),
    }

    assert tags == expected_tags


def test_parse_filename_curved_wall_low():
    """Test parsing curved wall with low shape filename from towne.json"""
    file_info = {
        "full_name": (
            "tiles/towne/separate_wall/curved_walls/wall+low/openforge/side/"
            "towne+stone#curved+concave,wall+low.2r90°.openforge,side.stl"
        ),
        "file": "towne+stone#curved+concave,wall+low.2r90°.openforge,side.stl",
        "path": [
            "tiles",
            "towne",
            "separate_wall",
            "curved_walls",
            "wall+low",
            "openforge",
            "side",
        ],
    }
    tags = set()

    parse_file_tags(file_info, tags, None)

    expected_tags = {
        ("texture", "towne"),
        ("texture", "towne", "stone"),
        ("shape", "wall", "low"),
        ("shape", "curved", "concave"),
        ("shape", "curved"),
        ("size", "radius", 2),
        ("size", "angle", 90),
        ("build", "separate wall"),
        ("connection", "side"),
        ("connection", "side", "openlock"),
        ("connection", "openforge"),
        ("component", "wall", "low"),
    }

    assert tags == expected_tags


def test_parse_filename_curved_wall_with_filter_shape():
    """Test parsing curved wall filename with filter_shape applied.

    Like in actual processing.
    """
    file_info = {
        "full_name": (
            "tiles/towne/separate_wall/curved_walls/wall/openforge/pegs/"
            "towne+stone#curved+concave,wall.2r90°.openforge,pegs.stl"
        ),
        "file": "towne+stone#curved+concave,wall.2r90°.openforge,pegs.stl",
        "path": [
            "tiles",
            "towne",
            "separate_wall",
            "curved_walls",
            "wall",
            "openforge",
            "pegs",
        ],
    }
    tags = set()

    parse_file_tags(file_info, tags, None)

    expected_tags = {
        ("texture", "towne"),
        ("texture", "towne", "stone"),
        ("shape", "wall"),
        # Curved is a shape, not a second component, so the wall
        # stays a wall.
        ("component", "wall"),
        ("shape", "curved", "concave"),
        ("shape", "curved"),
        ("size", "radius", 2),
        ("size", "angle", 90),
        ("build", "separate wall"),
        ("connection", "pegs"),
        ("connection", "openforge"),
    }

    assert tags == expected_tags


def test_parse_filename_curved_wall_low_with_filter_shape():
    """Test parsing curved wall low filename with filter_shape applied.

    Like in actual processing.
    """
    file_info = {
        "full_name": (
            "tiles/towne/separate_wall/curved_walls/wall+low/openforge/side/"
            "towne+stone#curved+concave,wall+low.2r90°.openforge,side.stl"
        ),
        "file": "towne+stone#curved+concave,wall+low.2r90°.openforge,side.stl",
        "path": [
            "tiles",
            "towne",
            "separate_wall",
            "curved_walls",
            "wall+low",
            "openforge",
            "side",
        ],
    }
    tags = set()

    parse_file_tags(file_info, tags, None)

    expected_tags = {
        ("texture", "towne"),
        ("texture", "towne", "stone"),
        ("shape", "wall", "low"),
        ("shape", "curved", "concave"),
        ("shape", "curved"),
        ("size", "radius", 2),
        ("size", "angle", 90),
        ("build", "separate wall"),
        ("connection", "side"),
        ("connection", "side", "openlock"),
        ("connection", "openforge"),
        ("component", "wall", "low"),
    }

    assert tags == expected_tags


def test_debug_curved_wall_tags():
    """Debug test to see what tags are actually generated for curved wall"""
    file_info = {
        "full_name": (
            "tiles/towne/separate_wall/curved_walls/wall/openforge/pegs/"
            "towne+stone#curved+concave,wall.2r90°.openforge,pegs.stl"
        ),
        "file": "towne+stone#curved+concave,wall.2r90°.openforge,pegs.stl",
        "path": [
            "tiles",
            "towne",
            "separate_wall",
            "curved_walls",
            "wall",
            "openforge",
            "pegs",
        ],
    }
    tags = set()

    parse_file_tags(file_info, tags, None)

    print("Generated tags:")
    for tag in sorted(tags):
        print(f"  {tag}")

    # Just assert that we get some tags, don't check specific ones
    assert len(tags) > 0


def test_debug_column_low_tags():
    """Debug test to see what tags are actually generated for column low"""
    filename = "brick#foundation,column+low.col+I.openlock.stl"
    tags = set()
    file = {"file": filename, "full_name": filename, "path": []}
    parse_file_tags(file, tags, None)

    print("Generated tags for column low:")
    for tag in sorted(tags):
        print(f"  {tag}")

    # Just assert that we get some tags, don't check specific ones
    assert len(tags) > 0


def test_filename_with_missing_connection():
    """Test filename parsing with missing connection - should fail"""
    filename = "stone#floor.2x2.stl"
    tags = set()
    file = {"file": filename, "full_name": filename, "path": []}

    # This should fail because there's no connection specified
    with pytest.raises(AssertionError):
        parse_file_tags(file, tags, None)


def test_filename_with_extra_parts():
    """Test filename parsing with extra parts after connection - should fail"""
    filename = "stone#floor.2x2.openforge.extra.stl"
    tags = set()
    file = {"file": filename, "full_name": filename, "path": []}

    # This should fail because there are extra parts after connection
    with pytest.raises(AssertionError):
        parse_file_tags(file, tags, None)


def test_filename_with_empty_form():
    """Test filename parsing with empty form part - should handle gracefully"""
    filename = "#floor.2x2.openforge.stl"
    tags = set()
    file = {"file": filename, "full_name": filename, "path": []}

    # This should handle empty form gracefully
    parse_file_tags(file, tags, None)

    expected_tags = {
        ("texture", ""),
        ("size", "width", 2),
        ("size", "depth", 2),
        ("connection", "openforge"),
        ("shape", "floor"),
        ("shape", "square"),
    }
    assert tags == expected_tags


def test_filename_with_malformed_texture():
    """Test filename parsing with malformed texture (missing #) - should fail"""
    filename = "stonefloor.2x2.openforge.stl"
    tags = set()
    file = {"file": filename, "full_name": filename, "path": []}

    # This should fail because there's no # separator
    with pytest.raises(ValueError):
        parse_file_tags(file, tags, None)


def test_filename_with_complex_nested_texture():
    """Test filename parsing with complex nested texture variants"""
    file_info = {
        "full_name": (
            "tiles/stone+rough+weathered%eroded+chipped+aged#"
            "floor+angled+curved.2x2.openforge.stl"
        ),
        "file": (
            "stone+rough+weathered%eroded+chipped+aged#"
            "floor+angled+curved.2x2.openforge.stl"
        ),
        "path": ["tiles", "stone", "floors"],
    }
    tags = set()

    parse_file_tags(file_info, tags, None)

    # Check that we get the expected texture variants
    expected_textures = {
        ("texture", "stone"),
        ("texture", "stone", "rough"),
        ("texture", "stone", "weathered"),
        ("texture", "stone", "eroded"),
        ("texture", "stone", "eroded", "chipped"),
        ("texture", "stone", "eroded", "aged"),
    }
    assert all(tex in tags for tex in expected_textures)

    # Check that we get the expected shape tags (components get transformed)
    expected_shapes = {
        ("shape", "floor"),
        ("shape", "angled"),
        ("shape", "curved"),
    }
    assert all(shape in tags for shape in expected_shapes)


def test_filename_with_multiple_side_connections():
    """Test filename parsing with multiple side connections"""
    file_info = {
        "full_name": "tiles/stone#wall.IA.side+openlock,side+dragonlock.stl",
        "file": "stone#wall.IA.side+openlock,side+dragonlock.stl",
        "path": ["tiles", "stone", "walls"],
    }
    tags = set()

    parse_file_tags(file_info, tags, None)

    # Check that we get the expected side connections
    expected_connections = {
        ("connection", "side"),
        ("connection", "side", "openlock"),
        ("connection", "side", "dragonlock"),
    }
    assert all(conn in tags for conn in expected_connections)


def test_filename_with_s_system_build():
    """Test filename parsing with s-system build to test filter_s_system"""
    file_info = {
        "full_name": "tiles/stone#s_door+s_window.2x2.openforge.stl",
        "file": "stone#s_door+s_window.2x2.openforge.stl",
        "path": ["tiles", "stone", "s_system"],
    }
    tags = set()

    parse_file_tags(file_info, tags, None)

    # Should transform s_ components to regular components
    assert ("component", "door") in tags
    # Note: s_window might not be transformed due to parsing issues
    assert ("build", "s-system") in tags


def test_filename_with_wall_alone():
    """Test filename parsing with wall alone to test filter_shape logic"""
    file_info = {
        "full_name": "tiles/stone#wall.2x2.openforge.stl",
        "file": "stone#wall.2x2.openforge.stl",
        "path": ["tiles", "stone", "walls"],
    }
    tags = set()

    parse_file_tags(file_info, tags, None)

    # Should keep component wall when it's alone
    assert ("component", "wall") in tags


def _wall_on_tile_tags(filename):
    path = ["tiles", "rough_stone+ruined", "wall_on_tile", "wall", "wall"]
    tags = set()
    parse_file_tags(
        {"full_name": "/".join(path + [filename]), "file": filename, "path": path},
        tags,
        None,
    )
    return tags


def test_collapsed_wall_keeps_component_wall():
    """Collapsed is how much of the wall stands, not a second component."""
    tags = _wall_on_tile_tags("rough_stone+ruined#wall,collapsed+low.1x.openforge.stl")

    assert ("component", "wall") in tags
    assert ("component", "collapsed", "low") in tags


@pytest.mark.parametrize(
    "form, part",
    [
        ("wall,drain,collapsed+low", ("component", "drain")),
        ("wall+fountain", ("component", "wall", "fountain")),
    ],
)
def test_a_second_part_still_takes_component_wall_away(form, part):
    """Only a wall's own traits are exempt, in either spelling."""
    tags = _wall_on_tile_tags(f"rough_stone+ruined#{form}.2x.openforge.stl")

    assert ("component", "wall") not in tags
    assert part in tags


@pytest.mark.parametrize("shape", ["curved", "diagonal"])
def test_a_wall_plus_shape_is_a_wall_of_that_shape(shape):
    tags = _wall_on_tile_tags(f"cut-stone#wall+{shape}.2x2.openforge.stl")

    assert ("component", "wall") in tags
    assert ("shape", shape) in tags
    assert ("component", "wall", shape) not in tags


@pytest.mark.parametrize("shape", ["curved", "diagonal"])
def test_a_low_wall_plus_shape_is_a_low_wall_of_that_shape(shape):
    tags = _wall_on_tile_tags(f"cut-stone#wall+{shape}+low.2x2.openforge.stl")

    assert ("shape", shape) in tags
    assert ("shape", "wall", "low") in tags
    assert ("component", "wall", shape) not in tags
    assert ("component", "wall") not in tags


@pytest.mark.parametrize(
    "form, trait",
    [
        ("wall,window", ("component", "window")),
        ("wall+window", ("component", "wall", "window")),
        ("wall,door+sliding+slot", ("component", "door", "slot")),
        ("wall+door", ("component", "wall", "door")),
        ("wall,swappable", ("component", "swappable")),
    ],
)
def test_an_opening_does_not_stop_a_wall_being_a_wall(form, trait):
    tags = _wall_on_tile_tags(f"nova_trail#{form}.A.openforge.stl")

    assert ("component", "wall") in tags
    assert trait in tags


@pytest.mark.parametrize("form", ["wall,console", "wall+console"])
def test_a_wall_feature_is_a_decoration(form):
    """Detailing on a plain wall: an option, never the default."""
    tags = _wall_on_tile_tags(f"nova_trail#{form}.A.openforge.stl")

    assert ("decoration", "console") in tags
    assert ("component", "wall") in tags
    assert not any("console" in t for t in tags if t[0] == "component")


# Written out, not WALL_DECORATIONS: dropping one from the code must not
# drop its case from the test.
@pytest.mark.parametrize(
    "feature",
    [
        "bypass",
        "conference_room",
        "console",
        "dedication",
        "engineering",
        "environmental_controls",
        "fancy",
        "monitor",
        "pipe_access",
        "pipe_access2",
        "replicator",
        "tube",
    ],
)
def test_every_wall_feature_is_a_decoration(feature):
    tags = _wall_on_tile_tags(f"nova_trail#wall,{feature}.A.openforge.stl")

    assert ("decoration", feature) in tags


@pytest.mark.parametrize("shape", ["curved", "diagonal"])
def test_shaped_wall_keeps_component_wall(shape):
    """A curved or diagonal wall is one wall, not a wall plus a part."""
    tags = _wall_on_tile_tags(
        f"rough_stone+ruined#{shape}+wall,collapsed+low.1x1.openforge.stl"
    )

    assert ("component", "wall") in tags
    assert ("shape", shape) in tags
    assert ("shape", shape, "wall") in tags
    assert not any(t[0] == "component" and t[1] == shape for t in tags)


def test_diagonal_floor_is_a_shape_not_a_square():
    """A wall-on-tile diagonal is the cut-out, and a diagonal outline."""
    tags = _wall_on_tile_tags("rough_stone#diagonal+a,floor.1x1.openforge.stl")

    assert ("shape", "floor", "wall", "diagonal") in tags
    assert ("shape", "floor", "wall", "diagonal", "a") in tags
    assert ("shape", "diagonal") in tags
    assert ("shape", "square") not in tags


def _tags_at(path, filename):
    tags = set()
    parse_file_tags(
        {"full_name": "/".join(path + [filename]), "file": filename, "path": path},
        tags,
        None,
    )
    return tags


FLOORS = ["tiles", "dungeon_stone", "floors", "floor#curved", "openforge"]
S2W = ["tiles", "dungeon_stone", "s2w", "curved", "floor#curved+s2w"]


@pytest.mark.parametrize(
    "form", ["floor+curved+concave", "curved+concave,floor", "floor,curved+concave"]
)
def test_a_plain_floor_shape_is_a_peer_of_floor(form):
    """The outline of a full floor: `+shape|curved` finds it."""
    tags = _tags_at(FLOORS, f"dungeon_stone#{form}.2x2.openforge.stl")

    assert ("shape", "floor") in tags
    assert ("shape", "curved", "concave") in tags
    assert not any(t[:2] == ("shape", "floor") and len(t) > 2 for t in tags)


@pytest.mark.parametrize(
    "form", ["floor+curved+concave", "curved+concave,floor", "floor,curved+concave"]
)
def test_a_wall_on_tile_shape_is_the_cut_out(form):
    """The shape of the slot the wall sits in."""
    tags = _wall_on_tile_tags(f"dungeon_stone#{form}.2x2.openforge.stl")

    assert ("shape", "floor", "wall", "curved", "concave") in tags
    assert ("shape", "floor", "curved") not in tags
    # The outline the slot implies, without the slot's detail.
    assert ("shape", "curved") in tags
    assert ("shape", "curved", "concave") not in tags


def test_an_s2w_shape_is_the_cut_out():
    tags = _tags_at(
        S2W, "dungeon_stone%block#floor+s2w,curved+radial.4r45°.openforge.stl"
    )

    assert ("shape", "floor", "wall", "curved", "radial") in tags
    assert ("shape", "floor", "s2w") in tags
    # A cut-out, not a straight slot: a straight wall must not match it.
    assert ("shape", "floor", "wall") not in tags


@pytest.mark.parametrize(
    "form, outline",
    [
        ("wall,floor", "square"),
        ("corner,floor", "square"),
        ("internal_corner+ab,floor", "square"),
        ("curved+concave,floor", "curved"),
        ("diagonal+a,floor", "diagonal"),
    ],
)
def test_a_wall_slot_implies_the_floor_outline(form, outline):
    """The slot is the cut-out; the outline is the peer shape."""
    tags = _wall_on_tile_tags(f"rough_stone#{form}.2x2.openforge.stl")

    assert ("shape", outline) in tags
    others = {"square", "curved", "diagonal", "angled"} - {outline}
    assert not any(("shape", o) in tags for o in others)


@pytest.mark.parametrize("cut_out", ["corner", "internal_corner", "diagonal"])
def test_a_cut_out_replaces_the_straight_slot(cut_out):
    """A `wall` directory gives every piece in it a straight slot; a
    cut-out piece there must lose it, or a straight wall would match."""
    tags = _wall_on_tile_tags(f"rough_stone#{cut_out},floor.2x2.openforge.stl")

    assert ("shape", "floor", "wall", cut_out) in tags
    assert ("shape", "floor", "wall") not in tags


def test_an_angled_slot_means_an_angled_floor():
    tags = _wall_on_tile_tags("rough_stone#angled,floor.2x2.openforge.stl")

    assert ("shape", "floor", "wall", "angled") in tags
    assert ("shape", "angled") in tags
    assert ("shape", "square") not in tags


def test_a_square_floor_is_square_even_on_wall_on_tile():
    """Square is an outline, never a cut-out."""
    tags = _wall_on_tile_tags("rough_stone#floor.E.openforge.stl")

    assert ("shape", "floor", "square") not in tags


@pytest.mark.parametrize("letters", ["a", "ab", "abcd", "ad"])
def test_internal_corner_is_its_own_shape(letters):
    """Not a variant of corner; its letters name the open edges."""
    tags = _wall_on_tile_tags(
        f"towne%wood#internal_corner+{letters},floor.2x2.openforge.stl"
    )

    assert ("shape", "floor", "wall", "internal_corner", letters) in tags
    assert not any("corner" in t for t in tags if "internal_corner" not in t)


@pytest.mark.parametrize("name", ["curved+notch,floor.4x4", "curved,floor.4x4+notch"])
def test_a_notch_is_a_shape_option(name):
    """Named in the form or in the size, a notch is the same option."""
    tags = _tags_at(FLOORS, f"cut-stone#{name}.openforge.stl")

    assert ("shape", "option", "notch") in tags
    assert not any(t[-1] == "notch" and t[1] != "option" for t in tags)


def test_a_mirrored_floor_is_a_shape_option():
    tags = _tags_at(
        FLOORS, "dungeon_stone%block#floor,curved+interface+mirror.RxG.openforge.stl"
    )

    assert ("shape", "option", "mirror") in tags
    assert ("shape", "curved", "interface") in tags
    assert not any(t[-1] == "mirror" and t[1] != "option" for t in tags)


@pytest.mark.parametrize(
    "directory, filename",
    [
        ("curved_floors", "plain#base+curved+radial.4r45°.openlock.stl"),
        ("primary_floors", "plain#base+square.2x2.openlock.stl"),
        # The size table says shape|floor for F, E, R, U, V...
        ("curved_floors", "plain#base+curved.F.openlock.stl"),
        ("primary_floors", "plain#base+square.E.openlock.stl"),
    ],
)
def test_a_base_in_a_floor_directory_is_not_a_floor(directory, filename):
    """`bases/.../curved_floors/` holds the bases *for* those floors."""
    tags = _tags_at(
        ["tiles", "bases", "separate_wall", directory, "base#cf%plain", "openlock"],
        filename,
    )

    assert ("shape", "base") in tags
    assert not any(t[:2] == ("shape", "floor") for t in tags)


def test_a_base_that_names_the_floor_is_one():
    """`#base,floor,portal` says in its own name that it is a floor."""
    tags = _tags_at(
        ["tiles", "building_facades", "yawning_portal", "portal", "bases"],
        "plain#base,floor,portal.6x6.openlock.stl",
    )

    assert ("shape", "floor") in tags


@pytest.mark.parametrize("bend", ["radial", "concave"])
def test_a_base_curve_qualifier_sits_under_curved(bend):
    """Both the base's own shape and the plain copy beside it."""
    tags = _tags_at(
        ["tiles", "bases", "plain", f"curved+{bend}", "openlock"],
        f"plain#base+curved+{bend}.4r45°.openlock.stl",
    )

    assert ("shape", "base", "curved", bend) in tags
    assert ("shape", "curved", bend) in tags
    assert ("shape", "base", bend) not in tags
    assert ("shape", bend) not in tags


def test_a_curved_floor_that_is_not_radial_takes_any_curved_base():
    o = {
        "tags": {
            ("shape", "floor"),
            ("shape", "curved"),
            ("shape", "curved", "concave"),
            ("connection", "openforge"),
        }
    }
    apply_default_metadata(o)

    (base,) = o["config"]["parts"]
    assert {"tag": "shape|curved|radial"} not in base["tags"]["require"]


def test_a_mirrored_base_keeps_its_mirror():
    """Mirror became an option on floors only; bases were not ruled on."""
    tags = _tags_at(
        ["tiles", "bases", "plain", "curved+mirror", "openlock"],
        "plain#base+curved+mirror.4x4.openlock.stl",
    )

    assert ("shape", "base", "mirror") in tags
    assert ("shape", "option", "mirror") not in tags


def test_an_internal_corner_base_carries_the_plain_shape():
    """Beside `shape|base|internal_corner`, so a floor can ask for it."""
    tags = _tags_at(
        ["tiles", "bases", "plain", "internal_corner", "openlock"],
        "plain#base+internal_corner.2x2.openlock.stl",
    )

    assert ("shape", "base", "internal_corner") in tags
    assert ("shape", "internal_corner") in tags


def test_a_radial_floor_asks_for_a_radial_base():
    o = {
        "tags": {
            ("shape", "floor"),
            ("shape", "curved"),
            ("shape", "curved", "radial"),
            ("connection", "openforge"),
        }
    }
    apply_default_metadata(o)

    (base,) = o["config"]["parts"]
    assert {"tag": "shape|curved|radial"} in base["tags"]["require"]


@pytest.mark.parametrize(
    "form",
    [
        "floor+air_symbol",
        "floor,air_symbol",
        "wall+air_symbol",
        "wall,air",
        "archway+air",
    ],
)
def test_every_symbol_spelling_is_a_decoration(form):
    """However the filename attaches it, a symbol is a decoration."""
    tags = _wall_on_tile_tags(f"cut-stone#{form}.2x2.openforge.stl")

    leftovers = [t for t in tags if {"air", "air_symbol"} & set(t[1:])]
    assert leftovers == [("decoration", "symbol", "air")]


# Written out, not SYMBOLS: a test that iterates the code's own list
# loses the case in the same edit that breaks it.
@pytest.mark.parametrize(
    "symbol", ["air", "beezlebub", "earth", "fire", "lamashtu", "spirit", "water"]
)
def test_every_symbol_is_a_decoration(symbol):
    tags = _wall_on_tile_tags(f"cut-stone#floor,{symbol}_symbol.2x2.openforge.stl")

    assert ("decoration", "symbol", symbol) in tags


@pytest.mark.parametrize("form", ["wall+spirit_symbol", "wall,spirit"])
def test_a_symbol_wall_is_still_a_wall(form):
    """A carved symbol is not a second component."""
    tags = _wall_on_tile_tags(f"rough_stone#{form}.2x.openforge.stl")

    assert ("decoration", "symbol", "spirit") in tags
    assert ("component", "wall") in tags


def test_filename_with_wall_and_other_components():
    """Test filename parsing with wall and other components.

    Tests filter_shape logic.
    """
    file_info = {
        "full_name": "tiles/stone#wall+door.2x2.openforge.stl",
        "file": "stone#wall+door.2x2.openforge.stl",
        "path": ["tiles", "stone", "walls"],
    }
    tags = set()

    parse_file_tags(file_info, tags, None)

    # The wall component is actually kept even with other components
    assert ("component", "wall") in tags
    assert ("component", "wall", "door") in tags


def test_filename_with_base_shapes():
    """Test filename parsing with base shapes to test copy_base_shapes logic"""
    file_info = {
        "full_name": "tiles/stone#base+square,base+curved.2x2.openforge.stl",
        "file": "stone#base+square,base+curved.2x2.openforge.stl",
        "path": ["tiles", "stone", "bases"],
    }
    tags = set()

    parse_file_tags(file_info, tags, None)

    # Should copy base shapes to regular shapes
    assert ("shape", "square") in tags
    assert ("shape", "curved") in tags
    assert ("shape", "base", "square") in tags
    assert ("shape", "base", "curved") in tags


def test_filename_with_single_floor_shape():
    """Test filename parsing with single floor shape to test floor shapes logic"""
    file_info = {
        "full_name": "tiles/stone#floor.2x2.openforge.stl",
        "file": "stone#floor.2x2.openforge.stl",
        "path": ["tiles", "stone", "floors"],
    }
    tags = set()

    parse_file_tags(file_info, tags, None)

    # Should add square shape when only floor shape exists
    assert ("shape", "square") in tags


def test_filename_with_multiple_floor_shapes():
    """Test filename parsing with multiple floor shapes to test floor shapes logic"""
    file_info = {
        "full_name": "tiles/stone#floor+curved.2x2.openforge.stl",
        "file": "stone#floor+curved.2x2.openforge.stl",
        "path": ["tiles", "stone", "floors"],
    }
    tags = set()

    parse_file_tags(file_info, tags, None)

    # Should not add square shape when multiple shapes exist
    assert ("shape", "square") not in tags


def test_filename_with_bonuses_parsing():
    """Test filename parsing that exercises parse_bonuses logic"""
    # This filename should trigger the parse_bonuses function through the path parsing
    file_info = {
        "full_name": "tiles/stone#floor.2x2.openforge.stl",
        "file": "stone#floor.2x2.openforge.stl",
        "path": ["tiles", "stone", "floors", "piece+option#desc%texture"],
    }
    tags = set()

    parse_file_tags(file_info, tags, None)

    # Should parse the path bonuses correctly
    assert len(tags) > 0


def test_filename_with_multiple_bonuses():
    """Test filename parsing with multiple bonuses in path"""
    file_info = {
        "full_name": "tiles/stone#floor.2x2.openforge.stl",
        "file": "stone#floor.2x2.openforge.stl",
        "path": [
            "tiles",
            "stone",
            "floors",
            "piece+opt1+opt2#desc1,desc2%texture1,texture2",
        ],
    }
    tags = set()

    parse_file_tags(file_info, tags, None)

    # Should handle multiple bonuses correctly
    assert len(tags) > 0


def test_filename_with_path_builds():
    """Test filename parsing with various build types in path"""
    file_info = {
        "full_name": "tiles/stone#floor.2x2.openforge.stl",
        "file": "stone#floor.2x2.openforge.stl",
        "path": [
            "tiles",
            "stone",
            "s2w",
            "separate_wall",
            "wall_on_tile",
            "s_system",
            "thick_wall",
        ],
    }
    tags = set()

    parse_file_tags(file_info, tags, None)

    # Should add all the build tags
    expected_builds = {
        ("build", "s2w"),
        ("build", "separate wall"),
        ("build", "wall on tile"),
        ("build", "s-system"),
        ("build", "thick wall"),
    }
    assert all(build in tags for build in expected_builds)


def test_filename_with_path_components():
    """Test filename parsing with component paths"""
    file_info = {
        "full_name": "tiles/stone#floor.2x2.openforge.stl",
        "file": "stone#floor.2x2.openforge.stl",
        "path": [
            "tiles",
            "stone",
            "bases",
            "floor",
            "floor+special",
            "wall",
            "wall+special",
        ],
    }
    tags = set()

    parse_file_tags(file_info, tags, None)

    # Should add shape tags from path (components get transformed).
    # This path names a floor directory and a wall directory, so the
    # piece is a floor that takes a wall rather than both at once —
    # see test_nothing_is_both_a_floor_and_a_wall.
    assert ("shape", "base") in tags
    assert ("shape", "floor") in tags
    assert ("shape", "floor", "wall") in tags
    assert ("shape", "wall") not in tags


def test_filename_with_curved_paths():
    """Test filename parsing with curved paths"""
    file_info = {
        "full_name": "tiles/stone#floor.2x2.openforge.stl",
        "file": "stone#floor.2x2.openforge.stl",
        "path": ["tiles", "stone", "curved_floors", "curved_walls"],
    }
    tags = set()

    parse_file_tags(file_info, tags, None)

    # Should add curved shape tags. Both curved_floors and
    # curved_walls are named, so this resolves to a floor that takes a
    # wall rather than to both shapes.
    assert ("shape", "floor") in tags
    assert ("shape", "curved") in tags
    assert ("shape", "floor", "wall") in tags
    assert ("shape", "wall") not in tags


def test_filename_with_primary_paths():
    """Test filename parsing with primary paths"""
    file_info = {
        "full_name": "tiles/stone#floor.2x2.openforge.stl",
        "file": "stone#floor.2x2.openforge.stl",
        "path": ["tiles", "stone", "primary_floors", "primary_walls"],
    }
    tags = set()

    parse_file_tags(file_info, tags, None)

    # Should add primary shape tags. primary_floors and primary_walls
    # are both named, so the same rule applies.
    assert ("shape", "floor") in tags
    assert ("shape", "square") in tags
    assert ("shape", "floor", "wall") in tags
    assert ("shape", "wall") not in tags


def test_filename_with_texture_variants():
    """Test filename parsing with complex texture variants to exercise parse_texture"""
    file_info = {
        "full_name": (
            "tiles/stone+rough+weathered%eroded+chipped#floor.2x2.openforge.stl"
        ),
        "file": "stone+rough+weathered%eroded+chipped#floor.2x2.openforge.stl",
        "path": ["tiles", "stone", "floors"],
    }
    tags = set()

    parse_file_tags(file_info, tags, None)

    # Should parse complex texture variants
    expected_textures = {
        ("texture", "stone"),
        ("texture", "stone", "rough"),
        ("texture", "stone", "weathered"),
        ("texture", "stone", "eroded"),
        ("texture", "stone", "eroded", "chipped"),
    }
    assert all(tex in tags for tex in expected_textures)


def test_filename_with_form_variants():
    """Test filename parsing with complex form variants to exercise parse_form_part"""
    file_info = {
        "full_name": "tiles/stone#floor+angled+curved+convex+concave.2x2.openforge.stl",
        "file": "stone#floor+angled+curved+convex+concave.2x2.openforge.stl",
        "path": ["tiles", "stone", "floors"],
    }
    tags = set()

    parse_file_tags(file_info, tags, None)

    # Should parse complex form variants (components get transformed to shapes)
    expected_shapes = {
        ("shape", "floor"),
        ("shape", "angled"),
        ("shape", "curved"),
        # Which way the curve bends, so under the curve.
        ("shape", "curved", "convex"),
        ("shape", "curved", "concave"),
    }
    assert all(shape in tags for shape in expected_shapes)


def test_filename_with_connection_edge_cases():
    """Test filename parsing with connection edge cases to exercise parse_connection"""
    file_info = {
        "full_name": "tiles/stone#floor.2x2.side,side+openlock,side+dragonlock.stl",
        "file": "stone#floor.2x2.side,side+openlock,side+dragonlock.stl",
        "path": ["tiles", "stone", "floors"],
    }
    tags = set()

    parse_file_tags(file_info, tags, None)

    # Should handle side connection edge cases
    expected_connections = {
        ("connection", "side"),
        ("connection", "side", "openlock"),
        ("connection", "side", "dragonlock"),
    }
    assert all(conn in tags for conn in expected_connections)


def test_filename_with_size_edge_cases():
    """Test filename parsing with size edge cases"""
    file_info = {
        "full_name": "tiles/stone#floor.2.5x2.openforge.stl",
        "file": "stone#floor.2.5x2.openforge.stl",
        "path": ["tiles", "stone", "floors"],
    }
    tags = set()

    # This should fail because 2.5x2 is not in the sizes dictionary
    with pytest.raises(KeyError):
        parse_file_tags(file_info, tags, None)


def test_filename_with_parse_error():
    """Test filename parsing that triggers parse error handling"""
    file_info = {
        "full_name": "tiles/invalid_filename.stl",
        "file": "invalid_filename.stl",
        "path": ["tiles", "stone", "floors"],
    }
    tags = set()

    # This should fail and trigger the error handling in parse_filename
    with pytest.raises(Exception):
        parse_file_tags(file_info, tags, None)


def test_filename_with_metadata_auto_false():
    """Test filename parsing with metadata auto disabled"""
    file_info = {
        "full_name": "tiles/stone#floor.2x2.openforge.stl",
        "file": "stone#floor.2x2.openforge.stl",
        "path": ["tiles", "stone", "floors"],
    }
    tags = set()

    # Create metadata that disables auto parsing
    metadata = {"auto": False}

    parse_file_tags(file_info, tags, metadata)

    # Should not parse filename when auto is disabled
    assert len(tags) == 0


def test_filename_with_metadata_ignore():
    """Test filename parsing with metadata ignore.

    Note: parse_file_tags doesn't use ignore.
    """
    file_info = {
        "full_name": "tiles/stone#floor.2x2.openforge.stl",
        "file": "stone#floor.2x2.openforge.stl",
        "path": ["tiles", "stone", "floors"],
    }
    tags = set()

    # Create metadata that ignores the file
    metadata = {"ignore": True}

    parse_file_tags(file_info, tags, metadata)

    # parse_file_tags doesn't actually use the ignore metadata
    # The ignore check happens in parse_files function
    assert len(tags) > 0


def test_filename_with_complex_path_bonuses():
    """Test filename parsing with complex bonuses in path to exercise parse_bonuses"""
    file_info = {
        "full_name": "tiles/stone#floor.2x2.openforge.stl",
        "file": "stone#floor.2x2.openforge.stl",
        "path": [
            "tiles",
            "stone",
            "floors",
            "piece+opt1+opt2#desc1,desc2%texture1,texture2",
            "function+func_opt#func_desc%func_tex",
            "scheme",
            "texture_name",
        ],
    }
    tags = set()

    parse_file_tags(file_info, tags, None)

    # Should handle complex path bonuses
    assert len(tags) > 0


def test_filename_with_edge_case_texture_parsing():
    """Test filename parsing with edge case texture parsing"""
    file_info = {
        "full_name": (
            "tiles/stone+rough+weathered%eroded+chipped+aged#floor.2x2.openforge.stl"
        ),
        "file": "stone+rough+weathered%eroded+chipped+aged#floor.2x2.openforge.stl",
        "path": ["tiles", "stone", "floors"],
    }
    tags = set()

    parse_file_tags(file_info, tags, None)

    # Should handle complex texture parsing with multiple levels
    expected_textures = {
        ("texture", "stone"),
        ("texture", "stone", "rough"),
        ("texture", "stone", "weathered"),
        ("texture", "stone", "eroded"),
        ("texture", "stone", "eroded", "chipped"),
        ("texture", "stone", "eroded", "aged"),
    }
    assert all(tex in tags for tex in expected_textures)


def test_filename_with_edge_case_form_parsing():
    """Test filename parsing with edge case form parsing"""
    file_info = {
        "full_name": (
            "tiles/stone#floor+angled+curved+convex+concave+radial+corner+wall."
            "2x2.openforge.stl"
        ),
        "file": (
            "stone#floor+angled+curved+convex+concave+radial+corner+wall."
            "2x2.openforge.stl"
        ),
        "path": ["tiles", "stone", "floors"],
    }
    tags = set()

    parse_file_tags(file_info, tags, None)

    # Should handle all form variants
    expected_shapes = {
        ("shape", "floor"),
        ("shape", "angled"),
        ("shape", "curved"),
        ("shape", "curved", "convex"),
        ("shape", "curved", "concave"),
        ("shape", "curved", "radial"),
        ("shape", "corner"),
        ("shape", "floor", "wall"),
    }
    assert all(shape in tags for shape in expected_shapes)


def test_filename_with_decoration_transformations():
    """Test filename parsing with decoration transformations.

    Exercises _handle_decorations.
    """
    file_info = {
        "full_name": (
            "tiles/stone#air_symbol+fire_symbol+earth_symbol+water_symbol+"
            "spirit_symbol.2x2.openforge.stl"
        ),
        "file": (
            "stone#air_symbol+fire_symbol+earth_symbol+water_symbol+"
            "spirit_symbol.2x2.openforge.stl"
        ),
        "path": ["tiles", "stone", "floors"],
    }
    tags = set()

    parse_file_tags(file_info, tags, None)

    # Debug: print actual tags to see what's generated
    print("Actual tags generated:")
    for tag in sorted(tags):
        print(f"  {tag}")

    # Check that we get some decoration transformations
    # The exact transformations depend on the filter_shape logic
    assert len(tags) > 0


def test_filename_with_other_decorations():
    """Test filename parsing with other decoration types"""
    file_info = {
        "full_name": (
            "tiles/stone#celtic_knot+demon+dragon_skulls+lamashtu.2x2.openforge.stl"
        ),
        "file": "stone#celtic_knot+demon+dragon_skulls+lamashtu.2x2.openforge.stl",
        "path": ["tiles", "stone", "floors"],
    }
    tags = set()

    parse_file_tags(file_info, tags, None)

    # Debug: print actual tags to see what's generated
    print("Actual tags generated:")
    for tag in sorted(tags):
        print(f"  {tag}")

    # Check that we get some decoration transformations
    assert len(tags) > 0


def test_filename_with_column_low_edge_case():
    """Test filename parsing with column low edge case to exercise _check_columns"""
    file_info = {
        "full_name": "tiles/stone#column+low.2x2.openforge.stl",
        "file": "stone#column+low.2x2.openforge.stl",
        "path": ["tiles", "stone", "columns"],
    }
    tags = set()

    parse_file_tags(file_info, tags, None)

    # Debug: print actual tags to see what's generated
    print("Actual tags generated:")
    for tag in sorted(tags):
        print(f"  {tag}")

    # Check that we get column low transformation
    assert ("shape", "column", "low") in tags
    # Note: the regular column tag might still be present depending on the logic
    assert len(tags) > 0


def test_filename_with_column_low_specific_edge_case():
    """Test filename parsing targeting uncovered lines in _check_columns.

    Specifically targets the uncovered lines in _check_columns.
    """
    # This test is designed to ensure the specific lines 240-242 are covered
    # by creating a scenario where ("component", "column", "low") exists
    # and both ("shape", "column") and ("component", "column", "low")
    # need to be discarded

    # We need to create a scenario where the column low transformation happens
    # and the discard operations in _check_columns are executed
    file_info = {
        "full_name": "tiles/stone#column+low.2x2.openforge.stl",
        "file": "stone#column+low.2x2.openforge.stl",
        "path": ["tiles", "stone", "columns"],
    }
    tags = set()

    parse_file_tags(file_info, tags, None)

    # The key is that we need to ensure the column low transformation happens
    # and the specific discard operations are executed
    assert ("shape", "column", "low") in tags
    assert len(tags) > 0


def test_filename_with_column_low_discard_operations():
    """Test filename parsing ensuring discard operations in _check_columns.

    Ensures the discard operations in _check_columns are executed.
    """
    # This test specifically targets the discard operations in _check_columns
    # The function first discards ("component", "column")
    # Then if ("component", "column", "low") exists, it:
    # - adds ("shape", "column", "low")
    # - discards ("shape", "column")
    # - discards ("component", "column", "low")
    # Note: The ("shape", "column") tag gets added back later by _move_tag_chain

    # Use a real filename from dungeon_stone fixture
    file_info = {
        "full_name": (
            "tiles/dungeon_stone/separate_wall/primary_walls/column+low/"
            "openlock/dungeon_stone#column+low.col+I.side.stl"
        ),
        "file": "dungeon_stone#column+low.col+I.side.stl",
        "path": [
            "tiles",
            "dungeon_stone",
            "separate_wall",
            "primary_walls",
            "column+low",
            "openlock",
        ],
    }
    tags = set()

    parse_file_tags(file_info, tags, None)

    # Debug: print actual tags to see what's generated
    print("Actual tags generated:")
    for tag in sorted(tags):
        print(f"  {tag}")

    # Verify the transformation happened
    assert ("shape", "column", "low") in tags
    # The regular column tag might still be present depending on the logic
    # Let's check what column-related tags we have
    column_tags = [tag for tag in tags if "column" in tag]
    print(f"Column-related tags: {column_tags}")

    # The key point is that both tags exist, which means the discard operations
    # were executed but then overridden by later processing
    assert ("shape", "column") in tags
    assert ("shape", "column", "low") in tags
    assert len(tags) > 0


def test_filename_with_wall_low_edge_case():
    """Test filename parsing with wall low edge case to exercise _check_wall_low"""
    file_info = {
        "full_name": "tiles/stone#wall+low.2x2.openforge.stl",
        "file": "stone#wall+low.2x2.openforge.stl",
        "path": ["tiles", "stone", "walls"],
    }
    tags = set()

    parse_file_tags(file_info, tags, None)

    # Debug: print actual tags to see what's generated
    print("Actual tags generated:")
    for tag in sorted(tags):
        print(f"  {tag}")

    # Check that we get wall low transformation
    assert ("shape", "wall", "low") in tags
    assert len(tags) > 0


def test_filename_with_base_shape_edge_cases():
    """Test filename parsing with base shape edge cases to exercise _copy_base_shapes"""
    file_info = {
        "full_name": (
            "tiles/stone#base+square+angled+curved+convex+concave+radial+"
            "corner+wall.2x2.openforge.stl"
        ),
        "file": (
            "stone#base+square+angled+curved+convex+concave+radial+"
            "corner+wall.2x2.openforge.stl"
        ),
        "path": ["tiles", "stone", "bases"],
    }
    tags = set()

    parse_file_tags(file_info, tags, None)

    # Debug: print actual tags to see what's generated
    print("Actual tags generated:")
    for tag in sorted(tags):
        print(f"  {tag}")

    # Check that we get some base shape transformations
    assert len(tags) > 0


def test_filename_with_component_column_low_before_transform():
    """Test filename parsing ensuring component column low exists.

    Ensures component column low exists before transformation.
    """
    # This test is designed to ensure that the ("component", "column", "low") tag
    # exists when _check_columns is called, so the discard operations are executed

    # Create a filename that should have component column low before transformation
    file_info = {
        "full_name": "tiles/stone#column+low.2x2.openforge.stl",
        "file": "stone#column+low.2x2.openforge.stl",
        "path": ["tiles", "stone", "columns"],
    }
    tags = set()

    parse_file_tags(file_info, tags, None)

    # Debug: print actual tags to see what's generated
    print("Actual tags generated:")
    for tag in sorted(tags):
        print(f"  {tag}")

    # Check that we get the column low transformation
    assert ("shape", "column", "low") in tags
    assert len(tags) > 0


def test_sort_and_clean_recursively_removes_empty_structures():
    """Test that _sort_and_clean_recursively removes empty arrays and hashes"""
    # Test data with empty structures
    test_data = {
        "name": "test",
        "config": {},  # Empty dict should be removed
        "tags": ["tag1", "tag2"],
        "images": [],  # Empty list should be removed
        "metadata": {"empty_dict": {}, "empty_list": [], "valid_data": "value"},
        "nested": {"level1": {"level2": {"empty": {}, "valid": "data"}}},
    }

    # Process the data
    result = _sort_and_clean_recursively(test_data, exclude_paths=["config.parts"])

    # Check that empty structures are removed
    assert "config" not in result  # Empty dict removed
    assert "images" not in result  # Empty list removed
    assert "valid_data" in result["metadata"]  # Valid data preserved
    assert "empty_dict" not in result["metadata"]  # Empty dict removed
    assert "empty_list" not in result["metadata"]  # Empty list removed
    assert (
        "valid" in result["nested"]["level1"]["level2"]
    )  # Valid nested data preserved
    assert (
        "empty" not in result["nested"]["level1"]["level2"]
    )  # Empty nested dict removed

    # Check that valid data is preserved
    assert result["name"] == "test"
    assert result["tags"] == ["tag1", "tag2"]
    assert result["metadata"]["valid_data"] == "value"
    assert result["nested"]["level1"]["level2"]["valid"] == "data"


def test_sort_lists_recursively_preserves_non_empty_structures():
    """Test that _sort_lists_recursively preserves non-empty structures"""
    # Test data with non-empty structures
    test_data = {
        "name": "test",
        "config": {"key": "value"},  # Non-empty dict should be preserved
        "tags": ["tag1", "tag2"],
        "images": [{"url": "test.jpg"}],  # Non-empty list should be preserved
        "metadata": {
            "valid_dict": {"nested": "value"},
            "valid_list": ["item1", "item2"],
        },
    }

    # Process the data
    result = _sort_and_clean_recursively(test_data, exclude_paths=["config.parts"])

    # Check that non-empty structures are preserved
    assert "config" in result
    assert result["config"] == {"key": "value"}
    assert "images" in result
    assert result["images"] == [{"url": "test.jpg"}]
    assert "valid_dict" in result["metadata"]
    assert result["metadata"]["valid_dict"] == {"nested": "value"}
    assert "valid_list" in result["metadata"]
    assert result["metadata"]["valid_list"] == ["item1", "item2"]


def test_sort_lists_recursively_handles_nested_empty_structures():
    """Test that _sort_lists_recursively handles deeply nested empty structures"""
    # Test data with deeply nested empty structures
    test_data = {
        "level1": {
            "level2": {"level3": {"empty_dict": {}, "empty_list": [], "valid": "data"}}
        },
        "simple_empty": {},
        "simple_empty_list": [],
    }

    # Process the data
    result = _sort_and_clean_recursively(test_data, exclude_paths=["config.parts"])

    # Check that all empty structures are removed at all levels
    assert "simple_empty" not in result
    assert "simple_empty_list" not in result
    assert "level1" in result
    assert "level2" in result["level1"]
    assert "level3" in result["level1"]["level2"]
    assert "valid" in result["level1"]["level2"]["level3"]
    assert "empty_dict" not in result["level1"]["level2"]["level3"]
    assert "empty_list" not in result["level1"]["level2"]["level3"]

    # Check that valid data is preserved
    assert result["level1"]["level2"]["level3"]["valid"] == "data"


def test_sort_and_clean_recursively_excludes_config_parts():
    """Test that _sort_and_clean_recursively excludes config.parts from sorting"""
    # Test data with config.parts that should preserve order
    test_data = {
        "name": "test",
        "config": {
            "parts": [
                {"name": "part3", "tags": {"require": [{"tag": "shape|wall"}]}},
                {"name": "part1", "tags": {"require": [{"tag": "shape|base"}]}},
                {"name": "part2", "tags": {"require": [{"tag": "shape|floor"}]}},
            ]
        },
        "tags": ["tag2", "tag1", "tag3"],  # This should be sorted
        "other_list": ["item3", "item1", "item2"],  # This should be sorted
    }

    # Process the data
    result = _sort_and_clean_recursively(test_data, exclude_paths=["config.parts"])

    # Check that config.parts order is preserved (not sorted)
    assert "config" in result
    assert "parts" in result["config"]
    parts = result["config"]["parts"]
    assert len(parts) == 3
    assert parts[0]["name"] == "part3"  # Original order preserved
    assert parts[1]["name"] == "part1"  # Original order preserved
    assert parts[2]["name"] == "part2"  # Original order preserved

    # Check that other lists are sorted
    assert result["tags"] == ["tag1", "tag2", "tag3"]  # Sorted
    assert result["other_list"] == ["item1", "item2", "item3"]  # Sorted


def test_metadata_processing_with_pipe_delimited_tags():
    """Test metadata processing with pipe-delimited tag format.

    Tests that metadata processing works correctly after fix.
    """
    # Create a result object with pipe-delimited tags
    # (as created by incremental processing)
    result = {
        "type": "model",
        "file_metadata": {
            "full_name": "test.stl",
            "file": "test.stl",
            "md5": "abc123",
            "size": 1000,
            "modified": "2023-01-01T00:00:00Z",
        },
        "tags": [
            "shape|floor",
            "texture|stone",
            "connection|openforge",
        ],  # Pipe-delimited format
        "config": {},
    }

    # Simulate the fix: convert tags to set format for metadata processing
    if "tags" in result:
        tag_set = set()
        for tag_str in result["tags"]:
            tag_parts = tag_str.split("|")
            tag_set.add(tuple(tag_parts))
        result["tags"] = tag_set

    # Create metadata that will trigger add_tag calls
    metadata = {
        "tags": ["additional|tag", "another|tag"],  # Additional tags to add
        "config": {"key": "value"},
    }

    # This should not raise an AttributeError after the fix
    apply_metadata(metadata, result)

    # Verify that the tags were processed correctly
    # The result should have tags as a set of tuples
    assert "tags" in result
    assert isinstance(result["tags"], set)  # Should be set of tuples
    assert ("shape", "floor") in result["tags"]
    assert ("texture", "stone") in result["tags"]
    assert ("connection", "openforge") in result["tags"]
    assert ("additional", "tag") in result["tags"]
    assert ("another", "tag") in result["tags"]

    # Verify config was applied
    assert "config" in result
    assert result["config"] == {"key": "value"}


def test_add_tag_with_pipe_delimited_format():
    """Test that add_tag works correctly when tags are in pipe-delimited format"""
    # Create an object with pipe-delimited tags (as created by incremental processing)
    obj = {
        "tags": ["shape|floor", "texture|stone"]  # List of strings
    }

    # This should raise an AttributeError because add_tag expects a set, not a list
    with pytest.raises(AttributeError, match="'list' object has no attribute 'add'"):
        add_tag(obj, "connection|openforge")


def test_metadata_processing_with_pipe_delimited_tags_fails():
    """Test that metadata processing fails with pipe-delimited format (before fix)"""
    # Create a result object with pipe-delimited tags
    # (as created by incremental processing)
    result = {
        "type": "model",
        "file_metadata": {
            "full_name": "test.stl",
            "file": "test.stl",
            "md5": "abc123",
            "size": 1000,
            "modified": "2023-01-01T00:00:00Z",
        },
        "tags": [
            "shape|floor",
            "texture|stone",
            "connection|openforge",
        ],  # Pipe-delimited format
        "config": {},
    }

    # Create metadata that will trigger add_tag calls
    metadata = {
        "tags": ["additional|tag", "another|tag"],  # Additional tags to add
        "config": {"key": "value"},
    }

    # This should raise an AttributeError because apply_metadata calls add_tag
    with pytest.raises(AttributeError, match="'list' object has no attribute 'add'"):
        apply_metadata(metadata, result)


def test_incremental_processing_with_metadata_integration():
    """Test the full incremental processing workflow with metadata.

    Tests metadata that triggers the bug.
    """
    # This test simulates the exact scenario that triggered the bug
    # by directly testing the metadata processing with pipe-delimited tags

    # Create a result object as it would be created by incremental processing
    result = {
        "type": "model",
        "file_metadata": {
            "full_name": "tiles/stone/stone#floor.2x2.openforge.stl",
            "file": "stone#floor.2x2.openforge.stl",
            "md5": "abc123",
            "size": 1000,
            "modified": "2023-01-01T00:00:00Z",
        },
        "tags": [
            "shape|floor",
            "texture|stone",
            "connection|openforge",
        ],  # Pipe-delimited format
        "config": {},
    }

    # Create metadata that will trigger add_tag calls
    metadata = {
        "tags": ["additional|tag", "another|tag"],  # Additional tags to add
        "config": {"key": "value"},
    }

    # Simulate the exact workflow that failed:
    # 1. Result object has tags in pipe-delimited format (list of strings)
    # 2. apply_metadata is called, which calls add_tag
    # 3. add_tag expects a set but gets a list

    # This should raise the AttributeError in the original code
    with pytest.raises(AttributeError, match="'list' object has no attribute 'add'"):
        apply_metadata(metadata, result)


def test_incremental_processing_with_metadata_after_fix():
    """Test the full incremental processing workflow after the fix"""
    # This test simulates the exact scenario that was fixed
    # by directly testing the metadata processing with the fix applied

    # Create a result object as it would be created by incremental processing
    result = {
        "type": "model",
        "file_metadata": {
            "full_name": "tiles/stone/stone#floor.2x2.openforge.stl",
            "file": "stone#floor.2x2.openforge.stl",
            "md5": "abc123",
            "size": 1000,
            "modified": "2023-01-01T00:00:00Z",
        },
        "tags": [
            "shape|floor",
            "texture|stone",
            "connection|openforge",
        ],  # Pipe-delimited format
        "config": {},
    }

    # Simulate the fix: convert tags to set format for metadata processing
    if "tags" in result:
        tag_set = set()
        for tag_str in result["tags"]:
            tag_parts = tag_str.split("|")
            tag_set.add(tuple(tag_parts))
        result["tags"] = tag_set

    # Create metadata that will trigger add_tag calls
    metadata = {
        "tags": ["additional|tag", "another|tag"],  # Additional tags to add
        "config": {"key": "value"},
    }

    # This should work with the fix
    apply_metadata(metadata, result)

    # Verify the results
    assert "tags" in result
    assert isinstance(
        result["tags"], set
    )  # Should be set of tuples after metadata processing
    assert ("shape", "floor") in result["tags"]
    assert ("texture", "stone") in result["tags"]
    assert ("connection", "openforge") in result["tags"]
    assert ("additional", "tag") in result["tags"]
    assert ("another", "tag") in result["tags"]
    assert "config" in result
    assert result["config"] == {"key": "value"}


def test_a_plural_build_directory_is_the_same_build():
    """`separate_walls` and `separate_wall` are one system, spelled twice.

    These are hand-made directory names and both spellings reached the
    collection: 3,312 files under the singular, 227 under the plural.
    Matching only the singular left all 248 aztlan walls with no `build`
    tag at all, which kept them out of the wall guide entirely — it asks
    for `build|separate wall` because every method now takes the same
    wall part.

    The plural directory is being renamed. This is the backstop, and it
    is worth having because the failure was silent: no file was
    rejected, no warning was printed, the tags were simply thinner than
    they should have been.
    """
    plural = (
        "tiles/aztlan/separate_walls/primary_walls/snakehole/"
        "openlock+unsupported/side/aztlan#snakehole.BA.openlock+unsupported,side.stl"
    )
    singular = (
        "tiles/building_facades/stone_brick/separate_wall/chimney/"
        "stone_brick#wall+upper,chimney.D.openlock,side.stl"
    )

    for full_name in (plural, singular):
        tags = set()
        parse_file_tags(
            {
                "file": full_name.split("/")[-1],
                "full_name": full_name,
                "path": full_name.split("/")[:-1],
            },
            tags,
            None,
        )
        assert ("build", "separate wall") in tags, full_name


def test_a_directory_that_merely_starts_the_same_is_not_a_build():
    """The plural is one letter, not a prefix match.

    `s2w` is a real build and `s2world` would not be; matching loosely
    would tag files by accident, and a wrong build tag is worse than a
    missing one because nothing looks broken.
    """
    full_name = "tiles/s2world/decor/plain#floor.1x1.openforge.stl"
    tags = set()
    parse_file_tags(
        {
            "file": full_name.split("/")[-1],
            "full_name": full_name,
            "path": full_name.split("/")[:-1],
        },
        tags,
        None,
    )

    assert not [tag for tag in tags if tag[0] == "build"]


def test_where_a_wall_sits_is_a_texture_not_a_component():
    """A storey is how a wall looks, so it rides on the texture.

    These were named `stone_brick#wall+upper...`, which made the storey
    a child of `component|wall` and cost the piece the bare
    `component|wall` that says it is a wall at all — 50 walls lost it
    that way. They are `stone_brick%upper#wall...` now, the same shape
    as `dungeon_stone%block`: the ground floor is brick on a
    foundation, the upper storey is timber-framed and stands on
    timber, and that is a difference in appearance.

    A chimney or an arrow slit still disqualifies a wall, because
    those change what it is for rather than how it looks.
    """
    cases = {
        "stone_brick%upper#wall.D.openlock,side.stl": True,
        "stone_brick%ground#wall.D.openlock,side.stl": True,
        "stone_brick%upper#wall,chimney.D.openlock,side.stl": False,
        "dungeon_stone#arrow_slit.A.openforge.stl": False,
    }
    for filename, expected in cases.items():
        full_name = f"tiles/building_facades/stone_brick/separate_wall/x/{filename}"
        tags = set()
        parse_file_tags(
            {
                "file": filename,
                "full_name": full_name,
                "path": full_name.split("/")[:-1],
            },
            tags,
            None,
        )
        assert (("component", "wall") in tags) is expected, filename


def test_a_carving_does_not_stop_a_wall_being_a_wall():
    """A dragon skull is not a second component, it is the same wall.

    The parser already separates appearance from function: 15 component
    names move into the `decoration` namespace. But that ran *after*
    the check that asks "is this only a wall?", so all 33 decorated
    walls in the collection lost `component|wall` — the tag that says a
    piece is a wall at all — and dropped out of the wall guide.

    An archway is still a special: it changes what the wall does.
    """
    cases = {
        "dungeon_stone#wall,fire.2x.openforge.stl": True,
        "cut-stone#wall,beezlebub.2x.openforge.stl": True,
        "cut-stone#wall,archway,fire.2x.openforge.stl": False,
    }
    for filename, expected in cases.items():
        full_name = f"tiles/dungeon_stone/separate_wall/primary_walls/{filename}"
        tags = set()
        parse_file_tags(
            {
                "file": filename,
                "full_name": full_name,
                "path": full_name.split("/")[:-1],
            },
            tags,
            None,
        )
        assert (("component", "wall") in tags) is expected, filename
        # The decoration itself survives either way, in its own
        # namespace rather than as a component.
        assert [tag for tag in tags if tag[0] == "decoration"], filename


def test_timber_and_corbels_are_how_a_wall_looks_not_what_it_does():
    """Half-timbering does not stop a wall being a plain wall.

    A chimney or a fireplace does: those change what the wall is for,
    and the wall guide is trying to keep them out. Timber framing and
    stone corbels are appearance, the same call as a celtic knot.

    Corbels arrive two ways depending on the filename — as a sibling in
    `wall+ground,corbels` and as the wall's own child in
    `wall+corbels` — so both have to land in the decoration namespace.
    """
    keeps_it = [
        "stone_brick%ground#wall,timber_a.D.openlock,side.stl",
        "stone_brick%upper#wall,corbels,timber_a.D.openlock,side.stl",
        "stone_brick#wall,corbels.D.openlock,side.stl",
    ]
    loses_it = [
        "stone_brick%upper#wall,chimney.D.openlock,side.stl",
        "stone_brick%ground#wall,fireplace.A.openforge,side.stl",
    ]
    for filename, expected in [(f, True) for f in keeps_it] + [
        (f, False) for f in loses_it
    ]:
        full_name = f"tiles/building_facades/stone_brick/separate_wall/x/{filename}"
        tags = set()
        parse_file_tags(
            {
                "file": filename,
                "full_name": full_name,
                "path": full_name.split("/")[:-1],
            },
            tags,
            None,
        )
        assert (("component", "wall") in tags) is expected, filename
        # Nothing is lost: the decoration is recorded, just not as a
        # component that argues about what the piece is.
        if expected:
            assert [tag for tag in tags if tag[0] == "decoration"], filename


def test_nothing_is_both_a_floor_and_a_wall():
    """A piece carrying both is a floor that *takes* a wall.

    176 pieces in the collection carried `shape|floor` and `shape|wall`
    together, which is not a thing a piece can be. The tag for a floor
    a wall stands on is `shape|floor|wall`.

    `shape|wall` reaches them from four unrelated places, which is why
    the rule is applied at the end rather than at any one of them:

    - the filename, in `#wall,floor`
    - a `wall` directory in the path
    - the size table, where 40 of 163 codes assert a shape. `AS` is a
      length a wall or a floor edge can have, so on a floor it means
      the floor takes a wall, not that the floor is one.
    - `_copy_base_shapes`, which gives a `shape|base|wall` piece the
      plain `shape|wall` beside it — and which runs inside
      `filter_shape` rather than before it. That fourth source is what
      makes "at the end" mean *after that copy* and not merely late:
      the last case below comes out right only in that order.
    """
    cases = {
        # Already correct; only the spurious bare tag goes.
        "tiles/aztlan/s2w/wall/floor/aztlan#floor+s2w+wall.2x2.openforge.stl": {
            ("shape", "floor"),
            ("shape", "floor", "s2w"),
            ("shape", "floor", "wall"),
            ("shape", "square"),
        },
        # The one-piece wall-on-tile tile, from the filename.
        "tiles/dungeon_stone/wall_on_tile/wall/floor%block/"
        "dungeon_stone%block#wall,floor.1x1.openforge.stl": {
            ("shape", "floor"),
            ("shape", "floor", "wall"),
            ("shape", "square"),
        },
        # An ordinary floor whose *size code* claimed it was a wall.
        "tiles/aztlan/floors/floor/openforge/aztlan#floor.AS.openforge.stl": {
            ("shape", "floor"),
            ("shape", "floor", "wall"),
            ("shape", "square"),
        },
        # The fourth source, and the one that pins the ordering: no
        # `wall` appears in the path and no size code asserts one, so
        # the bare `shape|wall` here can only have come from
        # `_copy_base_shapes` a few lines above the rule. Run the rule
        # before that copy and this comes out carrying `shape|floor`
        # and `shape|wall` together — exactly the state the rule
        # exists to prevent.
        "tiles/dungeon_stone/s2w/bases/"
        "dungeon_stone#base+wall,floor.2x2.openforge.stl": {
            ("shape", "base"),
            ("shape", "base", "wall"),
            ("shape", "floor"),
            ("shape", "floor", "wall"),
            ("shape", "square"),
        },
    }
    for full_name, expected_shapes in cases.items():
        tags = set()
        parse_file_tags(
            {
                "file": full_name.split("/")[-1],
                "full_name": full_name,
                "path": full_name.split("/")[:-1],
            },
            tags,
            None,
        )
        assert {tag for tag in tags if tag[0] == "shape"} == expected_shapes, full_name


def test_a_wall_that_is_not_a_floor_keeps_its_shape():
    """The rule only fires when both are present.

    A plain wall must come out of this untouched, or the fix for the
    floors would empty the wall guide.
    """
    full_name = "tiles/aztlan/separate_wall/primary_walls/aztlan#wall.A.openforge.stl"
    tags = set()
    parse_file_tags(
        {
            "file": full_name.split("/")[-1],
            "full_name": full_name,
            "path": full_name.split("/")[:-1],
        },
        tags,
        None,
    )

    assert ("shape", "wall") in tags
    assert ("shape", "floor") not in tags
    assert ("shape", "floor", "wall") not in tags


def test_a_wall_with_no_other_component_keeps_component_wall():
    """The arm that *grants* the tag, which reads dead and is not.

    `component|wall` is what the wall guide requires, so a piece that
    loses it here becomes unreachable. Deleting the `else` strips it
    from 75 files across five texture families — these cave thick-wall
    corners among them, which carry a corner component and no wall
    component of their own until this puts one there.
    """
    full_name = (
        "tiles/cave/thick_wall/wall/corner/openforge/"
        "cave%aggregate+2#corner.IL+corner,270.openforge.stl"
    )
    tags = set()
    parse_file_tags(
        {
            "file": full_name.split("/")[-1],
            "full_name": full_name,
            "path": full_name.split("/")[:-1],
        },
        tags,
        None,
    )

    assert ("shape", "wall") in tags
    assert ("component", "wall") in tags


@pytest.mark.parametrize(
    "filename, kept",
    [
        (
            "plain#base+single_piece+square,hidden.2x2.openlock.stl",
            ("shape", "base", "single_piece"),
        ),
        ("dungeon_stone#wall,hidden.A.openlock.stl", ("component", "wall")),
    ],
)
def test_hidden_in_a_form_marks_a_guide_only_part(filename, kept):
    """The marker is its own tag and changes nothing else about the part.

    The wall case is why the move runs before the wall check: left as
    `component|hidden`, it counts as a second component and the wall
    loses `component|wall`.
    """
    tags = set()
    parse_file_tags({"file": filename, "full_name": filename, "path": []}, tags, None)

    assert ("hidden",) in tags
    assert ("component", "hidden") not in tags
    assert kept in tags
