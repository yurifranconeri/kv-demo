"""Streamlit presentation layer for the Key Vault demo.

This package contains everything that imports ``streamlit``. The
``kv_demo.keyvault`` package below stays free of UI concerns so it can be
reused from CLIs, notebooks, tests or any HTTP framework.
"""

from .demo import render_demo

__all__ = ["render_demo"]
