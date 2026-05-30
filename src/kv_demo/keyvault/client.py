"""Azure Key Vault clients — lazy, cached **per vault URL**.

The demo can target multiple vaults configured via env. The active vault is
stored in a module-level variable so domain modules (``secrets``, ``keys``,
``certificates``, ``access``) stay parameterless.

Configuration (first match wins):
    AZURE_KEYVAULT_URLS  comma-separated list. Items can be:
                            - a bare URL                  → label derived from host
                            - ``label=https://...``       → explicit label
    AZURE_KEYVAULT_URL   single URL (legacy / fallback)

Switching the active vault::

    from kv_demo.keyvault.client import set_active_vault, reset_clients

    set_active_vault("https://other.vault.azure.net/")
"""

import logging
import os

from azure.keyvault.certificates import CertificateClient
from azure.keyvault.keys import KeyClient
from azure.keyvault.keys.crypto import CryptographyClient
from azure.keyvault.secrets import SecretClient

from kv_demo.auth.credential import get_credential

logger = logging.getLogger(__name__)

# Per-URL caches.
_secret_clients: dict[str, SecretClient] = {}
_certificate_clients: dict[str, CertificateClient] = {}
_key_clients: dict[str, KeyClient] = {}

# Currently selected vault URL (None = derive from env on demand).
_active_url: str | None = None


# ---------------------------------------------------------------- configuration


def _label_from_url(url: str) -> str:
    """Derive a short label from a vault URL (host's first segment)."""
    return url.split("://", 1)[-1].split(".", 1)[0]


def list_configured_vaults() -> list[tuple[str, str]]:
    """Return ``[(label, url), ...]`` of vaults declared in the environment.

    Order is preserved. Duplicates (by URL) are removed.
    """
    seen: set[str] = set()
    out: list[tuple[str, str]] = []

    raw = os.environ.get("AZURE_KEYVAULT_URLS", "").strip()
    if raw:
        for item in (p.strip() for p in raw.split(",") if p.strip()):
            if "=" in item:
                label, _, url = item.partition("=")
                label, url = label.strip(), url.strip()
            else:
                url = item
                label = _label_from_url(url)
            if url and url not in seen:
                seen.add(url)
                out.append((label, url))

    legacy = os.environ.get("AZURE_KEYVAULT_URL", "").strip()
    if legacy and legacy not in seen:
        out.append((_label_from_url(legacy), legacy))

    return out


def get_vault_url() -> str:
    """Return the currently active vault URL, or raise ``ValueError``.

    Resolution order:
        1. The URL set via :func:`set_active_vault`
        2. The first entry returned by :func:`list_configured_vaults`
    """
    if _active_url:
        return _active_url
    vaults = list_configured_vaults()
    if not vaults:
        raise ValueError(
            "AZURE_KEYVAULT_URL not set. Configure either AZURE_KEYVAULT_URL "
            "(single) or AZURE_KEYVAULT_URLS (comma-separated, optional "
            "label=URL syntax)."
        )
    return vaults[0][1]


def set_active_vault(url: str) -> None:
    """Switch the active vault. Per-URL caches are kept; clients for other
    vaults remain reusable. Call :func:`reset_clients` to drop all caches.
    """
    global _active_url  # noqa: PLW0603
    _active_url = url.strip() or None


# ---------------------------------------------------------------- clients


def get_secret_client() -> SecretClient:
    """Return a SecretClient for the active vault (cached per URL)."""
    url = get_vault_url()
    client = _secret_clients.get(url)
    if client is None:
        client = SecretClient(vault_url=url, credential=get_credential())
        _secret_clients[url] = client
    return client


def get_certificate_client() -> CertificateClient:
    """Return a CertificateClient for the active vault (cached per URL)."""
    url = get_vault_url()
    client = _certificate_clients.get(url)
    if client is None:
        client = CertificateClient(vault_url=url, credential=get_credential())
        _certificate_clients[url] = client
    return client


def get_key_client() -> KeyClient:
    """Return a KeyClient for the active vault (cached per URL)."""
    url = get_vault_url()
    client = _key_clients.get(url)
    if client is None:
        client = KeyClient(vault_url=url, credential=get_credential())
        _key_clients[url] = client
    return client


def get_crypto_client(key_id: str) -> CryptographyClient:
    """Return a CryptographyClient bound to a specific key id (versioned URI)."""
    return CryptographyClient(key_id, get_credential())


def keyvault_health() -> bool:
    """Return True if the active vault is reachable.

    Uses ``list_properties_of_secrets`` — does NOT read any secret value.
    """
    try:
        client = get_secret_client()
        next(iter(client.list_properties_of_secrets()), None)
        return True
    except Exception:
        logger.debug("keyvault_health failed", exc_info=True)
        return False


def reset_clients() -> None:
    """Drop all cached clients (used after RBAC changes or vault switch)."""
    _secret_clients.clear()
    _certificate_clients.clear()
    _key_clients.clear()
