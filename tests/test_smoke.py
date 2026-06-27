"""Minimal smoke tests. Real script-level tests live next to each script as it lands."""

import importlib


def test_colour_science_imports():
    mod = importlib.import_module("colour")
    assert hasattr(mod, "SDS_ILLUMINANTS")
