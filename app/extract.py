"""Text extraction and chunking for uploaded evidence."""
import re
from dataclasses import dataclass
from pathlib import Path

LINE_GROUP = 4
MAX_WORDS = 200
OVERLAP_WORDS = 40
LINE_BASED_TYPES = {"log", "chat"}


class ExtractionError(Exception):
    """The file cannot be turned into searchable text."""


@dataclass(frozen=True)
class Block:
    location: str
    text: str


@dataclass(frozen=True)
class Chunk:
    location: str
    text: str


def read_blocks(path: Path) -> list[Block]:
    """Return the document as located blocks: lines, PDF pages or Word paragraphs."""
    readers = {".txt": _read_txt, ".pdf": _read_pdf, ".docx": _read_docx}
    reader = readers.get(path.suffix.lower())
    if reader is None:
        raise ExtractionError(f"Unsupported file type: {path.suffix or 'none'}")
    blocks = [block for block in reader(path) if block.text.strip()]
    if not blocks:
        raise ExtractionError("No extractable text (scanned documents are not supported)")
    return blocks


def _read_txt(path: Path) -> list[Block]:
    try:
        content = path.read_text(encoding="utf-8-sig")
    except UnicodeDecodeError as error:
        raise ExtractionError("Text files must be UTF-8") from error
    if "\x00" in content:
        raise ExtractionError("File is not plain text")
    return [Block(f"line {n}", line) for n, line in enumerate(content.splitlines(), 1)]


def _read_pdf(path: Path) -> list[Block]:
    from pypdf import PdfReader
    from pypdf.errors import PyPdfError

    try:
        pages = PdfReader(path).pages
        return [Block(f"page {n}", page.extract_text() or "") for n, page in enumerate(pages, 1)]
    except (PyPdfError, ValueError) as error:
        raise ExtractionError("PDF could not be read") from error


def _read_docx(path: Path) -> list[Block]:
    from zipfile import BadZipFile

    from docx import Document
    from docx.opc.exceptions import PackageNotFoundError

    try:
        document = Document(str(path))
    except (PackageNotFoundError, BadZipFile, KeyError, ValueError) as error:
        raise ExtractionError("Word document could not be read") from error
    blocks = [Block(f"paragraph {n}", p.text) for n, p in enumerate(document.paragraphs, 1)]
    for t, table in enumerate(document.tables, 1):
        for r, row in enumerate(table.rows, 1):
            cells = " | ".join(cell.text for cell in row.cells)
            blocks.append(Block(f"table {t} row {r}", cells))
    return blocks


def chunk_blocks(blocks: list[Block], doc_type: str) -> list[Chunk]:
    if doc_type in LINE_BASED_TYPES:
        return _group_lines(blocks)
    return _group_sentences(blocks)


def _group_lines(blocks: list[Block]) -> list[Chunk]:
    groups = (blocks[i:i + LINE_GROUP] for i in range(0, len(blocks), LINE_GROUP))
    return [Chunk(_span(g[0].location, g[-1].location), "\n".join(b.text for b in g)) for g in groups]


def _group_sentences(blocks: list[Block]) -> list[Chunk]:
    units: list[Block] = []
    for block in blocks:
        for sentence in re.split(r"(?<=[.!?])\s+", block.text.strip()):
            words = sentence.split()
            for i in range(0, len(words), MAX_WORDS):
                units.append(Block(block.location, " ".join(words[i:i + MAX_WORDS])))

    chunks: list[Chunk] = []
    current: list[Block] = []
    for unit in units:
        if current and _word_count(current) + _word_count([unit]) > MAX_WORDS:
            chunks.append(_to_chunk(current))
            current = _overlap_tail(current)
            while current and _word_count(current) + _word_count([unit]) > MAX_WORDS:
                current = current[1:]
        current.append(unit)
    if current:
        chunks.append(_to_chunk(current))
    return chunks


def _overlap_tail(units: list[Block]) -> list[Block]:
    tail: list[Block] = []
    for unit in reversed(units):
        if _word_count(tail) + _word_count([unit]) > OVERLAP_WORDS:
            break
        tail.insert(0, unit)
    return tail


def _word_count(units: list[Block]) -> int:
    return sum(len(unit.text.split()) for unit in units)


def _to_chunk(units: list[Block]) -> Chunk:
    return Chunk(_span(units[0].location, units[-1].location), " ".join(u.text for u in units))


def _span(first: str, last: str) -> str:
    return first if first == last else f"{first} to {last}"
