"""Stichwort-Regeln für Steuer-Kategorien (Deutschland) – offline, ohne KI.

Ein Stichwort trifft nur ganze Wörter. Ein ``*`` erlaubt weitere Buchstaben davor oder danach,
damit deutsche Zusammensetzungen passen:

    "*versicherung"   → Krankenversicherung, Hausratversicherung …
    "physiotherap*"   → Physiotherapie, Physiotherapeut …
    "*krankenversicherung*" → Zusatzkrankenversicherungsbeitrag …

Reihenfolge = Vorrang. Erst die rein privaten Kategorien (Spenden, Krankheit, Kinder, §35a, Vorsorge),
dann die Firmen-Kategorien, zuletzt die Werbungskosten für Angestellte. Im Modus „Beides“ gewinnt bei
Überschneidungen (z.B. Seminar, Telefon) die Firmen-Kategorie, weil sie voll abziehbar ist.

Alles sind Vorschläge – was wirklich absetzbar ist, hängt vom Einzelfall ab.
"""
from __future__ import annotations

import re
from functools import lru_cache

# (Kategorie, Modus, Stichwörter)
RULES: list[tuple[str, str, tuple[str, ...]]] = [
    # ================================================================ privat (Einkommensteuer)
    ("SA-Spenden", "employee", (
        "zuwendungsbestätigung", "spendenbescheinigung", "spendenquittung", "spendenbestätigung",
        "zuwendung*", "parteispende", "gemeinnützig*", "mitgliedsbeitrag gemeinnützig*",
        "deutsches rotes kreuz", "unicef", "caritas", "diakonie", "misereor", "brot für die welt",
        "ärzte ohne grenzen", "sos-kinderdorf", "greenpeace", "wwf", "nabu")),
    ("AB-Krankheit", "employee", (
        "apotheke*", "*apotheke", "zahnarzt*", "*zahnarzt*", "arztpraxis", "praxis für*", "*arztpraxis",
        "facharzt*", "hausarzt*", "*ärztin", "klinik*", "*klinik", "krankenhaus*", "optiker*", "augenoptik*",
        "brille*", "kontaktlinse*", "hörgerät*", "hörakustik*", "physiotherap*", "ergotherap*", "logopäd*",
        "psychotherap*", "heilpraktiker*", "osteopath*", "kieferorthopäd*", "orthopäd*", "sanitätshaus*",
        "zahnersatz", "zahnprothese", "implantat*", "privatrezept", "kassenrezept", "rezeptgebühr*", "medikament*", "arzneimittel*",
        "goä", "goz", "zuzahlung*", "eigenanteil", "krankenfahrt*", "heil- und kostenplan", "heilmittel*",
        "hilfsmittel*", "kur", "rehaklinik", "rehabilitation")),
    ("AB-Pflege", "employee", (
        "pflegedienst*", "*pflegedienst", "ambulante pflege", "pflegeheim*", "*pflegeheim", "tagespflege",
        "kurzzeitpflege", "pflegegrad", "pflegestufe", "essen auf rädern", "betreuungsdienst*", "behinderung*",
        "schwerbehindert*", "treppenlift*", "barrierefrei*", "rollstuhl*")),
    ("AB-Sonstige", "employee", (
        "bestattung*", "*bestattung*", "beerdigung*", "trauerfeier", "grabstein*", "friedhofsgebühr*",
        "wiederbeschaffung", "hochwasser*", "brandschaden")),
    ("SA-Kinderbetreuung", "employee", (
        "kita*", "kindertagesstätte*", "kindergarten*", "kinderkrippe*", "krippe", "tagesmutter*",
        "tagesvater*", "kindertagespflege", "hort", "schulhort", "betreuungsgebühr*", "betreuungsbeitrag*",
        "elternbeitrag*", "kinderbetreuung*", "babysitter*", "au-pair", "ganztagsbetreuung", "ferienbetreuung")),
    ("SA-Schulgeld", "employee", (
        "schulgeld*", "privatschule*", "*privatschule", "ersatzschule*", "internat*", "waldorfschule*",
        "montessori*")),
    ("35a-Handwerker", "employee", (
        "handwerker*", "*handwerk", "malermeister*", "malerbetrieb*", "maler- und lackierer*", "*malerei",
        "tapezier*", "elektriker*", "elektroinstallation*", "elektromeister*", "*elektrotechnik",
        "sanitär*", "installateur*", "heizungsbau*", "heizungswartung", "*heizungstechnik", "wartung der heizung",
        "klempner*", "dachdecker*", "zimmerei*", "zimmermann", "tischlerei*", "schreinerei*", "fliesenleger*",
        "bodenleger*", "parkett*", "estrich*", "glaserei*", "fensterbau*", "rollladen*", "rolladen*",
        "schornsteinfeger*", "kaminkehrer*", "bezirksschornsteinfeger*", "schlüsseldienst*", "rohrreinigung*",
        "abflussreinigung", "kanalreinigung", "gerüstbau*", "garten- und landschaftsbau", "galabau",
        "pflasterarbeit*", "zaunbau", "markisen*", "badsanierung", "küchenmontage", "montagekosten",
        "geräteservice", "kundendienst vor ort", "wartungsvertrag")),
    ("35a-Haushalt", "employee", (
        "haushaltsnah*", "haushaltshilfe*", "reinigungskraft", "putzhilfe", "gebäudereinigung*",
        "*gebäudereinigung", "treppenhausreinigung*", "fensterreinigung*", "glasreinigung*", "unterhaltsreinigung",
        "gartenpflege*", "rasenmähen", "heckenschnitt*", "baumschnitt*", "winterdienst*", "schneeräumung*",
        "hausmeister*", "hausmeisterservice", "nebenkostenabrechnung*", "betriebskostenabrechnung*",
        "hausgeldabrechnung*", "wohngeldabrechnung", "haustierbetreuung", "hundesitter*", "umzugshelfer")),
    ("SA-Vorsorge", "employee", (
        "*krankenversicherung*", "*pflegeversicherung*", "*haftpflichtversicherung*", "privathaftpflicht*",
        "berufsunfähigkeit*", "*unfallversicherung*", "risikolebensversicherung*", "*rentenversicherung*",
        "riester*", "rürup*", "basisrente*", "arbeitslosenversicherung*", "erwerbsunfähigkeit*",
        "kfz-haftpflicht*", "versicherungsschein*", "beitragsrechnung*", "beitragsbescheinigung*",
        "allianz", "huk-coburg", "huk24", "axa", "ergo", "debeka", "signal iduna", "hansemerkur",
        "techniker krankenkasse", "barmer", "dak-gesundheit", "aok", "ikk", "bkk")),
    # ================================================================ Firma / Selbstständig (EÜR)
    ("B-Software", "business", (
        "adobe", "microsoft 365", "office 365", "microsoft ireland", "github", "gitlab", "jetbrains", "dropbox",
        "google workspace", "google cloud", "notion", "openai", "chatgpt", "anthropic", "claude", "figma",
        "atlassian", "jira", "confluence", "slack", "zoom", "canva", "autodesk", "fusion 360", "affinity",
        "lizenz*", "softwarelizenz*", "saas", "hosting*", "webhosting", "domainregistrierung*",
        "domainverlängerung*", "strato", "ionos", "1&1 ionos", "hetzner", "all-inkl", "netcup", "cloudflare",
        "amazon web services", "aws", "digitalocean", "godaddy", "namecheap", "shopify", "wix", "squarespace",
        "lexoffice", "sevdesk", "fastbill", "datev", "mailchimp", "brevo", "1password", "bitwarden",
        "backblaze", "cloud-speicher*", "cloudspeicher*", "speicherplatz", "online-speicher*")),
    ("B-Telefon", "business", (
        "telekom", "deutsche telekom", "vodafone", "telefónica", "telefonica", "o2", "1&1", "congstar",
        "freenet", "pyur", "netcologne", "m-net", "ewe tel", "*mobilfunk*", "mobilfunkvertrag", "dsl", "glasfaser*",
        "festnetz*", "internetanschluss", "telefonrechnung", "handyvertrag", "sim-karte")),
    ("B-Porto", "business", (
        "deutsche post", "dhl", "dhl paket", "hermes", "dpd", "gls", "ups", "fedex", "internetmarke",
        "briefmarke*", "porto*", "*porto", "paketmarke*", "versandetikett*", "sendcloud", "shipcloud")),
    ("B-Bewirtung", "business", (
        "bewirtung*", "bewirtungsbeleg", "restaurant*", "*restaurant", "gaststätte*", "ristorante", "trattoria",
        "pizzeria*", "brasserie", "bistro", "steakhouse", "sushi", "gasthaus*", "gasthof*", "wirtshaus*")),
    ("B-Beratung", "business", (
        "steuerberater*", "steuerberatung*", "steuerkanzlei*", "rechtsanwalt*", "rechtsanwält*", "anwaltskanzlei*",
        "kanzlei*", "notar*", "buchhaltung*", "lohnbuchhaltung*", "buchhaltungsbüro", "wirtschaftsprüfer*",
        "unternehmensberatung*")),
    ("B-Werbung", "business", (
        "werbung*", "*werbung", "anzeige*", "google ads", "google ireland", "meta platforms", "facebook ads",
        "instagram ads", "tiktok ads", "linkedin ads", "flyer*", "visitenkarte*", "druckerei*", "vistaprint",
        "flyeralarm", "wir-machen-druck", "saxoprint", "werbemittel*", "geschäftsausstattung*", "messestand*", "messeauftritt*",
        "messebeteiligung*", "messe", "sponsoring",
        "influencer*", "marketing*", "broschüre*", "prospekt*", "social-media*", "social media*", "plakat*",
        "banner*", "roll-up*", "werbetechnik*", "beschriftung*")),
    ("B-Fremd", "business", (
        "fremdleistung*", "subunternehmer*", "freelancer*", "freiberufler*", "honorarrechnung*", "werkvertrag*",
        "upwork", "fiverr", "malt", "freelancermap", "dienstleistungsvertrag",
        "webdesign*", "webentwicklung*", "programmierung*", "softwareentwicklung*", "app-entwicklung*",
        "app-prototyping", "prototyping", "technikverleih*", "geräteverleih*", "equipmentverleih*", "mietstudio*", "studiomiete*", "veranstaltungstechnik*", "eventtechnik*", "it-wartung*", "it-support*", "wartung und support", "lektorat*", "übersetzung*", "texterstellung*", "musikproduktion*", "filmproduktion*", "videoproduktion*", "postproduktion*", "fotografie*", "fotograf*", "nutzungsrechte", "bildrechte",
        "texterstellung", "copywriting", "übersetzung*", "lektorat*", "korrektorat*", "grafikdesign*",
        "logodesign*", "videoproduktion*", "videoschnitt*", "projektstunden", "beratungsleistung*",
        "beratungshonorar*", "consulting*", "technischer support", "it-service*", "it-support*",
        "netzwerkkomponenten", "wartung netzwerk*")),
    ("B-Versicherung", "business", (
        "betriebshaftpflicht*", "berufshaftpflicht*", "vermögensschadenhaftpflicht*", "inhaltsversicherung*",
        "elektronikversicherung*", "cyberversicherung*", "betriebsunterbrechung*", "geschäftsversicherung*",
        "firmenversicherung*", "hiscox", "exali")),
    ("B-Gebuehren", "business", (
        "ihk", "ihk-beitrag*", "handwerkskammer*", "hwk", "kammerbeitrag*", "rundfunkbeitrag*", "beitragsservice",
        "kontoführung*", "kontoführungsgebühr*", "bankgebühr*", "transaktionsgebühr*", "paypal gebühr*",
        "stripe", "sumup", "gebührenbescheid*", "gewerbeanmeldung*", "handelsregister*", "bundesanzeiger",
        "transparenzregister*", "berufsgenossenschaft*", "verwaltungsgebühr*")),
    ("B-Raum", "business", (
        "gewerbemiete*", "büromiete*", "geschäftsraummiete*", "mietvertrag gewerbe*", "coworking*",
        "co-working*", "werkstattmiete*", "lagermiete*", "büroreinigung*", "praxisreinigung*", "gebäudeservice", "self storage", "lagerraum*", "stadtwerke*",
        "stromrechnung*", "stromabrechnung*", "gasabrechnung*", "e.on", "eon energie", "vattenfall", "enbw",
        "eprimo", "yello", "lichtblick se", "lichtblick strom*", "naturstrom", "polarstern")),
    ("B-Kfz", "business", (
        "tankstelle*", "aral", "shell", "esso", "totalenergies", "jet", "agip", "eni", "avia", "star tankstelle",
        "kraftstoff*", "benzin", "super e10", "super e5", "diesel", "ladestrom", "ladesäule*", "ionity", "enbw mobility",
        "kfz-werkstatt*", "autowerkstatt*", "werkstattrechnung*", "a.t.u", "atu", "pit stop", "reifen*",
        "reifenwechsel", "tüv", "dekra", "hauptuntersuchung", "kfz-steuer*", "kraftfahrzeugsteuer*",
        "autowäsche", "waschstraße", "parkhaus*", "parkgebühr*", "parkticket*", "leasingrate*", "kfz-leasing*",
        "autoversicherung*", "kfz-versicherung*")),
    ("B-Reise", "business", (
        "hotel*", "*hotel", "übernachtung*", "booking.com", "airbnb", "hrs", "expedia", "trivago",
        "lufthansa", "eurowings", "ryanair", "easyjet", "condor", "tuifly", "flugticket*", "flugbuchung*", "linienflug",
        "boarding", "deutsche bahn", "db fernverkehr", "db vertrieb", "bahncard*", "fahrkarte*", "zugticket*",
        "flixbus", "flixtrain", "taxi*", "uber", "bolt", "freenow", "free now", "mietwagen*", "sixt",
        "europcar", "hertz", "avis", "enterprise rent", "verpflegungsmehraufwand", "reisekosten*",
        "fahrtkosten*", "reise- und fahrtkosten", "anfahrt*", "kilometerpauschale")),
    ("B-Sonstige", "business", (
        "reparatur*", "*reparatur", "instandhaltung*", "instandsetzung*", "wartung*", "wartungsarbeit*",
        "diagnose", "fehlersuche")),
    ("B-Buero", "business", (
        "bürobedarf*", "büromaterial*", "schreibwaren*", "druckerpapier", "kopierpapier", "toner*",
        "druckerpatrone*", "tintenpatrone*", "aktenordner*", "briefumschläge", "viking", "otto office",
        "staples", "böttcher ag", "büroshop*", "*büroshop", "memo ag", "printus")),
    ("B-Waren", "business", (
        "wareneinkauf*", "großhandel*", "grosshandel*", "großhändler*", "einkaufsrechnung*", "rohstoff*",
        "rohmaterial*", "verbrauchsmaterial*", "filament*", "pla filament", "petg", "resin", "druckmaterial*",
        "ersatzteil*", "bauteil*", "elektronikbauteil*", "verpackungsmaterial*", "kartonagen", "versandkarton*",
        "metro", "selgros", "reichelt", "conrad", "mouser", "digikey", "aliexpress", "alibaba")),
    ("B-Fortbildung", "business", (
        "seminar*", "*seminar", "weiterbildung*", "fortbildung*", "schulung*", "*schulung", "workshop*",
        "lehrgang*", "kursgebühr*", "teilnahmegebühr*", "konferenzticket*", "konferenzteilnahme", "konferenzgebühr*", "konferenz-ticket*", "kongress*", "zertifizierung*",
        "prüfungsgebühr*", "fachbuch*", "fachliteratur*", "fachzeitschrift*", "udemy", "coursera",
        "linkedin learning", "masterclass", "skillshare")),
    # ================================================================ Angestellt: Werbungskosten (Anlage N)
    ("N-Fortbildung", "employee", (
        "seminar*", "*seminar", "weiterbildung*", "fortbildung*", "schulung*", "*schulung", "workshop*",
        "lehrgang*", "kursgebühr*", "teilnahmegebühr*", "prüfungsgebühr*", "meisterkurs*", "meisterschule*",
        "meisterprüfung*", "fernstudium*", "studiengebühr*", "semesterbeitrag*", "masterstudium", "fernuni*",
        "ihk-prüfung*", "zertifizierung*", "sprachkurs*", "volkshochschule*", "vhs", "akademie*", "*akademie",
        "fachbuch*", "fachliteratur*", "fachzeitschrift*", "udemy", "coursera", "linkedin learning")),
    ("N-Fahrt", "employee", (
        "deutschlandticket", "d-ticket", "jobticket*", "monatskarte*", "jahreskarte*", "abo-karte", "bahncard*",
        "fahrkarte*", "zugticket*", "db fernverkehr", "deutsche bahn", "flixbus", "dienstreise*", "reisekosten*",
        "hotel*", "übernachtung*", "verpflegungsmehraufwand")),
    ("N-Bewerbung", "employee", (
        "bewerbungsfoto*", "bewerbungsmappe*", "bewerbungskosten", "bewerbungsgespräch", "bewerbungscoaching",
        "umzugsunternehmen*", "umzugsspedition*", "umzugsfirma*", "*umzüge", "umzugskarton*", "umzugswagen",
        "makler*", "maklerprovision*", "doppelte haushaltsführung", "zweitwohnung*")),
    ("N-Sonstige", "employee", (
        "gewerkschaft*", "*gewerkschaft", "verdi", "ver.di", "ig metall", "ig bce", "gew", "dbb", "marburger bund",
        "berufsverband*", "*berufsverband", "kontoführung*", "kontoführungsgebühr*", "berufsrechtsschutz*",
        "lohnsteuerhilfe*", "lohnsteuerhilfeverein*", "steuersoftware", "wiso steuer", "smartsteuer", "taxfix",
        "elster", "arbeitszimmer*", "bewirtung von kollegen")),
    ("N-Arbeitsmittel", "employee", (
        "arbeitskleidung*", "berufskleidung*", "schutzkleidung*", "dienstkleidung*", "sicherheitsschuh*",
        "arbeitsschuh*", "schutzbrille*", "arbeitshandschuh*", "werkzeug*", "*werkzeug", "fachsoftware",
        "aktentasche*", "schreibtisch*", "bürostuhl*", "schreibtischstuhl*", "laptop*", "notebook*", "computer*",
        "monitor*", "drucker*", "tablet*", "headset*", "webcam*", "smartphone*", "diensthandy")),
    ("N-Homeoffice", "employee", ("homeoffice*", "home-office*", "homeofficepauschale", "tagespauschale")),
    ("N-Telefon", "employee", (
        "telekom", "deutsche telekom", "vodafone", "o2", "1&1", "congstar", "freenet", "*mobilfunk*", "dsl",
        "glasfaser*", "festnetz*", "internetanschluss", "telefonrechnung", "handyvertrag")),
]

# Hardware: im Firmen-Modus je nach Nettobetrag GWG (≤ 800 €) oder Anlagevermögen (AfA)
HARDWARE = ("laptop*", "notebook*", "macbook*", "thinkpad*", "computer*", "pc-system*", "workstation*",
            "monitor*", "bildschirm*", "drucker*", "3d-drucker*", "multifunktionsdrucker*", "scanner*",
            "smartphone*", "iphone*", "tablet*", "ipad*", "kamera*", "camera", "objektiv*", "drohne*",
            "grafikkarte*", "festplatte*", "ssd", "nas", "router*", "beamer*", "mikrofon*", "headset*",
            "bürostuhl*", "schreibtisch*", "regal*", "werkbank*", "lötstation*", "oszilloskop*", "akkuschrauber*")


@lru_cache(maxsize=None)
def _pattern(word: str) -> re.Pattern:
    """Stichwort → Regex: ganze Wörter, ``*`` = weitere Buchstaben davor/danach erlaubt."""
    left = word.startswith("*")
    right = word.endswith("*")
    core = re.escape(word.strip("*"))
    letters = r"[a-zäöüß]"
    pre = rf"{letters}*" if left else rf"(?<!{letters})"
    post = rf"{letters}*" if right else rf"(?!{letters})"
    return re.compile(pre + core + post)


def matches(text: str, words: tuple[str, ...]) -> str | None:
    for w in words:
        if _pattern(w).search(text):
            return w
    return None


_RX_LINE_AMOUNT = re.compile(r"(\d{1,3}(?:[.,]\d{3})*[.,]\d{2})\s*(?:€|eur|\$|usd|£|chf)?\s*$")
_RX_TOTAL_LINE = re.compile(r"summe|gesamt|total|rechnungsbetrag|betrag|mwst|ust|umsatzsteuer|steuer|tax|netto|brutto|"
                            r"zahlbar|übertrag|rabatt|skonto|versand", re.I)


def _line_amount(line: str) -> float | None:
    m = _RX_LINE_AMOUNT.search(line.strip())
    if not m:
        return None
    v = m.group(1)
    v = v.replace(".", "").replace(",", ".") if re.search(r",\d{2}$", v) else v.replace(",", "")
    try:
        return float(v)
    except ValueError:
        return None


def _line_category(line: str, mode: str, net: float | None) -> tuple[str, str] | None:
    for cat, m, words in RULES:
        if mode in ("both", m):
            hit = matches(line, words)
            if hit:
                return cat, hit.strip("*")
    return None


def _by_items(text: str, mode: str, net: float | None) -> tuple[str, str] | None:
    """Gemischte Rechnungen (z.B. Druck + Softwarelizenz): nicht das erste Stichwort entscheidet, sondern
    welche Kategorie den größten Betrag ausmacht. Nur wenn mindestens zwei Posten mit Betrag erkennbar sind."""
    weights: dict[str, float] = {}
    best_hit: dict[str, tuple[float, str]] = {}
    n_items = 0
    for line in text[:6000].lower().splitlines():
        amt = _line_amount(line)
        if amt is None or _RX_TOTAL_LINE.search(line):
            continue
        n_items += 1
        c = _line_category(line, mode, net)
        if c:
            weights[c[0]] = weights.get(c[0], 0) + amt
            if amt > best_hit.get(c[0], (0, ""))[0]:
                best_hit[c[0]] = (amt, c[1])
    if n_items < 2 or len(weights) < 2:
        return None      # ein Posten oder nur eine Kategorie: das alte Verfahren genügt
    cat = max(weights, key=weights.get)
    return cat, best_hit[cat][1]


def suggest_category(text: str, company: str, doctype: str, mode: str, net: float | None) -> tuple[str, str]:
    """(Kategorie, getroffenes Stichwort) oder ("", "")."""
    low = f"{(company or '').lower()}\n{(text or '')[:6000].lower()}"
    if doctype == "Spendenquittung" and mode in ("both", "employee"):
        return "SA-Spenden", "Spendenquittung"
    # Rechnung mit mehreren Posten: Kategorie des größten zuordenbaren Postens – außer der Anbieter selbst
    # ist schon eindeutig (Telekom, Adobe, Hetzner …), dann gilt wie bisher das Regelwerk
    comp = (company or "").lower()
    if not (comp and any(mode in ("both", m) and matches(comp, words) for _c, m, words in RULES)):
        by_items = _by_items(text or "", mode, net)
        if by_items:
            return by_items
    for cat, m, words in RULES:
        if mode not in ("both", m):
            continue
        hit = matches(low, words)
        if hit:
            return cat, hit.strip("*")
    # Hardware-Käufe im Firmen-Modus: nach Betrag
    if mode in ("both", "business"):
        hit = matches(low, HARDWARE)
        if hit:
            if net is not None and net > 800:
                return "B-AfA", hit.strip("*")
            return "B-GWG", hit.strip("*")
    return "", ""
