import zipfile
from xml.sax.saxutils import escape

import pytest

from nt_pruefung.pruefe import pruefe


def _absatz(t):
    return "<w:p>" + "".join(f"<w:r><w:t>{escape(z)}</w:t></w:r>" if i == 0 else
                             f"<w:r><w:br/></w:r></w:p><w:p><w:r><w:t>{escape(z)}</w:t></w:r>"
                             for i, z in enumerate(t.split("\n"))) + "</w:p>"


def _tabelle(zeilen):
    return "<w:tbl>" + "".join(
        "<w:tr>" + "".join(f"<w:tc>{_absatz(z)}</w:tc>" for z in zeile) + "</w:tr>" for zeile in zeilen
    ) + "</w:tbl>"


def schreibe_docx(pfad, teile):
    body = "".join(_tabelle(t) if isinstance(t, list) else _absatz(t) for t in teile)
    xml = ('<w:document xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main">'
           f"<w:body>{body}</w:body></w:document>")
    with zipfile.ZipFile(pfad, "w") as z:
        z.writestr("word/document.xml", xml)


def formblatt(pfad, nr, wert, pos2, pos4, ergebnis="dem Grunde nach anzuerkennen"):
    schreibe_docx(pfad, [
        [["Nachtragsnummer (AG):", nr, "Nachtragsnummer (AN):", nr],
         ["Nachtragsbezeichnung:", "Absenkung Gleis 1"],
         ["Vertragsänderungsart: (Anspruchsgrundlage)", "§ 2 Abs. 6 VOB/B"],
         ["Wert angeboten (Euro):", wert, "Wert bewertet (Euro):", ""]],
        [["2. Beschreibung der Vertragsänderung - Nachtragsleistung (Bau - Ist):"], ["\n".join(pos2)]],
        [["4. Entscheidung dem Grunde nach, Anspruchsgrundlage, ggf. Gegenforderungen:"],
         ["\n".join([f"Ergebnis: {ergebnis}", "Anspruchsgrundlage: § 2 Abs. 6 VOB/B", *pos4])]],
    ])


NA09 = ("Nachtragsangebot Nr. 09 – Absenkung Gleis 1\n"
        "Pos. 01.10 Gleis absenken 52.000,00 €\nPos. 01.20 Stopfen und Richten 35.202,31 €\n"
        "Angebotssumme netto: 87.202,31 €\n")
NA10 = ("Nachtragsangebot Nr. 10 – Kampfmittelsondierung\n"
        "Pos. 90.10.40 Dokumentation Kampfmittelräumung 3.021,39 €\nSumme 3.021,39 €\n")


def ok_modell(nr="09", summe=87202.31):
    def chat(modell, prompt, schema):
        return {"nr_im_eingang": nr, "thema_eingang": "Absenkung Gleis 1", "summe_angebot_laut_eingang": summe,
                "fremde_inhalte": [], "positionen": [], "befund": "ok", "gruende": []}
    return chat


@pytest.fixture
def eingang09(tmp_path):
    ordner = tmp_path / "eingang"
    ordner.mkdir()
    (ordner / "NA09_Angebot.txt").write_text(NA09, encoding="utf-8")
    return ordner


def regeln(bericht):
    return {b["regel"] for b in bericht["befunde"] if b["schwere"] == "fehler"}


def test_richtiges_formblatt_wird_freigegeben(tmp_path, eingang09):
    fb = tmp_path / "fb.docx"
    formblatt(fb, "09", "87.202,31 €",
              ["Pos. 01.10 – Gleis absenken – 52.000,00 €", "Pos. 01.20 – Stopfen und Richten – 35.202,31 €"],
              ["Pos. 01.10: anerkannt – 52.000,00 €", "Pos. 01.20: anerkannt – 35.202,31 €"])
    freigabe, bericht = pruefe("edg", fb, eingang09, chat=ok_modell())
    assert freigabe, bericht["befunde"]


def test_nt09_mit_nt10_positionen_wird_gestoppt(tmp_path, eingang09):
    """Der echte Fehlerfall: Kopf von NT09, Positionen von NT10 (aus altem Index/Cache)."""
    fb = tmp_path / "fb.docx"
    formblatt(fb, "09", "87.202,31 €",
              ["Pos. 90.10.40 – Dokumentation Kampfmittelräumung – 3.021,39 €"],
              ["Pos. 90.10.40: anerkannt – 3.021,39 €"])
    freigabe, bericht = pruefe("edg", fb, eingang09, mit_llm=False)
    assert not freigabe
    assert {"R4", "R5", "R9"} <= regeln(bericht)


def test_vermischter_eingang_wird_gestoppt(tmp_path, eingang09):
    (eingang09 / "NA10_Angebot.txt").write_text(NA10, encoding="utf-8")
    fb = tmp_path / "fb.docx"
    formblatt(fb, "09", "87.202,31 €",
              ["Pos. 01.10 – Gleis absenken – 52.000,00 €", "Pos. 01.20 – Stopfen und Richten – 35.202,31 €"],
              ["Pos. 01.10: anerkannt – 52.000,00 €"])
    freigabe, bericht = pruefe("edg", fb, eingang09, mit_llm=False)
    assert not freigabe
    assert "R1" in regeln(bericht)


def test_quelle_aus_altem_index_wird_gestoppt(tmp_path, eingang09):
    fb = tmp_path / "fb.docx"
    formblatt(fb, "09", "87.202,31 €",
              ["Pos. 01.10 – Gleis absenken – 52.000,00 €", "Pos. 01.20 – Stopfen und Richten – 35.202,31 €"],
              ["Pos. 01.10: anerkannt – 52.000,00 €"])
    freigabe, bericht = pruefe("edg", fb, eingang09, quellen=["F:/alt/NA10_Angebot.pdf"], mit_llm=False)
    assert not freigabe and "R8" in regeln(bericht)


@pytest.mark.parametrize("modelle,erwartet", [
    ((ok_modell(), ok_modell()), True),
    ((ok_modell(), ok_modell(nr="10")), False),           # ein Modell sieht anderen Nachtrag
    ((ok_modell(), ok_modell(summe=40079.90)), False),    # Modelle uneinig über Summe
])
def test_doppelpruefung_beide_modelle_muessen_zustimmen(tmp_path, eingang09, modelle, erwartet):
    fb = tmp_path / "fb.docx"
    formblatt(fb, "09", "87.202,31 €",
              ["Pos. 01.10 – Gleis absenken – 52.000,00 €", "Pos. 01.20 – Stopfen und Richten – 35.202,31 €"],
              ["Pos. 01.10: anerkannt – 52.000,00 €"])
    antworten = dict(zip(["qwen3.8:27b", "qwen4"], modelle))
    freigabe, _ = pruefe("edg", fb, eingang09, chat=lambda m, p, s: antworten[m](m, p, s))
    assert freigabe is erwartet


def test_modell_nicht_erreichbar_heisst_keine_freigabe(tmp_path, eingang09):
    fb = tmp_path / "fb.docx"
    formblatt(fb, "09", "87.202,31 €",
              ["Pos. 01.10 – Gleis absenken – 52.000,00 €", "Pos. 01.20 – Stopfen und Richten – 35.202,31 €"],
              ["Pos. 01.10: anerkannt – 52.000,00 €"])

    def chat(modell, prompt, schema):
        raise ConnectionError("Ollama läuft nicht")
    freigabe, bericht = pruefe("edg", fb, eingang09, chat=chat)
    assert not freigabe and "Q1" in regeln(bericht)


def test_stn_mit_fremder_anzeige_wird_gestoppt(tmp_path):
    ordner = tmp_path / "eingang"
    ordner.mkdir()
    (ordner / "MKA07.txt").write_text("Mehrkostenanzeige Nr. 07 – Leitungsfund km 2,4", encoding="utf-8")
    (ordner / "MKA08.txt").write_text("Mehrkostenanzeige Nr. 08 – Sperrpause verschoben", encoding="utf-8")
    stn = tmp_path / "STN_MKA07.docx"
    schreibe_docx(stn, ["Stellungnahme zur MKA 07", "Der Leitungsfund ist dem Grunde nach anzuerkennen."])
    freigabe, bericht = pruefe("stn", stn, ordner, mit_llm=False)
    assert not freigabe and "S2" in regeln(bericht)


def test_stn_sauber_wird_freigegeben(tmp_path):
    ordner = tmp_path / "eingang"
    ordner.mkdir()
    (ordner / "MKA07.txt").write_text("Mehrkostenanzeige Nr. 07 – Leitungsfund km 2,4", encoding="utf-8")
    stn = tmp_path / "STN_MKA07.docx"
    schreibe_docx(stn, ["Stellungnahme zur MKA 07", "Der Leitungsfund ist dem Grunde nach anzuerkennen."])

    def chat(modell, prompt, schema):
        return {"nr_im_eingang": "MKA 7", "thema_eingang": "Leitungsfund", "fremde_inhalte": [],
                "positionen": [], "befund": "ok", "gruende": []}
    freigabe, bericht = pruefe("stn", stn, ordner, chat=chat)
    assert freigabe, bericht["befunde"]


def test_oz_schreibweise_im_angebot_wird_erkannt(tmp_path):
    """Angebot schreibt 90.9.10., Formblatt 90.09.0010 – gleiche Position."""
    ordner = tmp_path / "eingang"
    ordner.mkdir()
    (ordner / "NA09.txt").write_text(
        "Nachtragsangebot Nr. 09\n90.9.10. Gleis absenken\n 1,000 psch 52.000,00 52.000,00\n"
        "90.9.20. Stopfen\n 1,000 psch 35.202,31 35.202,31\nAngebotssumme netto 87.202,31\n", encoding="utf-8")
    fb = tmp_path / "fb.docx"
    formblatt(fb, "09", "87.202,31 €",
              ["Pos. 90.09.0010 – Gleis absenken – 52.000,00 €", "Pos. 90.09.0020 – Stopfen – 35.202,31 €"],
              ["Pos. 90.09.0010: anerkannt – 52.000,00 €", "Pos. 90.09.0020: anerkannt – 35.202,31 €"])
    freigabe, bericht = pruefe("edg", fb, ordner, chat=ok_modell())
    assert freigabe, bericht["befunde"]
    # eine Position, die es im Angebot nicht gibt, fällt weiterhin auf
    formblatt(fb, "09", "87.202,31 €",
              ["Pos. 90.09.0030 – Fremd – 87.202,31 €"], ["Pos. 90.09.0030: anerkannt – 87.202,31 €"])
    freigabe, bericht = pruefe("edg", fb, ordner, chat=ok_modell())
    assert not freigabe and "R5" in regeln(bericht)
