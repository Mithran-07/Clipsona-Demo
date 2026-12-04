// Executed by Node's TypeScript loader. Exercise the frame coordinates a consumer reads.
import type { TimelineV1 } from "../src/timelineV1";

export function roundTrip(doc: TimelineV1): string {
  let cursor = 0;
  for (const segment of doc.sequence) {
    const asset = doc.assets.find(a => a.id === segment.asset_id);
    if (!asset || segment.src_out > asset.frame_count || segment.src_out <= segment.src_in)
      throw new Error("invalid source range");
    if (segment.start !== cursor) throw new Error("noncontiguous sequence");
    cursor += segment.src_out - segment.src_in;
    if (segment.end !== cursor) throw new Error("incorrect end frame");
  }
  return JSON.stringify(doc);
}
