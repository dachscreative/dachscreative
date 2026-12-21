"""Findet alle Dateien, in denen ein Suchbegriff steckt, auch in .docx/.xlsx, JSON, Caches und Vektor-DBs.

    python -m nt_pruefung.finde_quelle "MLV-ALI_01030320" C:\\Users\\info\\HybridAI F:\\DB\\01_DB_Project\\Spaichingen

Durchsucht Dateien als Bytes (UTF-8 und UTF-16) und Office-Dateien (ZIP) von innen.
Komprimierte Formate wie Parquet oder Pickle mit Kompression findet es nicht.
"""
import sys
import zipfile
from datetime import datetime
from pathlib import Path

MAX_BYTES = 2 * 1024**3
UEBERSPRINGEN = {".git", "node_modules", "__pycache__", ".venv", "venv"}


def _treffer(daten, muster):
    return any(m in daten for m in muster)


def suche(begriff, wurzeln):
    muster = [begriff.encode("utf-8"), begriff.encode("utf-16-le")]
    for wurzel in wurzeln:
        for pfad in Path(wurzel).rglob("*"):
            if any(t in UEBERSPRINGEN for t in pfad.parts) or not pfad.is_file():
                continue
            try:
                if pfad.stat().st_size > MAX_BYTES:
                    continue
                if zipfile.is_zipfile(pfad):
                    with zipfile.ZipFile(pfad) as z:
                        innen = [n for n in z.namelist() if _treffer(z.read(n), muster)]
                    if innen:
                        yield pfad, ", ".join(innen[:3])
                elif _treffer(pfad.read_bytes(), muster):
                    yield pfad, ""
            except (OSError, zipfile.BadZipFile, RuntimeError):
                continue


def main(argv=None):
    argv = argv or sys.argv[1:]
    if len(argv) < 2:
        print(__doc__)
        return 2
    begriff, wurzeln = argv[0], argv[1:]
    anzahl = 0
    for pfad, innen in suche(begriff, wurzeln):
        geaendert = datetime.fromtimestamp(pfad.stat().st_mtime).strftime("%d.%m.%Y %H:%M")
        print(f"{geaendert}  {pfad}" + (f"  [{innen}]" if innen else ""))
        anzahl += 1
    print(f"{anzahl} Treffer für '{begriff}'")
    return 0


if __name__ == "__main__":
    sys.exit(main())
