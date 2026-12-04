import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import { registerHooks } from "node:module";
import { test } from "node:test";

// The application uses Vite's extensionless TypeScript imports.
const hook = registerHooks({
  resolve(specifier, context, next) {
    const internal = context.parentURL?.includes("/src/editor/") &&
      ["./commands", "../mediaApi"].includes(specifier);
    return next(internal ? specifier + ".ts" : specifier, context);
  }
});
const { EditingSession } = await import("../src/editor/session.ts");
hook.deregister();
const fixture = JSON.parse(readFileSync(new URL("../../contracts/timeline-v1/golden.json", import.meta.url)));
const response = doc => Response.json(doc, {headers: {ETag: '"rev-' + doc.revision + '"'}});
const reject = status => Response.json({error: {code: "TEST_FAILURE"}}, {status});

function sessionWithTransport(t, put) {
  let current = structuredClone(fixture);
  const session = new EditingSession({doc: current, etag: '"rev-' + current.revision + '"'}, "test-csrf");
  const requests = [];
  const original = globalThis.fetch;
  t.after(() => {
    session.dispose();
    globalThis.fetch = original;
  });
  globalThis.fetch = async (_url, init) => {
    if (init.method !== "PUT") return response(current);
    requests.push(init);
    return put({
      request: init,
      accept() {
        current = {...JSON.parse(init.body), revision: current.revision + 1};
        return response(current);
      },
      advance() {
        current = {...current, revision: current.revision + 1};
      },
    });
  };
  return {session, requests, head: () => current};
}
function trim(session, first) {
  assert.equal(session.edit({type: "trim", id: fixture.sequence[0].id, first, last: 6}), true);
}

test("export waits for a dirty timeline to be accepted before returning its revision", async t => {
  const {session, head, requests} = sessionWithTransport(t, ({accept}) => accept());
  trim(session, 2);
  assert.equal(await session.revisionForExport(), head().revision);
  assert.equal(head().sequence[0].src_in, 2);
  assert.equal(requests.length, 1);
  assert.equal(session.dirty, false);
});

test("export waits through an older in-flight save and uses the intended content", async t => {
  let release;
  const held = new Promise(resolve => { release = resolve; });
  const {session, head, requests} = sessionWithTransport(t, async ({accept}) => {
    if (requests.length === 1) await held;
    return accept();
  });
  trim(session, 1);
  const older = session.save();
  trim(session, 3);
  const exporting = session.revisionForExport();
  release();
  await older;
  assert.equal(await exporting, head().revision);
  assert.equal(head().sequence[0].src_in, 3);
  assert.equal(requests.length, 2);
  assert.notEqual(requests[0].headers["Idempotency-Key"], requests[1].headers["Idempotency-Key"]);
  assert.equal(requests[1].headers["If-Match"], '"rev-' + (fixture.revision + 1) + '"');
});

test("an unresolved conflict cannot yield a revision for export", async t => {
  const {session, requests} = sessionWithTransport(t, ({advance}) => {
    advance();
    return reject(412);
  });
  trim(session, 2);
  await assert.rejects(session.revisionForExport(), /conflict/);
  assert.equal(session.conflict.doc.revision, fixture.revision + 1);
  assert.equal(session.doc.sequence[0].src_in, 2);
  assert.equal(requests.length, 1);
});

test("an ambiguous save is replayed exactly before export", async t => {
  let accepted;
  const {session, head, requests} = sessionWithTransport(t, ({accept}) => {
    if (requests.length > 1) return accepted;
    accepted = accept();
    throw new TypeError("Connection lost after commit");
  });
  trim(session, 2);
  await session.save();
  assert.equal(session.status, "Save error");
  assert.equal(await session.revisionForExport(), head().revision);
  assert.equal(requests.length, 2);
  assert.equal(requests[0].body, requests[1].body);
  assert.deepEqual(requests[0].headers, requests[1].headers);
});

test("a changed edit is surfaced if the requested content was never saved", async t => {
  let release;
  const held = new Promise(resolve => { release = resolve; });
  const {session, requests} = sessionWithTransport(t, async ({accept}) => {
    await held;
    return accept();
  });
  trim(session, 1);
  const older = session.save();
  trim(session, 2);
  const exporting = session.revisionForExport();
  trim(session, 3);
  release();
  await older;
  await assert.rejects(exporting, /timeline changed/);
  assert.equal(requests.length, 1);
  assert.equal(session.doc.sequence[0].src_in, 3);
});

test("assistant review waits for a pending manual save and identifies the changed local edit", async t => {
  const {session, head} = sessionWithTransport(t, ({accept})=>accept());
  const previousGeneration=session.editGeneration;
  trim(session,2);
  const revision=await session.savedRevision("reviewing an instruction");
  assert.equal(revision,head().revision);
  assert.ok(session.editGeneration>previousGeneration);
  assert.equal(session.pending,false);
});

test("a published assistant revision cannot replace pending local edits or rewind a newer saved version", async t => {
  const {session,head}=sessionWithTransport(t, ({accept})=>accept());
  const original=session.base;
  trim(session,2);
  const edited=structuredClone(session.doc);
  const newer={doc:{...head(),revision:original.doc.revision+1},etag:'"rev-'+(original.doc.revision+1)+'"'};
  session.openPublished(newer);
  assert.deepEqual(session.doc,edited);
  assert.equal(session.conflict,newer);
  session.resolve(false);
  session.openPublished(original);
  assert.equal(session.base,newer);
});
