"""uCore settings — unified configuration for Snackbar and the API."""
from __future__ import annotations

import json
import os
import socket
import unicodedata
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


def vault_paths_file() -> Path:
    """Return the visible runtime configuration file for vault-root overrides."""
    return _UDOS_HOME / "data" / "vault_paths.json"


def _persisted_vault_paths() -> dict[str, str]:
    """Read valid optional vault overrides from the uDOS runtime store."""
    try:
        data = json.loads(vault_paths_file().read_text(encoding="utf-8"))
        paths = normalize_vault_paths(data)
    except (OSError, json.JSONDecodeError, ValueError):
        return {}
    return {key: str(path) for key, path in paths.items()}


def _vault_path(key: str, *environment_names: str) -> Path:
    for name in environment_names:
        value = os.environ.get(name, "").strip()
        if value:
            return Path(value).expanduser()
    saved = _persisted_vault_paths().get(key)
    return Path(saved).expanduser() if saved else _DEFAULT_VAULT_ROOTS[key]


def default_vault_paths() -> dict[str, Path]:
    """Return a copy of the documented, unconfigured vault topology."""
    return dict(_DEFAULT_VAULT_ROOTS)


def normalize_vault_paths(values: dict[str, Any]) -> dict[str, Path]:
    """Validate and normalize a complete three-root vault topology.

    Roots are deliberately allowed not to exist yet. They must still be absolute
    after ``~`` expansion, unique, and non-overlapping so a write confined to one
    lane can never silently target another lane.
    """
    if not isinstance(values, dict):
        raise ValueError("Vault paths must be an object")
    required = set(_DEFAULT_VAULT_ROOTS)
    if set(values) != required:
        raise ValueError("Vault paths must contain exactly user, shared, and public roots")

    paths: dict[str, Path] = {}
    for key in sorted(required):
        raw = values.get(key)
        if not isinstance(raw, str) or not raw.strip():
            raise ValueError(f"{key} vault root must be a non-empty string")
        path = Path(raw).expanduser()
        if not path.is_absolute():
            raise ValueError(f"{key} vault root must be an absolute path or start with ~")
        paths[key] = path.resolve(strict=False)

    items = list(paths.items())
    for index, (left_name, left) in enumerate(items):
        for right_name, right in items[index + 1:]:
            left_key = unicodedata.normalize("NFC", str(left)).casefold()
            right_key = unicodedata.normalize("NFC", str(right)).casefold()
            left_comparable = Path(left_key)
            right_comparable = Path(right_key)
            if (
                left_comparable == right_comparable
                or left_comparable.is_relative_to(right_comparable)
                or right_comparable.is_relative_to(left_comparable)
            ):
                raise ValueError(f"{left_name} and {right_name} vault roots must not overlap")
    return paths


def save_vault_paths(values: dict[str, Any]) -> dict[str, Path]:
    """Atomically persist normalized roots for the next uCore process start."""
    paths = normalize_vault_paths(values)
    target = vault_paths_file()
    target.parent.mkdir(parents=True, exist_ok=True)
    temporary = target.with_suffix(".tmp")
    temporary.write_text(
        json.dumps({key: str(path) for key, path in paths.items()}, indent=2) + "\n",
        encoding="utf-8",
    )
    temporary.replace(target)
    return paths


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
        default_factory=lambda: _vault_path(
            "user",
            "UDOS_VAULT_ROOT",
            "UDOS_USER_VAULT_ROOT",
        )
    )
    shared_vault_root: Path = field(
        default_factory=lambda: _vault_path("shared", "UDOS_SHARED_ROOT")
    )
    public_vault_root: Path = field(
        default_factory=lambda: _vault_path("public", "UDOS_PUBLIC_ROOT")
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

    # ── Embedded surfaces ────────────────────────────────────
    # Groovebox dev server target for the /groovebox iframe. Server-side
    # setting (not a frontend build env var) so installs can point it
    # elsewhere without rebuilding the frontend.
    groovebox_url: str = os.environ.get(
        "UCORE_GROOVEBOX_URL", "http://localhost:8888",
    )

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

    def __post_init__(self) -> None:
        paths = normalize_vault_paths(
            {key: str(path) for key, path in self.vault_paths().items()}
        )
        self.vault_root = paths["user"]
        self.shared_vault_root = paths["shared"]
        self.public_vault_root = paths["public"]

    def vault_paths(self) -> dict[str, Path]:
        """The canonical roots consumed by APIs, Skills, and Snacks."""
        return {
            "user": self.vault_root.expanduser(),
            "shared": self.shared_vault_root.expanduser(),
            "public": self.public_vault_root.expanduser(),
        }

    def vault_path_configuration(self) -> dict[str, Any]:
        """Expose effective, persisted, default, and environment-owned roots."""
        persisted = _persisted_vault_paths()
        environment = {
            "user": "UDOS_VAULT_ROOT" if os.environ.get("UDOS_VAULT_ROOT") else (
                "UDOS_USER_VAULT_ROOT" if os.environ.get("UDOS_USER_VAULT_ROOT") else None
            ),
            "shared": "UDOS_SHARED_ROOT" if os.environ.get("UDOS_SHARED_ROOT") else None,
            "public": "UDOS_PUBLIC_ROOT" if os.environ.get("UDOS_PUBLIC_ROOT") else None,
        }
        return {
            "effective": {key: str(path) for key, path in self.vault_paths().items()},
            "persisted": persisted,
            "defaults": {key: str(path) for key, path in default_vault_paths().items()},
            "environment_overrides": environment,
            "restart_required": True,
        }

    def runtime_context(self, user_profile_uid: str | None = None) -> dict[str, Any]:
        """Resolve existing identity UIDs with the configured content topology.

        The settings layer does not mint identities. The identity service remains
        authoritative for the active profile and installation service for the host.
        """
        from app.services.identity import peek_identity_metadata

        identity = peek_identity_metadata()
        return {
            "installation_uid": str(identity.get("install_id") or ""),
            "user_profile_uid": str(
                user_profile_uid or identity.get("active_profile_id") or "default"
            ),
            "vault_paths": {key: str(value) for key, value in self.vault_paths().items()},
        }


# Singleton
settings = Settings()
