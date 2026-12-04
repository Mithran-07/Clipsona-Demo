CREATE TABLE analysis_jobs (
 id TEXT PRIMARY KEY, workspace_id TEXT NOT NULL, project_id TEXT NOT NULL,
 actor TEXT NOT NULL REFERENCES users, cache_key TEXT NOT NULL, inputs TEXT NOT NULL,
 state TEXT NOT NULL CHECK(state IN ('queued','running','completed','failed')),
 stage TEXT NOT NULL, created_at TEXT NOT NULL, started_at TEXT, finished_at TEXT,
 error_code TEXT, bundle TEXT,
 FOREIGN KEY(workspace_id, project_id) REFERENCES projects(workspace_id,id),
 CHECK((state='completed') = (bundle IS NOT NULL))
);
CREATE INDEX analysis_cache ON analysis_jobs(workspace_id,project_id,cache_key,state);
