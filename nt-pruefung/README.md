# nt-pruefung – Freigabestufe für EdG / Formblatt 16 und Stellungnahmen

Letzte Prüfung, bevor `auftrag_dialog.py --art edg` oder `--art stn` ein Dokument ausgibt.
Anlass: Das Formblatt 16 zu NT09 enthielt Positionen von NT10 (Kampfmittel, 40.079,90 €),
obwohl der Eingang bereinigt war. Angeboten waren 87.202,31 €.

Ein Dokument wird nur freigegeben, wenn **alle festen Regeln** erfüllt sind **und beide Modelle**
(Qwen 3.8 und Qwen4) unabhängig voneinander „ok“ sagen und sich einig sind. Wenn ein Modell nicht
antwortet, gibt es keine Freigabe.

## Regeln

| Regel | EdG / Formblatt 16 |
|---|---|
| R1 | Jede Datei im Eingang gehört zu genau diesem Nachtrag (Dateiname und Kopf) |
| R2 | Nachtragsnummer, Wert angeboten und eine gültige Anspruchsgrundlage sind vorhanden |
| R3 | Der angebotene Wert steht so in den Eingangsdokumenten |
| R4 | Summe der Positionen in Abschnitt 2 = Wert angeboten |
| R5 | Jede Positionsnummer und jeder Betrag aus Abschnitt 2 und 4 steht im Nachtragsangebot; Ordnungszahlen werden je Stufe verglichen (90.09.0010 = 90.9.10.) |
| R6 | Abschnitt 4 entscheidet nur über angebotene Positionen, nie über mehr als angeboten |
| R7 | Ergebnis vorhanden und passend zu den anerkannten Beträgen |
| R9 | Positionen der Form 90.NN.xxxx gehören zur Gruppe des eigenen NT (90.09.* = NT09, 90.10.* = NT10) |
| R8 | Der Graph hat nur Quellen aus dem aktuellen Eingang benutzt (falls `--quellen` übergeben wird) |
| Q1–Q5 | Beide Modelle: Befund ok, Nachtragsnummer und Angebotssumme laut Eingang passen, Positionen stehen im Eingang und passen zum Thema, beide Modelle sind sich einig |

| Regel | Stellungnahme MKA / BHA / BDA |
|---|---|
| S1 | Die Stellungnahme betrifft genau eine Anzeige (z.B. „MKA 7“) |
| S2 | Jede Datei im Eingang gehört zu dieser Anzeige |
| S3 | Die Stellungnahme nennt keine Anzeige, die nicht im Eingang vorkommt |
| S4 | Positionen und Beträge, die nicht im Eingang stehen, werden als Hinweis gemeldet |
| S5 | Wie R8 |
| Q1–Q6 | Wie oben; zusätzlich darf keines der Modelle „fremde Inhalte“ finden |

## Aufruf

```
python -m nt_pruefung.pruefe --art edg --dokument <Formblatt16.docx> --eingang <Eingangsordner NTxx>
python -m nt_pruefung.pruefe --art stn --dokument <Stellungnahme.docx> --eingang <Eingangsordner> [--anzeige "MKA 7"]
```

Exit-Code 0 = Freigabe, 1 = gestoppt. Der Bericht `<Dokument>_Pruefbericht.json` liegt danach neben dem Dokument.
`--ohne-llm` prüft nur die festen Regeln.

Einstellungen (Umgebungsvariablen):
- `NT_PRUEF_MODELLE`: die beiden Ollama-Modelle, Standard `qwen3.8:27b,qwen4`. An die Namen anpassen, die `ollama list` zeigt.
- `OLLAMA_URL`: Standard `http://localhost:11434`
- `NT_PRUEF_MAX_ZEICHEN`: maximale Länge des Eingangstexts für die Modelle, Standard 60000

## Einbau in `auftrag_dialog.py`

Den Ordner `nt-pruefung` nach `C:\Users\info\HybridAI\nt-pruefung` kopieren. In `auftrag_dialog.py`,
direkt nachdem STN bzw. EdG/Formblatt 16 gespeichert wurde:

```python
import sys
from pathlib import Path
from tkinter import messagebox

sys.path.insert(0, r"C:\Users\info\HybridAI\nt-pruefung")
from nt_pruefung.pruefe import pruefe_und_berichte

freigabe, text = pruefe_und_berichte(art, ausgabe_docx, eingang_ordner)   # art = "edg" oder "stn"
if not freigabe:
    ausgabe_docx = Path(ausgabe_docx)
    ausgabe_docx.rename(ausgabe_docx.with_name(ausgabe_docx.stem + "_GESTOPPT" + ausgabe_docx.suffix))
    messagebox.showerror("Prüfung gestoppt", text)
```

Ein gestopptes Dokument trägt danach `_GESTOPPT` im Namen und kann nicht versehentlich weitergegeben werden.
Wenn der Graph seine Quellen (Pfade oder Datei-Hashes der abgerufenen Abschnitte) mitprotokolliert,
diese als `quellen=[...]` übergeben. Dann greift R8/S5, und Reste aus altem Index oder Cache fallen sofort auf.

## Tests

```
python -m pytest -q tests
```
