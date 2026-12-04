import type { MediaRef, TimelineV1 } from "./timelineV1";

export type Session = {
  user: { id: string; display_name: string };
  csrf_token: string;
  expires_at: string;
};
export type Project = {
  id: string;
  name: string;
  workspace_id: string;
  head_revision: number;
};
type Upload = { asset: MediaRef; preview_url: string };
type AssetPage = { items: MediaRef[]; next_cursor: string | null };

export class ApiError extends Error {
  readonly status: number;
  readonly detail?: string;

  constructor(status: number, message: string, detail?: string) {
    super(message);
    this.status = status;
    this.detail = detail;
  }
}

async function raw(url: string, init: RequestInit = {}) {
  const response = await fetch(url, { ...init, credentials: "same-origin", cache: "no-store" });
  if (!response.ok) {
    const body = await response.json().catch(() => ({}));
    throw new ApiError(response.status, body.error?.code ?? String(response.status), body.error?.fields?.detail);
  }
  return response;
}

async function request<T>(url: string, init: RequestInit = {}): Promise<T> {
  const response = await raw(url, init);
  return response.status === 204 ? undefined as T : response.json();
}

const sessionURL = "/api/v2/session";
const projects = (workspace: string) => "/api/v2/workspaces/" + encodeURIComponent(workspace) + "/projects";
const assets = (workspace: string, project: string) => projects(workspace) + "/" + encodeURIComponent(project) + "/assets";

export function pair(code: string) {
  return request<Session>(sessionURL, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ code }),
  });
}

export const recoverSession = () => request<Session>(sessionURL);

export function logout(csrf: string) {
  return request<void>(sessionURL, { method: "DELETE", headers: { "X-CSRF-Token": csrf } });
}

export function createProject(workspace: string, name: string, csrf: string, key: string) {
  return request<Project>(projects(workspace), {
    method: "POST",
    headers: { "X-CSRF-Token": csrf, "Idempotency-Key": key, "Content-Type": "application/json" },
    body: JSON.stringify({ name, mode: "manual" }),
  });
}

export function previewURL(workspace: string, project: string, asset: string) {
  return assets(workspace, project) + "/" + encodeURIComponent(asset) + "/content?variant=proxy";
}

export async function listAssets(workspace: string, project: string): Promise<MediaRef[]> {
  const result: MediaRef[] = [];
  let cursor: string | null = null;
  do {
    const query = cursor ? "?cursor=" + encodeURIComponent(cursor) : "";
    const page: AssetPage = await request(assets(workspace, project) + query);
    result.push(...page.items);
    cursor = page.next_cursor;
  } while (cursor);
  return result;
}

export function uploadAsset(
  workspace: string, project: string, file: File, kind: MediaRef["kind"],
  rights: boolean, csrf: string, key: string,
) {
  const form = new FormData();
  form.set("file", file);
  form.set("kind", kind);
  form.set("rights_confirmed", String(rights));
  return request<Upload>(assets(workspace, project), {
    method: "POST",
    headers: { "Idempotency-Key": key, "X-CSRF-Token": csrf },
    body: form,
  });
}

export type Workspace = { id: string; name: string; role: string };
export type Version = { revision: number; parent_revision: number | null; source: string; created_at: string };
export type Revision = { doc: TimelineV1; etag: string };
async function pages<T>(url: string): Promise<T[]> {
  const result: T[] = [];
  let cursor: string | null = null;
  do {
    const page: {items:T[]; next_cursor:string|null} = await request(url + (cursor ? "?cursor=" + encodeURIComponent(cursor) : ""));
    result.push(...page.items);
    cursor = page.next_cursor;
  } while (cursor);
  return result;
}
export const listWorkspaces = () => pages<Workspace>("/api/v2/workspaces");
export const listProjects = (w: string) => pages<Project>(projects(w));
const projectURL = (w: string, p: string) => projects(w) + "/" + encodeURIComponent(p);
export const listVersions = (w: string, p: string) => pages<Version>(projectURL(w,p) + "/versions");
async function revision(url: string, init?: RequestInit): Promise<Revision> {
  const response = await raw(url, init);
  const doc: TimelineV1 = await response.json();
  const etag = response.headers.get("ETag");
  if (etag !== '"rev-' + doc.revision + '"') throw new Error("Missing or invalid revision ETag.");
  return {doc, etag};
}
export function getTimeline(w: string, p: string, version?: number) {
  return revision(projectURL(w,p) + (version === undefined ? "/timeline" : "/versions/" + version));
}
export type FrozenSave = { key: string; etag: string; body: string; restore?: number };
export function writeTimeline(w: string, p: string, csrf: string, save: FrozenSave) {
  const path = save.restore ? "/versions/" + save.restore + "/restore" : "/timeline";
  return revision(projectURL(w,p) + path, {
    method: save.restore ? "POST" : "PUT", body: save.body,
    headers: { "Content-Type":"application/json", "Idempotency-Key":save.key, "If-Match":save.etag, "X-CSRF-Token":csrf },
  });
}

export type RenderJob = {
  id: string; workspace_id: string; project_id: string; revision: number;
  timeline_digest: string; state: "queued" | "running" | "completed" | "failed";
  created_at: string; started_at: string | null; finished_at: string | null;
  error_code: string | null; content_url: string | null;
  output: null | {
    width: number; height: number; fps: number; frames: number; duration_seconds: number;
    video_codec: string; audio_codec: string; sample_rate: number; size_bytes: number; sha256: string;
  };
};
export type RenderRequest = { revision: number; key: string };
const rendersURL = (w: string, p: string) => projectURL(w,p) + "/renders";
export const listRenders = (w: string, p: string) => pages<RenderJob>(rendersURL(w,p));
export const getRender = (w: string, p: string, id: string) =>
  request<RenderJob>(rendersURL(w,p) + "/" + encodeURIComponent(id));
export function createRender(w: string, p: string, csrf: string, packet: RenderRequest) {
  return request<RenderJob>(rendersURL(w,p), {
    method: "POST", body: JSON.stringify({revision: packet.revision}),
    headers: {"Content-Type":"application/json", "Idempotency-Key":packet.key, "X-CSRF-Token":csrf},
  });
}

export type AnalysisJob = {id:string; state:"queued"|"running"|"completed"|"failed"; stage:string; error_code:string|null};
const analyses = (w:string,p:string) => projectURL(w,p)+"/analyses";
export const previousAnalyses = (w:string,p:string) => pages<AnalysisJob>(analyses(w,p));
export const analysisStatus = (w:string,p:string,id:string) => request<AnalysisJob>(analyses(w,p)+"/"+id);
export const analysisBundle = (w:string,p:string,id:string) =>
  request<import("./analysisV1").AnalysisBundle>(analyses(w,p)+"/"+id+"/bundle");
export function startAnalysis(w:string,p:string,token:string,key:string,selection:import("./analysisV1").Selection) {
  return request<AnalysisJob>(analyses(w,p),{method:"POST",headers:{"Content-Type":"application/json",
    "X-CSRF-Token":token,"Idempotency-Key":key},body:JSON.stringify(selection)});
}

export async function firstCut(w:string,p:string,csrf:string,base:Revision,id:string,bundle:string,
                               preferences:import("./firstCutV1").Preferences) {
  return request<import("./firstCutV1").Proposal>(projectURL(w,p)+"/first-cuts",{
    method:"POST",headers:{"Content-Type":"application/json","X-CSRF-Token":csrf,"Idempotency-Key":crypto.randomUUID(),"If-Match":base.etag},
    body:JSON.stringify({base_revision:base.doc.revision,analysis_id:id,bundle_id:bundle,preferences})
  });
}
export const discardFirstCut=(w:string,p:string,csrf:string,id:string)=>
  request<{discarded:boolean}>(projectURL(w,p)+"/first-cuts/"+id,{method:"DELETE",
    headers:{"X-CSRF-Token":csrf,"Idempotency-Key":crypto.randomUUID()}});
export const approveFirstCut=(w:string,p:string,csrf:string,id:string,base:number,key:string)=>
  revision(projectURL(w,p)+"/first-cuts/"+id+"/approve",{method:"POST",
    headers:{"Content-Type":"application/json","X-CSRF-Token":csrf,"Idempotency-Key":key,"If-Match":'"rev-'+base+'"'},body:"{}"});

export type AssistantTarget = {kind:"clip"|"caption"|"music"; id:string};
type Change<T> = {before:T; after:T};
export type AssistantDelta = Change<Record<string, string|number|boolean>|null>;
export type AssistantProposal = {
  contract_version:1; proposal_id:string; workspace_id:string; project_id:string; base_revision:number;
  instruction:string; origin:"deterministic"|"mocked"; expires_at:string;
  intent:{target:AssistantTarget; operation:{type:"mute"; mute:boolean}|{type:"volume"; gain_milli:number}|
    {type:"trim"; edge:"beginning"|"end"; frames:number}|{type:"caption_text"; text:string}};
  commands:import("./editor/transaction").EditCommand[]; warnings:string[]; unsupported:string[];
  diff:{duration:Change<number>; positions:Record<string,AssistantDelta>; source_ranges:Record<string,AssistantDelta>;
    clip_audio:Record<string,AssistantDelta>; captions:Record<string,AssistantDelta>; music:AssistantDelta|null};
};

const assistantURL = (w:string,p:string) => projectURL(w,p)+"/assistant/proposals";
const reviewHeaders = (csrf:string,key:string,base:number) => ({
  "Content-Type":"application/json","X-CSRF-Token":csrf,"Idempotency-Key":key,"If-Match":'"rev-'+base+'"'
});
export function proposeInstruction(w:string,p:string,csrf:string,base:number,instruction:string,target:AssistantTarget|null) {
  return request<AssistantProposal>(assistantURL(w,p),{method:"POST",headers:reviewHeaders(csrf,crypto.randomUUID(),base),
    body:JSON.stringify({base_revision:base,instruction,target})});
}
export function approveInstruction(proposal:AssistantProposal,csrf:string,key:string) {
  return revision(assistantURL(proposal.workspace_id,proposal.project_id)+"/"+proposal.proposal_id+"/approve",
    {method:"POST",headers:reviewHeaders(csrf,key,proposal.base_revision),body:"{}"});
}
export function discardInstruction(proposal:AssistantProposal,csrf:string) {
  return request<{discarded:boolean}>(assistantURL(proposal.workspace_id,proposal.project_id)+"/"+proposal.proposal_id,
    {method:"DELETE",headers:{"X-CSRF-Token":csrf,"Idempotency-Key":crypto.randomUUID()}});
}
