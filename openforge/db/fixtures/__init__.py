import json
from importlib import resources as impresources
from pathlib import Path

from psycopg import connection, cursor
from psycopg.rows import dict_row
from yaml import safe_load

import openforge.db.sql.blueprints as blueprint_sql
import openforge.db.sql.guides as guide_sql
import openforge.db.sql.images as image_sql
import openforge.db.sql.tag_descriptions as tag_description_sql
import openforge.db.sql.tags as tag_sql
import openforge.db.sql.tags_documentation as tag_documentation_sql
from openforge.db.sql.tag_utils import array_to_tag, process_tag, tag_to_array
from openforge.guides.validation import validate_guide_document
from openforge.openapi import validate_schema


def find_fixtures(dir: str):
    if dir:
        return find_fixtures_directory(dir)
    else:
        return find_fixtures_package()


def _collect_fixtures_from_subdir(base_path, subdir_name, file_list):
    """Helper function to collect fixture files from a subdirectory.

    Args:
        base_path: Base path containing the subdirectory
        subdir_name: Name of the subdirectory to search
        file_list: List to append found files to
    """
    subdir = base_path / subdir_name
    if subdir.exists():
        for f in subdir.iterdir():
            if str(f).endswith(".json") or str(f).endswith(".yaml"):
                file_list.append(f)


def find_fixtures_package():
    import openforge.db.fixtures as fixtures

    ffiles = []
    fixtures_path = impresources.files(fixtures)

    # Load fixtures from subdirectories
    _collect_fixtures_from_subdir(fixtures_path, "blueprints", ffiles)
    _collect_fixtures_from_subdir(fixtures_path, "tag_descriptions", ffiles)
    _collect_fixtures_from_subdir(fixtures_path, "tag_documentation", ffiles)
    _collect_fixtures_from_subdir(fixtures_path, "guides", ffiles)

    return ffiles


def find_fixtures_directory(dir: str):
    ffiles = []
    dir_path = Path(dir)

    # Load fixtures from subdirectories
    _collect_fixtures_from_subdir(dir_path, "blueprints", ffiles)
    _collect_fixtures_from_subdir(dir_path, "tag_descriptions", ffiles)
    _collect_fixtures_from_subdir(dir_path, "tag_documentation", ffiles)
    _collect_fixtures_from_subdir(dir_path, "guides", ffiles)

    return ffiles


def clear_db(curs: cursor):
    tag_sql.delete_all_tags(curs)
    blueprint_sql.delete_all_blueprints(curs)
    image_sql.delete_all_images(curs)
    tag_description_sql.delete_all_tag_descriptions(curs)
    guide_sql.delete_all_guides(curs)


def is_blueprint_fixture(data):
    """Validate data against the blueprint fixture schema."""
    validate_schema("blueprint.fixture.json", data)


def is_tag_description_fixture(data):
    """Validate data against the tag description fixture schema."""
    validate_schema("tag_description.fixture.json", data)


def is_tag_documentation_fixture(data):
    """Validate data against the tag documentation fixture schema."""
    # Tag documentation uses the same structure as tag descriptions
    # but with additional fields for document content
    if not isinstance(data, dict):
        raise ValueError("Tag documentation fixture must be a dictionary")
    return True


def _get_fixture_type(file_path):
    """Determine fixture type based on file path.

    Args:
        file_path: Path to the fixture file

    Returns:
        str: 'blueprint', 'tag_description', 'tag_documentation'
            or 'guide'

    Raises:
        ValueError: if the file is not in a fixture directory.
    """
    # The directory a fixture lives in is what decides its type. An
    # earlier version matched substrings of the whole path, which read
    # guides/blueprints.s2w.yaml as a blueprint fixture; nothing now
    # reaches this function with a path outside these four directories,
    # and a path that did would be guesswork rather than a fixture.
    known = {
        "guides": "guide",
        "tag_documentation": "tag_documentation",
        "tag_descriptions": "tag_description",
        "blueprints": "blueprint",
    }
    directory = Path(file_path).parent.name
    if directory not in known:
        raise ValueError(
            f"Cannot tell what kind of fixture {file_path} is: it is not "
            f"in one of {', '.join(sorted(known))}"
        )
    return known[directory]


def load_fixtures(
    conn: connection,
    alt: str,
    files: list = None,
    incremental: bool = True,
    dry_run: bool = False,
    verbose: bool = False,
) -> list:
    """Load fixtures, and report per file what landed.

    The return value exists for callers that have to decide something from it
    rather than print it — the deploy's load reads it to tell a release that
    changed *blueprints* from one that did not. It cannot speak for the other
    fixture types: a guide reports the key it upserted and a tag fixture the
    number of entries it wrote, both unconditionally. Printing callers ignore
    it.

    Empty on a dry run and in full-replacement mode: neither applies anything
    a caller could act on, and the first prints its own comparison. Only the
    incremental apply path reports.
    """
    ffiles = files if files is not None else find_fixtures(alt)
    results = []

    if incremental:
        # Import here to avoid circular imports
        from .incremental import IncrementalFixturesLoader

        loader = IncrementalFixturesLoader(conn, verbose=verbose)
        for f in ffiles:
            # Named before it is parsed, so a failure has something to point
            # at. Nothing below catches anything: a jsonschema error locates
            # the fault inside the instance, a decode error gives a line and
            # column, and a psycopg traceback stops at this loop — none of
            # them says which file. On success the `Applied` line follows.
            write_output(f"{f.name}: loading\n")
            data = _load_data(f, verbose=verbose)
            fixture_type = _get_fixture_type(f)

            if fixture_type == "blueprint":
                # Validate blueprint fixture
                is_blueprint_fixture(data)
                # Use transaction to ensure all-or-nothing behavior
                with conn.transaction():
                    with conn.cursor(row_factory=dict_row) as curs:
                        changes = loader.compare_fixture_data(data, curs=curs)
                        if dry_run:
                            print_comparison_results(changes)
                        else:
                            loader.apply_incremental_changes(
                                changes, curs=curs, filename=f.name
                            )
                            results.append(
                                {
                                    "file": f.name,
                                    "type": fixture_type,
                                    "added": len(changes.added),
                                    "modified": len(changes.modified),
                                    "deprecated": changes.applied_deprecations,
                                    "consolidated": len(changes.consolidated),
                                }
                            )
            elif fixture_type == "tag_description":
                # Validate tag description fixture
                is_tag_description_fixture(data)
                # Handle tag descriptions in incremental mode
                with conn.transaction():
                    with conn.cursor(row_factory=dict_row) as curs:
                        if dry_run:
                            write_output(
                                f"DRY RUN: Would load tag description fixture: {f}\n"
                            )
                        else:
                            count = load_tag_description_fixture(curs, data)
                            write_output(
                                f"{f.name}: Applied {count} tag descriptions\n"
                            )
                            results.append(
                                {"file": f.name, "type": fixture_type, "count": count}
                            )
                            if verbose:
                                write_output(f"Loaded tag description fixture: {f}\n")
            elif fixture_type == "tag_documentation":
                # Validate tag documentation fixture
                is_tag_documentation_fixture(data)
                # Handle tag documentation in incremental mode
                with conn.transaction():
                    with conn.cursor(row_factory=dict_row) as curs:
                        if dry_run:
                            write_output(
                                f"DRY RUN: Would load tag documentation fixture: {f}\n"
                            )
                        else:
                            count = load_tag_documentation_fixture(curs, data)
                            msg = (
                                f"{f.name}: Applied {count} tag documentation entries\n"
                            )
                            write_output(msg)
                            results.append(
                                {"file": f.name, "type": fixture_type, "count": count}
                            )
                            if verbose:
                                write_output(f"Loaded tag documentation fixture: {f}\n")
            elif fixture_type == "guide":
                with conn.transaction():
                    with conn.cursor(row_factory=dict_row) as curs:
                        if dry_run:
                            # A dry run that skipped validation would
                            # report a malformed guide as loadable.
                            check_guide_fixture(data, f.name)
                            write_output(f"DRY RUN: Would load guide: {f}\n")
                        else:
                            key = load_guide_fixture(curs, data, f.name)
                            write_output(f"{f.name}: Applied guide {key}\n")
                            results.append(
                                {"file": f.name, "type": fixture_type, "guide": key}
                            )
            else:
                raise ValueError(f"Unknown fixture type for file: {f}")
    else:
        with conn.cursor(row_factory=dict_row) as curs:
            # Use transaction to ensure all-or-nothing behavior
            with conn.transaction():
                clear_db(curs)
                loaded = [(f, _load_data(f, verbose=verbose)) for f in ffiles]
                for f, data in loaded:
                    if _get_fixture_type(f) == "blueprint":
                        is_blueprint_fixture(data)
                live_md5s = _live_md5s(loaded)
                for f, data in loaded:
                    fixture_type = _get_fixture_type(f)

                    if fixture_type == "blueprint":
                        for rec in data:
                            if _renamed_away(rec, live_md5s):
                                continue
                            load_blueprint_fixture(curs, rec)
                    elif fixture_type == "tag_description":
                        # Validate tag description fixture
                        is_tag_description_fixture(data)
                        count = load_tag_description_fixture(curs, data)
                        write_output(f"{f.name}: Applied {count} tag descriptions\n")
                    elif fixture_type == "tag_documentation":
                        # Validate tag documentation fixture
                        is_tag_documentation_fixture(data)
                        count = load_tag_documentation_fixture(curs, data)
                        write_output(
                            f"{f.name}: Applied {count} tag documentation entries\n"
                        )
                    elif fixture_type == "guide":
                        key = load_guide_fixture(curs, data, f.name)
                        write_output(f"{f.name}: Applied guide {key}\n")
                    else:
                        raise ValueError(f"Unknown fixture type for file: {f}")

    return results


def _live_md5s(loaded: list) -> set:
    """The md5s a live blueprint record carries, in any file of the load."""
    return {
        rec["file_metadata"].get("md5")
        for f, data in loaded
        if _get_fixture_type(f) == "blueprint"
        for rec in data
        if "file_metadata" in rec and not rec.get("deprecated")
    }


def _renamed_away(rec: dict, live_md5s: set) -> bool:
    """A deprecated record whose bytes now live under another path.

    Inserted, it would claim the md5 first or lend the live row its old tags.
    """
    return (
        rec.get("deprecated", False)
        and "file_metadata" in rec
        and rec["file_metadata"].get("md5") in live_md5s
    )


def _load_data(f, verbose=False):
    if verbose:
        write_output(f"Loading {f}\n")
    with open(f, "r") as fh:
        if str(f).endswith(".json"):
            return json.load(fh)
        elif str(f).endswith(".yaml"):
            return safe_load(fh)
        raise ValueError(f"Unsupported file type: {f}")


from .utils import get_words, munge_blueprint, write_output  # noqa: E402


def _munge_blueprint(data: dict):
    return munge_blueprint(data)


def _get_words(data: dict):
    return get_words(data)


def load_blueprint_fixture(curs: cursor, data: dict):
    try:
        bp_data = _munge_blueprint(data)
        bp = blueprint_sql.insert_blueprint(
            curs, bp_data, rescue_md5_conflict=True, words=_get_words(data)
        )
        if bp is None:
            return  # Skip this record if it's a duplicate
        for tag in data["tags"]:

            def insert_tag_to_db(tag_array):
                tag_sql.insert_tag(curs, bp["id"], array_to_tag(tag_array))

            process_tag(tag, insert_tag_to_db)
        for image in data.get("images", []):
            image_sql.insert_image_for_blueprint(curs, bp["id"], _munge_image(image))
    except Exception:
        from pprint import pprint

        print("\nFailed record:")
        pprint(data)
        raise


def load_tag_description_fixture(curs: cursor, data: dict):
    count = 0
    for tag, description in data.items():
        tag_arr = tag_to_array(tag)
        tag_description_sql.upsert_tag_description(curs, tag_arr, description)
        count += 1
    return count


def load_tag_documentation_fixture(curs: cursor, data: dict):
    """Load tag documentation from fixture data.

    Args:
        curs: Database cursor
        data: Dict mapping tag strings to lists of documentation entries

    Returns:
        int: Number of documentation entries created

    A document already stored word for word under its tag and type is
    skipped, so loading the same fixture again adds nothing.
    """
    count = 0
    for tag, documents in data.items():
        tag_arr = tag_to_array(tag)
        stored = {
            (row["document_type"], row["document"])
            for row in tag_documentation_sql.get_tag_documentation(curs, tag_arr)
        }
        for doc in documents:
            document_type = doc.get("document_type", "instructions")
            if (document_type, doc["document"]) in stored:
                continue
            tag_documentation_sql.create_tag_documentation(
                curs,
                tag_arr,
                doc["document"],
                document_type,
                doc.get("is_live", True),
            )
            stored.add((document_type, doc["document"]))
            count += 1

    return count


def check_guide_fixture(data: dict, source: str):
    """Validate a guide document, naming where it came from.

    The validator's messages locate a fault inside the document; the
    author also needs to know which of their guides it is. `source` is
    whatever identifies it to them — a filename from the fixtures
    command, or the upload itself over HTTP.
    """
    try:
        validate_guide_document(data)
    except ValueError as e:
        raise ValueError(f"{source}: {e}") from e


def load_guide_fixture(curs: cursor, data: dict, source: str = "guide") -> str:
    """Load one guide document, validating it before it is written.

    Args:
        curs: Database cursor
        data: A guide document (see openapi/schemas/guide.yaml)
        source: Name of the fixture file, for error messages

    Returns:
        str: The key of the guide that was loaded
    """
    check_guide_fixture(data, source)
    # `hero_image` is authored in the fixture and stored in its own
    # column, so it is validated as part of the document and then lifted
    # out of it. Copied rather than popped: the caller's dict is its own,
    # and `bin/fixtures` hands the same object to the summary it prints.
    document = {k: v for k, v in data.items() if k != "hero_image"}
    guide = guide_sql.upsert_guide(curs, document, data.get("hero_image"))
    return guide["guide_key"]


def _munge_image(image: dict):
    # placeholder for additional work if needed
    return image


def print_comparison_results(changes):
    """Print comparison results in a user-friendly format.

    Only reached on a dry run, which is why deprecations are labelled as
    candidates: the apply step declines to tombstone a row it renames in
    place, and which rows those are is not known until it runs.
    """
    write_output("\nComparison Results:\n")
    write_output(f"  Added: {len(changes.added)}\n")
    write_output(f"  Modified: {len(changes.modified)}\n")
    write_output(f"  Deprecation candidates: {len(changes.deprecated)}\n")
    write_output(f"  Consolidated: {len(changes.consolidated)}\n")

    if changes.added:
        write_output("\nAdded blueprints:\n")
        for item in changes.added:
            if "file_metadata" in item:
                name = item.get("file_metadata", {}).get("full_name", "unknown")
            else:
                name = item.get("name", "unknown")
            write_output(f"  - {name}\n")

    if changes.modified:
        write_output("\nModified blueprints:\n")
        for item in changes.modified:
            if "file_metadata" in item:
                name = item.get("file_metadata", {}).get("full_name", "unknown")
            else:
                name = item.get("name", "unknown")
            write_output(f"  - {name}\n")

    if changes.deprecated:
        write_output("\nDeprecation candidates:\n")
        write_output("  (a candidate renamed in place on apply is not deprecated)\n")
        for item in changes.deprecated:
            name = item.get("full_name", "unknown")
            write_output(f"  - {name}\n")
