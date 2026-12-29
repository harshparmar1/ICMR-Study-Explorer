"""Hybrid AI Healthcare & Research Assistant routing.

Priority 1: Immediate local emergency & clinical safety detection (never calls external API).
Priority 2: Local conversational replies & verified ICMR data (CSV, PDF passages, STW, guidelines).
Priority 3: OpenRouter API fallback for eligible general knowledge, conversation,
            low-risk health education, multilingual queries, and missing local evidence.

Always preserves official ICMR source URLs and page numbers for verified local answers,
never invents statistics or URLs, and incrementally trains `answer_model`.
"""
import datetime
import json
import re
import unicodedata
from pathlib import Path

from sklearn.feature_extraction.text import ENGLISH_STOP_WORDS, TfidfVectorizer

import answer_model
import openrouter_service
from analytics8 import analyse
from guidance import emergency, reply, route
from sync import allowed, snapshot

UNSAFE = re.compile(
    r"\b(?:dosage|dose\w*|prescri\w*|inject\w*|medication\w*|tablet\w*|"
    r"antibiotic\w*|metformin|insulin therapy|infusion|discontinue|"
    r"resuscitation|intravenous|bolus|transfusion|contraindicat\w*|"
    r"drip|increase dose|references)\b|\d*\s*(?:mg|mcg|ml|mmol)\b|/kg|https?://",
    re.I,
)

BOILERPLATE = re.compile(
    r"(?:no part of (?:this|these) (?:document|workflow|publication)|"
    r"prior written permission|copyright owner|all rights reserved|"
    r"this stw has been prepared|national experts of india|"
    r"department of health research|ministry of health and family welfare|"
    r"does not in any way bind a clinician|feasibility considerations|"
    r"transmitted or reproduced|antimicrobial resistance surveillance and research network\s+antimicrobial|"
    r"figure \d+|table \d+|annexure\b|appendix\b|issn\b|isbn\b|"
    r"new delhi\b.*\d{4}|preferably\s*<\s*\d+\s*mins|yes no yes no)",
    re.I,
)

# Multilingual emergency terms (English + Hinglish + Romanized Gujarati)
_MULTI_EMERGENCY = re.compile(
    r"\b(?:chhati\s+(?:ma|me)\s+(?:dukhavo|dard)|shvas\s+(?:levama\s+taklif|nahi\s+aa)|"
    r"saans\s+nahi|behosh|bahut\s+khoon|zeher|suicide|aathmhatya)\b",
    re.I,
)

# Script & transliterated language detection for Hindi / Gujarati / Hinglish / Romanized Gujarati
_DEVANAGARI_RE = re.compile(r"[\u0900-\u097F]")
_GUJARATI_RE = re.compile(r"[\u0A80-\u0AFF]")
_HINGLISH_RE = re.compile(
    r"\b(?:mujhe|mera|meri|mere|kya|kaise|karna|chahiye|thakan|neend|nind|dard|"
    r"bukhar|tabiyat|batao|sujhav|bahut|hoti|hota|lagta|lagti|khana|paani|sar\s*dard)\b",
    re.I,
)
_GUJLISH_RE = re.compile(
    r"\b(?:mane|maru|mari|mara|chhe|che|nathi|karvu|aavti|aave|ungh|oongh|"
    r"thak|lage|dukhe|dukhavo|taw|sharir|ghano|ghani|ratre|su\s+karvu|kem\s+cho)\b",
    re.I,
)

# Low-risk general wellness / self-care questions eligible for OpenRouter general education
# (strictly excluding prescription, dosage, diagnosis requests, and clinical BP readings).
_LOW_RISK_HEALTH_RE = re.compile(
    r"\b(?:tired\w*|fatigue\w*|exhausted|sleep\w*|insomnia|restless|headache\w*|"
    r"stress\w*|anxiet\w*|vitamin\s*(?:deficienc\w*|d|b12|c|iron)?|energy\s+level\w*|"
    r"healthy\s+lifestyle|stay\s+healthy|hydration|dehydrat\w*|posture|back\s+ache|"
    r"eye\s+strain|common\s+cold|cough|sore\s+throat|acidity|indigestion|bloating|"
    r"constipation|hair\s+fall|dry\s+skin|weight\s+loss|weight\s+gain|fitness|"
    r"workout|walk\w*|yoga|meditation|relax\w*|burnout|thak\w*|ungh|oongh|neend|nind|"
    r"thakan|dard|kamjori|kamzori|chakkar)\b",
    re.I,
)

_HIGH_RISK_PERSONAL_RE = re.compile(
    r"\b(?:dose\w*|dosage\w*|prescri\w*|which\s+(?:medicine|drug|tablet|pill)|"
    r"how\s+much\s+(?:medicine|tablet|mg|insulin)|insulin\s+dose|metformin|"
    r"amlodipine|antibiotic\w*|steroid\w*|tablet\w*|pills?|drug\w*|injection\w*|"
    r"stop\s+(?:my\s+)?medication|change\s+(?:my\s+)?dose|diagnos\w*|"
    r"do\s+i\s+have|am\s+i\s+having|is\s+this\s+cancer|is\s+this\s+dangerous|"
    r"pregnan\w*|infant|newborn|overdose|chemo\w*|surgery|mg)\b|\d{2,3}\s*/\s*\d{2,3}",
    re.I,
)

_GREETING_EXACT = {
    "hi", "hii", "hiii", "hey", "heyy", "hello", "helloo", "namaste", "namaskar",
    "kem cho", "good morning", "good afternoon", "good evening", "yo", "hola",
}
_HOW_ARE_YOU_RE = re.compile(r"^(?:hey[, ]+|hi[, ]+|hello[, ]+)?how are you(?:\s+doing|\s+today)?[?!.]*$", re.I)
_CAPABILITIES_RE = re.compile(
    r"\b(?:what can you do|what do you do|how can you help|your features|capabilities|help me use)\b",
    re.I,
)
_THANKS_RE = re.compile(r"^(?:thanks?|thank you(?:\s+so\s+much|\s+very\s+much)?|shukriya|dhanyavaad|aabhar)[!.]*$", re.I)
_BYE_RE = re.compile(r"^(?:bye|goodbye|see you|take care|good night)[!.]*$", re.I)

_FUTURE_STAT_RE = re.compile(
    r"\b(?:prevalence|rate|percentage|how many|exact|statistic\w*|figure\w*|count|cases|isolates)\b",
    re.I,
)


def safe(s):
    if not (35 <= len(s) <= 500):
        return False
    if UNSAFE.search(s) or BOILERPLATE.search(s):
        return False
    return sum(x.isalpha() for x in s) > len(s) * 0.60


def snippets(raw):
    raw = unicodedata.normalize("NFKC", raw.replace("\u200c", "")).replace("–", "-")
    parts = []
    for m in re.finditer(
        r"(?m)^(SYMPTOMS|RISK FACTORS|SIGNS AND SYMPTOMS|CLINICAL FEATURES)\s*\n"
        r"((?:[^\n]{1,70}\n){0,2}?)(\s*1\. [^\n]+(?:\n\d+\. [^\n]+){2,12})",
        raw,
    ):
        lead = " ".join(m[2].split())
        items = re.split(r"\s*\d+\.\s+", m[3])[1:]
        s = m[1].capitalize() + ": " + (lead + " " if lead else "") + ", ".join(items) + "."
        if safe(s):
            parts.append(s)
    for block in re.split(r"\n\s*\n|[•●∙]|\n(?=[A-Z][A-Z &()/-]{5,}\s*\n)", raw):
        text = " ".join(block.split())
        for s in re.split(r"(?<=[.?!])\s+(?=[A-Z])", text):
            s = re.sub(
                r"^(?:[A-Z /-]{4,} |(?:\d+\.)*\d+\s+|Definition\s+)+(?=[A-Z])",
                "",
                s,
            )
            if (
                safe(s)
                and s.endswith((".", "!", "?"))
                and re.search(
                    r"\b(is|are|includes?|associated|refers?|defined|means?|occurs?|"
                    r"causes?|common|conducted|characteri[sz]ed|risk factors?|"
                    r"symptoms?|signs?|can|may|have|has|was|were|affects?|leads?|"
                    r"results?|presents?|develops?|increases?|reduces?|helps?)\b",
                    s,
                    re.I,
                )
            ):
                parts.append(s)
    return list(dict.fromkeys(parts))[:15]


STOP = set(ENGLISH_STOP_WORDS) | {
    "please", "simple", "explain", "tell", "define", "describe", "icmr",
    "study", "report", "guidelines", "guideline", "latest", "india", "indian",
    "medical", "according", "information", "question", "meaning", "common",
    "main", "details", "signs", "symptoms", "cause", "causes", "risk",
    "factors", "factor", "complications", "definition", "known", "does",
    "difference", "understand", "related", "happen", "happens", "health",
    "general", "research", "disease", "diseases", "overview", "summary",
}
GENERIC_TERMS = {
    "syndrome", "condition", "disorder", "infection", "illness", "problem",
    "patient", "patients", "adult", "adults", "child", "children", "people",
    "acute", "chronic", "severe", "mild", "moderate", "primary", "secondary",
    "level", "levels", "type", "types", "care", "stage", "grade",
}


def terms(s):
    s = (
        s.lower()
        .replace("anemia", "anaemia")
        .replace("high blood pressure", "hypertension")
        .replace("t2dm", "type 2 diabetes")
        .replace("t1dm", "type 1 diabetes")
        .replace("diabetic", "diabetes")
        .replace("pre-diabetes", "prediabetes")
    )
    return set(re.findall(r"[a-z0-9]+", s)) - STOP


def detect_language(q):
    if _GUJARATI_RE.search(q):
        return "gu"
    if _DEVANAGARI_RE.search(q):
        return "hi"
    if _GUJLISH_RE.search(q):
        return "gu-Latn"
    if _HINGLISH_RE.search(q):
        return "hi-Latn"
    return "en"


def _local_conversation(q):
    """Handle common greetings & capability questions locally without API calls."""
    cleaned = re.sub(r"[!.,?]+$", "", q.strip()).strip().lower()
    if cleaned in _GREETING_EXACT:
        if cleaned == "kem cho":
            return reply(
                "General Conversation",
                "Hu saras chhu! Hu tamari su madad kari shaku? Tame health, ICMR research, diseases, studies ke data vishe puchi shako chho.",
            )
        if cleaned in ("namaste", "namaskar"):
            return reply(
                "General Conversation",
                "Namaste! How can I help you today? You can ask me about health, ICMR research, diseases, medical studies or healthcare data.",
            )
        return reply(
            "General Conversation",
            "Hello! How can I help you today? You can ask me about health, ICMR research, diseases, medical studies or healthcare data.",
        )
    if _HOW_ARE_YOU_RE.match(q.strip()):
        return reply(
            "General Conversation",
            "I'm here and ready to help! What would you like to know today?",
        )
    if _CAPABILITIES_RE.search(q):
        return reply(
            "General Conversation",
            "Here is what I can help you with:\n"
            "- **ICMR Statistics & Comparisons**: Ask about anaemia, diabetes, prediabetes, hypertension, obesity, and AMR hospital surveillance across India and states/UTs.\n"
            "- **Excel Downloads**: Export matching indicator results and calculations directly to Excel.\n"
            "- **ICMR PDF & Workflow Search**: Look up verified passages, Standard Treatment Workflows (STW), and guideline references with official links and page numbers.\n"
            "- **General Health Education & Conversation**: Ask everyday wellness questions or general topics in English, Hindi, Gujarati, Hinglish, or Romanized Gujarati (using OpenRouter AI when verified local ICMR data is unavailable).",
        )
    if _THANKS_RE.match(q.strip()):
        return reply(
            "General Conversation",
            "You're welcome! Let me know if you have any more questions about health or ICMR research data.",
        )
    if _BYE_RE.match(q.strip()):
        return reply(
            "General Conversation",
            "Take care! Come back anytime you need health information or ICMR research insights.",
        )
    return None


def _future_year_check(q):
    """Prevent fabricating exact statistics for future years beyond current data."""
    years = [int(y) for y in re.findall(r"\b(20\d{2}|21\d{2})\b", q)]
    current_year = datetime.date.today().year
    future_years = sorted({y for y in years if y > current_year})
    if future_years and _FUTURE_STAT_RE.search(q):
        yrs = ", ".join(str(y) for y in future_years)
        return reply(
            "Evidence unavailable",
            f"No verified ICMR statistic is available for future year {yrs}. "
            "I cannot provide or fabricate future prevalence figures. "
            "You can ask for the latest available verified data instead (for example, diabetes prevalence in India for 2008–2020 or anaemia for 2023–2025).",
        )
    return None


def find_evidence(q, docs):
    """Search indexed local ICMR PDFs and return excerpt with official source URL & page."""
    import clinical as c

    state = c.load()
    topic = terms(q)
    if not topic:
        return None

    focus = ""
    for pattern, word in [
        (r"symptoms?|signs?", r"symptom|sign|present|manifestation|fever|cough|pain|fatigue|nausea"),
        (r"risk factors?|causes?|why", r"risk|caus|associat|due to|etiolog|factor"),
        (r"complication", r"complication|damage|consequence|organ|failure"),
        (
            r"what is|define|definition|meaning|what are",
            r"\b(?:is|are|defined|refers|means|conducted|characteri[sz]ed|stands for)\b",
        ),
    ]:
        if re.search(pattern, q, re.I):
            focus = word
            break

    is_def = focus.startswith(r"\b(?:is|are")
    strict_corpus = []
    broad_corpus = []
    links = []

    def add(title, url, page, text, edition=""):
        if not allowed(url):
            return
        ref = (title + (" · " + edition if edition else ""), url, page)
        title_hits = terms(title)
        if topic <= title_hits and not page:
            links.append(ref)
        if not safe(text) or not text.endswith((".", "!", "?")):
            return
        words = terms(text)
        if not words:
            return
        overlap = topic & (words | title_hits)
        if not overlap:
            return
        if focus.startswith("risk") and re.match(r"No |There is no ", text, re.I):
            return
        strict_ok = topic <= (words | title_hits)
        focus_ok = not focus or bool(re.search(focus, text, re.I))
        if strict_ok and focus_ok and (topic & words or re.search(r"symptom|sign|risk factor|complication", text, re.I)):
            if is_def:
                prefix = re.split(
                    r"\b(?:is|are|means|refers|was|conducted|defined)\b",
                    text,
                    1,
                    flags=re.I,
                )[0]
                if "conducted" in text and topic <= words:
                    strict_corpus.append((text, ref))
                elif (
                    topic <= terms(prefix)
                    and len(prefix.split()) <= len(topic) + 3
                    and re.search(
                        r"\b(is a|is an|is defined|refers to|is characteri[sz]ed|are defined|means|conducted|stands for)\b",
                        text,
                        re.I,
                    )
                ):
                    strict_corpus.append((text, ref))
                else:
                    broad_corpus.append((text, ref))
            elif "risk factor" in q.lower() and "risk factor" not in text.lower():
                broad_corpus.append((text, ref))
            else:
                strict_corpus.append((text, ref))
        elif (
            focus_ok
            and (topic & words)
            and len(overlap - GENERIC_TERMS) >= 1
            and len(overlap) >= (len(topic) if len(topic) <= 2 else max(2, int(len(topic) * 0.75)))
        ):
            broad_corpus.append((text, ref))

    for u, title in state.get("docs", {}).items():
        add(title, u, None, "")
        entry = state.get("index", {}).get(u, {})
        digest = entry.get("hash")
        edition = c.DATES.get(digest) or c.CARDS.get(digest, ["edition unverified"])[0]
        for page, items in entry.get("passages", {}).items():
            for passage in items:
                add(title, u, int(page), passage, edition)

    reports = snapshot("pdf_index") or {}
    baseline = json.loads(Path(__file__).with_name("report_seed8.json").read_text("utf8"))
    for _, title, u in docs:
        add(title, u, None, "")
        entry = reports.get(u, baseline.get(u, {}))
        if u in baseline and entry.get("digest") == baseline[u].get("digest") and entry.get("ok"):
            for page, s in baseline[u]["text"]:
                add(title, u, page, s)
        if entry.get("ok"):
            for page, s in entry["text"]:
                add(title, u, page, s)

    corpus = strict_corpus if strict_corpus else broad_corpus
    if not corpus:
        if links:
            return reply(
                "Directory only",
                "I found related documents but no passage that answers this question. Open the sources to check their scope.",
                links[:4],
            )
        return None

    texts = [s for s, _ in corpus]
    vec = TfidfVectorizer(stop_words="english", ngram_range=(1, 2), token_pattern=r"(?u)\b\w+\b")
    m = vec.fit_transform([q] + texts)
    sim_scores = (m[1:] @ m[0].T).toarray().ravel()
    learned_bonuses = answer_model.rank_passages(q, texts)

    best_idx = 0
    best_score = -1.0
    for i, (sentence, _ref) in enumerate(corpus):
        bonus = learned_bonuses[i]
        s_terms = terms(sentence)
        if topic <= s_terms:
            bonus += 0.35
        if is_def:
            prefix = re.split(r"\b(?:is|are|refers|means)\b", sentence, 1, flags=re.I)[0]
            if terms(prefix) - {"mellitus"} == topic:
                bonus += 1.0
            if re.search(r"\b(?:is a|refers to|defined as|is an)\b", sentence, re.I):
                bonus += 0.25
        if "risk factor" in q.lower() and "risk factor" in sentence.lower():
            bonus += 0.3
        if re.search(r"symptom", q, re.I) and sentence.lower().startswith("symptoms:"):
            bonus += 0.4
        total = float(sim_scores[i]) + bonus
        if total > best_score:
            best_score = total
            best_idx = i

    if not strict_corpus and best_score < 0.25:
        if links:
            return reply(
                "Directory only",
                "I found related documents but no passage that answers this question. Open the sources to check their scope.",
                links[:4],
            )
        return None

    text, ref = corpus[best_idx]
    return reply("ICMR document excerpt · verify context", "“" + text + "”", [ref])


def _is_low_risk_health_question(q):
    """True for general everyday wellness / symptom education queries with no prescribing/emergency risk."""
    if _HIGH_RISK_PERSONAL_RE.search(q):
        return False
    return bool(_LOW_RISK_HEALTH_RE.search(q))


def _finalize(
    q,
    payload,
    source_label="ICMR Verified Data",
    disclaimer=None,
    used_openrouter=False,
    fallback_eligible=False,
    sensitive=False,
    privacy_redacted=0,
    train=True,
    error_code=None,
):
    out = dict(payload)
    out.setdefault("rows", [])
    out.setdefault("sources", [])
    out["source_label"] = source_label
    out["used_openrouter"] = bool(used_openrouter)
    out["fallback_eligible"] = bool(fallback_eligible)
    out["sensitive"] = bool(sensitive)
    out["privacy_redacted"] = int(privacy_redacted)
    if disclaimer:
        out["disclaimer"] = disclaimer
    if error_code:
        out["error_code"] = error_code

    if train:
        try:
            info = answer_model.train_on_answer(
                q,
                out.get("text", ""),
                mode=out.get("mode", ""),
                has_rows=bool(out.get("rows")),
            )
            out["training"] = info
            out["trained"] = True
        except Exception:
            out["trained"] = False
    return out


def _openrouter_fallback(
    q,
    reason,
    history=None,
    local_only=False,
    allow_external_health=True,
    is_health=False,
    train=True,
    fallback_message=None,
    lang="en",
):
    """Route an eligible query to OpenRouter with privacy & error safeguards."""
    if local_only:
        msg = fallback_message or (
            "No matching verified ICMR data was found locally, and Local-only mode is enabled "
            "(external AI was not called). Disable Local-only mode to get general AI-generated information."
        )
        return _finalize(
            q,
            reply("Evidence unavailable", msg),
            source_label="ICMR Verified Data",
            fallback_eligible=True,
            sensitive=is_health,
            train=train,
        )

    if is_health and not allow_external_health:
        msg = (
            "This appears to be a personal health question. For your privacy, it was kept local. "
            "Enable the external AI health permission checkbox if you would like general educational guidance "
            "from OpenRouter (personal identifiers are automatically removed). "
            "I cannot diagnose conditions or prescribe medicines."
        )
        return _finalize(
            q,
            reply("Personal care", msg),
            source_label="ICMR Verified Data",
            fallback_eligible=True,
            sensitive=True,
            train=train,
        )

    extra_context = f"Fallback reason: {reason}. Detected user language: {lang}."
    if is_health:
        extra_context += (
            " Include: possible common causes (without diagnosing), general self-care suggestions, "
            "useful follow-up questions, warning signs requiring urgent care, and when to consult a doctor."
        )
    if lang in ("hi", "hi-Latn"):
        extra_context += " Reply clearly in Hindi/Hinglish matching the user's style."
    elif lang in ("gu", "gu-Latn"):
        extra_context += " Reply clearly in Gujarati/Romanized Gujarati matching the user's style."

    res = openrouter_service.ask_openrouter(q, history=history, extra_context=extra_context)
    if res["ok"]:
        return _finalize(
            q,
            reply("OpenRouter AI – General Information", res["text"], []),
            source_label="OpenRouter AI – General Information",
            disclaimer=openrouter_service.AI_DISCLAIMER,
            used_openrouter=True,
            fallback_eligible=True,
            sensitive=is_health,
            privacy_redacted=res.get("redactions", 0),
            train=train,
        )

    # Graceful error handling when OpenRouter is missing/unavailable/rate-limited.
    friendly = res["text"]
    if res.get("error_code") == "high_risk_record":
        return _finalize(
            q,
            reply("Personal care", friendly),
            source_label="ICMR Verified Data",
            fallback_eligible=False,
            sensitive=True,
            train=train,
            error_code=res["error_code"],
        )
    return _finalize(
        q,
        reply("Evidence unavailable", friendly),
        source_label="ICMR Verified Data",
        fallback_eligible=True,
        sensitive=is_health,
        train=train,
        error_code=res.get("error_code"),
    )


def _source_label_for_local(mode):
    m = (mode or "").lower()
    if "emergency" in m:
        return "Emergency Guidance"
    if "csv analysis" in m:
        return "CSV Data Analysis"
    if "workflow" in m:
        return "ICMR Standard Treatment Workflow"
    if "excerpt" in m or "text search" in m or "qwen3" in m:
        return "ICMR PDF Evidence"
    if "general conversation" in m:
        return "General Conversation"
    return "ICMR Verified Data"


def respond(
    q,
    scope,
    records,
    select,
    display,
    seed,
    status,
    train=True,
    history=None,
    local_only=False,
    allow_external_health=True,
):
    q = (q or "").strip()
    lang = detect_language(q)

    # ── Priority 1: Emergency & Immediate Safety Detection ──────────────────
    alert = emergency(q)
    if not alert and _MULTI_EMERGENCY.search(q):
        alert = reply(
            "Possible emergency",
            "If this is happening now, call emergency services immediately (112 in India). Do not wait for a chat response.",
            [("India emergency response", "https://112.gov.in/", None)],
        )
    if alert:
        return _finalize(
            q,
            alert,
            source_label="Emergency Guidance",
            sensitive=True,
            train=train,
        )

    # ── Priority 2a: Fast Local Greetings & Capabilities ────────────────────
    convo = _local_conversation(q)
    if convo:
        return _finalize(q, convo, source_label="General Conversation", train=train)

    # ── Priority 2b: Future-year Unverified Statistic Guard ─────────────────
    future = _future_year_check(q)
    if future:
        return _finalize(
            q,
            future,
            source_label="ICMR Verified Data",
            fallback_eligible=False,
            train=train,
        )

    # ── Priority 2c: Clinical / Personal Care Routing ───────────────────────
    personal = re.search(
        r"\b(my|i|mine|father|mother|patient|should|dosage|dose\w*|prescri\w*|"
        r"medication\w*|take|drug\w*|treatment|therap\w*|insulin dose|mg|"
        r"tablet\w*|medicine\w*|management|how to treat|diagnos\w*)\b|\d+\s*/\s*\d+",
        q,
        re.I,
    )
    is_low_risk_wellness = _is_low_risk_health_question(q)

    if personal:
        # Low-risk wellness/symptom questions in English, Hindi, or Gujarati
        # route directly to general health education fallback (never prescribing/diagnosing).
        if is_low_risk_wellness and not re.search(r"\b(icmr|workflow|guideline|case\s+study|diabetes\s+diet|type\s+[12])\b", q, re.I):
            return _openrouter_fallback(
                q,
                reason="low_risk_health_education",
                history=history,
                local_only=local_only,
                allow_external_health=allow_external_health,
                is_health=True,
                train=train,
                lang=lang,
            )
        result = route(q)
        if result:
            # Keep hard Personal care, Scope check, Reference only, and verified workflows LOCAL.
            return _finalize(
                q,
                result,
                source_label=_source_label_for_local(result["mode"]),
                fallback_eligible=False,
                sensitive=(result["mode"] == "Personal care"),
                train=train,
            )

    # ── Priority 2d: CSV Analytics & Verified ICMR Numbers ──────────────────
    data = records(scope)
    result = analyse(q, data)
    if result is not None:
        return _finalize(
            q,
            dict(
                mode="CSV analysis · " + scope + " · " + status(),
                text=result["text"],
                rows=[list(map(display, r[:-1])) + [r[-1]] for r in result["rows"]],
                sources=[],
            ),
            source_label="CSV Data Analysis",
            train=train,
        )

    docs = snapshot("catalogue") or seed

    # Multilingual low-risk wellness queries (e.g. Gujarati/Hindi without English "I"/"my")
    if lang != "en" and is_low_risk_wellness:
        return _openrouter_fallback(
            q,
            reason="multilingual_health_education",
            history=history,
            local_only=local_only,
            allow_external_health=allow_external_health,
            is_health=True,
            train=train,
            lang=lang,
        )

    # ── Priority 2e: Descriptive ICMR PDF Evidence ──────────────────────────
    descriptive = re.search(
        r"\b(what is|what are|explain|define|meaning|causes?|signs?|symptoms?|"
        r"complications?|risk factors?|describe|why|how does|how do)\b",
        q,
        re.I,
    )
    if descriptive and not personal and not re.search(
        r"\b(prevent\w*|diet|lifestyle|treat\w*|guidelines?|should|medicine\w*|"
        r"exercise|cure|protocol|manage\w*|case|advice|help me|pain now)\b",
        q,
        re.I,
    ):
        found = find_evidence(q, docs)
        if found and found["mode"] != "Directory only":
            return _finalize(q, found, source_label="ICMR PDF Evidence", train=train)
        # Missing verified local evidence → eligible for OpenRouter fallback.
        # Keep unknown medical syndromes? Wait: general knowledge like "What is machine learning?"
        # MUST fall back to OpenRouter per Test 6.
        if found and found["mode"] == "Directory only":
            return _finalize(
                q,
                found,
                source_label="ICMR PDF Evidence",
                fallback_eligible=False,
                train=train,
            )
        return _openrouter_fallback(
            q,
            reason="evidence_missing_descriptive",
            history=history,
            local_only=local_only,
            allow_external_health=allow_external_health,
            is_health=bool(_LOW_RISK_HEALTH_RE.search(q)),
            train=train,
            fallback_message="No verified passage matched this question in the loaded ICMR documents.",
            lang=lang,
        )

    # ── Priority 2f: Clinical Workflows & ICMR Education ────────────────────
    result = route(q)
    if result:
        return _finalize(
            q,
            result,
            source_label=_source_label_for_local(result["mode"]),
            fallback_eligible=False,
            sensitive=(result["mode"] == "Personal care"),
            train=train,
        )

    # ── Priority 2g: TF-IDF Direct Lookup & Local PDF Passage Search ────────
    from assistant import answer, retrieve

    if retrieve(q, data, select):
        res = answer(q, data, docs, select, display)
        return _finalize(
            q,
            res,
            source_label=_source_label_for_local(res["mode"]),
            train=train,
        )

    found = find_evidence(q, docs)
    if found and found["mode"] != "Directory only":
        return _finalize(q, found, source_label="ICMR PDF Evidence", train=train)
    if found and found["mode"] == "Directory only":
        return _finalize(q, found, source_label="ICMR PDF Evidence", fallback_eligible=False, train=train)

    # ── Priority 3: OpenRouter API Fallback ─────────────────────────────────
    reason = "multilingual_query" if lang != "en" else (
        "low_risk_health_education" if is_low_risk_wellness else "general_or_missing_evidence"
    )
    return _openrouter_fallback(
        q,
        reason=reason,
        history=history,
        local_only=local_only,
        allow_external_health=allow_external_health,
        is_health=is_low_risk_wellness,
        train=train,
        lang=lang,
    )
