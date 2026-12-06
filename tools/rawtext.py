"""Turn a raw input file into plain text, so other tools can search it.

Handles .txt .md .csv .tsv .json .htm .html out of the box.
Handles .xlsx if `openpyxl` is installed, and .pdf if `pypdf` is installed
(both free: `pip install openpyxl pypdf`).
"""
from __future__ import annotations

import csv
import html
import io
import re
from pathlib import Path

TEXT_TYPES = {".txt", ".md", ".json"}
TABLE_TYPES = {".csv": ",", ".tsv": "\t"}
HTML_TYPES = {".htm", ".html", ".xml"}


class UnreadableFile(Exception):
    """Raised when a file type can't be turned into text."""


def strip_html(raw: str) -> str:
    raw = re.sub(r"(?is)<(script|style).*?</\1>", " ", raw)
    raw = re.sub(r"(?is)<ix:header>.*?</ix:header>", " ", raw)   # inline-XBRL tag block: hidden, never readable text
    raw = re.sub(r"(?i)<br\s*/?>|</p>|</div>|</tr>|</h\d>|</li>", "\n", raw)
    raw = re.sub(r"(?i)</td>|</th>", " | ", raw)
    raw = re.sub(r"<[^>]+>", " ", raw)
    return html.unescape(raw)


def read_text(path: str | Path) -> str:
    path = Path(path)
    ext = path.suffix.lower()
    if ext in TEXT_TYPES:
        return path.read_text(encoding="utf-8", errors="replace")
    if ext in TABLE_TYPES:
        raw = path.read_text(encoding="utf-8-sig", errors="replace")
        rows = csv.reader(io.StringIO(raw), delimiter=TABLE_TYPES[ext])
        return "\n".join(" | ".join(cell.strip() for cell in row) for row in rows)
    if ext in HTML_TYPES:
        return strip_html(path.read_text(encoding="utf-8", errors="replace"))
    if ext in {".xlsx", ".xlsm"}:
        try:
            import openpyxl
        except ImportError as e:
            raise UnreadableFile(f"{path.name}: install openpyxl to read Excel files") from e
        wb = openpyxl.load_workbook(path, read_only=True, data_only=True)
        lines = []
        for ws in wb.worksheets:
            lines.append(f"## sheet: {ws.title}")
            for row in ws.iter_rows(values_only=True):
                lines.append(" | ".join("" if v is None else str(v) for v in row))
        return "\n".join(lines)
    if ext == ".pdf":
        try:
            from pypdf import PdfReader
        except ImportError as e:
            raise UnreadableFile(f"{path.name}: install pypdf to read PDFs") from e
        return "\n".join((p.extract_text() or "") for p in PdfReader(str(path)).pages)
    raise UnreadableFile(f"{path.name}: don't know how to read '{ext}' files")


def normalise(text: str) -> str:
    """Make text comparable: straight quotes, single spaces, same dashes."""
    text = text.replace("“", '"').replace("”", '"')
    text = text.replace("‘", "'").replace("’", "'")
    text = text.replace("–", "-").replace("—", "-").replace(" ", " ")
    return re.sub(r"\s+", " ", text).strip()


def raw_files(raw_dir: str | Path) -> list[Path]:
    """Every file under a raw/ folder, skipping hidden files."""
    raw_dir = Path(raw_dir)
    return sorted(p for p in raw_dir.rglob("*") if p.is_file() and not p.name.startswith("."))
