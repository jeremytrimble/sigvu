"""Pure tests for custom-column data model: json-path resolver, (de)serialization, filters."""

import pytest

from sigvu.custom_columns import (
    ColumnFilter,
    CustomColumnDef,
    decode_columns,
    encode_columns,
    resolve_json_path,
)


@pytest.mark.parametrize(
    "obj, path, want",
    [
        ({"a": 1}, "a", 1),
        ({"a": {"b": 2}}, "a.b", 2),
        ({"a": [10, 20, 30]}, "a[1]", 20),
        ({"a": [{"b": 7}]}, "a[0].b", 7),
        ({"a": {"b": None}}, "a.b", None),
        ({"a": 1}, "a.b", None),  # descend into non-dict -> None
        ({"a": 1}, "missing", None),
        ({}, "a[0]", None),  # index into missing -> None
        ({"a": "x"}, "a[0]", None),  # index into non-list -> None
    ],
)
def test_resolve_json_path(obj, path, want):
    assert resolve_json_path(obj, path) == want


def test_encode_decode_roundtrip():
    defs = [
        CustomColumnDef(name="SNR", json_path="metrics.snr_db"),
        CustomColumnDef(name="Mode", json_path="tx.mode"),
    ]
    assert decode_columns(encode_columns(defs)) == defs
    assert decode_columns("garbage") == []
    assert decode_columns("") == []


def test_filter_matches_range():
    f = ColumnFilter(kind="range", min=1.0, max=3.0)
    assert f.accepts(2.0)
    assert not f.accepts(0.5)
    assert not f.accepts(None)
    assert not f.accepts("x")
    open_lo = ColumnFilter(kind="range", max=3.0)
    assert open_lo.accepts(-100.0)


def test_filter_matches_values():
    keep = ColumnFilter(kind="values", values={"a", "b"}, exclude=False)
    assert keep.accepts("a") and not keep.accepts("c") and not keep.accepts(None)
    omit = ColumnFilter(kind="values", values={"a"}, exclude=True)
    assert not omit.accepts("a") and omit.accepts("c") and omit.accepts(None)
