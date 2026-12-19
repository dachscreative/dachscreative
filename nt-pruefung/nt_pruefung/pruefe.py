"""Freigabestufe für EdG/Formblatt 16 und Stellungnahmen (feste Regeln + Doppelprüfung Qwen 3.8 / Qwen4).

    python -m nt_pruefung.pruefe --art edg --dokument <Formblatt16.docx> --eingang <Eingangsordner>
    python -m nt_pruefung.pruefe --art stn --dokument <Stellungnahme.docx> --eingang <Eingangsordner>

Exit-Code 0 = Freigabe, 1 = gestoppt. Der Prüfbericht liegt danach neben dem Dokument.
"""
import argparse
import json
import sys
from dataclasses import asdict
from datetime import datetime
from pathlib import Path

from .doppelpruefung import doppelpruefung_edg, doppelpruefung_stn
from .formblatt import lies_eingang, lies_formblatt16
from .regeln import pruefe_regeln
from .stn import lies_stellungnahme, pruefe_regeln_stn


def pruefe(art, dokument, eingang_ordner, quellen=None, mit_llm=True, chat=None, anzeige=None):
    eingang = lies_eingang(eingang_ordner)
    kwargs = {"chat": chat} if chat else {}
    if art == "edg":
        doc = lies_formblatt16(dokument)
        nr = doc.nt_nr
        befunde = pruefe_regeln(doc, eingang, quellen)
        pruefung = doppelpruefung_edg
    elif art == "stn":
        doc = lies_stellungnahme(dokument, anzeige)
        nr = doc.anzeige
        befunde = pruefe_regeln_stn(doc, eingang, quellen)
        pruefung = doppelpruefung_stn
    else:
        raise ValueError(f"unbekannte Art: {art}")

    antworten = {}
    if mit_llm:
        llm_befunde, antworten = pruefung(doc, eingang, **kwargs)
        befunde += llm_befunde
    freigabe = not any(b.schwere == "fehler" for b in befunde)
    bericht = {
        "zeit": datetime.now().isoformat(timespec="seconds"),
        "art": art,
        "dokument": str(dokument),
        "nummer": nr,
        "eingang": [{"datei": str(d.pfad), "sha256": d.sha256} for d in eingang.dateien],
        "ergebnis": "FREIGABE" if freigabe else "GESTOPPT",
        "befunde": [asdict(b) for b in befunde],
        "modellantworten": antworten,
    }
    return freigabe, bericht


def pruefe_und_berichte(art, dokument, eingang_ordner, **kwargs):
    """Für auftrag_dialog.py: prüft, schreibt den Bericht neben das Dokument, gibt (freigabe, kurztext) zurück."""
    dokument = Path(dokument)
    freigabe, bericht = pruefe(art, dokument, eingang_ordner, **kwargs)
    ziel = dokument.with_name(dokument.stem + "_Pruefbericht.json")
    ziel.write_text(json.dumps(bericht, ensure_ascii=False, indent=2), encoding="utf-8")
    zeilen = [f"{bericht['ergebnis']}  {art.upper()} {bericht['nummer']}  ({ziel.name})"]
    zeilen += [f"  [{b['schwere']}] {b['regel']}: {b['text']}" for b in bericht["befunde"]]
    return freigabe, "\n".join(zeilen)


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--art", required=True, choices=["edg", "stn"])
    ap.add_argument("--dokument", required=True, type=Path, help="Formblatt 16 (.docx) bzw. Stellungnahme")
    ap.add_argument("--eingang", required=True, type=Path)
    ap.add_argument("--anzeige", help='nur STN: z.B. "MKA 7", falls nicht im Kopf der Stellungnahme erkennbar')
    ap.add_argument("--quellen", type=Path, help="JSON-Liste der Quellen (Pfade/Hashes), die der Graph benutzt hat")
    ap.add_argument("--ohne-llm", action="store_true", help="nur feste Regeln (z.B. wenn Ollama nicht läuft)")
    args = ap.parse_args(argv)

    quellen = json.loads(args.quellen.read_text(encoding="utf-8")) if args.quellen else None
    freigabe, text = pruefe_und_berichte(args.art, args.dokument, args.eingang, quellen=quellen,
                                         mit_llm=not args.ohne_llm, anzeige=args.anzeige)
    print(text)
    return 0 if freigabe else 1


if __name__ == "__main__":
    sys.exit(main())
