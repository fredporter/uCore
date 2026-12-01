-- Activity Pod Schema - uCore Feed System (Pod/Nugget/Seed/Slate/Spool)
-- Stored at: $UDOS_HOME/pods/activity.db

CREATE TABLE IF NOT EXISTS user_activity (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    source TEXT NOT NULL,
    external_id TEXT,
    type TEXT NOT NULL,
    title TEXT, content TEXT, url TEXT,
    contact_id INTEGER, context_id INTEGER,
    timestamp DATETIME DEFAULT CURRENT_TIMESTAMP,
    importance REAL DEFAULT 0.5,
    processed BOOLEAN DEFAULT 0,
    metadata JSON,
    FOREIGN KEY (contact_id) REFERENCES contacts(id),
    FOREIGN KEY (context_id) REFERENCES contexts(id)
);
CREATE TABLE IF NOT EXISTS contacts (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    name TEXT, email TEXT, phone TEXT,
    im_handle TEXT, organization TEXT, notes TEXT,
    last_contact DATETIME, metadata JSON
);
CREATE TABLE IF NOT EXISTS contexts (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    name TEXT, description TEXT,
    source TEXT, source_id INTEGER,
    created_at DATETIME DEFAULT CURRENT_TIMESTAMP
);
CREATE TABLE IF NOT EXISTS binder_suggestions (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    context_id INTEGER, name TEXT, description TEXT,
    confidence REAL DEFAULT 0.5,
    suggested_skills TEXT, suggested_tasks TEXT,
    status TEXT DEFAULT 'pending',
    created_at DATETIME DEFAULT CURRENT_TIMESTAMP,
    FOREIGN KEY (context_id) REFERENCES contexts(id)
);
CREATE TABLE IF NOT EXISTS task_activity_links (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    task_id TEXT, activity_id INTEGER,
    link_type TEXT DEFAULT 'source',
    created_at DATETIME DEFAULT CURRENT_TIMESTAMP,
    FOREIGN KEY (activity_id) REFERENCES user_activity(id)
);
CREATE TABLE IF NOT EXISTS workflow_context (
    id INTEGER PRIMARY KEY CHECK (id = 1),
    active_project TEXT, active_binder TEXT,
    active_document TEXT, active_research_item TEXT,
    active_feed_item INTEGER, active_task TEXT,
    metadata JSON, updated_at DATETIME DEFAULT CURRENT_TIMESTAMP
);
CREATE TABLE IF NOT EXISTS rule_proposals (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    rule_id TEXT NOT NULL, activity_id INTEGER NOT NULL,
    action_type TEXT NOT NULL, action_payload JSON NOT NULL,
    permission TEXT DEFAULT 'workflow.write',
    confirmation_required BOOLEAN DEFAULT 1,
    status TEXT DEFAULT 'pending',
    result JSON, error TEXT,
    created_at DATETIME DEFAULT CURRENT_TIMESTAMP,
    reviewed_at DATETIME, executed_at DATETIME,
    FOREIGN KEY (activity_id) REFERENCES user_activity(id),
    UNIQUE(rule_id, activity_id, action_type)
);
CREATE TABLE IF NOT EXISTS source_sync_runtime (
    source TEXT PRIMARY KEY, interval_seconds INTEGER NOT NULL DEFAULT 3600,
    paused BOOLEAN NOT NULL DEFAULT 1,
    automation_authorized BOOLEAN NOT NULL DEFAULT 0,
    last_run DATETIME, next_run DATETIME, cursor TEXT,
    imported_count INTEGER NOT NULL DEFAULT 0,
    failure_count INTEGER NOT NULL DEFAULT 0,
    last_error TEXT, updated_at DATETIME DEFAULT CURRENT_TIMESTAMP
);
CREATE TABLE IF NOT EXISTS workflow_executions (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    execution_id TEXT UNIQUE NOT NULL, kind TEXT NOT NULL,
    executable_id TEXT NOT NULL, activity_id INTEGER, task_id TEXT,
    project_id TEXT, status TEXT NOT NULL,
    permissions JSON, confirmation JSON, inputs JSON,
    progress JSON, result JSON, error TEXT,
    created_at DATETIME DEFAULT CURRENT_TIMESTAMP,
    updated_at DATETIME DEFAULT CURRENT_TIMESTAMP
);
CREATE INDEX IF NOT EXISTS idx_activity_ts ON user_activity(timestamp);
CREATE INDEX IF NOT EXISTS idx_activity_contact ON user_activity(contact_id);
CREATE INDEX IF NOT EXISTS idx_activity_source ON user_activity(source);
CREATE INDEX IF NOT EXISTS idx_context_source ON contexts(source, source_id);
CREATE INDEX IF NOT EXISTS idx_rule_proposals_status ON rule_proposals(status, created_at);
CREATE INDEX IF NOT EXISTS idx_workflow_executions_task ON workflow_executions(task_id, created_at);
