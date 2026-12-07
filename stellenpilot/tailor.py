"""Truthful CV tailoring, cover letters and a short report per job.

Rules that keep it honest:
* Bullets are copied verbatim from profile.toml. Tailoring only reorders and selects them.
* Generated text (summary, cover letter) passes a truth guard: numbers and known tools must
  appear in your real experience. A tool you do not have yet is allowed only in an honest
  sentence: "I have not used X yet" or "I would like to learn X" for a tool the ad names, and
  "I am learning X" only for a tool in your Learning list. A sentence that also claims use never passes.
* "Covered" and "missing" requirements are always computed by the program, never taken from the LLM.
Limits of the guard: it knows the tools in score.VOCAB and digits. It cannot judge spelled out
numbers ("twelve") or vague claims, so read every document before sending it.
Method credit: inspired by varunr89/resume-tailoring-skill (MIT), see NOTICE.md.
"""
from __future__ import annotations

from .http import friendly_error

import re
import shutil
import subprocess
from datetime import date
from pathlib import Path

from docx import Document
from docx.enum.text import WD_ALIGN_PARAGRAPH, WD_TAB_ALIGNMENT
from docx.oxml import OxmlElement
from docx.oxml.ns import qn
from docx.shared import Mm, Pt, RGBColor

from .score import RE_CACHE, _mentioned, learning_items, profile_text
from .llm import job_ad

# ---------------------------------------------------------------- truth guard

_NUM = re.compile(r"\d+(?:[.,]\d+)?(?:\s?%|[kKmM]\b)?")
# A tool you do not have may appear only in an honest sentence, and which honest sentences are allowed
# depends on the tool:
# * _GAP: you say you have NOT used it yet, or would like to learn it. True for any tool the ad names.
# * _STUDY: you say you ARE learning it now. True only for tools in your Learning list.
# A sentence that also says you used, built or ran something never counts (see _USED), so
# "I used Snowflake daily, a great learning experience" is rejected.
# "machine learning" and "deep learning" do not count; neither do loose words like "not yet" or "vertiefen".
_GAP = re.compile(r"\b(eager to learn|keen to learn|want to learn|would (?:like|love) to learn|glad to learn|happy to learn|looking forward to learning"
                  r"|not used \w+ yet|(?:haven't|have not|have never|never) (?:yet )?(?:used|worked with)|no (?:professional |practical |hands on )?experience (?:yet )?(?:with|in)|new to me"
                  r"|lerne\w*\s+(?:\w+\s+){0,3}gerne?\b|einzuarbeiten|einarbeiten|aneignen|anzueignen"
                  r"|noch keine (?:praktische |berufliche )?erfahrung|noch nicht (?:gearbeitet|eingesetzt|genutzt|verwendet))\b", re.I)
_STUDY = re.compile(r"(?<!machine )(?<!deep )(?<!reinforcement )\b(learning|currently studying|still building"
                    r"|lerne\w*|arbeite\w*\s+(?:ich\s+)?mich\b[^.]{0,40}\bein|einarbeitung)\b", re.I)
_USED = re.compile(r"\b(used|using|built|building|worked|working with|developed|deployed|implemented|designed|maintained|managed"
                   r"|created|wrote|written|ran|running|operated|migrated|automated|delivered|production|professionally|daily"
                   r"|years? of|eingesetzt|genutzt|verwendet|entwickelt|gebaut|umgesetzt|gearbeitet|betreut|einsetze|nutze)\b", re.I)
_SENTENCE = re.compile(r"[^.!?\n]+[.!?]?")


def _honest_kind(sentence: str) -> str:
    """'gap', 'study' or '' for a sentence that mentions a tool you do not have."""
    gap = bool(_GAP.search(sentence))
    rest = _GAP.sub(" ", sentence)
    study = bool(_STUDY.search(rest))
    if _USED.search(_STUDY.sub(" ", rest)):
        return ""
    return "gap" if gap else "study" if study else ""


def _num_tokens(text: str) -> set[str]:
    return {re.sub(r"\s", "", n).lower() for n in _NUM.findall(text or "")}


def unsupported_claims(text: str, profile: dict, job: dict | None = None) -> list[str]:
    """Numbers or tools in `text` that are not backed by the profile. Empty list means safe."""
    text = text or ""
    facts = profile_text(profile, include_learning=False)
    job_head = f"{(job or {}).get('title', '')} {(job or {}).get('company', '')}"
    allowed_nums = _num_tokens(facts) | _num_tokens(job_head)
    bad = [n for n in sorted(_num_tokens(text)) if n not in allowed_nums]
    # Language levels: a letter must never claim more German or English than the profile states.
    from .text import LEVELS, claimed_english_level, profile_language_level, required_german_level
    for lang, claimed in (("German", required_german_level(text)), ("English", claimed_english_level(text))):
        mine = profile_language_level(profile, lang.lower())
        if claimed and (not mine or LEVELS.index(claimed) > LEVELS.index(mine)):
            bad.append(f"{lang} {claimed} (your profile: {mine or 'not stated'})")
    have = _mentioned(facts)
    studying = _mentioned(" ".join(learning_items(profile)))
    in_ad = _mentioned(job.get("title", "") + "\n" + job.get("description", "")) if job else set()
    for sentence in _SENTENCE.findall(text):
        unknown = _mentioned(sentence) - have
        if not unknown:
            continue
        kind = _honest_kind(sentence)
        allowed = studying | in_ad if kind == "gap" else studying if kind == "study" else set()
        bad += [t for t in unknown if t not in allowed]
    return list(dict.fromkeys(bad))


def sentence_checks(text: str, profile: dict, job: dict | None = None) -> list[dict]:
    """Each sentence with what the guard found in it: `bad` is not backed by the profile, `backed` are
    the tools it names that the profile has. For the live view; unsupported_claims() stays the judge."""
    have = _mentioned(profile_text(profile, include_learning=False))

    def as_written(tokens, s):  # "kafka" back to "Kafka", the way the sentence spells it
        return [m.group(0) if (m := re.search(re.escape(t), s, re.I)) else t for t in tokens]
    return [{"text": s.strip(), "bad": as_written(unsupported_claims(s, profile, job), s),
             "backed": as_written(sorted(_mentioned(s) & have), s)}
            for s in _SENTENCE.findall(text or "") if s.strip()]


# ---------------------------------------------------------------- planning

PLAN_SYSTEM = """You tailor a CV to a job ad WITHOUT inventing anything.
You may only: choose a headline from the given list, write a 2 to 3 sentence summary that uses ONLY facts from the candidate profile, and reorder or drop items.
Skills under "Currently learning" are NOT experience; never present them as used.
For German job ads, write the CV summary in German as impersonal CV prose (e.g.
"Softwareentwickler mit Erfahrung in ..."), not with "er/sie" and not in first person.
Use concrete profile evidence and relevant projects, not generic enthusiasm.
Do not use hyphens or dashes as punctuation in the summary. Never state language levels or fluency (no 'fluent German', no 'C1'). No numbers or tools that are not in the profile.
Return JSON with keys:
headline_index (int),
summary (string),
skill_groups (list of skill group names, most relevant first; keep all groups),
experience (list, same length as the profile's experience list, each a list of bullet indexes to keep in the new order, at least one),
projects (list of project indexes in the new order; drop clearly irrelevant ones, keep at least one)."""


def _indexed_profile(profile: dict) -> str:
    person = profile.get("person") or {}
    out = [f"HEADLINES: {list(enumerate(person.get('headlines') or []))}",
           f"SKILL GROUPS: {list((profile.get('skills') or {}).keys())}"]
    for i, e in enumerate(profile.get("experience") or []):
        out.append(f"EXPERIENCE {i}: {e.get('title', '')} at {e.get('company', '')}")
        out += [f"  bullet {j}: {b}" for j, b in enumerate(e.get("bullets") or [])]
    for i, p in enumerate(profile.get("projects") or []):
        out.append(f"PROJECT {i}: {p.get('name', '')}: " + " ".join(p.get("bullets") or []))
    return "\n".join(out)


def _relevance(text: str, wanted: set[str]) -> int:
    return sum(1 for t in wanted if RE_CACHE[t].search(text))


def _default_summary(profile: dict) -> str:
    return profile.get("summary") or (profile.get("person") or {}).get("summary") or ""


def coverage(job: dict, profile: dict) -> dict:
    """What the ad asks for versus what the profile shows. Always computed, never from the LLM."""
    wanted = _mentioned(job["title"] + "\n" + job["description"])
    have = _mentioned(profile_text(profile, include_learning=False))
    learning = _mentioned(" ".join(learning_items(profile)))
    return {"coverage": int(100 * len(wanted & have) / len(wanted)) if wanted else 0,
            "covered": sorted(wanted & have),
            "learning": sorted((wanted - have) & learning),
            "missing": sorted(wanted - have - learning)}


def keyword_plan(job: dict, profile: dict) -> dict:
    """No-LLM plan: sort everything by how many of the ad's tools it mentions."""
    wanted = _mentioned(job["title"] + "\n" + job["description"])
    heads = (profile.get("person") or {}).get("headlines") or [""]
    skills = profile.get("skills") or {}
    exp = profile.get("experience") or []
    projs = profile.get("projects") or []
    return {
        "headline_index": max(range(len(heads)), key=lambda i: _relevance(heads[i], wanted)),
        "summary": _default_summary(profile),
        "skill_groups": sorted(skills, key=lambda g: -_relevance(" ".join(skills[g]), wanted)),
        "experience": [sorted(range(len(e.get("bullets") or [])), key=lambda j: -_relevance(e["bullets"][j], wanted)) for e in exp],
        "projects": sorted(range(len(projs)), key=lambda i: -_relevance(" ".join(projs[i].get("bullets") or []), wanted)),
    }


def _valid_plan(plan: dict, profile: dict) -> dict:
    """Clamp indexes so a sloppy LLM answer can never reference facts that do not exist."""
    heads = (profile.get("person") or {}).get("headlines") or [""]
    exp = profile.get("experience") or []
    projs = profile.get("projects") or []
    groups = list(profile.get("skills") or {})
    hi = plan.get("headline_index", 0)
    plan["headline_index"] = hi if isinstance(hi, int) and 0 <= hi < len(heads) else 0
    raw_groups = plan.get("skill_groups") if isinstance(plan.get("skill_groups"), list) else []
    order = [g for g in raw_groups if isinstance(g, str) and g in groups]
    plan["skill_groups"] = list(dict.fromkeys(order)) + [g for g in groups if g not in order]
    exp_plan = plan.get("experience") if isinstance(plan.get("experience"), list) else []
    fixed = []
    for i, e in enumerate(exp):
        n = len(e.get("bullets") or [])
        idx = exp_plan[i] if i < len(exp_plan) and isinstance(exp_plan[i], list) else []
        idx = list(dict.fromkeys(j for j in idx if isinstance(j, int) and 0 <= j < n))
        fixed.append(idx or list(range(n)))
    plan["experience"] = fixed
    raw_p = plan.get("projects") if isinstance(plan.get("projects"), list) else []
    pidx = list(dict.fromkeys(i for i in raw_p if isinstance(i, int) and 0 <= i < len(projs)))
    plan["projects"] = pidx or list(range(len(projs)))
    plan["summary"] = plan["summary"] if isinstance(plan.get("summary"), str) else ""
    return plan


def make_plan(job: dict, profile: dict, llm=None) -> dict:
    plan = keyword_plan(job, profile)
    if llm and llm.enabled:
        user = f"CANDIDATE PROFILE\n{profile_text(profile)}\n\nINDEXED ITEMS\n{_indexed_profile(profile)}\n\nJOB AD\n{job['title']} at {job['company']}\n{job_ad(job['description'], llm.max_chars)}"
        try:
            got = llm.complete_json(PLAN_SYSTEM, user, max_tokens=1200)
            plan.update({k: got[k] for k in ("headline_index", "summary", "skill_groups", "experience", "projects") if k in got})
        except Exception as e:  # fall back to the keyword plan, never block the run
            plan["note"] = f"The AI plan failed ({friendly_error(e)}), so a keyword plan was used."
    plan = _valid_plan(plan, profile)
    # Only generated summary text is polished; stored profile fields remain verbatim.
    from .document_quality import polish_generated_german
    plan["summary"] = polish_generated_german(plan["summary"])
    bad = unsupported_claims(plan["summary"], profile, job)
    if bad:
        plan["summary"] = _default_summary(profile)
        plan["guard"] = f"Generated summary mentioned {bad}, not in your experience, so the default summary was used."
    plan.update(coverage(job, profile))
    return plan



class ProfileQualityError(ValueError):
    """An imported CV mixed job headings and job descriptions; manual correction is required."""


class DocumentQualityError(ValueError):
    """The generated document files did not pass local quality checks."""


def profile_quality_issues(profile: dict) -> list[str]:
    """Detect obvious import corruption without rewriting someone's career history.

    This is deliberately conservative: a long but legitimate bullet must survive,
    while a job title/company full of bullet glyphs or narrative is not a valid heading.
    """
    issues: list[str] = []
    for idx, role in enumerate(profile.get("experience") or [], 1):
        for field, label in (("title", "Titel"), ("company", "Arbeitgeber")):
            value = str(role.get(field) or "")
            if any(mark in value for mark in ("•", "●", "▪", "", "\n", "\r")):
                issues.append(f"Berufsstation {idx}: {label} enthält Aufzählungen oder Zeilenumbrüche")
            elif len(value) > 135:
                issues.append(f"Berufsstation {idx}: {label} ist ungewöhnlich lang ({len(value)} Zeichen)")
        # PDF text extraction can shift the entire job description into the employer field
        # without leaving bullet glyphs. Catch the common long "Company, city, Development ..."
        # pattern, but keep ordinary short employer/location combinations valid.
        company = str(role.get("company") or "")
        if (len(company) > 70 and company.count(",") >= 2
                and re.search(r"(?i),\s*(?:Entwicklung|Implementierung|Automatisierung|"
                              r"Werkzeugentwicklung|Daten(?:vorverarbeitung|transformation))\b", company)):
            issues.append(f"Berufsstation {idx}: Arbeitgeber enthält offenbar Tätigkeitsbeschreibungen")
        bullets = [str(b).strip() for b in (role.get("bullets") or []) if str(b).strip()]
        normalized = [re.sub(r"\s+", " ", b).casefold() for b in bullets]
        if len(normalized) != len(set(normalized)):
            issues.append(f"Berufsstation {idx}: doppelte Tätigkeitsbeschreibungen")
        for bullet in bullets:
            if any(glyph in bullet for glyph in ("•", "●", "▪", "")):
                issues.append(f"Berufsstation {idx}: Stichpunkt enthält PDF-Aufzählungszeichen")
                break
            if bullet.count("(") != bullet.count(")"):
                issues.append(f"Berufsstation {idx}: Stichpunkt enthält zerrissene Klammerausdrücke")
                break
            if re.match(r"(?i)^(?:mit dem Thema|und (?:Implementierung|Hindernisvermeidung)|"
                        r"zum ferngesteuerten|des Backends|Pipelines, CI/CD)\b", bullet):
                issues.append(f"Berufsstation {idx}: Stichpunkt ist vermutlich ein Satzfragment")
                break
    for idx, education in enumerate(profile.get("education") or [], 1):
        degree = str(education.get("degree") or "")
        school = str(education.get("school") or "")
        if (degree.count("(") != degree.count(")") or school.count("(") != school.count(")")
                or school.lower().lstrip().startswith("umorientierung")):
            issues.append(f"Ausbildung {idx}: Abschluss und Schule wurden beim Import offenbar falsch getrennt")
    return issues


# ---------------------------------------------------------------- documents

def _para(doc, text: str, size: float | None = None, bold: bool = False):
    p = doc.add_paragraph()
    p.paragraph_format.space_after = Pt(3)
    p.paragraph_format.keep_together = True
    if text:
        r = p.add_run(text)
        r.bold = bold
        if size:
            r.font.size = Pt(size)
    return p


# CV layouts. Layout only: content always comes from the plan, so the truth guard covers every style.
EN_HEADS = {"summary": "Professional Summary", "skills": "Skills", "experience": "Experience",
            "projects": "Projects", "education": "Education", "languages": "Languages"}
DE_HEADS = {"summary": "Profil", "skills": "Kenntnisse", "experience": "Berufserfahrung",
            "projects": "Projekte", "education": "Ausbildung", "languages": "Sprachen"}
CV_STYLES = {
    "modern": {"size": 10.5, "margin": 46, "heads": EN_HEADS, "dates_first": False, "modern": True},
    "classic": {"size": 10.5, "margin": 50, "heads": EN_HEADS, "dates_first": False},
    "compact": {"size": 9.5, "margin": 36, "heads": EN_HEADS, "dates_first": False},
    "lebenslauf": {"size": 10, "margin": 43, "heads": DE_HEADS, "dates_first": True},
}


ACCENT, GREY = RGBColor(0x1E, 0x3A, 0x8A), RGBColor(0x55, 0x5B, 0x66)


def _heading(doc, text, modern: bool = False):
    p = _para(doc, text.upper(), 10 if modern else 10.5, bold=True)
    p.runs[0].font.color.rgb = ACCENT
    p.paragraph_format.space_before = Pt(10 if modern else 8)
    p.paragraph_format.space_after = Pt(4 if modern else 2)
    if modern:  # letter spacing and a thin line under the heading; still plain text for ATS
        sp = OxmlElement("w:spacing")
        sp.set(qn("w:val"), "20")
        p.runs[0]._r.get_or_add_rPr().append(sp)
        bdr, b = OxmlElement("w:pBdr"), OxmlElement("w:bottom")
        for k, v in (("w:val", "single"), ("w:sz", "6"), ("w:space", "2"), ("w:color", "1E3A8A")):
            b.set(qn(k), v)
        bdr.append(b)
        p._p.get_or_add_pPr().append(bdr)
    p.paragraph_format.keep_with_next = True


def _entry(doc, left: str, right: str, sub: str = "") -> None:
    """Modern layout: bold title, right side flush right on a tab stop, grey second line."""
    sec = doc.sections[0]
    p = doc.add_paragraph()
    p.paragraph_format.space_before, p.paragraph_format.space_after = Pt(4), Pt(0)
    p.paragraph_format.tab_stops.add_tab_stop(sec.page_width - sec.left_margin - sec.right_margin, WD_TAB_ALIGNMENT.RIGHT)
    p.add_run(left).bold = True
    if right:
        r = p.add_run(f"\t{right}")
        r.font.size, r.font.color.rgb = Pt(9.5), GREY
    if sub:
        s = _para(doc, sub, 10)
        s.runs[0].italic, s.runs[0].font.color.rgb = True, GREY
        s.paragraph_format.space_after = Pt(2)


def _grey(p):
    for r in p.runs:
        r.font.color.rgb = GREY
    return p


def _base_doc(size: float = 10.5, margin: int = 50) -> Document:
    """DIN A4 on all platforms, with quiet, consistent paragraph typography."""
    doc = Document()
    st = doc.styles["Normal"]
    st.font.name = "Carlito"
    st.font.size = Pt(size)
    st.font.color.rgb = RGBColor(0x20, 0x29, 0x36)
    st.paragraph_format.line_spacing = 1.08
    st.paragraph_format.space_after = Pt(3)
    bullets = doc.styles["List Bullet"]
    bullets.font.name = "Carlito"
    bullets.font.size = Pt(size)
    bullets.paragraph_format.space_after = Pt(2)
    bullets.paragraph_format.left_indent = Pt(16)
    bullets.paragraph_format.first_line_indent = Pt(-7)
    for section in doc.sections:
        section.page_width = Mm(210)
        section.page_height = Mm(297)
        section.left_margin = section.right_margin = Pt(margin)
        section.top_margin = section.bottom_margin = Pt(max(margin - 7, 31))
    return doc


def _contact(person: dict, links: bool = True) -> str:
    parts = [person.get("location"), person.get("email"), person.get("phone")]
    if links:
        parts += person.get("links") or []
    return " | ".join(x for x in parts if x)


def build_cv(profile: dict, plan: dict, path: Path, style: str = "modern") -> None:
    if style == "lebenslauf":
        from .layout_modern import build_cv as modern_cv
        return modern_cv(profile, plan, path)
    st = CV_STYLES.get(style, CV_STYLES["modern"])
    h = st["heads"]
    person = profile.get("person") or {}
    m = st.get("modern", False)
    doc = _base_doc(st["size"], st["margin"])
    name = _para(doc, person.get("name", ""), 24 if m else 20, bold=True)
    if m and name.runs:
        name.runs[0].font.color.rgb = ACCENT
    heads = person.get("headlines") or []
    if heads:
        p = _para(doc, heads[plan["headline_index"]], 12 if m else 11.5)
        if m:
            _grey(p).paragraph_format.space_after = Pt(2)
    contact = _para(doc, _contact(person).replace(" | ", "  ·  ") if m else _contact(person), 9.5)
    if m:
        _grey(contact)

    if plan["summary"]:
        _heading(doc, h["summary"], m)
        _para(doc, plan["summary"])

    skills = profile.get("skills") or {}
    if skills:
        _heading(doc, h["skills"], m)
        for g in plan["skill_groups"]:
            p = doc.add_paragraph()
            p.add_run(f"{g}: ").bold = True
            p.add_run(", ".join(skills[g]))
            p.paragraph_format.space_after = Pt(0)

    exp = profile.get("experience") or []
    if exp:
        _heading(doc, h["experience"], m)
        for e, idx in zip(exp, plan["experience"]):
            if m:
                _entry(doc, e.get("title") or e.get("company", ""), e.get("dates", ""), e.get("company", "") if e.get("title") else "")
                for j in idx:
                    doc.add_paragraph(e["bullets"][j], style="List Bullet").paragraph_format.space_after = Pt(1)
                continue
            p = doc.add_paragraph()
            if st["dates_first"] and e.get("dates"):
                p.add_run(f"{e['dates']}    ").italic = True
            p.add_run(", ".join(x for x in (e.get("title"), e.get("company")) if x)).bold = True
            if e.get("dates") and not st["dates_first"]:
                p.add_run(f"    {e['dates']}").italic = True
            p.paragraph_format.space_before = Pt(5)
            p.paragraph_format.space_after = Pt(2)
            p.paragraph_format.keep_with_next = bool(idx)
            p.paragraph_format.keep_together = True
            for j in idx:
                bullet = doc.add_paragraph(e["bullets"][j], style="List Bullet")
                bullet.paragraph_format.keep_together = True

    projs = profile.get("projects") or []
    if projs:
        _heading(doc, h["projects"], m)
        for i in plan["projects"]:
            pr = projs[i]
            if m:
                _entry(doc, pr.get("name", ""), pr.get("link", ""))
                for b in pr.get("bullets") or []:
                    doc.add_paragraph(b, style="List Bullet").paragraph_format.space_after = Pt(1)
                continue
            p = doc.add_paragraph()
            p.add_run(pr.get("name", "")).bold = True
            if pr.get("link"):
                p.add_run(f"    {pr['link']}").italic = True
            p.paragraph_format.space_before = Pt(5)
            p.paragraph_format.space_after = Pt(2)
            p.paragraph_format.keep_with_next = bool(pr.get("bullets"))
            for b in pr.get("bullets") or []:
                bullet = doc.add_paragraph(b, style="List Bullet")
                bullet.paragraph_format.keep_together = True

    if profile.get("education"):
        _heading(doc, h["education"], m)
        for ed in profile["education"]:
            if m:
                _entry(doc, ed.get("degree", ""), ed.get("dates", ""), ed.get("school", ""))
                continue
            p = doc.add_paragraph()
            p.add_run(ed.get("degree", "")).bold = True
            rest = ", ".join(x for x in (ed.get("school"), ed.get("dates")) if x)
            if rest:
                p.add_run(f", {rest}")
            p.paragraph_format.space_after = Pt(0)
    if person.get("languages"):
        _heading(doc, h["languages"], m)
        _para(doc, ", ".join(person["languages"]))
    doc.save(path)


LETTER_SYSTEM = """Write the BODY of a concise, evidence-led job application letter in English.
Use 3 short paragraphs, 140 to 220 words. No greeting, subject line or signature.
Paragraph 1: a concrete reason this specific role fits the candidate, tied to work already done.
Paragraph 2: one or two RELEVANT work examples from the profile, describing actions, tools and
results actually documented. Use the provided SELECTED EVIDENCE if it fits the advertisement,
rather than listing a technology inventory. Paragraph 3: connect these examples to the job's priorities and
close with a confident invitation to discuss.
Use ONLY verified profile facts; do not invent years, achievements, languages or expertise.
Skills marked Currently learning are NOT experience. Do not volunteer missing skills or
declare that the candidate lacks tools merely because their names do not occur in the profile.
Never claim experience with something absent from the profile. Avoid clichés such as
'I hereby apply', 'I am very passionate', and empty adjectives.
Write naturally in the first person. No fabricated enthusiasm or personal knowledge of the firm.
Return JSON only: {"body": "..."}"""


LETTER_SYSTEM_DE = """Verfasse ausschließlich den HAUPTTEIL eines überzeugenden deutschen Bewerbungsanschreibens.
Drei kurze Absätze, etwa 140 bis 220 Wörter; keine Anrede, Betreffzeile oder Grußformel.
Absatz 1: konkreter Bezug zur ausgeschriebenen Tätigkeit und zu belegbarer Erfahrung.
Absatz 2: ein bis zwei passende, überprüfbare Beispiele aus der Berufspraxis bzw. Projekten,
bevorzugt aus AUSGEWÄHLTE BELEGE. Keine bloße Aufzählung von Technologie-Namen.
Absatz 3: Nutzen dieser konkreten Erfahrungen für die fachlichen Anforderungen aus der Anzeige
und ein sachlicher, selbstbewusster Abschluss. Keine erfundenen Kennzahlen, Ergebnisse,
Akzeptanzkriterien, Kundenbeziehungen oder nachträglich behauptete Erfolge.
Verwende nur nachweisbare Profilfakten. Keine erfundenen Erfolge, Zeitangaben, Tools oder Kenntnisse.
'Learning' ist keine Berufserfahrung. Liste keine vermeintlichen Defizite auf und behaupte
nicht, dass eine Technologie unbekannt sei, nur weil sie nicht im Profil erwähnt wird.
Keine Floskeln wie 'hiermit bewerbe ich mich', 'reizt mich sehr', 'ehrlich gesagt'.
Schreibe in der ersten Person, aktiv, präzise und natürlich. Keine Sprachlevel erwähnen.
Keine Gedankenstriche als Satzzeichen. Gib ausschließlich JSON zurück: {"body": "..."}"""


def _gap_sentence(plan: dict) -> str:
    """Learning list tools are 'currently learning'; other gaps are 'not used yet'. Never more."""
    learning, missing = plan.get("learning", [])[:2], plan.get("missing", [])[:2]
    parts = []
    if learning:
        parts.append(f"I am currently learning {', '.join(learning)}.")
    if missing and len(learning) < 2:
        parts.append(f"I have not worked with {', '.join(missing[:2 - len(learning)])} yet and would be glad to learn it on the job.")
    return " ".join(parts)


def _gap_sentence_de(plan: dict) -> str:
    learning, missing = plan.get("learning", [])[:2], plan.get("missing", [])[:2]
    parts = []
    if learning:
        parts.append(f"In {', '.join(learning)} arbeite ich mich gerade ein.")
    if missing and len(learning) < 2:
        parts.append(f"Mit {', '.join(missing[:2 - len(learning)])} habe ich noch nicht gearbeitet, lerne es aber gern im Job.")
    return " ".join(parts)


def template_letter_de(job: dict, plan: dict) -> str:
    covered = ", ".join(plan.get("covered", [])[:4])
    gaps = plan.get("learning", []) + plan.get("missing", [])
    p1 = f"hiermit bewerbe ich mich auf die Stelle {job['title']} bei {job['company']}."
    p2 = (f"In Ihrer Ausschreibung nennen Sie {covered}. Damit habe ich in meiner bisherigen Arbeit und in Projekten gearbeitet. " if covered
          else "Die Aufgaben passen gut zu dem, was ich bisher in meiner Arbeit und in Projekten gemacht habe. ")
    p3 = "Gern erläutere ich Ihnen im Gespräch, wie ich meine Erfahrungen in die ausgeschriebene Tätigkeit einbringen kann."
    return "\n\n".join([p1, p2.strip(), p3])


def template_letter(job: dict, plan: dict) -> str:
    covered = ", ".join(plan.get("covered", [])[:4])
    gaps = plan.get("learning", []) + plan.get("missing", [])
    para1 = f"I am applying for the {job['title']} role at {job['company']}. {plan['summary']}".strip()
    para2 = (f"Your ad mentions {covered}, which I have used in my work and projects. " if covered else
             "The role fits the work I have done in my previous positions and projects. ")
    para3 = "I would welcome the opportunity to discuss how my experience relates to this role."
    return "\n\n".join([para1, para2.strip(), para3])


def letter_language(job: dict, setting: str = "auto", llm=None, my_german: str = "A2") -> str:
    """'auto' writes German only for German ads AND when your German is B2 or better. A polished
    German letter from someone at A2 would suggest a level they do not have."""
    from .text import LEVELS, ad_language
    if setting in ("en", "de"):
        return setting
    fluent_enough = my_german.upper() in LEVELS and LEVELS.index(my_german.upper()) >= LEVELS.index("B2")
    german_ad = ad_language(job["title"] + "\n" + job["description"]) == "de"
    return "de" if german_ad and fluent_enough and llm and llm.enabled else "en"


def letter_body(job: dict, profile: dict, plan: dict, llm=None, lang: str = "en") -> tuple[str, str]:
    """Returns (body, note). Falls back to a plain template when the guard rejects the draft."""
    template = template_letter_de(job, plan) if lang == "de" else template_letter(job, plan)
    if not (llm and llm.enabled):
        return template, "Template letter (no LLM configured)."
    name = (profile.get("person") or {}).get("name", "")
    evidence = []
    for entry, indexes in zip(profile.get("experience") or [], plan.get("experience") or []):
        bullets = entry.get("bullets") or []
        for i in indexes[:2]:
            if type(i) is int and 0 <= i < len(bullets):
                evidence.append(f"{entry.get('title', '')}: {bullets[i]}")
        if len(evidence) >= 7:
            break
    user = (f"CANDIDATE PROFILE\n{profile_text(profile)}\n\nSELECTED EVIDENCE "
            f"(only quote when relevant to the job)\n" + "\n".join(evidence) +
            f"\n\nJOB\n{job['title']} at {job['company']}\n{job_ad(job['description'], llm.max_chars)}"
            f"\n\nCandidate name: {name}")
    from .document_quality import (
        polish_generated_german, letter_quality_issues, unsupported_action_claims,
    )
    bad: list[str] = []
    from . import progress
    best_valid = ""
    for attempt in range(2):
        try:
            body = str(llm.complete_json(LETTER_SYSTEM_DE if lang == "de" else LETTER_SYSTEM,
                                         user, max_tokens=900).get("body") or "")
        except Exception as e:
            if best_valid:
                return best_valid, f"The AI revision failed ({friendly_error(e)}). The safe first draft was kept."
            progress.emit("template")
            return template, f"The AI letter failed ({friendly_error(e)}), so the template was used."
        if lang == "de":
            body = polish_generated_german(body)
        bad = unsupported_claims(body, profile, job)
        # A known tool is not proof of a particular action: CI/CD and Docker
        # alone do not establish deployment, and data validation alone does
        # not establish writing acceptance criteria.
        bad += unsupported_action_claims(body, profile_text(profile, include_learning=False))
        bad = list(dict.fromkeys(bad))
        progress.emit("draft", n=attempt + 1, sentences=sentence_checks(body, profile, job), bad=bad)
        style_issues = letter_quality_issues(body, lang=lang)
        if body and not bad:
            best_valid = body
            if not style_issues:
                return body, ""
        if attempt == 0:
            user += ("\n\nRevise the draft. Use only facts from the candidate profile. "
                     f"Unsupported claims: {bad}. Format/style problems: {style_issues}. "
                     "Use three concise paragraphs, concrete selected evidence and no generic filler.")
    if best_valid:
        return best_valid, "Safe AI letter retained, but some stylistic checks still need a human review."
    progress.emit("template")
    return template, f"LLM drafts mentioned things not in your experience ({bad}), so a template letter was used."


def build_letter(job: dict, profile: dict, body: str, path: Path, lang: str = "en") -> None:
    """Render matching editorial letterhead for all generated letters."""
    from .layout_modern import build_letter as modern_letter
    modern_letter(job, profile, body, path, lang)


MAC_SOFFICE = "/Applications/LibreOffice.app/Contents/MacOS/soffice"
WIN_SOFFICE = r"C:\Program Files\LibreOffice\program\soffice.exe"


def find_soffice() -> str | None:
    """LibreOffice is often not on PATH on macOS and Windows, so check the default install places."""
    found = shutil.which("soffice") or shutil.which("libreoffice")
    if found:
        return found
    for p in (MAC_SOFFICE, WIN_SOFFICE):
        if Path(p).exists():
            return p
    return None


def to_pdf(paths: list[Path]) -> list[Path]:
    """PDF copies next to the .docx files. The quality gate checks for missing exports.
    Each call uses its own LibreOffice profile, because a LibreOffice
    window that is already open otherwise swallows the request and no PDF appears."""
    import tempfile
    exe = find_soffice()
    if not exe:
        return []
    outdir = paths[0].parent
    with tempfile.TemporaryDirectory(prefix="stellenpilot-lo-", ignore_cleanup_errors=True) as profile:
        try:
            subprocess.run([exe, f"-env:UserInstallation={Path(profile).as_uri()}", "--headless", "--convert-to", "pdf",
                            "--outdir", str(outdir), *map(str, paths)],
                           check=False, capture_output=True, timeout=180)
        except (subprocess.TimeoutExpired, OSError):
            pass
    return [p.with_suffix(".pdf") for p in paths if p.with_suffix(".pdf").exists()]


_UMLAUT = str.maketrans({"ä": "ae", "ö": "oe", "ü": "ue", "Ä": "Ae", "Ö": "Oe", "Ü": "Ue", "ß": "ss"})


def slug(s: str, n: int = 40) -> str:
    return re.sub(r"[^A-Za-z0-9]+", "_", (s or "").translate(_UMLAUT)).strip("_")[:n].strip("_") or "job"


def short(s: str, words: int) -> str:
    """First few words, without (m/w/d) style tags: 'Data Engineer (m/w/d)' -> 'Data_Engineer'."""
    s = re.sub(r"\((m|w|d|f|x|div|all genders?)[/|, *]*[^)]*\)", " ", s or "", flags=re.I)
    return "_".join(slug(s, 200).split("_")[:words]) or "job"


def tailor_job(job: dict, profile: dict, out_root: Path, llm=None, make_pdf: bool = True,
               letter_setting: str = "auto", my_german: str = "A2", cv_style: str = "modern",
               cv_focus: str = "balanced", cv_education: str = "compact") -> dict:
    issues = profile_quality_issues(profile)
    if issues:
        raise ProfileQualityError("Bitte profile.toml prüfen: " + "; ".join(issues[:6]))
    person = profile.get("person") or {}
    # Company plus title, so two roles at one company never overwrite each other.
    folder = out_root / date.today().isoformat() / f"{short(job['company'], 3)}__{short(job['title'], 5)}"
    # Keep previous applications intact even when a re-render fails or two jobs share a title.
    base = folder
    suffix = 1
    while True:
        try:
            folder.mkdir(parents=True, exist_ok=False)
            break
        except FileExistsError:
            suffix += 1
            folder = base.with_name(f"{base.name}__{suffix}")
    edit = folder / "edit"
    edit.mkdir()
    from . import progress
    steps = 5 if make_pdf else 4
    progress.stage("Choosing the experience, projects and skills that fit this job", expect=700, step=1, steps=steps)
    plan = make_plan(job, profile, llm)
    original_plan = plan
    selection_notes = []
    if cv_style == "lebenslauf":
        from .cv_policy import curate
        plan, selection_notes = curate(profile, original_plan, cv_focus, cv_education)
    who = slug(person.get("name", "CV"))
    cv = edit / f"{who}_CV.docx"
    lang = letter_language(job, letter_setting, llm, my_german)
    progress.stage("Writing the cover letter", expect=1500, step=2, steps=steps)
    body, note = letter_body(job, profile, plan, llm, lang)
    progress.stage("Making the Word files", step=3, steps=steps)
    build_cv(profile, plan, cv, cv_style)
    from .text import LEVELS, normalize_level
    level_note = ""
    if lang == "de" and LEVELS.index(normalize_level(my_german) or "A2") < LEVELS.index("B2"):
        level_note = (f"This letter is in German, but your German is {normalize_level(my_german) or 'A2'}. A polished German "
                      "letter suggests a higher level than you have; consider letter_language = \"en\" or say your level in the letter.")
    letter = edit / f"{who}_{'Anschreiben' if lang == 'de' else 'Cover_Letter'}.docx"
    build_letter(job, profile, body, letter, lang)
    if make_pdf:
        progress.stage("Making the PDF files", step=4, steps=steps)
    pdfs = to_pdf([cv, letter]) if make_pdf else []
    progress.stage("Checking the documents", step=steps, steps=steps)
    from .document_quality import inspect_documents
    def expected():
        return [entry["bullets"][idx]
                for entry, selected in zip(profile.get("experience") or [], plan.get("experience") or [])
                for idx in selected]
    audit = inspect_documents(cv, letter, pdfs, expected(), require_pdf=make_pdf)

    # If actual A4 PDF pagination exceeds two pages, retry once with fewer
    # lower-ranked verbatim bullets. Never scale the type below legibility.
    if (cv_style == "lebenslauf" and cv_focus == "balanced" and make_pdf
            and audit["stats"].get("cv_pages", 0) > 2):
        from .cv_policy import curate
        plan, selection_notes = curate(profile, original_plan, "concise", cv_education)
        build_cv(profile, plan, cv, cv_style)
        cv_pdf = cv.with_suffix(".pdf")
        cv_pdf.unlink(missing_ok=True)
        new_pdfs = to_pdf([cv])
        pdfs = [p for p in pdfs if p != cv_pdf] + new_pdfs
        audit = inspect_documents(cv, letter, pdfs, expected(), require_pdf=make_pdf)
        selection_notes.insert(0, "CV automatisch auf knappe Auswahl umgestellt, da "
                                    "der PDF-Export sonst mehr als zwei Seiten benötigte.")

    # A CV that already fits in two pages should not unnecessarily omit
    # relevant, verified experience. Try adding the remaining source bullets
    # back, up to the A4 two-page limit. Candidate renders live in a temporary
    # directory and only a verified better result replaces the current CV.
    # The letter is untouched; the source profile and job DB are untouched.
    if (cv_style == "lebenslauf" and cv_focus == "balanced" and make_pdf
            and 1 <= audit["stats"].get("cv_pages", 0) <= 2):
        from .cv_policy import (
            expand_ranked_bullets, omitted_bullet_count, selection_notes as describe_selection,
        )
        import tempfile
        from pypdf import PdfReader
        extra_max = omitted_bullet_count(profile, plan, original_plan)
        if extra_max:
            best_extra = 0
            best_plan = plan
            with tempfile.TemporaryDirectory(prefix="stellenpilot-cv-balance-") as temp_dir:
                temp_path = Path(temp_dir)
                candidate_dir = temp_path / "candidate"
                candidate_dir.mkdir()
                candidate_docx = candidate_dir / cv.name
                candidate_pdf = candidate_docx.with_suffix(".pdf")
                best_docx = temp_path / "best.docx"
                best_pdf = temp_path / "best.pdf"

                def try_extra(amount: int) -> bool:
                    nonlocal best_extra, best_plan
                    candidate = expand_ranked_bullets(profile, plan, original_plan, amount)
                    build_cv(profile, candidate, candidate_docx, cv_style)
                    candidate_pdf.unlink(missing_ok=True)
                    if not to_pdf([candidate_docx]):
                        return False
                    try:
                        page_count = len(PdfReader(str(candidate_pdf)).pages)
                    except Exception:
                        return False
                    if page_count < 1 or page_count > 2:
                        return False
                    expected_candidate = [
                        entry["bullets"][idx]
                        for entry, selected in zip(profile.get("experience") or [],
                                                   candidate.get("experience") or [])
                        for idx in selected
                    ]
                    check = inspect_documents(candidate_docx, letter,
                                              [candidate_pdf, letter.with_suffix(".pdf")],
                                              expected_candidate, require_pdf=True)
                    if not check["ok"]:
                        return False
                    best_extra, best_plan = amount, candidate
                    shutil.copy2(candidate_docx, best_docx)
                    shutil.copy2(candidate_pdf, best_pdf)
                    return True

                if not try_extra(extra_max):
                    low, high = 1, extra_max - 1
                    while low <= high:
                        middle = (low + high) // 2
                        if try_extra(middle):
                            low = middle + 1
                        else:
                            high = middle - 1
                if best_extra:
                    shutil.copy2(best_docx, cv)
                    shutil.copy2(best_pdf, cv.with_suffix(".pdf"))
                    plan = best_plan
                    selection_notes = describe_selection(profile, plan, cv_focus)
                    noun = "belegte Tätigkeit" if best_extra == 1 else "belegte Tätigkeiten"
                    selection_notes.insert(0, f"Automatische CV-Seitenbalance: {best_extra} zusätzliche "
                        f"{noun} aufgenommen, ohne zwei A4-Seiten zu überschreiten.")
                    audit = inspect_documents(cv, letter, pdfs, expected(), require_pdf=make_pdf)

    report = edit / "report.md"
    report.write_text("\n".join([
        f"# {job['title']} at {job['company']}",
        f"Match: {job.get('match')}  |  Tools the ad names that your experience shows: {plan['coverage']}%",
        f"Link: {job.get('url', '')}", "",
        "## Covered by your experience", *[f"* {c}" for c in plan["covered"]], "",
        "## You are learning these", *[f"* {c}" for c in plan["learning"]], "",
        "## Missing (say so honestly if asked)", *[f"* {m}" for m in plan["missing"]], "",
        "## CV-Auswahl", *([f"* {n}" for n in selection_notes] or ["* Alle relevanten Einträge beibehalten."]), "",
        "## Dokumentenprüfung",
        f"* Status: {'PASS' if audit['ok'] else 'FEHLER'}",
        f"* CV-Seiten: {audit['stats'].get('cv_pages', 'nicht geprüft')}; "
        f"Anschreiben-Seiten: {audit['stats'].get('letter_pages', 'nicht geprüft')}",
        *([f"* {i['severity'].upper()} [{i['code']}]: {i['detail']}" for i in audit["issues"]]
          or ["* Keine automatisiert erkennbaren Probleme."]), "",
        "## Notes", "* Read both documents before sending. The truth guard checks tools and numbers, not every claim.",
        *[f"* {n}" for n in (level_note, plan.get("note"), plan.get("guard"), note) if n],
    ]) + "\n", encoding="utf-8")
    progress.emit("quality", ok=audit["ok"], issues=len(audit["issues"]))
    if not audit["ok"]:
        raise DocumentQualityError("Automatische Dokumentenprüfung fehlgeschlagen. "
                                   f"Details: {report}")
    pdfs = [p.replace(folder / p.name) for p in pdfs]
    if not pdfs:  # Without PDF export, keep the sendable Word files on top.
        cv, letter = cv.replace(folder / cv.name), letter.replace(folder / letter.name)
    return {"folder": str(folder), "files": [str(p) for p in (cv, letter, report, *pdfs)],
            "coverage": plan["coverage"], "quality": audit, "cv_style": cv_style if cv_style in CV_STYLES else "modern"}
