"""Stellungnahme (MKA/BHA/BDA) einlesen und mit festen Regeln prüfen."""
import re
from dataclasses import dataclass
from pathlib import Path

from .formblatt import EURO, docx_text
from .regeln import KOPFBEREICH, Befund

ANZEIGE = re.compile(r"\b(MKA|BHA|BDA|Mehrkostenanzeige|Behinderungsanzeige|Bedenkenanzeige)\s*(?:Nr\.?)?\s*0*(\d{1,3})\b",
                     re.I)
KURZ = {"MEHRKOSTENANZEIGE": "MKA", "BEHINDERUNGSANZEIGE": "BHA", "BEDENKENANZEIGE": "BDA"}
POS_NR = re.compile(r"Pos(?:ition)?\.?\s*(\d{2,}(?:\.\d+)+)")


@dataclass
class Stellungnahme:
    pfad: Path
    anzeige: str  # z.B. "MKA 7"
    text: str


def _anzeigen(text):
    return {f"{KURZ.get(m.group(1).upper(), m.group(1).upper())} {int(m.group(2))}" for m in ANZEIGE.finditer(text)}


def lies_stellungnahme(pfad, anzeige=None):
    pfad = Path(pfad)
    text = docx_text(pfad) if pfad.suffix.lower() == ".docx" else pfad.read_text(encoding="utf-8", errors="replace")
    if anzeige is None:
        kopf = sorted(_anzeigen(pfad.name) | _anzeigen(text[:KOPFBEREICH]))
        anzeige = kopf[0] if len(kopf) == 1 else ""
    return Stellungnahme(pfad, anzeige, text)


def pruefe_regeln_stn(stn, eingang, quellen=None):
    befunde = []

    def fehler(regel, text):
        befunde.append(Befund(regel, "fehler", text))

    # S1: Die Stellungnahme hat genau eine Anzeige.
    if not stn.anzeige:
        fehler("S1", "Anzeige (MKA/BHA/BDA + Nummer) im Kopf der Stellungnahme nicht eindeutig; "
                     "mit --anzeige angeben")
    # S2: Jede Datei im Eingang gehört zu dieser Anzeige.
    if not eingang.dateien:
        fehler("S2", f"Eingang {eingang.ordner} ist leer")
    for d in eingang.dateien:
        fremde = (_anzeigen(d.pfad.name) | _anzeigen(d.text[:KOPFBEREICH])) - {stn.anzeige}
        if fremde:
            fehler("S2", f"{d.pfad.name}: gehört zu {', '.join(sorted(fremde))}, nicht zu {stn.anzeige}")
    # S3: Die Stellungnahme behandelt keine andere Anzeige.
    andere = _anzeigen(stn.text) - {stn.anzeige} - _anzeigen(eingang.text)
    if andere:
        fehler("S3", f"Stellungnahme nennt {', '.join(sorted(andere))}, die nicht im Eingang vorkommen")
    # S4: Positionen und Beträge der Stellungnahme lassen sich im Eingang finden.
    for nr in sorted(set(POS_NR.findall(stn.text)) - set(POS_NR.findall(eingang.text))):
        if nr not in eingang.text:
            befunde.append(Befund("S4", "hinweis", f"Pos. {nr} steht nicht im Eingang (Vertrags-LV?) — prüfen"))
    for betrag in sorted(set(re.findall(EURO, stn.text))):
        if betrag not in eingang.text:
            befunde.append(Befund("S4", "hinweis", f"Betrag {betrag} € steht nicht im Eingang — prüfen"))
    # S5: Nur Quellen aus dem aktuellen Eingang benutzt.
    if quellen is not None:
        erlaubt = {str(d.pfad) for d in eingang.dateien} | {d.sha256 for d in eingang.dateien}
        for q in quellen:
            if str(q) not in erlaubt:
                fehler("S5", f"Quelle nicht im aktuellen Eingang (alter Index/Cache?): {q}")
    return befunde
