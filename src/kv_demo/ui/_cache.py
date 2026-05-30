"""Streamlit-side caching for Azure calls.

Streamlit re-runs the entire script on every interaction, so naive code does
N round-trips per click. We wrap the **read-only** Azure calls used by the UI
in ``st.cache_data`` (TTL-based) and credential/clients in ``st.cache_resource``.

Mutations (set/delete/rotate/assign_role) are NOT cached and are followed by
:func:`invalidate_all` so the next render reflects the new state.

The vault URL is included in the cache key (parameter ``vault_url``) so
switching the active vault automatically loads its own cached data.
"""

from __future__ import annotations

from typing import Any

import streamlit as st

from ..keyvault import access
from ..keyvault import certificates as certs
from ..keyvault import keys as kk
from ..keyvault import secrets as sec
from ..keyvault.client import get_vault_url, keyvault_health

_TTL_SHORT = 10  # health checks
_TTL_LIST = 30  # list/inventory views
_TTL_LONG = 300  # near-immutable (vault props, identity)


# ---------------------------------------------------------------- low churn


@st.cache_resource(show_spinner=False)
def cached_subscription_id() -> str:
    return access.get_subscription_id()


@st.cache_resource(show_spinner=False)
def cached_current_user() -> dict[str, Any]:
    return access.get_current_user()


@st.cache_resource(show_spinner=False)
def cached_vault_resource_id(vault_url: str) -> str:  # noqa: ARG001 — key only
    return access.get_vault_resource_id()


# ---------------------------------------------------------------- short TTL


@st.cache_data(ttl=_TTL_SHORT, show_spinner=False)
def cached_health(vault_url: str) -> bool:  # noqa: ARG001 — key only
    return keyvault_health()


@st.cache_data(ttl=_TTL_LONG, show_spinner=False)
def cached_vault_properties(vault_url: str) -> dict[str, Any]:  # noqa: ARG001
    return access.get_vault_properties()


# ---------------------------------------------------------------- inventory


@st.cache_data(ttl=_TTL_LIST, show_spinner=False)
def cached_list_secrets(vault_url: str, *, enabled_only: bool = True) -> list[dict]:  # noqa: ARG001
    return sec.list_secrets(enabled_only=enabled_only)


@st.cache_data(ttl=_TTL_LIST, show_spinner=False)
def cached_list_versions(vault_url: str, name: str) -> list[dict]:  # noqa: ARG001
    return sec.list_versions(name)


@st.cache_data(ttl=_TTL_LIST, show_spinner=False)
def cached_list_deleted_secrets(vault_url: str) -> list[dict]:  # noqa: ARG001
    return sec.list_deleted_secrets()


@st.cache_data(ttl=_TTL_LIST, show_spinner=False)
def cached_list_certificates(vault_url: str) -> list[dict]:  # noqa: ARG001
    return certs.list_certificates()


@st.cache_data(ttl=_TTL_LIST, show_spinner=False)
def cached_list_certificate_versions(vault_url: str, name: str) -> list[dict]:  # noqa: ARG001
    return certs.list_versions(name)


@st.cache_data(ttl=_TTL_LIST, show_spinner=False)
def cached_list_keys(vault_url: str) -> list[dict]:  # noqa: ARG001
    return kk.list_keys()


@st.cache_data(ttl=_TTL_LIST, show_spinner=False)
def cached_role_assignments(
    vault_url: str,  # noqa: ARG001 — key only
    vault_resource_id: str,
    principal_id: str,
    *,
    only_this_scope: bool,
) -> list[dict]:
    return access.list_role_assignments(vault_resource_id, principal_id, only_this_scope=only_this_scope)


# ---------------------------------------------------------------- helpers


def vault_key() -> str:
    """Return the active vault URL or ``""`` (used as cache key parameter)."""
    try:
        return get_vault_url()
    except ValueError:
        return ""


def invalidate_all() -> None:
    """Drop every cached read. Call after mutations or vault switch."""
    st.cache_data.clear()


def invalidate_resources() -> None:
    """Drop ``cache_resource`` entries (identity, vault id). Call on logout
    or when subscription/identity changes."""
    st.cache_resource.clear()
