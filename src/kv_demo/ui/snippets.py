"""Code snippets shown in the Streamlit UI for developers.

Single source of truth: the snippet displayed must match what the demo
actually executes against Azure Key Vault. When you change the call in
secrets.py / certificates.py / keys.py, update the matching snippet here.

Usage:
    from kv_demo.ui.snippets import render
    code = render("set_secret", vault_url=URL, name="db-password", value="...")
    st.code(code, language="python")
"""

from textwrap import dedent

# Each snippet is a self-contained, copy-paste-runnable example.
# Imports are repeated on purpose so devs can copy a single block.

_SNIPPETS: dict[str, str] = {
    # ------------------------------------------------------------------ Secrets
    "list_secrets": dedent("""
        from azure.identity import DefaultAzureCredential
        from azure.keyvault.secrets import SecretClient

        client = SecretClient("{vault_url}", DefaultAzureCredential())

        # Metadata only — values are never returned by list_*.
        for prop in client.list_properties_of_secrets():
            print(prop.name, prop.enabled, prop.tags)
    """).strip(),
    "get_secret": dedent("""
        from azure.identity import DefaultAzureCredential
        from azure.keyvault.secrets import SecretClient

        client = SecretClient("{vault_url}", DefaultAzureCredential())
        secret = client.get_secret("{name}")          # latest version
        # secret = client.get_secret("{name}", version="abc123")  # pin a version
        print(secret.value)                            # handle with care
    """).strip(),
    "set_secret": dedent("""
        from datetime import UTC, datetime, timedelta
        from azure.identity import DefaultAzureCredential
        from azure.keyvault.secrets import SecretClient

        client = SecretClient("{vault_url}", DefaultAzureCredential())

        # ⚠️ Sempre use datetime tz-aware UTC. Se passar naive, alguns SDKs
        # assumem local time → bug em produção.
        # Evite 00:00 (meia-noite ambígua se o job atrasar). Janela de baixa
        # carga (02:00–04:00 UTC) é o padrão pra rotações coordenadas.
        now = datetime.now(UTC)
        cutover = (now + timedelta(days=1)).replace(
            hour=2, minute=0, second=0, microsecond=0
        )

        # Creating with the same name produces a NEW VERSION (rotation).
        client.set_secret(
            "{name}",
            "{value}",
            content_type="{content_type}",
            tags={tags},
            # not_before e expires_on em Secrets são metadados de validade.
            # O `get_secret` ainda pode devolver valor; faça enforcement na app.
            # Para bloqueio hard, desabilite a versão (`enabled=False`).
            not_before=cutover,
            # Em produção: alinhe a janela com exp do JWT / validTo do cert /
            # TTL do token (ex.: 24h após cutover).
            expires_on=cutover + timedelta(hours=24),
        )
    """).strip(),
    "list_versions": dedent("""
        from azure.identity import DefaultAzureCredential
        from azure.keyvault.secrets import SecretClient

        client = SecretClient("{vault_url}", DefaultAzureCredential())
        for v in client.list_properties_of_secret_versions("{name}"):
            print(v.version, v.enabled, v.created_on)
    """).strip(),
    "set_version_enabled": dedent("""
        from azure.identity import DefaultAzureCredential
        from azure.keyvault.secrets import SecretClient

        client = SecretClient("{vault_url}", DefaultAzureCredential())

        # Disable: revogação REVERSÍVEL — versão fica no vault mas get_secret
        # retorna Forbidden. Histórico de auditoria preservado.
        client.update_secret_properties("{name}", version="<guid>", enabled=False)

        # Pinar versão específica (ignora enabled da current):
        # ⚠️ Tradeoff: rotação não te alcança automaticamente.
        meta = client.get_secret("{name}", version="<guid>")
    """).strip(),
    "delete_secret": dedent("""
        from azure.identity import DefaultAzureCredential
        from azure.keyvault.secrets import SecretClient

        client = SecretClient("{vault_url}", DefaultAzureCredential())

        # Soft-delete: object is moved to a recovery area for `softDeleteRetentionInDays`.
        poller = client.begin_delete_secret("{name}")
        deleted = poller.result()
        print("recovery_id:", deleted.recovery_id)
    """).strip(),
    "recover_secret": dedent("""
        from azure.identity import DefaultAzureCredential
        from azure.keyvault.secrets import SecretClient

        client = SecretClient("{vault_url}", DefaultAzureCredential())
        poller = client.begin_recover_deleted_secret("{name}")
        recovered = poller.result()
        print("recovered:", recovered.name)
    """).strip(),
    "list_deleted": dedent("""
        from azure.identity import DefaultAzureCredential
        from azure.keyvault.secrets import SecretClient

        client = SecretClient("{vault_url}", DefaultAzureCredential())
        for d in client.list_deleted_secrets():
            print(d.name, "scheduled_purge_date:", d.scheduled_purge_date)
    """).strip(),
    "rotate_single": dedent("""
        # SINGLE-CREDENTIAL ROTATION
        # The app reads "latest" — set_secret creates v2 atomically.
        #
        # GOTCHA: each version is independent. set_secret() does NOT inherit
        # content_type / tags / expires_on / not_before from the previous
        # version. Read the current metadata and replay it onto v2 so the
        # rotation is a value-only swap.
        from azure.identity import DefaultAzureCredential
        from azure.keyvault.secrets import SecretClient

        client = SecretClient("{vault_url}", DefaultAzureCredential())

        # 1. Read current metadata (latest version).
        current = client.get_secret("{name}")
        props = current.properties

        # 2. Create the new version, replaying metadata.
        client.set_secret(
            "{name}",
            "{new_value}",
            content_type=props.content_type,
            tags=props.tags,
            expires_on=props.expires_on,
            not_before=props.not_before,
        )    # v2 now wins, with same tags / expiry / content_type

        # If you want a "clean" version (drop tags/expiry), call set_secret
        # without those kwargs — that's what raw `client.set_secret(name, value)`
        # does, and it silently wipes metadata. Almost never what you want.
    """).strip(),
    "rotate_dual": dedent("""
        # DUAL-CREDENTIAL ROTATION (zero-downtime cutover)
        # Two secrets share a `role` tag (active|standby). Consumers read
        # whichever carries `role=active`. Rotation just flips the tag — no
        # consumer restart, no version pinning, no race window.
        from azure.identity import DefaultAzureCredential
        from azure.keyvault.secrets import SecretClient

        client = SecretClient("{vault_url}", DefaultAzureCredential())

        # 1. Write the new value into the STANDBY slot.
        client.set_secret("{name_b}", "{new_value}", tags={{"role": "standby"}})

        # 2. Flip role tags (merge — never wipe other governance tags).
        a = client.get_secret("{name_a}").properties
        client.update_secret_properties(
            "{name_a}", tags={{**(a.tags or {{}}), "role": "standby"}}
        )
        b = client.get_secret("{name_b}").properties
        client.update_secret_properties(
            "{name_b}", tags={{**(b.tags or {{}}), "role": "active"}}
        )

        # 3. (Optional) Soft-delete the old credential once consumers rolled over.
        # client.begin_delete_secret("{name_a}").result()
    """).strip(),
    # ------------------------------------------------------------ Certificates
    "create_certificate": dedent("""
        from azure.identity import DefaultAzureCredential
        from azure.keyvault.certificates import CertificateClient, CertificatePolicy

        client = CertificateClient("{vault_url}", DefaultAzureCredential())

        # Self-signed default policy (RSA 2048, 1y validity).
        poller = client.begin_create_certificate(
            "{name}", policy=CertificatePolicy.get_default()
        )
        cert = poller.result()
        print(cert.cer)              # public cert (DER); .pfx is NOT exported here
    """).strip(),
    "list_certificates": dedent("""
        from azure.identity import DefaultAzureCredential
        from azure.keyvault.certificates import CertificateClient

        client = CertificateClient("{vault_url}", DefaultAzureCredential())
        for prop in client.list_properties_of_certificates():
            print(prop.name, prop.enabled, prop.expires_on)
    """).strip(),
    "get_certificate": dedent("""
        from azure.identity import DefaultAzureCredential
        from azure.keyvault.certificates import CertificateClient

        client = CertificateClient("{vault_url}", DefaultAzureCredential())
        cert = client.get_certificate("{name}")
        print("thumbprint:", cert.properties.x509_thumbprint.hex())
        # cert.cer is the public X.509 (DER) — safe to share.
    """).strip(),
    "rotate_certificate": dedent("""
        from azure.identity import DefaultAzureCredential
        from azure.keyvault.certificates import CertificateClient, CertificatePolicy

        client = CertificateClient("{vault_url}", DefaultAzureCredential())

        # 1) Issue a NEW VERSION with the same certificate name
        poller = client.begin_create_certificate(
            "{name}",
            policy=CertificatePolicy.get_default(),
        )
        newest = poller.result()
        print("new version:", newest.properties.version)

        # 2) Optionally disable an older version after consumer cutover
        versions = list(client.list_properties_of_certificate_versions("{name}"))
        latest = versions[0].version if versions else None
        old_enabled = [v.version for v in versions if v.enabled and v.version != latest]
        if old_enabled:
            client.update_certificate_properties("{name}", version=old_enabled[0], enabled=False)
    """).strip(),
    "delete_certificate": dedent("""
        from azure.identity import DefaultAzureCredential
        from azure.keyvault.certificates import CertificateClient

        client = CertificateClient("{vault_url}", DefaultAzureCredential())
        client.begin_delete_certificate("{name}").result()
    """).strip(),
    "recover_certificate": dedent("""
        from azure.identity import DefaultAzureCredential
        from azure.keyvault.certificates import CertificateClient

        client = CertificateClient("{vault_url}", DefaultAzureCredential())
        client.begin_recover_deleted_certificate("{name}").result()
    """).strip(),
    # -------------------------------------------------------------- Keys/Crypto
    "create_key": dedent("""
        from azure.identity import DefaultAzureCredential
        from azure.keyvault.keys import KeyClient

        client = KeyClient("{vault_url}", DefaultAzureCredential())
        key = client.create_rsa_key("{name}", size=2048)
        print(key.id)        # versioned URI; pin or use latest
    """).strip(),
    "list_keys": dedent("""
        from azure.identity import DefaultAzureCredential
        from azure.keyvault.keys import KeyClient

        client = KeyClient("{vault_url}", DefaultAzureCredential())
        for prop in client.list_properties_of_keys():
            print(prop.name, prop.enabled)
    """).strip(),
    "envelope_encrypt": dedent("""
        # ENVELOPE ENCRYPTION (a.k.a. BYOK pattern)
        # The KEK never leaves Key Vault. Bulk data is encrypted with a local
        # one-shot DEK; only the small DEK is wrapped by the KEK.
        import os
        from azure.identity import DefaultAzureCredential
        from azure.keyvault.keys import KeyClient
        from azure.keyvault.keys.crypto import CryptographyClient, KeyWrapAlgorithm
        from cryptography.hazmat.primitives.ciphers.aead import AESGCM

        cred = DefaultAzureCredential()
        kek = KeyClient("{vault_url}", cred).get_key("{key_name}")
        crypto = CryptographyClient(kek, cred)

        dek = AESGCM.generate_key(bit_length=256)
        iv = os.urandom(12)
        ciphertext = AESGCM(dek).encrypt(iv, b"{plaintext}", None)

        wrapped_dek = crypto.wrap_key(KeyWrapAlgorithm.rsa_oaep_256, dek).encrypted_key
        # Persist (ciphertext, iv, wrapped_dek) — DEK is discarded from memory.
    """).strip(),
    "envelope_decrypt": dedent("""
        from azure.identity import DefaultAzureCredential
        from azure.keyvault.keys import KeyClient
        from azure.keyvault.keys.crypto import CryptographyClient, KeyWrapAlgorithm
        from cryptography.hazmat.primitives.ciphers.aead import AESGCM

        cred = DefaultAzureCredential()
        kek = KeyClient("{vault_url}", cred).get_key("{key_name}")
        crypto = CryptographyClient(kek, cred)

        dek = crypto.unwrap_key(KeyWrapAlgorithm.rsa_oaep_256, wrapped_dek).key
        plaintext = AESGCM(dek).decrypt(iv, ciphertext, None)
    """).strip(),
    "sign_verify": dedent("""
        from azure.identity import DefaultAzureCredential
        from azure.keyvault.keys import KeyClient
        from azure.keyvault.keys.crypto import CryptographyClient, SignatureAlgorithm
        from cryptography.hazmat.primitives import hashes

        cred = DefaultAzureCredential()
        key = KeyClient("{vault_url}", cred).get_key("{key_name}")
        crypto = CryptographyClient(key, cred)

        digest = hashes.Hash(hashes.SHA256())
        digest.update(b"{message}")
        sig = crypto.sign(SignatureAlgorithm.rs256, digest.finalize()).signature

        digest = hashes.Hash(hashes.SHA256())
        digest.update(b"{message}")
        ok = crypto.verify(SignatureAlgorithm.rs256, digest.finalize(), sig).is_valid
    """).strip(),
    "delete_key": dedent("""
        from azure.identity import DefaultAzureCredential
        from azure.keyvault.keys import KeyClient

        client = KeyClient("{vault_url}", DefaultAzureCredential())
        client.begin_delete_key("{name}").result()
    """).strip(),
    "recover_key": dedent("""
        from azure.identity import DefaultAzureCredential
        from azure.keyvault.keys import KeyClient

        client = KeyClient("{vault_url}", DefaultAzureCredential())
        client.begin_recover_deleted_key("{name}").result()
    """).strip(),
    # ----------------------------------------------------- Access (control plane)
    "list_role_assignments": dedent("""
        # CONTROL PLANE — list data-plane role assignments on a vault.
        from azure.identity import DefaultAzureCredential
        from azure.mgmt.authorization import AuthorizationManagementClient

        auth = AuthorizationManagementClient(DefaultAzureCredential(), "{subscription_id}")
        scope = "{vault_resource_id}"
        for ra in auth.role_assignments.list_for_scope(scope):
            print(ra.principal_id, ra.role_definition_id.rsplit("/", 1)[-1])
    """).strip(),
    "assign_role": dedent("""
        # CONTROL PLANE — grant a data-plane role to a principal.
        # Owner gives you the right to ASSIGN, not the data access itself.
        import uuid
        from azure.identity import DefaultAzureCredential
        from azure.mgmt.authorization import AuthorizationManagementClient

        sub = "{subscription_id}"
        auth = AuthorizationManagementClient(DefaultAzureCredential(), sub)

        role_def_id = (
            f"/subscriptions/{{sub}}/providers/Microsoft.Authorization/"
            f"roleDefinitions/{role_guid}"   # {role_name}
        )
        auth.role_assignments.create(
            scope="{vault_resource_id}",
            role_assignment_name=str(uuid.uuid4()),
            parameters={{"properties": {{
                "roleDefinitionId": role_def_id,
                "principalId": "{principal_id}",
                "principalType": "User",
            }}}},
        )
    """).strip(),
    "remove_role": dedent("""
        # CONTROL PLANE — revoke a data-plane role.
        from azure.identity import DefaultAzureCredential
        from azure.mgmt.authorization import AuthorizationManagementClient

        auth = AuthorizationManagementClient(DefaultAzureCredential(), "{subscription_id}")
        auth.role_assignments.delete(
            scope="{vault_resource_id}",
            role_assignment_name="{assignment_id}",
        )
    """).strip(),
    "az_assign_role": dedent("""
        # Same operation via Azure CLI:
        USER_OID=$(az ad signed-in-user show --query id -o tsv)
        VAULT_ID=$(az keyvault show --name {vault_name} --query id -o tsv)

        az role assignment create \\
          --assignee "$USER_OID" \\
          --role "{role_name}" \\
          --scope "$VAULT_ID"
    """).strip(),
    "az_remove_role": dedent("""
        # Same operation via Azure CLI:
        USER_OID=$(az ad signed-in-user show --query id -o tsv)
        VAULT_ID=$(az keyvault show --name {vault_name} --query id -o tsv)

        az role assignment delete \\
          --assignee "$USER_OID" \\
          --role "{role_name}" \\
          --scope "$VAULT_ID"
    """).strip(),
    # ----------------------------------------------------- Best-practice patterns
    "cached_secret_value": dedent("""
        # ✅ READ ONCE, CACHE IN MEMORY, INVALIDATE ON ROTATION.
        # Never call get_secret() on the hot path — it adds latency, hits
        # throttling limits and inflates costs.
        import threading, time
        from azure.identity import DefaultAzureCredential
        from azure.keyvault.secrets import SecretClient

        _client = SecretClient("{vault_url}", DefaultAzureCredential())
        _cache: dict[str, tuple[str, float]] = {{}}
        _lock = threading.Lock()

        def cached_secret_value(name: str, ttl_s: float = 300) -> str:
            now = time.monotonic()
            with _lock:
                hit = _cache.get(name)
                if hit and hit[1] > now:
                    return hit[0]
            value = _client.get_secret(name).value          # MISS — 1 round-trip
            with _lock:
                _cache[name] = (value, now + ttl_s)
            return value

        def invalidate(name: str | None = None) -> None:
            with _lock:
                _cache.pop(name, None) if name else _cache.clear()
    """).strip(),
    "hardcoded_anti": dedent("""
        # ❌ NEVER. Hardcoded secrets leak via git, logs, container images,
        # support tickets, screen shares — and they cannot be rotated.
        DB_PASSWORD = "S3cret!"
        api_token   = "sk-live-abc123..."
    """).strip(),
    "client_secret_anti": dedent("""
        # ❌ Avoid in app code. ClientSecretCredential needs you to manage
        # *another* secret to read your secrets — recursive trust problem.
        from azure.identity import ClientSecretCredential
        cred = ClientSecretCredential(tenant_id="...", client_id="...",
                                       client_secret="...")
    """).strip(),
    "default_credential_good": dedent("""
        # ✅ Same code works locally (az login), in CI (federated OIDC) and
        # in production (Managed Identity). Zero secrets in app code.
        from azure.identity import DefaultAzureCredential
        cred = DefaultAzureCredential()
    """).strip(),
    "fail_fast_startup": dedent("""
        # ✅ Fail loudly at startup, not lazily on the first request.
        # An app that boots "half-working" rots silently in production.
        REQUIRED = ["db-password", "stripe-api-key", "jwt-signing-key"]

        def assert_required_secrets(client) -> None:
            missing = [n for n in REQUIRED
                       if not _exists(client, n)]
            if missing:
                raise SystemExit(f"FATAL: missing secrets {{missing}} — refusing to start.")

        def _exists(client, name: str) -> bool:
            try:
                client.get_secret(name)
                return True
            except Exception:
                return False
    """).strip(),
    "log_redaction": dedent("""
        # ✅ Strip secret values from log records *before* they hit handlers.
        # Defence in depth: even an accidental `logger.info(secret)` is masked.
        import logging, re

        _PATTERNS = [
            re.compile(r"sk-[A-Za-z0-9]{{20,}}"),         # provider tokens
            re.compile(r"AKIA[0-9A-Z]{{16}}"),            # AWS-style ids
            re.compile(r"eyJ[A-Za-z0-9_\\-]+\\.[A-Za-z0-9_\\-.]+"),  # JWT
        ]

        class SecretRedactingFilter(logging.Filter):
            def filter(self, record: logging.LogRecord) -> bool:
                msg = str(record.getMessage())
                for p in _PATTERNS:
                    msg = p.sub("***REDACTED***", msg)
                record.msg, record.args = msg, ()
                return True

        logging.getLogger().addFilter(SecretRedactingFilter())
    """).strip(),
    "version_pinning": dedent("""
        # ❌ Pinning to a specific version defeats rotation — your app keeps
        # using the OLD value after operators rotated the secret.
        client.get_secret("db-password",
                          version="ab12cd34ef56...")  # frozen forever

        # ✅ Read latest. Combine with the cache pattern + invalidate-on-rotation
        # (Event Grid: "Microsoft.KeyVault.SecretNewVersionCreated").
        client.get_secret("db-password")
    """).strip(),
    "retry_defaults": dedent("""
        # ✅ The Azure SDK retries transient failures by default — DO NOT disable.
        # Tune only when you have a measured reason.
        from azure.identity import DefaultAzureCredential
        from azure.keyvault.secrets import SecretClient

        client = SecretClient(
            "{vault_url}",
            DefaultAzureCredential(),
            retry_total=5,            # default: 10
            retry_backoff_factor=0.8, # default: 0.8 (exponential)
            retry_backoff_max=30,     # cap individual sleep
        )
    """).strip(),
    "vault_properties": dedent("""
        # ✅ Read vault posture (control plane). Tells you how the vault is
        # configured — independent of secret content. Useful for compliance
        # dashboards and pre-flight checks.
        from azure.identity import DefaultAzureCredential
        from azure.mgmt.keyvault import KeyVaultManagementClient

        # vault_url example: "https://<vault-name>.vault.azure.net/"
        VAULT_NAME = "{vault_url}".split("//", 1)[1].split(".", 1)[0]
        SUBSCRIPTION_ID = "<your-subscription-id>"      # az account show --query id -o tsv
        RESOURCE_GROUP  = "<your-resource-group>"

        mgmt = KeyVaultManagementClient(DefaultAzureCredential(), SUBSCRIPTION_ID)
        v = mgmt.vaults.get(RESOURCE_GROUP, VAULT_NAME)
        p = v.properties

        print("sku                    :", p.sku.name)                        # standard | premium
        print("authorization model    :",
              "RBAC" if p.enable_rbac_authorization else "Access Policies")
        print("soft delete            :", p.enable_soft_delete,
              f"(retention {{p.soft_delete_retention_in_days}}d)")
        print("purge protection       :", bool(p.enable_purge_protection))
        print("public network access  :", p.public_network_access)           # Enabled | Disabled
        print("network defaultAction  :", p.network_acls.default_action if p.network_acls else None)
        print("private endpoints      :", len(p.private_endpoint_connections or []))

        # Compliance gate (block deploy if the vault is not production-grade):
        assert p.enable_rbac_authorization,         "vault must use Azure RBAC"
        assert p.enable_soft_delete,                "soft-delete is mandatory"
        assert p.soft_delete_retention_in_days >= 90, "retention must be >= 90 days"
        assert p.enable_purge_protection,           "purge-protection prevents data loss"
        assert p.public_network_access == "Disabled" or (p.network_acls and p.network_acls.default_action == "Deny"), \\
            "public network must be denied (firewall or private endpoint)"
    """).strip(),
    "readiness_probe": dedent("""
        # ✅ Readiness probe que cobre 3 camadas (DNS + TLS + RBAC) num único
        # round-trip. Vault inacessível → pod fora do load balancer (não morto).
        from azure.core.exceptions import HttpResponseError
        from azure.identity import DefaultAzureCredential
        from azure.keyvault.secrets import SecretClient
        from fastapi import FastAPI, HTTPException

        VAULT_URL = "{vault_url}"
        _client = SecretClient(VAULT_URL, DefaultAzureCredential())

        def keyvault_health() -> bool:
            \"\"\"True se conseguimos LISTAR (não importa se vazio).\"\"\"
            try:
                next(iter(_client.list_properties_of_secrets()), None)
                return True
            except HttpResponseError:
                return False

        app = FastAPI()

        @app.get("/health/live")        # processo vivo? — k8s mata se falhar
        def live() -> dict:
            return {{"status": "ok"}}

        @app.get("/health/ready")       # pronto pra servir? — k8s tira do LB
        def ready() -> dict:
            if not keyvault_health():
                raise HTTPException(503, "Key Vault unreachable")
            return {{"status": "ready"}}
    """).strip(),
    "event_grid_rotation": dedent("""
        # ✅ Rotação event-driven (zero polling). Key Vault emite estes 4 eventos
        # nativamente — basta criar um System Topic e subscrever:
        #
        #   Microsoft.KeyVault.SecretNewVersionCreated   → invalidar cache de apps
        #   Microsoft.KeyVault.SecretNearExpiry          → 30d antes do expires_on
        #   Microsoft.KeyVault.SecretExpired             → expirou (post-mortem)
        #   Microsoft.KeyVault.VaultAccessPolicyChanged  → audit/compliance
        #
        # Setup (Bicep/CLI — uma vez):
        #   az eventgrid system-topic create -n kv-events -g rg \\\\
        #     --source /subscriptions/<sub>/.../vaults/<vault> \\\\
        #     --topic-type Microsoft.KeyVault.vaults
        #
        #   az eventgrid system-topic event-subscription create \\\\
        #     -n rotate-on-near-expiry --system-topic-name kv-events -g rg \\\\
        #     --endpoint <function-url> \\\\
        #     --included-event-types Microsoft.KeyVault.SecretNearExpiry
        #
        # Azure Function (Python) que recebe o evento:
        import logging
        import azure.functions as func
        from azure.identity import DefaultAzureCredential
        from azure.keyvault.secrets import SecretClient

        app = func.FunctionApp()

        @app.event_grid_trigger(arg_name="event")
        def on_secret_near_expiry(event: func.EventGridEvent) -> None:
            data = event.get_json()
            vault = data["VaultName"]
            secret = data["ObjectName"]
            logging.warning("Rotating %s in %s — expires soon.", secret, vault)

            client = SecretClient(f"https://{{vault}}.vault.azure.net", DefaultAzureCredential())
            new_value = generate_new_credential()  # call upstream provider's API
            client.set_secret(secret, new_value)
            # Apps que usam SecretNewVersionCreated reagem ao próximo evento
            # → invalidam cache → leem nova versão. Zero downtime, zero polling.

        def generate_new_credential() -> str:
            ...  # provider-specific (DB user rotate, Twilio key roll, etc.)
    """).strip(),
}


def render(op: str, **params: object) -> str:
    """Return the snippet for `op` with placeholders filled.

    Missing keys raise KeyError so drift between UI and SDK call surfaces fast.
    """
    template = _SNIPPETS[op]
    if not params:
        return template
    return template.format(**params)


def available() -> list[str]:
    """List all known snippet operation keys."""
    return sorted(_SNIPPETS)
