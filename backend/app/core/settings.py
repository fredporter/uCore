"""uCore settings — unified configuration for Snackbar and the API."""
from __future__ import annotations

import os
import socket
import json
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any


def _udos_code_root() -> Path:
    return Path(
        os.environ.get(
            "UDOS_ROOT",
            os.environ.get(
                "ROOT",
                os.environ.get("UDOS_CODE", os.path.expanduser("~/Code")),
            ),
        ),
    ).expanduser()


def _udos_home(code_root: Path) -> Path:
    """Resolve the detachable runtime home."""
    explicit = os.environ.get("UDOS_HOME")
    if explicit:
        return Path(explicit).expanduser()

    return code_root / ".udos"


_UDOS_ROOT = _udos_code_root()
_UDOS_HOME = _udos_home(_UDOS_ROOT)
_SECRETS_HOME = _UDOS_HOME / "secrets"


_DEFAULT_VAULT_ROOTS = {
    "user": Path.home() / "Documents" / "Vault",
    "shared": Path.home() / "Documents" / "Shared",
    "public": Path.home() / "Public",
}


def _persisted_vault_paths() -> dict[str, str]:
    """Read the optional operator-owned vault-root override file.

    Environment variables always win. Invalid or unavailable persisted data is
    intentionally ignored so a broken preference file cannot stop uCore from
    starting with its documented topology.
    """
    path = _UDOS_HOME / "data" / "vault_paths.json"
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return {}
    if not isinstance(data, dict):
        return {}
    return {
        key: value.strip()
        for key, value in data.items()
        if key in _DEFAULT_VAULT_ROOTS and isinstance(value, str) and value.strip()
    }


def _vault_path(key: str, *environment_names: str) -> Path:
    """Resolve one vault root: environment, persisted setting, then default."""
    for name in environment_names:
        value = os.environ.get(name, "").strip()
        if value:
            return Path(value).expanduser()
    value = _persisted_vault_paths().get(key)
    return Path(value).expanduser() if value else _DEFAULT_VAULT_ROOTS[key]


def _distribution_version() -> str:
    """Resolve the one uCore version from pyproject.toml or the installed distribution.

    A source checkout declares the version once in ``backend/pyproject.toml`` and
    uses it directly, so a stale editable-install record cannot masquerade as the
    runtime version. An installed wheel has no pyproject beside the package and
    falls back to its distribution metadata.
    """
    pyproject = Path(__file__).resolve().parents[2] / "pyproject.toml"
    try:
        import tomllib

        with pyproject.open("rb") as handle:
            return str(tomllib.load(handle)["project"]["version"])
    except (OSError, KeyError, ValueError):
        pass

    try:
        from importlib.metadata import PackageNotFoundError, version
    except ImportError:  # pragma: no cover - Python without importlib.metadata
        return "0.0.0"

    for name in ("ucore", "uCore"):
        try:
            return version(name)
        except PackageNotFoundError:
            continue

    return "0.0.0"


@dataclass
class Settings:
    """Central uCore configuration."""

    # ── General ──────────────────────────────────────────────
    debug: bool = os.environ.get(
        "UCORE_DEBUG",
        "0",
    ).lower() in ("1", "true", "yes")
    app_name: str = "uCore"
    version: str = _distribution_version()

    # ── Server ───────────────────────────────────────────────
    # Loopback by default: this console has no authentication of its own, and a
    # laptop that joins public Wi-Fi should not be serving it to the coffee shop.
    # UCORE_HOST=0.0.0.0 is refused at startup unless UCORE_ALLOW_REMOTE=1.
    host: str = os.environ.get("UCORE_HOST", "127.0.0.1")
    port: int = int(os.environ.get("UCORE_PORT", "8484"))
    auto_start: bool = os.environ.get(
        "UCORE_AUTO_START",
        "0",
    ).lower() in ("1", "true", "yes")

    # ── Paths ────────────────────────────────────────────────
    udos_home: Path = _UDOS_HOME
    data_dir: Path = Path(
        os.environ.get("UCORE_DATA_DIR", str(_UDOS_HOME / "data")),
    )
    config_dir: Path = Path(
        os.environ.get(
            "UCORE_CONFIG_DIR",
            str(_UDOS_HOME / "config"),
        ),
    )
    logs_dir: Path = Path(
        os.environ.get("UCORE_LOGS_DIR", str(_UDOS_HOME / "logs")),
    )
    memory_dir: Path = Path(
        os.environ.get(
            "UCORE_MEMORY_DIR",
            str(_UDOS_HOME / "memory"),
        ),
    )
    secrets_dir: Path = Path(
        os.environ.get("UCORE_SECRETS_DIR", str(_SECRETS_HOME)),
    )
    vault_root: Path = field(
        default_factory=lambda: _vault_path("user", "UDOS_VAULT_ROOT", "UDOS_USER_VAULT_ROOT"),
    )
    shared_vault_root: Path = field(
        default_factory=lambda: _vault_path("shared", "UDOS_SHARED_ROOT"),
    )
    public_vault_root: Path = field(
        default_factory=lambda: _vault_path("public", "UDOS_PUBLIC_ROOT"),
    )

    # ── Snackbar ─────────────────────────────────────────────
    snack_timeout: int = int(os.environ.get("UCORE_SNACK_TIMEOUT", "300"))
    snack_history_size: int = int(os.environ.get("UCORE_SNACK_HISTORY", "100"))

    # ── Surfaces ─────────────────────────────────────────────
    surface_registry_path: str = os.environ.get(
        "UCORE_SURFACE_REGISTRY",
        str(_UDOS_HOME / "surfaces.json"),
    )

    # ── Storage admission / preservation ─────────────────────
    # Operator-configurable headroom and staging limits per Vault and host.
    # Zero means "not configured" for quota; the free-space reserve is always
    # applied and must cover metadata and recovery copies as well as payloads.
    storage_reserve_bytes: int = int(
        os.environ.get("UCORE_STORAGE_RESERVE_BYTES", str(2 * 1024 ** 3)),
    )
    storage_max_staging_bytes: int = int(
        os.environ.get("UCORE_STORAGE_MAX_STAGING_BYTES", str(4 * 1024 ** 3)),
    )
    storage_max_concurrent_writes: int = int(
        os.environ.get("UCORE_STORAGE_MAX_CONCURRENT_WRITES", "2"),
    )
    storage_metric_ttl_seconds: float = float(
        os.environ.get("UCORE_STORAGE_METRIC_TTL_SECONDS", "30"),
    )
    storage_reservation_ttl_seconds: float = float(
        os.environ.get("UCORE_STORAGE_RESERVATION_TTL_SECONDS", "900"),
    )
    vault_quota_bytes: int = int(
        os.environ.get("UCORE_VAULT_QUOTA_BYTES", "0"),
    )
    history_compression_min_saving_bytes: int = int(
        os.environ.get("UCORE_HISTORY_MIN_COMPRESSION_SAVING", "64"),
    )
    preservation_max_recovery_age_seconds: int = int(
        os.environ.get("UCORE_PRESERVATION_MAX_RECOVERY_AGE", str(24 * 60 * 60)),
    )

    # ── Security ─────────────────────────────────────────────
    require_auth: bool = os.environ.get(
        "UCORE_REQUIRE_AUTH",
        "0",
    ).lower() in ("1", "true")
    api_key: str | None = os.environ.get("UCORE_API_KEY", None)

    # ── Services ─────────────────────────────────────────────
    enable_cors: bool = os.environ.get(
        "UCORE_ENABLE_CORS",
        "1",
    ).lower() in ("1", "true", "yes")

    # ── Identity / User ──────────────────────────────────────
    user_name: str = os.environ.get("UCORE_USER_NAME", os.environ.get("USER", "fredbook"))
    user_email: str = os.environ.get("UCORE_USER_EMAIL", "fred@okagent.digital")
    install_name: str = os.environ.get("UDOS_INSTALL_NAME", socket.gethostname())

    # ── Spine (Code base path — all repos under ~/Code/) ─────
    udos_root: Path = _UDOS_ROOT

    # ── Ollama / AI ──────────────────────────────────────────
    ollama_base_url: str = os.environ.get(
        "UCORE_OLLAMA_URL", "http://localhost:11434",
    )
    ollama_default_model: str = os.environ.get(
        "UCORE_OLLAMA_MODEL", "qwen2.5-coder:3b",
    )
    # Developer construction needs native tool calling; the smaller user-chat
    # default may emit tool-shaped text without executing a tool.
    developer_model: str = os.environ.get("UCORE_DEVELOPER_MODEL", "qwen2.5-coder:7b-instruct-q4_K_M")
    ollama_fallback_model: str = os.environ.get(
        "UCORE_OLLAMA_FALLBACK_MODEL", "qwen2.5-coder:7b-instruct-q4_K_M",
    )
    ollama_timeout: int = int(os.environ.get("UCORE_OLLAMA_TIMEOUT", "60"))

    # ── Tray / Shortcuts ──────────────────────────────────────
    clipboard_shortcut: str = os.environ.get(
        "UCORE_CLIPBOARD_SHORTCUT", "ctrl+cmd+v",
    )

    @property
    def secrets_file(self) -> Path:
        return self.secrets_dir / "secrets.enc"

    @property
    def secret_key_file(self) -> Path:
        return self.secrets_dir / ".store_key"

    def vault_paths(self) -> dict[str, Path]:
        """Canonical roots for user, shared, and public content lanes."""
        return {
            "user": self.vault_root.expanduser(),
            "shared": self.shared_vault_root.expanduser(),
            "public": self.public_vault_root.expanduser(),
        }

    def runtime_context(self, user_profile_uid: str | None = None) -> dict[str, Any]:
        """Return the identity-and-storage contract shared by Skills and Snacks.

        Identity remains owned by ``app.services.identity``. Settings only resolves
        the active profile and installation identifiers alongside the configured
        roots so every capability reports the same execution context.
        """
        from app.services.identity import get_full_identity
        from app.services.installation import uid as installation_uid

        identity = get_full_identity()
        profile_uid = str(
            user_profile_uid
            or identity.get("active_profile_id")
            or "default"
        )
        return {
            "installation_uid": installation_uid(),
            "user_profile_uid": profile_uid,
            "vault_paths": {name: str(path) for name, path in self.vault_paths().items()},
        }


# Singleton
settings = Settings()
