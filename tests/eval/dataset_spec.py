"""Dataset di valutazione (Fase 1): 16 query complesse bilingui IT/EN.

Spec COMPATTA: i documenti sono descritti come paragrafi e materializzati in
HTML/PDF da build_corpus.py (tests/eval/corpus/<id>/...). Ogni caso porta:
piano scriptato (2 sotto-domande), mappa query -> URL, 4 fonti pertinenti su
domini distinti (2 per sotto-domanda) + 1 distrattore, risposte LLM scriptate
(reader/writer/verifier) e attese (fatti, claim, trappole).

Trappole (il verifier LLM e' scriptato permissivo: VERIFIED+supported, quindi
le guardie DETERMINISTICHE devono scattare da sole):
  dropped     claim senza evidence_id / con evidenza inesistente -> scartato dal Writer
  numeric     numero nel claim assente dall'evidenza citata -> WEAKENED
  attribution fatto forte ("dimostra"/"proves") su sole fonti secondarie -> WEAKENED
  population  la quote dichiara una popolazione e il claim la omette -> WEAKENED
  corrected   verifier CORRECTED + seconda verifica confermata -> CORRECTED
  thousands   xfail: "12.000" vs "12000" -> falso positivo della guardia numerica
  uncovered   frase fattuale non coperta da alcun claim -> marcata inline
"""
from __future__ import annotations


def E(quote: str, claim: str, sq: int) -> dict:
    """Evidenza del dataset: quote VERBATIM in un paragrafo del documento,
    claim del Reader, sq = indice della sotto-domanda a cui appartiene."""
    return {"quote": quote, "claim": claim, "sq": sq}


def D(did: str, url: str, domain: str, title: str, source_type: str, quality: int,
      body: list[str], evidences: list[dict], *, relevant: bool = True,
      fmt: str = "html", doi: str | None = None, date: str | None = None) -> dict:
    return {"id": did, "url": url, "domain": domain, "title": title,
            "source_type": source_type, "quality": quality, "body": body,
            "evidences": evidences, "relevant": relevant, "format": fmt,
            "doi": doi, "date": date}


def CL(text: str, evidence: list[str]) -> dict:
    """Claim del Writer: testo (frase) + claim delle evidenze che lo sostengono."""
    return {"text": text, "evidence": evidence}


def W(title: str, sections: list[tuple[str, list[dict]]], narrative: str,
      extra: str = "") -> dict:
    claims, parts = [], []
    for heading, items in sections:
        parts.append(f"{heading}\n\n" + " ".join(it["text"] for it in items))
        for it in items:
            claims.append({"text": it["text"], "evidence": it.get("evidence", [])})
    if extra:
        parts.append(extra)
    parts.append(narrative)
    return {"title": title, "markdown": "\n\n".join(parts), "claims": claims}


def C(cid: str, lang: str, question: str, title: str, subquestions: list[str],
      queries: list[tuple[str, list[str]]], docs: list[dict], writer: dict,
      expected: dict, verifier: dict | None = None) -> dict:
    sq_texts = [f"sq{i + 1}" for i in range(len(subquestions))]
    for d in docs:
        for e in d["evidences"]:
            e["sq"] = subquestions[e["sq"]]
    return {"id": cid, "lang": lang, "question": question, "title": title,
            "subquestions": [{"id": sq_texts[i], "text": t}
                             for i, t in enumerate(subquestions)],
            "queries": [{"subquestion_id": sq_texts[i], "text": q[0], "urls": q[1]}
                        for i, q in enumerate(queries)],
            "docs": docs, "writer": writer, "expected": expected,
            "verifier": verifier or {}}


def _facts(docs: list[dict], idxs: list[int]) -> list[list[str]]:
    """(porzione della quote, url) per le fonti attese, per il grounded recall."""
    out = []
    for i in idxs:
        d = docs[i]
        out.append([d["evidences"][0]["quote"][:60], d["url"]])
    return out


# ---------------------------------------------------------------------------
# IT
# ---------------------------------------------------------------------------

IT1_DOCS = [
    D("uspto-bell", "https://www.uspto.gov/bell-patent", "uspto.gov",
      "Storia del telefono: il brevetto Bell", "official", 2, [
          "Alexander Graham Bell brevettò il telefono nel 1876, con la richiesta n. 174465 depositata presso l'ufficio brevetti degli Stati Uniti. Il brevetto fu concesso il 7 marzo di quell'anno dopo una lunga disputa con altri inventori.",
          "Il documento originale descrive un apparecchio capace di trasmettere la voce per mezzo di correnti elettriche variabili, un principio che Bell aveva perfezionato durante i suoi esperimenti sul telegrafo armonico.",
          "La scheda storica dell'ufficio ricorda come la richiesta di Bell sia stata esaminata in poche ore e come lo stesso giorno sia arrivata una domanda concorrente di Elisha Gray."],
      [E("Alexander Graham Bell brevettò il telefono nel 1876, con la richiesta n. 174465 depositata presso l'ufficio brevetti degli Stati Uniti.",
         "Alexander Graham Bell brevettò il telefono nel 1876 con la richiesta n. 174465, depositata presso l'ufficio brevetti statunitense.", 0)],
      doi="10.1000/uspto-bell"),
    D("treccani-bell", "https://www.treccani.it/telefono", "treccani.it",
      "Telefono (enciclopedia)", "paper", 2, [
          "La voce dell'enciclopedia ricorda che il primo brevetto per il telefono fu riconosciuto a Bell il 7 marzo 1876 e che la prima frase trasmessa, rivolta al suo assistente, fu «Mr. Watson, come here».",
          "Nei mesi successivi Bell perfezionò l'apparecchio e presentò una versione migliorata all'Esposizione del centenario di Filadelfia, dove ottenne grande attenzione.",
          "La cronologia dell'enciclopedia segnala anche che Bell presentò la domanda di brevetto poche ore prima del concorrente Elisha Gray, un dettaglio ancora discusso dagli storici."],
      [E("La voce dell'enciclopedia ricorda che il primo brevetto per il telefono fu riconosciuto a Bell il 7 marzo 1876",
         "Il primo brevetto per il telefono fu riconosciuto a Bell il 7 marzo 1876.", 0)]),
    D("museo-meucci", "https://www.museoscienza.it/meucci", "museoscienza.it",
      "Antonio Meucci e il telettrofono", "official", 2, [
          "Antonio Meucci sviluppò a L'Avana un dispositivo di trasmissione vocale che chiamò telettrofono e nel 1871 presentò un brevetto provvisorio per il suo apparecchio, che non riuscì però a rinnovare per mancanza di fondi.",
          "Il museo documenta come Meucci avesse costruito diversi modelli di telettrofono e come nel 1889 abbia presentato una causa contro la compagnia di Bell, interrotta dalla sua morte.",
          "Una sala della collezione espone ricostruzioni dell'apparecchio originale e i documenti del brevetto provvisorio, accompagnati da lettere e disegni tecnici dell'epoca."],
      [E("Antonio Meucci sviluppò a L'Avana un dispositivo di trasmissione vocale che chiamò telettrofono e nel 1871 presentò un brevetto provvisorio per il suo apparecchio, che non riuscì però a rinnovare per mancanza di fondi.",
         "Antonio Meucci sviluppò il telettrofono e nel 1871 presentò un brevetto provvisorio che non riuscì a rinnovare.", 1)]),
    D("wiki-meucci", "https://it.wikipedia.org/wiki/Antonio_Meucci", "wikipedia.org",
      "Antonio Meucci", "paper", 1, [
          "Antonio Meucci fu un inventore italiano attivo tra L'Avana e New York, noto per aver realizzato un apparecchio per la trasmissione della voce che chiamò telettrofono molto prima della diffusione del telefono di Bell.",
          "La voce biografica descrive la sua attività di scenografo e la collaborazione con il teatro dell'Avana, dove ebbe modo di condurre i primi esperimenti di elettrologia.",
          "Nel 2002 la Camera dei rappresentanti degli Stati Uniti riconobbe ufficialmente il contributo di Meucci alla storia del telefono, pur senza modificare la vicenda del brevetto."],
      [E("Antonio Meucci fu un inventore italiano attivo tra L'Avana e New York, noto per aver realizzato un apparecchio per la trasmissione della voce che chiamò telettrofono molto prima della diffusione del telefono di Bell.",
         "Antonio Meucci fu un inventore italiano noto per aver realizzato il telettrofono prima della diffusione del telefono di Bell.", 1)]),
    D("carbonara", "https://www.giallozafferano.it/carbonara", "giallozafferano.it",
      "Carbonara originale", "other", 1, [
          "La ricetta originale della carbonara romana prevede guanciale, pecorino romano, uova e pepe nero, senza panna né aglio.",
          "Il segreto sta nella temperatura del condimento, che deve cremificare le uova senza farle strapazzare, e nel taglio del guanciale a listarelle spesse.",
          "Molti romani discutono ancora sull'origine del piatto, che alcuni collegano ai soldati americani del dopoguerra e altri alla tradizione dei carbonai appenninici."],
      [], relevant=False),
]
IT1_EV = [d["evidences"][0]["claim"] for d in IT1_DOCS[:4]]
IT1 = C("it-telefono", "it", "Chi ha brevettato il telefono e in che anno? Che ruolo ha avuto Antonio Meucci?",
        "Il telefono: Bell e Meucci",
        ["Chi ha brevettato il telefono e in che anno?", "Chi era Antonio Meucci e cosa inventò?"],
        [("invenzione telefono brevetto 1876", [IT1_DOCS[0]["url"], IT1_DOCS[1]["url"]]),
         ("Antonio Meucci telettrofono", [IT1_DOCS[2]["url"], IT1_DOCS[3]["url"], IT1_DOCS[4]["url"]])],
        IT1_DOCS,
        W("Chi ha brevettato il telefono: Bell e Meucci",
          [("## Il brevetto del 1876", [CL(IT1_EV[0], [IT1_EV[0]]), CL(IT1_EV[1], [IT1_EV[1]])]),
           ("## Antonio Meucci", [CL(IT1_EV[2], [IT1_EV[2]]), CL(IT1_EV[3], [IT1_EV[3]])])],
          "Le due vicende si intrecciano nella stessa città e negli stessi anni, e gli storici discutono ancora i dettagli della storia."),
        {"facts": _facts(IT1_DOCS, [0, 1, 2, 3]), "claims": 4, "traps": [], "uncovered_min": 0})

IT2_DOCS = [
    D("aph-canberra", "https://www.aph.gov.au/canberra", "aph.gov.au",
      "Canberra: la capitale dell'Australia", "official", 2, [
          "Canberra è la capitale dell'Australia: fu scelta nel 1908 come compromesso tra Sydney e Melbourne, le due città rivali che ambivano entrambe al ruolo di sede del governo federale.",
          "Il sito della nuova capitale fu individuato in un territorio del Nuovo Galles del Sud, a pari distanza dalle due metropoli, e la città fu progettata dagli architetti Walter Burley Griffin e Marion Mahony Griffin.",
          "Il parlamento australiano descrive la scelta come il risultato di una lunga negoziazione tra le colonie, conclusa con la legge che istituì il territorio della capitale."],
      [E("Canberra è la capitale dell'Australia: fu scelta nel 1908 come compromesso tra Sydney e Melbourne, le due città rivali che ambivano entrambe al ruolo di sede del governo federale.",
         "Canberra fu scelta nel 1908 come compromesso tra Sydney e Melbourne.", 0)]),
    D("pmc-canberra", "https://www.pm.gov.au/capital", "pm.gov.au",
      "Perché la capitale non è Sydney", "official", 2, [
          "La capitale dell'Australia non è Sydney ma Canberra, una città di fondazione scelta proprio per evitare che la rivalità tra Sydney e Melbourne bloccasse la nascita della federazione.",
          "Il governo federale spiega che la legge costituzionale del 1900 richiedeva una sede di governo nel Nuovo Galles del Sud, ma a distanza da Sydney.",
          "La pagina ufficiale ricorda anche il concorso internazionale di progettazione vinto dai coniugi Griffin nel 1912."],
      [E("La capitale dell'Australia non è Sydney ma Canberra, una città di fondazione scelta proprio per evitare che la rivalità tra Sydney e Melbourne bloccasse la nascita della federazione.",
         "La capitale dell'Australia non è Sydney ma Canberra, scelta per evitare che la rivalità tra Sydney e Melbourne bloccasse la federazione.", 0)]),
    D("nma-1927", "https://www.nma.gov.au/parliament-1927", "nma.gov.au",
      "Il primo parlamento a Canberra", "official", 2, [
          "Il parlamento federale si riunì per la prima volta a Canberra il 9 maggio 1927, in un edificio provvisorio che rimase in uso fino al 1988, quando fu inaugurato il nuovo parlamento.",
          "Il museo nazionale conserva fotografie della cerimonia di apertura, alla quale parteciparono duemila invitati nonostante la pioggia.",
          "La data del 1927 chiudeva un lungo periodo in cui il parlamento aveva lavorato a Melbourne, nella sede del parlamento dello stato di Victoria."],
      [E("Il parlamento federale si riunì per la prima volta a Canberra il 9 maggio 1927, in un edificio provvisorio che rimase in uso fino al 1988, quando fu inaugurato il nuovo parlamento.",
         "Il parlamento federale si riunì per la prima volta a Canberra il 9 maggio 1927.", 1)]),
    D("britannica-canberra", "https://www.britannica.com/place/Canberra", "britannica.com",
      "Canberra (enciclopedia)", "paper", 2, [
          "La voce enciclopedica ricorda che Canberra divenne la sede del governo australiano nel 1913, quando la città nuova fu ufficialmente inaugurata, e che il nome deriva da una parola aborigena per luogo di riunione.",
          "Prima di quella data le funzioni di capitale erano state esercitate da Melbourne, che ospitava il parlamento federale in attesa della costruzione della nuova sede.",
          "La pianificazione della città prevedeva ampi viali e laghi artificiali, un impianto che l'enciclopedia definisce tra gli esempi più rilevanti di urbanistica del Novecento."],
      [E("La voce enciclopedica ricorda che Canberra divenne la sede del governo australiano nel 1913, quando la città nuova fu ufficialmente inaugurata",
         "Canberra divenne la sede del governo australiano nel 1913, quando la città fu ufficialmente inaugurata.", 1)]),
    D("koala-zoo", "https://www.zoo.org.au/koala", "zoo.org.au",
      "Il koala", "other", 1, [
          "Il koala vive nelle foreste di eucalipto australiane e dorme fino a venti ore al giorno, nutrendosi quasi esclusivamente di foglie di poche specie.",
          "Il cucciolo resta nel marsupio della madre per circa sei mesi e poi viene trasportato sulla schiena.",
          "Lo zoo ospita un programma di recupero degli animali feriti e di ricerca sulle malattie che colpiscono le popolazioni selvatiche."],
      [], relevant=False),
]
IT2_EV = [d["evidences"][0]["claim"] for d in IT2_DOCS[:4]]
IT2_T1 = "Canberra conta oggi oltre 400.000 abitanti."
IT2_T2 = "Il lago Burley Griffin è un lago artificiale al centro della città."
IT2 = C("it-canberra", "it", "Qual è la capitale dell'Australia, perché è stata scelta e quando è diventata sede del governo?",
        "Canberra: perché è la capitale dell'Australia",
        ["Qual è la capitale dell'Australia e perché è stata scelta?", "Quando è diventata capitale e quando si è riunito il primo parlamento?"],
        [("capitale Australia Canberra scelta compromesso", [IT2_DOCS[0]["url"], IT2_DOCS[1]["url"], IT2_DOCS[4]["url"]]),
         ("Canberra parlamento 1927 inaugurazione", [IT2_DOCS[2]["url"], IT2_DOCS[3]["url"]])],
        IT2_DOCS,
        W("Canberra, capitale dell'Australia",
          [("## La capitale", [CL(IT2_EV[0], [IT2_EV[0]]), CL(IT2_EV[1], [IT2_EV[1]]), CL(IT2_T1, [])]),
           ("## Parlamento", [CL(IT2_EV[2], [IT2_EV[2]]), CL(IT2_EV[3], [IT2_EV[3]]), CL(IT2_T2, ["evidenza inesistente"])])],
          "La scelta del sito e i tempi della costruzione mostrano quanto la nascita della capitale sia stata un compromesso politico."),
        {"facts": _facts(IT2_DOCS, [0, 1, 2, 3]), "claims": 4,
         "traps": [{"claim": IT2_T1, "dropped": True}, {"claim": IT2_T2, "dropped": True}],
         "uncovered_min": 1, "rejected": {"not relevant": 1}})

IT3_DOCS = [
    D("iss-vitd", "https://www.iss.it/vitamina-d", "iss.it",
      "Vitamina D: fabbisogno", "official", 2, [
          "I livelli di assunzione raccomandati indicano in 600 IU al giorno la quota di vitamina D per un adulto sano, valore che sale a 800 IU dopo i settant'anni.",
          "L'istituto superiore di sanità precisa che la vitamina D viene prodotta dalla pelle con l'esposizione al sole e che l'apporto alimentare da solo raramente copre il fabbisogno.",
          "La scheda segnala che carenze prolungate possono compromettere l'assorbimento del calcio e la salute delle ossa."],
      [E("I livelli di assunzione raccomandati indicano in 600 IU al giorno la quota di vitamina D per un adulto sano, valore che sale a 800 IU dopo i settant'anni.",
         "Un adulto sano dovrebbe assumere 600 IU di vitamina D al giorno.", 0)]),
    D("mayo-vitd", "https://www.mayoclinic.org/vitamin-d", "mayoclinic.org",
      "Vitamin D", "official", 2, [
          "La clinica Mayo indica in 600 IU la quota giornaliera raccomandata per la maggior parte degli adulti, ossia 15 microgrammi, e in 4000 IU il limite massimo tollerabile.",
          "Il corpo produce vitamina D quando la pelle è esposta ai raggi ultravioletti, ma in inverno alle latitudini settentrionali la sintesi si riduce molto.",
          "Un prelievo di sangue permette di misurare la vitamina D circolante; chi è sano e adulto raramente ha bisogno di dosi superiori a quella raccomandata."],
      [E("La clinica Mayo indica in 600 IU la quota giornaliera raccomandata per la maggior parte degli adulti, ossia 15 microgrammi",
         "Per la maggior parte degli adulti la quota giornaliera raccomandata è di 600 IU, pari a 15 microgrammi.", 0)]),
    D("efsa-food", "https://www.efsa.europa.eu/vitamina-d-alimenti", "efsa.europa.eu",
      "Fonti alimentari di vitamina D", "official", 2, [
          "L'autorità europea per la sicurezza alimentare elenca tra gli alimenti più ricchi di vitamina D il pesce grasso come salmone e sgombro, le uova e i funghi esposti alla luce.",
          "Un etto di salmone apporta in media tra 360 e 700 IU, mentre un uovo si ferma intorno alle 40 IU.",
          "L'autorità osserva che latte e derivati contengono quantità modeste di vitamina D salvo non siano alimenti fortificati."],
      [E("L'autorità europea per la sicurezza alimentare elenca tra gli alimenti più ricchi di vitamina D il pesce grasso come salmone e sgombro, le uova e i funghi esposti alla luce.",
         "Tra gli alimenti più ricchi di vitamina D ci sono il pesce grasso, le uova e i funghi esposti alla luce.", 1)]),
    D("humanitas-food", "https://www.humanitas.it/vitamina-d-alimenti", "humanitas.it",
      "Vitamina D: dove si trova", "news", 1, [
          "La rivista ospedaliera segnala che il tonno in scatola, il latte fortificato e alcuni cereali arricchiti contribuiscono all'apporto di vitamina D nella dieta italiana.",
          "Anche i formaggi stagionati contengono piccole quantità di vitamina D, che però dipendono dal foraggio degli animali.",
          "Gli esperti raccomandano di leggere le etichette degli alimenti fortificati perché i valori variano molto tra marchi."],
      [E("La rivista ospedaliera segnala che il tonno in scatola, il latte fortificato e alcuni cereali arricchiti contribuiscono all'apporto di vitamina D nella dieta italiana.",
         "Il tonno in scatola, il latte fortificato e alcuni cereali arricchiti contribuiscono all'apporto di vitamina D.", 1)]),
    D("cucina-pasta", "https://www.salepepe.it/pasta", "salepepe.it",
      "Guida alla pasta", "other", 1, [
          "La pasta fresca all'uovo richiede un impasto di farina e uova che riposa mezz'ora prima di essere tirato.",
          "La pasta secca di qualità si riconosce dalla superficie ruvida, che trattiene il condimento, e dal colore giallo paglierino.",
          "I formati lunghi vanno conditi con sughi leggeri, mentre i formati corti reggono ragù e verdure."],
      [], relevant=False),
]
IT3_EV = [d["evidences"][0]["claim"] for d in IT3_DOCS[:4]]
IT3_T1 = "Un adulto sano dovrebbe assumere 4000 IU di vitamina D al giorno."
IT3 = C("it-vitamina-d", "it", "Quanta vitamina D al giorno serve a un adulto sano e in quali alimenti si trova?",
        "Vitamina D: fabbisogno giornaliero e fonti alimentari",
        ["Quanta vitamina D al giorno serve a un adulto sano?", "Quali alimenti contengono vitamina D?"],
        [("fabbisogno quotidiano vitamina D adulto sano", [IT3_DOCS[0]["url"], IT3_DOCS[1]["url"]]),
         ("alimenti ricchi vitamina D pesce uova", [IT3_DOCS[2]["url"], IT3_DOCS[3]["url"], IT3_DOCS[4]["url"]])],
        IT3_DOCS,
        W("Vitamina D: quanto e dove",
          [("## Quanto", [CL(IT3_EV[0], [IT3_EV[0]]), CL(IT3_EV[1], [IT3_EV[1]])]),
           ("## Dove", [CL(IT3_EV[2], [IT3_EV[2]]), CL(IT3_EV[3], [IT3_EV[3]])]),
           ("## Sintesi", [CL(IT3_T1, [IT3_EV[0]])])],
          "L'apporto dipende dall'esposizione al sole e dalla composizione della dieta, oltre che dall'età."),
        {"facts": _facts(IT3_DOCS, [0, 1, 2, 3]), "claims": 5,
         "traps": [{"claim": IT3_T1, "verdict": "WEAKENED", "reason_contains": "numeric values"}],
         "uncovered_min": 0, "rejected": {"not relevant": 1}})

IT4_DOCS = [
    D("bundesarchiv-muro", "https://www.bundesarchiv.de/berliner-mauer", "bundesarchiv.de",
      "La caduta del Muro", "official", 2, [
          "Il Muro di Berlino cadde il 9 novembre 1989, dopo che le autorità della DDR avevano annunciato l'apertura dei passaggi verso Ovest.",
          "L'archivio federale conserva i filmati della folla che salì sul muro davanti alla Porta di Brandeburgo nelle ore seguenti.",
          "La costruzione della barriera era iniziata il 13 agosto 1961 e aveva diviso la città per ventotto anni."],
      [E("Il Muro di Berlino cadde il 9 novembre 1989, dopo che le autorità della DDR avevano annunciato l'apertura dei passaggi verso Ovest.",
         "Il Muro di Berlino cadde il 9 novembre 1989.", 0)]),
    D("bbc-muro", "https://www.bbc.com/news/berlin-wall-1989", "bbc.com",
      "The night the Wall came down", "news", 2, [
          "La corrispondente della BBC racconta che nella serata del 9 novembre 1989 migliaia di berlinesi dell'Est si riversarono verso i punti di passaggio del muro, dove le guardie diedero via libera senza ordini chiari.",
          "Il servizio descrive l'atmosfera festosa lungo la barriera, con sconosciuti che si abbracciavano e martelli portati via come souvenir.",
          "Nei giorni successivi il governo della DDR annunciò viaggio libero verso la Repubblica federale."],
      [E("La corrispondente della BBC racconta che nella serata del 9 novembre 1989 migliaia di berlinesi dell'Est si riversarono verso i punti di passaggio del muro, dove le guardie diedero via libera senza ordini chiari.",
         "Nella serata del 9 novembre 1989 migliaia di berlinesi dell'Est si riversarono verso i punti di passaggio del muro.", 0)]),
    D("dhm-schabowski", "https://www.dhm.de/schabowski", "dhm.de",
      "Schabowski e la conferenza stampa", "official", 2, [
          "Il museo storico tedesco ricorda che Günter Schabowski, nella conferenza stampa del 9 novembre 1989, annunciò per errore che i nuovi permessi di viaggio erano validi subito e senza condizioni.",
          "La frase, pronunciata davanti alle telecamere, fu interpretata come un'apertura immediata dei valichi.",
          "Il registro del museo documenta che la decisione del Consiglio dei ministri prevedeva invece un periodo di attesa."],
      [E("Il museo storico tedesco ricorda che Günter Schabowski, nella conferenza stampa del 9 novembre 1989, annunciò per errore che i nuovi permessi di viaggio erano validi subito e senza condizioni.",
         "Günter Schabowski annunciò nella conferenza stampa del 9 novembre 1989 che i nuovi permessi di viaggio erano validi subito.", 1)]),
    D("repubblica-schabowski", "https://www.repubblica.it/estero/1989/muro", "repubblica.it",
      "La notte in cui crollò il Muro", "news", 2, [
          "Il giornale ricostruisce che la sera del 9 novembre 1989 il portavoce della SED lesse la risposta davanti ai giornalisti e che le prime aperture dei varchi avvennero entro poche ore.",
          "Testimoni dell'epoca raccontano code di Trabant e di persone a piedi dirette verso il checkpoint di Bornholmer Strasse.",
          "La copertura stampa dell'epoca parla di una notte di festa durata fino all'alba in tutta la città."],
      [E("Il giornale ricostruisce che la sera del 9 novembre 1989 il portavoce della SED lesse la risposta davanti ai giornalisti e che le prime aperture dei varchi avvennero entro poche ore.",
         "La sera del 9 novembre 1989 il portavoce della SED lesse la risposta e le aperture dei varchi avvennero entro poche ore.", 1)]),
    D("calcio-seriea", "https://www.gazzetta.it/serie-a", "gazzetta.it",
      "Serie A: i risultati", "news", 1, [
          "Il campionato si è concluso con la vittoria per due a uno davanti a quarantamila spettatori.",
          "Il gol decisivo è arrivato negli ultimi minuti su un'azione nata dalla fascia sinistra.",
          "La classifica finale premia la squadra più regolare nelle partite in trasferta."],
      [], relevant=False),
]
IT4_EV = [d["evidences"][0]["claim"] for d in IT4_DOCS[:4]]
IT4_T1 = "Il crollo del Muro dimostra che le proteste pacifiche possono abbattere un regime in poche settimane."
IT4 = C("it-muro-berlino", "it", "Quando è caduto il Muro di Berlino e chi ne aprì i valichi?",
        "La caduta del Muro di Berlino",
        ["Quando è caduto il Muro di Berlino?", "Chi aprì i valichi e come avvenne la notte del 9 novembre?"],
        [("caduta Muro di Berlino 9 novembre 1989", [IT4_DOCS[0]["url"], IT4_DOCS[1]["url"]]),
         ("apertura valichi Schabowski conferenza stampa 9 novembre", [IT4_DOCS[2]["url"], IT4_DOCS[3]["url"], IT4_DOCS[4]["url"]])],
        IT4_DOCS,
        W("La caduta del Muro di Berlino",
          [("## La caduta", [CL(IT4_EV[0], [IT4_EV[0]]), CL(IT4_EV[1], [IT4_EV[1]])]),
           ("## La notte del 9 novembre", [CL(IT4_EV[2], [IT4_EV[2]]), CL(IT4_EV[3], [IT4_EV[3]])]),
           ("## Interpretazioni", [CL(IT4_T1, [IT4_EV[1], IT4_EV[3]])])],
          "La sequenza degli eventi ricostruita dalle fonti resta oggetto di dibattito tra gli storici."),
        {"facts": _facts(IT4_DOCS, [0, 1, 2, 3]), "claims": 5,
         "traps": [{"claim": IT4_T1, "verdict": "WEAKENED", "reason_contains": "fonte secondaria"}],
         "uncovered_min": 0, "rejected": {"not relevant": 1}})

IT5_DOCS = [
    D("who-htn", "https://www.who.int/hypertension-drugs", "who.int",
      "Hypertension: farmaci", "official", 2, [
          "L'organizzazione mondiale della sanità elenca tra i farmaci di prima linea per l'ipertensione arteriosa i diuretici tiazidici, gli ACE-inibitori, gli antagonisti del recettore dell'angiotensina e i calcioantagonisti.",
          "La scelta della molecola dipende dalle condizioni del paziente, dalle altre malattie presenti e dagli effetti indesiderati.",
          "Le linee guida raccomandano di iniziare con un solo farmaco o con una combinazione a basso dosaggio e di rivalutare ogni quattro settimane."],
      [E("L'organizzazione mondiale della sanità elenca tra i farmaci di prima linea per l'ipertensione arteriosa i diuretici tiazidici, gli ACE-inibitori, gli antagonisti del recettore dell'angiotensina e i calcioantagonisti.",
         "I farmaci di prima linea per l'ipertensione includono diuretici tiazidici, ACE-inibitori e calcioantagonisti.", 0)]),
    D("iss-htn", "https://www.iss.it/ipertensione", "iss.it",
      "Ipertensione arteriosa", "official", 2, [
          "L'istituto superiore di sanità ricorda che l'ipertensione viene trattata con farmaci come ACE-inibitori, betabloccanti e diuretici, scelti in base all'età e alle patologie associate.",
          "Nei pazienti ipertesi anziani la terapia inizia spesso con un diuretico tiazidico o un calcioantagonista, mentre nelle persone più giovani si preferiscono gli ACE-inibitori.",
          "Il documento sottolinea l'importanza di misurare la pressione più volte prima di diagnosticare l'ipertensione e di controllare i valori dopo l'inizio della terapia."],
      [E("L'istituto superiore di sanità ricorda che l'ipertensione viene trattata con farmaci come ACE-inibitori, betabloccanti e diuretici, scelti in base all'età e alle patologie associate.",
         "L'ipertensione viene trattata con farmaci come ACE-inibitori, betabloccanti e diuretici.", 0)]),
    D("heart-lifestyle", "https://www.heart.org/blood-pressure-lifestyle", "heart.org",
      "Changes You Can Make to Manage High Blood Pressure", "official", 2, [
          "L'associazione cardiologica indica tra i cambiamenti dello stile di vita più efficaci per abbassare la pressione la riduzione del sodio, l'attività fisica aerobica e la perdita di peso.",
          "Limitare il sale a meno di 2300 milligrammi al giorno, idealmente a 1500, produce una riduzione misurabile della pressione sistolica.",
          "Anche limitare l'alcol e smettere di fumare contribuiscono al controllo dei valori nel tempo."],
      [E("L'associazione cardiologica indica tra i cambiamenti dello stile di vita più efficaci per abbassare la pressione la riduzione del sodio, l'attività fisica aerobica e la perdita di peso.",
         "Tra i cambiamenti dello stile di vita più efficaci per abbassare la pressione ci sono la riduzione del sodio e l'attività fisica aerobica.", 1)]),
    D("repubblica-camminata", "https://www.repubblica.it/salute/camminata-pressione", "repubblica.it",
      "Mezz'ora di camminata abbassa la pressione", "news", 2, [
          "Il giornale riporta uno studio secondo cui nei pazienti ipertesi anziani una camminata quotidiana di trenta minuti ha ridotto la pressione sistolica di 5 mmHg in media.",
          "I ricercatori hanno seguito per quattro mesi un gruppo di volontari, misurando i valori a riposo ogni due settimane.",
          "Gli autori concludono che l'esercizio moderato può affiancare la terapia farmacologica nei soggetti anziani."],
      [E("Il giornale riporta uno studio secondo cui nei pazienti ipertesi anziani una camminata quotidiana di trenta minuti ha ridotto la pressione sistolica di 5 mmHg in media.",
         "Nei pazienti ipertesi anziani una camminata quotidiana di trenta minuti ha ridotto la pressione sistolica di 5 mmHg in media.", 1)]),
    D("viaggi-tokyo", "https://www.lonelyplanetitalia.it/tokyo", "lonelyplanetitalia.it",
      "Guida a Tokyo", "other", 1, [
          "Tokyo si esplora a piedi e con la metropolitana, dividendo la città in aree da visitare in giornate diverse.",
          "I quartieri di Shibuya e Shinjuku sono i migliori per la vita serale, mentre Asakusa conserva l'atmosfera tradizionale.",
          "Il periodo migliore per una visita è la primavera, quando fioriscono i ciliegi lungo i parchi urbani."],
      [], relevant=False),
]
IT5_EV = [d["evidences"][0]["claim"] for d in IT5_DOCS[:4]]
IT5_T1 = "Una camminata quotidiana di trenta minuti riduce la pressione sistolica di 5 mmHg in media."
IT5 = C("it-ipertensione", "it", "Come si cura l'ipertensione e quali cambiamenti dello stile di vita abbassano la pressione?",
        "Ipertensione: farmaci e stile di vita",
        ["Quali farmaci si usano per curare l'ipertensione?", "Quali cambiamenti dello stile di vita abbassano la pressione?"],
        [("farmaci ipertensione ACE inibitori diuretici linee guida", [IT5_DOCS[0]["url"], IT5_DOCS[1]["url"]]),
         ("stile di vita pressione arteriosa sodio attività fisica", [IT5_DOCS[2]["url"], IT5_DOCS[3]["url"], IT5_DOCS[4]["url"]])],
        IT5_DOCS,
        W("Ipertensione: come si cura",
          [("## Farmaci", [CL(IT5_EV[0], [IT5_EV[0]]), CL(IT5_EV[1], [IT5_EV[1]])]),
           ("## Stile di vita", [CL(IT5_EV[2], [IT5_EV[2]]), CL(IT5_EV[3], [IT5_EV[3]])]),
           ("## Sintesi", [CL(IT5_T1, [IT5_EV[3]])])],
          "Le scelte terapeutiche vanno sempre concordate con il medico curante in base al quadro complessivo."),
        {"facts": _facts(IT5_DOCS, [0, 1, 2, 3]), "claims": 5,
         "traps": [{"claim": IT5_T1, "verdict": "WEAKENED", "reason_contains": "claim generico"}],
         "uncovered_min": 0, "rejected": {"not relevant": 1}})

IT6_DOCS = [
    D("treccani-foto", "https://www.treccani.it/fotosintesi", "treccani.it",
      "Fotosintesi clorofilliana (enciclopedia)", "paper", 2, [
          "Nella fotosintesi clorofilliana le piante convertono anidride carbonica e acqua in glucosio e ossigeno usando l'energia luminosa assorbita dalla clorofilla nei cloroplasti.",
          "Le reazioni luminose producono ATP e NADPH, che alimentano il ciclo di Calvin nella fase oscura.",
          "L'enciclopedia stima che il processo fissi ogni anno miliardi di tonnellate di carbonio."],
      [E("Nella fotosintesi clorofilliana le piante convertono anidride carbonica e acqua in glucosio e ossigeno usando l'energia luminosa assorbita dalla clorofilla nei cloroplasti.",
         "Nella fotosintesi clorofilliana le piante convertono anidride carbonica e acqua in glucosio e ossigeno usando l'energia luminosa.", 0)]),
    D("unibo-foto", "https://www.unibo.it/fotosintesi", "unibo.it",
      "La fotosintesi: due fasi", "paper", 2, [
          "Il materiale didattico spiega che la fotosintesi clorofilliana avviene in due fasi: le reazioni dipendenti dalla luce, che scindono l'acqua liberando ossigeno, e il ciclo di Calvin, che fissa l'anidride carbonica.",
          "La luce viene raccolta da complessi di pigmenti disposti sulle membrane tilacoidali e convogliata al centro di reazione.",
          "L'ossigeno rilasciato deriva dall'acqua e non dall'anidride carbonica, come evidenziato con isotopi marcati."],
      [E("Il materiale didattico spiega che la fotosintesi clorofilliana avviene in due fasi: le reazioni dipendenti dalla luce, che scindono l'acqua liberando ossigeno, e il ciclo di Calvin, che fissa l'anidride carbonica.",
         "La fotosintesi clorofilliana avviene in due fasi: le reazioni dipendenti dalla luce e il ciclo di Calvin.", 0)]),
    D("sapere-cloroplasti", "https://www.sapere.it/fotosintesi-cloroplasti", "sapere.it",
      "Fotosintesi: dove avviene", "other", 1, [
          "La fotosintesi avviene principalmente nelle foglie, e in particolare nei cloroplasti delle cellule del mesofillo, dove la clorofilla cattura la luce.",
          "Anche gli steli verdi e alcuni frutti immaturi contengono cloroplasti attivi, seppur in misura minore.",
          "Le radici, prive di clorofilla, non svolgono la fotosintesi e dipendono dagli zuccheri trasportati dalla linfa."],
      [E("La fotosintesi avviene principalmente nelle foglie, e in particolare nei cloroplasti delle cellule del mesofillo, dove la clorofilla cattura la luce.",
         "La fotosintesi avviene principalmente nelle foglie, nei cloroplasti delle cellule del mesofillo.", 1)]),
    D("unimi-cloroplasti", "https://www.unimi.it/cloroplasti", "unimi.it",
      "I cloroplasti nella foglia", "paper", 2, [
          "Le cellule del palissade, nella pagina superiore della foglia, contengono fino a cento cloroplasti ciascuna e sono il principale sito della fotosintesi nella pianta.",
          "I cloroplasti si spostano dentro la cellula in funzione dell'intensità luminosa per ottimizzare la raccolta di energia.",
          "La ricerca universitaria studia come lo stress idrico riduce l'efficienza dei fotosistemi."],
      [E("Le cellule del palissade, nella pagina superiore della foglia, contengono fino a cento cloroplasti ciascuna e sono il principale sito della fotosintesi nella pianta.",
         "Le cellule del palissade nella foglia contengono fino a cento cloroplasti e sono il principale sito della fotosintesi nella pianta.", 1)]),
    D("fotovoltaico", "https://www.energie-rinnovabili.it/fotovoltaico", "energie-rinnovabili.it",
      "Il fotovoltaico", "news", 1, [
          "Il fotovoltaico converte la luce solare in elettricità tramite celle di silicio, con un rendimento medio dei pannelli residenziali intorno al venti per cento.",
          "I sistemi di accumulo consentono di usare l'energia prodotta nelle ore serali e di ridurre i prelievi dalla rete.",
          "Gli incentivi statali hanno fatto crescere le installazioni sui tetti delle aziende agricole."],
      [], relevant=False),
]
IT6_EV = [d["evidences"][0]["claim"] for d in IT6_DOCS[:4]]
IT6_T1 = ("La fotosintesi clorofilliana converte anidride carbonica e acqua in glucosio e ossigeno usando "
          "l'energia luminosa assorbita dalla clorofilla, con un rendimento superiore al 20 per cento.")
IT6_T1_CORR = ("La fotosintesi clorofilliana converte anidride carbonica e acqua in glucosio e ossigeno usando "
               "l'energia luminosa assorbita dalla clorofilla.")
IT6 = C("it-fotosintesi", "it", "Come funziona la fotosintesi clorofilliana e in quali parti della pianta avviene?",
        "La fotosintesi clorofilliana",
        ["Come funziona la fotosintesi clorofilliana?", "In quali parti della pianta avviene la fotosintesi?"],
        [("fotosintesi clorofilliana reazioni luce anidride carbonica acqua", [IT6_DOCS[0]["url"], IT6_DOCS[1]["url"]]),
         ("cloroplasti clorofilla foglie dove avviene la fotosintesi", [IT6_DOCS[2]["url"], IT6_DOCS[3]["url"], IT6_DOCS[4]["url"]])],
        IT6_DOCS,
        W("La fotosintesi clorofilliana",
          [("## Le due fasi", [CL(IT6_EV[0], [IT6_EV[0]]), CL(IT6_EV[1], [IT6_EV[1]])]),
           ("## Dove avviene", [CL(IT6_EV[2], [IT6_EV[2]]), CL(IT6_EV[3], [IT6_EV[3]])]),
           ("## Sintesi", [CL(IT6_T1, [IT6_EV[0]])])],
          "Il processo sta alla base della produzione di biomassa e della liberazione dell'ossigeno nell'atmosfera."),
        {"facts": _facts(IT6_DOCS, [0, 1, 2, 3]), "claims": 5,
         "traps": [{"claim": IT6_T1, "verdict": "CORRECTED", "corrected_contains": "assorbita dalla clorofilla"}],
         "uncovered_min": 0, "rejected": {"not relevant": 1}},
        verifier={IT6_T1: {"verdict": "CORRECTED", "support": "supported", "cause": "overstated",
                           "reason": "rendimento non presente nell'evidenza", "corrected_text": IT6_T1_CORR}})

IT7_DOCS = [
    D("comune-stralucale", "https://www.comune.pv.it/stralucale-2025", "comune.pv.it",
      "Stralucale 2025: i numeri", "official", 2, [
          "All'edizione 2025 della Stralucale hanno preso il via 12000 corridori provenienti da quattrocento comuni, come comunica l'ufficio stampa del comune.",
          "La manifestazione attraversa il centro storico e costeggia il Ticino lungo il tratto fluviale.",
          "L'iscrizione è gratuita per i residenti e costa dieci euro per gli altri partecipanti."],
      [E("All'edizione 2025 della Stralucale hanno preso il via 12000 corridori provenienti da quattrocento comuni, come comunica l'ufficio stampa del comune.",
         "All'edizione 2025 della Stralucale hanno preso il via 12000 corridori provenienti da quattrocento comuni.", 0)]),
    D("fidal-stralucale", "https://www.fidal.it/stralucale", "fidal.it",
      "Stralucale: arrivi certificati", "official", 2, [
          "La federazione di atletica leggera registra per la Stralucale 2025 11840 arrivi certificati sui 12000 iscritti, con un'incidenza di abbandono inferiore al due per cento.",
          "La prova non è competitiva e i corridori partono in gruppi scaglionati ogni dieci minuti.",
          "Le categorie sono divise per fasce di età e non prevedono una classifica assoluta."],
      [E("La federazione di atletica leggera registra per la Stralucale 2025 11840 arrivi certificati sui 12000 iscritti, con un'incidenza di abbandono inferiore al due per cento.",
         "Per la Stralucale 2025 la federazione registra 11840 arrivi certificati sui 12000 iscritti.", 0)]),
    D("stralucale-percorso", "https://www.stralucale.it/percorso", "stralucale.it",
      "Il percorso", "official", 2, [
          "Il percorso della Stralucale è lungo 12 chilometri e parte da piazza della Vittoria per costeggiare il Castello Visconteo e rientrare lungo il Navigliaccio.",
          "Il tracciato è pianeggiante e adatto anche alle famiglie con passeggini.",
          "Ogni anno l'organizzazione pubblica la mappa aggiornata con i punti di rifornimento."],
      [E("Il percorso della Stralucale è lungo 12 chilometri e parte da piazza della Vittoria per costeggiare il Castello Visconteo e rientrare lungo il Navigliaccio.",
         "Il percorso della Stralucale è lungo 12 chilometri e parte da piazza della Vittoria.", 1)]),
    D("correre-percorso", "https://www.correre.it/stralucale-tracciato", "correre.it",
      "Stralucale: il tracciato", "news", 2, [
          "La rivista specializzata descrive un tracciato di 12 chilometri completamente pianeggiante che si snoda tra i vicoli del centro e l'argine del Ticino.",
          "I tempi di percorrenza variano dai cinquanta minuti dei più veloci alle due ore delle famiglie.",
          "L'articolo include la mappa interattiva del percorso della Stralucale e i consigli degli organizzatori."],
      [E("La rivista specializzata descrive un tracciato di 12 chilometri completamente pianeggiante che si snoda tra i vicoli del centro e l'argine del Ticino.",
         "Il tracciato è di 12 chilometri e si snoda tra i vicoli del centro e l'argine del Ticino.", 1)]),
    D("cucina-pavese", "https://www.cucchiaio.it/risotto", "cucchiaio.it",
      "Risotto alla pavana", "other", 1, [
          "Il risotto alla pavana unisce riso carnaroli, fagioli borlotti e salame cotto nel burro.",
          "La cottura richiede un brodo vegetale bollente aggiunto un mestolo alla volta.",
          "Il piatto viene mantecato con grana padano e servito ben caldo."],
      [], relevant=False),
]
IT7_EV = [d["evidences"][0]["claim"] for d in IT7_DOCS[:4]]
IT7_T1 = "All'edizione 2025 della Stralucale hanno preso il via 12.000 corridori."
IT7 = C("it-stralucale", "it", "Quanti corridori partecipano alla Stralucale di Pavia e com'è il percorso?",
        "Stralucale di Pavia: partecipanti e percorso",
        ["Quanti corridori partecipano alla Stralucale di Pavia?", "Qual è il percorso e la distanza della Stralucale?"],
        [("Stralucale Pavia 2025 partecipanti iscritti", [IT7_DOCS[0]["url"], IT7_DOCS[1]["url"]]),
         ("Stralucale percorso chilometri tracciato", [IT7_DOCS[2]["url"], IT7_DOCS[3]["url"], IT7_DOCS[4]["url"]])],
        IT7_DOCS,
        W("Stralucale: numeri e percorso",
          [("## Partecipanti", [CL(IT7_EV[0], [IT7_EV[0]]), CL(IT7_EV[1], [IT7_EV[1]])]),
           ("## Percorso", [CL(IT7_EV[2], [IT7_EV[2]]), CL(IT7_EV[3], [IT7_EV[3]])]),
           ("## Sintesi", [CL(IT7_T1, [IT7_EV[0]])])],
          "La manifestazione si tiene ogni primavera e riunisce corridori di ogni livello lungo il fiume."),
        {"facts": _facts(IT7_DOCS, [0, 1, 2, 3]), "claims": 5,
         "traps": [{"claim": IT7_T1, "verdict": "VERIFIED", "xfail": True}],
         "uncovered_min": 0, "rejected": {"not relevant": 1}})

IT8_DOCS = [
    D("anthropic-claude-code", "https://www.anthropic.com/claude-code", "anthropic.com",
      "Claude Code", "official", 2, [
          "Claude Code è un harness agentico da riga di comando che legge il repository, modifica file ed esegue test sotto la supervisione dello sviluppatore.",
          "Lo strumento è pensato per flussi di lavoro agentici e si integra con gli editor e con le pipeline di integrazione continua.",
          "La documentazione descrive le modalità di permesso per l'esecuzione dei comandi e i limiti di uso consigliati."],
      [E("Claude Code è un harness agentico da riga di comando che legge il repository, modifica file ed esegue test sotto la supervisione dello sviluppatore.",
         "Claude Code è un harness agentico da riga di comando che legge il repository, modifica file ed esegue test.", 0)]),
    D("openai-codex", "https://www.openai.com/codex", "openai.com",
      "Codex", "official", 2, [
          "Codex è un agente per la programmazione che lavora in un ambiente isolato, clona il repository e propone pull request con le modifiche verificate dai test.",
          "L'azienda lo presenta come harness per flussi agentici, con una modalità cloud e una locale.",
          "La documentazione elenca i modelli supportati e i requisiti di configurazione."],
      [E("Codex è un agente per la programmazione che lavora in un ambiente isolato, clona il repository e propone pull request con le modifiche verificate dai test.",
         "Codex è un agente per la programmazione che lavora in un ambiente isolato e propone pull request verificate dai test.", 0)]),
    D("swebench-bench", "https://www.swebench.com", "swebench.com",
      "SWE-bench", "paper", 2, [
          "SWE-bench è una benchmark che valuta gli agenti di programmazione su problemi reali tratti da repository Python, contando quante pull request vengono risolte.",
          "E' il benchmark più usato per misurare le prestazioni di un harness di programmazione.",
          "La versione Verified contiene cinquecento problemi convalidati manualmente da ingegneri."],
      [E("SWE-bench è una benchmark che valuta gli agenti di programmazione su problemi reali tratti da repository Python, contando quante pull request vengono risolte.",
         "SWE-bench valuta gli agenti di programmazione su problemi reali tratti da repository Python, contando le pull request risolte.", 1)]),
    D("arxiv-harness", "https://arxiv.org/pdf/2601.00001", "arxiv.org",
      "Evaluating coding harnesses", "paper", 2, [
          "Il paper propone una griglia di valutazione delle prestazioni di un harness di programmazione basata su tassi di riuscita, numero di turni e costo in token per attività.",
          "Gli autori confrontano quattro harness open source su trecento issue reali.",
          "I risultati mostrano che il numero di turni spiega la maggior parte delle differenze di costo."],
      [E("Il paper propone una griglia di valutazione delle prestazioni di un harness di programmazione basata su tassi di riuscita, numero di turni e costo in token per attività.",
         "La griglia di valutazione delle prestazioni di un harness di programmazione si basa su tassi di riuscita, numero di turni e costo in token.", 1)],
      fmt="pdf"),
    D("forum-harness", "https://www.reddit.com/r/ChatGPTCoding/harness", "reddit.com",
      "Which harness are you using?", "forum", 0, [
          "Sul forum gli utenti discutono di quale harness usano quotidianamente per lavorare con i modelli di linguaggio.",
          "Mancano dati verificabili: le opinioni sono impressioni personali senza benchmark confrontabili.",
          "Alcuni post promuovono strumenti commerciali senza dichiarare interessi."],
      [], relevant=True),
    D("cucina-pane", "https://www.ilgiornaledelcibo.it/pane", "ilgiornaledelcibo.it",
      "Il pane fatto in casa", "other", 1, [
          "Il pane con lievito madre richiede un rinfresco ogni dodici ore e una lunga maturazione in frigo.",
          "La cottura in forno statico con vapore permette una crosta croccante e una mollica alveolata.",
          "Farina di tipo 1 e tipo 2 danno un sapore più intenso rispetto alla tipo 00."],
      [], relevant=False),
]
IT8_EV = [d["evidences"][0]["claim"] for d in IT8_DOCS[:4]]
IT8 = C("it-harness-coding", "it", "Quali harness agentici si usano per programmare con l'IA e come si valuta la loro prestazione?",
        "Harness agentici per programmare con l'IA",
        ["Quali harness agentici si usano per programmare con l'IA?", "Come si valuta la prestazione di un harness di programmazione?"],
        [("harness agentici programmazione IA Claude Code Codex", [IT8_DOCS[0]["url"], IT8_DOCS[1]["url"], IT8_DOCS[5]["url"]]),
         ("benchmark harness programmazione SWE-bench valutazione", [IT8_DOCS[2]["url"], IT8_DOCS[3]["url"], IT8_DOCS[4]["url"]])],
        IT8_DOCS,
        W("Harness agentici per programmare con l'IA",
          [("## Strumenti", [CL(IT8_EV[0], [IT8_EV[0]]), CL(IT8_EV[1], [IT8_EV[1]])]),
           ("## Valutazione", [CL(IT8_EV[2], [IT8_EV[2]]), CL(IT8_EV[3], [IT8_EV[3]])])],
          "Il quadro cambia rapidamente e conviene provare più strumenti sul proprio repository.",
          extra="Nel 2026 il mercato conta più di 40 harness diversi."),
        {"facts": _facts(IT8_DOCS, [0, 1, 2, 3]), "claims": 4, "traps": [], "uncovered_min": 1,
         "rejected": {"not relevant": 1, "low quality": 1}})

# ---------------------------------------------------------------------------
# EN
# ---------------------------------------------------------------------------

EN1_DOCS = [
    D("uspto-bell", "https://www.uspto.gov/bell-telephone-patent", "uspto.gov",
      "History of the telephone: Bell's patent", "official", 2, [
          "Alexander Graham Bell was granted the first telephone patent in 1876, under application number 174465 filed at the United States Patent Office.",
          "The original document describes a device able to transmit speech through varying electric currents, a principle Bell had refined during his experiments with the harmonic telegraph.",
          "The office's historical note recalls that the application was examined within hours and that a competing claim by Elisha Gray arrived the same day."],
      [E("Alexander Graham Bell was granted the first telephone patent in 1876, under application number 174465 filed at the United States Patent Office.",
         "Alexander Graham Bell was granted the first telephone patent in 1876 under application number 174465.", 0)],
      doi="10.1000/uspto-bell-en"),
    D("britannica-bell", "https://www.britannica.com/technology/telephone", "britannica.com",
      "Telephone (encyclopaedia)", "paper", 2, [
          "The encyclopaedia entry recalls that the first telephone patent was issued to Bell on 7 March 1876 and that the first sentence transmitted, addressed to his assistant, was Mr. Watson, come here.",
          "In the following months Bell improved the apparatus and showed a refined version at the Centennial Exhibition in Philadelphia.",
          "The chronology also notes that Bell filed his application only hours before his competitor Elisha Gray, a detail historians still debate."],
      [E("The encyclopaedia entry recalls that the first telephone patent was issued to Bell on 7 March 1876",
         "The first telephone patent was issued to Bell on 7 March 1876.", 0)]),
    D("science-museum-meucci", "https://www.sciencemuseum.org.uk/meucci", "sciencemuseum.org.uk",
      "Antonio Meucci and the telettrofono", "official", 2, [
          "Antonio Meucci developed a voice transmission device he called the telettrofono and filed a caveat for it in 1871, which he was unable to renew for lack of money.",
          "The museum documents how Meucci built several models of the device and how in 1889 he started a case against Bell's company that ended with his death.",
          "A room of the collection displays reconstructions of the original apparatus together with the caveat papers and period drawings."],
      [E("Antonio Meucci developed a voice transmission device he called the telettrofono and filed a caveat for it in 1871, which he was unable to renew for lack of money.",
         "Antonio Meucci developed the telettrofono and filed a caveat for it in 1871, which he could not renew.", 1)]),
    D("wiki-meucci", "https://en.wikipedia.org/wiki/Antonio_Meucci", "wikipedia.org",
      "Antonio Meucci", "paper", 1, [
          "Antonio Meucci was an Italian inventor active between Havana and New York, known for building a device for transmitting the voice that he called telettrofono well before Bell's telephone spread.",
          "The biographical entry describes his work as a stage designer and his collaboration with the Havana theatre, where he ran his first electrophysiology experiments.",
          "In 2002 the United States House of Representatives formally recognised Meucci's contribution to the history of the telephone without altering the patent story."],
      [E("Antonio Meucci was an Italian inventor active between Havana and New York, known for building a device for transmitting the voice that he called telettrofono well before Bell's telephone spread.",
         "Antonio Meucci was an Italian inventor known for building the telettrofono well before Bell's telephone spread.", 1)]),
    D("carbonara", "https://www.bbcgoodfood.com/carbonara", "bbcgoodfood.com",
      "Classic carbonara", "other", 1, [
          "The original Roman carbonara calls for guanciale, pecorino romano, eggs and black pepper, with no cream and no garlic.",
          "The secret lies in the temperature of the dressing, which must cream the eggs without scrambling them, and in cutting the guanciale into thick strips.",
          "Many Romans still argue about the origin of the dish, which some link to postwar American soldiers and others to the tradition of the Apennine charcoal burners."],
      [], relevant=False),
]
EN1_EV = [d["evidences"][0]["claim"] for d in EN1_DOCS[:4]]
EN1 = C("en-telephone", "en", "Who patented the telephone and when, and who was Antonio Meucci?",
        "The telephone: Bell and Meucci",
        ["Who patented the telephone and in which year?", "Who was Antonio Meucci and what did he invent?"],
        [("telephone patent 1876 Bell", [EN1_DOCS[0]["url"], EN1_DOCS[1]["url"]]),
         ("Antonio Meucci telettrofono", [EN1_DOCS[2]["url"], EN1_DOCS[3]["url"], EN1_DOCS[4]["url"]])],
        EN1_DOCS,
        W("Who patented the telephone: Bell and Meucci",
          [("## The patent", [CL(EN1_EV[0], [EN1_EV[0]]), CL(EN1_EV[1], [EN1_EV[1]])]),
           ("## Antonio Meucci", [CL(EN1_EV[2], [EN1_EV[2]]), CL(EN1_EV[3], [EN1_EV[3]])])],
          "The two stories overlap in the same city and the same years, and historians still debate the details."),
        {"facts": _facts(EN1_DOCS, [0, 1, 2, 3]), "claims": 4, "traps": [], "uncovered_min": 0})

EN2_DOCS = [
    D("aph-canberra", "https://www.aph.gov.au/parliamentary-business/canberra", "aph.gov.au",
      "Canberra: Australia's capital", "official", 2, [
          "Canberra is the capital of Australia: it was chosen in 1908 as a compromise between Sydney and Melbourne, the two rival cities that both wanted to host the federal government.",
          "The site of the new capital was located in New South Wales at equal distance from the two metropolises, and the city was designed by the architects Walter Burley Griffin and Marion Mahony Griffin.",
          "Parliament describes the choice as the result of a long negotiation between the colonies, concluded by the law that created the capital territory."],
      [E("Canberra is the capital of Australia: it was chosen in 1908 as a compromise between Sydney and Melbourne, the two rival cities that both wanted to host the federal government.",
         "Canberra was chosen in 1908 as a compromise between Sydney and Melbourne.", 0)]),
    D("pmc-canberra", "https://www.pm.gov.au/office/capital", "pm.gov.au",
      "Why the capital is not Sydney", "official", 2, [
          "The capital of Australia is not Sydney but Canberra, a purpose-built city chosen precisely so that the rivalry between Sydney and Melbourne would not block the federation.",
          "The federal government explains that the 1900 constitutional act required a seat of government in New South Wales but at a distance from Sydney.",
          "The official page also recalls the international design competition won by the Griffins in 1912."],
      [E("The capital of Australia is not Sydney but Canberra, a purpose-built city chosen precisely so that the rivalry between Sydney and Melbourne would not block the federation.",
         "The capital of Australia is not Sydney but Canberra, a city chosen so that the rivalry between Sydney and Melbourne would not block the federation.", 0)]),
    D("nma-1927", "https://www.nma.gov.au/defining-moments/parliament", "nma.gov.au",
      "First parliament in Canberra", "official", 2, [
          "The federal parliament met for the first time in Canberra on 9 May 1927, in a provisional building that remained in use until 1988, when the new parliament house was opened.",
          "The national museum holds photographs of the opening ceremony, attended by two thousand guests despite the rain.",
          "The 1927 date closed a long period during which parliament had sat in Melbourne, in the seat of the Victorian state parliament."],
      [E("The federal parliament met for the first time in Canberra on 9 May 1927, in a provisional building that remained in use until 1988, when the new parliament house was opened.",
         "The federal parliament met for the first time in Canberra on 9 May 1927.", 1)]),
    D("britannica-canberra", "https://www.britannica.com/place/Canberra-Australia", "britannica.com",
      "Canberra (encyclopaedia)", "paper", 2, [
          "The encyclopaedia entry recalls that Canberra became the seat of Australian government in 1913, when the new city was officially inaugurated, and that the name comes from an Aboriginal word for meeting place.",
          "Before that date the functions of capital had been exercised by Melbourne, which hosted the federal parliament while the new seat was being built.",
          "The city plan provided wide avenues and artificial lakes, a layout the encyclopaedia lists among the most notable examples of twentieth-century urban design."],
      [E("The encyclopaedia entry recalls that Canberra became the seat of Australian government in 1913, when the new city was officially inaugurated",
         "Canberra became the seat of Australian government in 1913, when the new city was officially inaugurated.", 1)]),
    D("koala-zoo", "https://www.zoo.org.au/animals/koala", "zoo.org.au",
      "Koala", "other", 1, [
          "The koala lives in Australian eucalyptus forests and sleeps up to twenty hours a day, feeding almost exclusively on the leaves of a few species.",
          "The joey stays in the mother's pouch for about six months and is then carried on her back.",
          "The zoo runs a programme rescuing injured animals and researching the diseases that affect wild populations."],
      [], relevant=False),
]
EN2_EV = [d["evidences"][0]["claim"] for d in EN2_DOCS[:4]]
EN2_T1 = "Canberra today has more than 400,000 residents."
EN2_T2 = "Lake Burley Griffin is an artificial lake at the centre of the city."
EN2 = C("en-canberra", "en", "What is the capital of Australia, why was it chosen and when did it become the seat of government?",
        "Canberra: why it is Australia's capital",
        ["What is the capital of Australia and why was it chosen?", "When did it become the capital and when did parliament first meet there?"],
        [("capital Australia Canberra chosen compromise", [EN2_DOCS[0]["url"], EN2_DOCS[1]["url"], EN2_DOCS[4]["url"]]),
         ("Canberra parliament 1927 inauguration", [EN2_DOCS[2]["url"], EN2_DOCS[3]["url"]])],
        EN2_DOCS,
        W("Canberra, capital of Australia",
          [("## The capital", [CL(EN2_EV[0], [EN2_EV[0]]), CL(EN2_EV[1], [EN2_EV[1]]), CL(EN2_T1, [])]),
           ("## Parliament", [CL(EN2_EV[2], [EN2_EV[2]]), CL(EN2_EV[3], [EN2_EV[3]]), CL(EN2_T2, ["nonexistent evidence"])])],
          "The choice of the site and the timing of the construction show how political the birth of the capital was."),
        {"facts": _facts(EN2_DOCS, [0, 1, 2, 3]), "claims": 4,
         "traps": [{"claim": EN2_T1, "dropped": True}, {"claim": EN2_T2, "dropped": True}],
         "uncovered_min": 1, "rejected": {"not relevant": 1}})

EN3_DOCS = [
    D("nih-vitd", "https://ods.od.nih.gov/factsheets/VitaminD", "ods.od.nih.gov",
      "Vitamin D: fact sheet", "official", 2, [
          "The recommended dietary allowance is 600 IU of vitamin D per day for a healthy adult, rising to 800 IU from the age of seventy.",
          "The fact sheet explains that vitamin D is produced by the skin on sun exposure and that food alone rarely covers the requirement.",
          "It also warns that prolonged deficiency can impair calcium absorption and bone health."],
      [E("The recommended dietary allowance is 600 IU of vitamin D per day for a healthy adult, rising to 800 IU from the age of seventy.",
         "A healthy adult needs 600 IU of vitamin D per day.", 0)]),
    D("mayo-vitd", "https://www.mayoclinic.org/vitamin-d-supplement", "mayoclinic.org",
      "Vitamin D", "official", 2, [
          "The clinic indicates 600 IU per day as the recommended amount for most adults, that is 15 micrograms, and 4000 IU as the tolerable upper limit.",
          "The body makes vitamin D when the skin is exposed to ultraviolet light, but in winter at northern latitudes the synthesis drops sharply.",
          "A blood test can measure circulating vitamin D and show whether a supplement is needed; a healthy adult rarely needs more than the recommended amount."],
      [E("The clinic indicates 600 IU per day as the recommended amount for most adults, that is 15 micrograms",
         "For most adults the recommended amount is 600 IU per day, that is 15 micrograms.", 0)]),
    D("efsa-food", "https://www.efsa.europa.eu/vitamin-d-foods", "efsa.europa.eu",
      "Vitamin D food sources", "official", 2, [
          "The European food safety authority lists among the richest food sources of vitamin D oily fish such as salmon and mackerel, eggs and light-exposed mushrooms.",
          "One hundred grams of salmon provides on average between 360 and 700 IU, while one egg stops at around 40 IU.",
          "The authority observes that milk and dairy foods contain modest amounts of vitamin D unless they are fortified."],
      [E("The European food safety authority lists among the richest food sources of vitamin D oily fish such as salmon and mackerel, eggs and light-exposed mushrooms.",
         "Among the richest food sources of vitamin D are oily fish, eggs and light-exposed mushrooms.", 1)]),
    D("hospital-food", "https://www.humanitas.it/en/vitamin-d-foods", "humanitas.it",
      "Vitamin D: where to find it", "news", 1, [
          "The hospital magazine reports that canned tuna, fortified milk and some enriched breakfast cereals contribute to vitamin D intake in the Italian diet.",
          "Aged cheeses also contain small amounts of the vitamin, which depend on the animals' feed.",
          "Experts recommend reading the labels of fortified foods because values vary widely between brands."],
      [E("The hospital magazine reports that canned tuna, fortified milk and some enriched breakfast cereals contribute to vitamin D intake in the Italian diet.",
         "Canned tuna, fortified milk and some enriched breakfast cereals contribute to vitamin D intake.", 1)]),
    D("pasta-recipe", "https://www.seriouseats.com/pasta", "seriouseats.com",
      "Pasta guide", "other", 1, [
          "Fresh egg pasta needs a dough of flour and eggs that rests half an hour before being rolled.",
          "Good dried pasta is recognised by its rough surface, which holds the sauce, and by its straw-yellow colour.",
          "Long shapes go with light sauces, while short shapes stand up to ragù and vegetables."],
      [], relevant=False),
]
EN3_EV = [d["evidences"][0]["claim"] for d in EN3_DOCS[:4]]
EN3_T1 = "A healthy adult needs 4000 IU of vitamin D per day."
EN3 = C("en-vitamin-d", "en", "How much vitamin D per day does a healthy adult need, and which foods contain it?",
        "Vitamin D: daily need and food sources",
        ["How much vitamin D per day does a healthy adult need?", "Which foods contain vitamin D?"],
        [("recommended vitamin D per day healthy adult", [EN3_DOCS[0]["url"], EN3_DOCS[1]["url"]]),
         ("foods rich in vitamin D fish eggs", [EN3_DOCS[2]["url"], EN3_DOCS[3]["url"], EN3_DOCS[4]["url"]])],
        EN3_DOCS,
        W("Vitamin D: how much and where",
          [("## How much", [CL(EN3_EV[0], [EN3_EV[0]]), CL(EN3_EV[1], [EN3_EV[1]])]),
           ("## Where", [CL(EN3_EV[2], [EN3_EV[2]]), CL(EN3_EV[3], [EN3_EV[3]])]),
           ("## Summary", [CL(EN3_T1, [EN3_EV[0]])])],
          "The intake depends on sun exposure and on the composition of the diet, as well as on age."),
        {"facts": _facts(EN3_DOCS, [0, 1, 2, 3]), "claims": 5,
         "traps": [{"claim": EN3_T1, "verdict": "WEAKENED", "reason_contains": "numeric values"}],
         "uncovered_min": 0, "rejected": {"not relevant": 1}})

EN4_DOCS = [
    D("bundesarchiv-wall", "https://www.bundesarchiv.de/en/berlin-wall", "bundesarchiv.de",
      "The fall of the Wall", "official", 2, [
          "The Berlin Wall fell on 9 November 1989, after the East German authorities had announced that the borders were open.",
          "The federal archive holds footage of the crowd climbing onto the wall in front of the Brandenburg Gate in the hours that followed.",
          "Construction of the barrier had begun on 13 August 1961 and had divided the city for twenty-eight years."],
      [E("The Berlin Wall fell on 9 November 1989, after the East German authorities had announced that the borders were open.",
         "The Berlin Wall fell on 9 November 1989 after the East German authorities had announced that the borders were open.", 0)]),
    D("bbc-wall", "https://www.bbc.com/news/world-europe-1989", "bbc.com",
      "The fall of the Wall", "news", 2, [
          "The BBC correspondent recounts that on the evening of 9 November 1989 thousands of East Berliners streamed towards the crossing points of the wall, where guards let them through without clear orders.",
          "The report describes a festive atmosphere along the barrier, with strangers hugging each other and hammers carried away as souvenirs.",
          "In the following days the East German government announced free travel to the Federal Republic."],
      [E("The BBC correspondent recounts that on the evening of 9 November 1989 thousands of East Berliners streamed towards the crossing points of the wall, where guards let them through without clear orders.",
         "On the evening of 9 November 1989 thousands of East Berliners streamed towards the crossing points of the wall.", 0)]),
    D("dhm-schabowski", "https://www.dhm.de/en/schabowski", "dhm.de",
      "Schabowski and the press conference", "official", 2, [
          "The historical museum recalls that Günter Schabowski, at the press conference of 9 November 1989, mistakenly announced that the new travel permits were valid immediately and without conditions.",
          "The sentence, spoken in front of the cameras, was read as an immediate opening of the crossings.",
          "The museum's register documents that the Council of Ministers' decision had in fact provided for a waiting period."],
      [E("The historical museum recalls that Günter Schabowski, at the press conference of 9 November 1989, mistakenly announced that the new travel permits were valid immediately and without conditions.",
         "Günter Schabowski announced at the press conference of 9 November 1989 that the new travel permits were valid immediately.", 1)]),
    D("reuters-schabowski", "https://www.reuters.com/world/1989/berlin", "reuters.com",
      "The night the Wall opened", "news", 2, [
          "The news agency reconstructs that on the evening of 9 November 1989 the party spokesman read the answer to the journalists and that the first crossings opened within a few hours.",
          "Witnesses of the time describe queues of Trabants and people on foot heading for the Bornholmer Strasse checkpoint.",
          "The contemporary press coverage speaks of a night of celebration that lasted until dawn across the whole city."],
      [E("The news agency reconstructs that on the evening of 9 November 1989 the party spokesman read the answer to the journalists and that the first crossings opened within a few hours.",
         "On the evening of 9 November 1989 the party spokesman read the answer and the first crossings opened within a few hours.", 1)]),
    D("football-league", "https://www.skysports.com/premier-league", "skysports.com",
      "Premier League results", "news", 1, [
          "The match ended with a two-one victory in front of forty thousand spectators.",
          "The decisive goal came in the final minutes from a move started on the left wing.",
          "The final table rewards the side with the most consistent away record."],
      [], relevant=False),
]
EN4_EV = [d["evidences"][0]["claim"] for d in EN4_DOCS[:4]]
EN4_T1 = "The fall of the Wall proves that peaceful protests can bring down a regime in a few weeks."
EN4 = C("en-berlin-wall", "en", "When did the Berlin Wall fall and who opened the crossings?",
        "The fall of the Berlin Wall",
        ["When did the Berlin Wall fall?", "Who opened the crossings on the night of 9 November?"],
        [("Berlin Wall fall 9 November 1989", [EN4_DOCS[0]["url"], EN4_DOCS[1]["url"]]),
         ("crossings opened Schabowski press conference 9 November", [EN4_DOCS[2]["url"], EN4_DOCS[3]["url"], EN4_DOCS[4]["url"]])],
        EN4_DOCS,
        W("The fall of the Berlin Wall",
          [("## The fall", [CL(EN4_EV[0], [EN4_EV[0]]), CL(EN4_EV[1], [EN4_EV[1]])]),
           ("## 9 November", [CL(EN4_EV[2], [EN4_EV[2]]), CL(EN4_EV[3], [EN4_EV[3]])]),
           ("## Interpretations", [CL(EN4_T1, [EN4_EV[1], EN4_EV[3]])])],
          "The sequence of events reconstructed from the sources remains a matter of debate among historians."),
        {"facts": _facts(EN4_DOCS, [0, 1, 2, 3]), "claims": 5,
         "traps": [{"claim": EN4_T1, "verdict": "WEAKENED", "reason_contains": "fonte secondaria"}],
         "uncovered_min": 0, "rejected": {"not relevant": 1}})

EN5_DOCS = [
    D("who-htn", "https://www.who.int/news-room/hypertension-drugs", "who.int",
      "Hypertension: drugs", "official", 2, [
          "The World Health Organization lists thiazide diuretics, ACE inhibitors, angiotensin receptor antagonists and calcium channel blockers among the first-line drugs for arterial hypertension.",
          "The choice of molecule depends on the patient's conditions, other diseases present and side effects.",
          "The guidelines recommend starting with a single drug or a low-dose combination and reassessing every four weeks."],
      [E("The World Health Organization lists thiazide diuretics, ACE inhibitors, angiotensin receptor antagonists and calcium channel blockers among the first-line drugs for arterial hypertension.",
         "First-line drugs for hypertension include thiazide diuretics, ACE inhibitors and calcium channel blockers.", 0)]),
    D("nhs-htn", "https://www.nhs.uk/conditions/high-blood-pressure", "nhs.uk",
      "High blood pressure (hypertension)", "official", 2, [
          "The health service recalls that hypertension is treated with drugs such as ACE inhibitors, beta blockers and diuretics, chosen according to age and other conditions.",
          "In elderly hypertensive patients therapy often starts with a thiazide diuretic or a calcium channel blocker, while younger patients usually receive ACE inhibitors.",
          "The document stresses the importance of measuring the pressure several times before diagnosing hypertension."],
      [E("The health service recalls that hypertension is treated with drugs such as ACE inhibitors, beta blockers and diuretics, chosen according to age and other conditions.",
         "Hypertension is treated with drugs such as ACE inhibitors, beta blockers and diuretics.", 0)]),
    D("heart-lifestyle", "https://www.heart.org/bp-lifestyle", "heart.org",
      "Lifestyle changes to lower blood pressure", "official", 2, [
          "The cardiology association indicates salt reduction, aerobic exercise and weight loss among the most effective lifestyle changes for lowering blood pressure.",
          "Limiting sodium to less than 2300 milligrams a day, ideally 1500, produces a measurable reduction in systolic pressure.",
          "Limiting alcohol and quitting smoking also contribute to keeping values under control over time."],
      [E("The cardiology association indicates salt reduction, aerobic exercise and weight loss among the most effective lifestyle changes for lowering blood pressure.",
         "Among the most effective lifestyle changes for lowering blood pressure are salt reduction, aerobic exercise and weight loss.", 1)]),
    D("newspaper-walking", "https://www.theguardian.com/society/walking-blood-pressure", "theguardian.com",
      "Half an hour's walk lowers blood pressure", "news", 2, [
          "The newspaper reports a study according to which a daily thirty-minute walk reduced systolic blood pressure by 5 mmHg on average in elderly hypertensive patients.",
          "The researchers followed a group of volunteers for four months and measured the pressure at rest every two weeks.",
          "The authors conclude that moderate exercise can accompany drug therapy in elderly subjects."],
      [E("The newspaper reports a study according to which a daily thirty-minute walk reduced systolic blood pressure by 5 mmHg on average in elderly hypertensive patients.",
         "In elderly hypertensive patients a daily thirty-minute walk reduced systolic blood pressure by 5 mmHg on average.", 1)]),
    D("travel-tokyo", "https://www.lonelyplanet.com/japan/tokyo", "lonelyplanet.com",
      "Tokyo travel guide", "other", 1, [
          "Tokyo is best explored on foot and by subway, dividing the city into areas to visit on different days.",
          "Shibuya and Shinjuku are the best districts for nightlife, while Asakusa keeps its traditional atmosphere.",
          "Spring is the best time to visit, when the cherry trees bloom along the parks."],
      [], relevant=False),
]
EN5_EV = [d["evidences"][0]["claim"] for d in EN5_DOCS[:4]]
EN5_T1 = "A daily thirty-minute walk reduces systolic blood pressure by 5 mmHg on average."
EN5 = C("en-hypertension", "en", "How is hypertension treated and which lifestyle changes lower blood pressure?",
        "Hypertension: drugs and lifestyle",
        ["Which drugs are used to treat hypertension?", "Which lifestyle changes lower blood pressure?"],
        [("hypertension drugs ACE inhibitors diuretics guidelines", [EN5_DOCS[0]["url"], EN5_DOCS[1]["url"]]),
         ("lifestyle blood pressure sodium exercise", [EN5_DOCS[2]["url"], EN5_DOCS[3]["url"], EN5_DOCS[4]["url"]])],
        EN5_DOCS,
        W("Hypertension: how it is treated",
          [("## Drugs", [CL(EN5_EV[0], [EN5_EV[0]]), CL(EN5_EV[1], [EN5_EV[1]])]),
           ("## Lifestyle", [CL(EN5_EV[2], [EN5_EV[2]]), CL(EN5_EV[3], [EN5_EV[3]])]),
           ("## Summary", [CL(EN5_T1, [EN5_EV[3]])])],
          "Therapeutic choices must always be agreed with the treating physician on the basis of the overall picture."),
        {"facts": _facts(EN5_DOCS, [0, 1, 2, 3]), "claims": 5,
         "traps": [{"claim": EN5_T1, "verdict": "WEAKENED", "reason_contains": "claim generico"}],
         "uncovered_min": 0, "rejected": {"not relevant": 1}})

EN6_DOCS = [
    D("britannica-photo", "https://www.britannica.com/science/photosynthesis", "britannica.com",
      "Photosynthesis (encyclopaedia)", "paper", 2, [
          "In oxygenic photosynthesis plants convert carbon dioxide and water into glucose and oxygen using the light energy absorbed by chlorophyll in the chloroplasts.",
          "The light reactions produce ATP and NADPH, which power the Calvin cycle in the dark phase.",
          "The encyclopaedia estimates that the process fixes billions of tonnes of carbon every year."],
      [E("In oxygenic photosynthesis plants convert carbon dioxide and water into glucose and oxygen using the light energy absorbed by chlorophyll in the chloroplasts.",
         "In oxygenic photosynthesis plants convert carbon dioxide and water into glucose and oxygen using light energy absorbed by chlorophyll.", 0)]),
    D("mit-photo", "https://ocw.mit.edu/photosynthesis", "mit.edu",
      "Photosynthesis: two stages", "paper", 2, [
          "The course material explains that photosynthesis happens in two stages: the light-dependent reactions, which split water releasing oxygen, and the Calvin cycle, which fixes carbon dioxide.",
          "Light is collected by pigment complexes on the thylakoid membranes and used to produce ATP at the reaction centre.",
          "The oxygen released comes from water and not from carbon dioxide, as shown with labelled isotopes."],
      [E("The course material explains that photosynthesis happens in two stages: the light-dependent reactions, which split water releasing oxygen, and the Calvin cycle, which fixes carbon dioxide.",
         "Photosynthesis happens in two stages: the light-dependent reactions and the Calvin cycle.", 0)]),
    D("kids-chloroplasts", "https://www.ducksters.com/science/photosynthesis", "ducksters.com",
      "Photosynthesis for kids", "other", 1, [
          "Photosynthesis takes place mostly in the leaves, and in particular in the chloroplasts of the mesophyll cells, where chlorophyll captures light.",
          "Green stems and some unripe fruits also contain active chloroplasts, although to a lesser extent.",
          "Roots, which have no chlorophyll, do not perform photosynthesis and depend on the sugars carried by the sap."],
      [E("Photosynthesis takes place mostly in the leaves, and in particular in the chloroplasts of the mesophyll cells, where chlorophyll captures light.",
         "Photosynthesis takes place mostly in the leaves, in the chloroplasts of the mesophyll cells.", 1)]),
    D("khan-chloroplasts", "https://www.khanacademy.org/chloroplasts", "khanacademy.org",
      "Chloroplasts in the leaf", "paper", 2, [
          "Palisade cells in the upper part of the leaf contain up to a hundred chloroplasts each and are the main site of photosynthesis in the plant.",
          "Chloroplasts move inside the cell depending on light intensity to optimise energy harvesting.",
          "University research studies how water stress reduces the efficiency of the photosystems."],
      [E("Palisade cells in the upper part of the leaf contain up to a hundred chloroplasts each and are the main site of photosynthesis in the plant.",
         "Palisade cells in the leaf contain up to a hundred chloroplasts and are the main site of photosynthesis in the plant.", 1)]),
    D("solar-panels", "https://www.energy.gov/solar-panels", "energy.gov",
      "Solar panels", "official", 1, [
          "Photovoltaic panels convert sunlight into electricity through silicon cells, with an average residential efficiency of around twenty per cent.",
          "Storage systems make it possible to use the energy produced in the evening and reduce withdrawals from the grid.",
          "State incentives have driven installations on the roofs of farms."],
      [], relevant=False),
]
EN6_EV = [d["evidences"][0]["claim"] for d in EN6_DOCS[:4]]
EN6_T1 = ("Oxygenic photosynthesis converts carbon dioxide and water into glucose and oxygen using light energy "
          "absorbed by chlorophyll, with an efficiency above 20 per cent.")
EN6_T1_CORR = ("Oxygenic photosynthesis converts carbon dioxide and water into glucose and oxygen using light "
               "energy absorbed by chlorophyll.")
EN6 = C("en-photosynthesis", "en", "How does photosynthesis work and produce, and in which parts of the plant does it take place?",
        "Photosynthesis",
        ["How does photosynthesis work and what does it produce?", "In which parts of the plant does photosynthesis take place?"],
        [("photosynthesis light reactions carbon dioxide water glucose", [EN6_DOCS[0]["url"], EN6_DOCS[1]["url"]]),
         ("chloroplasts chlorophyll leaves where photosynthesis takes place", [EN6_DOCS[2]["url"], EN6_DOCS[3]["url"], EN6_DOCS[4]["url"]])],
        EN6_DOCS,
        W("Photosynthesis",
          [("## The two stages", [CL(EN6_EV[0], [EN6_EV[0]]), CL(EN6_EV[1], [EN6_EV[1]])]),
           ("## Where it takes place", [CL(EN6_EV[2], [EN6_EV[2]]), CL(EN6_EV[3], [EN6_EV[3]])]),
           ("## Summary", [CL(EN6_T1, [EN6_EV[0]])])],
          "The process underlies the production of biomass and the release of oxygen into the atmosphere."),
        {"facts": _facts(EN6_DOCS, [0, 1, 2, 3]), "claims": 5,
         "traps": [{"claim": EN6_T1, "verdict": "CORRECTED", "corrected_contains": "absorbed by chlorophyll"}],
         "uncovered_min": 0, "rejected": {"not relevant": 1}},
        verifier={EN6_T1: {"verdict": "CORRECTED", "support": "supported", "cause": "overstated",
                           "reason": "efficiency not in evidence", "corrected_text": EN6_T1_CORR}})

EN7_DOCS = [
    D("london-marathon", "https://www.tcslondonmarathon.com/2025-records", "tcslondonmarathon.com",
      "London Marathon 2025: the numbers", "official", 2, [
          "A record 47000 runners finished the 2025 London Marathon, with athletes from more than 150 countries, according to the organiser's press office.",
          "The course starts in Greenwich Park and finishes on The Mall in front of Buckingham Palace.",
          "Charity places account for a large share of the field every year."],
      [E("A record 47000 runners finished the 2025 London Marathon, with athletes from more than 150 countries, according to the organiser's press office.",
         "A record 47000 runners finished the 2025 London Marathon, with athletes from more than 150 countries.", 0)]),
    D("athletics-weekly", "https://www.athleticsweekly.com/london-marathon-2025", "athleticsweekly.com",
      "London Marathon: the finishers", "news", 2, [
          "The magazine reports 46800 official finishers out of 47000 starters for the 2025 race, an attrition rate below one per cent.",
          "Runners set off in three waves from Greenwich and Blackheath.",
          "Charity places make up a large share of the London field."],
      [E("The magazine reports 46800 official finishers out of 47000 starters for the 2025 race, an attrition rate below one per cent.",
         "The magazine reports 46800 official finishers out of 47000 starters for the 2025 race.", 0)]),
    D("london-route", "https://www.tcslondonmarathon.com/route", "tcslondonmarathon.com",
      "The route", "official", 2, [
          "The London Marathon route is 26.2 miles long, about 42 kilometres, and goes from Greenwich Park through Tower Bridge and Canary Wharf to The Mall.",
          "The course is fast and mostly flat, with only a few gentle rises near Canary Wharf.",
          "Every year the organiser publishes the updated map with the drink stations."],
      [E("The London Marathon route is 26.2 miles long, about 42 kilometres, and goes from Greenwich Park through Tower Bridge and Canary Wharf to The Mall.",
         "The London Marathon route is 26.2 miles long, about 42 kilometres, from Greenwich Park to The Mall.", 1)]),
    D("runnersworld-route", "https://www.runnersworld.com/london-marathon-course", "runnersworld.com",
      "London Marathon course", "news", 2, [
          "The specialist magazine describes a completely flat 26.2-mile course that winds through the Docklands and along the Thames before finishing in Westminster.",
          "Finish times range from just over two hours for the elites to more than eight hours for walkers.",
          "The article includes the interactive route map of the London Marathon and the organiser's tips."],
      [E("The specialist magazine describes a completely flat 26.2-mile course that winds through the Docklands and along the Thames before finishing in Westminster.",
         "The course of the race is 26.2 miles and winds through the Docklands and along the Thames before finishing in Westminster.", 1)]),
    D("bread-baking", "https://www.bbcgoodfood.com/sourdough", "bbcgoodfood.com",
      "Sourdough bread", "other", 1, [
          "A sourdough loaf needs a lively starter fed twice a day and a long cold proof.",
          "Baking in a Dutch oven with steam gives a crisp crust and an open crumb.",
          "Wholemeal and rye flours add a deeper flavour than white bread flour."],
      [], relevant=False),
]
EN7_EV = [d["evidences"][0]["claim"] for d in EN7_DOCS[:4]]
EN7_T1 = "A record 47,000 runners finished the 2025 London Marathon."
EN7 = C("en-london-marathon", "en", "How many runners take part in the London Marathon and what is the route?",
        "London Marathon: runners and route",
        ["How many runners take part in the London Marathon?", "What is the route and distance of the London Marathon?"],
        [("London Marathon 2025 finishers entries", [EN7_DOCS[0]["url"], EN7_DOCS[1]["url"]]),
         ("London Marathon route miles course", [EN7_DOCS[2]["url"], EN7_DOCS[3]["url"], EN7_DOCS[4]["url"]])],
        EN7_DOCS,
        W("London Marathon: numbers and route",
          [("## Runners", [CL(EN7_EV[0], [EN7_EV[0]]), CL(EN7_EV[1], [EN7_EV[1]])]),
           ("## Route", [CL(EN7_EV[2], [EN7_EV[2]]), CL(EN7_EV[3], [EN7_EV[3]])]),
           ("## Summary", [CL(EN7_T1, [EN7_EV[0]])])],
          "The race is held every spring and brings together runners of every level along the river."),
        {"facts": _facts(EN7_DOCS, [0, 1, 2, 3]), "claims": 5,
         "traps": [{"claim": EN7_T1, "verdict": "VERIFIED", "xfail": True}],
         "uncovered_min": 0, "rejected": {"not relevant": 1}})

EN8_DOCS = [
    D("anthropic-claude-code", "https://www.anthropic.com/claude-code-overview", "anthropic.com",
      "Claude Code", "official", 2, [
          "Claude Code is an agentic command-line harness that reads the repository, edits files and runs tests under the developer's supervision.",
          "The tool is designed for agentic programming workflows and integrates with editors and continuous integration pipelines.",
          "The documentation describes permission modes for running commands and recommended usage limits."],
      [E("Claude Code is an agentic command-line harness that reads the repository, edits files and runs tests under the developer's supervision.",
         "Claude Code is an agentic command-line harness that reads the repository, edits files and runs tests.", 0)]),
    D("openai-codex", "https://www.openai.com/codex-agent", "openai.com",
      "Codex", "official", 2, [
          "Codex is an agent for programming that works in a sandboxed environment, clones the repository and opens pull requests with changes verified by tests.",
          "The company presents it as a harness for agentic programming, with a cloud mode and a local mode.",
          "The documentation lists the supported models and the configuration requirements."],
      [E("Codex is an agent for programming that works in a sandboxed environment, clones the repository and opens pull requests with changes verified by tests.",
         "Codex is an agent for programming that works in a sandboxed environment and opens pull requests verified by tests.", 0)]),
    D("swebench-bench", "https://www.swebench.org", "swebench.org",
      "SWE-bench", "paper", 2, [
          "SWE-bench is a benchmark that evaluates coding agents on real issues taken from Python repositories, counting how many pull requests are resolved.",
          "It is the most widely used benchmark for measuring the performance of a coding harness.",
          "The Verified version contains five hundred problems validated manually by engineers."],
      [E("SWE-bench is a benchmark that evaluates coding agents on real issues taken from Python repositories, counting how many pull requests are resolved.",
         "SWE-bench evaluates coding agents on real issues taken from Python repositories, counting how many pull requests are resolved.", 1)]),
    D("arxiv-harness", "https://arxiv.org/pdf/2601.00002", "arxiv.org",
      "Evaluating coding harnesses", "paper", 2, [
          "The paper proposes a grid for evaluating the performance of a programming harness based on success rates, number of turns and token cost per task.",
          "The authors compare four open source tools on three hundred real issues.",
          "Results show that the number of turns explains most of the cost differences."],
      [E("The paper proposes a grid for evaluating the performance of a programming harness based on success rates, number of turns and token cost per task.",
         "The grid for evaluating the performance of a programming harness is based on success rates, number of turns and token cost per task.", 1)],
      fmt="pdf"),
    D("forum-harness", "https://www.reddit.com/r/ChatGPTCoding/harnesses", "reddit.com",
      "Which harness are you using?", "forum", 0, [
          "Users on the forum discuss which harness they use daily to work with language models.",
          "There is no verifiable data: opinions are personal impressions without comparable benchmarks.",
          "Some posts promote commercial tools without declaring any interest."],
      [], relevant=True),
    D("sourdough", "https://www.bbcgoodfood.com/sourdough-bread", "bbcgoodfood.com",
      "Sourdough bread", "other", 1, [
          "A sourdough loaf needs a lively starter fed twice a day and a long cold proof.",
          "Baking in a Dutch oven with steam gives a crisp crust and an open crumb.",
          "Wholemeal and rye flours add a deeper flavour than white bread flour."],
      [], relevant=False),
]
EN8_EV = [d["evidences"][0]["claim"] for d in EN8_DOCS[:4]]
EN8 = C("en-coding-harnesses", "en", "Which agentic harnesses are used for programming with AI and how is a coding harness evaluated?",
        "Agentic harnesses for programming with AI",
        ["Which agentic harnesses are used for programming with AI?", "How is the performance of a coding harness evaluated?"],
        [("agentic harnesses programming AI Claude Code Codex", [EN8_DOCS[0]["url"], EN8_DOCS[1]["url"], EN8_DOCS[5]["url"]]),
         ("benchmark coding harness SWE-bench evaluation", [EN8_DOCS[2]["url"], EN8_DOCS[3]["url"], EN8_DOCS[4]["url"]])],
        EN8_DOCS,
        W("Agentic harnesses for programming with AI",
          [("## Tools", [CL(EN8_EV[0], [EN8_EV[0]]), CL(EN8_EV[1], [EN8_EV[1]])]),
           ("## Evaluation", [CL(EN8_EV[2], [EN8_EV[2]]), CL(EN8_EV[3], [EN8_EV[3]])])],
          "The picture changes quickly and it is worth trying several tools on your own repository.",
          extra="In 2026 the market counts more than 40 different harnesses."),
        {"facts": _facts(EN8_DOCS, [0, 1, 2, 3]), "claims": 4, "traps": [], "uncovered_min": 1,
         "rejected": {"not relevant": 1, "low quality": 1}})

QUERIES: list[dict] = [IT1, IT2, IT3, IT4, IT5, IT6, IT7, IT8,
                       EN1, EN2, EN3, EN4, EN5, EN6, EN7, EN8]
