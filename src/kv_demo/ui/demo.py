"""Streamlit UI for the Azure Key Vault demo.

Two audiences share one screen, controlled by the **Modo** toggle:
  - Negócio: outcomes, risks, governance ("what / why")
  - Dev:     SDK calls, required permissions, copy-pasteable code ("how")

The whole page is rendered by :func:`render_demo`. The legacy
:func:`render_keyvault_panel` is kept as a thin alias so existing imports work.
"""

from __future__ import annotations

import binascii
import logging
from typing import Any

from ..keyvault import certificates as certs
from ..keyvault import keys as kk
from ..keyvault import secrets as sec
from ..keyvault.client import get_vault_url, keyvault_health
from . import _cache as kvcache_ui
from . import snippets
from .i18n import t

logger = logging.getLogger(__name__)

# ---------------------------------------------------------------- helpers


def _mode(st: Any) -> str:
    return st.session_state.get("kv_mode", "Negócio")


def _is_dev(st: Any) -> bool:
    return _mode(st) == "Dev"


def _show_code(st: Any, op: str, *, lang: str = "python", **params: object) -> None:
    """Render the SDK snippet for an operation. Open by default in Dev mode."""
    icon = "💻" if lang == "python" else "🐚"
    label = f"{icon} {t('Código', 'Code')} — `{op}`"
    with st.expander(label, expanded=_is_dev(st)):
        st.code(snippets.render(op, **params), language=lang)


def _perm(st: Any, *roles: str) -> None:
    """Render the required Key Vault data-plane permission(s)."""
    if not roles:
        return
    pretty = " · ".join(f"`{r}`" for r in roles)
    st.caption(f"🔐 {t('Permissão de data plane', 'Data plane permission')}: {pretty}")


def _hex(b: bytes, limit: int = 64) -> str:
    h = binascii.hexlify(b).decode("ascii")
    return h if len(h) <= limit else h[:limit] + "…"


def _refresh_button(container: Any, key: str, *, scope: str = "app") -> None:
    """Render a refresh button inside ``container``.

    ``scope='fragment'`` reruns only the enclosing ``@st.fragment`` (no full-page
    reload). Use it when the button lives inside a fragment.
    """
    import streamlit as _st

    if container.button(t("🔄 Atualizar", "🔄 Refresh"), key=f"refresh-{key}"):
        kvcache_ui.invalidate_all()
        _st.rerun(scope=scope)


# ---------------------------------------------------------------- top section


def _render_header(st: Any) -> None:
    st.title("🔐 Azure Key Vault — Demo")
    try:
        url = get_vault_url()
    except ValueError as exc:
        st.error(str(exc))
        st.stop()
    st.caption(url)

    healthy = kvcache_ui.cached_health(url)
    cols = st.columns([1, 1, 2])
    cols[0].metric(
        "Status",
        t("✅ Conectado", "✅ Connected") if healthy else t("❌ Indisponível", "❌ Unavailable"),
    )
    cols[1].metric(t("Modo", "Mode"), t("Negócio", "Business") if _mode(st) == "Negócio" else "Dev")
    if not healthy:
        st.error(
            t(
                "Não foi possível listar segredos. Abra a aba **🛡️ Permissões** para "
                "conceder a role de data plane (ex.: *Key Vault Administrator*).",
                "Could not list secrets. Open the **🛡️ Permissions** tab to "
                "grant a data-plane role (e.g. *Key Vault Administrator*).",
            )
        )


def _render_sidebar(st: Any) -> None:
    with st.sidebar:
        st.header("⚙️ Demo")
        st.radio(
            t("Público", "Audience"),
            options=["Negócio", "Dev"],
            key="kv_mode",
            format_func=lambda v: t("Negócio", "Business") if v == "Negócio" else "Dev",
            help=t(
                "Negócio: foco em risco, governança e jornada do usuário.\n"
                "Dev: SDK, permissões e snippets prontos para copiar.",
                "Business: focus on risk, governance and user journey.\nDev: SDK, permissions and copy-paste snippets.",
            ),
        )
        st.divider()
        with st.expander(t("⚙️ Avançado", "⚙️ Advanced"), expanded=False):
            if st.button(
                t("🔁 Reset clients", "🔁 Reset clients"),
                help=t(
                    "Largar os SecretClient/KeyClient/CertificateClient cacheados "
                    "e re-criar na próxima chamada. Use depois de trocar role no "
                    "Azure ou de fazer `az login` em outra conta.",
                    "Drop the cached SecretClient/KeyClient/CertificateClient and "
                    "re-create on next call. Use after changing role in Azure or "
                    "running `az login` with a different account.",
                ),
                width="stretch",
            ):
                from ..keyvault.client import reset_clients

                reset_clients()
                kvcache_ui.invalidate_all()
                kvcache_ui.invalidate_resources()
                st.toast(t("Clients e caches limpos.", "Clients and caches cleared."))
                st.rerun()

            if st.button(
                t("🧹 Limpar caches Streamlit", "🧹 Clear Streamlit caches"),
                help=t(
                    "Drop só dos `cache_data`/`cache_resource` (mantém clients SDK).",
                    "Drops only `cache_data`/`cache_resource` (keeps SDK clients).",
                ),
                width="stretch",
            ):
                kvcache_ui.invalidate_all()
                kvcache_ui.invalidate_resources()
                st.toast(t("Caches Streamlit limpos.", "Streamlit caches cleared."))
                st.rerun()

            st.markdown(t("**🩺 Diagnóstico**", "**🩺 Diagnostics**"))
            try:
                from ..keyvault.client import get_vault_url

                st.caption(f"vault `{get_vault_url()}`")
            except ValueError:
                st.caption(t("vault: — não configurado —", "vault: — not configured —"))
            try:
                st.caption(f"sub `{kvcache_ui.cached_subscription_id()}`")
            except Exception as exc:  # noqa: BLE001
                st.caption(f"sub: {t('erro', 'error')} — {exc}")
            try:
                u = kvcache_ui.cached_current_user()
                st.caption(f"oid `{u.get('oid', '—')}`")
                st.caption(f"tenant `{u.get('tid', '—')}`")
            except Exception as exc:  # noqa: BLE001
                st.caption(f"{t('identidade', 'identity')}: {t('erro', 'error')} — {exc}")
            try:
                vp = kvcache_ui.cached_vault_properties(kvcache_ui.vault_key())
                st.caption(
                    f"recovery `{vp.get('recovery_level', '—')}`",
                    help=t(
                        "**Purgeable**: sem soft-delete (não recomendado).\n\n"
                        "**Recoverable+Purgeable**: soft-delete on, mas admin pode "
                        "purgar antes do retention vencer.\n\n"
                        "**Recoverable+ProtectedSubscription**: + purge protection — "
                        "ninguém apaga até retention vencer (HIPAA/PCI exigem isto).",
                        "**Purgeable**: no soft-delete (not recommended).\n\n"
                        "**Recoverable+Purgeable**: soft-delete on, but admin can "
                        "purge before retention expires.\n\n"
                        "**Recoverable+ProtectedSubscription**: + purge protection — "
                        "nobody can delete until retention expires (HIPAA/PCI require this).",
                    ),
                )
            except Exception as exc:  # noqa: BLE001
                st.caption(f"recovery: {t('erro', 'error')} — {exc}")

            st.markdown(t("**📊 Cache hits**", "**📊 Cache hits**"))
            from ..keyvault import cache as kvcache_domain

            s = kvcache_domain.stats()
            st.caption(
                f"hits {s['hits']} · misses {s['misses']} · "
                f"evict {s['evictions']} · inv {s['invalidations']} · "
                f"size {s['size']}"
            )
            st.caption(
                t(
                    "Esses contadores referem-se ao cache **de valores de segredos** "
                    "(`cached_secret_value`). Listas e identidade usam o cache do "
                    "Streamlit, que não expõe contadores.",
                    "These counters refer to the **secret value** cache "
                    "(`cached_secret_value`). Lists and identity use Streamlit's "
                    "cache, which doesn't expose counters.",
                )
            )


# ---------------------------------------------------------------- Overview


def _tab_overview(st: Any) -> None:
    st.subheader(t("Visão geral", "Overview"))
    if _is_dev(st):
        st.markdown(
            t(
                "Key Vault central pra **três tipos** de ativo sensível. Use a aba certa "
                "pro tipo certo: senha → Secret, X.509 → Certificate, chave de "
                "cripto → Key. Autenticação via `DefaultAzureCredential` "
                "(em produção: Managed Identity).",
                "Central Key Vault for **three types** of sensitive asset. Use the "
                "right tab for the right type: password → Secret, X.509 → Certificate, "
                "crypto key → Key. Authentication via `DefaultAzureCredential` "
                "(in production: Managed Identity).",
            )
        )
    else:
        st.markdown(
            t(
                "O Key Vault central da aplicação. Guarda **três tipos** de ativo "
                "sensível e nunca deixa material crítico sair do Key Vault.",
                "The application's central Key Vault. Holds **three types** of "
                "sensitive asset and never lets critical material leave the vault.",
            )
        )

    cols = st.columns(3)
    cols[0].markdown(
        t(
            "### 🔑 Secrets\nSenhas, tokens, connection strings.\n\n*Versões + **rotação sem downtime** (dual-credential).*",
            "### 🔑 Secrets\nPasswords, tokens, connection strings.\n\n*Versions + **zero-downtime rotation** (dual-credential).*",
        )
    )
    cols[1].markdown(
        t(
            "### 📜 Certificates\nIdentidade da aplicação (X.509).\n\n*Renovação automática antes de expirar; privada nunca exportada por padrão.*",
            "### 📜 Certificates\nApplication identity (X.509).\n\n*Auto-renewal before expiry; private key never exported by default.*",
        )
    )
    cols[2].markdown(
        t(
            "### 🔐 Keys & Crypto\nChaves criptográficas (RSA/EC).\n\n*Encrypt/sign **dentro do Key Vault** — chave nunca sai (envelope encryption).*",
            "### 🔐 Keys & Crypto\nCryptographic keys (RSA/EC).\n\n*Encrypt/sign **inside the Key Vault** — key never leaves (envelope encryption).*",
        )
    )

    st.divider()
    st.markdown(t("#### O que NÃO vai no Key Vault", "#### What does NOT belong in Key Vault"))
    st.info(
        t(
            "IPs, nomes de host, feature flags e configs não-sensíveis pertencem ao **Azure App Configuration** — não ao Key Vault. Use o vault para *segredos*, não para *configuração*.",
            "IPs, host names, feature flags and non-sensitive config belong in **Azure App Configuration** — not Key Vault. Use the vault for *secrets*, not *configuration*.",
        )
    )

    st.divider()
    st.markdown(t("#### Postura deste Key Vault", "#### This Key Vault's posture"))
    try:
        props = kvcache_ui.cached_vault_properties(kvcache_ui.vault_key())
    except Exception as exc:  # noqa: BLE001 — UI surface
        st.caption(f"{t('Não foi possível ler propriedades do vault', 'Could not read vault properties')}: {exc}")
        return

    b1, b2, b3, b4, b5 = st.columns(5)
    b1.metric("SKU", props["sku"] or "—")
    b2.metric(t("Modelo", "Model"), "RBAC ✅" if props["rbac_authorization"] else "Access Policies ⚠️")
    b3.metric(
        "Soft-delete",
        "ON" if props["soft_delete_enabled"] else "OFF",
        delta=f"{props['soft_delete_retention_days']}d" if props["soft_delete_retention_days"] else None,
        delta_color="off",
    )
    b4.metric("Purge protection", "ON 🛡️" if props["purge_protection"] else "OFF")
    b5.metric("Public network", str(props["public_network_access"] or "—"))

    if not props["rbac_authorization"]:
        st.warning(
            t(
                "Vault está no modelo **legado de Access Policies**. A aba 🛡️ Permissões assume RBAC — migre em *Settings → Access configuration → Azure RBAC*.",
                "Vault is on the **legacy Access Policies** model. The 🛡️ Permissions tab assumes RBAC — migrate via *Settings → Access configuration → Azure RBAC*.",
            )
        )
    if props["sku"] and props["sku"].lower() != "premium":
        st.caption(
            t(
                "SKU **Standard**: chaves protegidas por software. Para HSM (FIPS 140-2 L2/L3) use SKU **Premium**. PE/RBAC funcionam igual em ambos.",
                "**Standard** SKU: keys protected by software. For HSM (FIPS 140-2 L2/L3) use the **Premium** SKU. PE/RBAC work the same in both.",
            )
        )

    _show_code(st, "vault_properties", vault_url=get_vault_url())

    st.divider()
    st.markdown(t("##### Health check pronto pra produção", "##### Production-ready health check"))
    st.caption(
        t(
            "A função `keyvault_health()` que esta página usa também serve como **readiness probe** em FastAPI/AKS — pod fora do load balancer quando o vault está inacessível.",
            "The `keyvault_health()` function this page uses doubles as a **readiness probe** in FastAPI/AKS — the pod leaves the load balancer when the vault is unreachable.",
        )
    )

    h1, h2, h3 = st.columns(3)
    h1.markdown(t("**🫀 Live ≠ Ready**", "**🫀 Live ≠ Ready**"))
    h1.caption(
        t(
            "Liveness = *o processo respira?* Falha → **mata o pod**. Readiness = *consigo servir tráfego útil agora?* Falha → **tira do load balancer**, mas mantém o pod vivo. Pôr `keyvault_health()` no liveness é receita pra outage: soluço de 30s no vault mata todos os pods em loop.",
            "Liveness = *is the process breathing?* Fail → **kill the pod**. Readiness = *can I serve useful traffic now?* Fail → **remove from load balancer**, keep the pod alive. Putting `keyvault_health()` on liveness is an outage recipe: a 30s vault hiccup kills every pod in a loop.",
        )
    )
    h2.markdown(t("**🔍 O que o probe testa**", "**🔍 What the probe tests**"))
    h2.caption(
        t(
            "Uma única chamada cobre **3 camadas**: DNS resolve `*.vault.azure.net`, TLS abre (firewall/PE ok), e o token do `DefaultAzureCredential` tem RBAC `secrets/list`. Funciona em **vault vazio** — testa *posso listar?*, não *existe conteúdo?*.",
            "A single call covers **3 layers**: DNS resolves `*.vault.azure.net`, TLS opens (firewall/PE ok), and the `DefaultAzureCredential` token has RBAC `secrets/list`. Works on an **empty vault** — tests *can I list?*, not *does content exist?*.",
        )
    )
    h3.markdown(t("**⚠️ Cuidado com throttling**", "**⚠️ Watch out for throttling**"))
    h3.caption(
        t(
            "K8s/AKS faz probe a cada ~5–10s → ~17k chamadas/dia **por pod**. Em produção: cache o resultado por alguns segundos antes de bater no vault, ou use um **startup probe** separado para o boot inicial.",
            "K8s/AKS probes every ~5–10s → ~17k calls/day **per pod**. In production: cache the result for a few seconds before hitting the vault, or use a separate **startup probe** for initial boot.",
        )
    )

    _show_code(st, "readiness_probe")


# ---------------------------------------------------------------- Secrets


def _tab_secrets(st: Any) -> None:
    st.subheader(t("Secrets — ciclo de vida completo", "Secrets — full lifecycle"))

    url = get_vault_url()

    # ---- list ----
    st.markdown(t("##### Listar", "##### List"))
    _perm(st, "secrets/list")

    @st.fragment
    def _list_block() -> None:
        cols = st.columns([1, 4])
        enabled_only = cols[0].toggle(t("Só habilitados", "Enabled only"), value=True, key="sec-enabled")
        _refresh_button(cols[1], "list-secrets", scope="fragment")
        items = kvcache_ui.cached_list_secrets(url, enabled_only=enabled_only)
        if items:
            st.dataframe(
                [
                    {
                        "name": s["name"],
                        "enabled": s["enabled"],
                        "content_type": s.get("content_type") or "",
                        "tags": ", ".join(f"{k}={v}" for k, v in (s.get("tags") or {}).items()),
                        "not_before": s.get("not_before") or "",
                        "expires_on": s.get("expires_on") or "",
                        "updated_on": s.get("updated_on") or "",
                    }
                    for s in items
                ],
                width="stretch",
                hide_index=True,
            )
        else:
            st.caption(t("Nenhum segredo encontrado.", "No secrets found."))
        _show_code(st, "list_secrets", vault_url=url)

    _list_block()

    st.divider()

    # ---- create / new version ----
    st.markdown(t("##### Criar / nova versão", "##### Create / new version"))
    _perm(st, "secrets/set")

    @st.fragment
    def _create_block() -> None:
        from datetime import UTC, date, datetime, time, timedelta

        # Container externo agrupa campos básicos + toggles/datas num único quadro.
        # Toggles/date pickers ficam FORA do form pra serem reativos, mas DENTRO do container.
        # O fragment isola o rerun a este bloco — não recarrega a página inteira.
        with st.container(border=True):
            # ---- campos básicos ----
            c1, c2 = st.columns(2)
            name = c1.text_input(t("Nome", "Name"), value="demo-api-token", key="set-name")
            ct_options = [
                "text/plain",
                "application/json",
                "application/x-pem-file",
                "application/x-pkcs12",
                "application/octet-stream",
                t("Custom…", "Custom…"),
            ]
            ct_choice = c2.selectbox(
                "Content-type",
                options=ct_options,
                index=0,
                key="set-ct-choice",
                help=t(
                    "Apenas metadado — Key Vault não valida. Convenções: "
                    "`text/plain` (string crua), `application/json` (estruturado), "
                    "`application/x-pem-file` (PEM), `application/x-pkcs12` (PFX base64), "
                    "`application/octet-stream` (bytes base64).",
                    "Metadata only — Key Vault doesn't validate. Conventions: "
                    "`text/plain` (raw string), `application/json` (structured), "
                    "`application/x-pem-file` (PEM), `application/x-pkcs12` (PFX base64), "
                    "`application/octet-stream` (raw bytes base64).",
                ),
            )
            if ct_choice == t("Custom…", "Custom…"):
                content_type = c2.text_input(
                    t("Custom content-type", "Custom content-type"),
                    value="",
                    key="set-ct-custom",
                    placeholder="application/vnd.acme+json",
                )
            else:
                content_type = ct_choice
            value = st.text_input(
                t("Valor (será enviado ao vault)", "Value (will be sent to the vault)"),
                type="password",
                key="set-value",
                help=t("Nunca é logado nem renderizado depois.", "Never logged or rendered afterwards."),
            )
            tags_raw = st.text_input("Tags (k=v,k=v)", value="env=demo,owner=arquitetura", key="set-tags")

            # ---- datas opcionais (fora do form pra serem reativas) ----
            st.markdown(t("**Datas opcionais**", "**Optional dates**"))
            set_nbf = st.toggle(
                t("Definir ativação (`not_before`)", "Set activation (`not_before`)"),
                value=False,
                key="set-nbf-toggle",
                help=t(
                    "Versão fica criada mas inativa até a data. "
                    "Padrão **staged rotation**: pré-cria, valida pipeline, ativa só na janela combinada.",
                    "Version is created but inactive until the date. "
                    "**Staged rotation** pattern: pre-create, validate pipeline, activate only in the agreed window.",
                ),
            )
            default_nbf = date.today() + timedelta(days=1)
            nbf_date = st.date_input(
                t("Ativa a partir de", "Active from"),
                value=default_nbf,
                min_value=date.today(),
                disabled=not set_nbf,
                key="set-nbf-date",
                format="YYYY-MM-DD",
                label_visibility="collapsed" if not set_nbf else "visible",
            )
            if set_nbf:
                st.info(
                    t(
                        "`not_before` e `expires_on` em Secrets funcionam como **metadados de "
                        "validade**. O valor ainda pode ser retornado por `get_secret`; "
                        "faça enforcement na aplicação (ex.: recuse uso antes/depois da janela). "
                        "Para bloqueio hard, use `enabled=False` na versão.",
                        "`not_before` and `expires_on` on Secrets behave as **validity metadata**. "
                        "`get_secret` can still return the value; enforce policy in your app "
                        "(e.g. reject usage outside the time window). For hard blocking, set "
                        "version `enabled=False`.",
                    ),
                    icon="ℹ️",
                )

            set_expiry = st.toggle(
                t("Definir expiração (`expires_on`)", "Set expiration (`expires_on`)"),
                value=False,
                key="set-exp-toggle",
                help=t(
                    "Metadado pra alertas/auditoria — não bloqueia leitura sozinho.",
                    "Metadata for alerts/audit — does not block reads on its own.",
                ),
            )
            default_exp = date.today()
            expires_date = st.date_input(
                t("Expira em", "Expires on"),
                value=default_exp,
                min_value=date.today() - timedelta(days=365),
                disabled=not set_expiry,
                key="set-exp-date",
                format="YYYY-MM-DD",
                label_visibility="collapsed" if not set_expiry else "visible",
                help=t(
                    "Default = **hoje** (00:00 UTC) → versão **nasce expirada** "
                    "pra demonstrar que `get_secret` ainda devolve o valor. "
                    "Em produção use `datetime` com hora cheia (ex.: `02:00 UTC` "
                    "alinhado ao TTL do JWT/cert).",
                    "Default = **today** (00:00 UTC) → version is **born expired** "
                    "to demo that `get_secret` still returns the value. "
                    "In production use a `datetime` with full time (e.g. `02:00 UTC` "
                    "aligned to JWT/cert TTL).",
                ),
            )
            if set_expiry:
                st.info(
                    t(
                        "`expires_on` é **metadado** — Key Vault não bloqueia `get_secret` "
                        "após expirar. Sua app precisa checar `meta['expires_on']`. Pra hard-block, "
                        "combine com uma rotina que seta `enabled=False` na versão expirada.",
                        "`expires_on` is **metadata** — Key Vault does not block `get_secret` "
                        "after expiry. Your app must check `meta['expires_on']`. For hard-block, "
                        "combine with a job that sets `enabled=False` on the expired version.",
                    ),
                    icon="⚠️",
                )

            # ---- submit (fora do form acima) ----
            submitted = st.button(
                t("Salvar (cria nova versão se já existir)", "Save (creates new version if exists)"),
                key="set-secret-submit",
                type="primary",
            )

        if submitted:
            try:
                tags = dict(p.split("=", 1) for p in tags_raw.split(",") if "=" in p) or None
                expires_on = datetime.combine(expires_date, time.min, tzinfo=UTC) if set_expiry else None
                not_before = datetime.combine(nbf_date, time.min, tzinfo=UTC) if set_nbf else None
                meta = sec.set_secret(
                    name,
                    value,
                    content_type=content_type or None,
                    tags=tags,
                    expires_on=expires_on,
                    not_before=not_before,
                )
                kvcache_ui.invalidate_all()
                extras = []
                if not_before:
                    extras.append(f"{t('ativa em', 'active on')} {nbf_date.isoformat()}")
                if expires_on:
                    extras.append(f"{t('expira em', 'expires on')} {expires_date.isoformat()}")
                suffix = f" ({', '.join(extras)})" if extras else ""
                st.success(
                    f"{t('Versão', 'Version')} `{meta['version']}` "
                    f"{t('salva para', 'saved for')} **{meta['name']}**{suffix}."
                )
            except Exception as exc:  # pragma: no cover — UI surface
                st.error(f"{t('Falha ao salvar', 'Save failed')}: {exc}")
        _show_code(
            st,
            "set_secret",
            vault_url=url,
            name="demo-api-token",
            value="<valor>",
            content_type="text/plain",
            tags={"env": "demo"},
        )

    _create_block()

    st.divider()

    # ---- read (with reveal) ----
    st.markdown(t("##### Ler", "##### Read"))
    _perm(st, "secrets/get")

    @st.fragment
    def _read_block() -> None:
        c1, c2, c3 = st.columns([2, 1, 1])
        names = [s["name"] for s in kvcache_ui.cached_list_secrets(url, enabled_only=False)]
        if not names:
            c1.caption(t("Nenhum secret no vault — crie um acima.", "No secret in this vault — create one above."))
            return
        default_idx = names.index("demo-api-token") if "demo-api-token" in names else 0
        rname = c1.selectbox(
            t("Nome", "Name"),
            options=names,
            index=default_idx,
            key="get-name",
        )
        reveal = c2.toggle(t("Revelar valor", "Reveal value"), value=False, key="get-reveal")
        load_versions = c3.button(t("Carregar versões", "Load versions"), key="get-load-versions")
        if load_versions:
            try:
                st.session_state["get-versions"] = kvcache_ui.cached_list_versions(url, rname)
            except Exception as exc:  # noqa: BLE001
                st.error(f"{t('Falha listando versões', 'Failed listing versions')}: {exc}")
                st.session_state["get-versions"] = []

        versions = st.session_state.get("get-versions", [])
        version_options = ["latest"] + [v["version"] for v in versions if v.get("version")]
        v1, v2 = st.columns([3, 1])
        chosen_version = v1.selectbox(
            t("Versão", "Version"),
            options=version_options,
            index=0,
            key="get-version",
            help=t(
                "**latest** = a versão atualmente ativa. As demais são versões "
                "históricas — Key Vault mantém todas mesmo após rotação.",
                "**latest** = the currently active version. Others are historical "
                "versions — Key Vault keeps all of them after rotation.",
            ),
        )
        do_read = v2.button(t("Ler", "Read"), key="get-do")
        if do_read:
            try:
                version_arg = None if chosen_version == "latest" else chosen_version
                meta = sec.get_secret(rname, reveal=reveal, version=version_arg)
                st.session_state["get-snapshot"] = meta
                st.session_state["get-snapshot-version-arg"] = version_arg
            except KeyError as exc:
                st.error(str(exc))
                st.session_state.pop("get-snapshot", None)
            except ValueError as exc:
                st.error(str(exc))
                st.session_state.pop("get-snapshot", None)

        snap = st.session_state.get("get-snapshot")
        if snap:
            shown = {k: v for k, v in snap.items() if k != "value"}
            st.json(shown)
            # Re-fetch value if reveal toggled after the initial Read
            if reveal and "value" not in snap:
                try:
                    revealed = sec.get_secret(
                        rname,
                        reveal=True,
                        version=st.session_state.get("get-snapshot-version-arg"),
                    )
                    snap = {**snap, "value": revealed.get("value")}
                    st.session_state["get-snapshot"] = snap
                except Exception:
                    # Best-effort re-fetch on toggle; surface details only in debug.
                    logger.debug("reveal re-fetch failed for %r", rname, exc_info=True)
            elif not reveal and "value" in snap:
                snap = {k: v for k, v in snap.items() if k != "value"}
                st.session_state["get-snapshot"] = snap
            if reveal and "value" in snap:
                st.warning(
                    t(
                        "⚠️ Valor revelado em sessão. Não compartilhe a tela.",
                        "⚠️ Value revealed in session. Don't share your screen.",
                    )
                )
                st.code(snap["value"], language="text")
                version_arg = st.session_state.get("get-snapshot-version-arg")
                if version_arg:
                    st.caption(
                        t(
                            f"📜 Lendo versão histórica `{version_arg[:8]}…`. "
                            "Em produção, evite pinar versão — quebra rotação.",
                            f"📜 Reading historical version `{version_arg[:8]}…`. "
                            "In production, avoid pinning versions — it breaks rotation.",
                        )
                    )
        _show_code(st, "get_secret", vault_url=url, name="demo-api-token")

    _read_block()

    st.divider()
    st.markdown(t("##### Versões", "##### Versions"))
    st.caption(
        t(
            "Cada `set_secret` no mesmo nome cria uma **nova versão**. As antigas continuam "
            "acessíveis por GUID. Útil pra rollback, A/B e revogação reversível.",
            "Each `set_secret` on the same name creates a **new version**. Older ones remain "
            "accessible by GUID. Useful for rollback, A/B and reversible revocation.",
        )
    )
    with st.expander(
        t(
            "📚 Disable vs Delete vs Pinning — quando usar cada um?",
            "📚 Disable vs Delete vs Pinning — when to use each?",
        )
    ):
        st.markdown(
            t(
                "- **Disable** (`enabled=False`): a versão fica no vault mas `get_secret` "
                "retorna `Forbidden`. **Reversível** com 1 clique. Ideal pra revogar credencial "
                "vazada **sem perder histórico de auditoria**.\n"
                "- **Delete** (`begin_delete_secret`): apaga **todas** as versões (soft-delete por "
                "padrão, recuperável até o purge). Use quando o segredo não existe mais — não pra revogar 1 versão.\n"
                '- **Pinning** (`get_secret(name, version="abc...")`): app lê uma versão específica. '
                "**Tradeoff:** rotação não te alcança automaticamente — você precisa fazer deploy "
                "ou invalidar cache. Use só quando a estabilidade da versão importa mais que rotação "
                "(ex.: assinatura de release, baseline imutável).\n"
                "- **Latest** (`get_secret(name)` sem version): traz a **versão atualmente ativa**. "
                "⚠️ Se você desabilitar a current, a próxima leitura sem version **falha** — "
                "Key Vault não faz fallback automático pra versão anterior.",
                "- **Disable** (`enabled=False`): version stays in the vault but `get_secret` "
                "returns `Forbidden`. **Reversible** in 1 click. Ideal to revoke a leaked credential "
                "**without losing audit history**.\n"
                "- **Delete** (`begin_delete_secret`): wipes **all** versions (soft-delete by "
                "default, recoverable until purged). Use when the secret no longer exists — not to revoke 1 version.\n"
                '- **Pinning** (`get_secret(name, version="abc...")`): app reads a specific version. '
                "**Tradeoff:** rotation doesn't reach you automatically — you need to deploy "
                "or invalidate cache. Use only when version stability matters more than rotation "
                "(e.g. release signing, immutable baseline).\n"
                "- **Latest** (`get_secret(name)` without version): returns the **currently active version**. "
                "⚠️ If you disable the current one, the next read without version **fails** — "
                "Key Vault does not auto-fallback to the previous version.",
            )
        )
    _perm(st, t("secrets/list, secrets/set (pra enable/disable)", "secrets/list, secrets/set (for enable/disable)"))
    vname = st.text_input(t("Segredo", "Secret"), value="demo-api-token", key="ver-name")
    if st.button(t("Listar versões", "List versions"), key="ver-do"):
        try:
            st.session_state["ver-data"] = kvcache_ui.cached_list_versions(url, vname)
            st.session_state["ver-data-name"] = vname
        except Exception as exc:
            st.error(f"{t('Falha', 'Failed')}: {exc}")
            st.session_state["ver-data"] = []

    versions_data = st.session_state.get("ver-data", [])
    if versions_data:
        st.dataframe(
            [
                {
                    "version": v["version"],
                    "enabled": v["enabled"],
                    "created_on": v.get("created_on"),
                    "tags": ", ".join(f"{k}={x}" for k, x in (v.get("tags") or {}).items()),
                }
                for v in versions_data
            ],
            width="stretch",
            hide_index=True,
        )

        st.markdown(
            t(
                "###### Enable / Disable versão (revogação reversível)",
                "###### Enable / Disable version (reversible revocation)",
            )
        )
        owned_name = st.session_state.get("ver-data-name", vname)
        opts = [f"{v['version']}  ·  {'✅ enabled' if v['enabled'] else '⛔ disabled'}" for v in versions_data]
        idx = st.selectbox(
            t("Versão", "Version"),
            options=list(range(len(opts))),
            format_func=lambda i: opts[i],
            key="ver-pick",
        )
        chosen = versions_data[idx]
        b1, b2 = st.columns(2)
        if b1.button("✅ Enable", key="ver-enable", disabled=chosen["enabled"]):
            try:
                sec.set_version_enabled(owned_name, chosen["version"], enabled=True)
                kvcache_ui.invalidate_all()
                st.success(f"{t('Versão', 'Version')} `{chosen['version'][:8]}…` {t('habilitada', 'enabled')}.")
                st.rerun()
            except Exception as exc:
                st.error(f"{t('Falha', 'Failed')}: {exc}")
        if b2.button("⛔ Disable", key="ver-disable", disabled=not chosen["enabled"]):
            try:
                sec.set_version_enabled(owned_name, chosen["version"], enabled=False)
                kvcache_ui.invalidate_all()
                st.warning(
                    t(
                        f"Versão `{chosen['version'][:8]}…` desabilitada. "
                        "`get_secret` agora retorna Forbidden pra ela.",
                        f"Version `{chosen['version'][:8]}…` disabled. `get_secret` now returns Forbidden for it.",
                    )
                )
                st.rerun()
            except Exception as exc:
                st.error(f"{t('Falha', 'Failed')}: {exc}")
    _show_code(st, "list_versions", vault_url=url, name="demo-api-token")
    _show_code(st, "set_version_enabled", vault_url=url, name="demo-api-token")

    st.divider()

    # ---- cache consciente ----
    st.markdown(t("##### Cache consciente (TTL em memória)", "##### Conscious cache (in-memory TTL)"))
    st.caption(
        t(
            "Ler do Key Vault a cada request soma latência, gera throttling e custa "
            "dinheiro. **Padrão correto:** ler 1× → cachear → invalidar na rotação.",
            "Reading from Key Vault on every request adds latency, causes throttling and costs "
            "money. **Correct pattern:** read 1× → cache → invalidate on rotation.",
        )
    )
    from ..keyvault import cache as kvcache

    cc1, cc2, cc3, cc4 = st.columns([2, 1, 1, 1])
    cname = cc1.text_input(t("Segredo", "Secret"), value="demo-api-token", key="cache-name")
    ttl = cc2.number_input("TTL (s)", min_value=1, max_value=3600, value=60, key="cache-ttl")
    if cc3.button(t("🔁 Ler (com cache)", "🔁 Read (cached)"), key="cache-read"):
        try:
            kvcache.cached_secret_value(cname, ttl_s=float(ttl))
            st.session_state["cache-last"] = "ok"
        except Exception as exc:
            st.error(f"{t('Falha', 'Failed')}: {exc}")
    if cc4.button(
        t("🧹 Invalidar", "🧹 Invalidate"),
        key="cache-inv",
        help=t(
            "Simula rotação: força próximo read a ir no Key Vault.",
            "Simulates rotation: forces next read to hit Key Vault.",
        ),
    ):
        n = kvcache.invalidate(cname or None)
        st.toast(f"{n} {t('entrada(s) invalidada(s)', 'entry(ies) invalidated')}.")

    s = kvcache.stats()
    m1, m2, m3, m4, m5 = st.columns(5)
    m1.metric("hits", s["hits"])
    m2.metric("misses", s["misses"])
    m3.metric(t("evictions (TTL)", "evictions (TTL)"), s["evictions"])
    m4.metric(t("invalidações", "invalidations"), s["invalidations"])
    m5.metric(t("entradas", "entries"), s["size"])
    st.caption(
        t(
            "**Hit:** veio da memória (sem chamar Azure). "
            "**Miss:** primeira leitura ou TTL expirado. "
            "**Eviction:** TTL venceu numa leitura. "
            "**Invalidação:** apagada manualmente (post-rotação).",
            "**Hit:** served from memory (no Azure call). "
            "**Miss:** first read or TTL expired. "
            "**Eviction:** TTL expired on a read. "
            "**Invalidation:** manually dropped (post-rotation).",
        )
    )
    _show_code(st, "cached_secret_value", vault_url=url, name="demo-api-token")

    st.divider()

    # ---- soft-delete + recover ----
    st.markdown("##### Soft-delete & Recover")
    _perm(st, "secrets/delete", "secrets/recover")

    try:
        active_names = [s["name"] for s in kvcache_ui.cached_list_secrets(url)]
    except Exception as exc:  # noqa: BLE001
        active_names = []
        st.caption(f"⚠️ {t('não consegui listar ativos', 'could not list active')}: {exc}")
    try:
        deleted_names = [d["name"] for d in kvcache_ui.cached_list_deleted_secrets(url)]
    except Exception as exc:  # noqa: BLE001
        deleted_names = []
        st.caption(f"⚠️ {t('não consegui listar deletados', 'could not list deleted')}: {exc}")

    c1, c2 = st.columns(2)
    with c1:
        empty_active = t("— vazio —", "— empty —")
        dname = st.selectbox(
            t("Segredo a deletar", "Secret to delete"),
            options=active_names or [empty_active],
            key="del-name",
            disabled=not active_names,
        )
        if st.button(t("🗑️ Soft-delete", "🗑️ Soft-delete"), key="del-do", type="secondary", disabled=not active_names):
            try:
                d = sec.delete_secret(dname)
                kvcache_ui.invalidate_all()
                st.success(
                    f"{t('Deletado. Recuperável até', 'Deleted. Recoverable until')} {d['scheduled_purge_date']}."
                )
                st.rerun()
            except Exception as exc:
                st.error(f"{t('Falha', 'Failed')}: {exc}")
        _show_code(st, "delete_secret", vault_url=url, name="<nome>")
    with c2:
        empty_trash = t("— lixeira vazia —", "— trash empty —")
        rname = st.selectbox(
            t("Segredo a recuperar", "Secret to recover"),
            options=deleted_names or [empty_trash],
            key="rec-name",
            disabled=not deleted_names,
        )
        if st.button(t("♻️ Recover", "♻️ Recover"), key="rec-do", disabled=not deleted_names):
            try:
                meta = sec.recover_secret(rname)
                kvcache_ui.invalidate_all()
                st.success(f"{t('Recuperado', 'Recovered')}: **{meta['name']}** (v {meta['version']}).")
                st.rerun()
            except Exception as exc:
                st.error(f"{t('Falha', 'Failed')}: {exc}")
        _show_code(st, "recover_secret", vault_url=url, name="<nome>")

    # Tag update snippet (used implicitly by rotate_dual via merge_tags).
    _show_code(
        st,
        "set_secret",
        vault_url=url,
        name="demo-api-token",
        value="<v2>",
        content_type="text/plain",
        tags={"role": "active"},
    )

    st.markdown(t("###### Lixeira (soft-deleted)", "###### Trash (soft-deleted)"))
    if st.button(t("Listar deletados", "List deleted"), key="del-list"):
        try:
            deleted = kvcache_ui.cached_list_deleted_secrets(url)
            st.dataframe(deleted, width="stretch", hide_index=True)
        except Exception as exc:
            st.error(f"{t('Falha', 'Failed')}: {exc}")
    _show_code(st, "list_deleted", vault_url=url)

    st.warning(
        t(
            "**Purge** está desabilitado nesta demo. Em produção, exige role "
            "`Key Vault Purge Operator` *e* o vault não pode ter **purge protection** ligado. "
            "É a única operação **irreversível**.",
            "**Purge** is disabled in this demo. In production it requires the "
            "`Key Vault Purge Operator` role *and* the vault must not have **purge protection** on. "
            "It is the only **irreversible** operation.",
        )
    )


# ---------------------------------------------------------------- Rotation


def _tab_rotation(st: Any) -> None:
    st.subheader(t("Rotação — sem rezar", "Rotation — without praying"))

    url = get_vault_url()

    if not _is_dev(st):
        st.markdown(
            t(
                "Duas estratégias cobrem 100% dos casos reais:\n"
                "- **Single-credential**: um único token. Atualizar = nova versão. "
                "O app que lê *latest* pega sozinho.\n"
                "- **Dual-credential**: duas coexistem. Cria a nova → vira o ponteiro → "
                "valida → desativa a antiga. **Zero downtime**.",
                "Two strategies cover 100% of real cases:\n"
                "- **Single-credential**: one token. Update = new version. "
                "Apps reading *latest* pick it up automatically.\n"
                "- **Dual-credential**: two coexist. Create new → flip pointer → "
                "validate → disable old. **Zero downtime**.",
            )
        )
    else:
        st.markdown(
            t(
                "O ponteiro de credencial ativa **não** mora no Key Vault em produção; "
                "ele vive em **App Configuration** com Feature Flags. Para a demo, usamos "
                "a tag `role=active` no próprio secret como simulação.",
                "The active credential pointer does **not** live in Key Vault in production; "
                "it lives in **App Configuration** with Feature Flags. For the demo we use "
                "the tag `role=active` on the secret itself as a stand-in.",
            )
        )

    st.divider()
    st.markdown(t("##### Single-credential", "##### Single-credential"))
    _perm(st, "secrets/get", "secrets/list", "secrets/set")

    @st.fragment
    def _single_block() -> None:
        name = st.text_input(t("Segredo", "Secret"), value="demo-api-token", key="rs-name")

        def _render_versions_for(secret_name: str, label: str) -> None:
            st.markdown(f"###### {label}")
            try:
                versions = sec.list_versions(secret_name)
                latest = sec.get_secret(secret_name)
            except KeyError:
                st.caption(t("— segredo não existe —", "— secret does not exist —"))
                return
            except Exception as exc:
                st.error(f"{t('Falha', 'Failed')}: {exc}")
                return
            latest_v = latest.get("version")
            rows = []
            for v in sorted(versions, key=lambda x: x.get("created_on") or "", reverse=True):
                if v.get("version") == latest_v:
                    badge = "🟢 latest (ativa)"
                elif v.get("enabled"):
                    badge = "✅ enabled"
                else:
                    badge = "⛔ disabled"
                rows.append(
                    {
                        "version": (v.get("version") or "")[:8] + "…",
                        "status": badge,
                        "enabled": v.get("enabled"),
                        "created_on": v.get("created_on"),
                        "tags": v.get("tags") or {},
                    }
                )
            st.dataframe(rows, width="stretch", hide_index=True)

        st.markdown(t("###### 1) Estado atual (antes)", "###### 1) Current state (before)"))
        # Always show the current "latest" badge so the user never wonders
        # which version is the active one.
        try:
            latest_now = sec.get_secret(name)
            st.caption(
                f"🟢 latest: `{(latest_now.get('version') or '')[:8]}…`  ·  "
                f"{t('atualizado em', 'updated at')} `{latest_now.get('updated_on') or '—'}`"
            )
        except KeyError:
            st.caption(t("— segredo não existe ainda —", "— secret does not exist yet —"))
        except Exception as exc:
            st.caption(f"{t('Falha lendo latest', 'Failed reading latest')}: {exc}")

        c1, c2 = st.columns([1, 3])
        show_now = c1.button(t("Mostrar atual", "Show current"), key="rs-show")
        reveal_before = c2.toggle(
            t("revelar valor", "reveal value"),
            value=False,
            key="rs-reveal-before",
            help=t(
                "Em produção a UI nunca mostra valores. Aqui é só para a demo.",
                "In production the UI never shows values. Here it's just for the demo.",
            ),
        )
        if show_now:
            try:
                cur = sec.get_secret(name, reveal=reveal_before)
                st.session_state["rs-before-snapshot"] = cur
                st.session_state["rs-before-version"] = cur.get("version")
                st.session_state.pop("rs-after-snapshot", None)
            except KeyError as exc:
                st.error(str(exc))
            except Exception as exc:
                st.error(f"{t('Falha', 'Failed')}: {exc}")

        before_snap = st.session_state.get("rs-before-snapshot")
        if before_snap:
            shown = {k: v for k, v in before_snap.items() if k != "value"}
            st.json(shown, expanded=True)
            # Re-fetch the value if the toggle was flipped after the initial click,
            # so the user sees the result without pressing "Mostrar atual" again.
            if reveal_before and "value" not in before_snap:
                try:
                    revealed = sec.get_secret(name, reveal=True)
                    before_snap = {**before_snap, "value": revealed.get("value")}
                    st.session_state["rs-before-snapshot"] = before_snap
                except Exception:
                    # Best-effort re-fetch on toggle; surface details only in debug.
                    logger.debug("reveal re-fetch failed for %r", name, exc_info=True)
            elif not reveal_before and "value" in before_snap:
                before_snap = {k: v for k, v in before_snap.items() if k != "value"}
                st.session_state["rs-before-snapshot"] = before_snap
            if reveal_before and "value" in before_snap:
                st.warning(
                    t(
                        "⚠️ Valor revelado em sessão. Não compartilhe a tela.",
                        "⚠️ Value revealed in session. Don't share your screen.",
                    )
                )
                st.code(before_snap["value"], language="text")
            _render_versions_for(name, t("Versões antes", "Versions before"))

        st.markdown(t("###### 2) Rotacionar", "###### 2) Rotate"))
        with st.form("rot-single"):
            new_value = st.text_input(t("Novo valor", "New value"), type="password", key="rs-val")
            ok = st.form_submit_button(t("Rotacionar", "Rotate"))
        if ok:
            try:
                meta = sec.rotate_single(name, new_value)
                kvcache_ui.invalidate_all()
                before_v = st.session_state.get("rs-before-version")
                msg = (
                    f"{t('Nova versão', 'New version')} `{meta['version'][:8]}…` "
                    f"{t('é a ativa (latest)', 'is now active (latest)')}."
                )
                if before_v and before_v != meta["version"]:
                    msg += f" {t('Anterior', 'Previous')}: `{before_v[:8]}…`."
                st.success(msg)
                st.session_state["rs-after-snapshot"] = sec.get_secret(name)
            except Exception as exc:
                st.error(f"{t('Falha', 'Failed')}: {exc}")

        after_snap = st.session_state.get("rs-after-snapshot")
        if after_snap:
            st.markdown(t("###### 3) Estado depois", "###### 3) State after"))
            st.json(after_snap, expanded=True)
            _render_versions_for(name, t("Versões depois", "Versions after"))
            st.caption(
                t(
                    "ℹ️ No padrão **single-credential** a versão anterior continua habilitada por "
                    "padrão do Azure. O app lê `latest` e pega v2 sozinho. Para revogar v1 "
                    "imediatamente (caso de incidente), use *Disable version*.",
                    "ℹ️ In **single-credential** the previous version stays enabled by Azure default. "
                    "The app reads `latest` and picks v2 automatically. To revoke v1 immediately "
                    "(incident response), use *Disable version*.",
                )
            )

    _single_block()
    _show_code(st, "rotate_single", vault_url=url, name="demo-api-token", new_value="<v2>")

    st.divider()
    st.markdown(t("##### Dual-version (pinned cutover)", "##### Dual-version (pinned cutover)"))
    _perm(st, "secrets/get", "secrets/list", "secrets/set")
    if not _is_dev(st):
        st.markdown(
            t(
                "Cenário **versão pinada**: o consumidor lê uma **versão específica** (não `latest`). "
                "Para rotacionar sem downtime: 1) cria v2 enquanto consumidor segue em v1, "
                "2) flipa o pin para v2, 3) desabilita v1 quando o overlap fechou.",
                "**Pinned-version** scenario: the consumer reads a **specific version** (not `latest`). "
                "To rotate without downtime: 1) create v2 while consumer keeps reading v1, "
                "2) flip pin to v2, 3) disable v1 once the overlap closed.",
            )
        )
    else:
        st.markdown(
            t(
                "O **pin** simulado aqui mora em `st.session_state`; em produção fica em "
                "App Configuration / Feature Flag / config map do consumidor.",
                "The simulated **pin** lives in `st.session_state`; in production it lives in "
                "App Configuration / Feature Flag / consumer config map.",
            )
        )

    name_d = st.text_input(t("Segredo", "Secret"), value="demo-api-token", key="rd-name")

    def _render_versions_for_dual(secret_name: str, label: str, pinned: str | None) -> None:
        st.markdown(f"###### {label}")
        try:
            versions = sec.list_versions(secret_name)
            latest = sec.get_secret(secret_name)
        except KeyError:
            st.caption(t("— segredo não existe —", "— secret does not exist —"))
            return
        except Exception as exc:
            st.error(f"{t('Falha', 'Failed')}: {exc}")
            return
        latest_v = latest.get("version")
        rows = []
        for v in sorted(versions, key=lambda x: x.get("created_on") or "", reverse=True):
            badges: list[str] = []
            if v.get("version") == pinned:
                badges.append("📌 pinned (consumer)")
            if v.get("version") == latest_v:
                badges.append("🟢 latest")
            if not v.get("enabled"):
                badges.append("⛔ disabled")
            elif not badges:
                badges.append("✅ enabled")
            rows.append(
                {
                    "version": (v.get("version") or "")[:8] + "…",
                    "status": " · ".join(badges),
                    "enabled": v.get("enabled"),
                    "created_on": v.get("created_on"),
                    "tags": v.get("tags") or {},
                }
            )
        st.dataframe(rows, width="stretch", hide_index=True)

    pinned_key = f"rd-pinned-{name_d}"

    # ----- 1) state ----
    st.markdown(t("###### 1) Estado atual", "###### 1) Current state"))
    # Always show the current "latest" badge (informativo — neste padrão o
    # consumidor lê pela versão pinada, não por latest).
    try:
        latest_d = sec.get_secret(name_d)
        st.caption(
            f"🟢 latest: `{(latest_d.get('version') or '')[:8]}…`  ·  "
            f"{t('atualizado em', 'updated at')} `{latest_d.get('updated_on') or '—'}`  ·  "
            f"{t('informativo — consumidor segue o pin', 'informational — consumer follows the pin')}"
        )
    except KeyError:
        st.caption(t("— segredo não existe ainda —", "— secret does not exist yet —"))
    except Exception as exc:
        st.caption(f"{t('Falha lendo latest', 'Failed reading latest')}: {exc}")

    pinned_now = st.session_state.get(pinned_key)
    cshow1, cshow2 = st.columns([1, 2])
    if cshow1.button(t("Mostrar versões", "Show versions"), key="rd-show"):
        st.session_state["rd-show-flag"] = True
    if pinned_now:
        cshow2.caption(f"📌 {t('Pin atual', 'Current pin')}: `{pinned_now[:8]}…`")
    else:
        cshow2.caption(
            t(
                "Sem pin — consumidor leria `latest`. Pine uma versão para começar.",
                "No pin — consumer would read `latest`. Pin a version to start.",
            )
        )

    if st.session_state.get("rd-show-flag"):
        _render_versions_for_dual(name_d, t("Versões", "Versions"), pinned_now)

    # ----- pin initial / pick ----
    try:
        all_versions = sec.list_versions(name_d)
    except Exception:
        all_versions = []
    enabled_options = [v["version"] for v in all_versions if v.get("enabled") and v.get("version")]
    if enabled_options:
        st.markdown(t("###### Pinar uma versão (consumer config)", "###### Pin a version (consumer config)"))
        cpin1, cpin2 = st.columns([3, 1])
        labels = [f"{vv[:8]}… {'(latest)' if vv == enabled_options[0] else ''}".strip() for vv in enabled_options]
        idx = enabled_options.index(pinned_now) if pinned_now in enabled_options else 0
        choice_label = cpin1.selectbox(
            t("Versão", "Version"),
            options=labels,
            index=idx,
            key="rd-pin-pick",
        )
        chosen_pin = enabled_options[labels.index(choice_label)]
        if cpin2.button(t("📌 Pinar", "📌 Pin"), key="rd-pin-do"):
            st.session_state[pinned_key] = chosen_pin
            st.success(f"{t('Pinado em', 'Pinned to')} `{chosen_pin[:8]}…`")
            st.rerun()

    # ----- 2) create new version (consumer ainda em v1) -----
    st.markdown(
        t(
            "###### 2) Criar nova versão (consumidor segue na pinada)",
            "###### 2) Create new version (consumer keeps reading the pinned one)",
        )
    )
    with st.form("rot-dual"):
        new_value_d = st.text_input(t("Novo valor (v2)", "New value (v2)"), type="password", key="rd-val")
        ok_d = st.form_submit_button(t("Criar v2", "Create v2"))
    if ok_d:
        try:
            meta = sec.rotate_single(name_d, new_value_d)
            kvcache_ui.invalidate_all()
            st.session_state["rd-new-version"] = meta.get("version")
            st.success(
                f"{t('Nova versão criada', 'New version created')}: `{meta['version'][:8]}…`. "
                f"{t('Consumidor ainda lê', 'Consumer still reads')} "
                f"`{(pinned_now or '—')[:8]}…`."
            )
            _render_versions_for_dual(
                name_d,
                t("Estado depois de criar v2", "State after creating v2"),
                pinned_now,
            )
        except Exception as exc:
            st.error(f"{t('Falha', 'Failed')}: {exc}")

    # ----- 3) flip pin to new version -----
    # ----- 3) flip pin to new version -----
    new_v = st.session_state.get("rd-new-version")
    st.markdown(
        t(
            "###### 3) Flipar o pin (cutover do consumidor)",
            "###### 3) Flip pin (consumer cutover)",
        )
    )
    st.caption(
        t(
            "Selecione a versão para onde o consumidor deve migrar e clique **📌 Pinar**. "
            "Enquanto o pin não muda, o consumidor continua lendo a versão anterior — "
            "zero downtime durante a criação da v2.",
            "Select the version the consumer should migrate to and click **📌 Pin**. "
            "Until the pin changes the consumer keeps reading the previous version — "
            "zero downtime while creating v2.",
        )
    )
    try:
        all_versions_flip = sec.list_versions(name_d)
    except Exception:
        all_versions_flip = []
    flip_options = [v["version"] for v in all_versions_flip if v.get("enabled") and v.get("version")]
    if flip_options:
        cf1, cf2 = st.columns([3, 1])
        flip_labels = []
        for vv in flip_options:
            badges = []
            if vv == new_v:
                badges.append(t("nova v2", "new v2"))
            if vv == pinned_now:
                badges.append(t("pin atual", "current pin"))
            suffix = f"  ({', '.join(badges)})" if badges else ""
            flip_labels.append(f"{vv[:8]}…{suffix}")
        flip_default = flip_options.index(new_v) if new_v in flip_options else 0
        flip_choice_label = cf1.selectbox(
            t("Versão destino", "Target version"),
            options=flip_labels,
            index=flip_default,
            key="rd-flip-pick",
        )
        flip_chosen = flip_options[flip_labels.index(flip_choice_label)]
        if cf2.button(
            t("📌 Pinar", "📌 Pin"),
            key="rd-flip",
            disabled=flip_chosen == pinned_now,
        ):
            previous_pin = pinned_now
            st.session_state[pinned_key] = flip_chosen
            st.session_state["rd-prev-pin"] = previous_pin
            st.success(
                f"{t('Pin agora aponta para', 'Pin now points to')} `{flip_chosen[:8]}…`. "
                f"{t('Anterior', 'Previous')}: `{(previous_pin or '—')[:8]}…`."
            )
            st.rerun()
    else:
        st.caption(t("Nenhuma versão habilitada disponível.", "No enabled versions available."))

    # ----- 4) disable old version -----
    st.markdown(
        t(
            "###### 4) Desabilitar versão antiga",
            "###### 4) Disable previous version",
        )
    )
    st.caption(
        t(
            "Espere o pior consumidor reciclar / redeploy. Depois desabilite a versão "
            "antiga — reversível (`enabled=True` volta).",
            "Wait for the worst-case consumer to recycle / redeploy. Then disable the "
            "old version — reversible (`enabled=True` brings it back).",
        )
    )
    prev_pin = st.session_state.get("rd-prev-pin")
    if prev_pin:
        st.caption(f"{t('Versão a desabilitar', 'Version to disable')}: `{prev_pin}`")
    if st.button(
        t("⛔ Desabilitar versão antiga", "⛔ Disable old version"),
        key="rd-disable",
        disabled=not prev_pin,
    ):
        try:
            sec.set_version_enabled(name_d, prev_pin, enabled=False)
            kvcache_ui.invalidate_all()
            st.success(t("Versão antiga desabilitada.", "Old version disabled."))
            _render_versions_for_dual(
                name_d,
                t("Estado final", "Final state"),
                st.session_state.get(pinned_key),
            )
        except Exception as exc:
            st.error(f"{t('Falha', 'Failed')}: {exc}")

    _show_code(st, "rotate_dual", vault_url=url, name="demo-api-token", new_value="<v2>")


# ---------------------------------------------------------------- Certificates


def _tab_certificates(st: Any) -> None:
    st.subheader(t("Certificates — identidade da aplicação", "Certificates — application identity"))

    url = get_vault_url()

    if not _is_dev(st):
        st.markdown(
            t(
                "Certificados representam **identidade** (mTLS, assinatura). A chave "
                "privada vive no Key Vault — o app pede *operações*, nunca o material.",
                "Certificates represent **identity** (mTLS, signing). The private "
                "key lives inside Key Vault — the app asks for *operations*, never the material.",
            )
        )

    st.markdown(t("##### Listar", "##### List"))
    _perm(st, "certificates/list")
    if st.button(t("Atualizar lista", "Refresh list"), key="cert-list"):
        kvcache_ui.invalidate_all()
        st.rerun()
    items = kvcache_ui.cached_list_certificates(url)
    if items:
        st.dataframe(
            [
                {
                    "name": i["name"],
                    "enabled": i["enabled"],
                    "thumbprint": i.get("x509_thumbprint"),
                    "expires_on": i.get("expires_on"),
                }
                for i in items
            ],
            width="stretch",
            hide_index=True,
        )
    else:
        st.caption(t("Nenhum certificado.", "No certificates."))
    _show_code(st, "list_certificates", vault_url=url)

    st.divider()
    st.markdown(t("##### Criar self-signed (demo)", "##### Create self-signed (demo)"))
    _perm(st, "certificates/create", "certificates/get")
    with st.form("cert-create"):
        cname = st.text_input(t("Nome", "Name"), value="client-cert-demo", key="cc-name")
        ok = st.form_submit_button(t("Criar (~5–15s)", "Create (~5–15s)"))
    if ok:
        with st.spinner(t("Emitindo certificado…", "Issuing certificate…")):
            try:
                meta = certs.create_self_signed(cname)
                kvcache_ui.invalidate_all()
                st.success(f"{t('Criado', 'Created')} **{meta['name']}**. Thumbprint: `{meta['x509_thumbprint']}`.")
            except Exception as exc:
                st.error(f"{t('Falha', 'Failed')}: {exc}")
    _show_code(st, "create_certificate", vault_url=url, name="client-cert-demo")

    st.divider()
    st.markdown(t("##### Baixar parte pública (.cer)", "##### Download public part (.cer)"))
    _perm(st, "certificates/get")
    gname = st.text_input(t("Nome", "Name"), value="client-cert-demo", key="cg-name")
    if st.button(t("Carregar metadata + .cer", "Load metadata + .cer"), key="cg-go"):
        try:
            data = certs.get_certificate(gname)
            st.json({k: v for k, v in data.items() if k != "cer_b64"})
            v1, v2, v3 = st.columns(3)
            v1.metric(
                t("Parte pública (.cer)", "Public part (.cer)"),
                t("Disponível", "Available") if data.get("cer_b64") else "—",
            )
            v2.metric(
                t("Parte privada", "Private part"),
                t("No Key Vault", "Inside Key Vault"),
                t("não exibida", "not shown"),
            )
            exportable = data.get("private_key_exportable")
            if exportable is True:
                v3.metric(t("Exportável", "Exportable"), t("Sim", "Yes"))
            elif exportable is False:
                v3.metric(t("Exportável", "Exportable"), t("Não", "No"))
            else:
                v3.metric(t("Exportável", "Exportable"), "—")
            if data.get("cer_b64"):
                import base64

                der = base64.b64decode(data["cer_b64"])
                st.download_button(
                    t("⬇️ Baixar certificado público (.cer)", "⬇️ Download public certificate (.cer)"),
                    data=der,
                    file_name=f"{gname}.cer",
                    mime="application/x-x509-ca-cert",
                )
                st.caption(
                    t(
                        "Apenas a parte pública é exposta. A chave privada permanece no Key Vault.",
                        "Only the public part is exposed. The private key stays in Key Vault.",
                    )
                )
                st.code(
                    t(
                        "public: .cer (DER)\nprivate: ******** (inside Key Vault)",
                        "public: .cer (DER)\nprivate: ******** (inside Key Vault)",
                    ),
                    language="text",
                )
        except KeyError as exc:
            st.error(str(exc))
        except Exception as exc:
            st.error(f"{t('Falha', 'Failed')}: {exc}")
    _show_code(st, "get_certificate", vault_url=url, name="client-cert-demo")

    st.divider()
    st.markdown(t("##### Rotação de certificado", "##### Certificate rotation"))
    _perm(st, "certificates/get", "certificates/create", "certificates/update")
    cert_names = [i["name"] for i in items] if items else []
    if not cert_names:
        st.caption(t("Crie um certificado para habilitar rotação.", "Create a certificate to enable rotation."))
    else:
        rcert = st.selectbox(
            t("Certificado", "Certificate"),
            options=cert_names,
            key="cert-rot-name",
        )
        versions = kvcache_ui.cached_list_certificate_versions(url, rcert)
        latest_ver = versions[0].get("version") if versions else None
        if latest_ver:
            st.caption(f"🟢 latest: `{latest_ver[:8]}…`")
        if versions:
            st.dataframe(
                [
                    {
                        "version": v.get("version"),
                        "enabled": v.get("enabled"),
                        "thumbprint": v.get("x509_thumbprint"),
                        "expires_on": v.get("expires_on"),
                        "created_on": v.get("created_on"),
                    }
                    for v in versions
                ],
                width="stretch",
                hide_index=True,
            )

        crot1, crot2 = st.columns(2)
        with crot1:
            if st.button(t("🔁 Emitir nova versão", "🔁 Issue new version"), key="cert-rot-create"):
                with st.spinner(t("Emitindo nova versão…", "Issuing new version…")):
                    try:
                        meta = certs.create_self_signed(rcert)
                        kvcache_ui.invalidate_all()
                        st.success(
                            f"{t('Nova versão emitida', 'New version issued')}: `{(meta.get('version') or '')[:8]}…`"
                        )
                        st.rerun()
                    except Exception as exc:
                        st.error(f"{t('Falha', 'Failed')}: {exc}")
        with crot2:
            disable_options = [
                v.get("version")
                for v in versions
                if v.get("enabled") and v.get("version") and v.get("version") != latest_ver
            ]
            if disable_options:
                disable_pick = st.selectbox(
                    t("Desabilitar versão antiga", "Disable old version"),
                    options=disable_options,
                    format_func=lambda x: f"{x[:8]}…",
                    key="cert-disable-pick",
                )
                if st.button(t("⛔ Desabilitar", "⛔ Disable"), key="cert-disable-do"):
                    try:
                        certs.set_version_enabled(rcert, disable_pick, enabled=False)
                        kvcache_ui.invalidate_all()
                        st.success(f"{t('Versão desabilitada', 'Version disabled')}: `{disable_pick[:8]}…`")
                        st.rerun()
                    except Exception as exc:
                        st.error(f"{t('Falha', 'Failed')}: {exc}")
            else:
                st.caption(
                    t("Nenhuma versão antiga habilitada para desabilitar.", "No enabled old version to disable.")
                )

    _show_code(st, "rotate_certificate", vault_url=url, name="client-cert-demo")

    st.divider()
    st.markdown("##### Soft-delete & Recover")
    _perm(st, "certificates/delete", "certificates/recover")
    c1, c2 = st.columns(2)
    dn = c1.text_input(t("Deletar", "Delete"), value="", key="cd-name")
    if c1.button("🗑️ Soft-delete", key="cd-do"):
        try:
            d = certs.delete_certificate(dn)
            kvcache_ui.invalidate_all()
            st.success(f"{t('Deletado. Purge', 'Deleted. Purge')}: {d['scheduled_purge_date']}.")
        except Exception as exc:
            st.error(f"{t('Falha', 'Failed')}: {exc}")
    rn = c2.text_input("Recover", value="", key="cr-name")
    if c2.button("♻️ Recover", key="cr-do"):
        try:
            certs.recover_certificate(rn)
            kvcache_ui.invalidate_all()
            st.success(t("Recuperado.", "Recovered."))
        except Exception as exc:
            st.error(f"{t('Falha', 'Failed')}: {exc}")
    cc1, cc2 = st.columns(2)
    with cc1:
        _show_code(st, "delete_certificate", vault_url=url, name="<nome>")
    with cc2:
        _show_code(st, "recover_certificate", vault_url=url, name="<nome>")


# ---------------------------------------------------------------- Keys & Crypto


def _tab_keys(st: Any) -> None:
    st.subheader("Keys & Crypto — a chave nunca sai do Key Vault")

    url = get_vault_url()

    if not _is_dev(st):
        st.markdown(
            t(
                "**Envelope encryption** é o padrão de mercado (Storage, SQL TDE, BYOK): "
                "geramos uma chave de uso único (DEK) localmente para cifrar o dado, e "
                "pedimos ao Key Vault apenas para *embrulhar* essa DEK com a chave-mestra (KEK). "
                "O dado pode ser de qualquer tamanho; a chamada ao vault é mínima.",
                "**Envelope encryption** is the industry pattern (Storage, SQL TDE, BYOK): "
                "we generate a one-time key (DEK) locally to encrypt the data, and "
                "ask Key Vault only to *wrap* that DEK with the master key (KEK). "
                "Data can be any size; the call to the vault stays minimal.",
            )
        )

    # ---- list / create ----
    st.markdown(t("##### Listar / criar chaves", "##### List / create keys"))
    _perm(st, "keys/list", "keys/create")
    if st.button(t("Atualizar lista", "Refresh list"), key="k-list"):
        kvcache_ui.invalidate_all()
        st.rerun()
    klist = kvcache_ui.cached_list_keys(url)
    if klist:
        st.dataframe(
            [
                {
                    "name": k["name"],
                    "enabled": k["enabled"],
                    "version": k.get("version"),
                    "updated_on": k.get("updated_on"),
                }
                for k in klist
            ],
            width="stretch",
            hide_index=True,
        )
    else:
        st.caption(t("Nenhuma chave.", "No keys."))
    _show_code(st, "list_keys", vault_url=url)

    with st.form("k-create"):
        c1, c2 = st.columns([2, 1])
        kname = c1.text_input(t("Nome", "Name"), value="kek-demo", key="kc-name")
        size = c2.selectbox(t("Tamanho RSA", "RSA size"), [2048, 3072, 4096], index=0, key="kc-size")
        ok = st.form_submit_button(t("Criar RSA", "Create RSA"))
    if ok:
        try:
            meta = kk.create_rsa_key(kname, size=int(size))
            kvcache_ui.invalidate_all()
            st.success(
                f"{t('Chave', 'Key')} **{meta['name']}** "
                f"{t('criada (versão', 'created (version')} `{meta['version']}`)."
            )
        except Exception as exc:
            st.error(f"{t('Falha', 'Failed')}: {exc}")
    _show_code(st, "create_key", vault_url=url, name="kek-demo")

    st.divider()

    # ---- envelope encryption ----
    st.markdown(
        t(
            "##### Envelope encryption (criptografia em duas camadas)",
            "##### Envelope encryption (two-layer cryptography)",
        )
    )
    _perm(st, "keys/wrapKey", "keys/unwrapKey", "keys/get")
    with st.form("env-enc"):
        c1, c2 = st.columns([1, 2])
        ekname = c1.text_input(t("KEK (nome)", "KEK (name)"), value="kek-demo", key="env-kname")
        plaintext = c2.text_area(
            t("Mensagem a cifrar", "Message to encrypt"),
            value=t("Saldo confidencial: R$ 1.234,56", "Confidential balance: $1,234.56"),
            key="env-pt",
        )
        ok = st.form_submit_button(t("🔒 Cifrar", "🔒 Encrypt"))
    if ok:
        try:
            res = kk.envelope_encrypt(ekname, plaintext.encode("utf-8"))
            st.session_state["env_state"] = res
            st.success(
                t(
                    "Cifrado. Persista (ciphertext, iv, wrapped_dek).",
                    "Encrypted. Persist (ciphertext, iv, wrapped_dek).",
                )
            )
            st.code(
                f"kid          = {res['kid']}\n"
                f"iv           = {_hex(res['iv'])}\n"
                f"ciphertext   = {_hex(res['ciphertext'])}\n"
                f"wrapped_dek  = {_hex(res['wrapped_dek'])}\n"
                f"algorithm    = {res['algorithm']}",
                language="text",
            )
        except KeyError as exc:
            st.error(str(exc))
        except Exception as exc:
            st.error(f"{t('Falha', 'Failed')}: {exc}")
    _show_code(
        st,
        "envelope_encrypt",
        vault_url=url,
        key_name="kek-demo",
        plaintext="Saldo confidencial",
    )

    if "env_state" in st.session_state:
        st.markdown(t("###### Decifrar (reverso)", "###### Decrypt (reverse)"))
        if st.button(t("🔓 Decifrar com a KEK do Key Vault", "🔓 Decrypt using the Key Vault KEK"), key="env-dec"):
            try:
                s = st.session_state["env_state"]
                pt = kk.envelope_decrypt(s["kid"], s["iv"], s["ciphertext"], s["wrapped_dek"])
                st.success(t("Decifrado:", "Decrypted:"))
                st.code(pt.decode("utf-8", errors="replace"), language="text")
            except Exception as exc:
                st.error(f"{t('Falha', 'Failed')}: {exc}")
        _show_code(st, "envelope_decrypt", vault_url=url, key_name="kek-demo")

    st.divider()

    # ---- sign / verify ----
    st.markdown(t("##### Assinar e verificar (RS256)", "##### Sign and verify (RS256)"))
    _perm(st, "keys/sign", "keys/verify")
    with st.form("sig"):
        c1, c2 = st.columns([1, 2])
        skname = c1.text_input(t("Chave", "Key"), value="kek-demo", key="sg-name")
        msg = c2.text_input(t("Mensagem", "Message"), value="contrato#2026-04-29", key="sg-msg")
        ok = st.form_submit_button(t("✍️ Assinar", "✍️ Sign"))
    if ok:
        try:
            res = kk.sign_message(skname, msg.encode("utf-8"))
            st.session_state["sig_state"] = {**res, "message": msg.encode("utf-8")}
            st.success(t("Assinado.", "Signed."))
            st.code(
                f"kid       = {res['kid']}\nalgorithm = {res['algorithm']}\nsignature = {_hex(res['signature'])}",
                language="text",
            )
        except Exception as exc:
            st.error(f"{t('Falha', 'Failed')}: {exc}")
    if "sig_state" in st.session_state and st.button(t("🔍 Verificar", "🔍 Verify"), key="vf-do"):
        s = st.session_state["sig_state"]
        try:
            ok = kk.verify_signature(s["kid"], s["message"], s["signature"])
            (st.success if ok else st.error)(
                t("Assinatura válida ✅", "Signature valid ✅")
                if ok
                else t("Assinatura inválida ❌", "Signature invalid ❌")
            )
        except Exception as exc:
            st.error(f"{t('Falha', 'Failed')}: {exc}")
    _show_code(st, "sign_verify", vault_url=url, key_name="kek-demo", message="contrato")

    st.divider()
    st.markdown("##### Soft-delete & Recover")
    _perm(st, "keys/delete", "keys/recover")
    c1, c2 = st.columns(2)
    dn = c1.text_input(t("Deletar", "Delete"), value="", key="kd-name")
    if c1.button("🗑️ Soft-delete", key="kd-do"):
        try:
            d = kk.delete_key(dn)
            kvcache_ui.invalidate_all()
            st.success(f"{t('Deletada. Purge', 'Deleted. Purge')}: {d['scheduled_purge_date']}.")
        except Exception as exc:
            st.error(f"{t('Falha', 'Failed')}: {exc}")
    rn = c2.text_input("Recover", value="", key="kr-name")
    if c2.button("♻️ Recover", key="kr-do"):
        try:
            kk.recover_key(rn)
            kvcache_ui.invalidate_all()
            st.success(t("Recuperada.", "Recovered."))
        except Exception as exc:
            st.error(f"{t('Falha', 'Failed')}: {exc}")
    kc1, kc2 = st.columns(2)
    with kc1:
        _show_code(st, "delete_key", vault_url=url, name="<nome>")
    with kc2:
        _show_code(st, "recover_key", vault_url=url, name="<nome>")


# ---------------------------------------------------------------- Permissions


def _tab_access(st: Any) -> None:
    from ..keyvault import access

    st.subheader(t("Permissões — control plane vs data plane", "Permissions — control plane vs data plane"))
    if not _is_dev(st):
        st.markdown(
            t(
                "Ser **Owner** do recurso permite *gerenciar* o Key Vault e *atribuir roles*, "
                "mas **não** dá acesso ao conteúdo. O acesso aos segredos exige uma role de "
                "**data plane** (ex.: *Key Vault Administrator*). Esta aba demonstra a "
                "diferença concedendo e revogando essa role ao vivo.",
                "Being **Owner** of the resource lets you *manage* the Key Vault and *assign roles*, "
                "but does **not** grant access to the content. Reading secrets requires a "
                "**data-plane** role (e.g. *Key Vault Administrator*). This tab demonstrates "
                "the difference by granting and revoking that role live.",
            )
        )
    else:
        st.markdown(
            t(
                "Roles de data plane são atribuídas via `Microsoft.Authorization/"
                "roleAssignments` no escopo do vault. Operações abaixo usam `azure-mgmt-"
                "authorization`. O `AZURE_SUBSCRIPTION_ID` é detectado via `az account show`.",
                "Data-plane roles are assigned via `Microsoft.Authorization/"
                "roleAssignments` at the vault scope. Operations below use `azure-mgmt-"
                "authorization`. `AZURE_SUBSCRIPTION_ID` is detected via `az account show`.",
            )
        )

    # ---- prerequisites ----
    try:
        sub_id = kvcache_ui.cached_subscription_id()
    except ValueError as exc:
        st.error(str(exc))
        st.code(
            "az login\n# o app detecta a subscription automaticamente via `az account show`",
            language="bash",
        )
        return

    try:
        user = kvcache_ui.cached_current_user()
        vault_id = kvcache_ui.cached_vault_resource_id(kvcache_ui.vault_key())
    except Exception as exc:
        st.error(f"{t('Falha resolvendo identidade ou vault', 'Failed resolving identity or vault')}: {exc}")
        return

    vault_name = vault_id.rsplit("/", 1)[-1]

    c1, c2 = st.columns(2)
    with c1:
        st.markdown(t("**Identidade atual**", "**Current identity**"))
        st.write(user["name"] or user["upn"] or user["oid"])
        st.caption(f"oid `{user['oid']}` · tenant `{user['tid']}`")
    with c2:
        st.markdown("**Vault**")
        st.write(_vault_short(vault_id))
        st.caption(f"sub `{sub_id}`")

    st.divider()

    # ---- antes vs depois ----
    st.markdown(t("##### Posso acessar o data plane agora?", "##### Can I access the data plane right now?"))
    cols = st.columns([1, 1, 2])
    if cols[0].button(
        t("🩺 Testar acesso", "🩺 Test access"),
        key="acc-test",
        help=t("Tenta listar segredos.", "Tries to list secrets."),
    ):
        from ..keyvault.client import reset_clients

        reset_clients()
        kvcache_ui.invalidate_all()
        st.session_state["acc_health"] = keyvault_health()
    health = st.session_state.get("acc_health")
    if health is True:
        cols[1].success(t("✅ Sim — data plane ok", "✅ Yes — data plane ok"))
    elif health is False:
        cols[1].error("❌ Forbidden")
    else:
        cols[1].info(t("— sem teste —", "— not tested —"))

    st.divider()

    # ---- current assignments ----
    st.markdown(
        t(
            "##### Atribuições deste usuário neste Key Vault",
            "##### Assignments for this user on this Key Vault",
        )
    )

    @st.fragment
    def _assignments_block() -> None:
        only_vault = st.toggle(
            t("Mostrar só atribuições no escopo do vault", "Show only assignments at vault scope"),
            value=True,
            key="acc-only-vault",
            help=t(
                "Desligue para ver também o que vem herdado da subscription / resource group.",
                "Turn off to also see roles inherited from subscription / resource group.",
            ),
        )
        try:
            assignments = kvcache_ui.cached_role_assignments(
                kvcache_ui.vault_key(), vault_id, user["oid"], only_this_scope=only_vault
            )
        except Exception as exc:
            st.error(f"{t('Falha listando role assignments', 'Failed listing role assignments')}: {exc}")
            assignments = []

        if assignments:
            st.dataframe(
                [
                    {
                        "role": a["role_name"],
                        "scope": a["scope_kind"],
                        "assignment_id": a["name"],
                    }
                    for a in assignments
                ],
                width="stretch",
                hide_index=True,
            )
        else:
            st.info(
                t(
                    "Nenhuma role neste escopo. Se mesmo assim você consegue ler segredos, é "
                    "porque herdou permissão de um escopo superior — desmarque o toggle acima.",
                    "No role at this scope. If you can still read secrets it's because you "
                    "inherited permission from a higher scope — uncheck the toggle above.",
                )
            )

    _assignments_block()

    _show_code(
        st,
        "list_role_assignments",
        subscription_id=sub_id,
        vault_resource_id=vault_id,
    )

    st.divider()

    # ---- assign / remove ----
    st.markdown(t("##### Conceder ou revogar", "##### Grant or revoke"))
    role = st.selectbox(
        "Role",
        options=list(access.ROLE_DEFINITIONS),
        index=list(access.ROLE_DEFINITIONS).index("Key Vault Administrator"),
        key="acc-role",
    )
    st.caption(
        t(
            "**Administrator** cobre secrets + certificates + keys (recomendado para a demo). "
            "**Officer** = read/write/delete por categoria. **User** = somente uso.",
            "**Administrator** covers secrets + certificates + keys (recommended for the demo). "
            "**Officer** = read/write/delete per category. **User** = use only.",
        )
    )

    c1, c2 = st.columns(2)
    if c1.button(t("✅ Conceder ao meu usuário", "✅ Grant to my user"), key="acc-grant"):
        try:
            res = access.assign_role(vault_id, user["oid"], role)
            kvcache_ui.invalidate_all()
            if res.get("created"):
                st.success(f"{t('Atribuído', 'Assigned')} **{res['role_name']}**.")
            else:
                st.info(
                    f"**{res['role_name']}** "
                    f"{t('já estava atribuído neste escopo', 'was already assigned at this scope')}."
                )
            with st.spinner(t("Aguardando propagação RBAC (até 90s)…", "Waiting for RBAC propagation (up to 90s)…")):
                ok = access.wait_for_data_plane(timeout_s=90)
            st.session_state["acc_health"] = ok
            if ok:
                st.success(
                    t(
                        "🎉 Data plane respondeu — abra a aba **🔑 Secrets**.",
                        "🎉 Data plane responded — open the **🔑 Secrets** tab.",
                    )
                )
            else:
                st.warning(
                    t(
                        "Ainda **Forbidden** após 90s. Espere mais um pouco e clique **🩺 Testar acesso** acima.",
                        "Still **Forbidden** after 90s. Wait a bit longer and click **🩺 Test access** above.",
                    )
                )
        except Exception as exc:
            st.error(f"{t('Falha', 'Failed')}: {exc}")
    if c2.button(t("🚫 Revogar do meu usuário", "🚫 Revoke from my user"), key="acc-revoke", type="secondary"):
        try:
            ok = access.remove_role(vault_id, user["oid"], role)
            kvcache_ui.invalidate_all()
            (st.success if ok else st.info)(
                f"{t('Revogado', 'Revoked')} **{role}**."
                if ok
                else f"{t('Você não tinha', 'You did not have')} **{role}** {t('neste escopo', 'at this scope')}."
            )
            from ..keyvault.client import reset_clients

            reset_clients()
            st.session_state["acc_health"] = None
        except Exception as exc:
            st.error(f"{t('Falha', 'Failed')}: {exc}")

    role_guid = access.ROLE_DEFINITIONS[role]
    with st.expander(t("💻 Como fazer no código", "💻 How to do it in code"), expanded=_is_dev(st)):
        py_tab, cli_tab = st.tabs(["Python SDK", "Azure CLI"])
        with py_tab:
            st.markdown(f"**{t('Conceder', 'Grant')}** — `assign_role`")
            st.code(
                snippets.render(
                    "assign_role",
                    subscription_id=sub_id,
                    vault_resource_id=vault_id,
                    principal_id=user["oid"],
                    role_name=role,
                    role_guid=role_guid,
                ),
                language="python",
            )
            st.markdown(f"**{t('Revogar', 'Revoke')}** — `remove_role`")
            st.code(
                snippets.render(
                    "remove_role",
                    subscription_id=sub_id,
                    vault_resource_id=vault_id,
                    assignment_id="<assignment-guid>",
                ),
                language="python",
            )
        with cli_tab:
            st.markdown(f"**{t('Conceder', 'Grant')}** — `az role assignment create`")
            st.code(
                snippets.render("az_assign_role", vault_name=vault_name, role_name=role),
                language="bash",
            )
            st.markdown(f"**{t('Revogar', 'Revoke')}** — `az role assignment delete`")
            st.code(
                snippets.render("az_remove_role", vault_name=vault_name, role_name=role),
                language="bash",
            )

    st.warning(
        t(
            "**Mensagem da demo:** *Owner* do recurso ≠ acesso aos dados. Mesmo o dono do "
            "Key Vault precisa de uma role de data plane para ler/escrever segredos.",
            "**Demo takeaway:** *Owner* of the resource ≠ access to the data. Even the Key Vault "
            "owner needs a data-plane role to read/write secrets.",
        )
    )


def _vault_short(resource_id: str) -> str:
    """Render `rg/vaultName` from a full resource id."""
    parts = resource_id.split("/")
    try:
        rg = parts[parts.index("resourceGroups") + 1]
        name = parts[-1]
        return f"{rg} / {name}"
    except (ValueError, IndexError):
        return resource_id


# ---------------------------------------------------------------- entrypoints


def _tab_practices(st: Any) -> None:
    """Anti-pattern vs best-pattern reference for code review."""
    st.subheader(t("Boas práticas de código com Key Vault", "Code best practices with Key Vault"))
    if not _is_dev(st):
        st.markdown(
            t(
                "Esta aba é um **checklist de code review**: do lado esquerdo o que "
                "**quebra em produção**, do lado direito o padrão correto. Útil pra "
                "alinhar com o time antes do primeiro deploy.",
                "This tab is a **code-review checklist**: on the left what "
                "**breaks in production**, on the right the correct pattern. Useful to "
                "align the team before the first deploy.",
            )
        )
    else:
        st.markdown(
            t(
                "Cada item: **❌ anti-pattern** vs **✅ pattern** + 1 linha de "
                "*por quê*. Snippets prontos para colar em PRs como referência.",
                "Each item: **❌ anti-pattern** vs **✅ pattern** + a one-line "
                "*why*. Snippets ready to paste in PRs as reference.",
            )
        )

    try:
        url = get_vault_url()
    except ValueError:
        url = "https://<vault>.vault.azure.net/"

    items = [
        {
            "title": t("1️⃣ Identidade — sem credencial em código", "1️⃣ Identity — no credentials in code"),
            "why": t(
                "`ClientSecretCredential` precisa que você gerencie *outro* segredo pra ler segredos. `DefaultAzureCredential` funciona no laptop (`az login`), no CI (OIDC) e em produção (Managed Identity) com o **mesmo código**.",
                "`ClientSecretCredential` requires you to manage *another* secret to read secrets. `DefaultAzureCredential` works on the laptop (`az login`), in CI (OIDC) and in production (Managed Identity) with the **same code**.",
            ),
            "bad_op": "client_secret_anti",
            "good_op": "default_credential_good",
            "bad_params": {},
            "good_params": {},
        },
        {
            "title": t("2️⃣ Nunca embedar segredo no código", "2️⃣ Never embed secrets in code"),
            "why": t(
                "Hardcoded vaza por git, logs, imagens de container, tickets de suporte e screen share — e **não pode ser rotacionado** sem novo deploy.",
                "Hardcoded leaks via git, logs, container images, support tickets and screen sharing — and **cannot be rotated** without a new deploy.",
            ),
            "bad_op": "hardcoded_anti",
            "good_op": "cached_secret_value",
            "bad_params": {},
            "good_params": {"vault_url": url},
        },
        {
            "title": t(
                "3️⃣ Cache consciente — não chame `get_secret` no hot path",
                "3️⃣ Conscious cache — don't call `get_secret` on the hot path",
            ),
            "why": t(
                "Cada `get_secret()` é um round-trip TLS + autorização. Em carga vira **latência + throttling + custo**. Leia 1×, guarde em memória com TTL, invalide na rotação.",
                "Each `get_secret()` is a TLS + authorization round-trip. Under load it becomes **latency + throttling + cost**. Read 1×, cache in memory with TTL, invalidate on rotation.",
            ),
            "bad_op": "version_pinning",
            "good_op": "cached_secret_value",
            "bad_params": {},
            "good_params": {"vault_url": url},
        },
        {
            "title": t("4️⃣ Retry — confie no SDK, não desligue", "4️⃣ Retry — trust the SDK, don't disable"),
            "why": t(
                "Falha transitória em Key Vault é **comportamento normal** (documentado pela Azure). O SDK já faz retry exponencial — se você precisar mexer, ajuste, **não desabilite**.",
                "Transient failure in Key Vault is **normal behavior** (documented by Azure). The SDK already does exponential retry — if you need to tweak it, adjust, **don't disable**.",
            ),
            "bad_op": None,
            "good_op": "retry_defaults",
            "bad_params": {},
            "good_params": {"vault_url": url},
        },
        {
            "title": t("5️⃣ Fail fast no startup", "5️⃣ Fail fast at startup"),
            "why": t(
                'App que sobe "meio funcionando" porque um segredo não carregou apodrece silenciosamente. Valide tudo na inicialização e **falhe alto** se faltar — diagnóstico em 10s, não em 3 dias.',
                'An app that boots "half working" because a secret didn\'t load rots silently. Validate everything at startup and **fail loud** if missing — diagnosis in 10s, not 3 days.',
            ),
            "bad_op": None,
            "good_op": "fail_fast_startup",
            "bad_params": {},
            "good_params": {},
        },
        {
            "title": t("6️⃣ Nunca logar segredo (defesa em profundidade)", "6️⃣ Never log secrets (defense in depth)"),
            "why": t(
                "Mesmo com revisão cuidadosa, alguém vai dar `logger.info(token)` uma vez. Um filtro de logging que **mascara antes de chegar nos handlers** transforma o vazamento em `***REDACTED***`.",
                "Even with careful review, someone will `logger.info(token)` once. A logging filter that **redacts before handlers see it** turns the leak into `***REDACTED***`.",
            ),
            "bad_op": None,
            "good_op": "log_redaction",
            "bad_params": {},
            "good_params": {},
        },
        {
            "title": t("7️⃣ Não pinar versão do segredo", "7️⃣ Don't pin secret versions"),
            "why": t(
                "Pinar versão **mata a rotação**: o app continua usando o valor velho enquanto operações acreditam que rotacionaram. Leia *latest* + invalide cache no evento de rotação.",
                "Pinning a version **kills rotation**: the app keeps using the old value while ops believe they rotated. Read *latest* + invalidate cache on the rotation event.",
            ),
            "bad_op": "version_pinning",
            "good_op": "cached_secret_value",
            "bad_params": {},
            "good_params": {"vault_url": url},
        },
        {
            "title": t("8️⃣ Readiness probe que olha pro Key Vault", "8️⃣ Readiness probe that watches Key Vault"),
            "why": t(
                "Se o vault está inacessível (RBAC, rede, throttling), o pod deve ficar **fora do load balancer** em vez de servir 5xx. Liveness ≠ readiness — não confunda.",
                "If the vault is unreachable (RBAC, network, throttling), the pod should leave the **load balancer** instead of serving 5xx. Liveness ≠ readiness — don't confuse them.",
            ),
            "bad_op": None,
            "good_op": "readiness_probe",
            "bad_params": {},
            "good_params": {},
        },
        {
            "title": t(
                "9️⃣ Rotação event-driven (Event Grid) — zero polling",
                "9️⃣ Event-driven rotation (Event Grid) — zero polling",
            ),
            "why": t(
                "Cron que varre vault diariamente é desperdício e tem janela cega. Key Vault emite **`SecretNearExpiry`** 30 dias antes do `expires_on` e **`SecretNewVersionCreated`** quando a rotação acontece. Subscribe → Function reage → apps invalidam cache. **Pull → Push.**",
                "A daily cron sweeping the vault is wasteful and has a blind window. Key Vault emits **`SecretNearExpiry`** 30 days before `expires_on` and **`SecretNewVersionCreated`** when rotation happens. Subscribe → Function reacts → apps invalidate cache. **Pull → Push.**",
            ),
            "bad_op": None,
            "good_op": "event_grid_rotation",
            "bad_params": {},
            "good_params": {},
        },
    ]

    for it in items:
        with st.expander(it["title"], expanded=False):
            if it["bad_op"]:
                bad_col, good_col = st.columns(2)
                bad_col.markdown(t("**❌ Anti-pattern**", "**❌ Anti-pattern**"))
                bad_col.code(snippets.render(it["bad_op"], **it["bad_params"]), language="python")
                good_col.markdown(t("**✅ Pattern**", "**✅ Pattern**"))
                good_col.code(snippets.render(it["good_op"], **it["good_params"]), language="python")
            else:
                st.markdown(t("**✅ Pattern**", "**✅ Pattern**"))
                st.code(snippets.render(it["good_op"], **it["good_params"]), language="python")
            st.caption(it["why"])

    st.divider()
    st.success(
        t(
            "**Regra de ouro:** o código nunca sabe *como* o segredo é protegido, "
            "*onde* o vault está, ou *quando* ele responde. Só sabe que **pode falhar** "
            "— e tem que falhar bem.",
            "**Golden rule:** the code never knows *how* the secret is protected, "
            "*where* the vault is, or *when* it responds. It only knows it **can fail** "
            "— and must fail well.",
        )
    )


def render_demo(st: Any) -> None:
    """Render the full Key Vault demo page."""
    _render_sidebar(st)
    _render_header(st)

    overview, access_t, secrets_t, rotation_t, certs_t, keys_t, practices_t = st.tabs(
        [
            t("Visão geral", "Overview"),
            t("🛡️ Permissões", "🛡️ Permissions"),
            t("🔑 Secrets", "🔑 Secrets"),
            t("🔄 Rotação", "🔄 Rotation"),
            t("📜 Certificates", "📜 Certificates"),
            t("🔐 Keys & Crypto", "🔐 Keys & Crypto"),
            t("🧪 Boas práticas", "🧪 Best practices"),
        ]
    )

    def _safe(container: Any, fn: Any) -> None:
        with container:
            try:
                fn(st)
            except Exception as exc:  # noqa: BLE001 — UI surface
                st.error(f"{t('Esta aba falhou', 'This tab failed')}: {exc}")
                st.caption(
                    t(
                        "Provável causa: faltam permissões de data plane. Vá para a aba **🛡️ Permissões**.",
                        "Likely cause: missing data-plane permissions. Open the **🛡️ Permissions** tab.",
                    )
                )

    _safe(overview, _tab_overview)
    _safe(access_t, _tab_access)
    _safe(secrets_t, _tab_secrets)
    _safe(rotation_t, _tab_rotation)
    _safe(certs_t, _tab_certificates)
    _safe(keys_t, _tab_keys)
    _safe(practices_t, _tab_practices)


def render_keyvault_panel(st: Any) -> None:
    """Backwards-compatible minimal panel — reuses the secrets tab list."""
    st.subheader("Azure Key Vault")
    try:
        st.caption(get_vault_url())
    except ValueError as exc:
        st.warning(str(exc))
        return
    if not keyvault_health():
        st.error(t("Vault inacessível.", "Vault unreachable."))
        return
    items = sec.list_secrets()
    st.success(f"{t('Conectado', 'Connected')}. {len(items)} {t('segredo(s)', 'secret(s)')}.")
    if items:
        st.dataframe(items, width="stretch", hide_index=True)
