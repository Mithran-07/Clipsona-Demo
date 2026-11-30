CREATE TABLE users(id TEXT PRIMARY KEY, display_name TEXT NOT NULL);
CREATE TABLE workspaces(id TEXT PRIMARY KEY, name TEXT NOT NULL);
CREATE TABLE memberships(
    workspace_id TEXT REFERENCES workspaces NOT NULL, user_id TEXT REFERENCES users NOT NULL,
    role TEXT NOT NULL CHECK(role IN ('owner','editor','viewer')), PRIMARY KEY(workspace_id,user_id)
);
CREATE TABLE pairing(token_hash TEXT PRIMARY KEY, user_id TEXT NOT NULL REFERENCES users, expires INTEGER NOT NULL);
CREATE TABLE sessions(token_hash TEXT PRIMARY KEY, user_id TEXT REFERENCES users NOT NULL,
                      expires INTEGER NOT NULL);
CREATE TABLE projects(
    workspace_id TEXT NOT NULL REFERENCES workspaces, id TEXT NOT NULL, name TEXT NOT NULL,
    head INTEGER NOT NULL, PRIMARY KEY(workspace_id,id),
    FOREIGN KEY(workspace_id,id,head) REFERENCES revisions(workspace_id,project_id,revision) DEFERRABLE INITIALLY DEFERRED
);
CREATE TABLE revisions(
    workspace_id TEXT NOT NULL, project_id TEXT NOT NULL, revision INTEGER NOT NULL,
    source TEXT NOT NULL, author_id TEXT NOT NULL REFERENCES users, document TEXT NOT NULL,
    PRIMARY KEY(workspace_id,project_id,revision),
    FOREIGN KEY(workspace_id,project_id) REFERENCES projects(workspace_id,id)
);
CREATE TRIGGER immutable_revision BEFORE UPDATE ON revisions BEGIN SELECT RAISE(ABORT,'immutable revision'); END;
CREATE TRIGGER retained_revision BEFORE DELETE ON revisions BEGIN SELECT RAISE(ABORT,'immutable revision'); END;
CREATE TABLE assets(
    id TEXT PRIMARY KEY, workspace_id TEXT NOT NULL, project_id TEXT NOT NULL,
    metadata TEXT NOT NULL, storage_key TEXT NOT NULL UNIQUE,
    FOREIGN KEY(workspace_id,project_id) REFERENCES projects(workspace_id,id)
);
CREATE INDEX assets_by_project ON assets(workspace_id,project_id);
CREATE TABLE requests(
    workspace_id TEXT NOT NULL REFERENCES workspaces, actor TEXT NOT NULL REFERENCES users,
    operation TEXT NOT NULL, key TEXT NOT NULL, digest TEXT NOT NULL, result TEXT NOT NULL,
    PRIMARY KEY(workspace_id,actor,operation,key)
);
