"""Key Vault certificate lifecycle.

Certificates in Key Vault hold the X.509 chain *plus* the private key. The
private key never leaves the vault unless explicitly exported as PFX (which we
deliberately do not expose here). Public DER (``.cer``) is safe to share.
"""

import logging
import re
from typing import Any

from azure.keyvault.certificates import CertificatePolicy

from .client import get_certificate_client

logger = logging.getLogger(__name__)

_NAME_RE = re.compile(r"^[0-9a-zA-Z-]{1,127}$")


def _validate_name(name: str) -> None:
    if not isinstance(name, str) or not _NAME_RE.match(name):
        raise ValueError(f"Invalid certificate name: {name!r}. Must be 1-127 characters, [0-9a-zA-Z-] only.")


def _props_to_dict(props: Any) -> dict:
    return {
        "name": props.name,
        "id": str(props.id) if props.id else None,
        "version": props.version,
        "enabled": props.enabled,
        "tags": dict(props.tags) if props.tags else {},
        "x509_thumbprint": props.x509_thumbprint.hex() if props.x509_thumbprint else None,
        "expires_on": props.expires_on.isoformat() if props.expires_on else None,
        "created_on": props.created_on.isoformat() if props.created_on else None,
        "updated_on": props.updated_on.isoformat() if props.updated_on else None,
    }


def list_certificates(enabled_only: bool = True) -> list[dict]:
    """List certificate metadata (no private material)."""
    client = get_certificate_client()
    out: list[dict] = []
    for p in client.list_properties_of_certificates():
        if enabled_only and p.enabled is False:
            continue
        out.append(_props_to_dict(p))
    return out


def list_versions(name: str, enabled_only: bool = False) -> list[dict]:
    """List metadata for all versions of a certificate."""
    _validate_name(name)
    client = get_certificate_client()
    out: list[dict] = []
    for p in client.list_properties_of_certificate_versions(name):
        if enabled_only and p.enabled is False:
            continue
        out.append(_props_to_dict(p))
    return out


def create_self_signed(name: str, *, tags: dict[str, str] | None = None) -> dict:
    """Create a self-signed RSA-2048 certificate (default policy). Blocks
    until issuance completes (a few seconds in the demo vault)."""
    _validate_name(name)
    client = get_certificate_client()
    poller = client.begin_create_certificate(name, policy=CertificatePolicy.get_default(), tags=tags)
    cert = poller.result()
    logger.info("Certificate %r created (version %s).", name, cert.properties.version)
    return _props_to_dict(cert.properties)


def get_certificate(name: str) -> dict:
    """Return certificate metadata + the public DER body (``cer_b64``)."""
    _validate_name(name)
    client = get_certificate_client()
    try:
        cert = client.get_certificate(name)
    except Exception as exc:
        if "CertificateNotFound" in repr(exc) or "NotFound" in repr(exc):
            raise KeyError(f"Certificate not found: {name!r}") from exc
        raise

    import base64

    result = _props_to_dict(cert.properties)
    result["cer_b64"] = base64.b64encode(cert.cer).decode("ascii") if cert.cer else None
    result["key_id"] = str(getattr(cert.properties, "key_id", None) or "") or None
    result["secret_id"] = str(getattr(cert.properties, "secret_id", None) or "") or None
    exportable = getattr(getattr(getattr(cert, "policy", None), "key_properties", None), "exportable", None)
    result["private_key_exportable"] = bool(exportable) if exportable is not None else None
    return result


def set_version_enabled(name: str, version: str, enabled: bool) -> dict:
    """Enable or disable a specific certificate version."""
    _validate_name(name)
    if not isinstance(version, str) or not version:
        raise ValueError("Certificate version must be a non-empty string.")
    client = get_certificate_client()
    props = client.update_certificate_properties(name, version=version, enabled=enabled)
    return _props_to_dict(props)


def delete_certificate(name: str) -> dict:
    """Soft-delete a certificate."""
    _validate_name(name)
    client = get_certificate_client()
    poller = client.begin_delete_certificate(name)
    deleted = poller.result()
    return {
        "name": deleted.name,
        "deleted_on": deleted.deleted_on.isoformat() if deleted.deleted_on else None,
        "scheduled_purge_date": (deleted.scheduled_purge_date.isoformat() if deleted.scheduled_purge_date else None),
        "recovery_id": deleted.recovery_id,
    }


def list_deleted_certificates() -> list[dict]:
    """List soft-deleted certificates pending purge or recovery."""
    client = get_certificate_client()
    out = []
    for d in client.list_deleted_certificates():
        out.append(
            {
                "name": d.name,
                "deleted_on": d.deleted_on.isoformat() if d.deleted_on else None,
                "scheduled_purge_date": (d.scheduled_purge_date.isoformat() if d.scheduled_purge_date else None),
                "recovery_id": d.recovery_id,
            }
        )
    return out


def recover_certificate(name: str) -> dict:
    """Recover a soft-deleted certificate."""
    _validate_name(name)
    client = get_certificate_client()
    poller = client.begin_recover_deleted_certificate(name)
    props = poller.result()
    return _props_to_dict(props)
