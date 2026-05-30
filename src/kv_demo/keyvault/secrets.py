"""Key Vault secret discovery, lifecycle and rotation.

Public API:
  list_secrets / get_secret / get_secret_version / list_versions
  set_secret / update_tags
  delete_secret / list_deleted_secrets / recover_secret
  rotate_single / rotate_dual / get_active_credential

Defaults to metadata-only. Reading values requires `reveal=True`
and emits a WARNING log entry — secret values must never leak by accident.
"""

import logging
import re
from datetime import datetime
from typing import Any

from .client import get_secret_client

logger = logging.getLogger(__name__)

# Azure Key Vault object name rules: 1-127 chars, [0-9a-zA-Z-]
_NAME_RE = re.compile(r"^[0-9a-zA-Z-]{1,127}$")

# Convention used by the dual-credential rotation pattern.
ACTIVE_TAG = "role"
ACTIVE_VALUE = "active"
STANDBY_VALUE = "standby"


def _validate_name(name: str) -> None:
    if not isinstance(name, str) or not _NAME_RE.match(name):
        raise ValueError(f"Invalid secret name: {name!r}. Must be 1-127 characters, [0-9a-zA-Z-] only.")


def _props_to_dict(props: Any) -> dict:
    """Serialize SecretProperties to a JSON-safe dict (metadata only)."""
    return {
        "name": props.name,
        "id": str(props.id) if props.id else None,
        "version": props.version,
        "enabled": props.enabled,
        "content_type": props.content_type,
        "tags": dict(props.tags) if props.tags else {},
        "not_before": props.not_before.isoformat() if props.not_before else None,
        "expires_on": props.expires_on.isoformat() if props.expires_on else None,
        "created_on": props.created_on.isoformat() if props.created_on else None,
        "updated_on": props.updated_on.isoformat() if props.updated_on else None,
    }


# --------------------------------------------------------------------- list/get


def list_secrets(enabled_only: bool = True) -> list[dict]:
    """List all secret metadata in the vault. Values are NEVER included."""
    client = get_secret_client()
    out: list[dict] = []
    for props in client.list_properties_of_secrets():
        if enabled_only and props.enabled is False:
            continue
        out.append(_props_to_dict(props))
    return out


def list_versions(name: str) -> list[dict]:
    """List all versions of a given secret (metadata only)."""
    _validate_name(name)
    client = get_secret_client()
    return [_props_to_dict(p) for p in client.list_properties_of_secret_versions(name)]


def get_secret(name: str, reveal: bool = False, version: str | None = None) -> dict:
    """Get a secret. By default returns metadata only.

    Args:
        name: Secret name (1-127 chars, [0-9a-zA-Z-]).
        reveal: When True, includes the secret value and logs a WARNING.
        version: Specific version; defaults to latest.
    """
    _validate_name(name)
    client = get_secret_client()
    try:
        secret = client.get_secret(name, version=version) if version else client.get_secret(name)
    except Exception as exc:
        if "SecretNotFound" in repr(exc) or "NotFound" in repr(exc):
            raise KeyError(f"Secret not found: {name!r}") from exc
        raise

    result = _props_to_dict(secret.properties)
    if reveal:
        logger.warning("Secret value revealed for %r — caller must handle it securely.", name)
        result["value"] = secret.value
    return result


def get_secret_version(name: str, version: str, reveal: bool = False) -> dict:
    """Convenience wrapper for fetching a specific version."""
    return get_secret(name, reveal=reveal, version=version)


# ---------------------------------------------------------------- set / update


def set_secret(
    name: str,
    value: str,
    *,
    content_type: str | None = None,
    tags: dict[str, str] | None = None,
    expires_on: datetime | None = None,
    not_before: datetime | None = None,
) -> dict:
    """Create or rotate (new version of) a secret. Returns metadata only.

    ``expires_on`` and ``not_before`` are timezone-aware datetimes — Key Vault
    uses them as soft hints (the SDK still returns the value if expired; it is
    the caller's responsibility to enforce).
    """
    _validate_name(name)
    if not isinstance(value, str) or not value:
        raise ValueError("Secret value must be a non-empty string.")
    client = get_secret_client()
    secret = client.set_secret(
        name,
        value,
        content_type=content_type,
        tags=tags,
        expires_on=expires_on,
        not_before=not_before,
    )
    logger.info("Secret %r set (new version %s).", name, secret.properties.version)
    return _props_to_dict(secret.properties)


def update_tags(name: str, tags: dict[str, str]) -> dict:
    """Replace tags on the latest version of a secret.

    Note: Key Vault replaces the full tag set; callers wanting a merge should
    use :func:`merge_tags`.
    """
    _validate_name(name)
    client = get_secret_client()
    props = client.update_secret_properties(name, tags=tags)
    return _props_to_dict(props)


def merge_tags(name: str, partial: dict[str, str]) -> dict:
    """Read existing tags, merge with ``partial``, and write back."""
    current = get_secret(name).get("tags") or {}
    merged = {**current, **partial}
    return update_tags(name, merged)


def set_version_enabled(name: str, version: str, enabled: bool) -> dict:
    """Enable or disable a specific version (reversible alternative to delete).

    Disabled versions return ``Forbidden`` on ``get_secret`` — useful to
    "soft revoke" a leaked credential without losing audit history.
    """
    _validate_name(name)
    if not version:
        raise ValueError("version is required.")
    client = get_secret_client()
    props = client.update_secret_properties(name, version=version, enabled=enabled)
    logger.info("Secret %r version %s enabled=%s.", name, version, enabled)
    return _props_to_dict(props)


# ----------------------------------------------------------- delete / recover


def delete_secret(name: str) -> dict:
    """Soft-delete a secret. Blocks until the operation completes."""
    _validate_name(name)
    client = get_secret_client()
    poller = client.begin_delete_secret(name)
    deleted = poller.result()
    return {
        "name": deleted.name,
        "deleted_date": deleted.deleted_date.isoformat() if deleted.deleted_date else None,
        "scheduled_purge_date": (deleted.scheduled_purge_date.isoformat() if deleted.scheduled_purge_date else None),
        "recovery_id": deleted.recovery_id,
    }


def list_deleted_secrets() -> list[dict]:
    """List soft-deleted secrets pending purge or recovery."""
    client = get_secret_client()
    out = []
    for d in client.list_deleted_secrets():
        out.append(
            {
                "name": d.name,
                "deleted_date": d.deleted_date.isoformat() if d.deleted_date else None,
                "scheduled_purge_date": (d.scheduled_purge_date.isoformat() if d.scheduled_purge_date else None),
                "recovery_id": d.recovery_id,
            }
        )
    return out


def recover_secret(name: str) -> dict:
    """Recover a soft-deleted secret. Blocks until completion."""
    _validate_name(name)
    client = get_secret_client()
    poller = client.begin_recover_deleted_secret(name)
    props = poller.result()
    return _props_to_dict(props)


# ------------------------------------------------------------------- rotation


def rotate_single(name: str, new_value: str, *, preserve_metadata: bool = True) -> dict:
    """Single-credential rotation: create a new version atomically.

    Each Key Vault version is independent — ``set_secret`` does NOT inherit
    ``content_type``, ``tags``, ``expires_on`` or ``not_before`` from the
    previous version. This helper reads the current metadata and replays it
    onto the new version so a rotation looks like a value-only swap.

    Pass ``preserve_metadata=False`` to opt out (raw ``set_secret`` behavior).
    """
    if not preserve_metadata:
        return set_secret(name, new_value)

    try:
        current = get_secret(name)
    except KeyError:
        # First time we see this name — nothing to inherit.
        return set_secret(name, new_value)

    expires_on = datetime.fromisoformat(current["expires_on"]) if current.get("expires_on") else None
    not_before = datetime.fromisoformat(current["not_before"]) if current.get("not_before") else None
    return set_secret(
        name,
        new_value,
        content_type=current.get("content_type") or None,
        tags=current.get("tags") or None,
        expires_on=expires_on,
        not_before=not_before,
    )


def rotate_dual(
    name_a: str,
    name_b: str,
    new_value_b: str,
    *,
    decommission_a: bool = False,
) -> dict:
    """Dual-credential rotation (zero-downtime cutover).

    Steps:
      1. Create / refresh ``name_b`` tagged standby.
      2. Flip the ``role`` tag: A -> standby, B -> active.
      3. Optionally soft-delete A once the consumer has switched.
    """
    _validate_name(name_a)
    _validate_name(name_b)

    set_secret(name_b, new_value_b, tags={ACTIVE_TAG: STANDBY_VALUE})
    merge_tags(name_a, {ACTIVE_TAG: STANDBY_VALUE})
    merge_tags(name_b, {ACTIVE_TAG: ACTIVE_VALUE})

    result: dict[str, Any] = {
        "active": name_b,
        "previous": name_a,
        "decommissioned": False,
    }
    if decommission_a:
        delete_secret(name_a)
        result["decommissioned"] = True
    return result


def get_active_credential(name_a: str, name_b: str) -> str | None:
    """Return whichever of (name_a, name_b) carries the ``active`` tag."""
    for name in (name_a, name_b):
        try:
            meta = get_secret(name)
        except KeyError:
            continue
        if (meta.get("tags") or {}).get(ACTIVE_TAG) == ACTIVE_VALUE:
            return name
    return None
