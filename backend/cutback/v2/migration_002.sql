CREATE TABLE render_jobs(
    id TEXT PRIMARY KEY,
    workspace_id TEXT NOT NULL,
    project_id TEXT NOT NULL,
    revision INTEGER NOT NULL,
    actor_id TEXT NOT NULL REFERENCES users,
    timeline_digest TEXT NOT NULL,
    snapshot_digest TEXT NOT NULL,
    manifest TEXT NOT NULL,
    state TEXT NOT NULL CHECK(state IN ('queued','running','completed','failed')),
    created_at TEXT NOT NULL,
    started_at TEXT,
    finished_at TEXT,
    output TEXT,
    error_code TEXT,
    FOREIGN KEY(workspace_id,project_id,revision) REFERENCES revisions(workspace_id,project_id,revision),
    CHECK((state='completed')=(output IS NOT NULL)),
    CHECK((state='failed')=(error_code IS NOT NULL))
);
CREATE INDEX render_jobs_history ON render_jobs(workspace_id,project_id,created_at DESC,id DESC);
CREATE INDEX render_jobs_snapshot ON render_jobs(workspace_id,project_id,snapshot_digest);
CREATE UNIQUE INDEX one_active_renderer ON render_jobs((1)) WHERE state IN ('queued','running');
CREATE TRIGGER immutable_render_snapshot BEFORE UPDATE OF
    id,workspace_id,project_id,revision,actor_id,timeline_digest,snapshot_digest,manifest,created_at ON render_jobs
    BEGIN SELECT RAISE(ABORT,'immutable render snapshot'); END;
