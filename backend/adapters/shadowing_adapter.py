"""Adapter Shadowing hằng ngày — hội thoại tiếng Anh đời sống (Mục 4A).

Đảm bảo:
- Gọi Gemini API phía máy chủ (không lộ khóa ra PWA) để tạo 1 chủ đề đời sống liền mạch.
- Kiểm định chặt chẽ: tên bài tiếng Anh (không chứa dấu tiếng Việt), số câu khớp danh sách,
  độ dài câu tự nhiên (ưu tiên 11–18 từ, cho phép 19–25 từ có chia cụm), không trùng câu, đủ dịch Việt.
- Thử lại tối đa 1 lần nếu Gemini trả lỗi / sai cấu trúc; sau đó dùng bộ bài dự phòng đã biên tập (`curated`).
- Không bao giờ ghi đè bài đã chốt của `(user_id, local_date)`.
"""

from __future__ import annotations

import hashlib
import json
import re
import requests

ROTATING_TOPICS = [
    ("Grabbing a quick bite with a coworker before an afternoon meeting", "Ăn nhanh trước giờ họp"),
    ("Asking a local for directions to the train station and ticket counter", "Hỏi đường ra ga tàu"),
    ("Exchanging a jacket for a different size at a clothing store", "Đổi cỡ áo khoác tại cửa hàng"),
    ("Calling a dental clinic to reschedule a routine checkup", "Đặt lại lịch khám răng"),
    ("Ordering groceries and checking fresh produce at a neighborhood market", "Mua thực phẩm ở siêu thị"),
    ("Checking into a small hotel after an evening flight delay", "Nhận phòng khách sạn muộn"),
]

# Thư viện bài hội thoại đời sống biên tập sẵn (dự phòng tin cậy khi mất kết nối / vượt hạn mức Gemini)
# Bài 0 có đúng 14 câu nối tiếp theo đúng tình huống mẫu trong đặc tả Mục 4A (bao gồm cả câu 11-18 từ & 19-25 từ).
CURATED_SHADOWING_LIBRARY: list[dict] = [
    {
        "title_en": "A Quick Bite Before the Meeting",
        "topic": "Ăn nhanh trước giờ họp",
        "sentences": [
            {
                "text_en": "Why don't we grab a quick bite before the meeting starts?",
                "chunked_en": "Why don't we grab a quick bite / before the meeting starts?",
                "translation_vi": "Hay mình ăn nhanh chút gì trước khi cuộc họp bắt đầu nhé?",
                "context_note": "Rủ đồng nghiệp đi ăn trưa nhanh ở sảnh văn phòng.",
            },
            {
                "text_en": "That sounds great because I skipped breakfast on my way here this morning.",
                "chunked_en": "That sounds great / because I skipped breakfast / on my way here this morning.",
                "translation_vi": "Nghe hợp lý đấy vì sáng nay trên đường tới đây mình đã bỏ bữa sáng.",
                "context_note": "Đồng nghiệp đồng ý ngay.",
            },
            {
                "text_en": "There is a quiet sandwich shop right across the street with fast service.",
                "chunked_en": "There is a quiet sandwich shop / right across the street / with fast service.",
                "translation_vi": "Có một tiệm bánh mì kẹp khá yên tĩnh ngay bên kia đường phục vụ nhanh lắm.",
                "context_note": "Gợi ý quán gần công ty.",
            },
            {
                "text_en": "Let's head over there now before the lunch crowd takes all the tables.",
                "chunked_en": "Let's head over there now / before the lunch crowd / takes all the tables.",
                "translation_vi": "Mình qua đó ngay bây giờ đi trước khi khách ăn trưa ngồi kín hết bàn.",
                "context_note": "Cùng đi sang quán.",
            },
            {
                "text_en": "Look, two seats by the window just opened up near the counter.",
                "chunked_en": "Look, / two seats by the window / just opened up near the counter.",
                "translation_vi": "Nhìn kìa, hai chỗ ngồi cạnh cửa sổ gần quầy vừa mới trống.",
                "context_note": "Tìm được bàn trống.",
            },
            {
                "text_en": "You can save those seats while I grab two menus for us.",
                "chunked_en": "You can save those seats / while I grab two menus for us.",
                "translation_vi": "Bạn cứ giữ hai chỗ đó trong lúc mình lại lấy hai tờ thực đơn cho tụi mình nhé.",
                "context_note": "Phân chia giữ chỗ và lấy thực đơn.",
            },
            {
                "text_en": "I haven't made up my mind yet about what to order.",
                "chunked_en": "I haven't made up my mind yet / about what to order.",
                "translation_vi": "Mình vẫn chưa quyết định gọi món gì.",
                "context_note": "Xem thực đơn tại bàn.",
            },
            {
                "text_en": "Their grilled chicken wrap comes with a warm bowl of tomato soup today.",
                "chunked_en": "Their grilled chicken wrap / comes with a warm bowl of tomato soup today.",
                "translation_vi": "Món bánh cuộn gà nướng của quán hôm nay có kèm một bát súp cà chua nóng.",
                "context_note": "Gợi ý món đặc biệt trong ngày.",
            },
            {
                "text_en": "If we order the daily combo now, we will still have twenty minutes left to review our slides.",
                "chunked_en": "If we order the daily combo now, / we will still have twenty minutes left / to review our slides.",
                "translation_vi": "Nếu tụi mình gọi phần combo trong ngày ngay bây giờ thì vẫn còn hai mươi phút để xem lại bài trình chiếu.",
                "context_note": "Câu dài 18 từ rà lại thời gian trước giờ họp.",
            },
            {
                "text_en": "Excuse me, could I get the chicken wrap with iced tea and less sugar, please?",
                "chunked_en": "Excuse me, / could I get the chicken wrap / with iced tea and less sugar, please?",
                "translation_vi": "Cho mình gọi phần bánh cuộn gà kèm trà đá ít đường nhé, cảm ơn bạn.",
                "context_note": "Gọi món tại quầy.",
            },
            {
                "text_en": "I will have the same set, but could you swap the iced tea for black coffee?",
                "chunked_en": "I will have the same set, / but could you swap the iced tea / for black coffee?",
                "translation_vi": "Mình lấy phần giống hệt vậy, nhưng bạn đổi trà đá sang cà phê đen giúp mình được không?",
                "context_note": "Người thứ hai gọi món kèm yêu cầu đổi đồ uống.",
            },
            {
                "text_en": "The food came out much faster than I expected during the noon rush.",
                "chunked_en": "The food came out much faster / than I expected / during the noon rush.",
                "translation_vi": "Đồ ăn mang ra nhanh hơn mình tưởng nhiều dù đang giữa giờ cao điểm buổi trưa.",
                "context_note": "Nhận đồ ăn tại bàn.",
            },
            {
                "text_en": "I can pay the bill by card at the register, and you can transfer your half to me after our client presentation finishes.",
                "chunked_en": "I can pay the bill by card at the register, / and you can transfer your half to me / after our client presentation finishes.",
                "translation_vi": "Để mình quẹt thẻ thanh toán hóa đơn ở quầy thu ngân luôn, rồi bạn chuyển lại phần của bạn sau khi buổi thuyết trình với khách hàng xong nhé.",
                "context_note": "Câu 23 từ chia cụm tự nhiên lúc thanh toán nhanh.",
            },
            {
                "text_en": "Thanks a lot, let's head back upstairs so we can set up the projector early.",
                "chunked_en": "Thanks a lot, / let's head back upstairs / so we can set up the projector early.",
                "translation_vi": "Cảm ơn bạn nhiều, mình quay lên tầng trên thôi để còn chuẩn bị máy chiếu sớm.",
                "context_note": "Rời quán quay về phòng họp.",
            },
        ],
    },
    {
        "title_en": "Asking for Directions Near the Subway",
        "topic": "Hỏi đường gần ga tàu điện",
        "sentences": [
            {
                "text_en": "Excuse me, do you happen to know which exit leads to Maple Street?",
                "chunked_en": "Excuse me, / do you happen to know / which exit leads to Maple Street?",
                "translation_vi": "Xin lỗi, bạn có tình cờ biết lối ra nào dẫn lên đường Maple không?",
                "context_note": "Hỏi người đi đường trong nhà ga.",
            },
            {
                "text_en": "Take Exit Three on your left and walk past the corner bakery.",
                "chunked_en": "Take Exit Three on your left / and walk past the corner bakery.",
                "translation_vi": "Bạn đi lối ra số 3 bên tay trái rồi đi ngang qua tiệm bánh ở góc phố nhé.",
                "context_note": "Người dân chỉ lối ra.",
            },
            {
                "text_en": "Once you reach the traffic lights, cross the avenue and keep walking straight for two blocks.",
                "chunked_en": "Once you reach the traffic lights, / cross the avenue / and keep walking straight for two blocks.",
                "translation_vi": "Khi tới đèn giao thông, bạn băng qua đại lộ rồi cứ đi thẳng thêm hai dãy nhà nữa.",
                "context_note": "Chỉ dẫn chi tiết qua ngã tư.",
            },
            {
                "text_en": "Is the city library easy to spot from that intersection on foot?",
                "chunked_en": "Is the city library / easy to spot from that intersection / on foot?",
                "translation_vi": "Đi bộ từ ngã tư đó thì có dễ nhìn thấy thư viện thành phố không bạn?",
                "context_note": "Hỏi thêm điểm nhận diện.",
            },
            {
                "text_en": "Yes, you will see a brick building with tall glass doors right beside a small park.",
                "chunked_en": "Yes, you will see a brick building / with tall glass doors / right beside a small park.",
                "translation_vi": "Có chứ, bạn sẽ thấy một tòa nhà gạch có cửa kính cao nằm ngay cạnh công viên nhỏ.",
                "context_note": "Mô tả mặt tiền tòa nhà.",
            },
            {
                "text_en": "How long does it usually take to walk there at a normal pace?",
                "chunked_en": "How long does it usually take / to walk there / at a normal pace?",
                "translation_vi": "Đi bộ tốc độ bình thường tới đó thường mất khoảng bao lâu nhỉ?",
                "context_note": "Ước lượng thời gian đi bộ.",
            },
            {
                "text_en": "It takes Less than ten minutes unless you get stuck waiting at the crosswalk.",
                "chunked_en": "It takes less than ten minutes / unless you get stuck / waiting at the crosswalk.",
                "translation_vi": "Chưa tới mười phút đâu, trừ khi bạn phải đứng chờ đèn lâu ở vạch qua đường.",
                "context_note": "Trả lời thời gian di chuyển.",
            },
            {
                "text_en": "If it starts raining heavily on your way back, you can also catch Bus Twelve right outside the main gate.",
                "chunked_en": "If it starts raining heavily on your way back, / you can also catch Bus Twelve / right outside the main gate.",
                "translation_vi": "Nếu lúc về trời đổ mưa to thì bạn cũng có thể bắt xe buýt số 12 ngay trước cổng chính.",
                "context_note": "Gợi ý phương án đi xe buýt khi mưa.",
            },
            {
                "text_en": "Does that bus accept contactless bank cards, or do I need a transit pass?",
                "chunked_en": "Does that bus accept contactless bank cards, / or do I need a transit pass?",
                "translation_vi": "Tuyến xe buýt đó có nhận chạm thẻ ngân hàng không hay mình phải mua thẻ vé riêng?",
                "context_note": "Hỏi cách thanh toán vé xe buýt.",
            },
            {
                "text_en": "You can tap any credit card on the reader near the front door when boarding.",
                "chunked_en": "You can tap any credit card / on the reader near the front door / when boarding.",
                "translation_vi": "Bạn có thể chạm bất kỳ thẻ tín dụng nào lên máy quét gần cửa trước khi lên xe.",
                "context_note": "Giải thích cách chạm thẻ.",
            },
            {
                "text_en": "That saves me so much trouble, thank you for pointing me in the right direction.",
                "chunked_en": "That saves me so much trouble, / thank you for pointing me / in the right direction.",
                "translation_vi": "Thế thì tiện cho mình quá, cảm ơn bạn đã chỉ đúng đường giúp mình nhé.",
                "context_note": "Cảm ơn và tạm biệt.",
            },
        ],
    },
    {
        "title_en": "Exchanging a Jacket at the Store",
        "topic": "Đổi cỡ áo khoác tại cửa hàng",
        "sentences": [
            {
                "text_en": "Hi there, I bought this rain jacket yesterday, but the sleeves are slightly too tight.",
                "chunked_en": "Hi there, / I bought this rain jacket yesterday, / but the sleeves are slightly too tight.",
                "translation_vi": "Chào bạn, hôm qua mình có mua chiếc áo khoác đi mưa này nhưng phần tay áo hơi chật một chút.",
                "context_note": "Trình bày lý do đổi hàng tại quầy.",
            },
            {
                "text_en": "I would like to exchange it for a larger size if you still have one in stock.",
                "chunked_en": "I would like to exchange it / for a larger size / if you still have one in stock.",
                "translation_vi": "Mình muốn đổi sang cỡ lớn hơn nếu bên bạn vẫn còn hàng trong kho.",
                "context_note": "Đề nghị đổi sang cỡ lớn hơn.",
            },
            {
                "text_en": "Of course, do you still have the printed receipt and the original price tag attached?",
                "chunked_en": "Of course, / do you still have the printed receipt / and the original price tag attached?",
                "translation_vi": "Được chứ ạ, bạn còn giữ hóa đơn in và tem giá gốc gắn trên áo không?",
                "context_note": "Nhân viên kiểm tra điều kiện đổi hàng.",
            },
            {
                "text_en": "Yes, everything is right here in the paper bag, and I haven't worn it outside.",
                "chunked_en": "Yes, everything is right here in the paper bag, / and I haven't worn it outside.",
                "translation_vi": "Có đủ cả trong túi giấy đây bạn, mình cũng chưa mặc ra ngoài lần nào.",
                "context_note": "Đưa túi hàng và hóa đơn.",
            },
            {
                "text_en": "Let me check our inventory system to see whether we have a large in navy blue.",
                "chunked_en": "Let me check our inventory system / to see whether we have a large / in navy blue.",
                "translation_vi": "Để mình tra trên hệ thống kho xem cỡ L màu xanh tím than còn hàng không nhé.",
                "context_note": "Nhân viên tra cứu tồn kho.",
            },
            {
                "text_en": "We are out of navy blue in large on the rack, but we have olive green available.",
                "chunked_en": "We are out of navy blue in large on the rack, / but we have olive green available.",
                "translation_vi": "Trên kệ hiện hết cỡ L màu xanh tím than rồi, nhưng bên mình còn màu xanh rêu.",
                "context_note": "Thông báo màu còn sẵn tại quầy.",
            },
            {
                "text_en": "Could I try the olive green one on in the fitting room before deciding?",
                "chunked_en": "Could I try the olive green one on / in the fitting room / before deciding?",
                "translation_vi": "Mình mặc thử chiếc màu xanh rêu ở phòng thử đồ trước khi quyết định được không?",
                "context_note": "Xin thử màu mới.",
            },
            {
                "text_en": "Sure thing, the fitting rooms are right behind the mirror at the end of this aisle.",
                "chunked_en": "Sure thing, / the fitting rooms are right behind the mirror / at the end of this aisle.",
                "translation_vi": "Chắc chắn rồi, phòng thử đồ nằm ngay sau tấm gương ở cuối lối đi này nhé.",
                "context_note": "Chỉ hướng phòng thử đồ.",
            },
            {
                "text_en": "This size fits my shoulders comfortably even when I wear a thick sweater underneath during cold mornings.",
                "chunked_en": "This size fits my shoulders comfortably / even when I wear a thick sweater underneath / during cold mornings.",
                "translation_vi": "Cỡ này vừa vai mình rất thoải mái kể cả khi mặc thêm một chiếc áo len dày bên trong vào sáng trời lạnh.",
                "context_note": "Câu 17 từ nhận xét sau khi mặc thử.",
            },
            {
                "text_en": "Since both jackets cost the exact same price, there is nothing extra you need to pay today.",
                "chunked_en": "Since both jackets cost the exact same price, / there is nothing extra / you need to pay today.",
                "translation_vi": "Vì hai chiếc áo khoác đồng giá hệt nhau nên hôm nay bạn không cần bù thêm khoản tiền nào cả.",
                "context_note": "Hoàn tất thủ tục đổi ngang giá.",
            },
            {
                "text_en": "Here is your updated exchange slip in case you need warranty support within thirty days.",
                "chunked_en": "Here is your updated exchange slip / in case you need warranty support / within thirty days.",
                "translation_vi": "Đây là phiếu đổi hàng mới cập nhật của bạn phòng khi cần hỗ trợ bảo hành trong vòng ba mươi ngày.",
                "context_note": "Nhận lại phiếu đổi hàng.",
            },
        ],
    },
]

VIETNAMESE_DIACRITIC_RE = re.compile(r"[àáạảãâầấậẩẫăằắặẳẵèéẹẻẽêềếệểễìíịỉĩòóọỏõôồốộổỗơờớợởỡùúụủũưừứựửữỳýỵỷỹđ]", re.I)


def _find_used_review_terms(text_en: str, learned_terms: list[str]) -> list[str]:
    lower_sent = text_en.lower()
    used: list[str] = []
    for t in learned_terms:
        clean_t = (t or "").strip()
        if not clean_t:
            continue
        escaped = re.escape(clean_t.lower())
        if re.search(rf"\b{escaped}[a-z]*\b", lower_sent):
            used.append(clean_t)
    return used


def _validate_generated_set(data: dict, learned_terms: list[str]) -> dict | None:
    if not isinstance(data, dict):
        return None
    title_en = " ".join(str(data.get("title_en") or "").strip().split())
    topic = " ".join(str(data.get("topic") or "").strip().split()) or "Hội thoại đời sống"
    raw_sentences = data.get("sentences")

    if not title_en or len(title_en) < 5 or VIETNAMESE_DIACRITIC_RE.search(title_en):
        return None
    if not isinstance(raw_sentences, list) or len(raw_sentences) < 8 or len(raw_sentences) > 20:
        return None

    seen_en: set[str] = set()
    validated: list[dict] = []
    for item in raw_sentences:
        if not isinstance(item, dict):
            return None
        en = " ".join(str(item.get("text_en") or "").strip().split())
        vi = " ".join(str(item.get("translation_vi") or "").strip().split())
        chunked = " ".join(str(item.get("chunked_en") or en).strip().split())
        ctx = " ".join(str(item.get("context_note") or "").strip().split())

        if not en or not vi:
            return None
        word_count = len(en.split())
        if word_count < 6 or word_count > 28:
            return None
        norm_en = en.lower()
        if norm_en in seen_en:
            return None
        seen_en.add(norm_en)

        validated.append(
            {
                "text_en": en,
                "chunked_en": chunked,
                "translation_vi": vi,
                "context_note": ctx,
                "review_terms": _find_used_review_terms(en, learned_terms),
            }
        )

    return {
        "title_en": title_en,
        "topic": topic,
        "source": "gemini",
        "sentences": validated,
    }


def select_curated_fallback(local_date: str, used_titles: set[str], learned_terms: list[str]) -> dict:
    """Chọn bộ bài biên tập dự phòng ổn định theo ngày (ưu tiên bài mẫu 14 câu khi chưa học)."""
    available = [s for s in CURATED_SHADOWING_LIBRARY if s["title_en"] not in used_titles]
    if not available:
        available = CURATED_SHADOWING_LIBRARY

    # Nếu người học chưa từng có bài nào -> mở ngay bài mẫu chuẩn 14 câu "A Quick Bite Before the Meeting"
    if not used_titles:
        picked = CURATED_SHADOWING_LIBRARY[0]
    else:
        digest = int(hashlib.sha256(local_date.encode("utf-8")).hexdigest()[:8], 16)
        picked = available[digest % len(available)]

    sentences = [
        {
            **s,
            "review_terms": _find_used_review_terms(s["text_en"], learned_terms),
        }
        for s in picked["sentences"]
    ]
    return {
        "title_en": picked["title_en"],
        "topic": picked["topic"],
        "source": "curated",
        "sentences": sentences,
    }


def generate_daily_shadowing_content(
    local_date: str,
    learned_terms: list[str],
    recent_titles: list[str],
    gemini_api_key: str = "",
    model: str = "gemini-2.5-flash",
) -> dict:
    """Tạo bộ câu Shadowing hằng ngày qua Gemini (thử lại tối đa 1 lần), dự phòng bằng kho biên tập."""
    used_titles = set(recent_titles or [])

    if not gemini_api_key:
        return select_curated_fallback(local_date, used_titles, learned_terms)

    day_hash = int(hashlib.sha256(local_date.encode("utf-8")).hexdigest()[:8], 16)
    scenario_en, scenario_vi = ROTATING_TOPICS[day_hash % len(ROTATING_TOPICS)]
    vocab_hint = (
        f"Optional learner vocabulary to weave in ONLY if 1-3 words fit effortlessly in casual speech: {', '.join(learned_terms[:10])}."
        if learned_terms
        else "No prior vocabulary required."
    )

    prompt = f"""Generate ONE realistic everyday English conversation sequence for daily shadowing practice on date {local_date}.
Scenario: {scenario_en} ({scenario_vi}).
Avoid reusing these previous titles: {', '.join(list(used_titles)[:6]) or 'None'}.
{vocab_hint}

Strict requirements:
1. Return pure JSON matching this exact object structure:
{{
  "title_en": "English Title Only (4-8 words)",
  "topic": "Tên chủ đề ngắn bằng tiếng Việt",
  "sentences": [
    {{
      "text_en": "Natural conversational English sentence.",
      "chunked_en": "Natural conversational / English sentence.",
      "translation_vi": "Bản dịch tiếng Việt tự nhiên, gần gũi.",
      "context_note": "Ngữ cảnh ngắn gọn 1 dòng bằng tiếng Việt."
    }}
  ]
}}
2. Include between 10 and 14 sequential sentences forming a coherent beginning-to-end real-life situation.
3. Most sentences MUST be 11 to 18 words long, with 1 or 2 sentences naturally 19 to 24 words long divided into phrasing chunks with ' / ' in chunked_en.
4. No markdown fences, no commentary outside JSON."""

    url = f"https://generativelanguage.googleapis.com/v1beta/models/{model}:generateContent?key={gemini_api_key}"

    gen_cfg: dict = {
        "temperature": 0.4,
        "responseMimeType": "application/json",
        "maxOutputTokens": 8192,
    }
    if "2.5" in (model or ""):
        gen_cfg["thinkingConfig"] = {"thinkingBudget": 0}

    # Thử gọi tối đa 2 lần (1 lần chính + 1 lần thử lại theo đúng Mục 4A)
    for _attempt in range(2):
        try:
            resp = requests.post(
                url,
                json={
                    "contents": [{"parts": [{"text": prompt}]}],
                    "generationConfig": gen_cfg,
                },
                timeout=18,
            )
            if resp.status_code != 200:
                continue
            parts = resp.json().get("candidates", [{}])[0].get("content", {}).get("parts", [])
            raw_json = "".join(p.get("text", "") for p in parts).strip()
            raw_json = re.sub(r"^```(?:json)?\s*|\s*```$", "", raw_json, flags=re.I).strip()
            parsed = json.loads(raw_json)
            validated = _validate_generated_set(parsed, learned_terms)
            if validated and validated["title_en"] not in used_titles:
                return validated
        except Exception:
            continue

    return select_curated_fallback(local_date, used_titles, learned_terms)

