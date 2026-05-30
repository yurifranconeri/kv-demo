"""Unit tests for keyvault package (client, secrets)."""

import os
from unittest.mock import MagicMock, patch

import pytest

import kv_demo.keyvault.client as client_mod
import kv_demo.keyvault.secrets as secrets_mod

# ---------------------------------------------------------------------------
# client.py — get_secret_client
# ---------------------------------------------------------------------------


class TestGetSecretClient:
    def setup_method(self) -> None:
        client_mod.reset_clients()

    def test_raises_without_url(self) -> None:
        with patch.dict(os.environ, {}, clear=True), pytest.raises(ValueError, match="AZURE_KEYVAULT_URL"):
            client_mod.get_secret_client()

    def test_returns_client_with_url(self) -> None:
        with (
            patch.dict(os.environ, {"AZURE_KEYVAULT_URL": "https://v.vault.azure.net/"}),
            patch.object(client_mod, "SecretClient") as mock_cls,
            patch.object(client_mod, "get_credential") as mock_cred,
        ):
            mock_cls.return_value = MagicMock()
            mock_cred.return_value = MagicMock()
            assert client_mod.get_secret_client() is not None
            mock_cls.assert_called_once()

    def test_singleton(self) -> None:
        with (
            patch.dict(os.environ, {"AZURE_KEYVAULT_URL": "https://v.vault.azure.net/"}),
            patch.object(client_mod, "SecretClient") as mock_cls,
            patch.object(client_mod, "get_credential"),
        ):
            mock_cls.return_value = MagicMock()
            c1 = client_mod.get_secret_client()
            c2 = client_mod.get_secret_client()
            assert c1 is c2
            mock_cls.assert_called_once()


class TestKeyvaultHealth:
    def setup_method(self) -> None:
        client_mod.reset_clients()

    def test_success(self) -> None:
        with patch.object(client_mod, "get_secret_client") as mock_get:
            mock_get.return_value.list_properties_of_secrets.return_value = iter([MagicMock()])
            assert client_mod.keyvault_health() is True

    def test_failure(self) -> None:
        with patch.object(client_mod, "get_secret_client") as mock_get:
            mock_get.side_effect = ValueError("no url")
            assert client_mod.keyvault_health() is False


# ---------------------------------------------------------------------------
# secrets.py — list_secrets
# ---------------------------------------------------------------------------


def _fake_props(name: str, enabled: bool = True, content_type: str | None = None) -> MagicMock:
    p = MagicMock()
    p.name = name
    p.id = f"https://v.vault.azure.net/secrets/{name}/abc"
    p.version = "abc"
    p.enabled = enabled
    p.content_type = content_type
    p.tags = None
    p.expires_on = None
    p.created_on = None
    p.updated_on = None
    return p


class TestListSecrets:
    def setup_method(self) -> None:
        client_mod.reset_clients()

    def test_returns_metadata(self) -> None:
        fake = [_fake_props("a"), _fake_props("b")]
        with patch.object(secrets_mod, "get_secret_client") as mock_get:
            mock_get.return_value.list_properties_of_secrets.return_value = iter(fake)
            out = secrets_mod.list_secrets()
            assert [s["name"] for s in out] == ["a", "b"]
            for s in out:
                assert "value" not in s

    def test_filters_disabled_when_enabled_only(self) -> None:
        fake = [_fake_props("a", enabled=True), _fake_props("b", enabled=False)]
        with patch.object(secrets_mod, "get_secret_client") as mock_get:
            mock_get.return_value.list_properties_of_secrets.return_value = iter(fake)
            out = secrets_mod.list_secrets(enabled_only=True)
            assert [s["name"] for s in out] == ["a"]

    def test_includes_disabled_when_enabled_only_false(self) -> None:
        fake = [_fake_props("a", enabled=True), _fake_props("b", enabled=False)]
        with patch.object(secrets_mod, "get_secret_client") as mock_get:
            mock_get.return_value.list_properties_of_secrets.return_value = iter(fake)
            out = secrets_mod.list_secrets(enabled_only=False)
            assert [s["name"] for s in out] == ["a", "b"]


# ---------------------------------------------------------------------------
# secrets.py — get_secret
# ---------------------------------------------------------------------------


class TestGetSecret:
    def setup_method(self) -> None:
        client_mod.reset_clients()

    def _mock_secret(self, name: str = "mysecret", value: str = "supersecret") -> MagicMock:
        secret = MagicMock()
        secret.value = value
        secret.properties = _fake_props(name)
        return secret

    def test_metadata_only_by_default(self) -> None:
        with patch.object(secrets_mod, "get_secret_client") as mock_get:
            mock_get.return_value.get_secret.return_value = self._mock_secret()
            result = secrets_mod.get_secret("mysecret")
            assert result["name"] == "mysecret"
            assert "value" not in result

    def test_reveal_true_includes_value(self, caplog: pytest.LogCaptureFixture) -> None:
        with (
            caplog.at_level("WARNING", logger="kv_demo.keyvault.secrets"),
            patch.object(secrets_mod, "get_secret_client") as mock_get,
        ):
            mock_get.return_value.get_secret.return_value = self._mock_secret(value="topsecret")
            result = secrets_mod.get_secret("mysecret", reveal=True)
            assert result["value"] == "topsecret"
            assert any("revealed" in rec.message for rec in caplog.records)

    def test_invalid_name_raises_value_error(self) -> None:
        with pytest.raises(ValueError, match="Invalid secret name"):
            secrets_mod.get_secret("has spaces")

    def test_empty_name_raises_value_error(self) -> None:
        with pytest.raises(ValueError, match="Invalid secret name"):
            secrets_mod.get_secret("")

    def test_not_found_raises_key_error(self) -> None:
        with patch.object(secrets_mod, "get_secret_client") as mock_get:
            mock_get.return_value.get_secret.side_effect = Exception("SecretNotFound: mysecret")
            with pytest.raises(KeyError, match="not found"):
                secrets_mod.get_secret("mysecret")


# ---------------------------------------------------------------------------
# secrets.py — set / delete / recover / rotation
# ---------------------------------------------------------------------------


class TestMutations:
    def setup_method(self) -> None:
        client_mod.reset_clients()

    def test_set_secret_validates_value(self) -> None:
        with pytest.raises(ValueError, match="non-empty"):
            secrets_mod.set_secret("name", "")

    def test_set_secret_calls_sdk(self) -> None:
        with patch.object(secrets_mod, "get_secret_client") as mock_get:
            client = mock_get.return_value
            secret = MagicMock()
            secret.properties = _fake_props("api", content_type="text/plain")
            client.set_secret.return_value = secret
            out = secrets_mod.set_secret("api", "v1", content_type="text/plain", tags={"env": "demo"})
            client.set_secret.assert_called_once_with(
                "api",
                "v1",
                content_type="text/plain",
                tags={"env": "demo"},
                expires_on=None,
                not_before=None,
            )
            assert "value" not in out
            assert out["name"] == "api"

    def test_delete_returns_recovery_info(self) -> None:
        with patch.object(secrets_mod, "get_secret_client") as mock_get:
            poller = MagicMock()
            deleted = MagicMock()
            deleted.name = "api"
            deleted.deleted_date = None
            deleted.scheduled_purge_date = None
            deleted.recovery_id = "https://v/deletedsecrets/api"
            poller.result.return_value = deleted
            mock_get.return_value.begin_delete_secret.return_value = poller
            out = secrets_mod.delete_secret("api")
            assert out["recovery_id"].endswith("/api")

    def test_recover(self) -> None:
        with patch.object(secrets_mod, "get_secret_client") as mock_get:
            poller = MagicMock()
            poller.result.return_value = _fake_props("api")
            mock_get.return_value.begin_recover_deleted_secret.return_value = poller
            assert secrets_mod.recover_secret("api")["name"] == "api"

    def test_rotate_dual_flips_tags(self) -> None:
        # rotate_dual now uses merge_tags (read-modify-write) to preserve
        # governance tags. Patch the high-level helpers, not the SDK directly.
        with (
            patch.object(secrets_mod, "set_secret") as mock_set,
            patch.object(secrets_mod, "merge_tags") as mock_merge,
        ):
            mock_set.return_value = {"name": "b", "version": "v1"}
            mock_merge.return_value = {"name": "x"}
            res = secrets_mod.rotate_dual("a", "b", "newvalue")
            assert res == {"active": "b", "previous": "a", "decommissioned": False}
            mock_set.assert_called_once()
            assert mock_merge.call_count == 2

    def test_get_active_credential(self) -> None:
        active = _fake_props("b")
        active.tags = {"role": "active"}
        with patch.object(secrets_mod, "get_secret_client") as mock_get:
            client = mock_get.return_value

            def fake_get(name, version=None):
                s = MagicMock()
                s.properties = active if name == "b" else _fake_props("a")
                s.value = "x"
                return s

            client.get_secret.side_effect = fake_get
            assert secrets_mod.get_active_credential("a", "b") == "b"


# ---------------------------------------------------------------------------
# snippets — drift detection
# ---------------------------------------------------------------------------


def test_snippets_render_with_required_params() -> None:
    from kv_demo.ui import snippets

    samples = {
        "list_secrets": {"vault_url": "https://v"},
        "get_secret": {"vault_url": "https://v", "name": "n"},
        "set_secret": {"vault_url": "https://v", "name": "n", "value": "v", "content_type": "text/plain", "tags": {}},
        "set_version_enabled": {"vault_url": "https://v", "name": "n"},
        "rotate_dual": {"vault_url": "https://v", "name_a": "a", "name_b": "b", "new_value": "x"},
        "envelope_encrypt": {"vault_url": "https://v", "key_name": "k", "plaintext": "x"},
    }
    for op, params in samples.items():
        out = snippets.render(op, **params)
        # All placeholders consumed (no `{name}`-style left over).
        import re as _re

        assert not _re.search(r"\{[a-z_]+\}", out), f"unfilled placeholder in {op}"
        assert "import" in out


def test_keys_envelope_roundtrip() -> None:
    """Envelope encrypt/decrypt happens locally; only wrap/unwrap hits the SDK."""
    from kv_demo.keyvault import keys as kk_mod

    fake_key = {"kid": "https://v/keys/k/abc"}
    crypto = MagicMock()
    crypto.wrap_key.return_value = MagicMock(encrypted_key=b"WRAPPED")

    def unwrap(_alg, _wrapped):
        # Return the same DEK we generated — pull from closure of state
        return MagicMock(key=state["dek"])

    state: dict = {}

    def capture_wrap(_alg, dek):
        state["dek"] = dek
        return MagicMock(encrypted_key=b"WRAPPED")

    crypto.wrap_key.side_effect = capture_wrap
    crypto.unwrap_key.side_effect = unwrap

    with (
        patch.object(kk_mod, "get_key", return_value=fake_key),
        patch.object(kk_mod, "get_crypto_client", return_value=crypto),
    ):
        env = kk_mod.envelope_encrypt("k", b"hello world")
        plaintext = kk_mod.envelope_decrypt(env["kid"], env["iv"], env["ciphertext"], env["wrapped_dek"])
        assert plaintext == b"hello world"
