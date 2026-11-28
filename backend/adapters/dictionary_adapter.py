"""Adapter Từ điển cho Mầm Từ (Mục 3).

Tuân thủ nghiêm ngặt:
- Chỉ gắn nhãn "Oxford" khi thực sự gọi Oxford Dictionaries API có giấy phép hợp lệ.
- Mặc định dùng Free Dictionary API (dữ liệu Wiktionary, giấy phép CC BY-SA 3.0) và ghi nguồn rõ ràng.
- KHÔNG tạo giả IPA hoặc câu ví dụ khi thiếu dữ liệu (để chuỗi rỗng cho người học tự bổ sung/sửa).
- Tách IPA & bản ghi phát âm theo BE (`en-GB`) và AE (`en-US`) khi nguồn có dữ liệu.
- Trích xuất từ chính và các dạng từ / từ loại liên quan để lưu thành các mục luyện độc lập.
"""

from __future__ import annotations

import html
import json
import re
import requests

HTTP_UA_HEADERS = {
    "User-Agent": "MamTuPWA/1.1 (https://vocab-shan.netlify.app)",
    "Api-User-Agent": "MamTuPWA/1.1 (https://vocab-shan.netlify.app)",
    "Accept": "application/json",
}

MORPH_REDIRECT_RE = re.compile(
    r"^(?:plural|singular|simple past|past participle|present participle|third-person singular|"
    r"alternative (?:spelling|form)|archaic|obsolete|dated|dialectal|eye dialect|misspelling)\b",
    re.IGNORECASE,
)
POS_PRIORITY = {"noun": 1, "verb": 2, "adjective": 3, "adverb": 4, "phrase": 5, "idiom": 5, "proper_noun": 6}


def _guess_singular_lemma(word: str) -> str:
    w = (word or "").strip().lower()
    if not w or " " in w or len(w) <= 3:
        return ""
    if w.endswith("ies") and len(w) > 4:
        return w[:-3] + "y"
    if re.search(r"(?:ches|shes|xes|zes|sses)$", w):
        return w[:-2]
    if w.endswith("ves") and len(w) > 4:
        return w[:-3] + "f"
    if w.endswith("s") and not w.endswith(("ss", "us", "is")):
        return w[:-1]
    return ""


def _strip_html(raw: str) -> str:
    no_tags = re.sub(r"<[^>]+>", " ", raw or "")
    return " ".join(html.unescape(no_tags).split()).strip()


def _score_def_quality(def_text: str, ex_count: int) -> int:
    t = (def_text or "").strip()
    if not t:
        return -999
    sc = 0
    if MORPH_REDIRECT_RE.search(t):
        sc -= 50
    if len(t.split()) <= 1:
        sc -= 25
    elif len(t) >= 15:
        sc += 15
    sc += min(3, ex_count) * 10
    return sc


def _translate_meaning_vi_with_gemini(
    term: str, pos: str, meaning_en: str, api_key: str, model: str = "gemini-2.5-flash"
) -> str:
    clean_term = (term or "").strip()
    if not api_key or not clean_term:
        return ""
    url = f"https://generativelanguage.googleapis.com/v1beta/models/{model}:generateContent?key={api_key}"
    prompt = (
        f'Hãy cho nghĩa tiếng Việt tự nhiên, đầy đủ, ngắn gọn kiểu từ điển (tối đa 12 từ, CHỈ trả về nghĩa tiếng Việt hoàn chỉnh, '
        f'không ngoặc kép, không giải thích dài) cho mục từ tiếng Anh "{clean_term}"'
        + (f" (từ loại: {pos})" if pos else "")
        + (
            f' với nghĩa gốc tiếng Anh: "{meaning_en}".'
            if meaning_en and not MORPH_REDIRECT_RE.search(meaning_en)
            else "."
        )
    )
    gen_cfg: dict = {"temperature": 0.1, "maxOutputTokens": 256}
    if "2.5" in (model or ""):
        gen_cfg["thinkingConfig"] = {"thinkingBudget": 0}
    try:
        resp = requests.post(
            url,
            json={
                "contents": [{"parts": [{"text": prompt}]}],
                "generationConfig": gen_cfg,
            },
            timeout=8,
        )
        if resp.status_code == 200:
            parts = resp.json().get("candidates", [{}])[0].get("content", {}).get("parts", [])
            txt = " ".join(p.get("text", "") for p in parts).strip()
            txt = re.sub(r'^["\'“”‘’\-\•\s]+|["\'“”‘’\.\s]+$', "", txt).strip()
            if txt and txt.lower() != clean_term.lower():
                return txt[:160]
    except Exception:
        pass
    return ""


def _translate_meaning_vi_fallback(term: str, meaning_en: str) -> str:
    if not term:
        return ""
    try:
        resp = requests.get(
            "https://api.mymemory.translated.net/get",
            params={"q": term[:120], "langpair": "en|vi"},
            headers=HTTP_UA_HEADERS,
            timeout=5,
        )
        if resp.status_code == 200:
            translated = (resp.json().get("responseData", {}).get("translatedText") or "").strip()
            if (
                translated
                and "mymemory" not in translated.lower()
                and not re.match(r"^[A-Za-z]+$", translated)
                and translated.lower() != term.lower()
            ):
                return translated[:160]
    except Exception:
        pass
    return ""


def _fetch_freedict_raw(query_term: str) -> list | None:
    try:
        resp = requests.get(
            f"https://api.dictionaryapi.dev/api/v2/entries/en/{requests.utils.quote(query_term)}",
            headers=HTTP_UA_HEADERS,
            timeout=6,
        )
        if resp.status_code == 200:
            data = resp.json()
            if isinstance(data, list) and data:
                return data
    except Exception:
        pass
    return None


def _fetch_wiktionary_rest_fallback(query_term: str) -> list[dict]:
    candidates = [query_term]
    if " " in query_term:
        title_case = "_".join(w[:1].upper() + w[1:] for w in query_term.split())
        candidates.extend([title_case, query_term.replace(" ", "_")])
    for cand in candidates:
        try:
            resp = requests.get(
                f"https://en.wiktionary.org/api/rest_v1/page/definition/{requests.utils.quote(cand)}",
                headers=HTTP_UA_HEADERS,
                timeout=6,
            )
            if resp.status_code != 200:
                continue
            en_list = resp.json().get("en") or []
            if not isinstance(en_list, list) or not en_list:
                continue
            out: list[dict] = []
            for sec in en_list:
                pos = (sec.get("partOfSpeech") or "").strip().lower()
                examples: list[str] = []
                best_def = ""
                best_sc = -999
                for d in sec.get("definitions") or []:
                    def_clean = _strip_html(d.get("definition") or "")
                    if not def_clean:
                        continue
                    d_exs: list[str] = []
                    for ex in d.get("examples") or []:
                        raw_ex = ex if isinstance(ex, str) else (ex.get("example") or "")
                        ex_clean = _strip_html(raw_ex)
                        if ex_clean and len(ex_clean) <= 220 and ex_clean not in examples:
                            examples.append(ex_clean)
                            d_exs.append(ex_clean)
                    sc = _score_def_quality(def_clean, len(d_exs))
                    if sc > best_sc:
                        best_sc = sc
                        best_def = def_clean
                if best_def:
                    out.append(
                        {
                            "term": query_term,
                            "pos": pos,
                            "meaning_en": best_def,
                            "examples": examples[:3],
                            "_score": best_sc,
                        }
                    )
            if out:
                return out
        except Exception:
            continue
    return []


def _extract_ranked_pos_entries(entries: list[dict], fallback_term: str) -> dict:
    ipa_gb = ""
    ipa_us = ""
    ipa_general = ""
    audio_gb_url = ""
    audio_us_url = ""
    by_pos: dict[str, dict] = {}

    for entry in entries or []:
        if not ipa_general and entry.get("phonetic"):
            ipa_general = str(entry["phonetic"]).strip()
        for ph in entry.get("phonetics") or []:
            ph_text = (ph.get("text") or "").strip()
            ph_audio = (ph.get("audio") or "").strip()
            if ph_text and not ipa_general:
                ipa_general = ph_text
            if ph_audio:
                lower_aud = ph_audio.lower()
                if ("-uk" in lower_aud or "-gb" in lower_aud or "/uk/" in lower_aud) and not audio_gb_url:
                    audio_gb_url = ph_audio
                    if ph_text and not ipa_gb:
                        ipa_gb = ph_text
                elif ("-us" in lower_aud or "/us/" in lower_aud) and not audio_us_url:
                    audio_us_url = ph_audio
                    if ph_text and not ipa_us:
                        ipa_us = ph_text

        for m in entry.get("meanings") or []:
            pos = (m.get("partOfSpeech") or "").strip().lower()
            defs = m.get("definitions") or []
            best_def = ""
            best_sc = -999
            examples: list[str] = []
            for d in defs:
                d_txt = (d.get("definition") or "").strip()
                ex_txt = (d.get("example") or "").strip()
                if ex_txt and ex_txt not in examples:
                    examples.append(ex_txt)
                if d_txt:
                    sc = _score_def_quality(d_txt, 1 if ex_txt else 0)
                    if sc > best_sc:
                        best_sc = sc
                        best_def = d_txt
            if not best_def:
                continue
            prev = by_pos.get(pos)
            merged_ex = list(dict.fromkeys((prev["examples"] if prev else []) + examples))[:3]
            if not prev or best_sc > prev["_score"]:
                by_pos[pos] = {
                    "term": entry.get("word") or fallback_term,
                    "pos": pos,
                    "meaning_en": best_def,
                    "examples": merged_ex,
                    "_score": best_sc,
                }
            else:
                prev["examples"] = merged_ex

    pos_entries = sorted(
        by_pos.values(),
        key=lambda item: (
            0 if item["_score"] >= 0 else 1,
            POS_PRIORITY.get(item["pos"], 99),
            -item["_score"],
        ),
    )
    return {
        "ipa_gb": ipa_gb,
        "ipa_us": ipa_us,
        "ipa_general": ipa_general,
        "audio_gb_url": audio_gb_url,
        "audio_us_url": audio_us_url,
        "pos_entries": pos_entries,
    }


def lookup_term_dictionary(
    term: str,
    gemini_api_key: str = "",
    oxford_app_id: str = "",
    oxford_app_key: str = "",
) -> dict:
    """Tra cứu từ điển có giấy phép cho một từ hoặc cụm từ."""
    clean = " ".join((term or "").strip().split())
    if not clean:
        return {
            "term": "",
            "pos": "",
            "ipa_gb": "",
            "ipa_us": "",
            "meaning_vi": "",
            "meaning_en": "",
            "examples": [],
            "audio_gb_url": "",
            "audio_us_url": "",
            "source_name": "manual",
            "license_note": "Chưa có dữ liệu từ điển",
            "word_forms": [],
        }

    # 1. Nếu có cấu hình Oxford Dictionaries API thật được cấp quyền
    if oxford_app_id and oxford_app_key:
        ox = _lookup_oxford_verified(clean, oxford_app_id, oxford_app_key, gemini_api_key)
        if ox:
            return ox

    # 2. Nguồn mặc định có giấy phép mở: Free Dictionary API / Wiktionary (CC BY-SA 3.0)
    raw_entries = _fetch_freedict_raw(clean.lower())
    parsed = _extract_ranked_pos_entries(raw_entries or [], clean)

    singular = _guess_singular_lemma(clean)
    if singular and (
        not parsed["pos_entries"]
        or MORPH_REDIRECT_RE.search(parsed["pos_entries"][0]["meaning_en"])
        or not parsed["pos_entries"][0]["examples"]
    ):
        sing_raw = _fetch_freedict_raw(singular)
        if sing_raw:
            sing_parsed = _extract_ranked_pos_entries(sing_raw, clean)
            if not parsed["ipa_gb"] and not parsed["ipa_general"]:
                parsed["ipa_gb"] = sing_parsed["ipa_gb"]
                parsed["ipa_us"] = sing_parsed["ipa_us"]
                parsed["ipa_general"] = sing_parsed["ipa_general"]
            if sing_parsed["pos_entries"] and (
                not parsed["pos_entries"] or MORPH_REDIRECT_RE.search(parsed["pos_entries"][0]["meaning_en"])
            ):
                parsed["pos_entries"] = [{**pe, "term": clean} for pe in sing_parsed["pos_entries"]]
            elif (
                parsed["pos_entries"]
                and not parsed["pos_entries"][0]["examples"]
                and sing_parsed["pos_entries"]
                and sing_parsed["pos_entries"][0]["examples"]
            ):
                parsed["pos_entries"][0]["examples"] = sing_parsed["pos_entries"][0]["examples"]

    if not parsed["pos_entries"]:
        wik_entries = _fetch_wiktionary_rest_fallback(clean)
        if wik_entries:
            parsed["pos_entries"] = wik_entries
        elif singular:
            wik_sing = _fetch_wiktionary_rest_fallback(singular)
            if wik_sing:
                parsed["pos_entries"] = [{**pe, "term": clean} for pe in wik_sing]

    final_ipa_gb = parsed["ipa_gb"] or parsed["ipa_general"]
    final_ipa_us = parsed["ipa_us"] or parsed["ipa_general"]
    audio_gb_url = parsed["audio_gb_url"]
    audio_us_url = parsed["audio_us_url"]
    pos_entries = parsed["pos_entries"]

    if not pos_entries:
        # Không tìm thấy trong từ điển -> trả dữ liệu trống trung thực để người học nhập/sửa thủ công
        vi_guess = _translate_meaning_vi_with_gemini(clean, "", "", gemini_api_key) or _translate_meaning_vi_fallback(clean, "")
        return {
            "term": clean,
            "pos": "",
            "ipa_gb": final_ipa_gb,
            "ipa_us": final_ipa_us,
            "meaning_vi": vi_guess,
            "meaning_en": "",
            "examples": [],
            "audio_gb_url": audio_gb_url,
            "audio_us_url": audio_us_url,
            "source_name": "manual" if not vi_guess else "translated_draft",
            "license_note": (
                "Chưa có mục từ điển tiếng Anh; nghĩa tiếng Việt do máy gợi ý (có thể sửa thủ công)."
                if vi_guess
                else "Chưa có dữ liệu từ điển — vui lòng bổ sung thủ công."
            ),
            "word_forms": [],
        }

    primary = pos_entries[0]
    primary_vi = (
        _translate_meaning_vi_with_gemini(clean, primary["pos"], primary["meaning_en"], gemini_api_key)
        or _translate_meaning_vi_fallback(clean, primary["meaning_en"])
    )

    word_forms: list[dict] = []
    for extra in pos_entries[1:4]:
        extra_vi = (
            _translate_meaning_vi_with_gemini(extra["term"] or clean, extra["pos"], extra["meaning_en"], gemini_api_key)
            or primary_vi
        )
        word_forms.append(
            {
                "term": extra["term"] or clean,
                "pos": extra["pos"],
                "ipa_gb": final_ipa_gb,
                "ipa_us": final_ipa_us,
                "meaning_vi": extra_vi,
                "meaning_en": extra["meaning_en"],
                "examples": extra["examples"],
                "audio_gb_url": audio_gb_url,
                "audio_us_url": audio_us_url,
                "source_name": "Free Dictionary API / Wiktionary",
                "license_note": "Định nghĩa EN & IPA/Audio: Wiktionary (CC BY-SA 3.0). Nghĩa VI: biên soạn/dịch hỗ trợ.",
            }
        )

    return {
        "term": clean,
        "pos": primary["pos"],
        "ipa_gb": final_ipa_gb,
        "ipa_us": final_ipa_us,
        "meaning_vi": primary_vi,
        "meaning_en": primary["meaning_en"],
        "examples": primary["examples"],
        "audio_gb_url": audio_gb_url,
        "audio_us_url": audio_us_url,
        "source_name": "Free Dictionary API / Wiktionary",
        "license_note": "Định nghĩa EN & IPA/Audio: Wiktionary (CC BY-SA 3.0). Nghĩa VI: biên soạn/dịch hỗ trợ (không phải Oxford).",
        "word_forms": word_forms,
    }


def _lookup_oxford_verified(
    term: str, app_id: str, app_key: str, gemini_api_key: str = ""
) -> dict | None:
    """Chỉ kích hoạt khi có OXFORD_APP_ID và OXFORD_APP_KEY hợp lệ."""
    headers = {"app_id": app_id, "app_key": app_key}
    try:
        res_gb = requests.get(
            f"https://od-api-sandbox.oxforddictionaries.com/api/v2/entries/en-gb/{requests.utils.quote(term.lower())}",
            headers=headers,
            timeout=6,
        )
        if res_gb.status_code != 200:
            return None
        payload = res_gb.json()
        results = payload.get("results") or []
        if not results:
            return None
        lex_entries = results[0].get("lexicalEntries") or []
        if not lex_entries:
            return None

        first_lex = lex_entries[0]
        pos = (first_lex.get("lexicalCategory", {}).get("id") or "").lower()
        entries = first_lex.get("entries") or [{}]
        prons = entries[0].get("pronunciations") or first_lex.get("pronunciations") or []
        ipa_gb = next((f"/{p['phoneticSpelling']}/" for p in prons if p.get("phoneticSpelling")), "")
        audio_gb = next((p.get("audioFile", "") for p in prons if p.get("audioFile")), "")

        senses = entries[0].get("senses") or [{}]
        meaning_en = (senses[0].get("definitions") or [""])[0]
        examples = [ex.get("text", "") for ex in (senses[0].get("examples") or []) if ex.get("text")]
        meaning_vi = _translate_meaning_vi_with_gemini(term, pos, meaning_en, gemini_api_key)

        return {
            "term": results[0].get("word") or term,
            "pos": pos,
            "ipa_gb": ipa_gb,
            "ipa_us": ipa_gb,
            "meaning_vi": meaning_vi,
            "meaning_en": meaning_en,
            "examples": examples[:3],
            "audio_gb_url": audio_gb,
            "audio_us_url": "",
            "source_name": "Oxford Dictionaries API",
            "license_note": "Định nghĩa EN & IPA/Audio: Oxford Dictionaries API. Nghĩa VI: dịch hỗ trợ riêng (không phải bản dịch chính thức của Oxford).",
            "word_forms": [],
        }
    except Exception:
        return None

