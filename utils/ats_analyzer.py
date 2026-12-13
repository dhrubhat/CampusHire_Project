import json
import re
import zipfile
import zlib
import xml.etree.ElementTree as ET
from typing import Any


STANDARD_SECTIONS = {
    "summary": ["summary", "objective", "profile", "about"],
    "education": ["education", "academic", "b.tech", "b.e.", "b.des", "b.com", "pgdm", "cgpa"],
    "skills": ["skills", "technical skills", "technologies", "tools"],
    "experience": ["experience", "internship", "intern", "employment", "work history"],
    "projects": ["projects", "project", "academic projects"],
}

ACTION_VERBS = {
    "led", "built", "designed", "developed", "analyzed", "improved", "automated",
    "created", "implemented", "launched", "reduced", "increased", "audited",
    "maintained", "resolved", "prepared", "trained", "deployed", "tested",
}


def extract_text_from_resume(file_path: str) -> str:
    """Extract readable text from a PDF or DOCX resume using standard library modules."""
    lower = file_path.lower()
    if lower.endswith(".docx"):
        return _extract_docx_text(file_path)
    if lower.endswith(".pdf"):
        return _extract_pdf_text(file_path)
    return ""


def _extract_docx_text(file_path: str) -> str:
    try:
        with zipfile.ZipFile(file_path, "r") as zf:
            if "word/document.xml" not in zf.namelist():
                return ""
            xml_bytes = zf.read("word/document.xml")
        root = ET.fromstring(xml_bytes)
        texts = [elem.text for elem in root.iter() if elem.text]
        return " ".join(texts)
    except Exception:
        return ""


def _extract_pdf_text(file_path: str) -> str:
    try:
        with open(file_path, "rb") as f:
            raw = f.read()
    except OSError:
        return ""

    chunks: list[str] = []

    # Attempt to decompress FlateDecode streams
    for match in re.finditer(rb"stream\r?\n(.*?)\r?\nendstream", raw, re.DOTALL):
        stream_data = match.group(1)
        try:
            decompressed = zlib.decompress(stream_data)
            chunks.append(_extract_pdf_operators(decompressed))
        except Exception:
            chunks.append(_extract_pdf_operators(stream_data))

    # Also capture literal parenthesized strings or comment metadata in simple PDFs
    chunks.append(_extract_pdf_operators(raw))

    # Fallback: readable ASCII runs
    ascii_runs = re.findall(rb"[A-Za-z0-9@.,:+/\-()%\s]{6,}", raw)
    for run in ascii_runs:
        decoded = run.decode("latin-1", errors="ignore").strip()
        if decoded and not decoded.startswith(("obj", "endobj", "xref", "trailer", "startxref", "%PDF")):
            chunks.append(decoded)

    combined = " ".join(c for c in chunks if c)
    return re.sub(r"\s+", " ", combined).strip()


def _extract_pdf_operators(data: bytes) -> str:
    text_parts: list[str] = []
    # Match (text) Tj or [(text)] TJ
    for m in re.finditer(rb"\(([^()\\]*(?:\\.[^()\\]*)*)\)", data):
        val = m.group(1).replace(rb"\(", b"(").replace(rb"\)", b")").replace(rb"\\", b"\\")
        decoded = val.decode("latin-1", errors="ignore")
        if decoded.strip():
            text_parts.append(decoded)
    return " ".join(text_parts)


def analyze_resume_ats(
    file_path: str,
    declared_skills: str = "",
    target_keywords: list[str] | None = None,
) -> dict[str, Any]:
    """
    Analyze a resume file for ATS friendliness and return a structured report.
    """
    text = extract_text_from_resume(file_path)
    lower_text = text.lower()
    words = re.findall(r"\b\w+\b", text)
    word_count = len(words)

    score = 0
    passed_checks: list[str] = []
    warnings: list[str] = []
    detected_sections: list[str] = []
    matched_keywords: list[str] = []

    # 1. Text extractability & length (20 pts)
    if word_count >= 80:
        score += 20
        passed_checks.append(f"Machine-readable text extracted ({word_count} words)")
    elif word_count >= 20:
        score += 12
        passed_checks.append(f"Basic text extracted ({word_count} words)")
        warnings.append("Resume content is brief; add more project and experience details.")
    else:
        warnings.append("Very little machine-readable text found (avoid scanned image-only PDFs).")

    # 2. Contact info (15 pts)
    has_email = bool(re.search(r"[a-zA-Z0-9._%+-]+@[a-zA-Z0-9.-]+\.[a-zA-Z]{2,}", text))
    has_phone = bool(re.search(r"(\+?\d[\d\s\-]{8,14}\d)", text))
    if has_email:
        score += 8
        passed_checks.append("Email address detected")
    else:
        warnings.append("Include a clearly formatted email address in the header.")
    if has_phone:
        score += 7
        passed_checks.append("Phone number detected")
    else:
        warnings.append("Include a valid contact phone number.")

    # 3. Standard ATS Sections (30 pts)
    section_points = {
        "summary": 6,
        "education": 8,
        "skills": 8,
        "experience": 4,
        "projects": 4,
    }
    for sec_key, aliases in STANDARD_SECTIONS.items():
        if any(alias in lower_text for alias in aliases):
            score += section_points[sec_key]
            detected_sections.append(sec_key.title())
        else:
            warnings.append(f"Missing clear '{sec_key.title()}' section heading.")

    if detected_sections:
        passed_checks.append(f"Standard ATS sections found: {', '.join(detected_sections)}")

    # 4. Quantified metrics & action verbs (15 pts)
    has_metrics = bool(re.search(r"\b\d+(\.\d+)?(%| percent|x|\+|k|m| users| students| hours| records| requests)?\b", lower_text))
    found_verbs = [v for v in ACTION_VERBS if re.search(rf"\b{re.escape(v)}\b", lower_text)]
    if has_metrics:
        score += 8
        passed_checks.append("Quantified impact metrics detected")
    else:
        warnings.append("Add measurable metrics (e.g., %, user counts, latency reductions).")

    if len(found_verbs) >= 2:
        score += 7
        passed_checks.append(f"Strong action verbs used ({', '.join(sorted(found_verbs)[:4])})")
    else:
        warnings.append("Start bullet points with strong action verbs (e.g., Built, Led, Analyzed).")

    # 5. Skill & Target Role Keywords (20 pts)
    candidate_terms: list[str] = []
    if declared_skills:
        candidate_terms.extend([s.strip() for s in declared_skills.split(",") if s.strip()])
    if target_keywords:
        candidate_terms.extend([k.strip() for k in target_keywords if k.strip()])

    seen = set()
    unique_terms = []
    for t in candidate_terms:
        tl = t.lower()
        if tl not in seen:
            seen.add(tl)
            unique_terms.append(t)

    if unique_terms:
        for term in unique_terms:
            if term.lower() in lower_text:
                matched_keywords.append(term)
        ratio = len(matched_keywords) / max(len(unique_terms), 1)
        kw_score = min(20, int(round(ratio * 20)))
        if kw_score >= 10:
            passed_checks.append(f"Matched {len(matched_keywords)}/{len(unique_terms)} profile/role keywords")
        else:
            warnings.append("Align resume keywords more closely with your listed skills and target role.")
        score += kw_score
    else:
        score += 12

    score = max(0, min(100, score))
    if score >= 70:
        status = "ATS Friendly"
    elif score >= 45:
        status = "Needs Improvement"
    else:
        status = "ATS Rejected"

    summary = (
        f"Score {score}/100 ({status}). "
        f"Detected {len(detected_sections)}/5 standard sections, "
        f"{len(matched_keywords)} keyword matches."
    )

    return {
        "score": score,
        "status": status,
        "passed_checks": passed_checks,
        "warnings": warnings,
        "matched_keywords": matched_keywords,
        "detected_sections": detected_sections,
        "word_count": word_count,
        "summary": summary,
    }


def serialize_ats_report(report: dict[str, Any]) -> str:
    return json.dumps(report)


def deserialize_ats_report(raw: str | None) -> dict[str, Any] | None:
    if not raw:
        return None
    try:
        return json.loads(raw)
    except Exception:
        return None


JOB_SKILL_LEXICON = [
    "python", "java", "c++", "c", "javascript", "typescript", "sql", "mysql",
    "postgresql", "mongodb", "flask", "django", "spring", "react", "angular",
    "node.js", "docker", "kubernetes", "aws", "azure", "git", "linux", "rest",
    "api", "microservices", "data structures", "algorithms", "machine learning",
    "pandas", "numpy", "testing", "selenium", "ci/cd", "cloud", "figma",
    "cybersecurity", "analytics", "excel", "tableau", "power bi",
]


def match_resume_to_job(
    resume_text: str,
    opportunity: Any,
    declared_skills: str = "",
) -> dict[str, Any]:
    """
    Compute deterministic keyword/skill match between a student's resume + declared skills
    and an Opportunity's title + description.
    Returns {score, matched_keywords, missing_keywords, top_three_improvements}.
    """
    job_blob = f"{getattr(opportunity, 'title', '')} {getattr(opportunity, 'description', '')}".lower()
    resume_blob = f"{resume_text or ''} {declared_skills or ''}".lower()

    required_skills = [kw for kw in JOB_SKILL_LEXICON if re.search(rf"\b{re.escape(kw)}\b", job_blob)]
    if not required_skills:
        # Fallback: extract meaningful 4+ char words from title/description
        tokens = re.findall(r"\b[a-z]{4,}\b", job_blob)
        stop = {"with", "that", "this", "from", "have", "will", "your", "team", "work", "role", "drive", "campus", "intern", "internship", "placement"}
        seen = set()
        for tok in tokens:
            if tok not in stop and tok not in seen:
                seen.add(tok)
                required_skills.append(tok)
            if len(required_skills) >= 6:
                break

    matched = [kw for kw in required_skills if re.search(rf"\b{re.escape(kw)}\b", resume_blob)]
    missing = [kw for kw in required_skills if kw not in matched]

    if required_skills:
        score = int(round((len(matched) / len(required_skills)) * 100))
    else:
        score = 50 if resume_blob.strip() else 0

    improvements: list[str] = []
    for kw in missing[:2]:
        improvements.append(f"Add project or coursework evidence for '{kw}'.")
    if not (resume_text or "").strip():
        improvements.append("Upload a machine-readable PDF/DOCX resume to boost match accuracy.")
    elif len(improvements) < 3:
        improvements.append("Quantify impact with metrics (latency, accuracy, users) in your bullet points.")
    while len(improvements) < 3 and len(missing) > len(improvements):
        kw = missing[len(improvements)]
        improvements.append(f"Highlight '{kw}' in your Skills section.")

    return {
        "score": max(0, min(100, score)),
        "matched_keywords": matched,
        "missing_keywords": missing,
        "top_three_improvements": improvements[:3],
    }
