"""Shared fixtures across all tests."""

# -- dropwsl:imports --
import pytest

# -- dropwsl:fixtures --


@pytest.fixture(autouse=True)
def _reset_keyvault_client_state():
    """Reset module-level state in ``kv_demo.keyvault.client`` between tests.

    The client module caches per-URL clients **and** the active vault URL
    (``_active_url``) at module scope. Without isolation, a test that loads
    ``main.py`` (which calls ``set_active_vault``) leaves the active URL set
    for subsequent tests, breaking assertions that depend on a clean env.
    """
    from kv_demo.keyvault import client as client_mod

    client_mod.reset_clients()
    client_mod._active_url = None
    yield
    client_mod.reset_clients()
    client_mod._active_url = None


def _azure_credential_available() -> bool:
    """Check if Azure credentials are available (cached, not per-call)."""
    try:
        from azure.identity import DefaultAzureCredential

        DefaultAzureCredential().get_token("https://management.azure.com/.default")
        return True
    except Exception:
        return False


_AZURE_AVAILABLE: bool | None = None


@pytest.fixture
def requires_azure():
    """Skip test if Azure credentials are not available."""
    global _AZURE_AVAILABLE  # noqa: PLW0603
    if _AZURE_AVAILABLE is None:
        _AZURE_AVAILABLE = _azure_credential_available()
    if not _AZURE_AVAILABLE:
        pytest.skip("Azure credentials not available -- run 'az login'")


pytest_plugins: list[str] = [
    # -- dropwsl:plugins --
]
