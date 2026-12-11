# uCore

uCore is the sovereign, local-first host application and desktop companion for the uDos ecosystem.
It provides a calm Vue 3 UI shell, governed backend APIs, native Obsidian vault indexing, task and workflow orchestration, and clean edition publishing.

**Engineering direction:** In-browser IDE/Dev Mode is decommissioned. External software development uses VS Code with Copilot/Cline or Cline CLI in macOS Terminal. See the shared [Development Engineering guide](../DEV_ENGINEERING.md). uCore remains focused on user productivity, notebook binders, daily automations, and domain application hosting.

## First-time setup

Not installed yet? Follow *Install uCore on macOS* (`docs/guides/INSTALL_MACOS.md`) first — it names the one supported install path and what stays manual. Then start with the [User Setup and quickstart](docs/guides/QUICKSTART.md). For the menu bar and Dock app, see [Install Snackbar on macOS](docs/guides/SNACKBAR_MACOS.md). For Google accounts, configure the installation’s [Desktop OAuth credentials](docs/guides/GOOGLE_OAUTH_SETUP.md) in Advanced, then choose accounts and lists in Connections. If something breaks, use [Recovery](docs/guides/RECOVERY.md).

## Architecture & Ownership

| Component / Subsystem | Location in uCore | Responsibilities |
| --- | --- | --- |
| **uCore Shell & Host** | `frontend-vue` | Calm USX UI shell, Mission Control, Snackbar assistant, and document edition review |
| **uFlow Engine** | `backend/app/flow/` | Built-in durable missions, tasks, daily routines, autonomy, and execution evidence |
| **uKnowledge Library** | `backend/app/knowledge/` | Built-in filesystem-first vault discovery, indexing, search, and Obsidian baseline (`~/Vault`, `~/Shared`, `~/Public`) |
| **Sovereign Identity** | `backend/app/identity/` | Local profiles, keys, and headless WordPress RBAC mapping (`wordpress_mapper.py`) |
| **Sovereign Dispatch** | `backend/app/services/dispatch_*` | Ephemeral stories (`/p/:token`), Tri-Mode player, bulletproof email, and offline capsules |
| **Network & BitChat** | `backend/app/services/mesh_*`, `bitchat_*` | Local LAN subnet beacon discovery, zero-cloud BitChat P2P messaging, and binder bridges |
| **Google & DreamBeans** | `uCore-Google` | Google Workspace bridge + DreamBeans autonomous morning briefing integration |

Independent domain products (`SonicScrewdriver`, `Groovebox`, `uCode+`, `HomeNook`) follow an uncoupled, independent release path.

## Workspace & Storage Boundary (AGENTS.md)

- **Repository Source:** `~/Code/<repo>`
- **Mutable Ecosystem State:** `UDOS_HOME` (default `~/Code/.udos`)
- **User Documents:** `~/Vault` (User), `~/Shared` (Shared), and `~/Public` (Public)
- **External Engineering:** VS Code with Copilot/Cline, Cline CLI, reviewed Terminal commands, and the optional bounded `udos-mcp` server.
- **Policy Enforcement:** Run `python3 scripts/check_home_path_policy.py` before committing.
- **Fail-Closed Governance:** Capabilities are registered explicitly and fail closed; loose runtime scripts, fake users, compatibility shims and duplicated MCP facades are unsupported.

See [backend environment ownership and recovery](docs/guides/BACKEND_ENVIRONMENT.md) for the locked Python setup. The full Xcode IDE is not required.

## Development & Running

Required baseline: macOS, Python 3.12, Node.js 22+, and pnpm 9+.

```bash
git clone https://github.com/fredporter/uCore.git
cd uCore
./scripts/setup.sh

# backend: http://localhost:8484
pnpm dev:backend

# frontend: http://localhost:5175
pnpm dev
```

## Verification

```bash
pnpm build
pnpm test
pnpm lint
python3 scripts/check_home_path_policy.py
```

## Documentation

- [Product Refactor Plan](docs/UDOS_PRODUCT_REFACTOR_PLAN_2026-09-12.md)
- [Product Refactor Handover](docs/HANDOVER_GEMINI_PRODUCT_REFACTOR_2026-09-12.md)
- [uCore-Network Architecture Spec](docs/UCORE_NETWORK_SPEC_2026.md)
- [Component Architecture Guide](docs/COMPONENT_ARCHITECTURE_GUIDE.md)
- [Surface Ownership](docs/SURFACE_OWNERSHIP.md)

## License

Apache 2.0 — see [LICENSE](LICENSE).
