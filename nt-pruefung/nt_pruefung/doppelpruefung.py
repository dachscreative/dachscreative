"""Unabhängige Gegenprüfung durch zwei Qwen-Modelle über Ollama.

Beide Modelle bekommen dasselbe Dokument und denselben Eingang, sehen sich gegenseitig nicht,
müssen beide zustimmen und sich über Nummer und (bei EdG) Angebotssumme einig sein.
"""
import json
import os
import urllib.request
from dataclasses import asdict

from .formblatt import euro_text
from .regeln import Befund

OLLAMA_URL = os.environ.get("OLLAMA_URL", "http://localhost:11434")
MODELLE = [m.strip() for m in os.environ.get("NT_PRUEF_MODELLE", "qwen3.8:27b,qwen4").split(",") if m.strip()]
MAX_ZEICHEN = int(os.environ.get("NT_PRUEF_MAX_ZEICHEN", "60000"))

_POSITIONEN = {
    "type": "array",
    "items": {
        "type": "object",
        "properties": {
            "pos_nr": {"type": "string"},
            "steht_im_eingang": {"type": "boolean"},
            "passt_zum_thema": {"type": "boolean"},
        },
        "required": ["pos_nr", "steht_im_eingang", "passt_zum_thema"],
    },
}
_GRUND = {"befund": {"type": "string", "enum": ["ok", "fehler"]},
          "gruende": {"type": "array", "items": {"type": "string"}}}

SCHEMA_EDG = {
    "type": "object",
    "properties": {"nr_im_eingang": {"type": "string"}, "thema_eingang": {"type": "string"},
                   "summe_angebot_laut_eingang": {"type": ["number", "null"]},
                   "positionen": _POSITIONEN, **_GRUND},
    "required": ["nr_im_eingang", "thema_eingang", "summe_angebot_laut_eingang", "positionen", "befund", "gruende"],
}
SCHEMA_STN = {
    "type": "object",
    "properties": {"nr_im_eingang": {"type": "string"}, "thema_eingang": {"type": "string"},
                   "fremde_inhalte": {"type": "array", "items": {"type": "string"}},
                   "positionen": _POSITIONEN, **_GRUND},
    "required": ["nr_im_eingang", "thema_eingang", "fremde_inhalte", "positionen", "befund", "gruende"],
}

PROMPT_EDG = """Du prüfst ein ausgefülltes Formblatt 16 (Entscheidung dem Grunde nach) gegen den Nachtragseingang.
Verlass dich nur auf den EINGANG unten, nicht auf das Formblatt. Prüfe streng:
- nr_im_eingang: Nachtragsnummer des Eingangs (nur die Zahl). thema_eingang: worum geht es?
- summe_angebot_laut_eingang: vom Auftragnehmer angebotene Gesamtsumme in Euro, null wenn nicht eindeutig.
- positionen: jede Position aus dem Formblatt — steht sie wörtlich im Eingang, passt sie zum Thema?
- befund = "fehler", sobald etwas nicht zum Eingang passt (andere Nachtragsnummer, fremde Positionen,
  falsche Summe, anderes Thema). Im Zweifel "fehler".

FORMBLATT 16:
{dokument}

EINGANG (Nachtrag {nr}):
{eingang}
"""

PROMPT_STN = """Du prüfst eine Stellungnahme des Auftraggebers zu einer Anzeige des Auftragnehmers
(MKA, BHA oder BDA) gegen den Eingang dieser Anzeige. Verlass dich nur auf den EINGANG unten. Prüfe streng:
- nr_im_eingang: Art und Nummer der Anzeige im Eingang, z.B. "MKA 07". thema_eingang: worum geht es?
- fremde_inhalte: Sachverhalte, Positionen, Beträge oder Daten in der Stellungnahme, die nicht aus diesem
  Eingang stammen (z.B. aus einer anderen Anzeige oder einem Nachtrag). Leer, wenn keine.
- positionen: jede LV-/Nachtragsposition, die die Stellungnahme nennt — steht sie im Eingang, passt sie?
- befund = "fehler", sobald die Stellungnahme etwas behandelt, das nicht zu dieser Anzeige gehört.
  Im Zweifel "fehler".

STELLUNGNAHME:
{dokument}

EINGANG ({nr}):
{eingang}
"""


def ollama_chat(modell, prompt, schema):
    daten = json.dumps({
        "model": modell,
        "messages": [{"role": "user", "content": prompt}],
        "stream": False,
        "format": schema,
        "options": {"temperature": 0, "num_ctx": 32768},
    }).encode()
    anfrage = urllib.request.Request(f"{OLLAMA_URL}/api/chat", data=daten,
                                     headers={"Content-Type": "application/json"})
    with urllib.request.urlopen(anfrage, timeout=900) as antwort:
        return json.loads(json.loads(antwort.read())["message"]["content"])


def _nr(text):
    return "".join(text.split()).upper().lstrip("0")


def _zwei_modelle(prompt, schema, chat, modelle, eingangstext, befunde):
    antworten = {}
    for modell in modelle:
        try:
            antworten[modell] = chat(modell, prompt, schema)
        except Exception as e:  # Modell nicht erreichbar = keine Freigabe
            befunde.append(Befund("Q1", "fehler", f"{modell}: keine gültige Antwort ({e})"))
    for modell, a in antworten.items():
        if a["befund"] != "ok":
            befunde.append(Befund("Q1", "fehler", f"{modell}: {'; '.join(a['gruende']) or 'befund fehler'}"))
        for p in a["positionen"]:
            if not p["steht_im_eingang"]:
                befunde.append(Befund("Q4", "fehler", f"{modell}: Pos. {p['pos_nr']} nicht im Eingang"))
            elif not p["passt_zum_thema"]:
                befunde.append(Befund("Q4", "fehler", f"{modell}: Pos. {p['pos_nr']} passt nicht zum Thema"))
    if len(modelle) == 2 and len(antworten) == 2:
        a, b = antworten.values()
        if _nr(a["nr_im_eingang"]) != _nr(b["nr_im_eingang"]):
            befunde.append(Befund("Q5", "fehler", f"Modelle uneinig über die Nummer: "
                                  f"{a['nr_im_eingang']} / {b['nr_im_eingang']}"))
    return antworten


def _eingang_gekuerzt(eingang, befunde):
    text = eingang.text
    if len(text) > MAX_ZEICHEN:
        befunde.append(Befund("Q0", "hinweis", f"Eingang auf {MAX_ZEICHEN} Zeichen gekürzt"))
        text = text[:MAX_ZEICHEN]
    return text


def doppelpruefung_edg(fb, eingang, chat=ollama_chat, modelle=None):
    modelle = modelle or MODELLE
    befunde = []
    eingangstext = _eingang_gekuerzt(eingang, befunde)
    d = asdict(fb)
    d["wert_angeboten"] = euro_text(fb.wert_angeboten) if fb.wert_angeboten is not None else None
    prompt = PROMPT_EDG.format(dokument=json.dumps(d, ensure_ascii=False, indent=1), nr=fb.nt_nr,
                               eingang=eingangstext)
    antworten = _zwei_modelle(prompt, SCHEMA_EDG, chat, modelle, eingangstext, befunde)

    for modell, a in antworten.items():
        if _nr(a["nr_im_eingang"]) != fb.nt_nr:
            befunde.append(Befund("Q2", "fehler",
                                  f"{modell}: Eingang ist Nachtrag {a['nr_im_eingang']}, Formblatt sagt {fb.nt_nr}"))
        s = a["summe_angebot_laut_eingang"]
        if s is None or fb.wert_angeboten is None or abs(s - fb.wert_angeboten) > 0.01:
            befunde.append(Befund("Q3", "fehler", f"{modell}: Angebotssumme laut Eingang "
                                  f"{euro_text(s) if s is not None else 'unklar'} €"))
    if len(antworten) == 2:
        sa, sb = (a["summe_angebot_laut_eingang"] for a in antworten.values())
        if sa is None or sb is None or abs(sa - sb) > 0.01:
            befunde.append(Befund("Q5", "fehler", "Modelle uneinig über die Angebotssumme"))
    return befunde, antworten


def doppelpruefung_stn(stn, eingang, chat=ollama_chat, modelle=None):
    modelle = modelle or MODELLE
    befunde = []
    eingangstext = _eingang_gekuerzt(eingang, befunde)
    prompt = PROMPT_STN.format(dokument=stn.text[:MAX_ZEICHEN], nr=stn.anzeige, eingang=eingangstext)
    antworten = _zwei_modelle(prompt, SCHEMA_STN, chat, modelle, eingangstext, befunde)

    for modell, a in antworten.items():
        if _nr(a["nr_im_eingang"]) != _nr(stn.anzeige):
            befunde.append(Befund("Q2", "fehler",
                                  f"{modell}: Eingang ist {a['nr_im_eingang']}, Stellungnahme zu {stn.anzeige}"))
        for f in a["fremde_inhalte"]:
            befunde.append(Befund("Q6", "fehler", f"{modell}: fremder Inhalt: {f}"))
    return befunde, antworten
