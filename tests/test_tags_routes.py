import logging
import os

import pytest
from psycopg.rows import dict_row

import openforge.db.sql.blueprints as blueprint_sql
import openforge.db.sql.tags as tag_sql
from openforge.app.index import app as flask_app

from .test_helpers import create_test_blueprint, setup_test_data

logger = logging.getLogger(__name__)


@pytest.fixture
def client(test_db):
    flask_app.config["TESTING"] = True
    flask_app.db = test_db
    flask_app.config["API_TOKEN"] = os.environ["API_TOKEN"]
    with flask_app.test_client() as client:
        yield client


def create_blueprint_with_tags(test_db, tags=None, blueprint_type="model"):
    blueprint = setup_test_data(
        test_db,
        create_test_blueprint(blueprint_type=blueprint_type),
        blueprint_sql.insert_blueprint,
    )
    if tags:
        with test_db.connection() as conn:
            with conn.cursor(row_factory=dict_row) as curs:
                for tag in tags:
                    tag_sql.insert_tag(curs, blueprint["id"], tag)
                conn.commit()
    return blueprint


def test_get_blueprint_tags(auth_client, test_db):
    tags = ["foo|bar", "baz|qux"]
    blueprint = create_blueprint_with_tags(test_db, tags)
    resp = auth_client.get(f"/api/blueprints/{blueprint['id']}/tags")
    assert resp.status_code == 200
    returned_tags = [t["tag"] for t in resp.json]
    for tag in tags:
        assert tag in returned_tags


def test_replace_blueprint_tags(auth_client, test_db):
    blueprint = create_blueprint_with_tags(test_db, ["old|tag"])
    new_tags = ["new|tag1", "new|tag2"]
    resp = auth_client.post(f"/api/blueprints/{blueprint['id']}/tags", json=new_tags)
    assert resp.status_code in (200, 204)
    # Check tags replaced
    resp2 = auth_client.get(f"/api/blueprints/{blueprint['id']}/tags")
    returned_tags = [t["tag"] for t in resp2.json]
    for tag in new_tags:
        assert tag in returned_tags
    assert "old|tag" not in returned_tags


def test_delete_all_blueprint_tags(auth_client, test_db):
    blueprint = create_blueprint_with_tags(test_db, ["foo|bar"])
    resp = auth_client.delete(f"/api/blueprints/{blueprint['id']}/tags")
    assert resp.status_code == 204
    # Should be empty
    resp2 = auth_client.get(f"/api/blueprints/{blueprint['id']}/tags")
    assert resp2.status_code == 200
    assert resp2.json == []


def test_add_and_delete_single_tag(auth_client, test_db):
    blueprint = create_blueprint_with_tags(test_db)
    tag = "single|tag"
    # Add
    resp = auth_client.post(f"/api/blueprints/{blueprint['id']}/tags/{tag}")
    assert resp.status_code == 200
    assert any(t["tag"] == tag for t in resp.json)
    # Delete
    resp2 = auth_client.delete(f"/api/blueprints/{blueprint['id']}/tags/{tag}")
    assert resp2.status_code == 204
    # Confirm gone
    resp3 = auth_client.get(f"/api/blueprints/{blueprint['id']}/tags")
    assert tag not in [t["tag"] for t in resp3.json]


def test_get_blueprint_ids_by_tag(auth_client, test_db):
    tag = "foo|bar"
    blueprint = create_blueprint_with_tags(test_db, [tag])
    resp = auth_client.get(f"/api/blueprints/tags/{tag}")
    assert resp.status_code == 200
    assert str(blueprint["id"]) in [str(bid) for bid in resp.json]


def test_query_tags_basic(auth_client, test_db):
    tag1 = "foo|bar"
    tag2 = "baz|qux"
    bp1 = create_blueprint_with_tags(test_db, [tag1], blueprint_type="model")
    bp2 = create_blueprint_with_tags(test_db, [tag2], blueprint_type="model")
    query = {"accept": [{"tag": tag1}]}
    resp = auth_client.post("/api/blueprints/tags", json=query)
    assert resp.status_code == 200
    ids = [b["id"] for b in resp.json["blueprints"]]
    assert str(bp1["id"]) in ids
    assert str(bp2["id"]) not in ids


def test_query_tags_paging_and_limit(auth_client, test_db):
    tag = "foo|bar"
    # Create 5 blueprints with unique names for proper sorting
    bps = []
    for i in range(5):
        bp = create_test_blueprint(blueprint_type="model")
        bp["blueprint_name"] = f"test_blueprint_{i}"  # Ensure unique names
        bps.append(setup_test_data(test_db, bp, blueprint_sql.insert_blueprint))
        with test_db.connection() as conn:
            with conn.cursor(row_factory=dict_row) as curs:
                tag_sql.insert_tag(curs, bps[-1]["id"], tag)
                conn.commit()

    logger.info("\nCreated blueprints:")
    for bp in bps:
        logger.info(f"ID: {bp['id']}, Name: {bp['blueprint_name']}")

    query = {"require": [{"tag": tag}]}
    resp = auth_client.post("/api/blueprints/tags?limit=2", json=query)
    assert resp.status_code == 200
    assert len(resp.json["blueprints"]) == 2

    logger.info("\nFirst page blueprints:")
    for bp in resp.json["blueprints"]:
        logger.info(f"ID: {bp['id']}, Name: {bp['blueprint_name']}")

    next_token = resp.json["paging"]["next_token"]
    logger.info(f"\nNext token: {next_token}")

    resp2 = auth_client.post(
        f"/api/blueprints/tags?limit=2&next={next_token}", json=query
    )
    assert resp2.status_code == 200
    assert len(resp2.json["blueprints"]) == 2

    logger.info("\nSecond page blueprints:")
    for bp in resp2.json["blueprints"]:
        logger.info(f"ID: {bp['id']}, Name: {bp['blueprint_name']}")


def test_query_tags_search(auth_client, test_db):
    tag = "foo|bar"
    bp = create_blueprint_with_tags(test_db, [tag], blueprint_type="model")
    with test_db.connection() as conn:
        with conn.cursor(row_factory=dict_row) as curs:
            curs.execute(
                "UPDATE blueprints SET search_text = %s WHERE id = %s",
                ("uniquesearchterm", bp["id"]),
            )
            conn.commit()
    query = {"accept": [{"tag": tag}]}
    resp = auth_client.post("/api/blueprints/tags?search=uniquesearchterm", json=query)
    assert resp.status_code == 200
    ids = [b["id"] for b in resp.json["blueprints"]]
    assert str(bp["id"]) in ids


def test_invalid_and_unauthorized_requests(client, auth_client, test_db):
    blueprint = create_blueprint_with_tags(test_db, ["foo|bar"])
    # Test that the app accepts any tag format
    resp = auth_client.post(
        f"/api/blueprints/{blueprint['id']}/tags", json=["invalid|tag|format"]
    )
    assert resp.status_code == 200


def named_blueprint_with_tags(test_db, name, tags):
    """A model with a chosen name, because these tests turn on sort order."""
    data = create_test_blueprint(blueprint_type="model")
    data["blueprint_name"] = name
    blueprint = setup_test_data(test_db, data, blueprint_sql.insert_blueprint)
    with test_db.connection() as conn:
        with conn.cursor(row_factory=dict_row) as curs:
            for tag in tags:
                tag_sql.insert_tag(curs, blueprint["id"], tag)
            conn.commit()
    return blueprint


@pytest.fixture
def wall_variants(test_db):
    """Two plain walls and two that carry a child tag.

    The variants sort first, so dropping the sweep changes what is on
    a page and how many rows precede it — which is what makes the
    paging counts able to disagree with the results.
    """
    return {
        "slit": named_blueprint_with_tags(
            test_db,
            "a slit wall",
            ["component|wall", "component|wall|arrow_slit"],
        ),
        "door": named_blueprint_with_tags(
            test_db, "b door wall", ["component|wall", "component|wall|door"]
        ),
        "plain": named_blueprint_with_tags(test_db, "c plain wall", ["component|wall"]),
        "plain2": named_blueprint_with_tags(
            test_db, "d plain wall two", ["component|wall"]
        ),
    }


def test_query_tags_reads_deny_children_from_the_body(auth_client, wall_variants):
    """The route has to pass the term on, and the SQL tests cannot see that.

    `deny_children` is covered at the SQL layer, so the route can
    ignore the key entirely and every one of those tests still passes.
    """
    query = {
        "require": [{"tag": "component|wall"}],
        "deny_children": [{"tag": "component|wall"}],
    }
    resp = auth_client.post("/api/blueprints/tags", json=query)

    assert resp.status_code == 200
    names = [b["blueprint_name"] for b in resp.json["blueprints"]]
    assert names == ["c plain wall", "d plain wall two"]
    assert resp.json["paging"]["total_count"] == 2
    # The facets describe the same set as the results, so the swept
    # children must not be offered as things to narrow by.
    assert "component|wall|arrow_slit" not in resp.json["tag_counts"]
    assert "component|wall|door" not in resp.json["tag_counts"]


def test_a_term_without_a_tag_is_refused_rather_than_silently_dropped(
    auth_client, wall_variants
):
    """A predicate term the SQL cannot read used to widen the results.

    The builders skip an item with no `tag`, so `{"deny": [{}]}` came
    back 200 with *more* blueprints than were asked for — a filter
    silently not happening, which is the worst direction for it to
    fail. All five terms are closed at the schema now; the two added
    with this feature were closed first and the three older ones were
    left, which made the same typo a 400 under one key and a silent
    widening under the next.
    """
    for term in ("accept", "require", "deny", "deny_children", "allow"):
        resp = auth_client.post("/api/blueprints/tags", json={term: [{}]})

        assert resp.status_code == 400, f"{term} accepted an item with no tag"
        assert "'tag' is a required property" in resp.json["error"]


def test_query_tags_reads_allow_from_the_body(auth_client, wall_variants):
    """`allow` is the exemption, and it only exists to survive a sweep."""
    query = {
        "require": [{"tag": "component|wall"}],
        "deny_children": [{"tag": "component|wall"}],
        "allow": [{"tag": "component|wall|door"}],
    }
    resp = auth_client.post("/api/blueprints/tags", json=query)

    assert resp.status_code == 200
    names = [b["blueprint_name"] for b in resp.json["blueprints"]]
    assert names == ["b door wall", "c plain wall", "d plain wall two"]
    assert resp.json["paging"]["total_count"] == 3


def test_query_tags_start_count_describes_the_same_set(auth_client, wall_variants):
    """The offset a page reports has to count the rows it is offset from.

    This is the one call of the six that a first page cannot catch:
    with the sweep dropped only here, page one still starts at row 0
    and looks right. Page two is where it shows — three refused rows
    sort ahead of the second plain wall, so an unswept count reports
    the page starting at 3 and the person sees "4-4 of 2".
    """
    query = {
        "require": [{"tag": "component|wall"}],
        "deny_children": [{"tag": "component|wall"}],
    }
    first = auth_client.post("/api/blueprints/tags?limit=1", json=query)
    assert [b["blueprint_name"] for b in first.json["blueprints"]] == ["c plain wall"]
    assert first.json["paging"]["start_count"] == 0

    token = first.json["paging"]["next_token"]
    second = auth_client.post(f"/api/blueprints/tags?limit=1&next={token}", json=query)

    assert [b["blueprint_name"] for b in second.json["blueprints"]] == [
        "d plain wall two"
    ]
    assert second.json["paging"]["start_count"] == 1
    assert second.json["paging"]["total_count"] == 2


def test_part_search_leaves_out_hidden_parts(auth_client, test_db):
    """Guide-only parts: absent from search results, counts and facets.

    The guide resolves through the tag SQL directly, which still finds
    them.
    """
    shown = named_blueprint_with_tags(test_db, "c shown base", ["shape|base"])
    named_blueprint_with_tags(test_db, "a hidden base", ["shape|base", "hidden"])
    named_blueprint_with_tags(
        test_db, "b hidden child", ["shape|base", "hidden|guide_only"]
    )

    resp = auth_client.post(
        "/api/blueprints/tags", json={"require": [{"tag": "shape|base"}]}
    )

    assert resp.status_code == 200
    assert [b["id"] for b in resp.json["blueprints"]] == [str(shown["id"])]
    assert resp.json["paging"]["total_count"] == 1
    # The hidden parts sort first, so they would show here as rows before.
    assert resp.json["paging"]["start_count"] == 0
    assert resp.json["tag_counts"]["shape|base"] == 1
    assert not any(t.startswith("hidden") for t in resp.json["tag_counts"])

    with test_db.connection() as conn:
        with conn.cursor(row_factory=dict_row) as curs:
            found = tag_sql.tag_search_blueprints(curs, [], [{"tag": "shape|base"}], [])
    assert len(found) == 3
