"""Key Vault package — Azure Key Vault secret management.

Public API:
  - get_secret_client()  — lazy SecretClient singleton
  - keyvault_health()    — True if the vault is reachable
  - list_secrets()       — list secret metadata (no values)
  - get_secret(name, reveal=False)  — secret metadata; value only when reveal=True

CLI:
  python -m kv_demo.keyvault   # validates config, prints health, lists secrets

This package is **pure domain** — it never imports streamlit or any HTTP
framework. Presentation lives in ``kv_demo.ui`` (Streamlit). The same domain
can be wired into a CLI, a notebook, a script or any HTTP framework of your
choice.
"""

from .client import (
    get_certificate_client,
    get_crypto_client,
    get_key_client,
    get_secret_client,
    get_vault_url,
    keyvault_health,
)
from .secrets import (
    delete_secret,
    get_active_credential,
    get_secret,
    list_deleted_secrets,
    list_secrets,
    list_versions,
    recover_secret,
    rotate_dual,
    rotate_single,
    set_secret,
    update_tags,
)

__all__ = [
    "delete_secret",
    "get_active_credential",
    "get_certificate_client",
    "get_crypto_client",
    "get_key_client",
    "get_secret",
    "get_secret_client",
    "get_vault_url",
    "keyvault_health",
    "list_deleted_secrets",
    "list_secrets",
    "list_versions",
    "recover_secret",
    "rotate_dual",
    "rotate_single",
    "set_secret",
    "update_tags",
]
