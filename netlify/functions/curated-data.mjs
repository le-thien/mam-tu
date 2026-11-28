// Thư viện Shadowing biên tập dự phòng & Bộ tách ứng viên từ vựng độc lập cho Netlify Functions

export const ROTATING_TOPICS = [
  ['Grabbing a quick bite with a coworker before an afternoon meeting', 'Ăn nhanh trước giờ họp'],
  ['Asking a local for directions to the train station and ticket counter', 'Hỏi đường ra ga tàu'],
  ['Exchanging a jacket for a different size at a clothing store', 'Đổi cỡ áo khoác tại cửa hàng'],
  ['Calling a dental clinic to reschedule a routine checkup', 'Đặt lại lịch khám răng']
];

export const CURATED_SHADOWING_LIBRARY = [
  {
    title_en: 'A Quick Bite Before the Meeting',
    topic: 'Ăn nhanh trước giờ họp',
    sentences: [
      {
        text_en: "Why don't we grab a quick bite before the meeting starts?",
        chunked_en: "Why don't we grab a quick bite / before the meeting starts?",
        translation_vi: 'Hay mình ăn nhanh chút gì trước khi cuộc họp bắt đầu nhé?',
        context_note: 'Rủ đồng nghiệp đi ăn trưa nhanh ở sảnh văn phòng.'
      },
      {
        text_en: 'That sounds great because I skipped breakfast on my way here this morning.',
        chunked_en: 'That sounds great / because I skipped breakfast / on my way here this morning.',
        translation_vi: 'Nghe hợp lý đấy vì sáng nay trên đường tới đây mình đã bỏ bữa sáng.',
        context_note: 'Đồng nghiệp đồng ý ngay.'
      },
      {
        text_en: 'There is a quiet sandwich shop right across the street with fast service.',
        chunked_en: 'There is a quiet sandwich shop / right across the street / with fast service.',
        translation_vi: 'Có một tiệm bánh mì kẹp khá yên tĩnh ngay bên kia đường phục vụ nhanh lắm.',
        context_note: 'Gợi ý quán gần công ty.'
      },
      {
        text_en: "Let's head over there now before the lunch crowd takes all the tables.",
        chunked_en: "Let's head over there now / before the lunch crowd / takes all the tables.",
        translation_vi: 'Mình qua đó ngay bây giờ đi trước khi khách ăn trưa ngồi kín hết bàn.',
        context_note: 'Cùng đi sang quán.'
      },
      {
        text_en: 'Look, two seats by the window just opened up near the counter.',
        chunked_en: 'Look, / two seats by the window / just opened up near the counter.',
        translation_vi: 'Nhìn kìa, hai chỗ ngồi cạnh cửa sổ gần quầy vừa mới trống.',
        context_note: 'Tìm được bàn trống.'
      },
      {
        text_en: 'You can save those seats while I grab two menus for us.',
        chunked_en: 'You can save those seats / while I grab two menus for us.',
        translation_vi: 'Bạn cứ giữ hai chỗ đó trong lúc mình lại lấy hai tờ thực đơn cho tụi mình nhé.',
        context_note: 'Phân chia giữ chỗ và lấy thực đơn.'
      },
      {
        text_en: "I haven't made up my mind yet about what to order.",
        chunked_en: "I haven't made up my mind yet / about what to order.",
        translation_vi: 'Mình vẫn chưa quyết định gọi món gì.',
        context_note: 'Xem thực đơn tại bàn.'
      },
      {
        text_en: 'Their grilled chicken wrap comes with a warm bowl of tomato soup today.',
        chunked_en: 'Their grilled chicken wrap / comes with a warm bowl of tomato soup today.',
        translation_vi: 'Món bánh cuộn gà nướng của quán hôm nay có kèm một bát súp cà chua nóng.',
        context_note: 'Gợi ý món đặc biệt trong ngày.'
      },
      {
        text_en: 'If we order the daily combo now, we will still have twenty minutes left to review our slides.',
        chunked_en: 'If we order the daily combo now, / we will still have twenty minutes left / to review our slides.',
        translation_vi: 'Nếu tụi mình gọi phần combo trong ngày ngay bây giờ thì vẫn còn hai mươi phút để xem lại bài trình chiếu.',
        context_note: 'Câu dài 18 từ rà lại thời gian trước giờ họp.'
      },
      {
        text_en: 'Excuse me, could I get the chicken wrap with iced tea and less sugar, please?',
        chunked_en: 'Excuse me, / could I get the chicken wrap / with iced tea and less sugar, please?',
        translation_vi: 'Cho mình gọi phần bánh cuộn gà kèm trà đá ít đường nhé, cảm ơn bạn.',
        context_note: 'Gọi món tại quầy.'
      },
      {
        text_en: 'I will have the same set, but could you swap the iced tea for black coffee?',
        chunked_en: 'I will have the same set, / but could you swap the iced tea / for black coffee?',
        translation_vi: 'Mình lấy phần giống hệt vậy, nhưng bạn đổi trà đá sang cà phê đen giúp mình được không?',
        context_note: 'Người thứ hai gọi món kèm yêu cầu đổi đồ uống.'
      },
      {
        text_en: 'The food came out much faster than I expected during the noon rush.',
        chunked_en: 'The food came out much faster / than I expected / during the noon rush.',
        translation_vi: 'Đồ ăn mang ra nhanh hơn mình tưởng nhiều dù đang giữa giờ cao điểm buổi trưa.',
        context_note: 'Nhận đồ ăn tại bàn.'
      },
      {
        text_en: 'I can pay the bill by card at the register, and you can transfer your half to me after our client presentation finishes.',
        chunked_en: 'I can pay the bill by card at the register, / and you can transfer your half to me / after our client presentation finishes.',
        translation_vi: 'Để mình quẹt thẻ thanh toán hóa đơn ở quầy thu ngân luôn, rồi bạn chuyển lại phần của bạn sau khi buổi thuyết trình với khách hàng xong nhé.',
        context_note: 'Câu 23 từ chia cụm tự nhiên lúc thanh toán nhanh.'
      },
      {
        text_en: "Thanks a lot, let's head back upstairs so we can set up the projector early.",
        chunked_en: "Thanks a lot, / let's head back upstairs / so we can set up the projector early.",
        translation_vi: 'Cảm ơn bạn nhiều, mình quay lên tầng trên thôi để còn chuẩn bị máy chiếu sớm.',
        context_note: 'Rời quán quay về phòng họp.'
      }
    ]
  },
  {
    title_en: 'Asking for Directions Near the Subway',
    topic: 'Hỏi đường gần ga tàu điện',
    sentences: [
      {
        text_en: 'Excuse me, do you happen to know which exit leads to Maple Street?',
        chunked_en: 'Excuse me, / do you happen to know / which exit leads to Maple Street?',
        translation_vi: 'Xin lỗi, bạn có tình cờ biết lối ra nào dẫn lên đường Maple không?',
        context_note: 'Hỏi người đi đường trong nhà ga.'
      },
      {
        text_en: 'Take Exit Three on your left and walk past the corner bakery.',
        chunked_en: 'Take Exit Three on your left / and walk past the corner bakery.',
        translation_vi: 'Bạn đi lối ra số 3 bên tay trái rồi đi ngang qua tiệm bánh ở góc phố nhé.',
        context_note: 'Người dân chỉ lối ra.'
      },
      {
        text_en: 'Once you reach the traffic lights, cross the avenue and keep walking straight for two blocks.',
        chunked_en: 'Once you reach the traffic lights, / cross the avenue / and keep walking straight for two blocks.',
        translation_vi: 'Khi tới đèn giao thông, bạn băng qua đại lộ rồi cứ đi thẳng thêm hai dãy nhà nữa.',
        context_note: 'Chỉ dẫn chi tiết qua ngã tư.'
      },
      {
        text_en: 'Is the city library easy to spot from that intersection on foot?',
        chunked_en: 'Is the city library / easy to spot from that intersection / on foot?',
        translation_vi: 'Đi bộ từ ngã tư đó thì có dễ nhìn thấy thư viện thành phố không bạn?',
        context_note: 'Hỏi thêm điểm nhận diện.'
      },
      {
        text_en: 'Yes, you will see a brick building with tall glass doors right beside a small park.',
        chunked_en: 'Yes, you will see a brick building / with tall glass doors / right beside a small park.',
        translation_vi: 'Có chứ, bạn sẽ thấy một tòa nhà gạch có cửa kính cao nằm ngay cạnh công viên nhỏ.',
        context_note: 'Mô tả mặt tiền tòa nhà.'
      },
      {
        text_en: 'How long does it usually take to walk there at a normal pace?',
        chunked_en: 'How long does it usually take / to walk there / at a normal pace?',
        translation_vi: 'Đi bộ tốc độ bình thường tới đó thường mất khoảng bao lâu nhỉ?',
        context_note: 'Ước lượng thời gian đi bộ.'
      },
      {
        text_en: 'It takes less than ten minutes unless you get stuck waiting at the crosswalk.',
        chunked_en: 'It takes less than ten minutes / unless you get stuck / waiting at the crosswalk.',
        translation_vi: 'Chưa tới mười phút đâu, trừ khi bạn phải đứng chờ đèn lâu ở vạch qua đường.',
        context_note: 'Trả lời thời gian di chuyển.'
      },
      {
        text_en: 'If it starts raining heavily on your way back, you can also catch Bus Twelve right outside the main gate.',
        chunked_en: 'If it starts raining heavily on your way back, / you can also catch Bus Twelve / right outside the main gate.',
        translation_vi: 'Nếu lúc về trời đổ mưa to thì bạn cũng có thể bắt xe buýt số 12 ngay trước cổng chính.',
        context_note: 'Gợi ý phương án đi xe buýt khi mưa.'
      },
      {
        text_en: 'Does that bus accept contactless bank cards, or do I need a transit pass?',
        chunked_en: 'Does that bus accept contactless bank cards, / or do I need a transit pass?',
        translation_vi: 'Tuyến xe buýt đó có nhận chạm thẻ ngân hàng không hay mình phải mua thẻ vé riêng?',
        context_note: 'Hỏi cách thanh toán vé xe buýt.'
      },
      {
        text_en: 'You can tap any credit card on the reader near the front door when boarding.',
        chunked_en: 'You can tap any credit card / on the reader near the front door / when boarding.',
        translation_vi: 'Bạn có thể chạm bất kỳ thẻ tín dụng nào lên máy quét gần cửa trước khi lên xe.',
        context_note: 'Giải thích cách chạm thẻ.'
      }
    ]
  }
];

const UI_NOISE_RE = /^(?:\d{1,3}\s*\/\s*\d{1,3}|(?:question|câu|cau|item|part|task)\s*#?\s*\d+(?:\s*(?:\/|of)\s*\d+)?|\d{1,2}:\d{2}(?:\s*(?:am|pm))?|\d{1,3}%|(?:back|next|previous|prev|submit|continue|skip|finish|check|hint|score|points?|time\s*left|menu|close|done|quay lại|tiếp tục|nộp bài|kiểm tra|bỏ qua|điểm))$/i;
const OPT_PREFIX_RE = /^\s*(?:[\(\[]?[A-Ha-h][\)\]\.\:]|\d{1,2}[\)\.]|[•▪▸\-–—])\s+(.+?)\s*$/;
const STEM_KW_RE = /\b(?:choose|select|pick|find|identify|which\s+of\s+the\s+following|what\s+(?:is|does)|closest\s+in\s+meaning|opposite\s+in\s+meaning|synonym|antonym|mean(?:s|ing)?|best\s+(?:completes|replaces|describes)|word|phrase|term|underlined|highlighted)\b/i;
const DOUBLE_Q_RE = /(?:["“”«»`])([A-Za-z][A-Za-z'’\-\s]{0,42}?[A-Za-z])(?:["“”«»`])/g;
const SINGLE_Q_RE = /(?:(?<!\w)['‘])([A-Za-z][A-Za-z'’\-\s]{0,42}?[A-Za-z])(?:['’](?!\w))/g;
const AFTER_MARKER_RE = /\b(?:word|phrase|term|synonym\s+(?:of|for)|antonym\s+(?:of|for)|meaning\s+of)\s+([A-Za-z][A-Za-z'\-]{1,28})\b/gi;
const VALID_PHRASE_RE = /^[A-Za-z][A-Za-z'\-]*(?:\s+[A-Za-z][A-Za-z'\-]*){0,4}$/;

const STOPWORDS = new Set([
  'a','an','the','is','am','are','was','were','be','been','being','to','of','in','on','at','by','for','with','from','into','onto',
  'as','or','and','but','nor','so','yet','if','than','then','that','this','these','those','it','its','he','she','they','we','you','i',
  'me','him','her','them','us','my','your','his','their','our','do','does','did','done','have','has','had','having','will','would',
  'can','could','shall','should','may','might','must','not','no','what','which','who','whom','whose','where','when','why','how',
  'only','just','even','also','very','too','both','all','any','some','each','every','here','there',
  'choose','select','following','correct','answer','option','options','question','questions','word','words','meaning','closest','opposite','best','sentence','blank'
]);

const DANGLING_END_WORDS = new Set([
  'a','an','the','and','or','but','nor','of','to','in','on','at','by','for','with','from','into','onto','as','than','that','only','just'
]);

const LEADING_FILLER_WORDS = new Set([
  'only','just','even','also','both','all','the','a','an','and','or','but','nor'
]);

const FIXED_BINOMIALS = new Set([
  'pros and cons','trial and error','back and forth','up and down','day and night',
  'more or less','sooner or later','give and take','black and white','safe and sound',
  'peace and quiet','law and order','step by step','side by side','face to face'
]);

function mergeWrappedLines(lines) {
  const merged = [];
  for (let i = 0; i < lines.length; i++) {
    let cur = lines[i];
    while (i + 1 < lines.length) {
      const next = lines[i + 1];
      if (OPT_PREFIX_RE.test(next) || STEM_KW_RE.test(next) || UI_NOISE_RE.test(next)) break;
      const curWords = cur.trim().split(/\s+/);
      const nextWords = next.trim().split(/\s+/);
      const lastWord = (curWords[curWords.length - 1] || '').toLowerCase().replace(/[^a-z']/g, '');
      const endsDangling = DANGLING_END_WORDS.has(lastWord);
      const looksLikeWrappedProperPhrase =
        curWords.length <= 4 &&
        nextWords.length <= 2 &&
        !/[.?!:;]$/.test(cur) &&
        /^[A-Z][a-z]+$/.test(curWords[curWords.length - 1] || '') &&
        /^[A-Z][a-z]+$/.test(nextWords[0] || '');
      if ((endsDangling || looksLikeWrappedProperPhrase) && curWords.length + nextWords.length <= 6) {
        cur = `${cur.trim()} ${next.trim()}`;
        i += 1;
      } else {
        break;
      }
    }
    merged.push(cur);
  }
  return merged;
}

function cleanCandidateToken(raw, stripLeadingFillers = false) {
  let c = (raw || '').replace(/^\s*\d{1,3}\s*\/\s*\d{1,3}\s*/, '').replace(/’/g, "'");
  c = c.trim().replace(/\s+/g, ' ').replace(/^[^A-Za-z]+|[^A-Za-z'\-]+$/g, '').trim();
  if (!c || !VALID_PHRASE_RE.test(c)) return '';
  let words = c.split(' ');
  if (stripLeadingFillers && words.length >= 2) {
    while (words.length >= 2 && LEADING_FILLER_WORDS.has(words[0].toLowerCase())) {
      words.shift();
    }
  }
  while (words.length >= 2 && DANGLING_END_WORDS.has(words[words.length - 1].toLowerCase())) {
    words.pop();
  }
  if (!words.length) return '';
  if (words.length === 1) {
    const w = words[0];
    if (w.length <= 1) return '';
    return w === w.toUpperCase() && w.length >= 2 ? w : w.toLowerCase();
  }
  return words.map(w => ((w === w.toUpperCase() && w.length >= 2) || w === 'I' ? w : w.toLowerCase())).join(' ');
}

function splitOptionSegment(body) {
  const cleanBody = body.replace(/\s*\([^)]*\d+[^)]*\)/g, '').trim();
  const rawParts = /[,;/•|]/.test(cleanBody) ? cleanBody.split(/\s*[,;/•|]\s*/) : [cleanBody];
  const parts = [];
  for (const rp of rawParts) {
    const low = rp.trim().toLowerCase().replace(/^only\s+/, '');
    if (/\s+(?:and|or)\s+/i.test(rp) && !FIXED_BINOMIALS.has(low)) {
      parts.push(...rp.split(/\s+(?:and|or)\s+/i));
    } else {
      parts.push(rp);
    }
  }
  const out = [];
  for (const p of parts) {
    const cand = cleanCandidateToken(p, true);
    if (!cand) continue;
    if (cand.split(' ').length <= 4) {
      if (!STOPWORDS.has(cand.toLowerCase())) out.push(cand);
    } else {
      for (const m of p.match(/[A-Za-z][A-Za-z'\-]+/g) || []) {
        const ml = m.toLowerCase();
        if (ml.length >= 2 && !STOPWORDS.has(ml)) out.push(ml);
      }
    }
  }
  return out;
}

function extractStemTargets(stemLines) {
  const targets = [];
  for (const line of stemLines) {
    const stripped = line.replace(/^\s*(?:question\s*)?\d{1,3}\s*(?:\/\s*\d{1,3})?[\.\:\-\)]?\s*/i, '').trim();
    if (!stripped || UI_NOISE_RE.test(stripped)) continue;
    const quoted = [...stripped.matchAll(DOUBLE_Q_RE), ...stripped.matchAll(SINGLE_Q_RE)].map(m => m[1]);
    if (quoted.length > 0) {
      for (const q of quoted) {
        const c = cleanCandidateToken(q);
        if (c && !STOPWORDS.has(c.toLowerCase())) targets.push(c);
      }
      continue;
    }
    if (!STEM_KW_RE.test(stripped) && stripped.split(/\s+/).length <= 3 && !stripped.endsWith('?')) {
      const c = cleanCandidateToken(stripped);
      if (c && !STOPWORDS.has(c.toLowerCase())) {
        targets.push(c);
        continue;
      }
    }
    for (const m of stripped.matchAll(AFTER_MARKER_RE)) {
      const c = cleanCandidateToken(m[1]);
      if (c && !STOPWORDS.has(c.toLowerCase())) targets.push(c);
    }
  }
  return targets;
}

export function extractVocabularyCandidates(rawText) {
  const initialLines = (rawText || '')
    .split(/\r?\n/)
    .map(l => l.trim())
    .filter(l => l && !UI_NOISE_RE.test(l));

  if (!initialLines.length) return { mode: 'empty', candidates: [] };
  const cleanLines = mergeWrappedLines(initialLines);

  const optionMatches = [];
  cleanLines.forEach((ln, idx) => {
    const m = ln.match(OPT_PREFIX_RE);
    if (m) optionMatches.push([idx, m[1]]);
  });

  const rawCandidates = [];
  let mode = 'unstructured';

  if (optionMatches.length >= 2) {
    mode = 'multiple_choice';
    const firstOpt = optionMatches[0][0];
    rawCandidates.push(...extractStemTargets(cleanLines.slice(0, firstOpt)));
    for (const [, optBody] of optionMatches) {
      rawCandidates.push(...splitOptionSegment(optBody));
    }
  } else {
    for (const ln of cleanLines) {
      const body = ln.replace(/^\s*\d{1,3}(?:\s*\/\s*\d{1,3})?[\.\)\-\:]?\s*/, '').trim();
      if (!body || UI_NOISE_RE.test(body)) continue;
      if (STEM_KW_RE.test(body) || body.endsWith('?')) {
        rawCandidates.push(...extractStemTargets([body]));
        continue;
      }
      const left = body.split(/\s+[\-–—:]\s+/)[0].trim();
      if ((left.includes(',') || /\s+(?:and|or)\s+/i.test(left)) && left.split(/,|\s+(?:and|or)\s+/i).every(s => s.trim().split(/\s+/).length <= 4)) {
        rawCandidates.push(...splitOptionSegment(left));
      } else if (left.split(/\s+/).length <= 5 && !/[\.\?\!]$/.test(left)) {
        const c = cleanCandidateToken(left, true);
        if (c && !STOPWORDS.has(c.toLowerCase())) rawCandidates.push(c);
      } else {
        for (const tok of body.match(/[A-Za-z][A-Za-z'\-]+/g) || []) {
          const tl = tok.toLowerCase();
          if (tl.length >= 2 && !STOPWORDS.has(tl)) rawCandidates.push(tl);
        }
      }
    }
  }

  const seen = new Set();
  const candidates = [];
  for (const item of rawCandidates) {
    const norm = item.trim().toLowerCase().replace(/\s+/g, ' ');
    if (!norm || seen.has(norm)) continue;
    seen.add(norm);
    candidates.push({ term: item, normalized_term: norm, selected: false });
  }
  return { mode, candidates };
}
