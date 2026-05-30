# kv-demo

> **Hands-on Azure Key Vault reference app** — a single Streamlit screen that
> explains *what* Key Vault does (for a business audience) and *how* to call it
> from Python (for developers), side by side.
>
> Built as a teaching / discovery tool: every UI action shows the underlying
> Python SDK call, the required data-plane permission, and the security
> reasoning behind it.

[![Python 3.12+](https://img.shields.io/badge/python-3.12+-blue.svg)](https://www.python.org/downloads/)
[![License: MIT](https://img.shields.io/badge/License-MIT-yellow.svg)](LICENSE)
[![Code style: ruff](https://img.shields.io/badge/code%20style-ruff-261230.svg)](https://github.com/astral-sh/ruff)

---

## What it does

`kv-demo` is a fully working application that exercises the four pillars of
Azure Key Vault — **Secrets, Keys, Certificates and Access (RBAC)** — through
two interchangeable surfaces:

| Surface | Entry point | Purpose |
|---|---|---|
| **Streamlit UI** | `streamlit run src/kv_demo/main.py` | Interactive demo with a *Business / Dev* mode toggle |
| **CLI inspector** | `python -m kv_demo.keyvault` | Headless health check + secret-metadata listing |

### Built-in scenarios

- **Connectivity probe** — single call that validates DNS → TLS → token → RBAC in one shot.
- **Secret lifecycle** — list, get, set, version pinning, soft-delete, recover, purge.
- **Rotation patterns** — *single-credential* (new version) and *dual-credential* (`role=active|standby` tag flip, zero downtime).
- **Cache best practice** — TTL store with hit/miss counters; "rotate → invalidate → reread" flow.
- **Envelope encryption (BYOK)** — local AES-256-GCM with the DEK wrapped by an RSA-2048 KEK that never leaves the vault.
- **Sign / verify** — RS256 signature over SHA-256(message) using a vault key.
- **Certificates** — self-signed creation, version enable/disable, public-DER export (private key stays in the vault).
- **RBAC management** — list assignments, grant/revoke built-in roles (`Key Vault Administrator`, `Secrets Officer`, etc.), wait for data-plane propagation.
- **Vault posture** — control-plane properties: SKU, RBAC vs Access Policies, soft-delete, purge protection, public network access.

---

## Security model

> Secret **values** are returned only when the caller explicitly passes
> `reveal=True` to `get_secret(...)`, and that call emits a `WARNING` log
> entry. Values are **never** rendered in the Streamlit UI without an
> explicit per-render toggle.

| Boundary | Behavior |
|---|---|
| `kv_demo.keyvault` (domain) | Pure Azure SDK; no `streamlit` imports. Default: metadata only. |
| `kv_demo.ui` (Streamlit) | Per-action `reveal` toggle, on-screen warning when a value is shown. |
| `.env` | Listed in `.gitignore`. The repository ships only `.env.example` with placeholders. |
| Object names | Validated against `^[0-9a-zA-Z-]{1,127}$` before any SDK call. |
| Cryptography | `AESGCM` + `RSA-OAEP-256` wrap. DEK is generated locally and dropped immediately after wrapping. |
| Subprocess | Single `az` invocation with `shutil.which` and fixed args (Bandit S603 reviewed). |
| Lint | Ruff with `S` (Bandit) enabled. CI must stay at zero `S` violations. |

---

## Requirements

- Python **3.12+**
- An Azure subscription with at least one Key Vault
- For local development: [VS Code](https://code.visualstudio.com/) + [Dev Containers](https://marketplace.visualstudio.com/items?itemName=ms-vscode-remote.remote-containers) (recommended)

---

## Quick start (Dev Container — recommended)

1. Open the folder in VS Code.
2. Accept **Reopen in Container** (or `Ctrl+Shift+P` → `Dev Containers: Reopen in Container`).
3. The post-create script installs the venv at `/opt/venv`, the editable
   package, lint, tests, pre-commit hooks and verifies `az` login.
4. Copy the env template and point it at your vault:

   ```bash
   cp .env.example .env
   # edit .env and set AZURE_KEYVAULT_URL=https://<your-vault>.vault.azure.net/
   ```

5. Authenticate once (token cached for subsequent runs):

   ```bash
   az login
   ```

6. Run the app:

   ```bash
   streamlit run src/kv_demo/main.py
   ```

   Then open <http://localhost:8501>.

### Without the Dev Container

```bash
python -m venv .venv && source .venv/bin/activate
pip install -r requirements.txt -r requirements-dev.txt
pip install -e .
cp .env.example .env  # then edit
az login
streamlit run src/kv_demo/main.py
```

---

## Authentication (Azure Identity)

The app uses **`DefaultAzureCredential`**, which tries the following providers
in order (first one to return a token wins):

1. Environment variables (`AZURE_TENANT_ID` + `AZURE_CLIENT_ID` + `AZURE_CLIENT_SECRET`)
2. Workload Identity (Kubernetes)
3. Managed Identity (Azure VM, App Service, Functions, Container Apps)
4. Azure CLI (`az login`)
5. Azure Developer CLI (`azd auth login`)
6. Azure PowerShell
7. Interactive browser (fallback)

The same code works locally, in CI and in production without changes.

### CI/CD / Production via Service Principal

```bash
export AZURE_TENANT_ID="..."
export AZURE_CLIENT_ID="..."
export AZURE_CLIENT_SECRET="..."
```

---

## Configuration

All knobs live in `.env` (loaded by `main.py` before anything reads `os.environ`).

| Variable | Required | Purpose |
|---|---|---|
| `AZURE_KEYVAULT_URL` | yes¹ | Single-vault legacy / fallback URL. |
| `AZURE_KEYVAULT_URLS` | no | Multi-vault picker. Comma-separated, `label=URL` syntax supported. Example: `dev=https://kv-dev.vault.azure.net/,prod=https://kv-prod.vault.azure.net/` |
| `AZURE_SUBSCRIPTION_ID` | no² | Required only for the **🛡️ Permissões** tab (RBAC role assignment). Auto-detected via `az account show` when missing. |
| `AZURE_TENANT_ID` / `AZURE_CLIENT_ID` / `AZURE_CLIENT_SECRET` | no | Service-principal auth for CI/CD. |

¹ Either `AZURE_KEYVAULT_URL` or at least one entry in `AZURE_KEYVAULT_URLS` is required.
² Falls back to the active `az` subscription.

---

## Usage patterns

### As a Streamlit app

```bash
streamlit run src/kv_demo/main.py
```

The sidebar lets you switch language (🇧🇷/🇺🇸), pick the active vault and
inspect the signed-in identity. The page-level **Modo** toggle swaps every
section between *Negócio* (outcomes, risks) and *Dev* (SDK calls,
permissions, copy-pasteable code).

### As a CLI inspector

```bash
python -m kv_demo.keyvault
```

Prints vault URL, health status and secret metadata. **Never prints a
value.** Useful as a Kubernetes init container, a `bash`-friendly smoke test
or a cron probe.

### As a Python library

```python
from kv_demo.keyvault import list_secrets, get_secret, rotate_single
from kv_demo.keyvault.keys import envelope_encrypt, envelope_decrypt

# Metadata only — safe to log.
for s in list_secrets():
    print(s["name"], s["enabled"], s["tags"])

# Read a single value — caller takes ownership of safe handling.
db_pwd = get_secret("db-password", reveal=True)["value"]

# Rotation (replays content_type, tags, expires_on, not_before).
rotate_single("db-password", "new-strong-value")

# Envelope encryption (BYOK).
envelope = envelope_encrypt("my-kek", b"large payload")
plaintext = envelope_decrypt(
    envelope["kid"],
    envelope["iv"],
    envelope["ciphertext"],
    envelope["wrapped_dek"],
)
```

### With the TTL cache helper

```python
from kv_demo.keyvault.cache import cached_secret_value, invalidate, stats

# First call: hits Key Vault. Subsequent calls within 300s: in-memory.
value = cached_secret_value("db-password", ttl_s=300)

# After rotation:
invalidate("db-password")     # one entry
invalidate()                  # everything

print(stats())                # {"hits": ..., "misses": ..., "evictions": ..., ...}
```

---

## Required Azure permissions

Most operations need a Key Vault **data-plane** role on the vault. The
in-app *Permissões* tab can assign them for you (it needs a control-plane
role like `Owner`, `User Access Administrator` or `Role Based Access Control
Administrator` on the subscription).

| Action | Built-in role (minimum) |
|---|---|
| List/read secret metadata | `Key Vault Reader` |
| Read secret **values** | `Key Vault Secrets User` |
| Create / rotate / delete secrets | `Key Vault Secrets Officer` |
| Manage keys + cryptographic ops | `Key Vault Crypto Officer` / `Crypto User` |
| Manage certificates | `Key Vault Certificates Officer` |
| Everything above | `Key Vault Administrator` |

RBAC propagation usually takes a few seconds; the helper
`access.wait_for_data_plane(timeout_s=90)` polls until the data plane
responds.

---

## Development

### Tests

```bash
pytest                          # all tests
pytest tests/unit               # offline unit tests (mocked SDK)
pytest --cov                    # with coverage
pytest --cov --cov-report=html  # opens htmlcov/index.html
```

Tests are marked with `integration` (requires a real vault) and `smoke`
(post-deploy connectivity). The default Dev Container post-create runs
`pytest -m "not integration and not smoke"`.

### Lint & format (Ruff)

```bash
ruff check .            # lint
ruff check . --fix      # auto-fix
ruff format .           # format
```

Ruff runs on save in VS Code (configured by the Dev Container) and is
enforced by the `pre-commit` hook.

### Pre-commit hooks

```bash
pre-commit install      # one-time setup (already run by the dev container)
pre-commit run -a       # run on the whole repo
```

Current hooks: `gitleaks` (secret scanning).

### Docker (production image)

```bash
# Build
docker build -t kv-demo .

# Build with OCI labels (CI/CD)
docker build \
  --build-arg VERSION=1.0.0 \
  --build-arg BUILD_DATE=$(date -u +%Y-%m-%dT%H:%M:%SZ) \
  --build-arg VCS_REF=$(git rev-parse --short HEAD) \
  -t kv-demo .

# Run (pass Azure auth through env)
docker run --rm -p 8501:8501 \
  -e AZURE_KEYVAULT_URL \
  -e AZURE_TENANT_ID -e AZURE_CLIENT_ID -e AZURE_CLIENT_SECRET \
  kv-demo
```

The image is multi-stage (`python:3.12-slim-bookworm`), built with `uv`,
runs as non-root user `appuser`, and exposes port `8501`.

---

## Project structure

```
.
├── .devcontainer/            # VS Code Dev Container (Dockerfile, post-create.sh)
├── .streamlit/               # Streamlit server + theme config (no secrets)
├── src/kv_demo/
│   ├── main.py               # Streamlit entrypoint (vault picker, identity sidebar)
│   ├── auth/
│   │   └── credential.py     # DefaultAzureCredential singleton + JWT decode
│   ├── keyvault/             # Pure domain — no UI/HTTP imports
│   │   ├── client.py         # Per-URL client cache, active-vault state
│   │   ├── secrets.py        # CRUD, versioning, rotation (single/dual)
│   │   ├── keys.py           # Keys + envelope encryption + sign/verify
│   │   ├── certificates.py   # Certificate lifecycle
│   │   ├── access.py         # Control plane: RBAC assignments, vault posture
│   │   ├── cache.py          # TTL cache helper for secret values
│   │   └── __main__.py       # CLI inspector
│   └── ui/                   # Streamlit presentation layer (opt-in)
│       ├── demo.py           # render_demo(st) — full UI
│       ├── snippets.py       # SDK code samples shown next to each action
│       ├── _cache.py         # Streamlit-side TTL cache for read calls
│       └── i18n.py           # Inline pt/en helper
├── tests/
│   ├── conftest.py           # Shared fixtures (requires_azure marker)
│   ├── test_main.py          # Streamlit AppTest smoke test
│   └── unit/                 # Mocked unit tests (no network)
├── Dockerfile                # Production image (multi-stage, non-root)
├── pyproject.toml            # Ruff + Pytest + Coverage config
├── requirements.txt          # Production deps
├── requirements-dev.txt      # Dev deps (pytest, ruff, pre-commit)
├── .env.example              # Environment template (copy → .env, fill in)
├── .gitleaks.toml            # Secret-scan allowlist
├── .pre-commit-config.yaml   # gitleaks hook
├── DECISIONS.md              # Why each tooling choice was made
└── LICENSE                   # MIT
```

---

## FAQ

**Why does the app load even if the vault is unreachable?**
The header shows a red status banner and the *Permissões* tab can grant the
missing data-plane role. The full UI degrades gracefully — no early crash.

**Why is `rotate_dual` two secret names instead of two versions?**
Two named secrets with a `role=active|standby` tag flip lets consumers read a
*stable name* and just look at the tag — no version pinning, no race window.
The "two versions of one secret" pattern (pinned cutover) is also supported
via `set_version_enabled` and is documented in the in-app snippets.

**Where do snippets shown in the UI live?**
[src/kv_demo/ui/snippets.py](src/kv_demo/ui/snippets.py). A unit test
(`test_snippets_render_with_required_params`) renders every snippet with the
expected placeholders so drift between UI and SDK is caught at CI time.

**Is the `.env` file safe to commit?**
No. `.env` is in `.gitignore`. Use `.env.example` as the template and only
commit changes to the template.

---

## Contributing

1. Fork + branch (`git checkout -b feat/my-change`).
2. Run `ruff format . && ruff check . && pytest` — all green.
3. Rebase onto `origin/main`, push, open a PR.
4. The PR template auto-runs lint + tests; squash-merge on green.

---

## License

[MIT](LICENSE) © 2026 kv-demo contributors
