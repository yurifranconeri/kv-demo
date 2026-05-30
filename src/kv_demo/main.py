"""Streamlit entrypoint for the Azure Key Vault demo.

Run locally:

    az login
    export AZURE_KEYVAULT_URL="https://<vault-name>.vault.azure.net/"
    streamlit run src/kv_demo/main.py
"""

from __future__ import annotations

import logging

import streamlit as st
from dotenv import load_dotenv

from kv_demo.auth.credential import credential_health, decode_token_claims, get_credential
from kv_demo.keyvault.client import (
    list_configured_vaults,
    reset_clients,
    set_active_vault,
)
from kv_demo.ui import render_demo
from kv_demo.ui.i18n import render_lang_toggle, t

logging.basicConfig(level=logging.WARNING)

# Load .env from the repo root before anything reads os.environ.
load_dotenv()


def _render_vault_picker() -> None:
    """Sidebar selector for the active Key Vault.

    Hidden when only one vault is configured (renders a caption instead).
    """
    vaults = list_configured_vaults()
    with st.sidebar:
        st.subheader(t("🗄️ Key Vault Ativo", "🗄️ Active Key Vault"))
        if not vaults:
            st.warning(
                t(
                    "Nenhum Key Vault configurado. Defina `AZURE_KEYVAULT_URL`.",
                    "No Key Vault configured. Set `AZURE_KEYVAULT_URL`.",
                )
            )
            return
        if len(vaults) == 1:
            label, url = vaults[0]
            set_active_vault(url)
            st.caption(f"**{label}** · `{url}`")
            st.caption(
                t(
                    "Configure `AZURE_KEYVAULT_URLS=label=url,…` para ter mais Key Vaults.",
                    "Set `AZURE_KEYVAULT_URLS=label=url,…` to enable more Key Vaults.",
                )
            )
            return

        labels = [lbl for lbl, _ in vaults]
        urls = [u for _, u in vaults]
        previous = st.session_state.get("kv_active_url", urls[0])
        try:
            idx = urls.index(previous)
        except ValueError:
            idx = 0
        choice = st.selectbox(
            t("Selecione o vault", "Select the vault"),
            options=range(len(vaults)),
            index=idx,
            format_func=lambda i: labels[i],
            key="kv_active_idx",
        )
        chosen_url = urls[choice]
        if chosen_url != previous:
            st.session_state["kv_active_url"] = chosen_url
            set_active_vault(chosen_url)
            reset_clients()
            st.cache_data.clear()
            st.cache_resource.clear()
            st.session_state["acc_health"] = None  # invalida teste de acesso
            st.rerun()
        set_active_vault(chosen_url)
        st.caption(f"`{chosen_url}`")


def _render_identity_sidebar() -> None:
    with st.sidebar:
        st.divider()
        st.subheader(t("👤 Identidade", "👤 Identity"))
        try:
            token = get_credential().get_token("https://management.azure.com/.default")
            claims = decode_token_claims(token.token)
            st.write(f"**{t('Nome', 'Name')}:** {claims.get('name', '—')}")
            st.write(f"**Email:** {claims.get('upn', claims.get('unique_name', '—'))}")
            st.caption(f"Tenant `{claims.get('tid', '—')}`")
            st.caption(f"{t('Expira em', 'Expires at')} `{claims.get('exp_iso', '—')}`")
            st.caption("Auth: ✅" if credential_health() else t("Auth: ⚠️ degradado", "Auth: ⚠️ degraded"))
        except Exception as exc:
            st.error(f"{t('Auth falhou', 'Auth failed')}: {exc}")
            st.caption(
                t(
                    "Rode `az login` no terminal e recarregue a página.",
                    "Run `az login` in the terminal and reload the page.",
                )
            )


def main() -> None:
    st.set_page_config(
        page_title="Azure Key Vault — Demo",
        page_icon="🔐",
        layout="wide",
    )
    render_lang_toggle()
    _render_vault_picker()
    _render_identity_sidebar()
    render_demo(st)


if __name__ == "__main__":
    main()
