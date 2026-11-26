"""Offline extraction of local project sources into Markdown that Codex can read.

Python 3.11+ standard library only. No network, and it never modifies the sources.
    python intake.py <sources_dir> <out_dir> [--speaker-map map.json] [--keep-names]
                     [--max-patterns 50] [--force]

Handles:
  .xlsx/.xlsm      workbook inventory: sheets, header row, formula census (R1C1-normalized),
                   shared formulas, data validation, conditional formatting, tables,
                   defined names, connections, external links, pivots, Power Query and VBA presence
  .vtt/.srt        meeting transcripts with timestamps and speakers (pseudonymized by default)
  .docx/.pptx      text, headings, tables, slide notes
  .bas/.cls/.frm   exported VBA modules plus a procedure index
  .md/.txt         copied; .csv: header + row count only (no data rows)
  media/.pdf/other recorded in the manifest with what to do next
Output: <out_dir>/<same relative path>.md, plus MANIFEST.json and INDEX.md.
Unchanged files (same SHA-256) are skipped unless --force.
"""
from __future__ import annotations

import argparse
import csv
import datetime as dt
import hashlib
import json
import re
import sys
import zipfile
from collections import Counter, defaultdict
from pathlib import Path, PurePosixPath
import xml.etree.ElementTree as ET
import xml.parsers.expat

NS = {
    "m": "http://schemas.openxmlformats.org/spreadsheetml/2006/main",
    "pr": "http://schemas.openxmlformats.org/package/2006/relationships",
    "r": "http://schemas.openxmlformats.org/officeDocument/2006/relationships",
    "w": "http://schemas.openxmlformats.org/wordprocessingml/2006/main",
    "a": "http://schemas.openxmlformats.org/drawingml/2006/main",
}
M = "{%s}" % NS["m"]
MEDIA = {".mp4", ".m4a", ".mp3", ".wav", ".webm", ".mov", ".mkv", ".avi"}
MAX_BYTES = 200 * 1024 * 1024
VERSION = "1"


# ---------- formula normalization ----------
REF = re.compile(r"(?<![A-Za-z_\d.])(\$?)([A-Z]{1,3})(\$?)(\d{1,7})(?![\d(A-Za-z_!])")  # "X1!" is a sheet name
QUOTED = re.compile(r"(\"(?:[^\"]|\"\")*\"|'(?:[^']|'')*')")


def col2n(s: str) -> int:
    n = 0
    for ch in s:
        n = n * 26 + ord(ch) - 64
    return n


def normalize_formula(formula: str, cell: str) -> str:
    """A1-style refs -> R1C1 relative to `cell`, so copied-down formulas collapse to one pattern.
    Heuristic: string literals ("...") and quoted sheet names ('...') are left alone."""
    m = re.match(r"([A-Z]+)(\d+)$", cell)
    if not m:
        return formula
    c0, r0 = col2n(m.group(1)), int(m.group(2))

    def rc(mm: re.Match) -> str:
        cabs, col, rabs, row = mm.groups()
        c, r = col2n(col), int(row)
        if c > 16384 or r > 1048576:
            return mm.group(0)
        rs = f"R{r}" if rabs else f"R[{r - r0}]"
        cs = f"C{c}" if cabs else f"C[{c - c0}]"
        return rs + cs

    parts = QUOTED.split(formula)
    for i in range(0, len(parts), 2):
        parts[i] = REF.sub(rc, parts[i])
    return "".join(parts)


# ---------- helpers ----------
def sha256(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def md_escape(s: str) -> str:
    return s.replace("|", "\\|").replace("\n", " ").strip()


def md_table(headers: list[str], rows: list[list]) -> list[str]:
    out = ["| " + " | ".join(headers) + " |", "|" + "---|" * len(headers)]
    out += ["| " + " | ".join(md_escape(str(c)) for c in r) + " |" for r in rows]
    return out


# XML safety: Office Open XML parts never contain DTDs. Rejecting DOCTYPE/ENTITY outright blocks
# XXE and entity-expansion attacks with the stdlib parser (no defusedxml dependency needed).
FORBIDDEN_XML = (b"<!DOCTYPE", b"<!ENTITY")
MAX_UNZIPPED = 2 * 1024 ** 3  # zip-bomb cap for one document


def _dtd_guard():
    """An expat parser that raises on any DOCTYPE/ENTITY, in ANY encoding (UTF-16 included)."""
    p = xml.parsers.expat.ParserCreate()

    def boom(*_):
        raise ValueError("XML contains a DTD/entity declaration; refusing to parse")
    p.StartDoctypeDeclHandler = boom
    p.EntityDeclHandler = boom
    return p


def parse_xml(data: bytes):
    if any(tok in data for tok in FORBIDDEN_XML):
        raise ValueError("XML contains a DTD/entity declaration; refusing to parse")
    try:
        _dtd_guard().Parse(data, True)
    except xml.parsers.expat.ExpatError:
        pass  # syntax errors are reported by ElementTree below
    return ET.fromstring(data)


def iter_xml(fh, events=("start", "end")):
    """Streaming parse with the same DTD rejection, checked across chunk boundaries."""
    parser = ET.XMLPullParser(events)
    guard, guard_ok = _dtd_guard(), True
    tail = b""
    for chunk in iter(lambda: fh.read(1 << 16), b""):
        window = tail + chunk
        if any(tok in window for tok in FORBIDDEN_XML):
            raise ValueError("XML contains a DTD/entity declaration; refusing to parse")
        tail = window[-16:]
        if guard_ok:
            try:
                guard.Parse(chunk, False)
            except xml.parsers.expat.ExpatError:
                guard_ok = False  # ElementTree reports real syntax errors
        parser.feed(chunk)
        yield from parser.read_events()
    parser.close()
    yield from parser.read_events()


def open_zip(path: Path) -> zipfile.ZipFile:
    z = zipfile.ZipFile(path)
    if sum(i.file_size for i in z.infolist()) > MAX_UNZIPPED:
        z.close()
        raise ValueError("uncompressed size over 2 GB; refusing (possible zip bomb)")
    return z


def zip_xml(z: zipfile.ZipFile, name: str):
    try:
        return parse_xml(z.read(name))
    except KeyError:
        return None


def rels(z: zipfile.ZipFile, part: str) -> dict[str, str]:
    """Relationship id -> resolved part path for a given part."""
    p = PurePosixPath(part)
    root = zip_xml(z, str(p.parent / "_rels" / (p.name + ".rels")))
    out = {}
    for rel in (root.findall("pr:Relationship", NS) if root is not None else []):
        target = rel.get("Target", "")
        if rel.get("TargetMode") == "External":
            out[rel.get("Id")] = target
            continue
        resolved = PurePosixPath(target.lstrip("/")) if target.startswith("/") else p.parent / target
        parts: list[str] = []
        for seg in resolved.parts:
            if seg == "..":
                parts and parts.pop()
            elif seg != ".":
                parts.append(seg)
        out[rel.get("Id")] = "/".join(parts)
    return out


# ---------- Excel ----------
def shared_strings(z: zipfile.ZipFile) -> list[str]:
    root = zip_xml(z, "xl/sharedStrings.xml")
    if root is None:
        return []
    return ["".join(t.text or "" for t in si.iter(M + "t")) for si in root.findall("m:si", NS)]


def sheet_inventory(z, part, strings, max_patterns):
    patterns: Counter = Counter()
    example: dict[str, str] = {}
    shared_master: dict[str, str] = {}
    shared_count: Counter = Counter()
    headers: dict[str, str] = {}
    formula_cells = 0
    dims = ""
    validations, cond = [], []
    cell_ref, cell_type, in_row1 = None, None, False
    with z.open(part) as fh:
        for event, el in iter_xml(fh):
            tag = el.tag
            if event == "start":
                if tag == M + "c":
                    cell_ref, cell_type = el.get("r", ""), el.get("t")
                    in_row1 = bool(re.match(r"[A-Z]+1$", cell_ref))
                continue
            if tag == M + "dimension":
                dims = el.get("ref", "")
            elif tag == M + "f" and cell_ref:
                formula_cells += 1
                text = el.text or ""
                if el.get("t") == "shared":
                    si = el.get("si", "")
                    if text:
                        shared_master[si] = normalize_formula(text, cell_ref)
                        example.setdefault(shared_master[si], cell_ref)
                    shared_count[si] += 1
                elif text:
                    pat = normalize_formula(text, cell_ref)
                    patterns[pat] += 1
                    example.setdefault(pat, cell_ref)
            elif tag == M + "v" and in_row1 and cell_ref:
                v = el.text or ""
                if cell_type == "s" and v.isdigit() and int(v) < len(strings):
                    v = strings[int(v)]
                headers[cell_ref] = v
            elif tag == M + "is" and in_row1 and cell_ref:
                headers[cell_ref] = "".join(t.text or "" for t in el.iter(M + "t"))
            elif tag == M + "dataValidation":
                f1 = el.find("m:formula1", NS)
                validations.append([el.get("sqref", ""), el.get("type", ""), el.get("operator", ""),
                                    f1.text if f1 is not None else ""])
            elif tag == M + "conditionalFormatting":
                for rule in el.findall("m:cfRule", NS):
                    f = rule.find("m:formula", NS)
                    cond.append([el.get("sqref", ""), rule.get("type", ""), f.text if f is not None else ""])
            elif tag == M + "c":
                cell_ref = None
                el.clear()
            elif tag == M + "row":
                el.clear()
    for si, n in shared_count.items():
        if si in shared_master:
            patterns[shared_master[si]] += n
    return dict(dims=dims, formula_cells=formula_cells, patterns=patterns, example=example,
                headers=headers, validations=validations, cond=cond)


def excel(path: Path, max_patterns: int) -> tuple[list[str], str]:
    out: list[str] = []
    with open_zip(path) as z:
        names = set(z.namelist())
        strings = shared_strings(z)
        wb = zip_xml(z, "xl/workbook.xml")
        wb_rels = rels(z, "xl/workbook.xml")
        sheets = wb.findall("m:sheets/m:sheet", NS) if wb is not None else []
        has_vba = "xl/vbaProject.bin" in names
        has_pq = any(n.startswith("customXml/") and b"DataMashup" in z.read(n)
                     for n in names if n.endswith(".xml"))
        ext_links = sorted(n for n in names if n.startswith("xl/externalLinks/externalLink"))
        pivots = sorted(n for n in names if n.startswith("xl/pivotTables/") and n.endswith(".xml"))
        out += [f"# Workbook inventory: {path.name}", "",
                f"- Sheets: {len(sheets)}  |  VBA project: {'YES' if has_vba else 'no'}  |  "
                f"Power Query: {'YES' if has_pq else 'no'}  |  External links: {len(ext_links)}  |  "
                f"Pivot tables: {len(pivots)}", ""]
        if has_vba:
            out += ["> VBA is present. Export modules (VBA editor → right-click module → Export File)",
                    "> into the sources folder; this tool will index them. Never run the macros.", ""]
        dn = wb.findall("m:definedNames/m:definedName", NS) if wb is not None else []
        if dn:
            out += ["## Defined names", ""] + md_table(
                ["Name", "Scope (sheet index)", "Refers to"],
                [[d.get("name", ""), d.get("localSheetId", "workbook"), d.text or ""] for d in dn]) + [""]
        conn = zip_xml(z, "xl/connections.xml")
        if conn is not None:
            rows = [[c.get("name", ""), c.get("type", ""), c.get("description", "")]
                    for c in conn.findall("m:connection", NS)]
            out += ["## Data connections", ""] + md_table(["Name", "Type", "Description"], rows) + [""]
        totals = [0, 0]
        for s in sheets:
            name = s.get("name", "")
            part = wb_rels.get(s.get("{%s}id" % NS["r"]), "")
            if part not in names:
                out += [f"## Sheet: {name}", "", f"(part {part!r} not found)", ""]
                continue
            inv = sheet_inventory(z, part, strings, max_patterns)
            totals[0] += inv["formula_cells"]
            totals[1] += len(inv["patterns"])
            state = s.get("state", "visible")
            out += [f"## Sheet: {name}" + (f" ({state})" if state != "visible" else ""), "",
                    f"- Used range: {inv['dims'] or 'unknown'}",
                    f"- Formula cells: {inv['formula_cells']}  |  Unique formula patterns: {len(inv['patterns'])}", ""]
            if inv["headers"]:
                hdr = sorted(inv["headers"].items(), key=lambda kv: col2n(re.match(r"[A-Z]+", kv[0]).group(0)))
                out += ["Header row (row 1): " + " · ".join(f"`{k}` {md_escape(v)}" for k, v in hdr), ""]
            if inv["patterns"]:
                top = inv["patterns"].most_common(max_patterns)
                out += ["### Formula patterns (R1C1, most frequent first)", ""] + md_table(
                    ["#", "Cells", "First cell", "Pattern"],
                    [[i + 1, n, inv["example"].get(p, ""), f"`{p}`"] for i, (p, n) in enumerate(top)])
                rest = len(inv["patterns"]) - len(top)
                out += ([f"", f"(+{rest} more patterns; raise --max-patterns)"] if rest > 0 else []) + [""]
            if inv["validations"]:
                out += ["### Data validation (often encodes rules)", ""] + md_table(
                    ["Range", "Type", "Operator", "Formula/list"], inv["validations"]) + [""]
            if inv["cond"]:
                out += ["### Conditional formatting (often encodes rules)", ""] + md_table(
                    ["Range", "Rule type", "Formula"], inv["cond"]) + [""]
            for rid, tpart in rels(z, part).items():
                if "/tables/" in tpart and tpart in names:
                    t = parse_xml(z.read(tpart))
                    cols = [c.get("name", "") for c in t.iter(M + "tableColumn")]
                    out += [f"Table `{t.get('displayName', t.get('name', ''))}` {t.get('ref', '')}: "
                            + ", ".join(cols), ""]
        summary = (f"{len(sheets)} sheets, {totals[0]} formula cells, {totals[1]} patterns, "
                   f"VBA {'yes' if has_vba else 'no'}, PQ {'yes' if has_pq else 'no'}")
    return out, summary


# ---------- transcripts ----------
TS = re.compile(r"(\d{1,2}:)?(\d{2}):(\d{2})[.,](\d{3})\s*-->\s*")
VOICE = re.compile(r"<v(?:\.[^ >]*)?\s+([^>]+)>(.*?)(?=</v>|<v[\s.]|$)", re.S)
NAME_COLON = re.compile(r"^([A-Z][a-zA-Z.'-]+(?: [A-Z][a-zA-Z.'-]+){0,3}):\s+(.*)$")
TAG = re.compile(r"</?[^>]+>")


class Speakers:
    def __init__(self, mapping: dict[str, str], keep: bool):
        self.map, self.keep = dict(mapping), keep

    def __call__(self, name: str) -> str:
        name = name.strip()
        if not name or self.keep:
            return name
        if name not in self.map:
            self.map[name] = f"Speaker {sum(1 for v in self.map.values() if v.startswith('Speaker ')) + 1}"
        return self.map[name]


def transcript(path: Path, speakers: Speakers) -> tuple[list[str], str]:
    text = path.read_text(encoding="utf-8-sig", errors="replace")
    cues = []
    for block in re.split(r"\r?\n\s*\r?\n", text):
        lines = [l for l in block.strip().splitlines() if l.strip()]
        idx = next((i for i, l in enumerate(lines) if TS.search(l)), None)
        if idx is None:
            continue
        m = TS.search(lines[idx])
        stamp = f"{int((m.group(1) or '0:')[:-1]):02d}:{m.group(2)}:{m.group(3)}"
        body = " ".join(lines[idx + 1:])
        voices = list(VOICE.finditer(body))
        if voices:
            parts = [(v.group(1), v.group(2)) for v in voices]
        else:
            sm = NAME_COLON.match(TAG.sub("", body))
            parts = [(sm.group(1), sm.group(2)) if sm else ("", body)]
        for who, said in parts:
            said = TAG.sub("", said).strip()
            if said:
                cues.append((stamp, speakers(who), said))
    merged: list[list] = []
    for stamp, who, said in cues:
        if merged and merged[-1][1] == who:
            merged[-1][2] += " " + said
        else:
            merged.append([stamp, who, said])
    out = [f"# Transcript: {path.name}", "",
           "Speakers are pseudonymized; the mapping is in .speaker-map.local.json (keep it local)."
           if not speakers.keep else "Speaker names kept (--keep-names).", ""]
    out += [f"[{s}] **{w or 'Unknown'}**: {t}" for s, w, t in merged]
    dur = merged[-1][0] if merged else "00:00:00"
    return out, f"{len(merged)} turns, {len({w for _, w, _ in merged})} speakers, last at {dur}"


# ---------- Word / PowerPoint ----------
W = "{%s}" % NS["w"]
A = "{%s}" % NS["a"]


def docx(path: Path) -> tuple[list[str], str]:
    with open_zip(path) as z:
        root = zip_xml(z, "word/document.xml")
    body = root.find("w:body", NS) if root is not None else None
    out, paras, tables = [f"# Document: {path.name}", ""], 0, 0
    for el in (list(body) if body is not None else []):
        if el.tag == W + "p":
            txt = "".join(t.text or "" for t in el.iter(W + "t")).strip()
            if not txt:
                continue
            style = el.find("w:pPr/w:pStyle", NS)
            sv = style.get(W + "val", "") if style is not None else ""
            hm = re.match(r"(?i)heading\s?(\d)", sv)
            out.append(("#" * (int(hm.group(1)) + 1) + " " + txt) if hm else txt)
            out.append("")
            paras += 1
        elif el.tag == W + "tbl":
            rows = [["".join(t.text or "" for t in tc.iter(W + "t")) for tc in tr.findall("w:tc", NS)]
                    for tr in el.findall("w:tr", NS)]
            if rows:
                width = max(len(r) for r in rows)
                rows = [r + [""] * (width - len(r)) for r in rows]
                out += md_table(rows[0], rows[1:]) + [""]
                tables += 1
    speaker_lines = sum(1 for line in out if re.match(r"^[A-Z][\w .'-]{1,40}\s+\d{1,2}:\d{2}(:\d{2})?\s*$", line))
    if speaker_lines >= 3:
        out[1:1] = ["", "> WARNING: this looks like a meeting transcript. Speaker names are NOT pseudonymized in",
                    "> .docx extraction. Prefer the .vtt transcript download, or replace names with roles before",
                    "> distilling.", ""]
        return out, f"{paras} paragraphs, {tables} tables, transcript-like (names kept)"
    return out, f"{paras} paragraphs, {tables} tables"


def pptx(path: Path) -> tuple[list[str], str]:
    out = [f"# Slides: {path.name}", ""]
    with open_zip(path) as z:
        slides = sorted((n for n in z.namelist() if re.match(r"ppt/slides/slide\d+\.xml$", n)),
                        key=lambda n: int(re.search(r"(\d+)\.xml$", n).group(1)))
        for n in slides:
            num = re.search(r"(\d+)\.xml$", n).group(1)
            paras = ["".join(t.text or "" for t in p.iter(A + "t")).strip()
                     for p in parse_xml(z.read(n)).iter(A + "p")]
            out += [f"## Slide {num}", ""] + [f"- {p}" for p in paras if p] + [""]
            for target in rels(z, n).values():
                if "notesSlide" in target and target in z.namelist():
                    notes = ["".join(t.text or "" for t in p.iter(A + "t")).strip()
                             for p in parse_xml(z.read(target)).iter(A + "p")]
                    notes = [x for x in notes if x and not x.isdigit()]
                    if notes:
                        out += ["Notes: " + " ".join(notes), ""]
    return out, f"{len(slides)} slides"


# ---------- VBA / text / csv ----------
PROC = re.compile(r"^\s*(?:(?:Public|Private|Friend)\s+)?(?:Static\s+)?(Sub|Function|Property\s+(?:Get|Let|Set))\s+(\w+)", re.I)


def vba(path: Path) -> tuple[list[str], str]:
    lines = path.read_text(encoding="utf-8", errors="replace").splitlines()
    procs = [[i + 1, m.group(1), m.group(2)] for i, l in enumerate(lines) if (m := PROC.match(l))]
    out = [f"# VBA module: {path.name}", "", "## Procedures", ""] + md_table(["Line", "Kind", "Name"], procs)
    out += ["", "## Source", "", "```vb"] + lines + ["```"]
    return out, f"{len(procs)} procedures, {len(lines)} lines"


def csv_summary(path: Path) -> tuple[list[str], str]:
    with path.open(newline="", encoding="utf-8-sig", errors="replace") as f:
        reader = csv.reader(f)
        header = next(reader, [])
        n = sum(1 for _ in reader)
    return ([f"# CSV: {path.name}", "", f"Columns ({len(header)}): " + ", ".join(f"`{h}`" for h in header),
             "", f"Data rows: {n} (not copied, by design)"], f"{len(header)} columns, {n} rows")


# ---------- driver ----------
def extract(path: Path, speakers: Speakers, max_patterns: int):
    ext = path.suffix.lower()
    if ext in (".xlsx", ".xlsm"):
        return "excel", *excel(path, max_patterns)
    if ext in (".vtt", ".srt"):
        return "transcript", *transcript(path, speakers)
    if ext == ".docx":
        return "document", *docx(path)
    if ext == ".pptx":
        return "slides", *pptx(path)
    if ext in (".bas", ".cls", ".frm"):
        return "vba", *vba(path)
    if ext == ".csv":
        return "csv", *csv_summary(path)
    if ext in (".md", ".txt"):
        return "text", path.read_text(encoding="utf-8", errors="replace").splitlines(), "copied"
    if ext in MEDIA:
        sib = [p.name for p in path.parent.glob(path.stem + ".*") if p.suffix.lower() in (".vtt", ".srt", ".docx")]
        hint = f"transcript found: {', '.join(sib)}" if sib else "no transcript: download the transcript from your meeting tool, or see skill (optional local transcription)"
        return "media", None, hint
    if ext == ".pdf":
        return "pdf", None, "skipped: export to .docx/.txt, or use an approved PDF library"
    if ext in (".xls", ".xlsb", ".doc", ".ppt"):
        return "legacy", None, "skipped: re-save as .xlsx/.xlsm/.docx/.pptx (on a COPY)"
    return "other", None, "skipped: unsupported type"


def run(src: Path, out: Path, speaker_map: dict, keep_names: bool, max_patterns: int, force: bool) -> dict:
    src, out = src.resolve(), out.resolve()
    if out == src or src in out.parents:
        raise SystemExit("out_dir must not be inside sources_dir")
    out.mkdir(parents=True, exist_ok=True)
    mpath = out / "MANIFEST.json"
    manifest = json.loads(mpath.read_text(encoding="utf-8")) if mpath.exists() and not force else {}
    if manifest.get("version") != VERSION:
        manifest = {"version": VERSION, "files": {}}
    smap_path = out / ".speaker-map.local.json"
    stored = json.loads(smap_path.read_text(encoding="utf-8")) if smap_path.exists() else {}
    speakers = Speakers({**stored, **speaker_map}, keep_names)
    seen = set()
    for f in sorted(p for p in src.rglob("*") if p.is_file()):
        rel = f.relative_to(src).as_posix()
        if f.name.startswith(("~$", ".")):
            continue
        seen.add(rel)
        size = f.stat().st_size
        entry = {"size": size, "modified": dt.datetime.fromtimestamp(f.stat().st_mtime, dt.timezone.utc).isoformat()}
        if size > MAX_BYTES and f.suffix.lower() not in MEDIA:
            entry.update(kind="too-large", status="skipped: over 200 MB", output=None, sha256=None)
            manifest["files"][rel] = entry
            continue
        digest = sha256(f)
        old = manifest["files"].get(rel)
        if (old and old.get("sha256") == digest and not force and old.get("status") != "source removed"
                and (not old.get("output") or (out / old["output"]).exists())):
            continue
        try:
            kind, lines, summary = extract(f, speakers, max_patterns)
            target = None
            if lines is not None:
                target = (out / (rel + ".md"))
                target.parent.mkdir(parents=True, exist_ok=True)
                header = [f"<!-- source: {rel} | sha256: {digest[:12]} | extracted {dt.date.today()} -->", ""]
                target.write_text("\n".join(header + lines) + "\n", encoding="utf-8")
                target = target.relative_to(out).as_posix()
            entry.update(kind=kind, status="ok" if lines is not None else summary,
                         summary=summary, output=target, sha256=digest)
        except (zipfile.BadZipFile, ET.ParseError, UnicodeDecodeError, KeyError, ValueError) as e:
            entry.update(kind="error", status=f"failed: {type(e).__name__}: {e}", output=None, sha256=digest)
        manifest["files"][rel] = entry
    for gone in set(manifest["files"]) - seen:
        manifest["files"][gone]["status"] = "source removed"
    mpath.write_text(json.dumps(manifest, indent=2), encoding="utf-8")
    if not keep_names:
        smap_path.write_text(json.dumps(speakers.map, indent=2), encoding="utf-8")
    idx = ["# Extract index", "", f"Generated {dt.datetime.now(dt.timezone.utc):%Y-%m-%d %H:%M} UTC from `{src.name}`. "
           "Verbatim company content: keep this folder out of git.", ""]
    idx += md_table(["Source", "Kind", "Status / summary", "Output"],
                    [[k, v.get("kind", ""), v.get("summary") or v.get("status", ""),
                      f"[{v['output']}]({v['output']})" if v.get("output") else ""]
                     for k, v in sorted(manifest["files"].items())])
    (out / "INDEX.md").write_text("\n".join(idx) + "\n", encoding="utf-8")
    return manifest


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("sources_dir", type=Path)
    ap.add_argument("out_dir", type=Path)
    ap.add_argument("--speaker-map", type=Path, help='JSON {"Real Name": "Domain owner"}; kept local')
    ap.add_argument("--keep-names", action="store_true", help="do not pseudonymize speakers")
    ap.add_argument("--max-patterns", type=int, default=50)
    ap.add_argument("--force", action="store_true", help="re-extract unchanged files")
    a = ap.parse_args(argv)
    if not a.sources_dir.is_dir():
        print(f"not a directory: {a.sources_dir}", file=sys.stderr)
        return 2
    smap = json.loads(a.speaker_map.read_text(encoding="utf-8")) if a.speaker_map else {}
    m = run(a.sources_dir, a.out_dir, smap, a.keep_names, a.max_patterns, a.force)
    bad = [k for k, v in m["files"].items() if v.get("kind") == "error"]
    print(f"{len(m['files'])} sources in manifest, {len(bad)} errors. See {a.out_dir / 'INDEX.md'}")
    for k in bad:
        print("ERROR", k, m["files"][k]["status"])
    return 1 if bad else 0


if __name__ == "__main__":
    sys.exit(main())
