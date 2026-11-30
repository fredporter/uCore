"""Explicit exchange with a host-managed cloud folder."""

import hashlib
import json
import re
from pathlib import Path
from tempfile import TemporaryDirectory

from .office_files import DOCS, MAX_OFFICE_BYTES, SHEETS, SLIDES
from .office_import import convert_office, to_marp
from .workspace_files import _root


def _read(path):
    with path.open("rb") as stream:
        value = stream.read(MAX_OFFICE_BYTES + 1)
    if len(value) > MAX_OFFICE_BYTES:
        raise ValueError("Choose a file under 5 MB")
    return value


def _digest(value):
    return hashlib.sha256(value).hexdigest()


def _cloud_path(root, relative):
    path = Path(relative)
    if path.is_absolute() or not path.parts or any(part.startswith(".") for part in path.parts):
        raise ValueError("Enter a visible path relative to the synced folder")
    result = root / path
    if result.resolve() != result:
        raise ValueError("Choose a file without symbolic links")
    return result


def _markdown(converter, source, content):
    ext = source.suffix.lower()
    if ext in SLIDES - {".gslides", ".slides"}:
        if ext not in {".pptx", ".ppsx", ".ppx"}:
            content = convert_office(converter, source.name, content, "pptx")
        return to_marp(content), "Document.marp.md"
    if ext in SHEETS - {".gsheet", ".sheets"}:
        if ext not in {".csv", ".tsv"}:
            content = convert_office(converter, source.name, content, "csv")
        text = content.decode("utf-8-sig")
        fence = "`" * max(3, max((len(part) for part in re.findall(r"`+", text)), default=0) + 1)
        return f"{fence}{'tsv' if ext == '.tsv' else 'csv'}\n{text.rstrip()}\n{fence}\n", "Document.md"
    if ext in DOCS - {".gdoc"}:
        if ext not in {".md", ".txt", ".notes", ".list", ".lists"}:
            content = convert_office(converter, source.name, content, "txt")
        return content.decode("utf-8-sig"), "Document.md"
    raise ValueError("Export the cloud document to Markdown, Word, Excel, CSV or PowerPoint first")


def exchange(root, provider, owner, relative, action, converter):
    source = _cloud_path(root, relative)
    if not source.is_file():
        raise ValueError("Download the source file to the synced folder first")
    content = _read(source)
    source_hash = _digest(content)
    owner_key = _digest(owner.encode())[:16]
    link_key = _digest((str(root) + "\0" + str(source.relative_to(root))).encode())[:16]
    vault = _root("user")
    archive = _cloud_path(vault, f"Cloud Archive/{provider}/{owner_key}/{source.stem}-{link_key}/{source_hash[:16]}")
    receipt = archive / "Link.json"
    filename = "Document.marp.md" if source.suffix.lower() in SLIDES else "Document.md"
    manifest = {"source": str(source.relative_to(root)), "sha256": source_hash, "document": filename}
    candidate = archive / filename
    if action == "intake" and not archive.exists():
        markdown, filename = _markdown(converter, source, content)
        archive.parent.mkdir(parents=True, exist_ok=True)
        with TemporaryDirectory(prefix=".intake-", dir=archive.parent) as staging:
            staged = Path(staging) / "revision"
            original = staged / "Originals" / source.name
            original.parent.mkdir(parents=True)
            original.write_bytes(content)
            (staged / filename).write_text(markdown, encoding="utf-8")
            (staged / "Link.json").write_text(json.dumps(manifest, ensure_ascii=False, indent=2), encoding="utf-8")
            staged.rename(archive)
    if not receipt.is_file() or receipt.is_symlink() or json.loads(_read(receipt)) != manifest:
        raise ValueError("Intake the current source version before publishing")
    if not candidate.is_file() or candidate.is_symlink():
        raise ValueError("The linked Markdown document is unavailable")
    if action == "intake":
        return {"path": "/" + candidate.relative_to(vault).as_posix()}
    markdown = _read(candidate)
    companion = source.with_name(f"{source.name}.{_digest(markdown)[:16]}.ucore.md")
    if companion.is_symlink():
        raise ValueError("The Markdown companion cannot be a symbolic link")
    try:
        with companion.open("xb") as stream:
            stream.write(markdown)
    except FileExistsError:
        if _read(companion) != markdown:
            raise ValueError("The Markdown companion already has different contents")
    return {"companion": str(companion.relative_to(root)), "state": "written_to_local_folder"}
