"""Feste Regeln: jede verletzte Regel stoppt das Formblatt 16."""
import re
from dataclasses import dataclass

from .formblatt import euro_text

ANSPRUCHSGRUNDLAGEN = re.compile(
    r"§\s*2\s*Abs\.\s*(3|5|6|8)\s*VOB/B|§\s*6\s*Abs\.\s*6\s*VOB/B|§\s*642\s*BGB|§\s*650\s*[bc]\s*BGB"
)
# Nachtragsnummer am Dateianfang oder im Dateinamen: "Nachtrag Nr. 10", "NA10", "NT 10", "Nachtragsangebot 10"
NT_NR = re.compile(r"(?:Nachtrag(?:sangebot|snummer)?(?:\s*\(A[GN]\))?\s*(?:Nr\.?)?:?|\bN[AT])\s*0*(\d{1,3})\b",
                   re.I)
KOPFBEREICH = 1500


@dataclass
class Befund:
    regel: str
    schwere: str  # "fehler" stoppt, "hinweis" nicht
    text: str


def _nt_nummern(text):
    return {m.group(1) for m in NT_NR.finditer(text)}


_OZ_RE = re.compile(r"(?<![\d.,])\d+(?:\.\d+){2,}")


def _oz(nr: str) -> tuple:
    return tuple(int(t) for t in nr.strip(".").split("."))


def pruefe_regeln(fb, eingang, quellen=None):
    """`quellen`: optional die Dateipfade/Hashes, aus denen der Graph Abschnitte abgerufen hat."""
    befunde = []

    def fehler(regel, text):
        befunde.append(Befund(regel, "fehler", text))

    # R1: Jede Datei im Eingang gehört zu genau diesem Nachtrag.
    if not eingang.dateien:
        fehler("R1", f"Eingang {eingang.ordner} ist leer")
    for d in eingang.dateien:
        eigene = _nt_nummern(d.pfad.name) | _nt_nummern(d.text[:KOPFBEREICH])
        fremde = eigene - {fb.nt_nr}
        if fremde:
            fehler("R1", f"{d.pfad.name}: gehört zu Nachtrag {', '.join(sorted(fremde))}, nicht zu {fb.nt_nr}")
        erwaehnt = _nt_nummern(d.text) - eigene - {fb.nt_nr}
        if erwaehnt:
            befunde.append(Befund("R1", "hinweis",
                                  f"{d.pfad.name} erwähnt Nachtrag {', '.join(sorted(erwaehnt))} im Text"))

    # R2: Grunddaten vorhanden.
    if not fb.nt_nr:
        fehler("R2", "Nachtragsnummer fehlt im Formblatt")
    if fb.wert_angeboten is None:
        fehler("R2", "Wert angeboten fehlt im Formblatt")
    if not ANSPRUCHSGRUNDLAGEN.search(fb.anspruchsgrundlage or ""):
        fehler("R2", f"Anspruchsgrundlage unbekannt: '{fb.anspruchsgrundlage}'")

    # R3: Angebotener Wert steht so im Nachtragsangebot.
    if fb.wert_angeboten is not None and euro_text(fb.wert_angeboten) not in eingang.text:
        fehler("R3", f"Wert angeboten {euro_text(fb.wert_angeboten)} € steht in keinem Eingangsdokument")

    # R4: Positionssumme Abschnitt 2 = Wert angeboten.
    summe2 = round(sum(p.betrag for p in fb.positionen_nachtrag), 2)
    if not fb.positionen_nachtrag:
        fehler("R4", "Abschnitt 2 enthält keine Positionen")
    elif fb.wert_angeboten is not None and abs(summe2 - fb.wert_angeboten) > 0.01:
        fehler("R4", f"Positionssumme Abschnitt 2 {euro_text(summe2)} € ≠ Wert angeboten "
                     f"{euro_text(fb.wert_angeboten)} €")

    # R5: Jede Position (Nummer und Betrag) steht im Nachtragsangebot.
    # Ordnungszahlen werden je Stufe als Zahl verglichen: 90.09.0010 = 90.9.10.
    oz_eingang = {_oz(m) for m in _OZ_RE.findall(eingang.text)}
    for p in fb.positionen_nachtrag + fb.positionen_entscheidung:
        if p.pos_nr not in eingang.text and _oz(p.pos_nr) not in oz_eingang:
            fehler("R5", f"Pos. {p.pos_nr} ({p.text}) steht nicht im Nachtragsangebot")
        elif euro_text(p.betrag) not in eingang.text:
            fehler("R5", f"Pos. {p.pos_nr}: Betrag {euro_text(p.betrag)} € steht nicht im Nachtragsangebot")

    # R6: Entscheidung nur über angebotene Positionen, nie mehr als angeboten.
    angeboten = {p.pos_nr: p.betrag for p in fb.positionen_nachtrag}
    for p in fb.positionen_entscheidung:
        if p.pos_nr not in angeboten:
            fehler("R6", f"Pos. {p.pos_nr} in Abschnitt 4, aber nicht in Abschnitt 2")
        elif p.betrag > angeboten[p.pos_nr] + 0.01:
            fehler("R6", f"Pos. {p.pos_nr}: anerkannt {euro_text(p.betrag)} € > angeboten "
                         f"{euro_text(angeboten[p.pos_nr])} €")

    # R7: Ergebnis passt zu den anerkannten Beträgen.
    ergebnis = fb.ergebnis.lower()
    anerkannt = sum(p.betrag for p in fb.positionen_entscheidung)
    if not ergebnis:
        fehler("R7", "Ergebnis der Entscheidung dem Grunde nach fehlt")
    elif "abzulehnen" in ergebnis and anerkannt > 0:
        fehler("R7", f"Ergebnis '{fb.ergebnis}', aber {euro_text(anerkannt)} € anerkannt")

    # R9: Nachtragspositionen sind nach NT gruppiert (90.09.xxxx = NT09, 90.10.xx = NT10).
    for p in fb.positionen_nachtrag + fb.positionen_entscheidung:
        m = re.match(r"90\.0*(\d{1,3})\.", p.pos_nr)
        if m and m.group(1) != fb.nt_nr:
            fehler("R9", f"Pos. {p.pos_nr} gehört zur Gruppe von NT{int(m.group(1)):02d}, nicht zu NT{int(fb.nt_nr):02d}")

    # R8: Der Graph hat nur Abschnitte aus dem aktuellen Eingang benutzt.
    if quellen is not None:
        erlaubt = {str(d.pfad) for d in eingang.dateien} | {d.sha256 for d in eingang.dateien}
        for q in quellen:
            if str(q) not in erlaubt:
                fehler("R8", f"Quelle nicht im aktuellen Eingang (alter Index/Cache?): {q}")

    return befunde
