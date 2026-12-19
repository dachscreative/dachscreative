"""Formblatt 16 und Nachtragseingang einlesen (ohne LLM, deterministisch)."""
import hashlib
import html
import re
import shutil
import subprocess
import zipfile
from dataclasses import dataclass, field
from pathlib import Path

EURO = r"\d{1,3}(?:\.\d{3})*,\d{2}"
POS_RE = re.compile(rf"Pos\.\s*([\d.]+\d)\s*[:–-]\s*([^\n]+?)\s*[–-]\s*({EURO})\s*€")


def euro(text):
    """'87.202,31 €' -> 87202.31; None, wenn keine Zahl gefunden."""
    m = re.search(EURO, text or "")
    return float(m.group(0).replace(".", "").replace(",", ".")) if m else None


def euro_text(betrag):
    """87202.31 -> '87.202,31'"""
    return f"{betrag:,.2f}".replace(",", "X").replace(".", ",").replace("X", ".")


@dataclass
class Position:
    pos_nr: str
    text: str
    betrag: float


@dataclass
class Formblatt16:
    nt_nr: str
    bezeichnung: str
    anspruchsgrundlage: str
    wert_angeboten: float | None
    beschreibung_ursache: str
    positionen_nachtrag: list[Position]      # Abschnitt 2 (Bau-Ist)
    positionen_entscheidung: list[Position]  # Abschnitt 4 (EdG)
    ergebnis: str


@dataclass
class Datei:
    pfad: Path
    sha256: str
    text: str


@dataclass
class Eingang:
    ordner: Path
    dateien: list[Datei] = field(default_factory=list)

    @property
    def text(self):
        return "\n\n".join(f"### {d.pfad.name}\n{d.text}" for d in self.dateien)


def _docx_absaetze(pfad):
    with zipfile.ZipFile(pfad) as z:
        xml = z.read("word/document.xml").decode("utf-8")
    zeilen = []
    for block in re.finditer(r"<w:tbl>.*?</w:tbl>|<w:p[ >].*?</w:p>", xml, re.S):
        s = block.group(0)
        if s.startswith("<w:tbl>"):
            for row in re.findall(r"<w:tr[ >].*?</w:tr>", s, re.S):
                zellen = []
                for c in re.findall(r"<w:tc>.*?</w:tc>", row, re.S):
                    absaetze = re.findall(r"<w:p[ >].*?</w:p>", c, re.S)
                    zellen.append("\n".join("".join(re.findall(r"<w:t[^>]*>([^<]*)</w:t>", p)) for p in absaetze))
                zeilen.append([html.unescape(z).strip() for z in zellen])
        else:
            t = "".join(re.findall(r"<w:t[^>]*>([^<]*)</w:t>", s))
            if t.strip():
                zeilen.append([html.unescape(t).strip()])
    return zeilen


def docx_text(pfad):
    return "\n".join(" | ".join(z) for z in _docx_absaetze(pfad))


def _feld(zeilen, bezeichnung):
    """Wert rechts neben einer Tabellenzelle, die mit `bezeichnung` beginnt."""
    for z in zeilen:
        for i, zelle in enumerate(z[:-1]):
            if zelle.startswith(bezeichnung):
                return z[i + 1]
    return ""


def _abschnitt(zeilen, nummer):
    """Text der Tabellenzelle unter der Überschrift 'nummer. ...'."""
    for i, z in enumerate(zeilen):
        if len(z) == 1 and z[0].startswith(f"{nummer}.") and i + 1 < len(zeilen):
            return " ".join(zeilen[i + 1])
    return ""


def _positionen(text):
    return [Position(m.group(1), m.group(2).strip(), euro(m.group(3))) for m in POS_RE.finditer(text)]


def lies_formblatt16(pfad):
    zeilen = _docx_absaetze(pfad)
    abschnitt4 = _abschnitt(zeilen, 4)
    m = re.search(r"Ergebnis:\s*([^\n]+)", abschnitt4)
    return Formblatt16(
        nt_nr=_feld(zeilen, "Nachtragsnummer (AG)").strip().lstrip("0") or "",
        bezeichnung=_feld(zeilen, "Nachtragsbezeichnung"),
        anspruchsgrundlage=_feld(zeilen, "Vertragsänderungsart"),
        wert_angeboten=euro(_feld(zeilen, "Wert angeboten")),
        beschreibung_ursache=_feld(zeilen, "Beschreibung der Ursache"),
        positionen_nachtrag=_positionen(_abschnitt(zeilen, 2)),
        positionen_entscheidung=_positionen(abschnitt4),
        ergebnis=m.group(1).strip() if m else "",
    )


def _datei_text(pfad):
    endung = pfad.suffix.lower()
    if endung == ".docx":
        return docx_text(pfad)
    if endung == ".pdf":
        try:
            from pypdf import PdfReader
            return "\n".join(seite.extract_text() or "" for seite in PdfReader(pfad).pages)
        except ImportError:
            if shutil.which("pdftotext"):
                return subprocess.run(["pdftotext", "-layout", str(pfad), "-"],
                                      capture_output=True, text=True).stdout
            raise RuntimeError(f"PDF nicht lesbar ohne pypdf/pdftotext: {pfad}")
    if endung in {".txt", ".md", ".csv", ".x83", ".x84", ".x86", ".xml", ".json"}:
        return pfad.read_text(encoding="utf-8", errors="replace")
    return None


def lies_eingang(ordner):
    ordner = Path(ordner)
    eingang = Eingang(ordner)
    for pfad in sorted(p for p in ordner.rglob("*") if p.is_file()):
        text = _datei_text(pfad)
        if text is None:
            continue
        eingang.dateien.append(Datei(pfad, hashlib.sha256(pfad.read_bytes()).hexdigest(), text))
    return eingang
