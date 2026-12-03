/** Shared document-reader shapes used by the drawer and library reading queues. */

export interface ReaderListingItem {
  name: string;
  path: string;
  is_dir: boolean;
}

export interface ReaderDocument {
  title: string;
  content: string;
  source: string;
  path: string;
  listing?: ReaderListingItem[];
  format?: "prose" | "code";
  language?: string;
}

export interface ReaderReference {
  title?: string;
  name: string;
  source?: string;
  path: string;
}
