/**
 * Reading material for one Software Library resource.
 *
 * The Library record already carries the source, learning notes and evidence as
 * text. This module turns them into an ordered queue for the shared reader
 * drawer, so the panel does not have to know how a document is presented.
 */
import type { ReaderDocument, ReaderReference } from "../../skills/molecules/readerDocument";
import type { SoftwareTextAsset, SoftwareTitleDetail } from "./softwareLibrary";

export interface LibraryReadingDoc extends ReaderDocument {
  key: string;
}

function documentTitle(path: string): string {
  const name = path.split("/").pop() || path;
  return name
    .replace(/\.(md|txt|json)$/i, "")
    .replace(/[-_]+/g, " ")
    .replace(/\b\w/g, (letter) => letter.toUpperCase());
}

function textAsset(
  asset: SoftwareTextAsset | null | undefined,
  title: string,
  format: ReaderDocument["format"],
  language?: string,
): LibraryReadingDoc | null {
  if (!asset?.available || !asset.text) return null;
  return {
    key: asset.path,
    title,
    content: asset.text,
    source: "ucode-library",
    path: asset.path,
    format,
    language,
  };
}

/**
 * Learning notes first, then the capsule source, then compatibility evidence.
 * A title with none of them returns an empty queue rather than a placeholder.
 */
export function buildLibraryReadingQueue(
  detail: SoftwareTitleDetail | null,
): LibraryReadingDoc[] {
  if (!detail) return [];
  const title = detail.title.title;
  const documents: LibraryReadingDoc[] = [];

  for (const asset of detail.learning) {
    const document = textAsset(
      asset,
      `${title} · ${documentTitle(asset.path)}`,
      "prose",
    );
    if (document) documents.push(document);
  }

  const source = textAsset(detail.source, `${title} · Source`, "code", "basic");
  if (source) documents.push(source);

  if (detail.evidence) {
    documents.push({
      key: "compatibility-evidence",
      title: `${title} · Compatibility evidence`,
      content: JSON.stringify(detail.evidence, null, 2),
      source: "ucode-library",
      path: "evidence/compatibility.json",
      format: "code",
      language: "json",
    });
  }

  return documents;
}

/** Queue references for the drawer's previous/next controls. */
export function buildLibraryReadingReferences(
  documents: readonly LibraryReadingDoc[],
): ReaderReference[] {
  return documents.map((document) => ({
    title: document.title,
    name: document.title,
    source: document.source,
    path: document.path,
  }));
}
