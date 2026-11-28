"""Bước tách ứng viên từ vựng từ văn bản OCR (tách riêng hoàn toàn khỏi OCR và Từ điển — Mục 2.3).

Nguyên tắc:
- Không hard-code bất kỳ danh sách từ mẫu nào.
- Với ảnh trắc nghiệm: lấy từ khóa mục tiêu trong câu hỏi VÀ từ ở MỌI đáp án; bỏ số câu (VD: 28/60),
  câu dẫn ("Choose the word...", "What does ... mean?"), tên app và phần giao diện thừa.
- Giữ cụm từ khi ảnh biểu diễn rõ một cụm (VD: trong danh sách cụm động từ hoặc đáp án ngắn là cụm từ).
- Chuẩn hóa khoảng trắng và chữ hoa/thường để chống trùng, giữ cách viết hiển thị tự nhiên.
"""

from __future__ import annotations

import re

# Các dòng giao diện điện thoại / trình trắc nghiệm không liên quan
UI_NOISE_LINE_RE = re.compile(
    r"^(?:"
    r"\d{1,3}\s*/\s*\d{1,3}"                        # 28/60, 12 / 50
    r"|(?:question|câu|cau|item|part|task)\s*#?\s*\d+(?:\s*(?:/|of)\s*\d+)?"
    r"|\d{1,2}:\d{2}(?:\s*(?:am|pm))?"              # 09:41
    r"|\d{1,3}%"                                    # 85%
    r"|(?:back|next|previous|prev|submit|continue|skip|finish|check|hint|score|points?|time\s*left|menu|close|done)"
    r"|(?:quay lại|tiếp tục|nộp bài|kiểm tra|bỏ qua|điểm)"
    r")$",
    re.IGNORECASE,
)

# Nhãn đầu dòng đáp án trắc nghiệm: A. / B) / (C) / [D] / 1. / 2) / • / -
OPTION_PREFIX_RE = re.compile(
    r"^\s*(?:[\(\[]?[A-Ha-h][\)\]\.\:]|\d{1,2}[\)\.]|[•▪▸\-–—])\s+(.+?)\s*$"
)

# Mẫu câu dẫn trắc nghiệm điển hình
STEM_KEYWORDS_RE = re.compile(
    r"\b(?:choose|select|pick|find|identify|which\s+of\s+the\s+following|what\s+(?:is|does)|"
    r"closest\s+in\s+meaning|opposite\s+in\s+meaning|synonym|antonym|mean(?:s|ing)?|"
    r"best\s+(?:completes|replaces|describes)|word|phrase|term|underlined|highlighted)\b",
    re.IGNORECASE,
)

DOUBLE_QUOTED_TERM_RE = re.compile(
    r"""(?:["“”«»`])([A-Za-z][A-Za-z'’\-\s]{0,42}?[A-Za-z])(?:["“”«»`])"""
)
SINGLE_QUOTED_TERM_RE = re.compile(
    r"""(?:(?<!\w)['‘])([A-Za-z][A-Za-z'’\-\s]{0,42}?[A-Za-z])(?:['’](?!\w))"""
)

AFTER_WORD_MARKER_RE = re.compile(
    r"\b(?:word|phrase|term|synonym\s+(?:of|for)|antonym\s+(?:of|for)|meaning\s+of)\s+"
    r"([A-Za-z][A-Za-z'\-]{1,28})\b",
    re.IGNORECASE,
)

# Từ chức năng cơ bản dùng để lọc khi tách văn bản tự do không cấu trúc
FUNCTION_STOPWORDS = {
    "a", "an", "the", "is", "am", "are", "was", "were", "be", "been", "being",
    "to", "of", "in", "on", "at", "by", "for", "with", "from", "into", "onto",
    "as", "or", "and", "but", "nor", "so", "yet", "if", "than", "then", "that",
    "this", "these", "those", "it", "its", "he", "she", "they", "we", "you", "i",
    "me", "him", "her", "them", "us", "my", "your", "his", "their", "our",
    "do", "does", "did", "done", "have", "has", "had", "having", "will", "would",
    "can", "could", "shall", "should", "may", "might", "must", "not", "no",
    "what", "which", "who", "whom", "whose", "where", "when", "why", "how",
    "only", "just", "even", "also", "very", "too", "both", "all", "any", "some", "each", "every", "here", "there",
    "choose", "select", "following", "correct", "answer", "option", "options",
    "question", "questions", "word", "words", "meaning", "closest", "opposite",
    "best", "sentence", "blank",
}

DANGLING_END_WORDS = {
    "a", "an", "the", "and", "or", "but", "nor", "of", "to", "in", "on", "at",
    "by", "for", "with", "from", "into", "onto", "as", "than", "that", "only", "just",
}

LEADING_FILLER_WORDS = {"only", "just", "even", "also", "both", "all", "the", "a", "an", "and", "or", "but", "nor"}

FIXED_BINOMIALS = {
    "pros and cons", "trial and error", "back and forth", "up and down", "day and night",
    "more or less", "sooner or later", "give and take", "black and white", "safe and sound",
    "peace and quiet", "law and order", "step by step", "side by side", "face to face",
}

TOKEN_CLEAN_RE = re.compile(r"^[^A-Za-z]+|[^A-Za-z'\-]+$")
VALID_WORD_OR_PHRASE_RE = re.compile(r"^[A-Za-z][A-Za-z'\-]*(?:\s+[A-Za-z][A-Za-z'\-]*){0,5}$")


def _merge_wrapped_lines(lines: list[str]) -> list[str]:
    merged: list[str] = []
    i = 0
    while i < len(lines):
        cur = lines[i]
        while i + 1 < len(lines):
            nxt = lines[i + 1]
            if OPTION_PREFIX_RE.match(nxt) or STEM_KEYWORDS_RE.search(nxt) or UI_NOISE_LINE_RE.match(nxt):
                break
            cur_words = cur.strip().split()
            nxt_words = nxt.strip().split()
            last_w = re.sub(r"[^a-z']", "", (cur_words[-1] if cur_words else "").lower())
            ends_dangling = last_w in DANGLING_END_WORDS
            looks_wrapped_title = (
                len(cur_words) <= 4
                and len(nxt_words) <= 2
                and not cur.endswith((".", "?", "!", ":", ";"))
                and bool(cur_words and re.match(r"^[A-Z][a-z]+$", cur_words[-1]))
                and bool(nxt_words and re.match(r"^[A-Z][a-z]+$", nxt_words[0]))
            )
            if (ends_dangling or looks_wrapped_title) and (len(cur_words) + len(nxt_words) <= 6):
                cur = f"{cur.strip()} {nxt.strip()}"
                i += 1
            else:
                break
        merged.append(cur)
        i += 1
    return merged


def _clean_candidate_token(raw: str, strip_leading_fillers: bool = False) -> str:
    # Bỏ số thứ tự dính đầu, ký tự viền, dấu câu bao quanh
    cleaned = re.sub(r"^\s*\d{1,3}\s*/\s*\d{1,3}\s*", "", raw or "").replace("’", "'")
    cleaned = " ".join(cleaned.strip().split())
    cleaned = TOKEN_CLEAN_RE.sub("", cleaned).strip()
    if not cleaned or not VALID_WORD_OR_PHRASE_RE.match(cleaned):
        return ""
    words = cleaned.split()
    if strip_leading_fillers and len(words) >= 2:
        while len(words) >= 2 and words[0].lower() in LEADING_FILLER_WORDS:
            words.pop(0)
    while len(words) >= 2 and words[-1].lower() in DANGLING_END_WORDS:
        words.pop()
    if not words:
        return ""
    # Chuẩn hóa chữ đầu câu phổ biến của đáp án (VD: "Light" -> "light"), giữ nguyên từ viết tắt (IELTS)
    if len(words) == 1:
        w = words[0]
        if len(w) <= 1:
            return ""
        if w.isupper() and len(w) >= 2:
            return w
        return w.lower()
    # Cụm từ ngắn (2–5 từ): hạ chữ cái đầu nếu chỉ viết hoa đầu dòng
    norm_words = [
        w if (w.isupper() and len(w) >= 2) or w == "I" else w.lower()
        for w in words
    ]
    return " ".join(norm_words)


def _split_option_segment(option_body: str) -> list[str]:
    """Tách các mục từ hoặc cụm từ trong một đáp án trắc nghiệm."""
    # Bỏ chú thích phiên âm hoặc số ở ngoặc nếu có
    body = re.sub(r"\s*\([^)]*\d+[^)]*\)", "", option_body).strip()
    # Nếu đáp án phân tách bằng dấu phẩy, chấm phẩy hoặc gạch chéo -> tách từng phần
    if re.search(r"[,;/•|]", body):
        raw_parts = re.split(r"\s*[,;/•|]\s*", body)
    else:
        raw_parts = [body]

    parts: list[str] = []
    for rp in raw_parts:
        low = re.sub(r"^only\s+", "", rp.strip().lower())
        if re.search(r"\s+(?:and|or)\s+", rp, flags=re.I) and low not in FIXED_BINOMIALS:
            parts.extend(re.split(r"\s+(?:and|or)\s+", rp, flags=re.I))
        else:
            parts.append(rp)

    out: list[str] = []
    for p in parts:
        p_clean = _clean_candidate_token(p, strip_leading_fillers=True)
        if not p_clean:
            continue
        word_count = len(p_clean.split())
        if word_count <= 4:
            if p_clean.lower() not in FUNCTION_STOPWORDS:
                out.append(p_clean)
        else:
            # Nếu đáp án là cả một mệnh đề dài, tách các từ vựng nội dung bên trong
            for w in re.findall(r"[A-Za-z][A-Za-z'\-]+", p):
                wl = w.lower()
                if len(wl) >= 2 and wl not in FUNCTION_STOPWORDS:
                    out.append(wl)
    return out


def _extract_stem_targets(stem_lines: list[str]) -> list[str]:
    """Lấy từ khóa mục tiêu từ câu hỏi trắc nghiệm mà bỏ câu dẫn và số thứ tự."""
    targets: list[str] = []
    for line in stem_lines:
        # Bỏ phần số câu ở đầu dòng như "28/60." hoặc "Câu 28:"
        stripped = re.sub(r"^\s*(?:question\s*)?\d{1,3}\s*(?:/\s*\d{1,3})?[\.\:\-\)]?\s*", "", line, flags=re.I).strip()
        if not stripped or UI_NOISE_LINE_RE.match(stripped):
            continue

        # 1. Ưu tiên từ/cụm nằm trong ngoặc kép hoặc ngoặc đơn trích dẫn: "robust", "make up one's mind"
        quoted = DOUBLE_QUOTED_TERM_RE.findall(stripped) + SINGLE_QUOTED_TERM_RE.findall(stripped)
        if quoted:
            for q in quoted:
                cand = _clean_candidate_token(q)
                if cand and cand.lower() not in FUNCTION_STOPWORDS:
                    targets.append(cand)
            continue

        # 2. Nếu dòng đứng độc lập chỉ gồm 1 từ hoặc 1 cụm từ vựng ngắn (tiêu đề câu hỏi như "robust")
        if not STEM_KEYWORDS_RE.search(stripped) and len(stripped.split()) <= 3 and not stripped.endswith("?"):
            cand = _clean_candidate_token(stripped)
            if cand and cand.lower() not in FUNCTION_STOPWORDS:
                targets.append(cand)
                continue

        # 3. Nếu câu dẫn không có ngoặc kép (VD: "What does the word robust mean?")
        after_marker = AFTER_WORD_MARKER_RE.findall(stripped)
        for m in after_marker:
            cand = _clean_candidate_token(m)
            if cand and cand.lower() not in FUNCTION_STOPWORDS:
                targets.append(cand)

    return targets


def extract_vocabulary_candidates(raw_text: str) -> dict:
    """Phân tích văn bản OCR và trả về danh sách ứng viên từ vựng theo thứ tự đọc."""
    raw_lines = [(ln or "").strip() for ln in (raw_text or "").splitlines()]
    clean_lines: list[str] = []

    for ln in raw_lines:
        if not ln:
            continue
        # Bỏ tiền tố số câu kiểu "28/60" nếu đứng riêng một dòng
        if UI_NOISE_LINE_RE.match(ln):
            continue
        clean_lines.append(ln)

    if not clean_lines:
        return {"mode": "empty", "candidates": [], "cleaned_lines": []}

    clean_lines = _merge_wrapped_lines(clean_lines)

    # Kiểm tra xem ảnh có cấu trúc câu hỏi trắc nghiệm (ít nhất 2 dòng đáp án A/B/C/D hoặc 1/2/3/4) hay không
    option_Matches: list[tuple[int, str]] = []
    for idx, ln in enumerate(clean_lines):
        m = OPTION_PREFIX_RE.match(ln)
        if m:
            option_Matches.append((idx, m.group(1)))

    # Xử lý thêm trường hợp OCR không có tiền tố A./B./C./D. nhưng có câu dẫn + các dòng danh sách từ phân cách bằng dấu phẩy
    comma_group_indices = [
        idx for idx, ln in enumerate(clean_lines)
        if not STEM_KEYWORDS_RE.search(ln)
        and ln.count(",") >= 1
        and all(len(seg.strip().split()) <= 4 for seg in ln.split(",") if seg.strip())
    ]

    raw_candidates: list[str] = []
    detected_mode = "unstructured"

    if len(option_Matches) >= 2:
        detected_mode = "multiple_choice"
        first_opt_idx = option_Matches[0][0]
        stem_lines = clean_lines[:first_opt_idx]
        raw_candidates.extend(_extract_stem_targets(stem_lines))
        for _, opt_body in option_Matches:
            raw_candidates.extend(_split_option_segment(opt_body))
    elif len(comma_group_indices) >= 2 and any(
        STEM_KEYWORDS_RE.search(ln) or DOUBLE_QUOTED_TERM_RE.search(ln) or SINGLE_QUOTED_TERM_RE.search(ln)
        for ln in clean_lines[: comma_group_indices[0] + 1]
    ):
        detected_mode = "multiple_choice_unlabeled"
        first_grp = comma_group_indices[0]
        stem_lines = clean_lines[:first_grp]
        raw_candidates.extend(_extract_stem_targets(stem_lines))
        for idx in range(first_grp, len(clean_lines)):
            ln = clean_lines[idx]
            if UI_NOISE_LINE_RE.match(ln):
                continue
            raw_candidates.extend(_split_option_segment(ln))
    else:
        # Văn bản danh sách từ hoặc đoạn văn không rõ cấu trúc: ưu tiên KHÔNG BỎ SÓT
        for ln in clean_lines:
            # Bỏ số thứ tự đầu dòng kiểu "1." / "28/60"
            ln_body = re.sub(r"^\s*\d{1,3}(?:\s*/\s*\d{1,3})?[\.\)\-\:]?\s*", "", ln).strip()
            if not ln_body or UI_NOISE_LINE_RE.match(ln_body):
                continue
            # Nếu dòng là câu hỏi hoặc câu dẫn, chỉ trích từ mục tiêu
            if STEM_KEYWORDS_RE.search(ln_body) or ln_body.endswith("?"):
                raw_candidates.extend(_extract_stem_targets([ln_body]))
                continue
            # Nếu dòng là danh sách từ/cụm từ ngắn (<= 5 từ hoặc phân tách bởi phẩy / and / or)
            left_part = re.split(r"\s+[\-–—:]\s+", ln_body, maxsplit=1)[0].strip()
            if ("," in left_part or re.search(r"\s+(?:and|or)\s+", left_part, flags=re.I)) and all(
                len(seg.strip().split()) <= 4 for seg in re.split(r",|\s+(?:and|or)\s+", left_part, flags=re.I) if seg.strip()
            ):
                raw_candidates.extend(_split_option_segment(left_part))
            elif len(left_part.split()) <= 5 and not left_part.endswith((".", "?", "!")):
                cand = _clean_candidate_token(left_part, strip_leading_fillers=True)
                if cand and cand.lower() not in FUNCTION_STOPWORDS:
                    raw_candidates.append(cand)
            else:
                for token in re.findall(r"[A-Za-z][A-Za-z'\-]+", ln_body):
                    tl = token.lower()
                    if len(tl) >= 2 and tl not in FUNCTION_STOPWORDS:
                        raw_candidates.append(tl)

    # Khử trùng lặp theo thứ tự đọc, giữ cách viết hiển thị gọn đẹp
    seen: set[str] = set()
    final_candidates: list[dict] = []
    for item in raw_candidates:
        norm = " ".join(item.strip().lower().split())
        if not norm or norm in seen:
            continue
        seen.add(norm)
        final_candidates.append(
            {
                "term": item,
                "normalized_term": norm,
                "selected": False,  # Mặc định CHƯA CHỌN theo Mục 2.4
            }
        )

    return {
        "mode": detected_mode,
        "candidates": final_candidates,
        "cleaned_lines": clean_lines,
    }
