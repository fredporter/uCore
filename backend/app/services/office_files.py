"""File families shared by the editor and workspace index."""

SHEETS = {".xls", ".xlsx", ".xlsm", ".ods", ".csv", ".tsv", ".numbers", ".gsheet", ".sheets"}
DOCS = {".doc", ".docx", ".odt", ".rtf", ".gdoc", ".pages", ".notes", ".list", ".lists", ".md", ".txt"}
SLIDES = {".ppt", ".pptx", ".pps", ".ppsx", ".ppx", ".odp", ".key", ".gslides", ".slides"}
EXTERNAL_ONLY = (SHEETS | DOCS | SLIDES) - {".md", ".txt", ".notes", ".list", ".lists"}
MAX_OFFICE_BYTES = 5_000_000
