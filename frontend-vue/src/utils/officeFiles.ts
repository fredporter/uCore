const sheets = new Set("xls xlsx xlsm ods csv tsv numbers gsheet sheets".split(" "));
const slides = new Set("ppt pptx pps ppsx ppx odp key gslides slides".split(" "));
const externalDocs = new Set("doc docx odt rtf gdoc pages".split(" "));
const nativeDocs = new Set("notes list lists md txt".split(" "));

export function officeEditor(filename: string, external = false) {
  const extension = filename.split(".").at(-1)?.toLowerCase() || "";
  if (sheets.has(extension)) return "spreadsheets";
  if (slides.has(extension)) return "presentation";
  if (externalDocs.has(extension) || (external && nativeDocs.has(extension))) return "document";
  return null;
}
