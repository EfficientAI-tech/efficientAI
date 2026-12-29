"""Sharded import row filter scatter-gather tests."""

from __future__ import annotations

from types import SimpleNamespace
from unittest.mock import MagicMock, patch
from uuid import uuid4

from app.db_sharding.scatter_gather import (
    SliceCount,
    fetch_call_import_rows_filtered_page,
    fetch_call_import_rows_page,
    merge_rows_by_index,
    plan_slice_page,
)


def test_merge_rows_by_index_sorts():
    rows = [
        SimpleNamespace(row_index=2),
        SimpleNamespace(row_index=0),
        SimpleNamespace(row_index=1),
    ]
    ordered = merge_rows_by_index(rows)
    assert [int(r.row_index) for r in ordered] == [0, 1, 2]


def test_plan_slice_page_skips_a_hole_inside_the_first_slice():
    windows = plan_slice_page(
        [
            SliceCount(0, "s1", 2),
            SliceCount(1, "s2", 100),
        ],
        offset=1,
        limit=2,
    )
    assert [(w.shard_id, w.slice_id, w.local_offset, w.limit) for w in windows] == [
        ("s1", 0, 1, 1),
        ("s2", 1, 0, 1),
    ]


def test_plan_slice_page_past_first_slice_ignores_other_slices():
    windows = plan_slice_page(
        [
            SliceCount(0, "s1", 500),
            SliceCount(1, "s2", 500),
            SliceCount(2, "s3", 45),
        ],
        offset=500,
        limit=100,
    )
    assert [(w.shard_id, w.slice_id, w.local_offset, w.limit) for w in windows] == [
        ("s2", 1, 0, 100),
    ]


def test_page_past_first_slice_does_not_read_other_shard_bodies():
    catalog_db = MagicMock()
    call_import_id = uuid4()
    loaded = SimpleNamespace(row_index=500, id=uuid4())

    with patch(
        "app.db_sharding.scatter_gather.is_sharding_enabled",
        return_value=True,
    ):
        with patch(
            "app.db_sharding.scatter_gather._collect_import_slice_counts",
            return_value=[
                SliceCount(0, "s1", 500),
                SliceCount(1, "s2", 40),
            ],
        ):
            with patch(
                "app.db_sharding.scatter_gather._load_call_import_slice_window",
                return_value=[loaded],
            ) as load_window:
                page = fetch_call_import_rows_page(
                    catalog_db,
                    call_import_id,
                    offset=500,
                    limit=10,
                )

    assert page == [loaded]
    assert load_window.call_count == 1
    assert load_window.call_args.args[0] == "s2"


