/**
 * NMS (Northern Ireland) Ceefax archive reference pages for the teletext
 * reader, built from the captured feed metadata in
 * docs/references/nms-ceefax-feed.json.
 *
 * uCore-owned reference data, not canonical GridCore. (Phase A relocation
 * from grid-core/teletext/nms-reference.ts during the canonical migration.)
 */

import type { ReaderTeletextPage } from "@udos/gridcore/teletext";
import feed from "../../../../docs/references/nms-ceefax-feed.json";

export const NMS_INDEX_PAGE = 700;
const labels = ["Main index", "Page 200", "Page 300", "Page 400"];

export const nmsReferenceIndex: ReaderTeletextPage = {
  title: "NMS ARCHIVE",
  colour: 6,
  lines: [
    "  NORTHERN IRELAND FEED",
    `  Snapshot: ${feed.captured_on}`,
    `  TTI files catalogued: ${feed.tti_files.length}`,
    "",
    ...feed.page_samples.map((sample, index) =>
      `  ${NMS_INDEX_PAGE + index + 1}  NMS P${sample.page} ${labels[index]}`),
    "",
    "  100  uCode Teletext index",
  ],
};

export function nmsReferenceDetail(page: number): ReaderTeletextPage | undefined {
  const sample = feed.page_samples[page - NMS_INDEX_PAGE - 1];
  if (!sample) return;
  const links = sample.first_subpage_links.map(link => `P${link}`).join(" ");
  return {
    title: `NMS P${sample.page}`,
    colour: 3,
    lines: [
      "  ARCHIVED TTI METADATA",
      `  Source file: P${sample.page}.tti`,
      "  Region: Northern Ireland",
      `  Subpages: ${sample.subpages.length}`,
      `  Row records: ${sample.rows}`,
      `  First subpage: ${sample.subpages[0]}`,
      "",
      "  First subpage links",
      `  ${links || "None recorded"}`,
      "",
      "  700  NMS archive index",
      "  100  uCode Teletext index",
    ],
  };
}
