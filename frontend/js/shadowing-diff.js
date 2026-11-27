// Thuật toán đối chiếu Bước 1 Shadowing — Nghe và gõ lại (Mục 4A.1 & SHAD-02)
// - Vùng đối chiếu ban đầu hiện dấu `*` đúng bằng số chữ cái/chữ số của từng từ (VD: `two` -> `***`, `three` -> `*****`).
// - Căn theo thứ tự câu mẫu: từ đúng hiện đúng vị trí; từ sai hoặc thiếu hiện dấu `*` đúng độ dài.
// - Bỏ qua khác biệt hoa/thường, dấu câu, khoảng trắng; chấp nhận dạng rút gọn tương đương (`haven't` <-> `have not`).
// - KHÔNG tạo bất kỳ hộp thống kê "n từ đúng vị trí" nào.

const CONTRACTIONS = {
  "i'm": ['i', 'am'],
  "you're": ['you', 'are'],
  "we're": ['we', 'are'],
  "they're": ['they', 'are'],
  "he's": ['he', 'is'],
  "she's": ['she', 'is'],
  "it's": ['it', 'is'],
  "that's": ['that', 'is'],
  "there's": ['there', 'is'],
  "what's": ['what', 'is'],
  "let's": ['let', 'us'],
  "don't": ['do', 'not'],
  "doesn't": ['does', 'not'],
  "didn't": ['did', 'not'],
  "haven't": ['have', 'not'],
  "hasn't": ['has', 'not'],
  "hadn't": ['had', 'not'],
  "won't": ['will', 'not'],
  "wouldn't": ['would', 'not'],
  "can't": ['can', 'not'],
  "cannot": ['can', 'not'],
  "couldn't": ['could', 'not'],
  "shouldn't": ['should', 'not'],
  "isn't": ['is', 'not'],
  "aren't": ['are', 'not'],
  "wasn't": ['was', 'not'],
  "weren't": ['were', 'not'],
  "i've": ['i', 'have'],
  "you've": ['you', 'have'],
  "we've": ['we', 'have'],
  "i'll": ['i', 'will'],
  "you'll": ['you', 'will'],
  "we'll": ['we', 'will'],
  "i'd": ['i', 'would'],
  "you'd": ['you', 'would']
};

function cleanApos(str) {
  return (str || '').replace(/[’‘`]/g, "'");
}

function normWordKey(raw) {
  return cleanApos(raw).toLowerCase().replace(/[^a-z0-9']/g, '').replace(/^'+|'+$/g, '');
}

export function maskWordAsterisks(displayWord) {
  // Đếm đúng số chữ cái hoặc chữ số trong từ (VD: "two" -> "***", "three" -> "*****", "haven't" -> "******")
  const alnumCount = (cleanApos(displayWord).match(/[A-Za-z0-9]/g) || []).length;
  return '*'.repeat(Math.max(1, alnumCount));
}

export function parseReferenceWords(sentenceEn) {
  const rawParts = (sentenceEn || '').trim().split(/\s+/).filter(Boolean);
  return rawParts.map((raw, idx) => {
    const stripped = raw.replace(/^[^A-Za-z0-9]+|[^A-Za-z0-9']+$/g, '') || raw;
    const key = normWordKey(stripped);
    const expanded = CONTRACTIONS[key] || [key.replace(/'/g, '')];
    return {
      index: idx,
      display: stripped,
      raw,
      key,
      expanded,
      mask: maskWordAsterisks(stripped)
    };
  });
}

function expandTypedTokens(typedText) {
  const cleaned = cleanApos(typedText || '').toLowerCase();
  const rawTokens = cleaned.match(/[a-z0-9]+(?:'[a-z0-9]+)?/g) || [];
  const atoms = [];
  for (const tok of rawTokens) {
    if (CONTRACTIONS[tok]) {
      atoms.push(...CONTRACTIONS[tok]);
    } else {
      atoms.push(tok.replace(/'/g, ''));
    }
  }
  return atoms;
}

/**
 * Trả về mảng trạng thái từng từ của câu mẫu:
 * - Khi chưa bấm Kiểm tra (`checked = false`): chỉ các từ đã mở bởi `revealedIndices` hiện chữ, còn lại hiện dấu `*`.
 * - Khi bấm Kiểm tra (`checked = true`): căn chỉnh LCS trên dãy từ nguyên tử (hỗ trợ cả viết tắt như haven't === have not).
 */
export function buildShadowingMaskView(sentenceEn, typedText, revealedIndices = new Set(), checked = false) {
  const refWords = parseReferenceWords(sentenceEn);
  if (!checked) {
    return {
      allMatched: false,
      tokens: refWords.map(rw => ({
        index: rw.index,
        matched: revealedIndices.has(rw.index),
        hinted: revealedIndices.has(rw.index),
        text: revealedIndices.has(rw.index) ? rw.display : rw.mask
      }))
    };
  }

  // Xây dãy nguyên tử của câu mẫu (mỗi nguyên tử gắn với refWord index)
  const refAtoms = [];
  for (const rw of refWords) {
    for (const part of rw.expanded) {
      refAtoms.push({ wordIndex: rw.index, val: part });
    }
  }

  const hypAtoms = expandTypedTokens(typedText);
  const n = refAtoms.length;
  const m = hypAtoms.length;

  // Quy hoạch động LCS giữ đúng thứ tự câu mẫu
  const dp = Array.from({ length: n + 1 }, () => new Uint16Array(m + 1));
  for (let i = n - 1; i >= 0; i--) {
    for (let j = m - 1; j >= 0; j--) {
      if (refAtoms[i].val === hypAtoms[j]) {
        dp[i][j] = dp[i + 1][j + 1] + 1;
      } else {
        dp[i][j] = Math.max(dp[i + 1][j], dp[i][j + 1]);
      }
    }
  }

  const matchedAtomIndices = new Set();
  let i = 0;
  let j = 0;
  while (i < n && j < m) {
    if (refAtoms[i].val === hypAtoms[j]) {
      matchedAtomIndices.add(i);
      i++;
      j++;
    } else if (dp[i + 1][j] >= dp[i][j + 1]) {
      i++;
    } else {
      j++;
    }
  }

  // Một từ gốc được coi là khớp khi TẤT CẢ các phần nguyên tử của nó đều khớp đúng thứ tự
  const atomGroupByWord = new Map();
  refAtoms.forEach((at, atomIdx) => {
    if (!atomGroupByWord.has(at.wordIndex)) atomGroupByWord.set(at.wordIndex, []);
    atomGroupByWord.get(at.wordIndex).push(matchedAtomIndices.has(atomIdx));
  });

  let allMatched = refWords.length > 0;
  const tokens = refWords.map(rw => {
    const flags = atomGroupByWord.get(rw.index) || [false];
    const isMatchedByTyping = flags.every(Boolean);
    if (!isMatchedByTyping) allMatched = false;
    const visible = isMatchedByTyping || revealedIndices.has(rw.index);
    return {
      index: rw.index,
      matched: isMatchedByTyping,
      hinted: !isMatchedByTyping && revealedIndices.has(rw.index),
      text: visible ? rw.display : rw.mask
    };
  });

  return { allMatched, tokens };
}

