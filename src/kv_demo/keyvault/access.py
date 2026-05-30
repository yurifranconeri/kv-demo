"""Control-plane helpers: Key Vault data-plane RBAC role assignments.

This module exists to **demonstrate** the control plane vs data plane split:
the same identity that owns a vault still cannot read its secrets until a
data-plane role (e.g. ``Key Vault Administrator``) is assigned.

Requires ``AZURE_SUBSCRIPTION_ID`` in the environment. The signed-in user
must have ``Microsoft.Authorization/roleAssignments/write`` (Owner / User
Access Administrator / Role Based Access Control Administrator).
"""

from __future__ import annotations

import logging
import os
import time
import uuid

from azure.core.exceptions import ResourceNotFoundError
from azure.mgmt.authorization import AuthorizationManagementClient
from azure.mgmt.keyvault import KeyVaultManagementClient

from kv_demo.auth.credential import decode_token_claims, get_credential

from .client import get_vault_url, keyvault_health, reset_clients

logger = logging.getLogger(__name__)

# Built-in Azure role definitions (stable GUIDs, documented by Microsoft).
# Reference: https://learn.microsoft.com/azure/role-based-access-control/built-in-roles
ROLE_DEFINITIONS: dict[str, str] = {
    "Key Vault Administrator": "00482a5a-887f-4fb3-b363-3b7fe8e74483",
    "Key Vault Secrets Officer": "b86a8fe4-44ce-4948-aee5-eccb2c155cd7",
    "Key Vault Secrets User": "4633458b-17de-408a-b874-0445c86b69e6",
    "Key Vault Certificates Officer": "a4417e6f-fecd-4de8-b567-7b0420556985",
    "Key Vault Crypto Officer": "14b46e9e-c2b7-41b4-b07b-48a6ebf60603",
    "Key Vault Crypto User": "12338af0-0e69-4776-bea7-57ae8d297424",
    "Key Vault Reader": "21090545-7ca7-4776-b22c-e363652d74d2",
}

# Process-wide cache resolving any role definition GUID to its display name
# (covers built-ins like Owner, Contributor, RBAC Admin etc. without hard-coding).
_ROLE_NAME_CACHE: dict[str, str] = {v: k for k, v in ROLE_DEFINITIONS.items()}


def _vault_name() -> str:
    """Extract vault name from the configured URL."""
    # Format: https://<name>.vault.azure.net/
    return get_vault_url().split("://", 1)[-1].split(".", 1)[0]


def get_subscription_id() -> str:
    """Return the configured subscription id or auto-detect via Azure CLI.

    Resolution order:
      1. ``AZURE_SUBSCRIPTION_ID`` environment variable.
      2. ``az account show --query id -o tsv`` (works after ``az login``).
    """
    sub = os.environ.get("AZURE_SUBSCRIPTION_ID", "").strip()
    if sub:
        return sub

    try:
        import shutil
        import subprocess

        az = shutil.which("az")
        if az:
            out = subprocess.run(  # noqa: S603 — fixed args, trusted CLI
                [az, "account", "show", "--query", "id", "-o", "tsv"],
                capture_output=True,
                text=True,
                timeout=5,
                check=False,
            )
            if out.returncode == 0 and out.stdout.strip():
                detected = out.stdout.strip()
                # Cache for the rest of the process so downstream calls don't
                # re-shell out.
                os.environ["AZURE_SUBSCRIPTION_ID"] = detected
                return detected
    except Exception:  # noqa: BLE001 — auto-detect is best-effort
        logger.debug("az account show failed", exc_info=True)

    raise ValueError(
        "AZURE_SUBSCRIPTION_ID not set and `az account show` did not return "
        "a subscription. Run `az login` or set the env var explicitly."
    )


def get_current_user() -> dict[str, str]:
    """Return the principal id (oid), tenant and display name of the
    signed-in identity."""
    token = get_credential().get_token("https://management.azure.com/.default")
    claims = decode_token_claims(token.token)
    return {
        "oid": claims.get("oid", ""),
        "tid": claims.get("tid", ""),
        "name": claims.get("name", ""),
        "upn": claims.get("upn", claims.get("unique_name", "")),
    }


def get_vault_resource_id() -> str:
    """Locate the vault in the configured subscription and return its full
    Azure resource id."""
    sub = get_subscription_id()
    name = _vault_name()
    mgmt = KeyVaultManagementClient(get_credential(), sub)
    for v in mgmt.vaults.list_by_subscription():
        if v.name == name:
            return v.id
    raise LookupError(
        f"Vault {name!r} not found in subscription {sub}. "
        "Check AZURE_SUBSCRIPTION_ID and that you have control-plane access."
    )


def list_role_assignments(
    scope: str,
    principal_id: str | None = None,
    *,
    only_this_scope: bool = False,
) -> list[dict]:
    """List role assignments visible at ``scope``.

    Args:
        scope: Resource id used as RBAC scope.
        principal_id: When given, narrow to this principal.
        only_this_scope: When True, hide assignments inherited from a parent
            scope (subscription / resource group). Useful to focus the demo on
            what was set explicitly on the vault.
    """
    sub = get_subscription_id()
    auth = AuthorizationManagementClient(get_credential(), sub)

    out: list[dict] = []
    iterator = (
        auth.role_assignments.list_for_scope(scope, filter=f"principalId eq '{principal_id}'")
        if principal_id
        else auth.role_assignments.list_for_scope(scope)
    )
    for ra in iterator:
        if only_this_scope and (ra.scope or "").rstrip("/") != scope.rstrip("/"):
            continue
        role_id = (ra.role_definition_id or "").rsplit("/", 1)[-1]
        out.append(
            {
                "name": ra.name,  # GUID — needed to delete
                "principal_id": ra.principal_id,
                "principal_type": ra.principal_type,
                "role_id": role_id,
                "role_name": _resolve_role_name(auth, role_id),
                "scope": ra.scope,
                "scope_kind": _scope_kind(ra.scope or ""),
            }
        )
    return out


def _resolve_role_name(auth: AuthorizationManagementClient, role_id: str) -> str:
    """Resolve a role definition GUID to its display name (cached)."""
    if role_id in _ROLE_NAME_CACHE:
        return _ROLE_NAME_CACHE[role_id]
    try:
        rd = auth.role_definitions.get_by_id(f"/providers/Microsoft.Authorization/roleDefinitions/{role_id}")
        name = rd.role_name or role_id
    except Exception:  # noqa: BLE001 — best effort lookup
        name = role_id
    _ROLE_NAME_CACHE[role_id] = name
    return name


def _scope_kind(scope: str) -> str:
    """Classify a scope string as subscription / resourceGroup / resource."""
    if "/providers/" in scope and "/vaults/" in scope:
        return "vault"
    if "/resourceGroups/" in scope.lower():
        return "resourceGroup"
    if scope.startswith("/subscriptions/"):
        return "subscription"
    return "other"


def assign_role(scope: str, principal_id: str, role_name: str) -> dict:
    """Create a role assignment at ``scope`` for the given principal.

    Idempotent: if the assignment already exists, returns it with
    ``created=False``; otherwise returns the new one with ``created=True``.
    """
    if role_name not in ROLE_DEFINITIONS:
        raise ValueError(f"Unknown role {role_name!r}. Known: {sorted(ROLE_DEFINITIONS)}")
    sub = get_subscription_id()
    auth = AuthorizationManagementClient(get_credential(), sub)
    role_def_id = (
        f"/subscriptions/{sub}/providers/Microsoft.Authorization/roleDefinitions/{ROLE_DEFINITIONS[role_name]}"
    )

    # Check for existing assignment first (cheaper than handling the conflict).
    for existing in list_role_assignments(scope, principal_id, only_this_scope=True):
        if existing["role_name"] == role_name:
            logger.info("Role %r already assigned at %s.", role_name, scope)
            return {**existing, "created": False}

    ra = auth.role_assignments.create(
        scope=scope,
        role_assignment_name=str(uuid.uuid4()),
        parameters={
            "properties": {
                "roleDefinitionId": role_def_id,
                "principalId": principal_id,
                "principalType": "User",
            }
        },
    )
    logger.info("Assigned %r to %s at %s.", role_name, principal_id, scope)
    return {
        "name": ra.name,
        "principal_id": ra.principal_id,
        "role_id": ROLE_DEFINITIONS[role_name],
        "role_name": role_name,
        "scope": ra.scope,
        "created": True,
    }


def remove_role(scope: str, principal_id: str, role_name: str) -> bool:
    """Delete the assignment of ``role_name`` for ``principal_id`` at ``scope``.

    Returns True if something was deleted, False if the assignment did not
    exist.
    """
    if role_name not in ROLE_DEFINITIONS:
        raise ValueError(f"Unknown role {role_name!r}.")
    sub = get_subscription_id()
    auth = AuthorizationManagementClient(get_credential(), sub)

    deleted = False
    for ra in list_role_assignments(scope, principal_id):
        if ra["role_name"] != role_name:
            continue
        try:
            auth.role_assignments.delete(scope=scope, role_assignment_name=ra["name"])
            deleted = True
            logger.info("Removed %r from %s at %s.", role_name, principal_id, scope)
        except ResourceNotFoundError:
            pass
    return deleted


# ---------------------------------------------------------------- vault props


def get_vault_properties() -> dict:
    """Return security-relevant control-plane properties of the configured vault.

    Includes: SKU, RBAC vs Access Policies, soft-delete, purge protection,
    public network access. Raises if the caller lacks Reader on the vault.
    """
    sub = get_subscription_id()
    name = _vault_name()
    mgmt = KeyVaultManagementClient(get_credential(), sub)
    # The vault id is needed to call .get(); list once to find the RG.
    rg = None
    for v in mgmt.vaults.list_by_subscription():
        if v.name == name:
            # parse rg from id
            parts = (v.id or "").split("/")
            if "resourceGroups" in parts:
                rg = parts[parts.index("resourceGroups") + 1]
            break
    if rg is None:
        raise LookupError(f"Vault {name!r} not found in subscription {sub}.")

    v = mgmt.vaults.get(rg, name)
    p = v.properties
    soft_delete = bool(getattr(p, "enable_soft_delete", False))
    purge_protect = bool(getattr(p, "enable_purge_protection", False) or False)
    if not soft_delete:
        recovery_level = "Purgeable"
    elif purge_protect:
        recovery_level = "Recoverable+ProtectedSubscription"
    else:
        recovery_level = "Recoverable+Purgeable"
    return {
        "name": v.name,
        "location": v.location,
        "resource_group": rg,
        "sku": getattr(p.sku, "name", None) if p.sku else None,
        "rbac_authorization": bool(getattr(p, "enable_rbac_authorization", False)),
        "soft_delete_enabled": soft_delete,
        "soft_delete_retention_days": getattr(p, "soft_delete_retention_in_days", None),
        "purge_protection": purge_protect,
        "recovery_level": recovery_level,
        "public_network_access": getattr(p, "public_network_access", None),
        "tenant_id": getattr(p, "tenant_id", None),
    }


# ---------------------------------------------------------------- propagation


def wait_for_data_plane(timeout_s: float = 90, interval_s: float = 3) -> bool:
    """Poll the data plane until ``keyvault_health()`` succeeds or timeout.

    Useful right after assigning an RBAC role: propagation usually completes
    within ~30s but the SLA Microsoft documents is up to 5 min.
    """
    deadline = time.monotonic() + timeout_s
    reset_clients()
    while time.monotonic() < deadline:
        if keyvault_health():
            return True
        time.sleep(interval_s)
        reset_clients()
    return False
