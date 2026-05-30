"""Tiny inline i18n helper.

Usage:
    from .i18n import t
    st.markdown(t("Olá", "Hello"))

Language is read from ``st.session_state["lang"]`` (default ``"pt"``).
No key registry — translations live inline at the call site, which keeps
the surrounding code self-documenting and makes drift impossible.
"""

from __future__ import annotations

import streamlit as st

LANGS = {"pt": "Português 🇧🇷", "en": "English 🇺🇸"}


def current_lang() -> str:
    return st.session_state.get("lang", "pt")


def t(pt: str, en: str) -> str:
    return en if current_lang() == "en" else pt


def render_lang_toggle() -> None:
    """Render a compact language picker in the left sidebar."""
    cur = current_lang()
    with st.sidebar:
        cols = st.columns(2)
        if cols[0].button(
            "🇧🇷 PT",
            type="primary" if cur == "pt" else "secondary",
            key="lang-pt",
            width="stretch",
        ):
            st.session_state["lang"] = "pt"
            st.rerun()
        if cols[1].button(
            "🇺🇸 EN",
            type="primary" if cur == "en" else "secondary",
            key="lang-en",
            width="stretch",
        ):
            st.session_state["lang"] = "en"
            st.rerun()
