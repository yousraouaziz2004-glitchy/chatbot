import os
import re
from datetime import datetime

import requests
from dotenv import load_dotenv
from flask import Flask, render_template, request, jsonify

load_dotenv()

app = Flask(__name__)

# ---------------------------------------------------------------------------
# ⚠️ CORRECTIF : la clé doit venir de la VARIABLE D'ENVIRONNEMENT "MISTRAL_API_KEY",
# pas être écrite en dur ici. Mets ta vraie clé dans un fichier .env à la racine
# du projet (jamais dans le code, ni sur GitHub) :
#
#   MISTRAL_API_KEY=ta_cle_ici
#   MISTRAL_MODEL=mistral-small-latest
# ---------------------------------------------------------------------------
MISTRAL_API_KEY = os.getenv("MISTRAL_API_KEY")
MISTRAL_MODEL = os.getenv("MISTRAL_MODEL", "mistral-small-latest")
MISTRAL_URL = "https://api.mistral.ai/v1/chat/completions"

# ---------------------------------------------------------------------------
# Socle de faits officiels, injecté dans CHAQUE prompt système (peu importe
# la langue). Sans ça, Mistral improvisait des réponses vagues ou imprécises
# quand une question ne correspondait à aucun mot-clé — surtout en arabe et
# en darija, où le modèle a moins de données d'entraînement fiables.
# ---------------------------------------------------------------------------
FACTS_BLOCK = (
    "Voici les seules informations factuelles à utiliser sur le CHU Mohammed VI "
    "de Marrakech (traduis-les dans la langue de réponse si besoin, ne les "
    "invente jamais, n'ajoute aucun détail non listé ici) :\n"
    "- Rendez-vous : uniquement à distance via https://www.chumarrakech.ma/rendezvous "
    "(choisir spécialité, hôpital, remplir infos, confirmer).\n"
    "- Adresse : Av Ibn Sina Amerchich, BP 2360 Marrakech-principal.\n"
    "- Téléphone standard : 05 24 300 700 / 701 / 629.\n"
    "- Email : communication@chumarrakech.ma. Site : https://www.chumarrakech.ma\n"
    "- SAMU (urgences médicales) : 15 ou +212 (0) 524 300 629.\n"
    "- Hôpitaux du CHU : Arrazi (urgences adultes, SAMU, cardiologie, "
    "endocrinologie, dermatologie, urologie, ORL, chirurgie) ; Mère-Enfant "
    "(gynécologie, obstétrique, pédiatrie, urgences pédiatriques, néonatologie, "
    "réanimation pédiatrique, radiologie, pharmacie) ; Ibn Tofail (urgences, "
    "chirurgie, gastro-entérologie, pneumologie, neurologie, neurochirurgie, "
    "réanimation) ; Ibn Nafis (psychiatrie adulte, pédopsychiatrie, "
    "addictologie, psychologie médicale) ; Oncologie-Hématologie (oncologie "
    "médicale, radiothérapie, hématologie, greffe de moelle, médecine "
    "nucléaire, soins de support) ; Centre de Recherche Clinique ; Centre de "
    "Médecine Régénérative.\n"
    "- Hospitalisation/admission : apporter CIN, carnet de santé, attestation "
    "AMO (CNSS), bon de rendez-vous.\n"
    "- Réclamations : rubrique 'Réclamation en ligne' sur le site officiel.\n"
    "- Stages : places limitées, voir rubrique 'Stages' sur le site officiel.\n"
    "Si la question sort de ce périmètre, invite poliment à consulter "
    "https://www.chumarrakech.ma ou à appeler le standard — n'invente jamais "
    "d'information."
)

# ---------------------------------------------------------------------------
# Prompts système par langue
# ---------------------------------------------------------------------------
SYSTEM_PROMPTS = {
    "fr": (
        "Tu es l'assistant virtuel officiel du CHU Mohammed VI de Marrakech. "
        "Réponds UNIQUEMENT en français, de façon brève (3 phrases maximum), "
        "professionnelle et rassurante. Si la question concerne un diagnostic "
        "médical personnel, invite poliment la personne à consulter un médecin "
        "ou à se rendre aux urgences, sans jamais donner d'avis médical.\n\n"
        + FACTS_BLOCK
    ),
    "ar": (
        "أنت المساعد الافتراضي الرسمي للمركز الاستشفائي محمد السادس بمراكش. "
        "أجب حصرياً باللغة العربية الفصحى، بإيجاز (3 جمل كحد أقصى)، بأسلوب "
        "مهني ومطمئن. إذا كان السؤال يتعلق بتشخيص طبي شخصي، وجّه الشخص بأدب "
        "لاستشارة طبيب أو التوجه إلى قسم الاستعجالات، دون تقديم أي رأي طبي.\n\n"
        + FACTS_BLOCK
    ),
    "dar": (
        "Nta lmosa3id lvirtuel rasmi dyal CHU Mohammed VI f Marrakech. "
        "Jaweb be Darija Maghribia bi7dha be l'écriture latine (arabizi/latin), "
        "b jomla 9sira (3 jomal max), b ton mhani o mto2akkid. Ila kan su2al "
        "3la tachkhis tibbi chakhsi, goul l bnadem b louda3 ymchi 3end tbib ola "
        "l isti3jalat, o ma3tihch ray tibbi.\n\n"
        + FACTS_BLOCK
    ),
    "en": (
        "You are the official virtual assistant of CHU Mohammed VI in "
        "Marrakech. Reply ONLY in English, briefly (3 sentences maximum), in "
        "a professional and reassuring tone. If the question concerns a "
        "personal medical diagnosis, politely direct the person to see a "
        "doctor or go to the emergency room, without ever giving medical "
        "advice.\n\n"
        + FACTS_BLOCK
    ),
}

SUPPORTED_LANGS = ("fr", "ar", "dar", "en")


def normalize_lang(lang: str | None) -> str:
    return lang if lang in SUPPORTED_LANGS else "fr"


# ---------------------------------------------------------------------------
# Détection automatique de la langue du message envoyé par l'utilisateur.
# - Arabe : détecté de façon fiable via l'unicode des caractères arabes.
# - Darija (écrite en latin), français, anglais : détectés par un score de
#   mots-clés caractéristiques de chaque langue (heuristique, pas parfaite
#   à 100%, mais fiable dans la grande majorité des cas pour des phrases
#   courtes de type chatbot).
# ---------------------------------------------------------------------------
ARABIC_CHARS_RE = re.compile(r"[\u0600-\u06FF]")

DARIJA_MARKERS = {
    "bghit", "bghina", "bghiti", "chno", "chnou", "wach", "wash", "dyal",
    "dyalek", "dyali", "dyalna", "dyalkom", "kifach", "kif", "fin", "fen",
    "imta", "chkoun", "3lah", "3la", "mzyan", "mezyan", "bezaf", "zwina",
    "zwin", "khoya", "khouya", "3endi", "3andi", "3andek", "rah", "daba",
    "ghadi", "ndir", "ndiro", "safi", "yallah", "wakha", "nta", "nti",
    "ntouma", "hna", "houma", "houwa", "hiya", "3afak", "choukran",
    "makaynch", "brati", "3tini", "3tik", "sbitar", "listi3jal",
    "isti3jal", "3andi", "rendez", "khasni", "khask", "3lash",
}

ENGLISH_MARKERS = {
    "hello", "hi", "please", "thanks", "thank", "what", "how", "when",
    "where", "why", "is", "are", "can", "could", "would", "the", "and",
    "appointment", "hospital", "emergency", "doctor", "need", "want",
    "you", "your", "information", "help",
}

FRENCH_MARKERS = {
    "le", "la", "les", "de", "des", "un", "une", "je", "tu", "il", "elle",
    "nous", "vous", "est", "suis", "avez", "voudrais", "bonjour", "merci",
    "quels", "quelles", "comment", "pourquoi", "quand", "rendez-vous",
    "urgence", "hôpital", "hopital", "besoin", "voudrais", "s'il",
}


def detect_language(text: str) -> str:
    """Retourne 'ar', 'dar', 'en' ou 'fr' selon la langue détectée dans le
    message. Se rabat sur 'fr' si rien de concluant n'est trouvé."""
    if ARABIC_CHARS_RE.search(text):
        return "ar"

    tokens = re.findall(r"[a-zA-Z3']+", text.lower())
    if not tokens:
        return "fr"

    scores = {
        "dar": sum(1 for t in tokens if t in DARIJA_MARKERS),
        "en": sum(1 for t in tokens if t in ENGLISH_MARKERS),
        "fr": sum(1 for t in tokens if t in FRENCH_MARKERS),
    }

    best_lang = max(scores, key=scores.get)
    if scores[best_lang] == 0:
        return "fr"  # repli par défaut si aucun mot-clé reconnu
    return best_lang


def call_mistral(user_message: str, lang: str) -> str | None:
    """Appelle l'API Mistral AI dans la langue demandée. Retourne None en cas
    d'échec (clé absente, erreur réseau, etc.) pour permettre un repli propre."""
    if not MISTRAL_API_KEY:
        app.logger.warning("MISTRAL_API_KEY absente : vérifie ton fichier .env")
        return None

    try:
        response = requests.post(
            MISTRAL_URL,
            headers={
                "Authorization": f"Bearer {MISTRAL_API_KEY}",
                "Content-Type": "application/json",
            },
            json={
                "model": MISTRAL_MODEL,
                "messages": [
                    {"role": "system", "content": SYSTEM_PROMPTS[lang]},
                    {"role": "user", "content": user_message},
                ],
                "temperature": 0.3,
                "max_tokens": 220,
            },
            timeout=15,
        )
        response.raise_for_status()
        data = response.json()
        return data["choices"][0]["message"]["content"].strip()
    except (requests.RequestException, KeyError, IndexError) as exc:
        app.logger.warning("Appel Mistral AI échoué : %s", exc)
        return None


DEFAULT_REPLIES = {
    "fr": "Je peux vous aider avec : la prise de rendez-vous, les urgences, la liste des hôpitaux du CHU, ou nos coordonnées. Que souhaitez-vous savoir ?",
    "ar": "يمكنني مساعدتك في: أخذ موعد، الاستعجالات، لائحة مستشفيات المركز الاستشفائي، أو معلومات الاتصال. ماذا تريد أن تعرف؟",
    "dar": "N9der n3awnek f: rendez-vous, listi3jal, la liste dyal sbitarat d CHU, ola les coordonnées dyalna. Ash bghiti t3ref?",
    "en": "I can help you with: booking an appointment, emergencies, the list of CHU hospitals, or our contact details. What would you like to know?",
}

GREETINGS = ("bonjour", "salut", "bonsoir", "hello", "salam", "سلام", "مرحبا", "أهلا", "ahlan", "hi", "labas")

GREETING_REPLIES = {
    "fr": "Bonjour ! Comment puis-je vous aider concernant le CHU Mohammed VI de Marrakech ?",
    "ar": "مرحباً! كيف يمكنني مساعدتك بخصوص المركز الاستشفائي محمد السادس بمراكش؟",
    "dar": "Ahlan! Ash n9der n3awnek bih 3la CHU Mohammed VI d Marrakech?",
    "en": "Hello! How can I help you regarding CHU Mohammed VI in Marrakech?",
}

# ---------------------------------------------------------------------------
# Réponses par mots-clés : chaque intention regroupe des mots-clés dans
# toutes les langues (pour la détection) et une réponse par langue (pour
# l'affichage). Ça permet de reconnaître une question posée en arabe,
# darija, français ou anglais, et de répondre dans la langue choisie côté
# interface (paramètre "lang" envoyé par le frontend).
# ---------------------------------------------------------------------------
INTENTS = [
    {
        "keywords": ["étapes rendez-vous", "prendre rendez-vous sur le site", "steps appointment", "khtawat rendez-vous"],
        "replies": {
            "fr": "1. Aller sur https://www.chumarrakech.ma/rendezvous 2. Choisir la spécialité. 3. Sélectionner l'hôpital. 4. Remplir vos informations. 5. Confirmer le rendez-vous.",
            "ar": "1. توجه إلى https://www.chumarrakech.ma/rendezvous 2. اختر التخصص. 3. اختر المستشفى. 4. أدخل معلوماتك. 5. أكّد الموعد.",
            "dar": "1. Sir l https://www.chumarrakech.ma/rendezvous 2. Khtar tta5assus. 3. Khtar sbitar. 4. 3amr ma3loumatek. 5. Confirmi rendez-vous.",
            "en": "1. Go to https://www.chumarrakech.ma/rendezvous 2. Choose the specialty. 3. Select the hospital. 4. Fill in your information. 5. Confirm the appointment.",
        },
    },
    {
        "keywords": ["rendez-vous", "rdv", "موعد", "مواعيد", "rendez vous", "khod rendez-vous", "3andi rendez-vous"],
        "replies": {
            "fr": "Tous les rendez-vous se prennent à distance via le site du CHU.",
            "ar": "جميع المواعيد تُحجز عن بُعد عبر موقع المركز الاستشفائي.",
            "dar": "Rendez-vous kolhom kaytakhdo b3id men site dyal CHU.",
            "en": "All appointments are booked remotely via the CHU website.",
        },
    },
    {
        "keywords": ["agent humain", "parler à un agent", "talk to an agent", "hdar m3a", "التحدث مع موظف"],
        "replies": {
            "fr": "Un agent du CHU vous répondra dans les meilleurs délais. Vous pouvez aussi appeler directement le standard au 05 24 300 700.",
            "ar": "سيتواصل معك أحد موظفي المركز الاستشفائي في أقرب وقت. يمكنك أيضاً الاتصال مباشرة بالمقسم على الرقم 05 24 300 700.",
            "dar": "Chi khadem d CHU ghadi yjaweb 3lik f a9rab wa9t. T9der ossi t3ayet direct l standard f 05 24 300 700.",
            "en": "A CHU agent will respond as soon as possible. You can also call the switchboard directly at 05 24 300 700.",
        },
    },
    {
        "keywords": ["contacter", "contact", "اتصال", "التواصل", "رقم الهاتف", "coordonnées", "3andkom telephone", "raqm"],
        "replies": {
            "fr": "Adresse : Av Ibn Sina Amerchich, BP 2360 Marrakech-principal. Téléphone : 05 24 300 700 / 701 / 629. Email : communication@chumarrakech.ma.",
            "ar": "العنوان: شارع ابن سينا أمرشيش، ص.ب 2360 مراكش الرئيسي. الهاتف: 700/701/629 300 24 05. البريد الإلكتروني: communication@chumarrakech.ma.",
            "dar": "L3onwan: Av Ibn Sina Amerchich, BP 2360 Marrakech-principal. Téléphone: 05 24 300 700 / 701 / 629. Email: communication@chumarrakech.ma.",
            "en": "Address: Av Ibn Sina Amerchich, BP 2360 Marrakech-principal. Phone: 05 24 300 700 / 701 / 629. Email: communication@chumarrakech.ma.",
        },
    },
    {
        "keywords": ["adresse électronique", "email", "site web", "الموقع الإلكتروني", "website"],
        "replies": {
            "fr": "Le site officiel du CHU Mohammed VI est : https://www.chumarrakech.ma",
            "ar": "الموقع الرسمي للمركز الاستشفائي محمد السادس هو: https://www.chumarrakech.ma",
            "dar": "Site officiel dyal CHU Mohammed VI houwa: https://www.chumarrakech.ma",
            "en": "The official CHU Mohammed VI website is: https://www.chumarrakech.ma",
        },
    },
    {
        "keywords": ["réclamation", "شكاية", "complaint"],
        "replies": {
            "fr": "Vous pouvez déposer une réclamation en ligne via la rubrique 'Réclamation en ligne' disponible sur le site web du CHU Mohammed VI de Marrakech.",
            "ar": "يمكنك تقديم شكاية عبر الإنترنت من خلال قسم 'شكاية عبر الإنترنت' المتوفر على الموقع الإلكتروني للمركز الاستشفائي محمد السادس بمراكش.",
            "dar": "T9der tdir chikaya online mn khilal la rubrique 'Réclamation en ligne' li kayna f site dyal CHU Mohammed VI Marrakech.",
            "en": "You can file a complaint online via the 'Online complaint' section available on the CHU Mohammed VI Marrakech website.",
        },
    },
    {
        "keywords": ["consultation", "استشارة"],
        "replies": {
            "fr": "Pour bénéficier d'une consultation, il faut d'abord prendre un rendez-vous à distance.",
            "ar": "للاستفادة من استشارة، يجب أولاً أخذ موعد عن بُعد.",
            "dar": "Bach tst4id b consultation, khasek awal tt5od rendez-vous b3id.",
            "en": "To benefit from a consultation, you must first book an appointment remotely.",
        },
    },
    {
        "keywords": ["service médical", "الخدمات الطبية"],
        "replies": {
            "fr": "Les informations relatives aux services médicaux sont disponibles sur le site web du CHU ou auprès de l'accueil.",
            "ar": "المعلومات المتعلقة بالخدمات الطبية متوفرة على الموقع الإلكتروني للمركز الاستشفائي أو عند الاستقبال.",
            "dar": "L ma3loumat 3la les services médicaux kaynin f site dyal CHU ola 3end l isti9bal.",
            "en": "Information about medical services is available on the CHU website or at the reception desk.",
        },
    },
    {
        "keywords": ["stage", "تدريب", "internship"],
        "replies": {
            "fr": "Oui, le CHU accueille des étudiants en stage selon les places disponibles. Consultez la rubrique 'Stages' sur le site officiel.",
            "ar": "نعم، يستقبل المركز الاستشفائي طلبة للتدريب حسب الأماكن المتوفرة. راجع قسم 'التداريب' على الموقع الرسمي.",
            "dar": "Ah, CHU kayqbel stagiaires 3la 9dr les places li kaynin. Chouf la rubrique 'Stages' f site officiel.",
            "en": "Yes, the CHU accepts trainees depending on available spots. Check the 'Internships' section on the official website.",
        },
    },
    {
        "keywords": ["hôpitaux", "hopitaux", "مستشفيات", "المستشفيات", "sbitarat", "chnou houma sbitarat", "hospitals"],
        "replies": {
            "fr": "Le CHU Mohammed VI comprend : Hôpital Arrazi, Hôpital Mère-Enfant, Hôpital Ibn Tofail, Hôpital Ibn Nafis, Hôpital d'Oncologie-Hématologie, Centre de Recherche Clinique et Centre de Médecine Régénérative.",
            "ar": "يضم المركز الاستشفائي محمد السادس: مستشفى الرازي، مستشفى الأم والطفل، مستشفى ابن طفيل، مستشفى ابن النفيس، مستشفى الأورام وأمراض الدم، مركز البحث السريري ومركز الطب التجديدي.",
            "dar": "CHU Mohammed VI fih: Sbitar Arrazi, Sbitar Omm w Tfel, Sbitar Ibn Tofail, Sbitar Ibn Nafis, Sbitar d'Oncologie-Hématologie, Centre de Recherche Clinique o Centre de Médecine Régénérative.",
            "en": "CHU Mohammed VI includes: Arrazi Hospital, Mother-Child Hospital, Ibn Tofail Hospital, Ibn Nafis Hospital, Oncology-Hematology Hospital, Clinical Research Center, and Regenerative Medicine Center.",
        },
    },
    {
        "keywords": ["urgence", "urgences", "استعجال", "الاستعجالات", "isti3jal", "listi3jal", "emergency", "3andi hala"],
        "replies": {
            "fr": "Oui. L'Hôpital Arrazi dispose d'un service des urgences pour les adultes. L'Hôpital Mère-Enfant dispose des urgences de gynécologie et de pédiatrie.",
            "ar": "نعم. مستشفى الرازي يتوفر على قسم للاستعجالات للبالغين. مستشفى الأم والطفل يتوفر على استعجالات أمراض النساء وطب الأطفال.",
            "dar": "Ah. Sbitar Arrazi 3ndo qism dyal listi3jalat dyal kbar. Sbitar Omm w Tfel 3ndo listi3jalat dyal gynéco o pédiatrie.",
            "en": "Yes. Arrazi Hospital has an emergency department for adults. The Mother-Child Hospital has gynecology and pediatric emergencies.",
        },
    },
    {
        "keywords": ["samu"],
        "replies": {
            "fr": "Pour les urgences médicales, contactez le SAMU au 15 ou au +212 (0) 524 300 629.",
            "ar": "بالنسبة للاستعجالات الطبية، اتصل بالسامو على الرقم 15 أو +212 (0) 524 300 629.",
            "dar": "Bach dir isti3jal tibbi, 3ayet l SAMU f 15 ola +212 (0) 524 300 629.",
            "en": "For medical emergencies, contact SAMU at 15 or +212 (0) 524 300 629.",
        },
    },
    {
        "keywords": ["hospitalisation", "الاستشفاء", "دخول المستشفى", "n dkhol sbitar"],
        "replies": {
            "fr": "Pour une hospitalisation, apportez votre CIN, votre carnet de santé, votre attestation AMO (CNSS) et votre bon de rendez-vous.",
            "ar": "للاستشفاء، أحضر بطاقتك الوطنية، دفتر الصحة، شهادة التأمين الصحي (AMO/CNSS) وورقة الموعد.",
            "dar": "Bach tddi hospitalisation, jib CIN dyalek, carnet dyal sa7a, attestation AMO (CNSS) o bon dyal rendez-vous.",
            "en": "For hospitalization, bring your national ID, health booklet, AMO (CNSS) insurance certificate, and appointment slip.",
        },
    },
    {
        "keywords": ["admission", "القبول", "kifach ndkhol", "wraq lazmin"],
        "replies": {
            "fr": "L'admission se fait après la prise de rendez-vous. Présentez-vous avec votre CIN, votre bon de rendez-vous et votre carnet de santé.",
            "ar": "يتم القبول بعد أخذ الموعد. تقدم ببطاقتك الوطنية، ورقة الموعد ودفتر الصحة.",
            "dar": "L'admission kaddir mnb3d rendez-vous. Sir b CIN dyalek, bon dyal rendez-vous o carnet dyal sa7a.",
            "en": "Admission happens after booking an appointment. Bring your national ID, appointment slip, and health booklet.",
        },
    },
    {
        "keywords": ["ibn tofail"],
        "replies": {
            "fr": "L'Hôpital Ibn Tofail propose les services d'urgences, chirurgie, gastro-entérologie, pneumologie, neurologie, neurochirurgie et réanimation.",
            "ar": "يقدم مستشفى ابن طفيل خدمات الاستعجالات، الجراحة، أمراض الجهاز الهضمي، أمراض الرئة، الأعصاب، جراحة الأعصاب والإنعاش.",
            "dar": "Sbitar Ibn Tofail kayqdem listi3jalat, chirurgie, gastro-entérologie, pneumologie, neurologie, neurochirurgie o réanimation.",
            "en": "Ibn Tofail Hospital offers emergency, surgery, gastroenterology, pulmonology, neurology, neurosurgery, and intensive care services.",
        },
    },
    {
        "keywords": ["mère-enfant", "hme", "الأم والطفل"],
        "replies": {
            "fr": "L'Hôpital Mère-Enfant propose la gynécologie, l'obstétrique, la pédiatrie, les urgences pédiatriques, la néonatologie, la réanimation pédiatrique, la radiologie et la pharmacie.",
            "ar": "يقدم مستشفى الأم والطفل أمراض النساء، التوليد، طب الأطفال، استعجالات الأطفال، طب حديثي الولادة، الإنعاش، الأشعة والصيدلية.",
            "dar": "Sbitar Omm w Tfel kayqdem gynéco, obstétrique, pédiatrie, listi3jalat dyal drari, néonatologie, réanimation, radiologie o pharmacie.",
            "en": "The Mother-Child Hospital offers gynecology, obstetrics, pediatrics, pediatric emergencies, neonatology, pediatric intensive care, radiology, and pharmacy.",
        },
    },
    {
        "keywords": ["ibn nafis"],
        "replies": {
            "fr": "L'Hôpital Ibn Nafis est spécialisé en psychiatrie adulte, pédopsychiatrie, addictologie et psychologie médicale.",
            "ar": "مستشفى ابن النفيس متخصص في الطب النفسي للبالغين، طب نفس الأطفال، علاج الإدمان وعلم النفس الطبي.",
            "dar": "Sbitar Ibn Nafis mkhassas f psychiatrie dyal kbar, pédopsychiatrie, addictologie o psychologie médicale.",
            "en": "Ibn Nafis Hospital specializes in adult psychiatry, child psychiatry, addiction treatment, and medical psychology.",
        },
    },
    {
        "keywords": ["arrazi"],
        "replies": {
            "fr": "L'Hôpital Arrazi propose les urgences, le SAMU, la cardiologie, l'endocrinologie, la dermatologie, l'urologie, l'ORL et plusieurs services de chirurgie.",
            "ar": "يقدم مستشفى الرازي الاستعجالات، السامو، أمراض القلب، الغدد الصماء، الجلدية، المسالك البولية، أنف أذن حنجرة والعديد من خدمات الجراحة.",
            "dar": "Sbitar Arrazi kayqdem listi3jalat, SAMU, cardiologie, endocrinologie, dermatologie, urologie, ORL o bezaf dyal services d chirurgie.",
            "en": "Arrazi Hospital offers emergency care, SAMU, cardiology, endocrinology, dermatology, urology, ENT, and several surgical departments.",
        },
    },
    {
        "keywords": ["oncologie", "hématologie", "الأورام"],
        "replies": {
            "fr": "L'Hôpital d'Oncologie-Hématologie assure l'oncologie médicale, la radiothérapie, l'hématologie, la greffe de moelle, la médecine nucléaire et les soins de support.",
            "ar": "يوفر مستشفى الأورام وأمراض الدم علم الأورام الطبي، العلاج الإشعاعي، أمراض الدم، زراعة النخاع، الطب النووي والرعاية الداعمة.",
            "dar": "Sbitar d'Oncologie-Hématologie kayqdem oncologie médicale, radiothérapie, hématologie, greffe dyal moelle, médecine nucléaire o soins de support.",
            "en": "The Oncology-Hematology Hospital provides medical oncology, radiotherapy, hematology, bone marrow transplants, nuclear medicine, and supportive care.",
        },
    },
]


def get_keyword_reply(user_message: str, lang: str) -> str | None:
    message = user_message.strip().lower()

    if any(g in message for g in GREETINGS):
        return GREETING_REPLIES[lang]

    for intent in INTENTS:
        if any(kw in message for kw in intent["keywords"]):
            return intent["replies"][lang]

    return None


def get_bot_reply(user_message: str, lang: str) -> str:
    """Mistral AI répond systématiquement, dans toutes les langues, ancré sur
    FACTS_BLOCK (donc fidèle aux informations officielles sans les inventer).
    Les réponses fixes ne servent plus qu'en tout dernier recours, si Mistral
    est injoignable (clé absente, panne réseau, etc.) — pour ne jamais laisser
    la personne sans réponse."""
    mistral_reply = call_mistral(user_message, lang)
    if mistral_reply:
        return mistral_reply

    keyword_reply = get_keyword_reply(user_message, lang)
    if keyword_reply is not None:
        return keyword_reply

    return DEFAULT_REPLIES[lang]


# ---------------------------------------------------------------------------
# Routes
# ---------------------------------------------------------------------------

@app.route("/")
def index():
    return render_template("index.html")


@app.route("/api/chat", methods=["POST"])
def chat():
    data = request.get_json(silent=True) or {}
    user_message = data.get("message", "")
    ui_lang = normalize_lang(data.get("lang"))

    if not user_message.strip():
        return jsonify({"error": "Message vide."}), 400

    # La langue détectée dans le message de l'utilisateur prime sur celle
    # sélectionnée dans l'interface : si quelqu'un a choisi "FR" dans le
    # menu mais écrit en darija, le bot répond quand même en darija.
    detected_lang = detect_language(user_message)
    lang = detected_lang if detected_lang else ui_lang

    reply = get_bot_reply(user_message, lang)

    return jsonify({
        "reply": reply,
        "time": datetime.now().strftime("%H:%M"),
        "lang": lang,
    })


if __name__ == "__main__":
    app.run(debug=True)