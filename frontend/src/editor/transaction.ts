// Closed wire commands. Local transformations delegate to the Studio engine.
import contract from "../../../contracts/edit-commands-v1/schema.json" with {type:"json"};
import { apply, duration } from "./commands";
import type { Audio, CaptionV1, MediaRef, TimelineV1 } from "../timelineV1";
import type { Command } from "./commands";

type Target = {id: string};
type Cue = Omit<CaptionV1, "origin">;
export type EditCommand =
  | ({type:"AddClip"; asset_id:string; at:number; src_in:number; src_out:number} & Target)
  | ({type:"DeleteClip" | "RemoveCaption"} & Target)
  | ({type:"TrimClip"; src_in:number; src_out:number} & Target)
  | ({type:"SplitClip"; frame:number; new_id:string} & Target)
  | ({type:"ReorderClip"; to:number} & Target)
  | ({type:"ReplaceClip"; asset_id:string; src_in:number} & Target)
  | ({type:"SetClipGain"; gain_milli:number} & Target)
  | ({type:"SetClipMute"; mute:boolean} & Target)
  | ({type:"AddCaption" | "UpdateCaption"} & Cue)
  | ({type:"SetMusic"; asset_id:string; src_in:number} & Audio)
  | {type:"SetMusicGain"; gain_milli:number}
  | {type:"SetMusicMute"; mute:boolean}
  | {type:"RemoveMusic"};
export type Selection = {kind:"clip" | "caption"; id:string} | {kind:"music"} | {kind:"range"; start:number; end:number};
export interface EditTransaction {
  contract_version:1;
  base_revision:number;
  operation_id:string;
  commands:EditCommand[];
  selection?:Selection | null;
  proposal_ref?:string | null;
}

type FieldSchema = {
  anyOf?:unknown[]; type?:string; const?:unknown; enum?:unknown[]; minimum?:number; maximum?:number;
  pattern?:string; maxLength?:number;
};
type ObjectSchema = {properties:Record<string, FieldSchema>; required:string[]};
const definitions:Record<string,ObjectSchema> = contract.$defs;
function check(ok:unknown, reason:string): asserts ok {
  if (!ok) throw new Error(reason);
}

// Read the closed scalar object shapes directly from the checked-in wire schema.
function fields(value:unknown, schema:ObjectSchema, nested:string[] = []) {
  check(value && typeof value === "object" && !Array.isArray(value), "Expected an object");
  const obj = value as Record<string,unknown>;
  for (const key of schema.required) check(Object.hasOwn(obj,key), "Missing " + key);
  for (const [key,v] of Object.entries(obj)) {
    check(Object.hasOwn(schema.properties,key), "Unexpected field " + key);
    if (nested.includes(key)) continue;
    const f = schema.properties[key];
    if ("const" in f) check(v === f.const, "Invalid " + key);
    if (f.enum) check(f.enum.includes(v), "Invalid " + key);
    if (f.type === "integer") check(typeof v === "number" && Number.isSafeInteger(v)
      && v >= f.minimum! && v <= f.maximum!, "Invalid integer " + key);
    if (f.type === "boolean") check(typeof v === "boolean", "Invalid boolean " + key);
    if (f.type === "string") check(typeof v === "string" && (!f.pattern || new RegExp(f.pattern).test(v))
      && (!f.maxLength || [...v].length <= f.maxLength), "Invalid string " + key);
  }
}

export function parseTransaction(value:unknown):EditTransaction {
  fields(value, contract, ["selection","commands","proposal_ref"]);
  const tx = value as EditTransaction;
  check(Array.isArray(tx.commands) && tx.commands.length >= 1 && tx.commands.length <= 64, "Invalid command count");
  for (const command of tx.commands) {
    const mapping = contract.properties.commands.items.discriminator.mapping;
    check(command && Object.hasOwn(mapping, command.type), "Unsupported command");
    fields(command, definitions[command.type]);
  }
  if (tx.selection != null) {
    const kinds = contract.properties.selection.anyOf[0].discriminator!.mapping;
    check(Object.hasOwn(kinds,tx.selection.kind), "Invalid selection");
    fields(tx.selection, definitions[kinds[tx.selection.kind].split("/").pop()!]);
  }
  if (tx.proposal_ref != null) check(typeof tx.proposal_ref === "string" && /^[0-9a-f]{64}$/.test(tx.proposal_ref), "Invalid proposal reference");
  check(new TextEncoder().encode(JSON.stringify(tx)).length <= 65536, "Transaction exceeds 64 KiB");
  return tx;
}

function local(doc:TimelineV1, cmd:EditCommand, registry:MediaRef[]):Command {
  const asset = (id:string) => {
    const a = registry.find(a => a.id === id);
    check(a, "Unknown asset");
    return a;
  };
  switch (cmd.type) {
    case "AddClip": return {type:"add", id:cmd.id, asset:asset(cmd.asset_id), at:cmd.at, first:cmd.src_in, last:cmd.src_out};
    case "DeleteClip": return {type:"delete",id:cmd.id};
    case "TrimClip": return {type:"trim",id:cmd.id,first:cmd.src_in,last:cmd.src_out};
    case "SplitClip": return {type:"split",id:cmd.id,frame:cmd.frame,newId:cmd.new_id};
    case "ReorderClip": return {type:"move",id:cmd.id,to:cmd.to};
    case "ReplaceClip": return {type:"replace",id:cmd.id,asset:asset(cmd.asset_id),first:cmd.src_in};
    case "SetClipGain": case "SetClipMute": {
      const s = doc.sequence.find(s=>s.id===cmd.id);
      check(s, "Unknown clip");
      const value = {...s.audio};
      if (cmd.type === "SetClipGain") value.gain_milli = cmd.gain_milli;
      else value.mute = cmd.mute;
      return {type:"audio",id:cmd.id,value};
    }
    case "AddCaption": case "UpdateCaption": {
      const {type,...cue} = cmd;
      check(doc.captions.some(c=>c.id===cmd.id) === (type==="UpdateCaption"), "Caption identity mismatch");
      return {type:"caption",value:{...cue,origin:"manual"}};
    }
    case "RemoveCaption": return {type:"removeCaption",id:cmd.id};
    case "SetMusic": return {type:"music",asset:asset(cmd.asset_id),first:cmd.src_in,audio:{gain_milli:cmd.gain_milli,mute:cmd.mute}};
    case "RemoveMusic": return {type:"music",asset:null,first:0,audio:{gain_milli:1000,mute:false}};
    case "SetMusicGain": case "SetMusicMute": {
      const m = doc.music;
      check(m, "Music required");
      return {type:"music",asset:asset(m.asset_id),first:m.src_in,
        audio:{gain_milli:cmd.type==="SetMusicGain"?cmd.gain_milli:m.gain_milli, mute:cmd.type==="SetMusicMute"?cmd.mute:m.mute}};
    }
  }
}

function within(doc:TimelineV1, cmd:EditCommand, s:Selection) {
  switch (s.kind) {
    case "music": return ["SetMusic","RemoveMusic","SetMusicGain","SetMusicMute"].includes(cmd.type);
    case "clip": return "id" in cmd && cmd.id===s.id && ["DeleteClip","TrimClip","SplitClip","ReplaceClip","SetClipGain","SetClipMute"].includes(cmd.type);
    case "caption": return (cmd.type==="UpdateCaption" || cmd.type==="RemoveCaption") && cmd.id===s.id;
    case "range": {
      if (s.start>=s.end || s.end>duration(doc)) return false;
      const cue = cmd.type==="UpdateCaption" || cmd.type==="RemoveCaption";
      if (!cue && cmd.type!=="SetClipGain" && cmd.type!=="SetClipMute") return false;
      const item = (cue?doc.captions:doc.sequence).find(i=>i.id===cmd.id);
      return item && s.start<=item.start && item.end<=s.end
        && (cmd.type!=="UpdateCaption" || (s.start<=cmd.start && cmd.end<=s.end));
    }
  }
}

export function evaluateTransaction(base:TimelineV1, value:unknown, registry:MediaRef[]) {
  const tx = parseTransaction(value);
  check(base.revision===tx.base_revision, "Base revision mismatch");
  for (const ref of base.assets) {
    const found = registry.find(a=>a.id===ref.id);
    check(found && (Object.keys(ref) as (keyof MediaRef)[]).every(k=>ref[k]===found[k]), "Asset metadata mismatch");
  }
  let doc = base;
  for (const cmd of tx.commands) {
    if (tx.selection) check(within(doc,cmd,tx.selection), "Outside selection");
    const result = apply(doc,local(doc,cmd,registry));
    check(!tx.selection || !result.warning, "Caption outside selection");
    doc = result.doc;
  }
  return doc;
}
