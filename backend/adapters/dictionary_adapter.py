"""Adapter Từ điển cho Mầm Từ (Mục 3).

Tuân thủ nghiêm ngặt:
- Chỉ gắn nhãn "Oxford" khi thực sự gọi Oxford Dictionaries API có giấy phép hợp lệ.
- Mặc định dùng Free Dictionary API (dữ liệu Wiktionary, giấy phép CC BY-SA 3.0) và ghi nguồn rõ ràng.
- KHÔNG tạo giả IPA hoặc câu ví dụ khi thiếu dữ liệu (để chuỗi rỗng cho người học tự bổ sung/sửa).
- Tách IPA & bản ghi phát âm theo BE (`en-GB`) và AE (`en-US`) khi nguồn có dữ liệu.
- Trích xuất từ chính và các dạng từ / từ loại liên quan để lưu thành các mục luyện độc lập.
"""

from __future__ import annotations

import json
import requests


def _translate_meaning_vi_with_gemini(
    term: str, pos: str, meaning_en: str, api_key: str, model: str = "gemini-2.5-flash"
) -> str:
    if not api_key or not term:
        return ""
    url = f"https://generativelanguage.googleapis.com/v1beta/models/{model}:generateContent?key={api_key}"
    prompt = (
        f"Provide a concise, natural Vietnamese dictionary meaning (under 12 words, no quotes, no explanation) "
        f"for the English term '{term}' ({pos or 'vocabulary'})"
        + (f" meaning '{meaning_en}'." if meaning_en else ".")
    )
    try:
        resp = requests.post(
            url,
            json={
                "contents": [{"parts": [{"text": prompt}]}],
                "generationConfig": {"temperature": 0.1, "maxOutputTokens": 60},
            },
            timeout=6,
        )
        if resp.status_code == 200:
            parts = resp.json().get("candidates", [{}])[0].get("content", {}).get("parts", [])
            txt = " ".join(p.get("text", "") for p in parts).strip().strip('"').strip("'")
            return txt[:140]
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
            timeout=4,
        )
        if resp.status_code == 200:
            translated = (resp.json().get("responseData", {}).get("translatedText") or "").strip()
            if translated and translated.lower() != term.lower():
                return translated
    except Exception:
        pass
    return ""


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
    ipa_gb = ""
    ipa_us = ""
    ipa_general = ""
    audio_gb_url = ""
    audio_us_url = ""
    audio_any = ""
    pos_entries: list[dict] = []

    try:
        resp = requests.get(
            f"https://api.dictionaryapi.dev/api/v2/entries/en/{requests.utils.quote(clean.lower())}",
            timeout=6,
        )
        if resp.status_code == 200:
            entries = resp.json()
            if isinstance(entries, list):
                for entry in entries:
                    if not ipa_general and entry.get("phonetic"):
                        ipa_general = str(entry["phonetic"]).strip()
                    for ph in entry.get("phonetics") or []:
                        ph_text = (ph.get("text") or "").strip()
                        ph_audio = (ph.get("audio") or "").strip()
                        if ph_text and not ipa_general:
                            ipa_general = ph_text
                        if ph_audio:
                            if not audio_any:
                                audio_any = ph_audio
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
                        if not defs:
                            continue
                        # Thu thập các câu ví dụ thật có trong từ điển (KHÔNG tạo câu ví dụ giả!)
                        examples: list[str] = []
                        primary_def_en = ""
                        for d in defs:
                            d_txt = (d.get("definition") or "").strip()
                            if not primary_def_en and d_txt:
                                primary_def_en = d_txt
                            ex_txt = (d.get("example") or "").strip()
                            if ex_txt and ex_txt not in examples:
                                examples.append(ex_txt)
                        if primary_def_en and not any(pe["pos"] == pos for pe in pos_entries):
                            pos_entries.append(
                                {
                                    "term": entry.get("word") or clean,
                                    "pos": pos,
                                    "meaning_en": primary_def_en,
                                    "examples": examples[:3],
                                }
                            )
    except Exception:
        pass

    final_ipa_gb = ipa_gb or ipa_general
    final_ipa_us = ipa_us or ipa_general

    if not pos_entries:
        # Không tìm thấy trong từ điển -> trả dữ liệu trống trung thực để người học nhập/sửa thủ công
        vi_guess = _translate_meaning_vi_with_gemini(clean, "", "", gemini_api_key) or _translate_meaning_vi_fallback(clean, "")
        return {
            "term": clean,
            "pos": "",
            "ipa_gb": "",
            "ipa_us": "",
            "meaning_vi": vi_guess,
            "meaning_en": "",
            "examples": [],
            "audio_gb_url": "",
            "audio_us_url": "",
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
            _translate_meaning_vi_with_gemini(extra["term"], extra["pos"], extra["meaning_en"], gemini_api_key)
            or primary_vi
        )
        word_forms.append(
            {
                "term": extra["term"],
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
        "term": primary["term"] or clean,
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

