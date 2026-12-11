"""Markdown import pipeline for vault/binder ingestion.

Provides a single canonical conversion lane:
any supported input -> markdown -> vault/binder document.
"""
from __future__ import annotations

import hashlib
import json
import re
from dataclasses import dataclass
from datetime import datetime
from html import unescape
from html.parser import HTMLParser
from typing import Any, Callable
from urllib.parse import urlsplit, urlunsplit

import yaml

_INTAKE_FRONTMATTER = re.compile(r"^---[ \t]*\r?\n(.*?)^---[ \t]*(?:\r?\n|$)", re.M | re.S)

_DEFAULT_PORTS = {"http": 80, "https": 443}


def normalize_source_url(url: str) -> str:
    """Canonical URL for source identity: lower scheme/host, drop fragment/default port.

    Mirrors the feed lane's stable identity (``feed:{sha256(...)}``); here the
    web lane uses ``web:{sha256(normalised_url)}``. Query and path case are
    preserved — they can be significant to the origin.
    """
    raw = (url or "").strip()
    if not raw:
        return raw
    try:
        parts = urlsplit(raw)
    except ValueError:
        return raw
    scheme = parts.scheme.lower()
    host = (parts.hostname or "").lower()
    if not scheme or not host:
        return raw
    try:
        port = parts.port
    except ValueError:
        return raw
    userinfo = ""
    if parts.username:
        userinfo = parts.username
        if parts.password:
            userinfo += ":" + parts.password
        userinfo += "@"
    netloc = userinfo + host
    if port and port != _DEFAULT_PORTS.get(scheme):
        netloc += f":{port}"
    path = parts.path or "/"
    return urlunsplit((scheme, netloc, path, parts.query, ""))


def web_source_uid(url: str) -> str:
    """Stable ``web:`` UID derived from the normalised source URL."""
    normalised = normalize_source_url(url)
    return "web:" + hashlib.sha256(normalised.encode("utf-8")).hexdigest()


def payload_sha256(payload: str) -> str:
    """SHA-256 of a captured payload (the source revision for web captures)."""
    return hashlib.sha256((payload or "").encode("utf-8")).hexdigest()


@dataclass(frozen=True)
class ConversionResult:
    markdown: str
    source_format: str
    plugin_id: str


def render_intake_markdown(
    markdown: str,
    metadata: dict[str, Any],
    *,
    source: str,
    source_kind: str,
    captured_at: str,
    payload: str,
    preserve_frontmatter: bool = False,
) -> str:
    """Render one frontmatter block while retaining authored metadata."""
    authored, markdown = _read_frontmatter(markdown) if preserve_frontmatter else ({}, markdown)

    frontmatter = {**metadata, **authored}
    for key in ("binder", "vault_layer"):
        if key in metadata:
            frontmatter[key] = metadata[key]
    stamped = {
        "schema_version": 1,
        "source_kind": source_kind,
        "source": source,
        "captured_at": captured_at,
        "payload_sha256": hashlib.sha256(payload.encode("utf-8")).hexdigest(),
    }
    if authored.get("intake") != stamped:
        # Re-rendering our own output must be byte-stable (K4 exit evidence):
        # restamping identical provenance is not a new revision, so the
        # existing history stands. A changed payload, source, kind or
        # capture time supersedes the old block under previous_intake.
        if "intake" in authored or "previous_intake" in authored:
            frontmatter["previous_intake"] = authored.get("intake", authored.get("previous_intake"))
    elif "previous_intake" in authored:
        frontmatter["previous_intake"] = authored["previous_intake"]
    frontmatter["intake"] = stamped
    front = yaml.safe_dump(frontmatter, sort_keys=False, allow_unicode=True).rstrip()
    body = markdown.rstrip("\n") or "Imported document has no body."
    return f"---\n{front}\n---\n\n{body}\n"


def _read_frontmatter(markdown: str) -> tuple[dict[str, Any], str]:
    if not markdown or markdown.partition("\n")[0].rstrip() != "---":
        return {}, markdown
    match = _INTAKE_FRONTMATTER.match(markdown)
    if not match:
        raise ValueError("Unclosed Markdown frontmatter")
    try:
        parsed = yaml.safe_load(match.group(1))
    except yaml.YAMLError as exc:
        raise ValueError("Invalid Markdown frontmatter") from exc
    if parsed is None:
        parsed = {}
    if not isinstance(parsed, dict):
        raise ValueError("Markdown frontmatter must be a mapping")
    return parsed, markdown[match.end():].lstrip("\r\n")


def check_intake_markdown(markdown: str) -> tuple[str, list[str]]:
    """Check provenance fields without claiming to verify the original payload."""
    try:
        metadata, _ = _read_frontmatter(markdown)
    except ValueError as exc:
        return "invalid", [str(exc)]
    if "intake" not in metadata:
        return "untracked", []
    intake = metadata["intake"]
    if not isinstance(intake, dict):
        return "invalid", ["Intake provenance must be a mapping."]
    issues = []
    if type(intake.get("schema_version")) is not int or intake["schema_version"] != 1:
        issues.append("Unsupported intake schema version.")
    if intake.get("source_kind") not in ("local", "web", "feed"):
        issues.append("Unrecognised source kind.")
    if not isinstance(intake.get("source"), str) or not intake["source"].strip():
        issues.append("Source is missing.")
    captured = intake.get("captured_at")
    try:
        if not isinstance(captured, str) or datetime.fromisoformat(captured).utcoffset() is None:
            raise ValueError
    except ValueError:
        issues.append("Capture time needs an ISO timestamp with a timezone.")
    digest = intake.get("payload_sha256")
    if not isinstance(digest, str) or not re.fullmatch(r"[0-9a-f]{64}", digest):
        issues.append("Payload digest needs a SHA-256 value.")
    return ("invalid" if issues else "complete"), issues


# Licence vocabulary mirrors ``knowledge/editions.py`` (candidate lane permits
# ``unknown``); the parser only recognises declarations the page itself makes.
RELEASE_LICENCE_IDS = frozenset({"CC0-1.0", "public-domain", "CC-BY-4.0"})

_LICENCE_ALIASES: dict[str, str] = {
    "cc0": "CC0-1.0",
    "cc0-1.0": "CC0-1.0",
    "public domain": "public-domain",
    "public-domain": "public-domain",
    "publicdomain": "public-domain",
    "cc-by": "CC-BY-4.0",
    "cc-by-4.0": "CC-BY-4.0",
    "cc by": "CC-BY-4.0",
    "cc-by-sa": "CC-BY-SA-4.0",
    "cc-by-sa-4.0": "CC-BY-SA-4.0",
    "cc-by-nc": "CC-BY-NC-4.0",
    "cc-by-nc-4.0": "CC-BY-NC-4.0",
    "cc-by-nd": "CC-BY-ND-4.0",
    "cc-by-nd-4.0": "CC-BY-ND-4.0",
    "cc-by-nc-sa": "CC-BY-NC-SA-4.0",
    "cc-by-nc-sa-4.0": "CC-BY-NC-SA-4.0",
    "mit": "MIT",
    "apache-2.0": "Apache-2.0",
    "apache2": "Apache-2.0",
    "bsd": "BSD",
    "gpl-3.0": "GPL-3.0",
    "gplv3": "GPL-3.0",
    "lgpl": "LGPL",
}


def classify_licence(raw: str | None) -> tuple[str, str]:
    """Map a page-declared licence to ``(licence, redistribution)``.

    Only the release allow-list earns ``allowed``; anything else the page names
    stays candidate-lane ``unknown`` until K03 verifies the deed. Absent or
    unrecognisable declarations are explicit ``unknown``/``unknown`` — never
    invented permissions.
    """
    text = unescape(raw or "").strip()
    if not text:
        return "unknown", "unknown"
    key = re.sub(r"\s+", " ", text.lower()).strip(" .")
    # ``rel="license"`` hrefs often carry the deed URL; the slug names the licence.
    if "://" in key or "/" in key:
        for fragment, licence in (
            ("public-domain", "public-domain"),
            ("publicdomain", "public-domain"),
            ("cc0", "CC0-1.0"),
            ("by-sa", "CC-BY-SA-4.0"),
            ("by-nc-sa", "CC-BY-NC-SA-4.0"),
            ("by-nc", "CC-BY-NC-4.0"),
            ("by-nd", "CC-BY-ND-4.0"),
            ("by", "CC-BY-4.0"),
        ):
            if fragment in key:
                return licence, "allowed" if licence in RELEASE_LICENCE_IDS else "unknown"
        return "unknown", "unknown"
    licence = _LICENCE_ALIASES.get(key)
    if licence is None:
        licence = _LICENCE_ALIASES.get(key.replace(" ", "-"))
    if licence is None:
        return "unknown", "unknown"
    return licence, "allowed" if licence in RELEASE_LICENCE_IDS else "unknown"


class _HtmlMetadataParser(HTMLParser):
    """Extract declared author/date/licence metadata without inventing facts."""

    _DATE_KEYS = (
        "article:published_time",
        "article:modified_time",
        "date",
        "pubdate",
        "publishdate",
        "dc.date",
        "datepublished",
    )

    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self.author: str | None = None
        self.published: str | None = None
        self.licence: str | None = None
        self.licence_raw: str | None = None

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        values = {str(k).lower(): (v or "") for k, v in attrs}
        name = tag.lower()
        if name == "meta":
            key = (values.get("name") or values.get("property") or "").strip().lower()
            content = unescape(values.get("content") or "").strip()
            if not content:
                return
            if key in ("author", "dc.creator", "creator") and self.author is None:
                self.author = content
            elif key in self._DATE_KEYS and self.published is None:
                self.published = content
            elif key in ("license", "licence", "dc.rights", "rights") and self.licence_raw is None:
                self.licence_raw = content
        elif name == "link":
            rel = (values.get("rel") or "").strip().lower()
            if rel in ("license", "licence") and self.licence_raw is None:
                self.licence_raw = unescape(values.get("href") or "").strip() or None
        elif name == "time" and self.published is None:
            stamp = unescape(values.get("datetime") or "").strip()
            if stamp:
                self.published = stamp


def extract_html_metadata(html: str) -> dict[str, Any]:
    """Declared-only metadata: author/published omitted when undeclared.

    ``licence`` is always present (explicit ``unknown`` when the page declares
    nothing); ``redistribution`` follows the editions candidate lane. Nothing is
    inferred from body text, URLs, or model output.
    """
    parser = _HtmlMetadataParser()
    try:
        parser.feed(html or "")
        parser.close()
    except Exception:
        pass
    metadata: dict[str, Any] = {}
    if parser.author:
        metadata["author"] = parser.author
    if parser.published:
        metadata["published"] = parser.published
    licence, redistribution = classify_licence(parser.licence_raw)
    metadata["licence"] = licence
    metadata["redistribution"] = redistribution
    return metadata


class _HtmlToTextBridge(HTMLParser):
    """Lightweight HTML -> text bridge suitable for markdown imports."""

    _BLOCK_TAGS = {
        "p",
        "div",
        "section",
        "article",
        "header",
        "footer",
        "pre",
        "blockquote",
        "h1",
        "h2",
        "h3",
        "h4",
        "h5",
        "h6",
        "ul",
        "ol",
        "li",
        "table",
        "tr",
    }

    def __init__(self) -> None:
        super().__init__()
        self.parts: list[str] = []
        self._active_link: str | None = None

    def _append(self, text: str) -> None:
        if not text:
            return
        self.parts.append(text)

    def _newline(self) -> None:
        if self.parts and self.parts[-1].endswith("\n"):
            return
        self.parts.append("\n")

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        lowered = tag.lower()
        if lowered == "br":
            self._newline()
            return

        if lowered in self._BLOCK_TAGS:
            self._newline()

        if lowered == "li":
            self._append("- ")

        if lowered == "a":
            href = dict(attrs).get("href")
            self._active_link = href.strip() if href else None

    def handle_endtag(self, tag: str) -> None:
        lowered = tag.lower()
        if lowered == "a" and self._active_link:
            self._append(f" ({self._active_link})")
            self._active_link = None

        if lowered in self._BLOCK_TAGS:
            self._newline()

    def handle_data(self, data: str) -> None:
        text = unescape(data)
        if text:
            self._append(text)

    def to_text(self) -> str:
        text = "".join(self.parts)
        lines = [line.rstrip() for line in text.splitlines()]
        cleaned: list[str] = []
        previous_blank = False
        for line in lines:
            blank = not line.strip()
            if blank and previous_blank:
                continue
            cleaned.append(line)
            previous_blank = blank
        return "\n".join(cleaned).strip()


def _normalize_markdown(text: str) -> str:
    return text.strip() + "\n" if text.strip() else ""


def _convert_markdown(content: str) -> ConversionResult:
    return ConversionResult(
        markdown=content,
        source_format="markdown",
        plugin_id="builtin.markdown_passthrough",
    )


def _convert_text(content: str) -> ConversionResult:
    return ConversionResult(
        markdown=_normalize_markdown(content),
        source_format="text",
        plugin_id="builtin.text_passthrough",
    )


def _convert_html(content: str) -> ConversionResult:
    parser = _HtmlToTextBridge()
    parser.feed(content)
    parser.close()
    text = parser.to_text()
    return ConversionResult(
        markdown=_normalize_markdown(text),
        source_format="html",
        plugin_id="builtin.html_text_bridge",
    )


def _convert_json(content: str) -> ConversionResult:
    parsed = json.loads(content)
    pretty = json.dumps(parsed, indent=2, ensure_ascii=True)

    if isinstance(parsed, dict):
        keys = ", ".join(sorted(str(k) for k in parsed.keys()))
        header = f"Imported JSON object with keys: {keys}" if keys else "Imported JSON object"
    elif isinstance(parsed, list):
        header = f"Imported JSON list with {len(parsed)} item(s)."
    else:
        header = "Imported JSON value"

    markdown = "\n\n".join(
        [
            header,
            "```json\n" + pretty + "\n```",
        ],
    )
    return ConversionResult(
        markdown=_normalize_markdown(markdown),
        source_format="json",
        plugin_id="builtin.json_fenced",
    )


def _convert_unknown(content: str, declared_format: str) -> ConversionResult:
    language = re.sub(r"[^a-z0-9_-]+", "", declared_format.lower()) or "text"
    markdown = "\n\n".join(
        [
            f"Imported content from unsupported format: {declared_format}",
            f"```{language}\n{content}\n```",
        ],
    )
    return ConversionResult(
        markdown=_normalize_markdown(markdown),
        source_format=declared_format,
        plugin_id="builtin.fallback_fenced",
    )


_CONVERTERS: dict[str, Callable[[str], ConversionResult]] = {
    "markdown": _convert_markdown,
    "md": _convert_markdown,
    "text": _convert_text,
    "txt": _convert_text,
    "html": _convert_html,
    "json": _convert_json,
}


def detect_source_format(content: str) -> str:
    probe = (content or "").strip()
    if not probe:
        return "text"

    if probe.startswith("<") and ">" in probe:
        return "html"

    if probe[0] in "[{":
        try:
            json.loads(probe)
            return "json"
        except Exception:
            pass

    if _INTAKE_FRONTMATTER.match(content):
        return "markdown"

    markdown_markers = (
        "# ",
        "## ",
        "### ",
        "- ",
        "* ",
        "```",
        "[",
        "> ",
    )
    if any(probe.startswith(marker) for marker in markdown_markers):
        return "markdown"

    return "text"


def convert_content_to_markdown(
    content: str,
    source_format: str = "auto",
) -> ConversionResult:
    declared = (source_format or "auto").strip().lower()
    actual = detect_source_format(content) if declared in {"", "auto"} else declared

    converter = _CONVERTERS.get(actual)
    if converter is None:
        return _convert_unknown(content, actual)

    try:
        return converter(content)
    except Exception:
        if actual != "text":
            return _convert_text(content)
        raise
