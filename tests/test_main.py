"""Tests for the Streamlit app -- uses AppTest (no server needed).

Marked as ``smoke`` because rendering ``main.py`` triggers real Azure calls
(token acquisition + secret listing) when ``AZURE_KEYVAULT_URL`` points to a
live vault. Run with ``pytest -m smoke`` after ``az login`` and with a
reachable vault.
"""

import pytest
from streamlit.testing.v1 import AppTest

# Real Azure calls happen on render when AZURE_KEYVAULT_URL points to a live
# vault, so allow generous time for token + listing roundtrips.
_TIMEOUT_S = 60

pytestmark = pytest.mark.smoke


def test_app_loads() -> None:
    """App should load without errors."""
    at = AppTest.from_file("src/kv_demo/main.py")
    at.run(timeout=_TIMEOUT_S)
    assert not at.exception


def test_has_title() -> None:
    """App should have a title."""
    at = AppTest.from_file("src/kv_demo/main.py")
    at.run(timeout=_TIMEOUT_S)
    assert len(at.title) > 0
