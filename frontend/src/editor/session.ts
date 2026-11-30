import { ApiError, getTimeline, writeTimeline, type FrozenSave, type RenderRequest, type Revision } from "../mediaApi";
import type { TimelineV1 } from "../timelineV1";
import { apply, EditHistory, reconcile, type Command } from "./commands";

export function explain(e: unknown) {
  if (e instanceof ApiError) {
    const hints: Record<number, string> = {
      401: "Session expired. Pair again to continue.", 403: "Write access denied. Check your workspace role and session.",
      404: "This project or asset is unavailable.", 409: "The request conflicts with an earlier operation.",
      412: "A newer revision is available.", 422: "The server rejected the submitted values.",
      428: "The server requires a current revision precondition.",
    };
    return (hints[e.status] ?? "Request failed.") + " (" + e.message + ")";
  }
  return e instanceof Error ? e.message : String(e);
}
function canonical(doc: TimelineV1) {
  return JSON.stringify(doc, (_, v) => v && typeof v === "object" && !Array.isArray(v)
    ? Object.fromEntries(Object.keys(v).sort().map(k => [k, v[k]])) : v);
}

export class EditingSession {
  base: Revision;
  doc: TimelineV1;
  history = new EditHistory();
  status = "Saved";
  notice = "";
  conflict?: Revision;
  frozen?: FrozenSave;
  busy = false;
  private saving?: Promise<void>;
  pendingRender?: RenderRequest;
  paused = false;
  private timer?: ReturnType<typeof setTimeout>;
  private listeners = new Set<() => void>();
  private active = true;
  private change = 0;
  editGeneration = 0;
  token: string;
  constructor(base: Revision, token: string) { this.base = base; this.doc = base.doc; this.token = token; }
  subscribe = (listener: () => void) => { this.listeners.add(listener); return () => {this.listeners.delete(listener)}; };
  snapshot = () => this.change;
  notify() { this.change++; this.listeners.forEach(fn => fn()); }
  get dirty() { return canonical(this.doc) !== canonical(this.base.doc); }
  get pending() { return this.dirty || !!this.frozen || this.busy; }
  dispose() { this.active = false; clearTimeout(this.timer); }
  private schedule() {
    clearTimeout(this.timer);
    if (!this.paused && !this.busy && this.dirty && this.active) this.timer = setTimeout(() => void this.save(), 750);
  }
  private changed() {
    if (!this.busy && !this.paused) this.status = this.dirty ? "Dirty" : "Saved";
    this.schedule();
    this.notify();
  }
  edit(cmd: Command) {
    if (this.frozen?.restore) return false;
    try {
      const result = apply(this.doc, cmd);
      if (JSON.stringify(result.doc) !== JSON.stringify(this.doc)) {
        this.editGeneration++;
        this.history.push(this.doc);
        this.doc = result.doc;
      }
      this.notice = result.warning;
      this.changed();
      return true;
    } catch (e) { this.notice = explain(e); this.notify(); return false; }
  }
  step(redo: boolean) {
    if (this.frozen?.restore) return;
    const next = this.history.step(this.doc, redo);
    if (next) { this.editGeneration++; this.doc = reconcile(this.base.doc, next); this.notice = ""; this.changed(); }
  }
  // Retry the same save packet, or await the autosave already in flight. Bind export
  // to the content the user requested, even if an older autosave acknowledges first.
  revisionForExport() { return this.savedRevision("exporting"); }
  async savedRevision(action: "exporting" | "reviewing an instruction") {
    const intended = this.doc;
    if (action === "exporting" && !intended.sequence.length) throw new Error("Add a clip before exporting.");
    for (let attempt = 0; attempt <= 2; attempt++) {
      if (!this.active) throw new Error("This project is closed.");
      if (this.conflict) throw new Error("Resolve the revision conflict before " + action + ".");
      if (!this.busy && !this.frozen &&
          canonical(reconcile(this.base.doc, intended)) === canonical(this.base.doc)) return this.base.doc.revision;
      if (!this.busy && !this.frozen &&
          canonical(reconcile(this.base.doc, intended)) !== canonical(this.doc)) {
        throw new Error("The timeline changed before its save completed. Retry with the current edit.");
      }
      if (attempt === 2) break;
      await this.save();
      if (this.paused && !this.conflict) throw new Error(this.notice || "Resolve the save error before " + action + ".");
    }
    throw new Error("The intended revision has not been acknowledged. Save your edit and retry.");
  }
  save(restore?: number): Promise<void> {
    if (this.saving) return this.saving;
    this.saving = this.write(restore).finally(() => { this.saving = undefined; });
    return this.saving;
  }
  private async write(restore?: number) {
    if (this.busy || this.conflict || (!this.pending && !restore)) return;
    if (restore && this.pending) { this.notice = "Save local edits before restoring a revision."; this.notify(); return; }
    clearTimeout(this.timer);
    const {workspace_id:w, project_id:p} = this.base.doc;
    const packet = this.frozen ?? { key:crypto.randomUUID(), etag:this.base.etag,
      body:restore ? "{}" : JSON.stringify(this.doc), restore };
    this.frozen = packet;
    if (this.paused) this.notice = "";
    this.busy = true; this.paused = false; this.status = "Saving"; this.notify();
    try {
      const accepted = await writeTimeline(w,p,this.token,packet);
      // An idempotent replay may return a revision that another client has since superseded.
      const head = await getTimeline(w,p);
      if (!this.active) return;
      this.frozen = undefined;
      if (packet.restore) {
        this.doc = accepted.doc;
        this.history = new EditHistory();
      } else this.doc = reconcile(accepted.doc, this.doc);
      this.base = accepted;
      if (head.etag !== accepted.etag) this.onConflict(head);
      else this.status = this.dirty ? "Dirty" : "Saved";
    } catch (e) {
      if (!this.active) return;
      this.paused = true; this.status = "Save error"; this.notice = explain(e);
      if (e instanceof ApiError && e.status === 412) {
        try { this.onConflict(await getTimeline(w,p)); this.frozen = undefined; }
        catch (readError) { this.notice = explain(readError); }
      } else if (e instanceof ApiError && [403,404,409,422,428].includes(e.status)) this.frozen = undefined;
      // Transport/5xx and expired-session failures retain original body, key and ETag.
    } finally {
      this.busy = false;
      if (this.active) { this.schedule(); this.notify(); }
    }
  }
  openPublished(head: Revision) {
    if (!this.active || head.doc.revision < this.base.doc.revision) return;
    if (this.pending || this.conflict) this.onConflict(head);
    else {
      this.base=head; this.doc=head.doc; this.history=new EditHistory();
      this.status="Saved"; this.notice=""; this.paused=false;
    }
    this.notify();
  }
  private onConflict(head: Revision) {
    this.conflict = head; this.paused = true; this.status = "Conflict";
    this.notice = "Server revision " + head.doc.revision + " is newer. Review both versions before continuing.";
  }
  resolve(keepLocal: boolean) {
    if (!this.conflict) return;
    this.base = this.conflict;
    this.doc = keepLocal ? reconcile(this.base.doc, this.doc) : this.base.doc;
    this.conflict = undefined; this.frozen = undefined; this.paused = false;
    this.history = new EditHistory(); this.notice = ""; this.changed();
  }
}
