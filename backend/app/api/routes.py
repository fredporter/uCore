"""uCore API — route registration (non-core API endpoints)"""

from __future__ import annotations

import logging

from aiohttp import web

# AppKey instances (avoids NotAppKeyWarning)
CEEFAX_STORE_KEY = web.AppKey("_ceefax_store", object)
DASHBOARD_STORE_KEY = web.AppKey("_dashboard_store", object)

log = logging.getLogger("ucore")


def register_routes(app: web.Application) -> None:
    """Register all non-core API routes and surface extensions."""

    # ── Extension-driven route registration ─────────────────────────
    # Wave A hard-cut: workflow and knowledge routing are extension-owned.
    from app.extensions.registry import registry

    from .agents import handle_agents_stats, handle_list_agents
    from .budget_api import (
        handle_budget_plugin_ping,
        handle_budget_plugin_status,
        handle_budget_reload,
        handle_budget_status,
        handle_budget_usage,
    )
    from .chat import handle_chat, handle_chat_modes, handle_chat_prompts, handle_models
    from .config_api import handle_get_config
    from .containers import register_container_routes
    from .dev_layer_api import register_dev_layer_routes
    from .developer_api import (
        handle_cancel_developer_command,
        handle_cancel_developer_operation,
        handle_developer_command_actions,
        handle_developer_operation_capabilities,
        handle_developer_status,
        handle_diagnose_repo_file,
        handle_get_developer_command_run,
        handle_get_developer_conversation,
        handle_get_developer_operation,
        handle_get_repo_diffs,
        handle_get_repo_file_diff,
        handle_get_repo_file_preview,
        handle_list_developer_command_runs,
        handle_list_developer_conversations,
        handle_list_developer_operations,
        handle_list_repo_files,
        handle_list_repo_review,
        handle_list_repos,
        handle_repo_github_status,
        handle_repo_status,
        handle_search_repo,
    )
    from .docker import handle_docker_ps
    from .exec import handle_exec
    from .extensions_api import (
        handle_capabilities_readiness,
        handle_capability_preflight,
        handle_extensions_status,
    )
    from .flow_router import (
        handle_api_registry_list,
        handle_api_registry_resolve,
        handle_budget_can_spend,
        handle_budget_report,
        handle_budget_status_new,
        handle_cost_estimate,
        handle_cost_models,
        handle_cost_providers,
        handle_cost_stats,
        handle_flow_router_analytics,
        handle_flow_router_history,
        handle_flow_router_route,
        handle_library_ai_search,
        handle_library_ai_suggest,
        handle_quality_rankings,
        handle_quality_score,
        handle_quality_stats,
    )
    from .gridsmith_api import (
        handle_gridsmith_grid_create,
        handle_gridsmith_import_basic,
        handle_gridsmith_latlon_to_ucode,
        handle_gridsmith_status,
        handle_gridsmith_tools,
        handle_gridsmith_ucode_to_latlon,
    )
    from .handlers import (
        handle_agents_spec_capability,
        handle_agents_spec_get,
        handle_agents_spec_list,
        handle_agents_spec_plan,
        handle_agents_spec_route,
        handle_ollama_models_available,
        handle_ollama_performance,
        handle_ollama_status,
    )
    from .metadata import (
        hosts_handler,
        maintenance_run_handler,
        maintenance_shadow_handler,
        maintenance_shadow_receipts_handler,
        maintenance_status_handler,
        ops_summary_handler,
        system_info_handler,
        workflow_status_handler,
    )
    from .secret_store_api import (
        handle_delete_secret,
        handle_get_secret,
        handle_import_from_env,
        handle_list_env_vars,
        handle_list_secrets,
        handle_secret_audit,
        handle_set_secret,
        handle_sync_github,
    )
    from .skills import (
        handle_disable_skill,
        handle_enable_skill,
        handle_list_skills,
        handle_run_named_skill,
        handle_run_skill,
        handle_skill_usage,
    )
    from .snacks import register_snack_routes
    from .surfaces import register_surface_routes
    from .tools import handle_list_tools, handle_tool_status
    from .toon import (
        handle_toon_clear,
        handle_toon_encode,
        handle_toon_stats,
    )
    from .user_workflow import (
        handle_user_workflow_archive,
        handle_user_workflow_import_markdown,
        handle_user_workflow_publish_jekyll,
        handle_user_workflow_reset,
        handle_user_workflow_seed,
        handle_user_workflow_status,
    )
    from .variables_api import (
        handle_get_install_variables,
        handle_get_user_variables,
        handle_get_variables,
        handle_update_user_variables,
    )
    from .wrangler_api import register_social_workspace_routes

    discovered = registry.discover()
    if discovered:
        log.info("Discovered %d external extension manifest(s)", discovered)

    registry.register_routes(app)
    log.debug("Extension registry routes wired")

    # TOON Context Optimization
    app.router.add_post("/api/toon/encode", handle_toon_encode)
    app.router.add_get("/api/toon/stats", handle_toon_stats)
    app.router.add_post("/api/toon/clear", handle_toon_clear)

    # Flow-LLM Router
    app.router.add_post("/api/flow-router/route", handle_flow_router_route)
    app.router.add_get("/api/flow-router/analytics", handle_flow_router_analytics)
    app.router.add_get("/api/flow-router/history", handle_flow_router_history)

    # Cost-Aware Provider Routing
    app.router.add_get("/api/cost/providers", handle_cost_providers)
    app.router.add_get("/api/cost/models", handle_cost_models)
    app.router.add_post("/api/cost/estimate", handle_cost_estimate)
    app.router.add_get("/api/cost/stats", handle_cost_stats)

    # Secret Store
    app.router.add_get("/api/secrets", handle_list_secrets)
    app.router.add_get("/api/secrets/env", handle_list_env_vars)
    app.router.add_get("/api/secrets/audit", handle_secret_audit)
    app.router.add_post("/api/secrets/import-env", handle_import_from_env)
    app.router.add_post("/api/secrets/sync-github", handle_sync_github)
    app.router.add_get("/api/secrets/{name}", handle_get_secret)
    app.router.add_post("/api/secrets/{name}", handle_set_secret)
    app.router.add_delete("/api/secrets/{name}", handle_delete_secret)

    register_social_workspace_routes(app)

    # UI Hub cards — declared outside uCore, in the card's own repository
    from .ui_hub_cards_api import register_ui_hub_card_routes

    register_ui_hub_card_routes(app)

    # Central config
    app.router.add_get("/api/config", handle_get_config)
    # Spatial tap and handshake endpoints
    from .spatial import (
        handle_spatial_handshake_challenge,
        handle_spatial_handshake_verify,
        handle_spatial_tap,
    )
    app.router.add_post("/api/spatial/tap", handle_spatial_tap)
    app.router.add_post("/api/spatial/handshake/challenge", handle_spatial_handshake_challenge)
    app.router.add_post("/api/spatial/handshake/verify", handle_spatial_handshake_verify)
    # Variables API
    app.router.add_get("/api/variables", handle_get_variables)
    app.router.add_get("/api/variables/user", handle_get_user_variables)
    app.router.add_put("/api/variables/user", handle_update_user_variables)
    app.router.add_get("/api/variables/install", handle_get_install_variables)
    app.router.add_get("/api/budget/status", handle_budget_status)
    app.router.add_get("/api/budget/usage", handle_budget_usage)
    app.router.add_post("/api/budget/reload", handle_budget_reload)
    app.router.add_get("/api/budget/plugin/status", handle_budget_plugin_status)
    app.router.add_get("/api/budget/plugin/ping", handle_budget_plugin_ping)
    app.router.add_get("/api/developer/repos", handle_list_repos)
    app.router.add_get("/api/developer/repos/{repo_name}/files", handle_list_repo_files)
    app.router.add_get(
        "/api/developer/repos/{repo_name}/file-preview", handle_get_repo_file_preview
    )
    app.router.add_get("/api/developer/repos/{repo_name}/diagnostics", handle_diagnose_repo_file)
    app.router.add_get("/api/developer/repos/{repo_name}/diff", handle_get_repo_file_diff)
    app.router.add_get("/api/developer/repos/{repo_name}/diffs", handle_get_repo_diffs)
    app.router.add_get("/api/developer/repos/{repo_name}/review", handle_list_repo_review)
    app.router.add_get("/api/developer/repos/{repo_name}/status", handle_repo_status)
    app.router.add_get("/api/developer/repos/{repo_name}/search", handle_search_repo)
    app.router.add_get("/api/developer/repos/{repo_name}/github", handle_repo_github_status)
    app.router.add_get("/api/developer/status", handle_developer_status)
    app.router.add_get("/api/developer/conversations", handle_list_developer_conversations)
    app.router.add_get(
        "/api/developer/conversations/{conversation_id}",
        handle_get_developer_conversation,
    )
    app.router.add_get(
        "/api/developer/operations/capabilities", handle_developer_operation_capabilities
    )
    app.router.add_get("/api/developer/operations", handle_list_developer_operations)
    app.router.add_get("/api/developer/operations/{operation_id}", handle_get_developer_operation)
    app.router.add_post(
        "/api/developer/operations/{operation_id}/cancel", handle_cancel_developer_operation
    )
    app.router.add_get("/api/developer/repos/{repo_name}/actions", handle_developer_command_actions)
    app.router.add_get("/api/developer/command-runs", handle_list_developer_command_runs)
    app.router.add_get("/api/developer/command-runs/{run_id}", handle_get_developer_command_run)
    app.router.add_post(
        "/api/developer/command-runs/{run_id}/cancel", handle_cancel_developer_command
    )
    register_dev_layer_routes(app)

    app.router.add_get("/api/skills", handle_list_skills)
    app.router.add_get("/api/tools", handle_list_tools)
    app.router.add_get("/api/tools/{tool_id}/status", handle_tool_status)
    app.router.add_get("/api/extensions/status", handle_extensions_status)
    app.router.add_get(
        "/api/capabilities/readiness",
        handle_capabilities_readiness,
    )
    app.router.add_get(
        "/api/capabilities/{capability}/preflight",
        handle_capability_preflight,
    )
    app.router.add_get("/api/agents", handle_list_agents)
    app.router.add_get("/api/agents/stats", handle_agents_stats)

    # Ollama Model Management
    from .local_assistant_api import register as register_local_assistant

    register_local_assistant(app)
    app.router.add_get("/api/ollama/status", handle_ollama_status)
    app.router.add_get("/api/ollama/models/available", handle_ollama_models_available)
    app.router.add_get("/api/ollama/performance", handle_ollama_performance)

    # Specialized Agents
    app.router.add_get("/api/agents/spec/list", handle_agents_spec_list)
    app.router.add_get("/api/agents/spec/get/{agent_id}", handle_agents_spec_get)
    app.router.add_post("/api/agents/spec/plan", handle_agents_spec_plan)
    app.router.add_post("/api/agents/spec/route", handle_agents_spec_route)
    app.router.add_get("/api/agents/spec/capability/{capability}", handle_agents_spec_capability)
    app.router.add_get("/api/gridsmith/status", handle_gridsmith_status)
    app.router.add_get("/api/gridsmith/tools", handle_gridsmith_tools)
    app.router.add_post("/api/gridsmith/grid/create", handle_gridsmith_grid_create)
    app.router.add_post("/api/gridsmith/world/import-basic", handle_gridsmith_import_basic)
    app.router.add_post("/api/gridsmith/location/latlon-to-ucode", handle_gridsmith_latlon_to_ucode)
    app.router.add_post("/api/gridsmith/location/ucode-to-latlon", handle_gridsmith_ucode_to_latlon)
    app.router.add_get("/api/system", system_info_handler)
    app.router.add_get("/api/system/ops", ops_summary_handler)
    app.router.add_get("/api/system/hosts", hosts_handler)
    app.router.add_get("/api/system/maintenance", maintenance_status_handler)
    app.router.add_post("/api/system/maintenance/{skill_id}/run", maintenance_run_handler)
    app.router.add_post("/api/system/maintenance/shadow", maintenance_shadow_handler)
    app.router.add_get("/api/system/maintenance/shadow", maintenance_shadow_receipts_handler)
    app.router.add_get("/api/system/workflow", workflow_status_handler)
    app.router.add_get(
        "/api/user/workflow/status",
        handle_user_workflow_status,
    )
    app.router.add_post(
        "/api/user/workflow/archive",
        handle_user_workflow_archive,
    )
    app.router.add_post(
        "/api/user/workflow/reset",
        handle_user_workflow_reset,
    )
    app.router.add_post(
        "/api/user/workflow/seed",
        handle_user_workflow_seed,
    )
    app.router.add_post(
        "/api/user/workflow/import-markdown",
        handle_user_workflow_import_markdown,
    )
    app.router.add_post(
        "/api/user/workflow/publish-jekyll",
        handle_user_workflow_publish_jekyll,
    )
    app.router.add_post("/api/exec", handle_exec)
    app.router.add_get("/api/docker/ps", handle_docker_ps)
    app.router.add_post("/api/chat", handle_chat)
    app.router.add_get("/api/chat/modes", handle_chat_modes)
    app.router.add_get("/api/chat/prompts", handle_chat_prompts)
    app.router.add_get("/api/models", handle_models)
    # Sprint 1G – OpenRouter streaming + cloud model listing
    from .chat_openrouter import handle_chat_stream, handle_models_cloud
    app.router.add_post("/api/chat/stream", handle_chat_stream)
    app.router.add_get("/api/models/cloud", handle_models_cloud)
    from .model_inventory_api import (
        handle_inventory,
        handle_inventory_changes,
        handle_inventory_refresh,
    )
    app.router.add_get("/api/models/inventory", handle_inventory)
    app.router.add_get("/api/models/inventory/changes", handle_inventory_changes)
    app.router.add_post("/api/models/inventory/refresh", handle_inventory_refresh)
    app.router.add_get("/api/skills/usage", handle_skill_usage)
    app.router.add_post("/api/skills/{skill_id}/run", handle_run_skill)
    app.router.add_post("/api/skills/run", handle_run_named_skill)
    app.router.add_post("/api/skills/{skill_id}/enable", handle_enable_skill)
    app.router.add_post("/api/skills/{skill_id}/disable", handle_disable_skill)
    # Health and skill state endpoints
    from .skills import handle_health, handle_skill_source, handle_skill_state

    app.router.add_get("/api/skills/state", handle_skill_state)
    app.router.add_get("/api/skills/health", handle_health)
    app.router.add_get("/api/skills/{skill_id}/source", handle_skill_source)

    # ── Unified Executables (Skills + Snack plugins) ──────────────
    try:
        from .executables_api import register_executables_routes

        register_executables_routes(app)
        log.debug("Executables API routes registered")
    except ImportError as e:
        log.debug("Executables API routes not available: %s", e)

    # ── Automation (uDev knowledge pipeline — ARCHIVED) ──────────
    # The automation engine was archived to tests_archived_stale/ when
    # uDev was retired.  Automation routes are no longer available.
    log.debug("Automation API routes archived (uDev retired)")

    # ── Unified Services (Services + Tools + MCP) ─────────────────
    try:
        from .services_api import register_services_routes

        register_services_routes(app)
        log.debug("Services API routes registered")
    except ImportError as e:
        log.debug("Services API routes not available: %s", e)

    # ── Render / SSE (Layered Output) ──────────────────────────────
    from .render_api import (
        handle_extension_announce,
        handle_publish_event,
        handle_render,
        handle_stream,
    )

    app.router.add_post("/api/render", handle_render)
    app.router.add_get("/api/render/stream", handle_stream)
    app.router.add_post("/api/render/event", handle_publish_event)
    app.router.add_post("/api/extensions/announce", handle_extension_announce)

    # ── Editor surface (Markdown scrape/summarize/binder) ───────────
    from .editor_api import (
        handle_save_to_binder,
        handle_scrape_web,
        handle_summarize,
        handle_workspace,
        handle_workspace_file,
    )

    app.router.add_post("/api/editor/scrape-web", handle_scrape_web)
    app.router.add_post("/api/editor/summarize", handle_summarize)
    app.router.add_post("/api/editor/save-to-binder", handle_save_to_binder)
    app.router.add_get("/api/editor/workspace", handle_workspace)
    app.router.add_get("/api/editor/files", handle_workspace_file)
    app.router.add_post("/api/editor/files", handle_workspace_file)
    app.router.add_put("/api/editor/files", handle_workspace_file)
    app.router.add_delete("/api/editor/files", handle_workspace_file)
    import asyncio

    from .office_api import handle_office_action, handle_office_download, handle_office_handoff

    app.router.add_get("/api/editor/office/download", handle_office_download)

    app["office_handoff_lock"] = asyncio.Lock()
    app.router.add_get("/api/editor/office-handoff", handle_office_handoff)
    app.router.add_post("/api/editor/office-handoff", handle_office_handoff)

    app.router.add_post("/api/editor/office", handle_office_action)
    # ── Research Queue (BrowserUI) ──────────────────────────────
    from .research_api import (
        handle_binder_search,
        handle_research_cancel,
        handle_research_enhance,
        handle_research_list,
        handle_research_process,
        handle_research_retry,
        handle_research_search,
        handle_research_start,
        handle_research_status,
        handle_research_stream,
        handle_vault_scan,
    )

    app.router.add_post("/api/research/start", handle_research_start)
    app.router.add_post("/api/research/{job_id}/cancel", handle_research_cancel)
    app.router.add_post("/api/research/{job_id}/retry", handle_research_retry)
    app.router.add_get("/api/research/status", handle_research_status)
    app.router.add_get("/api/research/list", handle_research_list)
    app.router.add_post("/api/research/process", handle_research_process)
    app.router.add_get("/api/research/search", handle_research_search)
    app.router.add_post("/api/research/enhance", handle_research_enhance)
    app.router.add_get("/api/research/stream/{job_id}", handle_research_stream)
    app.router.add_get("/api/binder/search", handle_binder_search)
    app.router.add_get("/api/research/vault-scan", handle_vault_scan)

    # ── Binder API (BrowserUI & Durable Notebook Production) ───
    from .binder_api import (
        handle_binder_accept,
        handle_binder_add,
        handle_binder_audit,
        handle_binder_authorise,
        handle_binder_create,
        handle_binder_decisions_get,
        handle_binder_decisions_post,
        handle_binder_delete,
        handle_binder_draft_update,
        handle_binder_export_gemini,
        handle_binder_export_obsidian,
        handle_binder_get,
        handle_binder_intake,
        handle_binder_intake_check,
        handle_binder_list,
        handle_binder_publish,
        handle_binder_rename,
        handle_binder_resume,
        handle_binder_run,
        handle_binder_score,
        handle_binder_section_update,
        handle_binder_update,
    )

    app.router.add_get("/api/binder/list", handle_binder_list)
    app.router.add_post("/api/binder/create", handle_binder_create)
    app.router.add_post("/api/binder/add", handle_binder_add)
    app.router.add_get("/api/binder/{binder_id}", handle_binder_get)
    app.router.add_delete("/api/binder/{binder_id}", handle_binder_delete)
    app.router.add_post("/api/binder/{binder_id}/intake", handle_binder_intake)
    app.router.add_get("/api/binder/{binder_id}/intake-check", handle_binder_intake_check)
    app.router.add_post("/api/binder/{binder_id}/authorise", handle_binder_authorise)
    app.router.add_post("/api/binder/{binder_id}/run", handle_binder_run)
    app.router.add_post("/api/binder/{binder_id}/resume", handle_binder_resume)
    app.router.add_get("/api/binder/{binder_id}/audit", handle_binder_audit)
    app.router.add_get("/api/binder/{binder_id}/decisions", handle_binder_decisions_get)
    app.router.add_post("/api/binder/{binder_id}/decisions", handle_binder_decisions_post)
    app.router.add_patch("/api/binder/{binder_id}/draft", handle_binder_draft_update)
    app.router.add_patch("/api/binder/{binder_id}/title", handle_binder_rename)
    app.router.add_patch("/api/binder/{binder_id}/section/{req_id}", handle_binder_section_update)
    app.router.add_post("/api/binder/{binder_id}/accept", handle_binder_accept)
    app.router.add_post("/api/binder/{binder_id}/publish", handle_binder_publish)
    app.router.add_get("/api/binder/{binder_id}/export/gemini", handle_binder_export_gemini)
    app.router.add_get("/api/binder/{binder_id}/export/obsidian", handle_binder_export_obsidian)
    app.router.add_patch("/api/binder/update", handle_binder_update)
    app.router.add_patch("/api/binder/score", handle_binder_score)

    register_surface_routes(app)
    register_snack_routes(app)
    register_container_routes(app)

    # ── Snackbar Launchers & Activity ──────────────────────────────
    try:
        from app.snackbar.modules.launchers import register as register_launcher_routes

        register_launcher_routes(app)
    except Exception as e:
        log.debug("Launcher routes registration note: %s", e)

    # ── Spool / Activity Feed ───────────────────────────────────────
    try:
        from .spool import register_spool_routes

        register_spool_routes(app)
        log.debug("Spool activity feed routes registered")
    except ImportError as e:
        log.debug("Spool routes not available: %s", e)

    # ── Identity (UDN-IDENTITY-API-001) ─────────────────────────────
    try:
        from .identity_api import register_identity_routes

        register_identity_routes(app)
        log.debug("Identity routes registered")
    except ImportError as e:
        log.debug("Identity routes not available: %s", e)

    # ── Global chat history ──────────────────────────────────────────
    try:
        from .chat_history_api import register_chat_history_routes

        register_chat_history_routes(app)
        log.debug("Chat history routes registered")
    except ImportError as e:
        log.debug("Chat history routes not available: %s", e)

    # ── Dashboard Surface ──────────────────────────────────────────
    try:
        from ..surfaces.dashboard import DashboardStore, register_dashboard_routes

        if not hasattr(app, "_dashboard_store"):
            app[DASHBOARD_STORE_KEY] = DashboardStore()
        register_dashboard_routes(app, app[DASHBOARD_STORE_KEY])
        log.debug("Dashboard surface registered")
    except ImportError as e:
        log.debug("Dashboard not available: %s", e)

    # ── Documentation Surface ────────────────────────────────────
    try:
        from ..surfaces.documentation_api import register_documentation_routes

        register_documentation_routes(app)
        log.debug("Documentation surface registered")
    except ImportError as e:
        log.debug("Documentation surface not available: %s", e)

    # ── Server Surface ────────────────────────────────────────────
    try:
        from ..surfaces.server import ServerStore, register_server_routes

        if not hasattr(app, "_server_store"):
            app["_server_store"] = ServerStore()
        register_server_routes(app, app["_server_store"])
        log.debug("Server surface registered")
    except ImportError as e:
        log.debug("Server surface not available: %s", e)

    # ── System Surface API ────────────────────────────────────────
    try:
        from ..surfaces.system_api import register_system_api_routes

        register_system_api_routes(app)
        log.debug("System surface API registered")
    except ImportError as e:
        log.debug("System surface API not available: %s", e)

    # ── Library Index (unified vault search) ────────────────────────
    try:
        from .library import register_library_routes

        register_library_routes(app)
        log.debug("Library index routes registered")
    except ImportError as e:
        log.debug("Library routes not available: %s", e)

    # ── Vault Topology (vault layer config for frontend) ────────────
    try:
        from .vault_api import register_vault_routes

        register_vault_routes(app)
        log.debug("Vault topology routes registered")
    except ImportError as e:
        log.debug("Vault topology routes not available: %s", e)

    # ── Sovereign Portal & Headless WordPress (Milestone P8) ────────
    try:
        from ..portal.routes import register_routes as register_portal_routes

        register_portal_routes(app)
        log.debug("Portal routes registered")
    except ImportError as e:
        log.debug("Portal routes not available: %s", e)

    # ── Catalog Service (skills, MCP servers, LLMs) ──────────────────
    try:
        from .catalog import setup_routes as setup_catalog_routes

        setup_catalog_routes(app)
        log.debug("Catalog API routes registered")
    except ImportError as e:
        log.debug("Catalog routes not available: %s", e)

    # ── Tasker API (backend data for Kanban) ─────────────────────────
    try:
        from .tasker_api import handle_workflow_tasks, register_tasker_routes

        register_tasker_routes(app)
        # Workflow-specific filtered task endpoint
        app.router.add_get("/api/workflow/tasks", handle_workflow_tasks)
        log.debug("Tasker API routes registered (incl. /api/workflow/tasks)")
    except ImportError as e:
        log.debug("Tasker API routes not available: %s", e)

    # ── Feed API (unified incoming data layer) ────────────────────────
    try:
        from .feed_api import register_feed_routes

        register_feed_routes(app)
        log.debug("Feed API routes registered")
    except ImportError as e:
        log.debug("Feed API routes not available: %s", e)

    # ── Control Panel API (unified ecosystem status) ──────────────────
    try:
        from .control_api import register_control_routes

        register_control_routes(app)
        log.debug("Control Panel API routes registered")
    except ImportError as e:
        log.debug("Control Panel routes not available: %s", e)

    # ── Surface Registry API ───────────────────────────────────────────
    try:
        from .surface_registry_api import register_surface_routes

        register_surface_routes(app)
        log.debug("Surface Registry API routes registered")
    except ImportError as e:
        log.debug(
            "Surface Registry routes not available: %s",
            e,
        )

    # ── Template (Slate) API ──────────────────────────────────────────
    try:
        from .template_api import register_template_routes

        register_template_routes(app)
        log.debug("Template (Slate) API routes registered")
    except ImportError as e:
        log.debug("Template API routes not available: %s", e)

    # ── History API (action log, snapshots, rollback) ──────────────────
    try:
        from .history_api import register_history_routes

        register_history_routes(app)
        log.debug("History API routes registered")
    except ImportError as e:
        log.debug("History API routes not available: %s", e)

    # ── Host PIM & Automation API (macOS Safari / Notes / Reminders) ──
    try:
        from .host_api import register_host_routes

        register_host_routes(app)
        from .connections_api import register as register_connections
        register_connections(app)
        from .capture_api import register_capture_routes

        register_capture_routes(app)
        from .observation_api import register_observation_routes

        register_observation_routes(app)
        log.debug("Host PIM routes registered")
    except ImportError as e:
        log.debug("Host PIM routes not available: %s", e)

    # ── Runtime Device Delivery & Capsule Governance API ──────────────
    try:
        from .runtime_device_api import register_runtime_device_routes

        register_runtime_device_routes(app)
        log.debug("Runtime Device Delivery routes registered")
    except ImportError as e:
        log.debug("Runtime Device Delivery routes not available: %s", e)

    # ── uCodePlus API (Vector Illustration & GridCore Engine) ──────────
    try:
        from .vector_api import register_vector_routes

        register_vector_routes(app)
        log.debug("uCodePlus API routes registered")
    except ImportError as e:
        log.debug("uCodePlus API routes not available: %s", e)

    # ── Sovereign Dispatch & Device Capability API ────────────────────
    try:
        from .dispatch_api import register_dispatch_routes

        register_dispatch_routes(app)
        log.debug("Dispatch API routes registered")
    except ImportError as e:
        log.debug("Dispatch API routes not available: %s", e)

    # ── BitChat & Decentralized Mesh Transport API ───────────────────
    try:
        from .bitchat_api import register_bitchat_routes

        register_bitchat_routes(app)
        log.debug("BitChat & Mesh Transport API routes registered")
    except ImportError as e:
        log.debug("BitChat API routes not available: %s", e)

    # ── Knowledge Federation & Overlay Engine API ────────────────────
    try:
        from .federation_api import register_federation_routes

        register_federation_routes(app)
        log.debug("Knowledge Federation API routes registered")
    except ImportError as e:
        log.debug("Knowledge Federation routes not available: %s", e)

    # ── Knowledge Edition Install API ────────────────────────────────
    try:
        from .knowledge_editions_api import register_knowledge_edition_routes

        register_knowledge_edition_routes(app)
        log.debug("Knowledge Edition API routes registered")
    except ImportError as e:
        log.debug("Knowledge Edition routes not available: %s", e)

    # ── Reviewed Application Catalogue API ─────────────────────────────
    try:
        from .catalogue_api import register_catalogue_routes

        register_catalogue_routes(app)
        log.debug("Application catalogue API routes registered")
    except ImportError as e:
        log.debug("Application catalogue routes not available: %s", e)

    # ── Isolated App Executor API (A02/C05 runs) ───────────────────────
    try:
        from .app_runs_api import register_app_run_routes

        register_app_run_routes(app)
        log.debug("App run API routes registered")
    except ImportError as e:
        log.debug("App run routes not available: %s", e)

    # ── Publishing & Library Delivery API ─────────────────────────────
    try:
        from .publish_api import register_publish_routes

        register_publish_routes(app)
        log.debug("Publishing API routes registered")
    except ImportError as e:
        log.debug("Publishing API routes not available: %s", e)

    # ── Unified Queue API (read-only A07/C07 receipts) ────────────────
    try:
        from .queue_api import register_queue_routes

        register_queue_routes(app)
        log.debug("Unified Queue API routes registered")
    except ImportError as e:
        log.debug("Unified Queue API routes not available: %s", e)

    # ── Curation API (K10 pass 1: bounded dry-run review pipeline) ──
    try:
        from .curation_api import register_curation_routes

        register_curation_routes(app)
        log.debug("Curation API routes registered")
    except ImportError as e:
        log.debug("Curation API routes not available: %s", e)

    # ── Interest Digest API (K01/C13: opt-in profile/Binder preferences) ──
    try:
        from .interest_api import register as register_interest_routes

        register_interest_routes(app)
        log.debug("Interest digest API routes registered")
    except ImportError as e:
        log.debug("Interest digest API routes not available: %s", e)

    # ── Snackbar Inbox API (ac963 S1: durable staging + Binder attach) ──
    try:
        from .inbox_api import register_inbox_routes

        register_inbox_routes(app)
        log.debug("Inbox API routes registered")
    except ImportError as e:
        log.debug("Inbox API routes not available: %s", e)

    # ── Advanced Tools Catalogue (K13: labelled Wizard-workspace read model) ──
    try:
        from .advanced_tools_api import register_advanced_tools_routes

        register_advanced_tools_routes(app)
        log.debug("Advanced tools catalogue API routes registered")
    except ImportError as e:
        log.debug("Advanced tools catalogue API routes not available: %s", e)

    # ── Engineering Kanban (bounded loopback board lifecycle) ──────────
    try:
        from app.snackbar.modules.engineering import register as register_engineering_routes

        register_engineering_routes(app)
        log.debug("Engineering Kanban routes registered")
    except ImportError as e:
        log.debug("Engineering Kanban routes not available: %s", e)
