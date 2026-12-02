/**
 * Software Library — the types and the one piece of behaviour worth testing.
 *
 * The panel that renders this is `SoftwareLibraryPanel.vue`; keeping the filter and the
 * preview clamp here means the surface does not have to be mounted to check them.
 */

export interface SoftwareTitle {
  id: string;
  title: string;
  summary: string;
  year: number;
  platform: string;
  status: "research" | "configured" | "verified" | "enhanced" | "release";
  treatment: "authentic" | "enhanced" | "adapted";
  runtime: string;
  entry: string;
  evidence?: string;
  mediaPolicy: string;
  lensCoverage: string;
  skins: string[];
  controls: string[];
  available: boolean;
  launchable: boolean;
  launchBlockedReason?: string | null;
}

export interface SoftwareTextAsset {
  path: string;
  available: boolean;
  text?: string;
  bytes?: number;
  reason?: string;
}

export interface SoftwareTitleDetail {
  format: "ucode-library-title/1";
  title: SoftwareTitle;
  source: SoftwareTextAsset | null;
  learning: SoftwareTextAsset[];
  evidence: null | { edition?: string; engine?: string; licence?: string; entrySha256?: string };
  media: {
    policy: string;
    state: string;
    edition?: string;
    acceptedExtensions?: string[];
    checksums?: string[];
    licenceNotice?: string;
    nextStep?: string;
  };
}

export interface LibraryFilter {
  search: string;
  status: string;
}

/**
 * The filtered catalogue. `launchable` is a pseudo-status rather than a stored one, which
 * is why it is checked before the exact match — a launchable title still reports the
 * status it was curated with.
 */
export function filterSoftwareTitles(
  titles: readonly SoftwareTitle[],
  filter: LibraryFilter,
): SoftwareTitle[] {
  const query = filter.search.trim().toLocaleLowerCase();
  return titles.filter((title) => {
    const statusMatches =
      filter.status === "all" ||
      (filter.status === "launchable" && title.launchable) ||
      title.status === filter.status;
    if (!statusMatches) return false;
    if (!query) return true;
    return [title.title, title.summary, title.platform, title.treatment, title.runtime]
      .join(" ")
      .toLocaleLowerCase()
      .includes(query);
  });
}

/** Where the source preview stops; a capsule's source can be megabytes. */
export const SOURCE_PREVIEW_LIMIT = 20_000;

export function previewSource(text: string, limit = SOURCE_PREVIEW_LIMIT): string {
  return text.length > limit ? `${text.slice(0, limit)}\n… preview truncated` : text;
}
