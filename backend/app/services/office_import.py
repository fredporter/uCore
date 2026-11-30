"""Convert presentations to editable Marp Markdown."""

import posixpath
import re
import subprocess
from io import BytesIO
from pathlib import Path
from tempfile import TemporaryDirectory
from xml.etree import ElementTree
from zipfile import BadZipFile, ZipFile

from .office_files import MAX_OFFICE_BYTES

PPT = "{http://schemas.openxmlformats.org/presentationml/2006/main}"
REL = "{http://schemas.openxmlformats.org/officeDocument/2006/relationships}"
DRAW = "{http://schemas.openxmlformats.org/drawingml/2006/main}"


def convert_office(converter, filename, content, output_format):
    executable = converter() if converter else None
    if not executable:
        raise ValueError(f"Install LibreOffice or export a .{output_format} copy first")
    with TemporaryDirectory(prefix="ucore-office-") as directory:
        root = Path(directory)
        source = root / Path(filename).name
        source.write_bytes(content)
        result = root / f"{source.stem}.{output_format}"
        try:
            subprocess.run(
                [executable, f"-env:UserInstallation={(root / 'profile').as_uri()}",
                 "--headless", "--convert-to", output_format, "--outdir", directory, str(source)],
                capture_output=True, timeout=30, check=True,
            )
        except (subprocess.SubprocessError, OSError) as exc:
            raise ValueError(f"LibreOffice could not export this file as {output_format}") from exc
        if not result.is_file() or result.stat().st_size > MAX_OFFICE_BYTES:
            raise ValueError(f"LibreOffice did not produce a {output_format} file under 5 MB")
        return result.read_bytes()


def to_marp(content):
    def xml(deck, name):
        if deck.getinfo(name).file_size > 2_000_000:
            raise ValueError("Presentation XML exceeds the import limit")
        return ElementTree.fromstring(deck.read(name))

    def markdown(text):
        return re.sub(r"([\\`*_{}\[\]()#+.!|>~<&-])", r"\\\1", " ".join(text.split()))

    try:
        with ZipFile(BytesIO(content)) as deck:
            index = xml(deck, "ppt/presentation.xml")
            relationships = {
                item.attrib["Id"]: item.attrib["Target"]
                for item in xml(deck, "ppt/_rels/presentation.xml.rels")
                if item.attrib.get("Type", "").endswith("/slide") and item.attrib.get("TargetMode") != "External"
            }
            slide_ids = index.findall(f"./{PPT}sldIdLst/{PPT}sldId")
            if not 0 < len(slide_ids) <= 200:
                raise ValueError("Choose a deck with 1–200 slides")
            slides = []
            for number, slide in enumerate(slide_ids, 1):
                target = relationships[slide.attrib[REL + "id"]]
                name = target.lstrip("/") if target.startswith("/") else posixpath.normpath(posixpath.join("ppt", target))
                if not name.startswith("ppt/slides/"):
                    raise ValueError("Invalid slide path")
                paragraphs = [
                    markdown("".join(node.text or "" for node in paragraph.iter(DRAW + "t")))
                    for paragraph in xml(deck, name).iter(DRAW + "p")
                ]
                paragraphs = [paragraph for paragraph in paragraphs if paragraph]
                slides.append(f"# {paragraphs[0] if paragraphs else f'Slide {number}'}"
                              + ("\n\n" + "\n\n".join(paragraphs[1:]) if len(paragraphs) > 1 else ""))
    except (BadZipFile, KeyError, ElementTree.ParseError) as exc:
        raise ValueError("The presentation could not be read as PowerPoint OOXML") from exc
    return "---\nmarp: true\n---\n\n" + "\n\n---\n\n".join(slides) + "\n"
