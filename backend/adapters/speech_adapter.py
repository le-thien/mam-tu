"""Adapter Chấm phát âm & Đối chiếu bản chép lời BE/AE (Mục 4 & 4A).

Nguyên tắc cốt lõi:
1. Nếu cấu hình `AZURE_SPEECH_KEY` + `AZURE_SPEECH_REGION`:
   - Gọi Azure Speech Pronunciation Assessment REST API thật với đúng `locale` (`en-GB` hoặc `en-US`) và `reference_text`.
   - Trả `score_type = "pronunciation"`, điểm `0–100` toàn câu/từ VÀ danh sách từng từ có trạng thái:
     `good` (>=90%), `fair` (60–89%), `poor` (<60%), `omitted` (Bỏ sót), `unscored` (Chưa chấm — không tự gán 0%).
2. Nếu chưa có `AZURE_SPEECH_KEY` nhưng có `GEMINI_API_KEY` (hoặc client gửi transcript nhận dạng chữ):
   - Chép lời thật từ file thu âm bằng Gemini Multimodal Audio API.
   - Tính thuật toán đối chiếu từ giữa bản chép lời và câu mẫu -> trả `score_type = "transcript_match"` (**% khớp văn bản**).
   - TUYỆT ĐỐI KHÔNG biến bản chép lời thành điểm phát âm hoặc gán % phát âm cho từng từ!
"""

from __future__ import annotations

import base64
import difflib
import json
import re
import requests

SUPPORTED_LOCALES = {"en-GB", "en-US"}

# Cặp rút gọn tương đương tiếng Anh đời sống để đối chiếu công bằng (Mục 4A)
CONTRACTION_MAP = {
    "i'm": ["i", "am"],
    "you're": ["you", "are"],
    "we're": ["we", "are"],
    "they're": ["they", "are"],
    "he's": ["he", "is"],
    "she's": ["she", "is"],
    "it's": ["it", "is"],
    "that's": ["that", "is"],
    "there's": ["there", "is"],
    "what's": ["what", "is"],
    "let's": ["let", "us"],
    "don't": ["do", "not"],
    "doesn't": ["does", "not"],
    "didn't": ["did", "not"],
    "haven't": ["have", "not"],
    "hasn't": ["has", "not"],
    "hadn't": ["had", "not"],
    "won't": ["will", "not"],
    "wouldn't": ["would", "not"],
    "can't": ["cannot"],
    "couldn't": ["could", "not"],
    "shouldn't": ["should", "not"],
    "isn't": ["is", "not"],
    "aren't": ["are", "not"],
    "wasn't": ["was", "not"],
    "weren't": ["were", "not"],
    "i've": ["i", "have"],
    "you've": ["you", "have"],
    "we've": ["we", "have"],
    "i'll": ["i", "will"],
    "you'll": ["you", "will"],
    "we'll": ["we", "will"],
    "i'd": ["i", "would"],
    "you'd": ["you", "would"],
}


class SpeechError(Exception):
    def __init__(self, code: str, message: str, status_code: int = 400):
        super().__init__(message)
        self.code = code
        self.message = message
        self.status_code = status_code


def _normalize_tokens_for_match(text: str) -> list[str]:
    cleaned = (text or "").lower().replace("’", "'").replace("‘", "'")
    raw_tokens = re.findall(r"[a-z0-9]+(?:'[a-z0-9]+)?", cleaned)
    expanded: list[str] = []
    for tok in raw_tokens:
        if tok == "can't":
            expanded.extend(["can", "not"])
        elif tok == "cannot":
            expanded.extend(["can", "not"])
        elif tok in CONTRACTION_MAP:
            expanded.extend(CONTRACTION_MAP[tok])
        else:
            expanded.append(tok)
    return expanded


def compute_transcript_match_score(reference_text: str, transcript_text: str) -> dict:
    """Tính % khớp văn bản minh bạch bằng căn chỉnh dãy từ (SequenceMatcher)."""
    ref_tokens = _normalize_tokens_for_match(reference_text)
    hyp_tokens = _normalize_tokens_for_match(transcript_text)
    if not ref_tokens:
        return {"score": 0.0, "matched_tokens": 0, "total_tokens": 0}
    if not hyp_tokens:
        return {"score": 0.0, "matched_tokens": 0, "total_tokens": len(ref_tokens)}

    matcher = difflib.SequenceMatcher(a=ref_tokens, b=hyp_tokens)
    matched = sum(block.size for block in matcher.get_matching_blocks())
    pct = round((matched / len(ref_tokens)) * 100.0, 1)
    return {
        "score": min(100.0, pct),
        "matched_tokens": matched,
        "total_tokens": len(ref_tokens),
    }


def _score_band_label(score: float | None) -> str:
    if score is None:
        return "unscored"
    if score >= 90:
        return "good"
    if score >= 60:
        return "fair"
    return "poor"


def assess_speech(
    audio_bytes: bytes | None,
    mime_type: str,
    reference_text: str,
    locale: str,
    target_word: str = "",
    azure_key: str = "",
    azure_region: str = "",
    gemini_api_key: str = "",
    gemini_audio_model: str = "gemini-2.5-flash",
    client_transcript: str = "",
) -> dict:
    """Đánh giá bản thu giọng đọc của người học theo đúng locale yêu cầu."""
    if locale not in SUPPORTED_LOCALES:
        raise SpeechError(
            "UNSUPPORTED_LOCALE",
            f"Giọng '{locale}' không nằm trong danh sách hỗ trợ (chỉ hỗ trợ BE en-GB và AE en-US).",
            400,
        )

    ref_clean = " ".join((reference_text or "").strip().split())
    if not ref_clean:
        raise SpeechError("EMPTY_REFERENCE", "Thiếu văn bản mẫu để đối chiếu.", 400)

    # 1. Chấm điểm phát âm chuẩn 0–100 theo từng từ qua Azure Speech Pronunciation Assessment (hỗ trợ cả en-GB & en-US)
    if azure_key and azure_region and audio_bytes:
        return _assess_via_azure(
            audio_bytes=audio_bytes,
            mime_type=mime_type,
            reference_text=ref_clean,
            locale=locale,
            target_word=target_word,
            azure_key=azure_key,
            azure_region=azure_region,
        )

    # 2. Nếu chưa cấu hình Azure Speech nhưng có Gemini API -> Chép lời thật & trả % khớp văn bản (KHÔNG giả điểm phát âm!)
    if gemini_api_key and audio_bytes:
        transcript = _transcribe_via_gemini(
            audio_bytes=audio_bytes,
            mime_type=mime_type,
            api_key=gemini_api_key,
            model=gemini_audio_model,
        )
        if not transcript.strip():
            raise SpeechError(
                "INAUDIBLE_AUDIO",
                "Không nghe rõ giọng nói trong bản thu. Vui lòng nói rõ hơn gần micro rồi thử lại.",
                422,
            )
        match_info = compute_transcript_match_score(ref_clean, transcript)
        return {
            "score": match_info["score"],
            "score_type": "transcript_match",
            "locale": locale,
            "provider": "gemini_audio_stt",
            "feedback": {
                "transcript": transcript,
                "matched_tokens": match_info["matched_tokens"],
                "total_tokens": match_info["total_tokens"],
                "words": [],  # Tuyệt đối không gán % phát âm từng từ từ bản chép lời!
                "note": (
                    "Kết quả hiện tại là % khớp văn bản (chép lời qua Gemini API). "
                    "Để chấm điểm phát âm 0–100 theo âm vị từng từ cho BE/AE, cấu hình thêm AZURE_SPEECH_KEY ở máy chủ."
                ),
            },
        }

    # 3. Nếu client gửi transcript từ bộ nhận dạng giọng nói của trình duyệt (khi thiếu cả Azure & Gemini)
    if client_transcript.strip():
        match_info = compute_transcript_match_score(ref_clean, client_transcript)
        return {
            "score": match_info["score"],
            "score_type": "transcript_match",
            "locale": locale,
            "provider": "browser_stt",
            "feedback": {
                "transcript": client_transcript.strip(),
                "matched_tokens": match_info["matched_tokens"],
                "total_tokens": match_info["total_tokens"],
                "words": [],
                "note": "Kết quả là % khớp văn bản nhận dạng chữ (chưa cấu hình dịch vụ chấm phát âm 0–100 phía máy chủ).",
            },
        }

    raise SpeechError(
        "SPEECH_PROVIDER_NOT_CONFIGURED",
        "Chưa cấu hình dịch vụ chấm phát âm (AZURE_SPEECH_KEY) hoặc nhận dạng giọng nói (GEMINI_API_KEY) trên máy chủ.",
        503,
    )


def _assess_via_azure(
    audio_bytes: bytes,
    mime_type: str,
    reference_text: str,
    locale: str,
    target_word: str,
    azure_key: str,
    azure_region: str,
) -> dict:
    pron_params = {
        "ReferenceText": reference_text,
        "GradingSystem": "HundredMark",
        "Dimension": "Comprehensive",
        "Granularity": "Word",
        "EnableMiscue": "True",
    }
    pron_header = base64.b64encode(json.dumps(pron_params).encode("utf-8")).decode("ascii")
    content_type = "audio/wav; codecs=audio/pcm; samplerate=16000" if "wav" in (mime_type or "").lower() else (mime_type or "audio/webm; codecs=opus")

    url = (
        f"https://{azure_region}.stt.speech.microsoft.com/speech/recognition/"
        f"conversation/cognitiveservices/v1?language={locale}&format=detailed"
    )
    headers = {
        "Ocp-Apim-Subscription-Key": azure_key,
        "Content-Type": content_type,
        "Pronunciation-Assessment": pron_header,
        "Accept": "application/json",
    }

    try:
        resp = requests.post(url, data=audio_bytes, headers=headers, timeout=20)
    except requests.Timeout:
        raise SpeechError("SPEECH_TIMEOUT", "Chấm phát âm hết thời gian chờ. Vui lòng thử lại.", 504)
    except requests.RequestException:
        raise SpeechError("SPEECH_NETWORK_ERROR", "Mất kết nối tới dịch vụ chấm phát âm.", 503)

    if resp.status_code != 200:
        raise SpeechError(
            "SPEECH_PROVIDER_ERROR",
            f"Dịch vụ chấm phát âm trả về lỗi ({resp.status_code}). Vui lòng kiểm tra cấu hình hoặc định dạng thu âm WAV.",
            502,
        )

    data = resp.json()
    if data.get("RecognitionStatus") != "Success" or not data.get("NBest"):
        raise SpeechError(
            "INAUDIBLE_AUDIO",
            "Không nghe rõ giọng đọc. Vui lòng nói to, rõ ràng hơn rồi bấm Thử lại.",
            422,
        )

    best = data["NBest"][0]
    pa = best.get("PronunciationAssessment") or {}
    overall_score = float(pa.get("PronScore") or best.get("PronScore") or pa.get("AccuracyScore") or 0.0)

    # Ánh xạ kết quả từng từ theo đúng thứ tự câu gốc (phân biệt rõ Omission = Bỏ sót và thiếu dữ liệu = Chưa chấm)
    raw_words = best.get("Words") or []
    words_feedback: list[dict] = []
    target_word_result = None
    norm_target = (target_word or "").strip().lower()

    for w_obj in raw_words:
        w_text = w_obj.get("Word") or ""
        w_pa = w_obj.get("PronunciationAssessment") or {}
        err_type = w_pa.get("ErrorType") or w_obj.get("ErrorType") or "None"
        acc = w_pa.get("AccuracyScore")
        if acc is None:
            acc = w_obj.get("AccuracyScore")

        if err_type == "Omission":
            item = {"word": w_text, "score": None, "status": "omitted"}
        elif acc is None:
            item = {"word": w_text, "score": None, "status": "unscored"}
        else:
            sc = round(float(acc), 1)
            item = {"word": w_text, "score": sc, "status": _score_band_label(sc)}

        words_feedback.append(item)
        if norm_target and w_text.lower() == norm_target and target_word_result is None:
            target_word_result = item

    return {
        "score": round(overall_score, 1),
        "score_type": "pronunciation",
        "locale": locale,
        "provider": "azure_speech",
        "feedback": {
            "transcript": best.get("Display") or best.get("Lexical") or "",
            "words": words_feedback,
            "target_word_result": target_word_result,
            "note": f"Điểm phát âm chuẩn ({locale}) xử lý qua dịch vụ đánh giá phát âm.",
        },
    }


def _transcribe_via_gemini(audio_bytes: bytes, mime_type: str, api_key: str, model: str) -> str:
    clean_mime = (mime_type or "audio/webm").split(";")[0].strip()
    b64 = base64.b64encode(audio_bytes).decode("ascii")
    url = f"https://generativelanguage.googleapis.com/v1beta/models/{model}:generateContent?key={api_key}"
    prompt = (
        "Transcribe the spoken English audio verbatim. Output ONLY the exact English words spoken by the speaker. "
        "Do NOT correct grammar, do NOT guess unuttered words, and if no clear English speech is audible, output an empty string."
    )
    gen_cfg: dict = {"temperature": 0.0, "maxOutputTokens": 1024}
    if "2.5" in (model or ""):
        gen_cfg["thinkingConfig"] = {"thinkingBudget": 0}
    try:
        resp = requests.post(
            url,
            json={
                "contents": [
                    {
                        "parts": [
                            {"text": prompt},
                            {"inline_data": {"mime_type": clean_mime, "data": b64}},
                        ]
                    }
                ],
                "generationConfig": gen_cfg,
            },
            timeout=20,
        )
    except requests.Timeout:
        raise SpeechError("SPEECH_TIMEOUT", "Quá thời gian chờ khi xử lý âm thanh. Vui lòng thử lại.", 504)
    except requests.RequestException:
        raise SpeechError("SPEECH_NETWORK_ERROR", "Mất mạng khi gửi âm thanh đi phân tích.", 503)

    if resp.status_code != 200:
        raise SpeechError(
            "SPEECH_PROVIDER_ERROR",
            f"Dịch vụ phân tích giọng nói trả về mã lỗi {resp.status_code}.",
            502,
        )

    parts = resp.json().get("candidates", [{}])[0].get("content", {}).get("parts", [])
    return " ".join(p.get("text", "") for p in parts if p.get("text")).strip()

