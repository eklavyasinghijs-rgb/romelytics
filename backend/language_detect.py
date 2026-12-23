"""Italian language detector for RomeLytics reviews.

Rule:
- count Italian marker words vs English / Spanish / French / German markers
- call langdetect (seeded, so results are repeatable) for the final decision
- classify as Italian when langdetect says Italian and Italian markers dominate,
  or when Italian markers clearly dominate and langdetect is unsure on a short text
"""
import re

from langdetect import DetectorFactory, detect_langs

DetectorFactory.seed = 0

_TAG_RE = re.compile(r"<[^>]+>")
_TOK_RE = re.compile(r"[a-zàèéìíòóùúç]+")

# Strong markers: words that are typical for the language.
IT_STRONG = set("""
che sono siamo eravamo siete avete abbiamo hanno molto molta molti molte moltissimo moltissima
anche più piu però pero perché perche degli delle della dello degli dei nel nella nelle nello negli
eccellente eccellenza centrale centralissimo centralissima cortesia alloggio alloggi rispecchia foto
questo questa questi queste quello quella quelli quelle essere stato stata stati state fosse erano è
sarà sara fatto fare andato andata venuto venuta arrivato arrivata ottimo ottima ottimi ottime
buonissimo buonissima bellissimo bellissima bellissimi bellissime carino carina carinissimo
carinissima accogliente accoglienza pulito pulita pulitissimo pulitissima pulizia sporco sporca
sporchissimo rumoroso rumorosa tranquillo tranquilla silenzioso silenziosa disponibile
disponibilissimo gentile gentilissimo gentilissima simpatico simpatica simpaticissimo proprietario
proprietaria padrone padrona appartamento appartamentino bagno letto cucina chiavi chiave colazione
quartiere palazzo soggiorno settimana giorno giorni notte notti davvero veramente abbastanza troppo
pochissimo tantissimo benissimo malissimo perfetto perfetta perfettamente posizione vicino vicina
vicinissimo vicinissima lontano lontana consigliato consigliata consigliatissimo consigliatissima
consiglio grazie prego arrivederci esperienza aspettative deluso delusa deludente schifoso schifosa
orribile terribile disastro disastroso doccia asciugamani lenzuola armadio frigorifero lavatrice
stoviglie pentole riscaldamento condizionato condizionata supermercato farmacia pizzeria stazione
treno aeroporto autobus fermata piedi piede giro città citta piazza vicolo museo chiesa basilica
fontana terrazza balcone finestra ascensore scale vicinanza comodissimo comodissima comodo comoda
confortevole spazioso spaziosa ampio ampia piccolo piccola nuovo nuova vecchio vecchia cattivo
cattiva negativo negativa positivo positiva problema problemi difetto difetti rumore rumori odore
bene tutto tutta tutti tutte appartamento italiano inglese francese spagnolo tedesco parlare parla capito capisce comunicare risposto risposta
messaggio messaggi indicazioni informazioni orari orario tassa contanti cauzione
""".split())

# Weak markers: words shared with other languages or short words.
IT_WEAK = set("""
il la lo gli le un uno una un' i e ed o od a ad da di in con su per tra fra ma non no si ci vi mi ti
lui lei loro noi voi io tu del alla alle allo ai al nel sul sulla nelle negli dell dell' all' dall'
nell' sull' casa bello bella bei begli buono buona grande centro va
ristorante metro bus taxi wifi host airbnb check checkin checkout self roma rom italia zona via
sempre mai senza niente nulla qualcosa proprio così cosi qui qua dove quando come chi cui davanti
dietro sopra sotto dentro fuori prima dopo oggi domani ieri sera mattina pomeriggio
""".split())

EN_STRONG = set("""
the and is was were with this that these those there their they them we our you your my me he she
his her it its have has had not no but very really just also too from about into over after before
all everything some any can could would should will be been being are am do does did dont didnt
doesnt wasnt werent isnt arent wont cant couldnt wouldnt shouldnt im ive youre theyre thats theres
great good nice clean dirty noisy quiet comfortable spacious beautiful lovely amazing wonderful
perfect helpful friendly kind responsive recommend recommended highly thanks thank stay stayed
staying apartment flat place room bedroom bathroom kitchen bed beds host hosts location located
close near nearby walk walking minutes station restaurant restaurants neighborhood neighbourhood
area street building elevator stairs floor shower towels sheets washing machine air conditioning
heating supermarket pharmacy key keys lock door window balcony view price value money worth
vacation holiday trip rome italian english speak speaks spoke communication message messages
respond responded response quick fast late early easy hard difficult problem problems issue issues
broken small big large tiny old new modern cleanliness
""".split())

EN_WEAK = set("""
a an of to for on at by as or if then than so up out off again more most other such only own same
both each few many much one two three five ten first last next very also get got make made take
took come came go went know knew think thought see saw look looked want wanted use used find found
give gave tell told work worked call called try tried ask asked need needed feel felt become came
leave left put keep let begin seem help talk turn start show hear play run move live believe hold
bring happen write provide sit stand lose pay meet include continue set learn change lead
understand watch follow stop create open close
""".split())

ES_STRONG = set("""
el los las es muy pero para por que en y su lo al se nos está están estaba estuve estuvimos fue
fueron todo toda todos todas perfecto perfecta ubicación ubicado limpio limpia cómodo cómoda
gracias anfitrión anfitriona anfitriones habitación habitaciones baño cama camas cocina excelente
bueno buena genial encantó encantado recomendable recomiendo volveremos volvería también más aquí
desde hasta nada bien cerca departamento apartamento estancia días noches semana lugar sitio
personal servicio atención dueño dueña propietario propietaria piscina terraza balcón ascensor
escaleras ruido sucio sucia tranquilo tranquila silencioso precioso preciosa maravilloso maravillosa
hermoso hermosa lindo linda pequeño pequeña grande nuevo nueva viejo vieja problema problemas agua
caliente fría toallas sábanas lavadora nevera microondas supermercado farmacia restaurante estación
centro ciudad playa viaje vacaciones español inglés habla hablan comunicación mensaje responde
rápido fácil difícil algo siempre nunca sin
""".split())

ES_WEAK = set("""
un una unos unas de del con la el los las lo le les mi mis tu tus su sus nuestro nuestra
""".split())

FR_STRONG = set("""
le les des est très tres pour avec dans une qui sur pas nous vous ils elles je ce cette ces cet
son sa ses mon ma mes ton ta tes notre nos votre vos votre leur leurs suis sommes étions etait
était étaient avons avez ont fait faire allé allée venu venue arrivé arrivée appartement propre
propreté sale merci séjour recommandé recommande propriétaire hôte hôtes chambre salle cuisine lit
clés clé aussi mais beaucoup tout toute tous toutes près proche métro quartier agréable confortable
parfait parfaite vraiment petit petite magnifique beau jolie joli lieu endroit jour jours nuit nuits
semaine gare station bruit calme bruyant tranquille espace vue balcon terrasse ascenseur escalier
serviettes draps machine laver réfrigérateur frigo supermarché pharmacie magasin ville rue voyage
vacances français anglais parle parlent communication réponse rapide facile difficile problème
problèmes eau chaude froide prix valeur merci bonjour
""".split())

FR_WEAK = set("""
un une du au aux et ou ne non en y à a il elle on bien très trop peu plus moins
""".split())

DE_STRONG = set("""
der die das den dem des ein eine einen einem einer und ist sind war waren mit sehr gut gute guter
gutes nicht kein keine für auf aus bei nach über unter wir ich du er sie es haben habe hat hatte
uns unser unsere sauber schmutzig schön schoene perfekt danke wohnung zimmer bett bad badezimmer
küche kueche lage zentrum nah ruhig laut hell dunkel klein groß gross neu alt schlüssel handtücher
handtuecher waschmaschine kühlschrank kuehlschrank supermarkt apotheke bahnhof straße strasse
stadt reise urlaub deutsch englisch sprechen spricht kommunikation nachricht antwort schnell
einfach schwierig problem probleme wasser warm kalt
""".split())

DE_WEAK = set("""
in an am im zum zur von zu mit auf für bei
""".split())

PT_STRONG = set("""
não nao obrigado obrigada anfitrião anfitriã anfitriao anfitria localização localizacao
ótimo otima ótima otimo excelente perfeito perfeita limpo limpa muito mas porém porem embora
contudo também tambem apartamento quarto banheiro cozinha máquina maquina geladeira roupa
estadia café cafe ônibus onibus estação estacao bairro dias noites semana ficamos gostamos
gostei recomendo voltaremos chaves toalhas supermercado farmácia farmacia restaurante
pequeno pequena tudo nada nunca sempre estão estao está esta são sao foi foram temos vamos
você voce vocês voces não nao lixo elevador edifício edificio prédio predio
""".split())

PT_WEAK = set("""
um uma uns umas do da dos das em no na nos nas ao aos à às pelo pela com para por que se e ou
mas ele ela eles elas eu meu minha seu sua nosso nossa aqui onde quando como quem até ate
mais menos já ja só so bem
""".split())

LANG_SETS = {
    "it": (IT_STRONG, IT_WEAK),
    "en": (EN_STRONG, EN_WEAK),
    "es": (ES_STRONG, ES_WEAK),
    "fr": (FR_STRONG, FR_WEAK),
    "de": (DE_STRONG, DE_WEAK),
    "pt": (PT_STRONG, PT_WEAK),
}


def clean_text(text):
    text = _TAG_RE.sub(" ", text or "")
    return text.lower().replace("’", "'").replace("–", " ").replace("—", " ")


def lead_text(raw):
    """Return the first part of the raw review, before any appended translation.

    Many reviews have the original Italian text, then '<br/><br/>' and an English
    translation. Use only the first part (or the first ~350 chars) to classify.
    """
    raw = raw or ""
    cut = raw.lower().find("<br")
    if cut > 0:
        head = clean_text(raw[:cut]).strip()
        if len(head) >= 30:
            return head[:350]
    return clean_text(raw)[:350]


def marker_scores(tokens):
    scores = {lang: 0 for lang in LANG_SETS}
    strong_it = 0
    for tok in tokens:
        for lang, (strong, weak) in LANG_SETS.items():
            if tok in strong:
                scores[lang] += 2
                if lang == "it":
                    strong_it += 1
            elif tok in weak:
                scores[lang] += 1
    return scores, strong_it


def is_italian_text(text):
    """Return True when the review text is Italian."""
    lead = lead_text(text)
    # Italian uses Latin script only: skip Korean, Chinese, Russian, Greek, ...
    letters = [ch for ch in lead if ch.isalpha()]
    if letters:
        latin = sum(1 for ch in letters if ch < "\u0250")
        if latin / len(letters) < 0.7:
            return False
    tokens = _TOK_RE.findall(lead)
    if not tokens:
        return False
    scores, strong_it = marker_scores(tokens)
    it_score = scores["it"]
    other_max = max(scores["en"], scores["es"], scores["fr"], scores["de"])
    if it_score == 0:
        return False
    # very short reviews: the detector is weak on 1-3 words, trust the markers
    if len(tokens) <= 3:
        return it_score > other_max
    # clear non-Italian text: skip the slow detector
    if strong_it == 0 and other_max >= it_score + 8:
        return False
    try:
        langs = detect_langs(lead)
    except Exception:
        langs = []
    if not langs:
        return strong_it >= 2 and it_score >= other_max + 3
    top = langs[0]
    if top.lang == "it":
        if top.prob >= 0.9 and it_score >= other_max:
            return True
        if top.prob >= 0.5 and it_score >= other_max + 2:
            return True
        return strong_it >= 2 and it_score >= other_max + 2
    # detector says another language: accept Italian only with strong marker evidence
    return strong_it >= 3 and it_score >= other_max + 4


# Languages that the multilingual scorer handles with their own lexicon.
LANG_CODES = ("en", "es", "de", "it", "fr", "pt")
_UTOK_RE = re.compile(r"[^\W\d_]+", re.UNICODE)


def detect_language(text):
    """Return 'en', 'es', 'de', 'it', 'fr', 'pt', or 'other' for a review text.

    Rule: count marker words per language, then check langdetect.
    - non-Latin script -> 'other'
    - langdetect very sure (>= 0.85) about a known language -> that language
    - langdetect fairly sure (>= 0.60) and markers do not clearly disagree -> that language
    - markers clearly dominate (>= 6 points) -> best marker language
    - otherwise langdetect answer if known, else 'other'
    """
    lead = lead_text(text)
    letters = [ch for ch in lead if ch.isalpha()]
    if not letters:
        return "other"
    latin = sum(1 for ch in letters if ch < "\u0250")
    if latin / len(letters) < 0.7:
        return "other"
    tokens = _UTOK_RE.findall(lead)
    if not tokens:
        return "other"
    scores, _ = marker_scores(tokens)
    best_marker = max(scores, key=scores.get)
    try:
        langs = detect_langs(lead)
    except Exception:
        langs = []
    top = langs[0] if langs else None
    top_ok = top is not None and top.lang in LANG_CODES
    if top_ok and top.prob >= 0.85:
        return top.lang
    if top_ok and top.prob >= 0.60 and scores[top.lang] >= scores[best_marker] - 2:
        return top.lang
    if scores[best_marker] >= 6 and (not top_ok or scores[best_marker] >= scores[top.lang] + 2):
        return best_marker
    if top_ok:
        return top.lang
    return "other"
