// Netlify Serverless Backend cho Mầm Từ trên https://vocab-shan.netlify.app
// Phục vụ toàn bộ /api/* cùng miền HTTPS, lưu trữ bền vững trên @netlify/blobs tách biệt theo user_id.

import crypto from 'node:crypto';
import { getStore } from '@netlify/blobs';
import {
  CURATED_SHADOWING_LIBRARY,
  ROTATING_TOPICS,
  extractVocabularyCandidates
} from './curated-data.mjs';

const SESSION_COOKIE = 'mamtu_sid';
const EMAIL_RE = /^[^@\s]+@[^@\s]+\.[^@\s]+$/;
const ENV_KEY_RE = /^[A-Za-z_][A-Za-z0-9_]{1,63}$/;
const PROTECTED_KEYS = new Set(['PORT', 'SQLITE_PATH', 'SESSION_SECRET', 'APP_ENV']);

const CONTRACTIONS = {
  "i'm": ['i', 'am'], "you're": ['you', 'are'], "we're": ['we', 'are'], "they're": ['they', 'are'],
  "he's": ['he', 'is'], "she's": ['she', 'is'], "it's": ['it', 'is'], "that's": ['that', 'is'],
  "there's": ['there', 'is'], "what's": ['what', 'is'], "let's": ['let', 'us'],
  "don't": ['do', 'not'], "doesn't": ['does', 'not'], "didn't": ['did', 'not'],
  "haven't": ['have', 'not'], "hasn't": ['has', 'not'], "hadn't": ['had', 'not'],
  "won't": ['will', 'not'], "wouldn't": ['would', 'not'], "can't": ['can', 'not'], "cannot": ['can', 'not'],
  "couldn't": ['could', 'not'], "shouldn't": ['should', 'not'], "isn't": ['is', 'not'],
  "aren't": ['are', 'not'], "wasn't": ['was', 'not'], "weren't": ['were', 'not'],
  "i've": ['i', 'have'], "you've": ['you', 'have'], "we've": ['we', 'have'],
  "i'll": ['i', 'will'], "you'll": ['you', 'will'], "we'll": ['we', 'will'],
  "i'd": ['i', 'would'], "you'd": ['you', 'would']
};

// ==================== TIỆN ÍCH CƠ BẢN & BẢO MẬT ====================

function jsonRes(status, body, extraHeaders = {}) {
  return new Response(JSON.stringify(body), {
    status,
    headers: {
      'Content-Type': 'application/json; charset=utf-8',
      'Cache-Control': 'no-store',
      'X-Content-Type-Options': 'nosniff',
      ...extraHeaders
    }
  });
}

function errRes(status, code, message) {
  return jsonRes(status, { ok: false, error: { code, message } });
}

function hashPassword(password) {
  if (!password || password.length < 6) {
    throw new Error('VALIDATION:Mật khẩu phải có ít nhất 6 ký tự.');
  }
  const salt = crypto.randomBytes(16).toString('hex');
  const dk = crypto.pbkdf2Sync(password, salt, 150000, 32, 'sha256').toString('hex');
  return `pbkdf2_sha256$150000$${salt}$${dk}`;
}

function verifyPassword(password, stored) {
  try {
    const [algo, iterStr, salt, hex] = String(stored || '').split('$');
    if (algo !== 'pbkdf2_sha256') return false;
    const dk = crypto.pbkdf2Sync(password, salt, Number(iterStr), 32, 'sha256');
    return crypto.timingSafeEqual(dk, Buffer.from(hex, 'hex'));
  } catch {
    return false;
  }
}

function localDateForTz(tz = 'Asia/Ho_Chi_Minh', dateObj = new Date()) {
  try {
    return dateObj.toLocaleDateString('sv-SE', { timeZone: tz || 'Asia/Ho_Chi_Minh' });
  } catch {
    return dateObj.toLocaleDateString('sv-SE', { timeZone: 'Asia/Ho_Chi_Minh' });
  }
}

function formatDdMmYyyy(isoDate) {
  const [y, m, d] = String(isoDate || '').split('-');
  return y && m && d ? `${d}/${m}/${y}` : isoDate;
}

function nextDayIso(isoDate) {
  const d = new Date(`${isoDate}T12:00:00Z`);
  d.setUTCDate(d.getUTCDate() + 1);
  return d.toISOString().slice(0, 10);
}

function maskSecret(val) {
  const c = String(val || '').trim();
  if (!c) return '';
  if (c.length <= 8) return '••••' + c.slice(-2);
  return `${c.slice(0, 4)}••••${c.slice(-4)}`;
}

async function getEffectiveSecrets() {
  const store = getStore('mamtu_secrets');
  const saved = (await store.get('runtime_keys', { type: 'json' })) || {};
  const envGet = k => (typeof Netlify !== 'undefined' && Netlify.env ? Netlify.env.get(k) : process.env[k]) || '';
  return {
    savedRaw: saved,
    GEMINI_API_KEY: saved.GEMINI_API_KEY || envGet('GEMINI_API_KEY'),
    GEMINI_MODEL: saved.GEMINI_OCR_MODEL || envGet('GEMINI_OCR_MODEL') || 'gemini-2.5-flash',
    AZURE_SPEECH_KEY: saved.AZURE_SPEECH_KEY || envGet('AZURE_SPEECH_KEY'),
    AZURE_SPEECH_REGION: saved.AZURE_SPEECH_REGION || envGet('AZURE_SPEECH_REGION') || 'southeastasia',
    OXFORD_APP_ID: saved.OXFORD_APP_ID || envGet('OXFORD_APP_ID'),
    OXFORD_APP_KEY: saved.OXFORD_APP_KEY || envGet('OXFORD_APP_KEY'),
    GOOGLE_CLIENT_ID: saved.GOOGLE_CLIENT_ID || envGet('GOOGLE_CLIENT_ID'),
    GOOGLE_CLIENT_SECRET: saved.GOOGLE_CLIENT_SECRET || envGet('GOOGLE_CLIENT_SECRET'),
    SESSION_SECRET: envGet('SESSION_SECRET') || 'mamtu-netlify-default-hmac-key'
  };
}

function buildCapabilities(sec) {
  const hasGemini = Boolean(sec.GEMINI_API_KEY);
  const hasOxford = Boolean(sec.OXFORD_APP_ID && sec.OXFORD_APP_KEY);
  const hasAzure = Boolean(sec.AZURE_SPEECH_KEY && sec.AZURE_SPEECH_REGION);
  const hasGoogle = Boolean(sec.GOOGLE_CLIENT_ID && sec.GOOGLE_CLIENT_SECRET);
  return {
    ocr: { configured: hasGemini, provider: hasGemini ? 'gemini_vision' : 'none' },
    dictionary: {
      provider: hasOxford ? 'oxford' : 'freedictionary_wiktionary',
      oxford_verified: hasOxford,
      attribution: hasOxford ? 'Oxford Dictionaries API' : 'Free Dictionary API / Wiktionary (CC BY-SA 3.0)'
    },
    pronunciation: {
      pronunciation_scoring: hasAzure,
      supported_locales: hasAzure ? ['en-GB', 'en-US'] : [],
      transcript_match_fallback: hasGemini,
      provider: hasAzure ? 'azure_speech' : (hasGemini ? 'gemini_stt' : 'client_stt_only')
    },
    shadowing: { gemini_enabled: hasGemini, curated_fallback: true },
    google_docs: { oauth_configured: hasGoogle }
  };
}

// ==================== LƯU TRỮ TÀI KHOẢN & DỮ LIỆU TRÊN NETLIFY BLOBS ====================

async function loadUserState(userId) {
  const store = getStore('mamtu_userdata');
  const data = await store.get(`u:${userId}`, { type: 'json' });
  return data || {
    lessons: [],
    shadowingSets: {},
    idempotency: {},
    docExports: {},
    googleToken: null
  };
}

async function saveUserState(userId, state) {
  const store = getStore('mamtu_userdata');
  await store.setJSON(`u:${userId}`, state);
}

function makeCookieHeader(sid, reqUrl, clear = false) {
  const isHttps = reqUrl.startsWith('https://');
  const sec = isHttps ? '; Secure' : '';
  if (clear) return `${SESSION_COOKIE}=; Path=/; Max-Age=0; HttpOnly; SameSite=Lax${sec}`;
  return `${SESSION_COOKIE}=${sid}; Path=/; Max-Age=2592000; HttpOnly; SameSite=Lax${sec}`;
}

async function getAuthenticatedUser(req, context, checkCsrf = false) {
  let sid = context?.cookies?.get(SESSION_COOKIE) || '';
  if (!sid) {
    const rawCookie = req.headers.get('cookie') || '';
    const m = rawCookie.match(/(?:^|;\s*)mamtu_sid=([^;]+)/);
    if (m) sid = decodeURIComponent(m[1]);
  }
  if (!sid) return null;

  const sessStore = getStore('mamtu_sessions');
  const sess = await sessStore.get(`s:${sid}`, { type: 'json' });
  if (!sess || sess.expires_at < new Date().toISOString()) return null;

  if (checkCsrf) {
    const hdr = (req.headers.get('x-csrf-token') || '').trim();
    if (!hdr || hdr !== sess.csrf_token) {
      throw new Error('CSRF:Phiên bảo mật không khớp. Vui lòng tải lại trang.');
    }
  }

  const usersStore = getStore('mamtu_learners');
  const learner = await usersStore.get(`id:${sess.user_id}`, { type: 'json' });
  if (!learner) return null;

  const uState = await loadUserState(learner.user_id);
  return {
    session_id: sid,
    csrf_token: sess.csrf_token,
    learner: {
      user_id: learner.user_id,
      email: learner.email,
      timezone: learner.timezone || 'Asia/Ho_Chi_Minh',
      preferred_accent: learner.preferred_accent || 'en-US',
      google_connected_email: uState.googleToken?.google_email || null
    }
  };
}

// ==================== TRA TỪ ĐIỂN & GEMINI ADAPTERS ====================

const HTTP_UA_HEADERS = {
  'User-Agent': 'MamTuPWA/1.1 (https://vocab-shan.netlify.app)',
  'Api-User-Agent': 'MamTuPWA/1.1 (https://vocab-shan.netlify.app)',
  Accept: 'application/json'
};

function geminiGenConfig(model, opts = {}) {
  const cfg = { ...opts };
  if (String(model || '').includes('2.5')) {
    cfg.thinkingConfig = { thinkingBudget: 0 };
  }
  return cfg;
}

const MORPH_REDIRECT_RE = /^(?:plural|singular|simple past|past participle|present participle|third-person singular|alternative (?:spelling|form)|archaic|obsolete|dated|dialectal|eye dialect|misspelling)\b/i;
const POS_PRIORITY = { noun: 1, verb: 2, adjective: 3, adverb: 4, phrase: 5, idiom: 5, proper_noun: 6 };

function guessSingularLemma(word) {
  const w = String(word || '').trim().toLowerCase();
  if (!w || w.includes(' ') || w.length <= 3) return '';
  if (w.endsWith('ies') && w.length > 4) return w.slice(0, -3) + 'y';
  if (/(?:ches|shes|xes|zes|sses)$/.test(w)) return w.slice(0, -2);
  if (w.endsWith('ves') && w.length > 4) return w.slice(0, -3) + 'f';
  if (w.endsWith('s') && !w.endsWith('ss') && !w.endsWith('us') && !w.endsWith('is')) return w.slice(0, -1);
  return '';
}

function stripHtmlTags(html) {
  return String(html || '')
    .replace(/<[^>]+>/g, ' ')
    .replace(/&nbsp;/gi, ' ')
    .replace(/&amp;/gi, '&')
    .replace(/&quot;/gi, '"')
    .replace(/&#39;|&apos;/gi, "'")
    .replace(/&lt;/gi, '<')
    .replace(/&gt;/gi, '>')
    .replace(/\s+/g, ' ')
    .trim();
}

function scoreDefQuality(defText, exCount) {
  const t = String(defText || '').trim();
  if (!t) return -999;
  let score = 0;
  if (MORPH_REDIRECT_RE.test(t)) score -= 50;
  if (t.split(/\s+/).length <= 1) score -= 25;
  else if (t.length >= 15) score += 15;
  score += Math.min(3, exCount) * 10;
  return score;
}

async function translateVi(term, pos, meaningEn, geminiKey, model) {
  const cleanTerm = String(term || '').trim();
  if (!cleanTerm) return '';
  if (geminiKey) {
    try {
      const prompt =
        `Hãy cho nghĩa tiếng Việt tự nhiên, đầy đủ, ngắn gọn kiểu từ điển (tối đa 12 từ, CHỈ trả về nghĩa tiếng Việt hoàn chỉnh, không đặt trong dấu ngoặc kép, không giải thích dài) cho mục từ tiếng Anh "${cleanTerm}"` +
        (pos ? ` (từ loại: ${pos})` : '') +
        (meaningEn && !MORPH_REDIRECT_RE.test(meaningEn) ? ` với nghĩa gốc tiếng Anh: "${meaningEn}".` : '.');
      const r = await fetch(`https://generativelanguage.googleapis.com/v1beta/models/${model}:generateContent?key=${geminiKey}`, {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({
          contents: [{ parts: [{ text: prompt }] }],
          generationConfig: geminiGenConfig(model, { temperature: 0.1, maxOutputTokens: 256 })
        })
      });
      if (r.ok) {
        const j = await r.json();
        let txt = (j.candidates?.[0]?.content?.parts || []).map(p => p.text || '').join(' ').trim();
        txt = txt.replace(/^["'“”‘’\-\•\s]+|["'“”‘’\.\s]+$/g, '').trim();
        if (txt && txt.toLowerCase() !== cleanTerm.toLowerCase()) return txt.slice(0, 160);
      }
    } catch {}
  }
  try {
    const r = await fetch(
      `https://api.mymemory.translated.net/get?q=${encodeURIComponent(cleanTerm.slice(0, 120))}&langpair=en|vi`,
      { headers: HTTP_UA_HEADERS }
    );
    if (r.ok) {
      const j = await r.json();
      const tr = (j.responseData?.translatedText || '').trim();
      const isAsciiSingleWord = /^[A-Za-z]+$/.test(tr);
      if (tr && !/mymemory/i.test(tr) && !isAsciiSingleWord && tr.toLowerCase() !== cleanTerm.toLowerCase()) {
        return tr.slice(0, 160);
      }
    }
  } catch {}
  return '';
}

async function fetchFreeDictRaw(queryTerm) {
  try {
    const r = await fetch(`https://api.dictionaryapi.dev/api/v2/entries/en/${encodeURIComponent(queryTerm)}`, {
      headers: HTTP_UA_HEADERS
    });
    if (r.ok) {
      const data = await r.json();
      if (Array.isArray(data) && data.length) return data;
    }
  } catch {}
  return null;
}

async function fetchWiktionaryRestFallback(queryTerm) {
  const candidates = [queryTerm];
  if (queryTerm.includes(' ')) {
    const titleCase = queryTerm.split(' ').map(w => w.charAt(0).toUpperCase() + w.slice(1)).join('_');
    candidates.push(titleCase, queryTerm.replace(/\s+/g, '_'));
  }
  for (const cand of candidates) {
    try {
      const r = await fetch(`https://en.wiktionary.org/api/rest_v1/page/definition/${encodeURIComponent(cand)}`, {
        headers: HTTP_UA_HEADERS
      });
      if (!r.ok) continue;
      const j = await r.json();
      const enList = j?.en;
      if (!Array.isArray(enList) || !enList.length) continue;
      const out = [];
      for (const sec of enList) {
        const pos = String(sec.partOfSpeech || '').trim().toLowerCase();
        const examples = [];
        let bestDef = '';
        let bestSc = -999;
        for (const d of sec.definitions || []) {
          const defClean = stripHtmlTags(d.definition || '');
          if (!defClean) continue;
          const dExs = [];
          for (const ex of d.examples || []) {
            const exClean = stripHtmlTags(typeof ex === 'string' ? ex : ex?.example || '');
            if (exClean && exClean.length <= 220 && !examples.includes(exClean)) {
              examples.push(exClean);
              dExs.push(exClean);
            }
          }
          const sc = scoreDefQuality(defClean, dExs.length);
          if (sc > bestSc) {
            bestSc = sc;
            bestDef = defClean;
          }
        }
        if (bestDef) {
          out.push({ term: queryTerm, pos, meaning_en: bestDef, examples: examples.slice(0, 3), _score: bestSc });
        }
      }
      if (out.length) return out;
    } catch {}
  }
  return [];
}

function extractRankedPosEntries(entries, fallbackTerm) {
  let ipaGb = '', ipaUs = '', ipaGen = '', audGb = '', audUs = '';
  const byPos = new Map();

  for (const entry of entries || []) {
    if (!ipaGen && entry.phonetic) ipaGen = String(entry.phonetic).trim();
    for (const ph of entry.phonetics || []) {
      const pt = (ph.text || '').trim();
      const pa = (ph.audio || '').trim();
      if (pt && !ipaGen) ipaGen = pt;
      if (pa) {
        const low = pa.toLowerCase();
        if ((low.includes('-uk') || low.includes('-gb') || low.includes('/uk/')) && !audGb) {
          audGb = pa;
          if (pt && !ipaGb) ipaGb = pt;
        } else if ((low.includes('-us') || low.includes('/us/')) && !audUs) {
          audUs = pa;
          if (pt && !ipaUs) ipaUs = pt;
        }
      }
    }
    for (const m of entry.meanings || []) {
      const pos = (m.partOfSpeech || '').trim().toLowerCase();
      const defs = m.definitions || [];
      let bestDef = '';
      let bestSc = -999;
      const examples = [];
      for (const d of defs) {
        const dt = (d.definition || '').trim();
        const ex = (d.example || '').trim();
        if (ex && !examples.includes(ex)) examples.push(ex);
        if (dt) {
          const sc = scoreDefQuality(dt, ex ? 1 : 0);
          if (sc > bestSc) {
            bestSc = sc;
            bestDef = dt;
          }
        }
      }
      if (!bestDef) continue;
      const prev = byPos.get(pos);
      const mergedEx = prev ? [...new Set([...prev.examples, ...examples])].slice(0, 3) : examples.slice(0, 3);
      if (!prev || bestSc > prev._score) {
        byPos.set(pos, {
          term: entry.word || fallbackTerm,
          pos,
          meaning_en: bestDef,
          examples: mergedEx,
          _score: bestSc
        });
      } else {
        prev.examples = mergedEx;
      }
    }
  }

  const posEntries = Array.from(byPos.values()).sort((a, b) => {
    if ((b._score >= 0) !== (a._score >= 0)) return b._score - a._score;
    const pa = POS_PRIORITY[a.pos] || 99;
    const pb = POS_PRIORITY[b.pos] || 99;
    if (pa !== pb) return pa - pb;
    return b._score - a._score;
  });

  return { ipaGb, ipaUs, ipaGen, audGb, audUs, posEntries };
}

async function lookupDictionary(term, sec) {
  const clean = String(term || '').trim().replace(/\s+/g, ' ');
  if (!clean) {
    return {
      term: '', pos: '', ipa_gb: '', ipa_us: '', meaning_vi: '', meaning_en: '', examples: [],
      audio_gb_url: '', audio_us_url: '', source_name: 'manual', license_note: 'Chưa có dữ liệu từ điển', word_forms: []
    };
  }

  let rawEntries = await fetchFreeDictRaw(clean.toLowerCase());
  let parsed = extractRankedPosEntries(rawEntries || [], clean);

  // Nếu từ đang ở dạng số nhiều (VD: planets, galaxies) và mục từ chỉ ghi "plural of ..." hoặc rỗng -> mượn giải nghĩa & câu ví dụ thật từ từ gốc số ít
  const singular = guessSingularLemma(clean);
  if (singular && (!parsed.posEntries.length || MORPH_REDIRECT_RE.test(parsed.posEntries[0].meaning_en) || !parsed.posEntries[0].examples.length)) {
    const singRaw = await fetchFreeDictRaw(singular);
    if (singRaw) {
      const singParsed = extractRankedPosEntries(singRaw, clean);
      if (!parsed.ipaGb && !parsed.ipaGen) {
        parsed.ipaGb = singParsed.ipaGb;
        parsed.ipaUs = singParsed.ipaUs;
        parsed.ipaGen = singParsed.ipaGen;
      }
      if (singParsed.posEntries.length && (!parsed.posEntries.length || MORPH_REDIRECT_RE.test(parsed.posEntries[0].meaning_en))) {
        parsed.posEntries = singParsed.posEntries.map(pe => ({ ...pe, term: clean }));
      } else if (parsed.posEntries.length && !parsed.posEntries[0].examples.length && singParsed.posEntries[0]?.examples?.length) {
        parsed.posEntries[0].examples = singParsed.posEntries[0].examples;
      }
    }
  }

  // Dự phòng trực tiếp qua Wiktionary REST API chính thức (hỗ trợ cả cụm danh từ riêng như Milky Way)
  if (!parsed.posEntries.length) {
    const wikEntries = await fetchWiktionaryRestFallback(clean);
    if (wikEntries.length) {
      parsed.posEntries = wikEntries;
    } else if (singular) {
      const wikSing = await fetchWiktionaryRestFallback(singular);
      if (wikSing.length) parsed.posEntries = wikSing.map(pe => ({ ...pe, term: clean }));
    }
  }

  const finalGb = parsed.ipaGb || parsed.ipaGen;
  const finalUs = parsed.ipaUs || parsed.ipaGen;
  const { audGb, audUs, posEntries } = parsed;

  if (!posEntries.length) {
    const vi = await translateVi(clean, '', '', sec.GEMINI_API_KEY, sec.GEMINI_MODEL);
    return {
      term: clean, pos: '', ipa_gb: finalGb, ipa_us: finalUs, meaning_vi: vi, meaning_en: '', examples: [],
      audio_gb_url: audGb, audio_us_url: audUs,
      source_name: vi ? 'translated_draft' : 'manual',
      license_note: vi ? 'Chưa có mục từ điển EN; nghĩa VI gợi ý tự động (có thể sửa).' : 'Chưa có dữ liệu từ điển — vui lòng bổ sung thủ công.',
      word_forms: []
    };
  }

  const primary = posEntries[0];
  const primaryVi = await translateVi(clean, primary.pos, primary.meaning_en, sec.GEMINI_API_KEY, sec.GEMINI_MODEL);
  const wordForms = [];
  for (const ex of posEntries.slice(1, 3)) {
    const exVi = (await translateVi(ex.term || clean, ex.pos, ex.meaning_en, sec.GEMINI_API_KEY, sec.GEMINI_MODEL)) || primaryVi;
    wordForms.push({
      term: ex.term || clean, pos: ex.pos, ipa_gb: finalGb, ipa_us: finalUs,
      meaning_vi: exVi, meaning_en: ex.meaning_en, examples: ex.examples,
      audio_gb_url: audGb, audio_us_url: audUs,
      source_name: 'Free Dictionary API / Wiktionary',
      license_note: 'Định nghĩa EN & IPA/Audio: Wiktionary (CC BY-SA 3.0). Nghĩa VI: dịch hỗ trợ (không phải Oxford).'
    });
  }

  return {
    term: clean, pos: primary.pos, ipa_gb: finalGb, ipa_us: finalUs,
    meaning_vi: primaryVi, meaning_en: primary.meaning_en, examples: primary.examples,
    audio_gb_url: audGb, audio_us_url: audUs,
    source_name: 'Free Dictionary API / Wiktionary',
    license_note: 'Định nghĩa EN & IPA/Audio: Wiktionary (CC BY-SA 3.0). Nghĩa VI: dịch hỗ trợ (không phải Oxford).',
    word_forms: wordForms
  };
}

function detectAndValidateImage(buf, filename = '') {
  if (!buf || buf.length === 0) throw new Error('IMG_ERR:File ảnh trống.');
  if (buf.length > 12 * 1024 * 1024) throw new Error('IMG_LARGE:Ảnh vượt quá 12 MB.');

  const lower = filename.toLowerCase();
  const headerAscii = buf.subarray(4, 16).toString('ascii').toLowerCase();
  if (lower.endsWith('.heic') || lower.endsWith('.heif') || /ftyp(heic|heix|hevc|mif1|msf1)/.test(headerAscii)) {
    throw new Error('HEIC:Định dạng HEIC chưa mở trực tiếp được. Trên iPhone hãy chụp màn hình (PNG) hoặc chọn Định dạng Tương thích nhất (JPG/PNG).');
  }
  if (buf[0] === 0x89 && buf[1] === 0x50 && buf[2] === 0x4e && buf[3] === 0x47) return 'image/png';
  if (buf[0] === 0xff && buf[1] === 0xd8) return 'image/jpeg';
  if (buf.subarray(0, 4).toString('ascii') === 'RIFF' && buf.subarray(8, 12).toString('ascii') === 'WEBP') return 'image/webp';
  throw new Error('IMG_ERR:Không mở được file ảnh (chỉ hỗ trợ PNG, JPEG, WebP hợp lệ).');
}

function expandNormalizedTokens(text) {
  const cleaned = String(text || '').toLowerCase().replace(/[’‘`]/g, "'");
  const raw = cleaned.match(/[a-z0-9]+(?:'[a-z0-9]+)?/g) || [];
  const out = [];
  for (const t of raw) {
    if (CONTRACTIONS[t]) out.push(...CONTRACTIONS[t]);
    else out.push(t.replace(/'/g, ''));
  }
  return out;
}

function computeTranscriptMatch(refText, hypText) {
  const ref = expandNormalizedTokens(refText);
  const hyp = expandNormalizedTokens(hypText);
  if (!ref.length) return { score: 0, matched: 0, total: 0 };
  if (!hyp.length) return { score: 0, matched: 0, total: ref.length };
  const n = ref.length, m = hyp.length;
  const dp = Array.from({ length: n + 1 }, () => new Uint16Array(m + 1));
  for (let i = n - 1; i >= 0; i--) {
    for (let j = m - 1; j >= 0; j--) {
      dp[i][j] = ref[i] === hyp[j] ? dp[i + 1][j + 1] + 1 : Math.max(dp[i + 1][j], dp[i][j + 1]);
    }
  }
  const matched = dp[0][0];
  return { score: Math.min(100, Math.round((matched / n) * 1000) / 10), matched, total: n };
}

async function assessSpeechServer({ audioBase64, mimeType, referenceText, locale, targetWord, clientTranscript, sec }) {
  if (!['en-GB', 'en-US'].includes(locale)) {
    throw new Error('LOCALE:Chỉ hỗ trợ giọng BE (en-GB) và AE (en-US).');
  }
  if (sec.AZURE_SPEECH_KEY && sec.AZURE_SPEECH_REGION && audioBase64) {
    const rawBuf = Buffer.from(audioBase64, 'base64');
    const pronHeader = Buffer.from(JSON.stringify({
      ReferenceText: referenceText,
      GradingSystem: 'HundredMark',
      Dimension: 'Comprehensive',
      Granularity: 'Word',
      EnableMiscue: 'True'
    })).toString('base64');
    const url = `https://${sec.AZURE_SPEECH_REGION}.stt.speech.microsoft.com/speech/recognition/conversation/cognitiveservices/v1?language=${locale}&format=detailed`;
    const r = await fetch(url, {
      method: 'POST',
      headers: {
        'Ocp-Apim-Subscription-Key': sec.AZURE_SPEECH_KEY,
        'Content-Type': mimeType || 'audio/webm; codecs=opus',
        'Pronunciation-Assessment': pronHeader,
        Accept: 'application/json'
      },
      body: rawBuf
    });
    if (r.ok) {
      const data = await r.json();
      const best = data.NBest?.[0];
      if (!best) throw new Error('INAUDIBLE:Không nghe rõ giọng đọc. Vui lòng nói rõ hơn gần micro.');
      const pa = best.PronunciationAssessment || {};
      const overall = Math.round(Number(pa.PronScore ?? best.PronScore ?? 0) * 10) / 10;
      let targetWordRes = null;
      const words = (best.Words || []).map(w => {
        const wpa = w.PronunciationAssessment || {};
        const errType = wpa.ErrorType || w.ErrorType || 'None';
        const acc = wpa.AccuracyScore ?? w.AccuracyScore;
        let item;
        if (errType === 'Omission') item = { word: w.Word, score: null, status: 'omitted' };
        else if (acc === undefined || acc === null) item = { word: w.Word, score: null, status: 'unscored' };
        else {
          const sc = Math.round(Number(acc) * 10) / 10;
          item = { word: w.Word, score: sc, status: sc >= 90 ? 'good' : (sc >= 60 ? 'fair' : 'poor') };
        }
        if (targetWord && w.Word?.toLowerCase() === targetWord.toLowerCase() && !targetWordRes) targetWordRes = item;
        return item;
      });
      return {
        score: overall,
        score_type: 'pronunciation',
        provider: 'azure_speech',
        feedback: { transcript: best.Display || '', words, target_word_result: targetWordRes, note: `Điểm phát âm chuẩn (${locale}).` }
      };
    }
  }

  if (sec.GEMINI_API_KEY && audioBase64) {
    const cleanMime = (mimeType || 'audio/webm').split(';')[0].trim();
    const r = await fetch(`https://generativelanguage.googleapis.com/v1beta/models/${sec.GEMINI_MODEL}:generateContent?key=${sec.GEMINI_API_KEY}`, {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({
        contents: [{
          parts: [
            { text: 'Transcribe spoken English audio verbatim. Output ONLY the exact spoken words, or empty string if silent/inaudible.' },
            { inline_data: { mime_type: cleanMime, data: audioBase64 } }
          ]
        }],
        generationConfig: geminiGenConfig(sec.GEMINI_MODEL, { temperature: 0, maxOutputTokens: 1024 })
      })
    });
    if (r.ok) {
      const j = await r.json();
      const tr = (j.candidates?.[0]?.content?.parts || []).map(p => p.text || '').join(' ').trim();
      if (!tr) throw new Error('INAUDIBLE:Không nghe rõ giọng nói trong bản thu. Vui lòng thử lại.');
      const m = computeTranscriptMatch(referenceText, tr);
      return {
        score: m.score,
        score_type: 'transcript_match',
        provider: 'gemini_audio_stt',
        feedback: {
          transcript: tr,
          words: [],
          note: 'Kết quả là % khớp văn bản (chép lời qua Gemini). Muốn chấm phát âm từng từ 0–100 cho BE/AE, hãy nhập thêm AZURE_SPEECH_KEY trong mục Đồng bộ.'
        }
      };
    }
  }

  if (clientTranscript && clientTranscript.trim()) {
    const m = computeTranscriptMatch(referenceText, clientTranscript);
    return {
      score: m.score,
      score_type: 'transcript_match',
      provider: 'browser_stt',
      feedback: {
        transcript: clientTranscript.trim(),
        words: [],
        note: 'Kết quả là % khớp văn bản từ nhận dạng chữ trình duyệt.'
      }
    };
  }

  throw new Error('NO_SPEECH_PROVIDER:Chưa cấu hình khóa Gemini hoặc Azure Speech trong mục Đồng bộ để chấm giọng đọc.');
}

async function generateShadowingForDate(localDate, learnedTerms, usedTitles, sec) {
  const findReviewTerms = en => learnedTerms.filter(t => t && new RegExp(`\\b${t.replace(/[.*+?^${}()|[\]\\]/g, '\\$&')}[a-z]*\\b`, 'i').test(en));

  if (sec.GEMINI_API_KEY) {
    const idx = Math.abs(localDate.split('').reduce((a, c) => a * 31 + c.charCodeAt(0), 0)) % ROTATING_TOPICS.length;
    const [scEn, scVi] = ROTATING_TOPICS[idx];
    const prompt = `Generate ONE realistic everyday English conversation sequence for daily shadowing on ${localDate}. Scenario: ${scEn} (${scVi}). Return pure JSON: {"title_en":"English Title","topic":"Chủ đề tiếng Việt","sentences":[{"text_en":"...","chunked_en":"... / ...","translation_vi":"...","context_note":"..."}]}. Include 10 to 14 sequential sentences (mostly 11-18 words, 1-2 sentences 19-24 words).`;
    for (let attempt = 0; attempt < 2; attempt++) {
      try {
        const r = await fetch(`https://generativelanguage.googleapis.com/v1beta/models/${sec.GEMINI_MODEL}:generateContent?key=${sec.GEMINI_API_KEY}`, {
          method: 'POST',
          headers: { 'Content-Type': 'application/json' },
          body: JSON.stringify({
            contents: [{ parts: [{ text: prompt }] }],
            generationConfig: geminiGenConfig(sec.GEMINI_MODEL, { temperature: 0.4, responseMimeType: 'application/json', maxOutputTokens: 8192 })
          })
        });
        if (!r.ok) continue;
        const j = await r.json();
        const txt = (j.candidates?.[0]?.content?.parts || []).map(p => p.text || '').join('').trim().replace(/^```json\s*|\s*```$/gi, '');
        const parsed = JSON.parse(txt);
        if (parsed?.title_en && Array.isArray(parsed.sentences) && parsed.sentences.length >= 8) {
          return {
            title_en: parsed.title_en.trim(),
            topic: (parsed.topic || scVi).trim(),
            source: 'gemini',
            sentences: parsed.sentences.map(s => ({
              text_en: s.text_en.trim(),
              chunked_en: (s.chunked_en || s.text_en).trim(),
              translation_vi: s.translation_vi.trim(),
              context_note: (s.context_note || '').trim(),
              review_terms: findReviewTerms(s.text_en)
            }))
          };
        }
      } catch {}
    }
  }

  const picked = !usedTitles.length
    ? CURATED_SHADOWING_LIBRARY[0]
    : CURATED_SHADOWING_LIBRARY[localDate.charCodeAt(localDate.length - 1) % CURATED_SHADOWING_LIBRARY.length];

  return {
    title_en: picked.title_en,
    topic: picked.topic,
    source: 'curated',
    sentences: picked.sentences.map(s => ({ ...s, review_terms: findReviewTerms(s.text_en) }))
  };
}

function serializeShadowingSet(setObj) {
  const spokenCompleted = setObj.sentences.filter(s => (s.attempts || []).length > 0).length;
  return {
    id: setObj.id,
    local_date: setObj.local_date,
    display_date: formatDdMmYyyy(setObj.local_date),
    title_en: setObj.title_en,
    topic: setObj.topic,
    source: setObj.source,
    total_sentences: setObj.sentences.length,
    spoken_completed_count: spokenCompleted,
    sentences: setObj.sentences.map(s => {
      const atts = s.attempts || [];
      const latest = atts[0] || null;
      const pronScores = atts.filter(a => a.score_type === 'pronunciation').map(a => a.score);
      const trScores = atts.filter(a => a.score_type === 'transcript_match').map(a => a.score);
      return {
        id: s.id,
        position: s.position,
        text_en: s.text_en,
        chunked_en: s.chunked_en,
        translation_vi: s.translation_vi,
        context_note: s.context_note,
        review_terms: s.answer_revealed ? (s.review_terms || []) : [],
        typing_status: s.typing_status || 'untested',
        answer_revealed: Boolean(s.answer_revealed),
        spoken_done: atts.length > 0,
        latest_attempt: latest,
        best_pronunciation_score: pronScores.length ? Math.max(...pronScores) : null,
        best_transcript_match_score: trScores.length ? Math.max(...trScores) : null
      };
    })
  };
}

// ==================== HANDLER CHÍNH ====================

export default async (req, context) => {
  const url = new URL(req.url);
  const path = url.pathname;
  const method = req.method.toUpperCase();

  try {
    const sec = await getEffectiveSecrets();
    const capabilities = buildCapabilities(sec);

    if (method === 'GET' && path === '/api/health') {
      return jsonRes(200, { ok: true, capabilities });
    }

    if (method === 'GET' && path === '/api/google/oauth/callback') {
      const code = url.searchParams.get('code') || '';
      const stateStr = url.searchParams.get('state') || '';
      if (!code || !stateStr.includes('.')) {
        return Response.redirect(new URL('/?google_oauth=cancelled', url.origin), 302);
      }
      const [uidPart, sigPart] = stateStr.split('.', 2);
      const expected = crypto.createHmac('sha256', sec.SESSION_SECRET).update(uidPart).digest('hex').slice(0, 24);
      if (sigPart !== expected) {
        return Response.redirect(new URL('/?google_oauth=error', url.origin), 302);
      }
      const redirectUri = `${url.origin}/api/google/oauth/callback`;
      const tokRes = await fetch('https://oauth2.googleapis.com/token', {
        method: 'POST',
        headers: { 'Content-Type': 'application/x-www-form-urlencoded' },
        body: new URLSearchParams({
          code,
          client_id: sec.GOOGLE_CLIENT_ID,
          client_secret: sec.GOOGLE_CLIENT_SECRET,
          redirect_uri: redirectUri,
          grant_type: 'authorization_code'
        })
      });
      if (!tokRes.ok) return Response.redirect(new URL('/?google_oauth=error', url.origin), 302);
      const tokJson = await tokRes.json();
      const uInfo = await fetch('https://www.googleapis.com/oauth2/v3/userinfo', {
        headers: { Authorization: `Bearer ${tokJson.access_token}` }
      }).then(r => (r.ok ? r.json() : {})).catch(() => ({}));
      const uSt = await loadUserState(uidPart);
      uSt.googleToken = {
        google_email: uInfo.email || 'Google Account',
        access_token: tokJson.access_token,
        refresh_token: tokJson.refresh_token || uSt.googleToken?.refresh_token || null,
        expires_at: new Date(Date.now() + Number(tokJson.expires_in || 3500) * 1000).toISOString()
      };
      await saveUserState(uidPart, uSt);
      return Response.redirect(new URL('/?google_oauth=connected', url.origin), 302);
    }

    if (method === 'GET' && path === '/api/auth/session') {
      const auth = await getAuthenticatedUser(req, context, false);
      return jsonRes(200, {
        ok: true,
        authenticated: Boolean(auth),
        learner: auth ? auth.learner : null,
        csrf_token: auth ? auth.csrf_token : null,
        capabilities,
        server_time: new Date().toISOString()
      });
    }

    if (method === 'POST' && path === '/api/auth/register') {
      const body = await req.json();
      const email = String(body.email || '').trim().toLowerCase();
      if (!EMAIL_RE.test(email)) return errRes(400, 'INVALID_EMAIL', 'Email không hợp lệ.');

      const usersStore = getStore('mamtu_learners');
      const existing = await usersStore.get(`email:${email}`, { type: 'json' });
      if (existing) return errRes(400, 'EMAIL_EXISTS', 'Email này đã được đăng ký. Hãy bấm sang tab Đăng nhập.');

      const pwHash = hashPassword(String(body.password || ''));
      const userId = crypto.randomUUID();
      const now = new Date().toISOString();
      const learnerDoc = {
        user_id: userId,
        email,
        password_hash: pwHash,
        timezone: String(body.timezone || 'Asia/Ho_Chi_Minh').trim(),
        preferred_accent: 'en-US',
        created_at: now,
        updated_at: now
      };
      await usersStore.setJSON(`email:${email}`, { user_id: userId });
      await usersStore.setJSON(`id:${userId}`, learnerDoc);

      const sid = crypto.randomBytes(24).toString('base64url');
      const csrf = crypto.randomBytes(18).toString('base64url');
      const exp = new Date(Date.now() + 30 * 86400 * 1000).toISOString();
      await getStore('mamtu_sessions').setJSON(`s:${sid}`, { user_id: userId, csrf_token: csrf, expires_at: exp });

      return jsonRes(201, {
        ok: true,
        learner: {
          user_id: userId,
          email,
          timezone: learnerDoc.timezone,
          preferred_accent: 'en-US',
          google_connected_email: null
        },
        csrf_token: csrf,
        capabilities
      }, { 'Set-Cookie': makeCookieHeader(sid, req.url) });
    }

    if (method === 'POST' && path === '/api/auth/login') {
      const body = await req.json();
      const email = String(body.email || '').trim().toLowerCase();
      const usersStore = getStore('mamtu_learners');
      const mapDoc = await usersStore.get(`email:${email}`, { type: 'json' });
      if (!mapDoc) return errRes(401, 'INVALID_CREDENTIALS', 'Chưa có tài khoản này (nếu lần đầu dùng trên web, hãy bấm Tạo tài khoản).');

      const learnerDoc = await usersStore.get(`id:${mapDoc.user_id}`, { type: 'json' });
      if (!learnerDoc || !verifyPassword(String(body.password || ''), learnerDoc.password_hash)) {
        return errRes(401, 'INVALID_CREDENTIALS', 'Email hoặc mật khẩu không đúng.');
      }

      const sid = crypto.randomBytes(24).toString('base64url');
      const csrf = crypto.randomBytes(18).toString('base64url');
      const exp = new Date(Date.now() + 30 * 86400 * 1000).toISOString();
      await getStore('mamtu_sessions').setJSON(`s:${sid}`, { user_id: learnerDoc.user_id, csrf_token: csrf, expires_at: exp });
      const uState = await loadUserState(learnerDoc.user_id);

      return jsonRes(200, {
        ok: true,
        learner: {
          user_id: learnerDoc.user_id,
          email: learnerDoc.email,
          timezone: learnerDoc.timezone || 'Asia/Ho_Chi_Minh',
          preferred_accent: learnerDoc.preferred_accent || 'en-US',
          google_connected_email: uState.googleToken?.google_email || null
        },
        csrf_token: csrf,
        capabilities
      }, { 'Set-Cookie': makeCookieHeader(sid, req.url) });
    }

    if (method === 'POST' && path === '/api/auth/logout') {
      const auth = await getAuthenticatedUser(req, context, false);
      if (auth?.session_id) {
        await getStore('mamtu_sessions').delete(`s:${auth.session_id}`);
      }
      return jsonRes(200, { ok: true }, { 'Set-Cookie': makeCookieHeader('', req.url, true) });
    }

    // Các đường dẫn dưới đây bắt buộc đã đăng nhập
    const auth = await getAuthenticatedUser(req, context, method !== 'GET');
    if (!auth) return errRes(401, 'UNAUTHORIZED', 'Vui lòng đăng nhập để đồng bộ dữ liệu.');
    const uid = auth.learner.user_id;

    if (method === 'GET' && path === '/api/settings/api-keys') {
      const summary = [
        { key_name: 'GEMINI_API_KEY', configured: Boolean(sec.GEMINI_API_KEY), masked: sec.GEMINI_API_KEY ? maskSecret(sec.GEMINI_API_KEY) : 'Chưa nhập' }
      ];
      if (sec.AZURE_SPEECH_KEY) summary.push({ key_name: 'AZURE_SPEECH_KEY', configured: true, masked: maskSecret(sec.AZURE_SPEECH_KEY) });
      for (const [k, v] of Object.entries(sec.savedRaw || {})) {
        if (!['GEMINI_API_KEY', 'AZURE_SPEECH_KEY', 'AZURE_SPEECH_REGION'].includes(k) && v) {
          summary.push({ key_name: k, configured: true, masked: maskSecret(v) });
        }
      }
      return jsonRes(200, { ok: true, keys: summary, azure_region: sec.AZURE_SPEECH_REGION, capabilities });
    }

    if (method === 'POST' && path === '/api/settings/api-keys') {
      const body = await req.json();
      const keyName = String(body.key_name || '').trim().toUpperCase();
      const keyValue = String(body.key_value || '').trim();
      if (!ENV_KEY_RE.test(keyName) || PROTECTED_KEYS.has(keyName)) {
        return errRes(400, 'INVALID_KEY_NAME', 'Tên khóa API không hợp lệ.');
      }
      const store = getStore('mamtu_secrets');
      const current = (await store.get('runtime_keys', { type: 'json' })) || {};
      if (keyValue) current[keyName] = keyValue;
      else delete current[keyName];

      if (body.extra_fields && typeof body.extra_fields === 'object') {
        for (const [ek, ev] of Object.entries(body.extra_fields)) {
          const up = ek.trim().toUpperCase();
          if (ENV_KEY_RE.test(up) && !PROTECTED_KEYS.has(up)) current[up] = String(ev || '').trim();
        }
      }
      await store.setJSON('runtime_keys', current);
      const freshSec = await getEffectiveSecrets();
      const summary = [
        { key_name: 'GEMINI_API_KEY', configured: Boolean(freshSec.GEMINI_API_KEY), masked: freshSec.GEMINI_API_KEY ? maskSecret(freshSec.GEMINI_API_KEY) : 'Chưa nhập' }
      ];
      for (const [k, v] of Object.entries(current)) {
        if (k !== 'GEMINI_API_KEY' && v) summary.push({ key_name: k, configured: true, masked: maskSecret(v) });
      }
      return jsonRes(200, { ok: true, keys: summary, azure_region: freshSec.AZURE_SPEECH_REGION, capabilities: buildCapabilities(freshSec) });
    }

    if (method === 'POST' && path === '/api/learner/preferences') {
      const body = await req.json();
      const usersStore = getStore('mamtu_learners');
      const doc = await usersStore.get(`id:${uid}`, { type: 'json' });
      if (['en-GB', 'en-US'].includes(body.preferred_accent)) doc.preferred_accent = body.preferred_accent;
      if (body.timezone) doc.timezone = String(body.timezone).trim();
      doc.updated_at = new Date().toISOString();
      await usersStore.setJSON(`id:${uid}`, doc);
      return jsonRes(200, { ok: true, learner: { ...auth.learner, preferred_accent: doc.preferred_accent, timezone: doc.timezone } });
    }

    if (method === 'POST' && path === '/api/ocr/extract') {
      if (!sec.GEMINI_API_KEY) {
        return errRes(503, 'OCR_PROVIDER_NOT_CONFIGURED', 'Chưa có khóa Gemini API. Hãy sang tab Đồng bộ → bấm Nhập khóa API để dán khóa Gemini.');
      }
      const body = await req.json();
      let b64 = String(body.image_base64 || '').trim();
      if (b64.startsWith('data:') && b64.includes(',')) b64 = b64.split(',', 2)[1];
      const buf = Buffer.from(b64, 'base64');
      const mime = detectAndValidateImage(buf, String(body.filename || ''));

      const gRes = await fetch(`https://generativelanguage.googleapis.com/v1beta/models/${sec.GEMINI_MODEL}:generateContent?key=${sec.GEMINI_API_KEY}`, {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({
          contents: [{
            parts: [
              {
                text: 'Extract ALL visible text from this image verbatim in reading order (top to bottom, left to right). If a single button, card, or multiple-choice option wraps across two lines inside the same visual box, join that option onto one line separated by a space; keep separate options, stems, and headings on separate lines. Do not translate, summarize, or add code fences.'
              },
              { inline_data: { mime_type: mime, data: b64 } }
            ]
          }],
          generationConfig: geminiGenConfig(sec.GEMINI_MODEL, { temperature: 0, maxOutputTokens: 4096 })
        })
      });
      if (!gRes.ok) return errRes(502, 'OCR_PROVIDER_ERROR', `Dịch vụ Gemini OCR trả về mã lỗi ${gRes.status}. Vui lòng kiểm tra khóa API.`);
      const gJson = await gRes.json();
      const rawText = (gJson.candidates?.[0]?.content?.parts || []).map(p => p.text || '').join('\n').trim();
      const extracted = extractVocabularyCandidates(rawText);
      return jsonRes(200, {
        ok: true,
        raw_ocr_text: rawText,
        image_size: { width: 0, height: 0 },
        extraction_mode: extracted.mode,
        candidates: extracted.candidates
      });
    }

    if (method === 'POST' && path === '/api/candidates/parse-text') {
      const body = await req.json();
      const extracted = extractVocabularyCandidates(String(body.text || ''));
      return jsonRes(200, { ok: true, extraction_mode: extracted.mode, candidates: extracted.candidates });
    }

    const uState = await loadUserState(uid);

    if (method === 'GET' && path === '/api/lessons') {
      uState.lessons.sort((a, b) => b.local_date.localeCompare(a.local_date));
      return jsonRes(200, { ok: true, lessons: uState.lessons, synced_at: new Date().toISOString() });
    }

    if (method === 'GET' && path.startsWith('/api/lessons/')) {
      const lid = path.split('/api/lessons/')[1].replace(/\/+$/, '');
      const found = uState.lessons.find(l => l.id === lid);
      if (!found) return errRes(404, 'NOT_FOUND', 'Không tìm thấy buổi học.');
      return jsonRes(200, { ok: true, lesson: found });
    }

    if (method === 'POST' && path === '/api/lessons/save-words') {
      const body = await req.json();
      const opId = String(body.operation_id || '').trim();
      if (!opId) return errRes(400, 'MISSING_OP_ID', 'Thiếu khóa operation_id.');
      if (uState.idempotency[opId]) return jsonRes(200, { ok: true, ...uState.idempotency[opId], synced_at: new Date().toISOString() });

      const terms = Array.isArray(body.terms) ? body.terms : [];
      if (!terms.length) return errRes(400, 'EMPTY_SELECTION', 'Vui lòng chọn ít nhất một thẻ từ.');

      const localDate = localDateForTz(auth.learner.timezone);
      let lesson = uState.lessons.find(l => l.local_date === localDate);
      const now = new Date().toISOString();
      if (!lesson) {
        lesson = {
          id: crypto.randomUUID(),
          local_date: localDate,
          display_date: formatDdMmYyyy(localDate),
          created_at: now,
          updated_at: now,
          words: [],
          total_items: 0,
          completed_items: 0
        };
        uState.lessons.unshift(lesson);
      }

      const cleanTermStrings = [];
      const seenSaveNorm = new Set();
      for (const rawT of terms) {
        const tStr = typeof rawT === 'string' ? rawT.trim() : String(rawT?.term || '').trim();
        if (!tStr) continue;
        const norm = tStr.toLowerCase().replace(/\s+/g, ' ');
        if (seenSaveNorm.has(norm)) continue;
        seenSaveNorm.add(norm);
        cleanTermStrings.push({ tStr, norm });
      }

      const dictResults = [];
      for (let i = 0; i < cleanTermStrings.length; i += 5) {
        const chunk = cleanTermStrings.slice(i, i + 5);
        const looked = await Promise.all(chunk.map(item => lookupDictionary(item.tStr, sec)));
        chunk.forEach((item, idx) => dictResults.push({ ...item, dict: looked[idx] }));
      }

      for (const { tStr, norm, dict } of dictResults) {
        const existing = lesson.words.find(w => w.normalized_term === norm);
        if (!existing) {
          const rootId = crypto.randomUUID();
          const forms = (dict.word_forms || []).map(wf => ({
            id: crypto.randomUUID(),
            lesson_id: lesson.id,
            parent_id: rootId,
            term: wf.term,
            normalized_term: wf.term.toLowerCase().replace(/\s+/g, ' '),
            pos: wf.pos || '',
            ipa_gb: wf.ipa_gb || '',
            ipa_us: wf.ipa_us || '',
            meaning_vi: wf.meaning_vi || '',
            meaning_en: wf.meaning_en || '',
            examples: wf.examples || [],
            audio_gb_url: wf.audio_gb_url || '',
            audio_us_url: wf.audio_us_url || '',
            source_name: wf.source_name,
            license_note: wf.license_note,
            completed_round: 0,
            wrong_count: 0,
            next_review_date: null,
            next_review_display: null,
            pronunciation_history: []
          }));
          lesson.words.push({
            id: rootId,
            lesson_id: lesson.id,
            parent_id: null,
            term: dict.term || tStr,
            normalized_term: norm,
            pos: dict.pos || '',
            ipa_gb: dict.ipa_gb || '',
            ipa_us: dict.ipa_us || '',
            meaning_vi: dict.meaning_vi || '',
            meaning_en: dict.meaning_en || '',
            examples: dict.examples || [],
            audio_gb_url: dict.audio_gb_url || '',
            audio_us_url: dict.audio_us_url || '',
            source_name: dict.source_name,
            license_note: dict.license_note,
            completed_round: 0,
            wrong_count: 0,
            next_review_date: null,
            next_review_display: null,
            pronunciation_history: [],
            word_forms: forms
          });
        } else {
          if (dict.meaning_vi) existing.meaning_vi = dict.meaning_vi;
          if (dict.meaning_en) existing.meaning_en = dict.meaning_en;
          if (dict.pos) existing.pos = dict.pos;
          if (dict.ipa_gb) existing.ipa_gb = dict.ipa_gb;
          if (dict.ipa_us) existing.ipa_us = dict.ipa_us;
          if (dict.examples?.length) existing.examples = dict.examples;
          if (dict.audio_gb_url) existing.audio_gb_url = dict.audio_gb_url;
          if (dict.audio_us_url) existing.audio_us_url = dict.audio_us_url;
        }
      }

      const flatCount = lesson.words.reduce((acc, w) => acc + 1 + (w.word_forms?.length || 0), 0);
      const doneCount = lesson.words.reduce((acc, w) => acc + (w.completed_round >= 3 ? 1 : 0) + (w.word_forms || []).filter(f => f.completed_round >= 3).length, 0);
      lesson.total_items = flatCount;
      lesson.completed_items = doneCount;
      lesson.updated_at = now;

      const respPayload = { lesson, local_date: localDate, display_date: lesson.display_date };
      uState.idempotency[opId] = respPayload;
      await saveUserState(uid, uState);
      return jsonRes(200, { ok: true, ...respPayload, synced_at: now });
    }

    const findWordById = wordId => {
      for (const l of uState.lessons) {
        for (const w of l.words) {
          if (w.id === wordId) return { lesson: l, word: w };
          for (const wf of w.word_forms || []) {
            if (wf.id === wordId) return { lesson: l, word: wf };
          }
        }
      }
      return null;
    };

    const recalcLessonCounts = lesson => {
      lesson.total_items = (lesson.words || []).reduce((acc, w) => acc + 1 + (w.word_forms?.length || 0), 0);
      lesson.completed_items = (lesson.words || []).reduce(
        (acc, w) => acc + (w.completed_round >= 3 ? 1 : 0) + (w.word_forms || []).filter(f => f.completed_round >= 3).length,
        0
      );
      lesson.updated_at = new Date().toISOString();
    };

    if (method === 'POST' && path === '/api/words/update') {
      const body = await req.json();
      const hit = findWordById(String(body.word_id || ''));
      if (!hit) return errRes(404, 'NOT_FOUND', 'Không tìm thấy mục từ.');
      if (body.term !== undefined && String(body.term).trim()) {
        const cleanT = String(body.term).trim().replace(/\s+/g, ' ');
        hit.word.term = cleanT;
        hit.word.normalized_term = cleanT.toLowerCase();
      }
      if (body.meaning_vi !== undefined) hit.word.meaning_vi = String(body.meaning_vi).trim();
      if (body.meaning_en !== undefined) hit.word.meaning_en = String(body.meaning_en).trim();
      if (body.ipa_gb !== undefined) hit.word.ipa_gb = String(body.ipa_gb).trim();
      if (body.ipa_us !== undefined) hit.word.ipa_us = String(body.ipa_us).trim();
      if (Array.isArray(body.examples)) hit.word.examples = body.examples.map(s => String(s).trim()).filter(Boolean);
      await saveUserState(uid, uState);
      return jsonRes(200, { ok: true, word: hit.word });
    }

    if (method === 'POST' && path === '/api/words/relookup') {
      const body = await req.json();
      const hit = findWordById(String(body.word_id || ''));
      if (!hit) return errRes(404, 'NOT_FOUND', 'Không tìm thấy mục từ.');
      const targetTerm = String(body.term || hit.word.term || '').trim().replace(/\s+/g, ' ');
      if (!targetTerm) return errRes(400, 'EMPTY_TERM', 'Từ cần tra không được để trống.');
      const dict = await lookupDictionary(targetTerm, sec);
      hit.word.term = targetTerm;
      hit.word.normalized_term = targetTerm.toLowerCase();
      if (dict.pos) hit.word.pos = dict.pos;
      if (dict.ipa_gb) hit.word.ipa_gb = dict.ipa_gb;
      if (dict.ipa_us) hit.word.ipa_us = dict.ipa_us;
      if (dict.meaning_vi) hit.word.meaning_vi = dict.meaning_vi;
      if (dict.meaning_en) hit.word.meaning_en = dict.meaning_en;
      if (dict.examples?.length) hit.word.examples = dict.examples;
      if (dict.audio_gb_url) hit.word.audio_gb_url = dict.audio_gb_url;
      if (dict.audio_us_url) hit.word.audio_us_url = dict.audio_us_url;
      hit.word.source_name = dict.source_name;
      hit.word.license_note = dict.license_note;
      await saveUserState(uid, uState);
      return jsonRes(200, { ok: true, word: hit.word, lesson: hit.lesson, synced_at: new Date().toISOString() });
    }

    if (method === 'POST' && path === '/api/words/delete') {
      const body = await req.json();
      const targetId = String(body.word_id || '');
      let targetLesson = null;
      for (const l of uState.lessons) {
        const rootIdx = (l.words || []).findIndex(w => w.id === targetId);
        if (rootIdx >= 0) {
          l.words.splice(rootIdx, 1);
          targetLesson = l;
          break;
        }
        for (const w of l.words || []) {
          const fIdx = (w.word_forms || []).findIndex(wf => wf.id === targetId);
          if (fIdx >= 0) {
            w.word_forms.splice(fIdx, 1);
            targetLesson = l;
            break;
          }
        }
        if (targetLesson) break;
      }
      if (!targetLesson) return errRes(404, 'NOT_FOUND', 'Không tìm thấy mục từ cần xóa.');
      recalcLessonCounts(targetLesson);
      uState.lessons = uState.lessons.filter(l => (l.words || []).length > 0);
      await saveUserState(uid, uState);
      return jsonRes(200, { ok: true, lessons: uState.lessons, synced_at: new Date().toISOString() });
    }

    if (method === 'POST' && path === '/api/lessons/refresh-dictionary') {
      const body = await req.json();
      const lesson = uState.lessons.find(l => l.id === String(body.lesson_id || ''));
      if (!lesson) return errRes(404, 'NOT_FOUND', 'Không tìm thấy buổi học.');
      const allTargets = [];
      for (const w of lesson.words || []) {
        allTargets.push(w);
        for (const wf of w.word_forms || []) allTargets.push(wf);
      }
      for (let i = 0; i < allTargets.length; i += 5) {
        const chunk = allTargets.slice(i, i + 5);
        const dicts = await Promise.all(chunk.map(item => lookupDictionary(item.term, sec)));
        chunk.forEach((item, idx) => {
          const d = dicts[idx];
          if (d.pos) item.pos = d.pos;
          if (d.ipa_gb) item.ipa_gb = d.ipa_gb;
          if (d.ipa_us) item.ipa_us = d.ipa_us;
          if (d.meaning_vi) item.meaning_vi = d.meaning_vi;
          if (d.meaning_en) item.meaning_en = d.meaning_en;
          if (d.examples?.length) item.examples = d.examples;
          if (d.audio_gb_url) item.audio_gb_url = d.audio_gb_url;
          if (d.audio_us_url) item.audio_us_url = d.audio_us_url;
          item.source_name = d.source_name;
          item.license_note = d.license_note;
        });
      }
      recalcLessonCounts(lesson);
      await saveUserState(uid, uState);
      return jsonRes(200, { ok: true, lesson, synced_at: new Date().toISOString() });
    }

    if (method === 'POST' && path === '/api/study/attempt') {
      const body = await req.json();
      const opId = String(body.operation_id || '').trim();
      if (uState.idempotency[opId]) return jsonRes(200, { ok: true, ...uState.idempotency[opId], idempotent_replay: true });

      const hit = findWordById(String(body.lesson_word_id || ''));
      if (!hit) return errRes(404, 'NOT_FOUND', 'Không tìm thấy mục từ.');

      const round = Number(body.round || 1);
      const normTyped = String(body.typed_text || '').trim().toLowerCase().replace(/\s+/g, ' ');
      if (!normTyped) return errRes(400, 'EMPTY_ANSWER', 'Vui lòng nhập từ hoặc cụm từ trước khi kiểm tra.');

      const targetTokens = hit.word.normalized_term.split(' ');
      const typedTokens = normTyped.split(' ');
      if (typedTokens.length >= 2 && typedTokens.length === targetTokens.length * 2 &&
          typedTokens.slice(0, targetTokens.length).join(' ') === typedTokens.slice(targetTokens.length).join(' ')) {
        return errRes(400, 'DUPLICATE_TYPING', 'Bạn vừa gõ lặp lại từ hai lần. Chỉ cần nhập một lần.');
      }

      const isOk = normTyped === hit.word.normalized_term;
      if (isOk) {
        if (round > (hit.word.completed_round || 0)) hit.word.completed_round = round;
        if (hit.word.completed_round >= 3) {
          const tomorrow = nextDayIso(localDateForTz(auth.learner.timezone));
          hit.word.next_review_date = tomorrow;
          hit.word.next_review_display = formatDdMmYyyy(tomorrow);
        }
      } else {
        hit.word.wrong_count = (hit.word.wrong_count || 0) + 1;
      }

      hit.lesson.completed_items = hit.lesson.words.reduce(
        (acc, w) => acc + (w.completed_round >= 3 ? 1 : 0) + (w.word_forms || []).filter(f => f.completed_round >= 3).length,
        0
      );
      const resData = { outcome: isOk ? 'correct' : 'wrong', correct_term: hit.word.term, word: hit.word };
      uState.idempotency[opId] = resData;
      await saveUserState(uid, uState);
      return jsonRes(200, { ok: true, ...resData, synced_at: new Date().toISOString() });
    }

    if (method === 'POST' && path === '/api/pronunciation/assess') {
      const body = await req.json();
      const hit = findWordById(String(body.lesson_word_id || ''));
      if (!hit) return errRes(404, 'NOT_FOUND', 'Không tìm thấy mục từ.');

      let b64 = String(body.audio_base64 || '').trim();
      if (b64.startsWith('data:') && b64.includes(',')) b64 = b64.split(',', 2)[1];

      const assessed = await assessSpeechServer({
        audioBase64: b64,
        mimeType: String(body.mime_type || 'audio/webm'),
        referenceText: String(body.reference_text || ''),
        locale: String(body.locale || auth.learner.preferred_accent),
        targetWord: String(body.target_word || ''),
        clientTranscript: String(body.client_transcript || ''),
        sec
      });

      hit.word.pronunciation_history = hit.word.pronunciation_history || [];
      hit.word.pronunciation_history.unshift({
        mode: body.mode || 'word',
        locale: body.locale || auth.learner.preferred_accent,
        example_text: body.mode === 'sentence' ? body.reference_text : '',
        score: assessed.score,
        score_type: assessed.score_type,
        feedback: assessed.feedback,
        created_at: new Date().toISOString()
      });
      await saveUserState(uid, uState);
      return jsonRes(200, { ok: true, ...assessed });
    }

    if (method === 'GET' && path === '/api/shadowing/today') {
      const reqDate = (url.searchParams.get('date') || '').trim();
      const todayDate = localDateForTz(auth.learner.timezone);
      const targetDate = reqDate || todayDate;

      let setObj = uState.shadowingSets[targetDate];
      if (!setObj) {
        if (targetDate !== todayDate) return errRes(404, 'NOT_FOUND', 'Không có bài Shadowing cho ngày đã chọn.');
        const learnedTerms = uState.lessons.flatMap(l => l.words.map(w => w.term)).slice(0, 15);
        const usedTitles = Object.values(uState.shadowingSets).map(s => s.title_en);
        const gen = await generateShadowingForDate(targetDate, learnedTerms, usedTitles, sec);
        setObj = {
          id: crypto.randomUUID(),
          local_date: targetDate,
          title_en: gen.title_en,
          topic: gen.topic,
          source: gen.source,
          sentences: gen.sentences.map((s, idx) => ({
            id: crypto.randomUUID(),
            position: idx + 1,
            ...s,
            typing_status: 'untested',
            answer_revealed: false,
            attempts: []
          }))
        };
        uState.shadowingSets[targetDate] = setObj;
        await saveUserState(uid, uState);
      }

      const history = Object.values(uState.shadowingSets)
        .sort((a, b) => b.local_date.localeCompare(a.local_date))
        .map(s => ({ id: s.id, local_date: s.local_date, display_date: formatDdMmYyyy(s.local_date), title_en: s.title_en, topic: s.topic, source: s.source }));

      return jsonRes(200, { ok: true, shadowing_set: serializeShadowingSet(setObj), history, synced_at: new Date().toISOString() });
    }

    const findShadowingSentence = sentId => {
      for (const sObj of Object.values(uState.shadowingSets)) {
        const sent = sObj.sentences.find(x => x.id === sentId);
        if (sent) return { setObj: sObj, sent };
      }
      return null;
    };

    if (method === 'POST' && path === '/api/shadowing/typing') {
      const body = await req.json();
      const hit = findShadowingSentence(String(body.sentence_id || ''));
      if (!hit) return errRes(404, 'NOT_FOUND', 'Không tìm thấy câu Shadowing.');
      if (['untested', 'matched', 'mismatch'].includes(body.typing_status)) hit.sent.typing_status = body.typing_status;
      if (body.answer_revealed) hit.sent.answer_revealed = true;
      await saveUserState(uid, uState);
      return jsonRes(200, { ok: true, shadowing_set: serializeShadowingSet(hit.setObj), synced_at: new Date().toISOString() });
    }

    if (method === 'POST' && path === '/api/shadowing/assess') {
      const body = await req.json();
      const hit = findShadowingSentence(String(body.sentence_id || ''));
      if (!hit) return errRes(404, 'NOT_FOUND', 'Không tìm thấy câu Shadowing.');

      let b64 = String(body.audio_base64 || '').trim();
      if (b64.startsWith('data:') && b64.includes(',')) b64 = b64.split(',', 2)[1];

      const assessed = await assessSpeechServer({
        audioBase64: b64,
        mimeType: String(body.mime_type || 'audio/webm'),
        referenceText: String(body.reference_text || hit.sent.text_en),
        locale: String(body.locale || auth.learner.preferred_accent),
        targetWord: '',
        clientTranscript: String(body.client_transcript || ''),
        sec
      });

      const opId = String(body.operation_id || '');
      hit.sent.attempts = hit.sent.attempts || [];
      if (!hit.sent.attempts.some(a => a.operation_id === opId)) {
        hit.sent.attempts.unshift({
          operation_id: opId,
          locale: body.locale || auth.learner.preferred_accent,
          score_type: assessed.score_type,
          score: assessed.score,
          feedback: assessed.feedback,
          created_at: new Date().toISOString()
        });
      }
      await saveUserState(uid, uState);
      return jsonRes(200, {
        ok: true,
        attempt: { score: assessed.score, score_type: assessed.score_type, locale: body.locale, feedback: assessed.feedback },
        shadowing_set: serializeShadowingSet(hit.setObj),
        synced_at: new Date().toISOString()
      });
    }

    if (method === 'GET' && path === '/api/google/oauth/start') {
      if (!sec.GOOGLE_CLIENT_ID || !sec.GOOGLE_CLIENT_SECRET) {
        return errRes(503, 'GOOGLE_OAUTH_NOT_CONFIGURED', 'Chưa cấu hình GOOGLE_CLIENT_ID và GOOGLE_CLIENT_SECRET trong mục Đồng bộ → Nhập khóa API.');
      }
      const sig = crypto.createHmac('sha256', sec.SESSION_SECRET).update(uid).digest('hex').slice(0, 24);
      const authParams = new URLSearchParams({
        client_id: sec.GOOGLE_CLIENT_ID,
        redirect_uri: `${url.origin}/api/google/oauth/callback`,
        response_type: 'code',
        scope: 'openid email https://www.googleapis.com/auth/documents https://www.googleapis.com/auth/drive.file',
        access_type: 'offline',
        prompt: 'consent',
        state: `${uid}.${sig}`
      });
      return jsonRes(200, { ok: true, auth_url: `https://accounts.google.com/o/oauth2/v2/auth?${authParams.toString()}` });
    }

    if (method === 'POST' && path === '/api/exports/preview') {
      const body = await req.json();
      const lesson = uState.lessons.find(l => l.id === body.lesson_id);
      if (!lesson) return errRes(404, 'NOT_FOUND', 'Không tìm thấy buổi học.');
      const lines = [
        `MẦM TỪ — KẾT QUẢ BUỔI HỌC NGÀY ${lesson.display_date}`,
        `Tổng số mục từ: ${lesson.total_items} | Hoàn thành 3 lượt: ${lesson.completed_items}/${lesson.total_items}`,
        '--------------------------------------------------------',
        ''
      ];
      for (const w of lesson.words) {
        lines.push(`• ${w.term}${w.pos ? ` [${w.pos}]` : ''}${w.ipa_us ? ` ${w.ipa_us}` : ''}: ${w.meaning_vi || '(chưa có nghĩa VI)'}${w.meaning_en ? ` (${w.meaning_en})` : ''}`);
        if (w.examples?.[0]) lines.push(`  ${w.examples[0]}`);
        lines.push(`  [Tiến độ: ${w.completed_round}/3 lượt]`, '');
      }
      return jsonRes(200, {
        ok: true,
        title: `Mầm Từ — Sổ buổi học ngày ${lesson.display_date}`,
        preview_text: lines.join('\n'),
        creator_google_email: uState.googleToken?.google_email || null,
        oauth_configured: capabilities.google_docs.oauth_configured
      });
    }

    if (method === 'POST' && path === '/api/exports/google-docs') {
      const body = await req.json();
      if (!body.confirmed) return errRes(400, 'CONFIRMATION_REQUIRED', 'Vui lòng xác nhận xuất sau khi xem trước.');
      const recipientEmail = String(body.recipient_email || '').trim().toLowerCase();
      if (!EMAIL_RE.test(recipientEmail)) return errRes(400, 'INVALID_EMAIL', 'Email người nhận không hợp lệ.');

      const lesson = uState.lessons.find(l => l.id === body.lesson_id);
      if (!lesson) return errRes(404, 'NOT_FOUND', 'Không tìm thấy buổi học.');
      if (!uState.googleToken?.access_token) {
        return errRes(401, 'GOOGLE_NOT_CONNECTED', 'Vui lòng bấm Kết nối Google trước khi xác nhận xuất.');
      }

      let accessToken = uState.googleToken.access_token;
      if (uState.googleToken.expires_at && uState.googleToken.expires_at <= new Date().toISOString() && uState.googleToken.refresh_token) {
        const rf = await fetch('https://oauth2.googleapis.com/token', {
          method: 'POST',
          headers: { 'Content-Type': 'application/x-www-form-urlencoded' },
          body: new URLSearchParams({
            client_id: sec.GOOGLE_CLIENT_ID,
            client_secret: sec.GOOGLE_CLIENT_SECRET,
            refresh_token: uState.googleToken.refresh_token,
            grant_type: 'refresh_token'
          })
        });
        if (rf.ok) {
          const rfj = await rf.json();
          accessToken = rfj.access_token;
          uState.googleToken.access_token = accessToken;
          uState.googleToken.expires_at = new Date(Date.now() + Number(rfj.expires_in || 3500) * 1000).toISOString();
        }
      }

      uState.docExports = uState.docExports || {};
      let expRec = uState.docExports[lesson.id];
      if (!expRec || expRec.status === 'failed') {
        const createRes = await fetch('https://docs.googleapis.com/v1/documents', {
          method: 'POST',
          headers: { Authorization: `Bearer ${accessToken}`, 'Content-Type': 'application/json' },
          body: JSON.stringify({ title: `Mầm Từ — Sổ buổi học ngày ${lesson.display_date}` })
        });
        if (!createRes.ok) return errRes(502, 'DOCS_CREATE_FAILED', `Không tạo được Google Docs (${createRes.status}).`);
        const createdDoc = await createRes.json();
        const docId = createdDoc.documentId;
        const docText = `MẦM TỪ — KẾT QUẢ BUỔI HỌC NGÀY ${lesson.display_date}\n\n` + lesson.words.map(w => `• ${w.term}: ${w.meaning_vi || ''} (${w.completed_round}/3 lượt)`).join('\n') + '\n';
        await fetch(`https://docs.googleapis.com/v1/documents/${docId}:batchUpdate`, {
          method: 'POST',
          headers: { Authorization: `Bearer ${accessToken}`, 'Content-Type': 'application/json' },
          body: JSON.stringify({ requests: [{ insertText: { location: { index: 1 }, text: docText } }] })
        });
        expRec = {
          id: crypto.randomUUID(),
          lesson_id: lesson.id,
          doc_id: docId,
          doc_url: `https://docs.google.com/document/d/${docId}/edit`,
          status: 'created_share_failed'
        };
        uState.docExports[lesson.id] = expRec;
        await saveUserState(uid, uState);
      }

      const shareRes = await fetch(`https://www.googleapis.com/drive/v3/files/${expRec.doc_id}/permissions?sendNotificationEmail=true`, {
        method: 'POST',
        headers: { Authorization: `Bearer ${accessToken}`, 'Content-Type': 'application/json' },
        body: JSON.stringify({ type: 'user', role: 'reader', emailAddress: recipientEmail })
      });
      if (!shareRes.ok) {
        return jsonRes(207, {
          ok: false,
          partial_success: true,
          export: expRec,
          error: { code: 'DRIVE_SHARE_FAILED', message: 'Đã tạo Google Docs nhưng chưa cấp được quyền xem cho email này. Bạn có thể bấm Thử lại chia sẻ mà không tạo file trùng.' }
        });
      }
      expRec.status = 'completed';
      await saveUserState(uid, uState);
      return jsonRes(200, { ok: true, export: expRec });
    }

    return errRes(404, 'NOT_FOUND', 'Không tìm thấy đường dẫn API.');
  } catch (err) {
    const msg = String(err?.message || 'Lỗi xử lý trên máy chủ.');
    if (msg.startsWith('CSRF:')) return errRes(403, 'INVALID_CSRF', msg.slice(5));
    if (msg.startsWith('VALIDATION:')) return errRes(400, 'VALIDATION_ERROR', msg.slice(11));
    if (msg.startsWith('HEIC:')) return errRes(415, 'UNSUPPORTED_HEIC', msg.slice(5));
    if (msg.startsWith('IMG_LARGE:')) return errRes(413, 'IMAGE_TOO_LARGE', msg.slice(10));
    if (msg.startsWith('IMG_ERR:')) return errRes(400, 'INVALID_IMAGE', msg.slice(8));
    if (msg.startsWith('INAUDIBLE:')) return errRes(422, 'INAUDIBLE_AUDIO', msg.slice(10));
    if (msg.startsWith('NO_SPEECH_PROVIDER:')) return errRes(503, 'SPEECH_PROVIDER_NOT_CONFIGURED', msg.slice(19));
    return errRes(500, 'INTERNAL_ERROR', msg);
  }
};

export const config = {
  path: '/api/*'
};
