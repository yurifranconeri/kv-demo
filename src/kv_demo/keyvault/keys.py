"""Key Vault keys + cryptographic operations.

Includes the *envelope encryption* pattern (a.k.a. BYOK) which is the
canonical way to use Key Vault for bulk data: a one-shot DEK encrypts the
payload locally, and only the small DEK is wrapped by the KEK that lives
inside the vault.
"""

import logging
import os
import re
from typing import Any

from azure.keyvault.keys.crypto import KeyWrapAlgorithm, SignatureAlgorithm
from cryptography.hazmat.primitives import hashes
from cryptography.hazmat.primitives.ciphers.aead import AESGCM

from .client import get_crypto_client, get_key_client

logger = logging.getLogger(__name__)

_NAME_RE = re.compile(r"^[0-9a-zA-Z-]{1,127}$")


def _validate_name(name: str) -> None:
    if not isinstance(name, str) or not _NAME_RE.match(name):
        raise ValueError(f"Invalid key name: {name!r}. Must be 1-127 chars, [0-9a-zA-Z-] only.")


def _props_to_dict(props: Any) -> dict:
    return {
        "name": props.name,
        "id": str(props.id) if props.id else None,
        "version": props.version,
        "enabled": props.enabled,
        "tags": dict(props.tags) if props.tags else {},
        "created_on": props.created_on.isoformat() if props.created_on else None,
        "updated_on": props.updated_on.isoformat() if props.updated_on else None,
        "expires_on": props.expires_on.isoformat() if props.expires_on else None,
    }


def list_keys(enabled_only: bool = True) -> list[dict]:
    """List key metadata."""
    client = get_key_client()
    out: list[dict] = []
    for p in client.list_properties_of_keys():
        if enabled_only and p.enabled is False:
            continue
        out.append(_props_to_dict(p))
    return out


def create_rsa_key(name: str, *, size: int = 2048, tags: dict[str, str] | None = None) -> dict:
    """Create (or new-version) an RSA key."""
    _validate_name(name)
    if size not in (2048, 3072, 4096):
        raise ValueError("RSA key size must be 2048, 3072 or 4096.")
    client = get_key_client()
    key = client.create_rsa_key(name, size=size, tags=tags)
    logger.info("Key %r created (version %s).", name, key.properties.version)
    return _props_to_dict(key.properties)


def get_key(name: str) -> dict:
    """Get key metadata + versioned id."""
    _validate_name(name)
    client = get_key_client()
    try:
        key = client.get_key(name)
    except Exception as exc:
        if "KeyNotFound" in repr(exc) or "NotFound" in repr(exc):
            raise KeyError(f"Key not found: {name!r}") from exc
        raise
    out = _props_to_dict(key.properties)
    out["kid"] = key.id
    return out


def delete_key(name: str) -> dict:
    """Soft-delete a key."""
    _validate_name(name)
    client = get_key_client()
    poller = client.begin_delete_key(name)
    deleted = poller.result()
    return {
        "name": deleted.name,
        "deleted_date": deleted.deleted_date.isoformat() if deleted.deleted_date else None,
        "scheduled_purge_date": (deleted.scheduled_purge_date.isoformat() if deleted.scheduled_purge_date else None),
        "recovery_id": deleted.recovery_id,
    }


def list_deleted_keys() -> list[dict]:
    client = get_key_client()
    out = []
    for d in client.list_deleted_keys():
        out.append(
            {
                "name": d.name,
                "deleted_date": d.deleted_date.isoformat() if d.deleted_date else None,
                "scheduled_purge_date": (d.scheduled_purge_date.isoformat() if d.scheduled_purge_date else None),
                "recovery_id": d.recovery_id,
            }
        )
    return out


def recover_key(name: str) -> dict:
    _validate_name(name)
    client = get_key_client()
    poller = client.begin_recover_deleted_key(name)
    props = poller.result()
    return _props_to_dict(props)


# ----------------------------------------------------------------- envelope


def envelope_encrypt(key_name: str, plaintext: bytes) -> dict:
    """Envelope-encrypt ``plaintext`` using the named KEK in the vault.

    Returns a dict with the bytes the caller must persist:
      - ciphertext (AES-GCM output)
      - iv         (12 bytes nonce)
      - wrapped_dek (KEK-wrapped DEK; only the vault can unwrap)
      - kid        (versioned key id used to wrap)
    The DEK is generated locally and discarded right after wrapping.
    """
    if not isinstance(plaintext, bytes | bytearray):
        raise TypeError("plaintext must be bytes")

    key = get_key(key_name)
    crypto = get_crypto_client(key["kid"])

    dek = AESGCM.generate_key(bit_length=256)
    iv = os.urandom(12)
    ciphertext = AESGCM(dek).encrypt(iv, bytes(plaintext), None)

    wrapped = crypto.wrap_key(KeyWrapAlgorithm.rsa_oaep_256, dek).encrypted_key
    # Drop the DEK from local scope as soon as possible.
    del dek
    return {
        "kid": key["kid"],
        "iv": iv,
        "ciphertext": ciphertext,
        "wrapped_dek": wrapped,
        "algorithm": "AES-256-GCM + RSA-OAEP-256 wrap",
    }


def envelope_decrypt(kid: str, iv: bytes, ciphertext: bytes, wrapped_dek: bytes) -> bytes:
    """Reverse of envelope_encrypt. Requires the same KEK (by ``kid``)."""
    crypto = get_crypto_client(kid)
    dek = crypto.unwrap_key(KeyWrapAlgorithm.rsa_oaep_256, wrapped_dek).key
    try:
        return AESGCM(dek).decrypt(iv, ciphertext, None)
    finally:
        del dek


# ------------------------------------------------------------------ sign/verify


def sign_message(key_name: str, message: bytes) -> dict:
    """RS256 signature over SHA-256(message). Returns kid + signature."""
    if not isinstance(message, bytes | bytearray):
        raise TypeError("message must be bytes")
    key = get_key(key_name)
    crypto = get_crypto_client(key["kid"])
    digest = hashes.Hash(hashes.SHA256())
    digest.update(bytes(message))
    sig = crypto.sign(SignatureAlgorithm.rs256, digest.finalize()).signature
    return {"kid": key["kid"], "signature": sig, "algorithm": "RS256"}


def verify_signature(kid: str, message: bytes, signature: bytes) -> bool:
    crypto = get_crypto_client(kid)
    digest = hashes.Hash(hashes.SHA256())
    digest.update(bytes(message))
    return crypto.verify(SignatureAlgorithm.rs256, digest.finalize(), signature).is_valid
