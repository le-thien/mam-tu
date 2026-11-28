// Mầm Từ — Bộ điều khiển giao diện sản xuất (Nhập từ · Buổi học · Shadowing · Đồng bộ)

import { apiRequest, setCsrfToken } from './api-client.js';
import {
  newOperationId,
  saveUserCache,
  loadUserCache,
  enqueueOfflineOp,
  listPendingOps,
  removePendingOp,
  clearUserSensitiveData
} from './idb-queue.js';
import { buildShadowingMaskView, parseReferenceWords } from './shadowing-diff.js';

// ==================== TRẠNG THÁI ỨNG DỤNG ====================

let learner = null;
let capabilities = null;
let currentRoute = 'import';
let authMode = 'login';

// Đồng bộ
let syncState = 'synced'; // 'synced' | 'pending' | 'syncing' | 'error'
let lastSyncedIso = null;
let lastSyncErrorMsg = '';
let pendingOpsCount = 0;

// Nhập từ & OCR
let lastUploadedFile = null;
let candidates = []; // [{ term, normalized_term, selected }]

// Buổi học & Sổ từ
let lessons = [];
let activeLessonId = null;
let selectedWordItem = null;

// Hàng chờ Học từ 3 lượt
let studyQueue = []; // [{ word, nextRound }]
let currentStudyTask = null;
let studyWrongShowingAnswer = false;
let isStudySubmitting = false;

// Luyện đọc BE/AE
let voiceMode = 'word'; // 'word' | 'sentence'
let voiceExampleIdx = 0;
let activeAudioEl = null;
let mediaRecorder = null;
let mediaStream = null;
let recordedChunks = [];
let browserSpeechRec = null;
let browserLiveTranscript = '';
let recordingCancelled = false;

// Shadowing hằng ngày
let shadowingSet = null;
let shadowingHistory = [];
let shadSentenceIdx = 0;
let shadSlowRate = false;
let shadStep = 1;
let shadRevealedHints = new Set();
let shadCheckedOnce = false;

// Xuất Google Docs
let lastExportFailedDoc = null;

function $(id) {
  return document.getElementById(id);
}

function announceSR(msg) {
  const el = $('sr-announcer');
  if (el) el.textContent = msg;
}

function escapeHtml(str = '') {
  return String(str)
    .replace(/&/g, '&amp;')
    .replace(/</g, '&lt;')
    .replace(/>/g, '&gt;')
    .replace(/"/g, '&quot;');
}

function showInlineMsg(id, text, kind = 'info') {
  const el = $(id);
  if (!el) return;
  if (!text) {
    el.classList.add('hidden');
    el.textContent = '';
    return;
  }
  el.className = `inline-msg ${kind === 'info' ? '' : kind}`.trim();
  el.textContent = text;
  el.classList.remove('hidden');
}

function formatTimeVN(isoStr) {
  if (!isoStr) return 'Chưa đồng bộ lên máy chủ';
  try {
    const d = new Date(isoStr);
    return d.toLocaleString('vi-VN', {
      hour: '2-digit',
      minute: '2-digit',
      second: '2-digit',
      day: '2-digit',
      month: '2-digit',
      year: 'numeric'
    });
  } catch (_) {
    return isoStr;
  }
}

// ==================== DỪNG ÂM THANH & MICRO KHI ĐỔI MÀN HÌNH ====================

function stopAllAudioAndRecording() {
  if (activeAudioEl) {
    try {
      activeAudioEl.pause();
      activeAudioEl = null;
    } catch (_) {}
  }
  if ('speechSynthesis' in window) {
    window.speechSynthesis.cancel();
  }
  recordingCancelled = true;
  if (browserSpeechRec) {
    try { browserSpeechRec.abort(); } catch (_) {}
    browserSpeechRec = null;
  }
  if (mediaRecorder && mediaRecorder.state !== 'inactive') {
    try { mediaRecorder.stop(); } catch (_) {}
  }
  mediaRecorder = null;
  if (mediaStream) {
    mediaStream.getTracks().forEach(t => t.stop());
    mediaStream = null;
  }
  resetRecordingButtons();
}

function resetRecordingButtons() {
  $('btn-voice-record')?.classList.remove('hidden');
  $('btn-voice-stop')?.classList.add('hidden');
  $('btn-voice-cancel')?.classList.add('hidden');

  $('btn-shad-record')?.classList.remove('hidden');
  $('btn-shad-rec-stop')?.classList.add('hidden');
  $('btn-shad-rec-cancel')?.classList.add('hidden');
}

// ==================== PHÁT ÂM BE / AE KHÔNG ÂM THẦM ĐỔI GIỌNG ====================

function playTextOrUrl(text, locale, humanAudioUrl = '', slow = false, noteElementId = '') {
  stopAllAudioAndRecording();
  const clean = (text || '').trim();
  if (!clean) return;

  if (humanAudioUrl && !slow && navigator.onLine) {
    const audio = new Audio(humanAudioUrl);
    activeAudioEl = audio;
    if (noteElementId) {
      const srcLabel = capabilities?.dictionary?.oxford_verified
        ? 'Bản ghi phát âm người thật (Oxford)'
        : 'Bản ghi phát âm người thật (Wiktionary CC BY-SA)';
      $(noteElementId).textContent = `${srcLabel} • ${locale}`;
    }
    audio.play().catch(() => speakDeviceLocaleStrict(clean, locale, slow, noteElementId));
    return;
  }

  speakDeviceLocaleStrict(clean, locale, slow, noteElementId);
}

function speakDeviceLocaleStrict(text, locale, slow, noteElementId) {
  if (!('speechSynthesis' in window)) {
    if (noteElementId) $(noteElementId).textContent = `Thiết bị không hỗ trợ phát giọng nói cho ${locale}.`;
    return;
  }

  const voices = window.speechSynthesis.getVoices() || [];
  const exactPrefix = locale.toLowerCase(); // 'en-gb' hoặc 'en-us'
  const matchingVoices = voices.filter(v => (v.lang || '').toLowerCase().replace('_', '-').startsWith(exactPrefix));

  if (voices.length > 0 && matchingVoices.length === 0) {
    // Mục 4: KHÔNG âm thầm đổi sang giọng khác nếu thiết bị thiếu giọng của locale đang chọn!
    if (noteElementId) {
      $(noteElementId).textContent = `Thiết bị hiện chưa cài giọng đọc cho ${locale} (không tự đổi sang giọng khác).`;
    }
    return;
  }

  const chosen = matchingVoices.find(v => /daniel|martha|arthur|samantha|alex|ava|enhanced|premium/i.test(v.name)) || matchingVoices[0];
  const utter = new SpeechSynthesisUtterance(text);
  utter.lang = locale;
  if (chosen) utter.voice = chosen;
  utter.rate = slow ? 0.72 : 0.95;

  if (noteElementId) {
    $(noteElementId).textContent = `Giọng tổng hợp trên thiết bị (${locale}${slow ? ' · Chậm' : ''})`;
  }
  window.speechSynthesis.speak(utter);
}

if ('speechSynthesis' in window) {
  window.speechSynthesis.getVoices();
  window.speechSynthesis.onvoiceschanged = () => window.speechSynthesis.getVoices();
}

// ==================== BÀN PHÍM ẢO iOS & ĐIỀU HƯỚNG ====================

function setupVisualViewportKeyboardGuard() {
  if (!window.visualViewport) return;
  const updateViewport = () => {
    const vv = window.visualViewport;
    const kbHeight = Math.max(0, window.innerHeight - vv.height - vv.offsetTop);
    document.documentElement.style.setProperty('--kb-offset', `${Math.round(kbHeight)}px`);
    document.body.classList.toggle('keyboard-open', kbHeight > 110);
  };
  window.visualViewport.addEventListener('resize', updateViewport);
  window.visualViewport.addEventListener('scroll', updateViewport);
}

function navigateTo(route) {
  stopAllAudioAndRecording();
  currentRoute = route;

  ['import', 'lessons', 'shadowing', 'sync'].forEach(r => {
    $(`screen-${r}`).classList.toggle('hidden', r !== route);
  });

  document.querySelectorAll('[data-route]').forEach(btn => {
    if (btn.dataset.route === route) {
      btn.setAttribute('aria-current', 'page');
    } else {
      btn.removeAttribute('aria-current');
    }
  });

  if (route === 'lessons') {
    showLessonsSubView('notebook');
    refreshLessonsFromServerOrCache();
  } else if (route === 'shadowing') {
    loadShadowingToday();
  } else if (route === 'sync') {
    renderSyncScreen();
  }
}

// ==================== XÁC THỰC & ĐỒNG BỘ HÀNG CHỜ OFFLINE ====================

async function checkInitialSession() {
  try {
    const data = await apiRequest('/api/auth/session');
    capabilities = data.capabilities;
    if (data.authenticated && data.learner) {
      learner = data.learner;
      setCsrfToken(data.csrf_token);
      lastSyncedIso = data.server_time;
      enterAuthenticatedApp();
      await flushOfflineQueueAndSync();
      handleGoogleOauthRedirectParams();
      return;
    }
  } catch (_) {
    // Offline khi mở app: kiểm tra phiên gần nhất lưu cục bộ nếu có
    const lastUid = sessionStorage.getItem('mamtu_last_uid');
    const cachedLearner = lastUid ? await loadUserCache(lastUid, 'learner_profile') : null;
    if (cachedLearner) {
      learner = cachedLearner;
      syncState = 'pending';
      enterAuthenticatedApp();
      await loadCachedDataWhenOffline();
      return;
    }
  }
  showAuthGate();
}

function showAuthGate() {
  $('app-shell').classList.add('hidden');
  $('auth-gate').classList.remove('hidden');
}

function enterAuthenticatedApp() {
  $('auth-gate').classList.add('hidden');
  $('app-shell').classList.remove('hidden');
  if (learner?.user_id) {
    sessionStorage.setItem('mamtu_last_uid', learner.user_id);
    saveUserCache(learner.user_id, 'learner_profile', learner).catch(() => {});
  }
  syncAccentButtons(learner?.preferred_accent || 'en-US');
  updateSyncIndicators();
}

async function loadCachedDataWhenOffline() {
  if (!learner) return;
  const cachedLessons = await loadUserCache(learner.user_id, 'lessons');
  if (cachedLessons) {
    lessons = cachedLessons;
    if (!activeLessonId && lessons[0]) activeLessonId = lessons[0].id;
  }
  const cachedShad = await loadUserCache(learner.user_id, 'shadowing_today');
  if (cachedShad) shadowingSet = cachedShad;
  const pending = await listPendingOps(learner.user_id);
  pendingOpsCount = pending.length;
  syncState = pendingOpsCount > 0 || !navigator.onLine ? 'pending' : 'synced';
  updateSyncIndicators();
}

async function flushOfflineQueueAndSync() {
  if (!learner) return;
  const pending = await listPendingOps(learner.user_id);
  pendingOpsCount = pending.length;

  if (!navigator.onLine) {
    syncState = 'pending';
    lastSyncErrorMsg = 'Thiết bị đang ngoại tuyến. Thao tác của bạn được giữ trong hàng chờ.';
    updateSyncIndicators();
    await loadCachedDataWhenOffline();
    return;
  }

  syncState = 'syncing';
  lastSyncErrorMsg = '';
  updateSyncIndicators();

  try {
    // Làm mới CSRF token trước khi gửi lại hàng chờ
    const sess = await apiRequest('/api/auth/session');
    if (sess.authenticated) {
      learner = sess.learner;
      setCsrfToken(sess.csrf_token);
      capabilities = sess.capabilities;
    }

    for (const op of pending) {
      await apiRequest(op.endpoint, { method: 'POST', body: op.payload });
      await removePendingOp(op.operation_id);
    }

    const remaining = await listPendingOps(learner.user_id);
    pendingOpsCount = remaining.length;

    const lRes = await apiRequest('/api/lessons');
    lessons = lRes.lessons || [];
    if (!activeLessonId && lessons[0]) activeLessonId = lessons[0].id;
    await saveUserCache(learner.user_id, 'lessons', lessons);

    lastSyncedIso = lRes.synced_at || new Date().toISOString();
    syncState = 'synced';
    lastSyncErrorMsg = '';
    updateSyncIndicators();

    if (currentRoute === 'lessons') renderNotebookView();
    if (currentRoute === 'sync') renderSyncScreen();
  } catch (err) {
    const rem = await listPendingOps(learner.user_id);
    pendingOpsCount = rem.length;
    syncState = pendingOpsCount > 0 ? 'pending' : 'error';
    lastSyncErrorMsg = err.message || 'Chưa thể đồng bộ với máy chủ.';
    updateSyncIndicators();
    if (currentRoute === 'sync') renderSyncScreen();
  }
}

function updateSyncIndicators() {
  const mob = $('mobile-sync-indicator');
  let label = 'Đã đồng bộ';
  if (syncState === 'syncing') label = 'Đang đồng bộ...';
  else if (pendingOpsCount > 0) label = `Chờ đồng bộ (${pendingOpsCount})`;
  else if (!navigator.onLine) label = 'Ngoại tuyến';
  else if (syncState === 'error') label = 'Lỗi đồng bộ';

  if (mob) mob.textContent = label;
  renderSyncScreen();
}

function renderSyncScreen() {
  if (!learner) return;
  let statusText = 'Đã đồng bộ';
  if (syncState === 'syncing') statusText = 'Đang đồng bộ...';
  else if (pendingOpsCount > 0) statusText = `Chờ đồng bộ (${pendingOpsCount} thao tác chưa gửi)`;
  else if (!navigator.onLine) statusText = 'Chờ kết nối mạng';
  else if (syncState === 'error') statusText = 'Chưa đồng bộ được';

  $('sync-status-text').textContent = statusText;
  $('sync-last-updated').textContent = lastSyncedIso
    ? formatTimeVN(lastSyncedIso)
    : 'Chưa đồng bộ lên máy chủ';
  $('sync-account-email').textContent = `${learner.email} (${learner.timezone})`;

  if (lastSyncErrorMsg || pendingOpsCount > 0 || syncState === 'error') {
    showInlineMsg('sync-error-box', lastSyncErrorMsg || 'Có dữ liệu đang chờ gửi lên máy chủ.', pendingOpsCount > 0 ? 'warn' : 'error');
    $('btn-sync-retry').classList.remove('hidden');
  } else {
    showInlineMsg('sync-error-box', '');
    $('btn-sync-retry').classList.add('hidden');
  }
}

// ==================== MÀN 1: NHẬP TỪ & OCR ẢNH THẬT ====================

async function handleImageFileForOcr(file) {
  if (!file) return;
  lastUploadedFile = file;
  showInlineMsg('import-feedback', '');
  $('btn-ocr-retry').classList.add('hidden');

  const lowerName = (file.name || '').toLowerCase();
  if (file.size > 12 * 1024 * 1024) {
    showInlineMsg('import-feedback', 'Ảnh vượt quá 12 MB. Vui lòng chọn ảnh nhỏ hơn hoặc nhập từ thủ công.', 'error');
    return;
  }

  // Hiển thị xem trước ảnh
  const previewUrl = URL.createObjectURL(file);
  const imgEl = $('image-preview-el');
  imgEl.onload = () => URL.revokeObjectURL(previewUrl);
  imgEl.onerror = () => {
    if (lowerName.endsWith('.heic') || lowerName.endsWith('.heif')) {
      showInlineMsg('import-feedback', 'Trình duyệt không xem trước trực tiếp được HEIC. Đang gửi kiểm tra chuyển đổi hoặc bạn hãy dùng ảnh JPG/PNG.', 'warn');
    }
  };
  imgEl.src = previewUrl;
  $('image-meta-label').textContent = `${file.name || 'Ảnh từ clipboard'} (${Math.max(1, Math.round(file.size / 1024))} KB)`;
  $('image-preview-panel').classList.remove('hidden');

  if (!navigator.onLine) {
    showInlineMsg('import-feedback', 'Thiết bị đang mất mạng nên chưa thể chạy OCR trên máy chủ. Bạn có thể gõ từ thủ công bên dưới hoặc bấm Thử lại khi có mạng.', 'error');
    $('btn-ocr-retry').classList.remove('hidden');
    return;
  }

  await runServerOcrOnFile(file);
}

function fileToDataUrl(file) {
  return new Promise((resolve, reject) => {
    const reader = new FileReader();
    reader.onload = () => resolve(String(reader.result || ''));
    reader.onerror = () => reject(new Error('Không đọc được file ảnh trên thiết bị.'));
    reader.readAsDataURL(file);
  });
}

async function runServerOcrOnFile(file) {
  showInlineMsg('import-feedback', 'Đang nhận dạng chữ từ ảnh...', 'info');
  $('btn-ocr-retry').classList.add('hidden');
  try {
    const b64 = await fileToDataUrl(file);
    const res = await apiRequest('/api/ocr/extract', {
      method: 'POST',
      body: { image_base64: b64, filename: file.name || 'clipboard.png' }
    });

    $('ocr-raw-textarea').value = res.raw_ocr_text || '';
    candidates = (res.candidates || []).map(c => ({ ...c, selected: false }));
    renderCandidatesPanel();

    if (candidates.length === 0) {
      showInlineMsg('import-feedback', 'Không tìm thấy ứng viên từ vựng nào trong ảnh. Bạn có thể mở Văn bản OCR gốc hoặc gõ từ thủ công.', 'warn');
    } else {
      showInlineMsg('import-feedback', `Đã tách ${candidates.length} thẻ ứng viên từ ảnh. Chạm để chọn các từ bạn muốn lưu.`, 'success');
    }
  } catch (err) {
    showInlineMsg('import-feedback', err.message || 'Nhận dạng ảnh thất bại.', 'error');
    $('btn-ocr-retry').classList.remove('hidden');
  }
}

async function handleClipboardButtonPaste() {
  if (!navigator.clipboard || typeof navigator.clipboard.read !== 'function') {
    showInlineMsg(
      'import-feedback',
      'Trình duyệt hiện tại không cho nút bấm đọc ảnh từ clipboard trực tiếp. Hãy nhấn Ctrl+V (hoặc ⌘V trên Mac) để dán ảnh, hoặc bấm Chọn ảnh.',
      'warn'
    );
    return;
  }
  try {
    const items = await navigator.clipboard.read();
    for (const item of items) {
      const imgType = item.types.find(t => t.startsWith('image/'));
      if (imgType) {
        const blob = await item.getType(imgType);
        const ext = imgType.split('/')[1] || 'png';
        const file = new File([blob], `clipboard.${ext}`, { type: imgType });
        await handleImageFileForOcr(file);
        return;
      }
    }
    showInlineMsg('import-feedback', 'Trong clipboard hiện không có ảnh nào. Hãy sao chép một ảnh rồi thử lại hoặc bấm Chọn ảnh.', 'warn');
  } catch (_) {
    showInlineMsg(
      'import-feedback',
      'Trình duyệt chưa cấp quyền đọc clipboard. Bạn có thể nhấn phím tắt Ctrl+V / ⌘V trực tiếp trên trang, hoặc bấm Chọn ảnh.',
      'warn'
    );
  }
}

async function parseTextIntoCandidates(rawText) {
  const clean = (rawText || '').trim();
  if (!clean) {
    showInlineMsg('import-feedback', 'Vui lòng nhập ít nhất một từ hoặc cụm từ.', 'error');
    return;
  }
  showInlineMsg('import-feedback', '');
  if (navigator.onLine) {
    try {
      const res = await apiRequest('/api/candidates/parse-text', {
        method: 'POST',
        body: { text: clean }
      });
      candidates = (res.candidates || []).map(c => ({ ...c, selected: false }));
      renderCandidatesPanel();
      return;
    } catch (_) {}
  }

  // Tách ứng viên cục bộ khi đang offline
  const parts = clean.split(/[\r\n,;]+/).map(s => s.trim()).filter(Boolean);
  const seen = new Set();
  candidates = [];
  for (const p of parts) {
    const norm = p.toLowerCase().replace(/\s+/g, ' ');
    if (!norm || seen.has(norm)) continue;
    seen.add(norm);
    candidates.push({ term: p, normalized_term: norm, selected: false });
  }
  renderCandidatesPanel();
}

function renderCandidatesPanel() {
  $('candidates-panel').classList.remove('hidden');
  const selectedCount = candidates.filter(c => c.selected).length;
  $('selected-counter').textContent = `Đã chọn ${selectedCount}/${candidates.length}`;

  const container = $('candidates-list');
  container.innerHTML = candidates.map((c, idx) => `
    <button
      type="button"
      class="candidate-chip"
      data-cand-idx="${idx}"
      aria-pressed="${c.selected ? 'true' : 'false'}"
    >
      <span class="candidate-check" aria-hidden="true">${c.selected ? '✓' : ''}</span>
      <span>${escapeHtml(c.term)}</span>
    </button>
  `).join('');

  container.querySelectorAll('[data-cand-idx]').forEach(btn => {
    btn.addEventListener('click', () => {
      const idx = Number(btn.dataset.candIdx);
      candidates[idx].selected = !candidates[idx].selected;
      renderCandidatesPanel();
      announceSR(`${candidates[idx].term}: ${candidates[idx].selected ? 'Đã chọn' : 'Bỏ chọn'}`);
    });
  });
}

async function saveSelectedCandidatesToLesson() {
  const picked = candidates.filter(c => c.selected).map(c => c.term.trim()).filter(Boolean);
  if (!picked.length) {
    showInlineMsg('save-words-feedback', 'Bạn chưa chọn thẻ từ nào. Hãy chạm chọn ít nhất một thẻ trước khi lưu.', 'error');
    return;
  }

  const btn = $('btn-save-to-lesson');
  if (btn.disabled) return;
  btn.disabled = true;
  btn.textContent = 'Đang lưu vào buổi học...';
  showInlineMsg('save-words-feedback', '');

  const opId = newOperationId();

  try {
    if (!navigator.onLine) {
      await enqueueOfflineOp(learner.user_id, '/api/lessons/save-words', {
        terms: picked,
        skip_dictionary: false
      }, opId);
      pendingOpsCount = (await listPendingOps(learner.user_id)).length;
      syncState = 'pending';
      updateSyncIndicators();

      // Đưa tạm vào sổ cục bộ để người học mở xem ngay khi offline
      const todayIso = new Date().toLocaleDateString('sv-SE', { timeZone: learner.timezone || 'Asia/Ho_Chi_Minh' });
      const [y, m, d] = todayIso.split('-');
      let localLesson = lessons.find(l => l.local_date === todayIso);
      if (!localLesson) {
        localLesson = {
          id: `offline-${todayIso}`,
          local_date: todayIso,
          display_date: `${d}/${m}/${y}`,
          words: [],
          total_items: 0,
          completed_items: 0
        };
        lessons.unshift(localLesson);
      }
      for (const t of picked) {
        const norm = t.toLowerCase().trim();
        if (!localLesson.words.some(w => w.normalized_term === norm)) {
          localLesson.words.push({
            id: `offw-${Date.now()}-${Math.random().toString(36).slice(2, 6)}`,
            lesson_id: localLesson.id,
            parent_id: null,
            term: t,
            normalized_term: norm,
            pos: '',
            ipa_gb: '',
            ipa_us: '',
            meaning_vi: '',
            meaning_en: '',
            examples: [],
            source_name: 'offline_queue',
            license_note: 'Chờ đồng bộ lên máy chủ',
            completed_round: 0,
            wrong_count: 0,
            word_forms: [],
            pronunciation_history: []
          });
          localLesson.total_items += 1;
        }
      }
      await saveUserCache(learner.user_id, 'lessons', lessons);
      activeLessonId = localLesson.id;
      navigateTo('lessons');
      return;
    }

    const res = await apiRequest('/api/lessons/save-words', {
      method: 'POST',
      body: { terms: picked, operation_id: opId }
    });

    lastSyncedIso = res.synced_at || new Date().toISOString();
    syncState = 'synced';
    updateSyncIndicators();

    // Sau khi lưu, mở ngay buổi học vừa cập nhật (Mục 2.5)
    activeLessonId = res.lesson.id;
    const idx = lessons.findIndex(l => l.id === res.lesson.id);
    if (idx >= 0) lessons[idx] = res.lesson;
    else lessons.unshift(res.lesson);
    lessons.sort((a, b) => b.local_date.localeCompare(a.local_date));
    await saveUserCache(learner.user_id, 'lessons', lessons);

    candidates = candidates.map(c => ({ ...c, selected: false }));
    renderCandidatesPanel();
    navigateTo('lessons');
  } catch (err) {
    showInlineMsg('save-words-feedback', err.message || 'Không lưu được vào buổi học.', 'error');
  } finally {
    btn.disabled = false;
    btn.textContent = 'Lưu vào buổi học';
  }
}

// ==================== MÀN 2: SỔ TỪ VỰNG & HỌC TỪ 3 LƯỢT ====================

function showLessonsSubView(viewName) {
  stopAllAudioAndRecording();
  $('lessons-notebook-view').classList.toggle('hidden', viewName !== 'notebook');
  $('word-action-panel').classList.toggle('hidden', viewName !== 'word-action');
  $('lessons-study-view').classList.toggle('hidden', viewName !== 'study');
  $('lessons-voice-view').classList.toggle('hidden', viewName !== 'voice');
  $('lessons-export-view').classList.toggle('hidden', viewName !== 'export');
}

async function refreshLessonsFromServerOrCache() {
  if (!learner) return;
  if (navigator.onLine) {
    try {
      const res = await apiRequest('/api/lessons');
      lessons = res.lessons || [];
      lastSyncedIso = res.synced_at || new Date().toISOString();
      await saveUserCache(learner.user_id, 'lessons', lessons);
      if (pendingOpsCount === 0) syncState = 'synced';
      updateSyncIndicators();
    } catch (_) {
      const cached = await loadUserCache(learner.user_id, 'lessons');
      if (cached) lessons = cached;
    }
  } else {
    const cached = await loadUserCache(learner.user_id, 'lessons');
    if (cached) lessons = cached;
  }

  if (!activeLessonId || !lessons.some(l => l.id === activeLessonId)) {
    activeLessonId = lessons[0]?.id || null;
  }
  renderNotebookView();
}

function getActiveLesson() {
  return lessons.find(l => l.id === activeLessonId) || lessons[0] || null;
}

function flattenLessonItems(lesson) {
  if (!lesson) return [];
  const all = [];
  for (const root of lesson.words || []) {
    all.push(root);
    for (const wf of root.word_forms || []) {
      all.push(wf);
    }
  }
  return all;
}

function getDisplayIpa(wordObj) {
  const pref = learner?.preferred_accent || 'en-US';
  if (pref === 'en-GB') return wordObj.ipa_gb || wordObj.ipa_us || '';
  return wordObj.ipa_us || wordObj.ipa_gb || '';
}

function renderNotebookView() {
  if (!lessons.length) {
    $('lessons-empty-state').classList.remove('hidden');
    $('lessons-content-wrap').classList.add('hidden');
    return;
  }
  $('lessons-empty-state').classList.add('hidden');
  $('lessons-content-wrap').classList.remove('hidden');

  const tabsEl = $('lesson-date-tabs');
  tabsEl.innerHTML = lessons.map(l => `
    <button
      type="button"
      role="tab"
      class="date-tab"
      aria-selected="${l.id === activeLessonId ? 'true' : 'false'}"
      data-lesson-tab="${escapeHtml(l.id)}"
    >
      ${escapeHtml(l.display_date)} (${l.total_items})
    </button>
  `).join('');

  tabsEl.querySelectorAll('[data-lesson-tab]').forEach(btn => {
    btn.addEventListener('click', () => {
      activeLessonId = btn.dataset.lessonTab;
      renderNotebookView();
    });
  });

  const lesson = getActiveLesson();
  if (!lesson) return;

  $('current-lesson-heading').textContent = `Ngày ${lesson.display_date}`;
  $('current-lesson-stats').textContent = `Hoàn thành 3 lượt: ${lesson.completed_items}/${lesson.total_items} mục`;

  const rowsHtml = [];
  const sourcesSet = new Set();

  const renderEntryRow = (w, isForm) => {
    if (w.license_note) sourcesSet.add(w.license_note);
    const ipa = getDisplayIpa(w);
    const ipaStr = ipa ? ` ${escapeHtml(ipa)}` : '';
    const posStr = w.pos ? ` (${escapeHtml(w.pos)})` : '';
    const viStr = w.meaning_vi
      ? escapeHtml(w.meaning_vi)
      : '<span style="color: var(--amber);">[Chưa có nghĩa tiếng Việt — bấm Luyện để bổ sung]</span>';
    const enStr = w.meaning_en ? ` (${escapeHtml(w.meaning_en)})` : '';
    const exLine = (w.examples && w.examples[0])
      ? `<div class="entry-example">${escapeHtml(w.examples[0])}</div>`
      : `<div class="entry-example" style="font-style: italic;">Chưa có câu ví dụ</div>`;

    const statusBadge = w.completed_round >= 3
      ? `Ôn ngày mai (${escapeHtml(w.next_review_display || '')})`
      : `Tiến độ: ${w.completed_round}/3 lượt${w.wrong_count ? ` · Sai ${w.wrong_count}` : ''}`;

    rowsHtml.push(`
      <div class="notebook-entry ${isForm ? 'word-form-row' : ''}">
        <div style="min-width: 0; flex: 1;">
          <div class="entry-line-main">
            <span class="entry-term">${escapeHtml(w.term)}</span>${posStr}<span class="entry-ipa">${ipaStr}</span>: ${viStr}${enStr}
          </div>
          ${exLine}
          <div class="entry-meta">
            <span>${statusBadge}</span>
          </div>
        </div>
        <div class="entry-actions">
          <button type="button" class="btn" data-practice-word="${escapeHtml(w.id)}">Luyện</button>
        </div>
      </div>
    `);
  };

  // Hiển thị từ chính trước, ngay sau đó là các dạng từ (KHÔNG có tiêu đề "Các dạng từ liên quan" — Mục 3)
  for (const root of lesson.words || []) {
    renderEntryRow(root, false);
    for (const wf of root.word_forms || []) {
      renderEntryRow(wf, true);
    }
  }

  $('notebook-words-list').innerHTML = rowsHtml.join('');
  $('dictionary-attribution').textContent = Array.from(sourcesSet).join(' | ') || 'Nguồn dữ liệu: Từ điển mở Wiktionary (CC BY-SA 3.0) / Nhập thủ công.';

  $('notebook-words-list').querySelectorAll('[data-practice-word]').forEach(btn => {
    btn.addEventListener('click', () => {
      const all = flattenLessonItems(lesson);
      const found = all.find(x => x.id === btn.dataset.practiceWord);
      if (found) openWordActionPanel(found);
    });
  });
}

function openWordActionPanel(wordObj) {
  selectedWordItem = wordObj;
  $('word-action-title').textContent = `${wordObj.term}${wordObj.pos ? ` (${wordObj.pos})` : ''}`;
  $('edit-word-form').classList.add('hidden');
  showInlineMsg('edit-word-msg', '');
  showInlineMsg('word-action-msg', '');

  $('edit-word-term').value = wordObj.term || '';
  $('edit-meaning-vi').value = wordObj.meaning_vi || '';
  $('edit-meaning-en').value = wordObj.meaning_en || '';
  $('edit-ipa-gb').value = wordObj.ipa_gb || '';
  $('edit-ipa-us').value = wordObj.ipa_us || '';
  $('edit-examples-text').value = (wordObj.examples || []).join('\n');

  showLessonsSubView('word-action');
}

// ==================== HÀNG CHỜ HỌC TỪ 3 LƯỢT NHỚ LẠI (MỤC 3) ====================

function startStudySession(itemsToStudy) {
  const candidatesList = itemsToStudy.filter(w => (w.completed_round || 0) < 3);
  const pool = candidatesList.length > 0 ? candidatesList : itemsToStudy;
  if (!pool.length) return;

  // Ưu tiên mục hay sai (wrong_count giảm dần)
  const sorted = [...pool].sort((a, b) => (b.wrong_count || 0) - (a.wrong_count || 0));
  studyQueue = sorted.map(w => ({
    word: w,
    nextRound: Math.min(3, (w.completed_round || 0) + 1),
    deferredOnceForSpacing: false
  }));

  showLessonsSubView('study');
  presentNextStudyTask();
}

function maskTermInExample(exampleSentence, term) {
  if (!exampleSentence || !term) return null;
  const escaped = term.replace(/[.*+?^${}()|[\]\\]/g, '\\$&');
  const re = new RegExp(`\\b${escaped}[a-z]*\\b`, 'gi');
  if (!re.test(exampleSentence)) return null;
  return exampleSentence.replace(re, '____');
}

function presentNextStudyTask() {
  studyWrongShowingAnswer = false;
  isStudySubmitting = false;
  showInlineMsg('study-inline-feedback', '');
  $('study-answer-input').value = '';
  $('btn-study-main-action').textContent = 'Kiểm tra';

  if (studyQueue.length === 0) {
    $('study-missing-data-box').classList.add('hidden');
    $('study-question-form').classList.add('hidden');
    $('study-done-box').classList.remove('hidden');
    $('study-done-message').textContent = 'Đã hoàn thành các lượt nhớ lại trong phiên này. Các mục đạt đủ 3/3 lượt đã được chuyển sang danh sách Ôn ngày mai.';
    return;
  }

  currentStudyTask = studyQueue[0];
  const w = currentStudyTask.word;
  const round = currentStudyTask.nextRound;

  // Nếu ở Lượt 3 mà chỉ còn duy nhất 1 mục vừa làm xong Lượt 2 ngay tức khắc (không có mục xen kẽ):
  // Đưa xuống cuối & cho ôn lại sau thay vì ép trả lời lặp ngay lập tức (Mục 3 bảng Lượt 3)
  if (round === 3 && currentStudyTask.justFinishedRound2 && studyQueue.length === 1) {
    $('study-round-badge').textContent = 'Lượt 3/3 · Chờ giãn cách';
    $('study-missing-data-box').classList.add('hidden');
    $('study-question-form').classList.add('hidden');
    $('study-done-box').classList.remove('hidden');
    $('study-done-message').textContent = `Bạn vừa hoàn thành Lượt 2 cho "${w.term}". Vì phiên hiện ít mục xen kẽ, mục này được xếp chờ để bạn ôn lại Lượt 3 sau thay vì trả lời lặp ngay.`;
    return;
  }

  $('study-done-box').classList.add('hidden');
  $('study-round-badge').textContent = `Lượt ${round}/3`;

  // Kiểm tra đủ dữ liệu nghĩa tiếng Việt trước khi hỏi
  if (!(w.meaning_vi || '').trim()) {
    $('study-question-form').classList.add('hidden');
    $('study-missing-data-box').classList.remove('hidden');
    $('study-missing-term').textContent = w.term;
    $('study-quick-meaning-input').value = '';
    $('study-quick-meaning-input').focus();
    return;
  }

  $('study-missing-data-box').classList.add('hidden');
  $('study-question-form').classList.remove('hidden');

  if (round === 2) {
    const validMasked = (w.examples || []).map(ex => maskTermInExample(ex, w.term)).find(Boolean);
    if (validMasked) {
      $('study-prompt-text').textContent = validMasked;
    } else {
      // Nếu thiếu câu ví dụ phù hợp thì dùng bài nhớ từ qua nghĩa (Mục 3)
      $('study-prompt-text').textContent = w.meaning_vi;
    }
  } else {
    $('study-prompt-text').textContent = w.meaning_vi;
  }

  $('study-answer-input').focus();
}

async function handleStudyFormSubmit(e) {
  e.preventDefault();
  if (!currentStudyTask || isStudySubmitting) return;

  // Nếu đang ở trạng thái hiển thị đáp án đúng sau khi trả lời sai -> bấm "Thử lại" ẩn đáp án và cho gõ lại
  if (studyWrongShowingAnswer) {
    studyWrongShowingAnswer = false;
    showInlineMsg('study-inline-feedback', '');
    $('study-answer-input').value = '';
    $('btn-study-main-action').textContent = 'Kiểm tra';
    $('study-answer-input').focus();
    return;
  }

  const typed = $('study-answer-input').value;
  const normTyped = typed.trim().toLowerCase().replace(/\s+/g, ' ');
  const w = currentStudyTask.word;
  const normTarget = w.normalized_term || w.term.trim().toLowerCase().replace(/\s+/g, ' ');

  if (!normTyped) {
    showInlineMsg('study-inline-feedback', 'Ô nhập đang trống. Vui lòng gõ từ hoặc cụm từ trước khi bấm Kiểm tra.', 'error');
    $('study-answer-input').focus();
    return;
  }

  const tParts = normTarget.split(' ');
  const uParts = normTyped.split(' ');
  if (uParts.length >= 2 && uParts.length === tParts.length * 2 && uParts.slice(0, tParts.length).join(' ') === uParts.slice(tParts.length).join(' ')) {
    showInlineMsg('study-inline-feedback', 'Bạn đang gõ lặp lại từ hai lần. Chỉ cần nhập một lần.', 'warn');
    return;
  }

  isStudySubmitting = true;
  const opId = newOperationId();
  const round = currentStudyTask.nextRound;

  try {
    let outcome = normTyped === normTarget ? 'correct' : 'wrong';
    let updatedWord = null;

    if (navigator.onLine && !String(w.id).startsWith('offw-')) {
      const res = await apiRequest('/api/study/attempt', {
        method: 'POST',
        body: {
          lesson_word_id: w.id,
          round,
          typed_text: typed,
          operation_id: opId
        }
      });
      outcome = res.outcome;
      updatedWord = res.word;
      lastSyncedIso = res.synced_at || new Date().toISOString();
    } else {
      await enqueueOfflineOp(learner.user_id, '/api/study/attempt', {
        lesson_word_id: w.id,
        round,
        typed_text: typed
      }, opId);
      pendingOpsCount = (await listPendingOps(learner.user_id)).length;
      syncState = 'pending';
      updateSyncIndicators();
      updatedWord = {
        ...w,
        completed_round: outcome === 'correct' ? round : w.completed_round,
        wrong_count: outcome === 'wrong' ? (w.wrong_count || 0) + 1 : w.wrong_count
      };
    }

    if (updatedWord) {
      updateWordInLocalLessons(updatedWord);
      currentStudyTask.word = updatedWord;
    }

    if (outcome === 'correct') {
      studyQueue.shift();
      if (round < 3) {
        const nextTask = {
          word: currentStudyTask.word,
          nextRound: round + 1,
          justFinishedRound2: round === 2
        };
        if (round === 2) {
          // Lượt 3: Đưa vào hàng chờ sau 2–3 mục khác nếu có đủ; nếu ít mục đưa xuống cuối
          const insertPos = Math.min(studyQueue.length, 3);
          studyQueue.splice(insertPos, 0, nextTask);
        } else {
          const insertPos = Math.min(studyQueue.length, 2);
          studyQueue.splice(insertPos, 0, nextTask);
        }
      }
      // Xóa cờ justFinishedRound2 của các mục đã có ít nhất 1 câu khác xen giữa
      studyQueue.forEach((t, idx) => {
        if (idx > 0) t.justFinishedRound2 = false;
      });
      showInlineMsg('study-inline-feedback', 'Chính xác!', 'success');
      setTimeout(() => presentNextStudyTask(), 320);
    } else {
      // Đáp án sai: hiện cách viết đúng, không tính lượt, ẩn khi bấm Thử lại
      studyWrongShowingAnswer = true;
      showInlineMsg('study-inline-feedback', `Chưa đúng. Cách viết đúng: ${w.term}`, 'error');
      $('btn-study-main-action').textContent = 'Thử lại';
      $('btn-study-main-action').focus();
    }
  } catch (err) {
    showInlineMsg('study-inline-feedback', err.message || 'Không ghi nhận được lượt học.', 'error');
  } finally {
    isStudySubmitting = false;
  }
}

function updateWordInLocalLessons(updatedWord) {
  for (const lesson of lessons) {
    for (let i = 0; i < (lesson.words || []).length; i++) {
      if (lesson.words[i].id === updatedWord.id) {
        lesson.words[i] = { ...lesson.words[i], ...updatedWord };
      }
      const forms = lesson.words[i].word_forms || [];
      for (let j = 0; j < forms.length; j++) {
        if (forms[j].id === updatedWord.id) {
          forms[j] = { ...forms[j], ...updatedWord };
        }
      }
    }
    const flat = flattenLessonItems(lesson);
    lesson.completed_items = flat.filter(x => (x.completed_round || 0) >= 3).length;
  }
  if (learner) saveUserCache(learner.user_id, 'lessons', lessons).catch(() => {});
}

// ==================== MÀN CON 2C: LUYỆN ĐỌC BE/AE (MỤC 4) ====================

function syncAccentButtons(accent) {
  const isGb = accent === 'en-GB';
  $('btn-vaccent-gb')?.setAttribute('aria-pressed', isGb ? 'true' : 'false');
  $('btn-vaccent-us')?.setAttribute('aria-pressed', !isGb ? 'true' : 'false');
  $('btn-shad-gb')?.setAttribute('aria-pressed', isGb ? 'true' : 'false');
  $('btn-shad-us')?.setAttribute('aria-pressed', !isGb ? 'true' : 'false');
}

async function setPreferredAccent(accent) {
  if (!learner) return;
  learner.preferred_accent = accent;
  syncAccentButtons(accent);
  if (selectedWordItem && !$('lessons-voice-view').classList.contains('hidden')) {
    renderVoicePracticeView();
  }
  if (navigator.onLine) {
    apiRequest('/api/learner/preferences', {
      method: 'POST',
      body: { preferred_accent: accent }
    }).catch(() => {});
  }
}

function openVoicePractice(wordObj) {
  selectedWordItem = wordObj;
  voiceMode = 'word';
  voiceExampleIdx = 0;
  $('voice-score-panel').classList.add('hidden');
  showInlineMsg('voice-feedback-msg', '');
  showLessonsSubView('voice');
  renderVoicePracticeView();
}

function highlightTargetInSentenceHtml(sentence, term) {
  const safe = escapeHtml(sentence);
  if (!term) return safe;
  const escaped = escapeHtml(term).replace(/[.*+?^${}()|[\]\\]/g, '\\$&');
  return safe.replace(new RegExp(`(\\b${escaped}[a-z]*\\b)`, 'gi'), '<span class="highlight-target">$1</span>');
}

function renderVoicePracticeView() {
  const w = selectedWordItem;
  if (!w) return;
  const accent = learner?.preferred_accent || 'en-US';
  const ipa = accent === 'en-GB' ? (w.ipa_gb || w.ipa_us || 'chưa có IPA') : (w.ipa_us || w.ipa_gb || 'chưa có IPA');

  // Hiện từ (IPA) ở đầu phần luyện đọc, giữ nguyên khi đổi chế độ (Mục 4)
  $('voice-header-term').textContent = `${w.term} (${ipa})`;

  $('btn-vmode-word').setAttribute('aria-pressed', voiceMode === 'word' ? 'true' : 'false');
  $('btn-vmode-sentence').setAttribute('aria-pressed', voiceMode === 'sentence' ? 'true' : 'false');
  syncAccentButtons(accent);

  const examples = w.examples || [];
  if (voiceMode === 'sentence') {
    $('voice-sentence-box').classList.remove('hidden');
    if (examples.length === 0) {
      $('voice-sentence-display').textContent = 'Mục từ này chưa có câu ví dụ. Bạn có thể quay lại bổ sung câu ví dụ hoặc chuyển sang chế độ Đọc từ.';
      $('btn-voice-change-example').disabled = true;
      $('voice-change-example-note').textContent = 'Chưa có câu ví dụ nào.';
      $('btn-voice-record').disabled = true;
    } else {
      const currentEx = examples[voiceExampleIdx % examples.length];
      $('voice-sentence-display').innerHTML = highlightTargetInSentenceHtml(currentEx, w.term);
      $('btn-voice-record').disabled = false;
      if (examples.length <= 1) {
        $('btn-voice-change-example').disabled = true;
        $('voice-change-example-note').textContent = 'Hiện chỉ có 1 câu ví dụ cho mục từ này.';
      } else {
        $('btn-voice-change-example').disabled = false;
        $('voice-change-example-note').textContent = `Câu ${(voiceExampleIdx % examples.length) + 1}/${examples.length}`;
      }
    }
  } else {
    $('voice-sentence-box').classList.add('hidden');
    $('btn-voice-record').disabled = false;
  }
}

function startMicrophoneCapture({ locale, onFinishedAudio, statusMsgId, recordBtnId, stopBtnId, cancelBtnId }) {
  if (!navigator.onLine) {
    showInlineMsg(statusMsgId, 'Chức năng chấm đọc cần kết nối mạng.', 'error');
    return;
  }
  if (!navigator.mediaDevices || !navigator.mediaDevices.getUserMedia) {
    showInlineMsg(statusMsgId, 'Trình duyệt hoặc môi trường hiện tại không hỗ trợ thu âm từ micro.', 'error');
    return;
  }

  stopAllAudioAndRecording();
  recordingCancelled = false;
  recordedChunks = [];
  browserLiveTranscript = '';

  showInlineMsg(statusMsgId, 'Đang xin quyền truy cập micro...', 'info');

  navigator.mediaDevices.getUserMedia({ audio: true })
    .then(stream => {
      mediaStream = stream;
      const mimeCandidates = ['audio/webm;codecs=opus', 'audio/webm', 'audio/mp4', ''];
      const chosenMime = mimeCandidates.find(m => !m || (window.MediaRecorder && MediaRecorder.isTypeSupported(m))) || '';
      mediaRecorder = chosenMime ? new MediaRecorder(stream, { mimeType: chosenMime }) : new MediaRecorder(stream);

      // Chạy song song bộ nhận dạng chữ của trình duyệt nếu có để làm nguồn đối chiếu dự phòng khi server không có key audio
      const SR = window.SpeechRecognition || window.webkitSpeechRecognition;
      if (SR) {
        try {
          browserSpeechRec = new SR();
          browserSpeechRec.lang = locale;
          browserSpeechRec.continuous = true;
          browserSpeechRec.interimResults = true;
          browserSpeechRec.onresult = ev => {
            const parts = [];
            for (let i = 0; i < ev.results.length; i++) {
              parts.push(ev.results[i][0].transcript);
            }
            browserLiveTranscript = parts.join(' ').trim();
          };
          browserSpeechRec.start();
        } catch (_) {}
      }

      mediaRecorder.ondataavailable = ev => {
        if (ev.data && ev.data.size > 0) recordedChunks.push(ev.data);
      };

      mediaRecorder.onstop = async () => {
        const finalMime = mediaRecorder?.mimeType || chosenMime || 'audio/webm';
        if (browserSpeechRec) {
          try { browserSpeechRec.stop(); } catch (_) {}
          browserSpeechRec = null;
        }
        if (mediaStream) {
          mediaStream.getTracks().forEach(t => t.stop());
          mediaStream = null;
        }
        resetRecordingButtons();

        if (recordingCancelled) {
          showInlineMsg(statusMsgId, 'Đã hủy lượt thu âm.', 'info');
          return;
        }

        const blob = new Blob(recordedChunks, { type: finalMime });
        if (blob.size < 200) {
          showInlineMsg(statusMsgId, 'Không thu được âm thanh. Vui lòng kiểm tra micro và thử lại.', 'error');
          return;
        }
        showInlineMsg(statusMsgId, 'Đang chấm kết quả...', 'info');
        const b64 = await fileToDataUrl(blob);
        await onFinishedAudio(b64, finalMime, browserLiveTranscript);
      };

      mediaRecorder.start();
      $(recordBtnId).classList.add('hidden');
      $(stopBtnId).classList.remove('hidden');
      $(cancelBtnId).classList.remove('hidden');
      showInlineMsg(statusMsgId, `Đang thu âm (${locale})... Bấm Dừng khi bạn đọc xong.`, 'info');
    })
    .catch(err => {
      resetRecordingButtons();
      if (err && (err.name === 'NotAllowedError' || err.name === 'PermissionDeniedError')) {
        showInlineMsg(statusMsgId, 'Quyền micro đã bị từ chối. Vui lòng cấp quyền micro trong Cài đặt trình duyệt / iOS rồi bấm Đọc thử lại.', 'error');
      } else {
        showInlineMsg(statusMsgId, 'Không mở được micro trên thiết bị này. Vui lòng kiểm tra thiết bị thu âm.', 'error');
      }
    });
}

function scoreColorInfo(score) {
  if (score >= 90) return { cls: 'score-good', label: 'Tốt (≥90%)' };
  if (score >= 60) return { cls: 'score-fair', label: 'Khá (60–89%)' };
  return { cls: 'score-poor', label: 'Cần luyện thêm (<60%)' };
}

function renderWordScoreCardsHtml(wordsList) {
  if (!Array.isArray(wordsList) || wordsList.length === 0) return '';
  return wordsList.map(w => {
    if (w.status === 'omitted') {
      return `<div class="word-score-card score-omitted"><strong>${escapeHtml(w.word)}</strong><span style="font-size:0.76rem;">Bỏ sót</span></div>`;
    }
    if (w.status === 'unscored' || w.score === null || w.score === undefined) {
      return `<div class="word-score-card score-unscored"><strong>${escapeHtml(w.word)}</strong><span style="font-size:0.76rem;">Chưa chấm</span></div>`;
    }
    const band = scoreColorInfo(w.score);
    return `<div class="word-score-card ${band.cls}"><strong>${escapeHtml(w.word)}</strong><span style="font-size:0.78rem; font-weight:700;">${Math.round(w.score)}% · ${band.label.split(' ')[0]}</span></div>`;
  }).join('');
}

// ==================== MÀN CON 2D: XUẤT KẾT QUẢ GOOGLE DOCS (MỤC 6) ====================

function openExportScreen() {
  if (!lessons.length) {
    navigateTo('lessons');
    return;
  }
  lastExportFailedDoc = null;
  $('export-preview-box').classList.add('hidden');
  $('export-result-actions').classList.add('hidden');
  showInlineMsg('export-status-msg', '');

  $('export-lesson-select').innerHTML = lessons.map(l => `
    <option value="${escapeHtml(l.id)}" ${l.id === activeLessonId ? 'selected' : ''}>
      Ngày ${escapeHtml(l.display_date)} (${l.total_items} mục)
    </option>
  `).join('');

  if (!$('export-recipient-gmail').value && learner?.email) {
    $('export-recipient-gmail').value = learner.email;
  }

  updateExportGoogleAccountBanner();
  showLessonsSubView('export');
}

function updateExportGoogleAccountBanner() {
  const connectedEmail = learner?.google_connected_email;
  const oauthReady = capabilities?.google_docs?.oauth_configured;
  if (connectedEmail) {
    $('export-account-info').textContent = `Tài khoản Google sẽ tạo tài liệu riêng tư: ${connectedEmail}. Người nhận ở ô trên sẽ được cấp quyền Người xem.`;
    $('btn-connect-google').classList.add('hidden');
  } else if (oauthReady) {
    $('export-account-info').textContent = 'Chưa kết nối tài khoản Google tạo tài liệu. Vui lòng kết nối Google OAuth trước khi xác nhận xuất.';
    $('btn-connect-google').classList.remove('hidden');
  } else {
    $('export-account-info').textContent = 'Bạn có thể xem trước nội dung xuất ngay bây giờ. Để tạo Google Docs thật, máy chủ cần cấu hình GOOGLE_CLIENT_ID & GOOGLE_CLIENT_SECRET.';
    $('btn-connect-google').classList.add('hidden');
  }
}

function handleGoogleOauthRedirectParams() {
  const params = new URLSearchParams(window.location.search);
  const status = params.get('google_oauth');
  if (!status) return;
  window.history.replaceState({}, '', '/');
  navigateTo('lessons');
  openExportScreen();
  if (status === 'connected') {
    showInlineMsg('export-status-msg', 'Đã kết nối tài khoản Google thành công. Hãy xem trước và xác nhận xuất.', 'success');
  } else if (status === 'error') {
    showInlineMsg('export-status-msg', 'Không kết nối được tài khoản Google. Vui lòng thử lại.', 'error');
  }
}

// ==================== MÀN 3: SHADOWING HẰNG NGÀY (MỤC 4A) ====================

async function loadShadowingToday(customDate = '') {
  showInlineMsg('shadowing-error-msg', '');
  $('shadowing-loading-msg').classList.remove('hidden');

  try {
    if (navigator.onLine) {
      const url = customDate ? `/api/shadowing/today?date=${encodeURIComponent(customDate)}` : '/api/shadowing/today';
      const res = await apiRequest(url);
      shadowingSet = res.shadowing_set;
      shadowingHistory = res.history || [];
      lastSyncedIso = res.synced_at || new Date().toISOString();
      if (!customDate && learner) {
        await saveUserCache(learner.user_id, 'shadowing_today', shadowingSet);
      }
    } else {
      const cached = learner ? await loadUserCache(learner.user_id, 'shadowing_today') : null;
      if (!cached) {
        throw new Error('Thiết bị đang ngoại tuyến và chưa có bài Shadowing nào được tải trước.');
      }
      shadowingSet = cached;
    }

    // Tiếp tục từ câu đầu tiên chưa hoàn thành nói (nếu có)
    const firstUnfinished = (shadowingSet.sentences || []).findIndex(s => !s.spoken_done);
    shadSentenceIdx = firstUnfinished >= 0 ? firstUnfinished : 0;
    resetShadowingSentenceStepState();
    $('shadowing-main-wrap').classList.remove('hidden');
    renderShadowingView();
  } catch (err) {
    showInlineMsg('shadowing-error-msg', err.message || 'Không tải được bài Shadowing.', 'error');
  } finally {
    $('shadowing-loading-msg').classList.add('hidden');
  }
}

function resetShadowingSentenceStepState() {
  shadStep = 1;
  shadRevealedHints = new Set();
  const s = getCurrentShadowingSentence();
  shadCheckedOnce = Boolean(s && s.typing_status !== 'untested');
  $('shad-type-input').value = '';
  showInlineMsg('shad-type-msg', '');
}

function getCurrentShadowingSentence() {
  if (!shadowingSet || !shadowingSet.sentences?.length) return null;
  return shadowingSet.sentences[shadSentenceIdx] || shadowingSet.sentences[0];
}

function renderShadowingView() {
  const s = getCurrentShadowingSentence();
  if (!shadowingSet || !s) return;

  const total = shadowingSet.total_sentences;
  $('heading-shadowing').textContent = shadowingSet.title_en;
  $('shad-pos-counter').textContent = `Câu ${s.position}/${total}`;
  $('shad-topic-sub').textContent = `${shadowingSet.topic} · Ngày ${shadowingSet.display_date}`;
  $('shad-spoken-progress').textContent = `Tiến độ nói: ${shadowingSet.spoken_completed_count}/${total}`;

  // Lịch sử các bài cũ nếu có > 1 bài
  if (shadowingHistory.length > 1) {
    $('shad-history-wrap').classList.remove('hidden');
    $('shad-history-select').innerHTML = shadowingHistory.map(h => `
      <option value="${escapeHtml(h.local_date)}" ${h.local_date === shadowingSet.local_date ? 'selected' : ''}>
        ${escapeHtml(h.display_date)} — ${escapeHtml(h.title_en)}
      </option>
    `).join('');
  } else {
    $('shad-history-wrap').classList.add('hidden');
  }

  // Dãy ô tiến độ 1..N: xám = chưa kiểm tra, xanh = khớp hết, đỏ = còn lệch, viền xanh lam = câu hiện tại
  $('shad-progress-cells').innerHTML = shadowingSet.sentences.map((item, idx) => {
    let statusCls = '';
    let sym = '·';
    let srStatus = 'Chưa kiểm tra gõ';
    if (item.typing_status === 'matched') {
      statusCls = 'status-matched';
      sym = '✓';
      srStatus = 'Đã gõ khớp hết';
    } else if (item.typing_status === 'mismatch') {
      statusCls = 'status-mismatch';
      sym = '!';
      srStatus = 'Còn lệch khi gõ';
    }
    const currentCls = idx === shadSentenceIdx ? 'is-current' : '';
    const spokenMark = item.spoken_done ? ' (Đã nói)' : '';
    return `
      <button
        type="button"
        class="prog-cell ${statusCls} ${currentCls}"
        data-shad-jump="${idx}"
        ${idx === shadSentenceIdx ? 'aria-current="step"' : ''}
        aria-label="Câu ${item.position}: ${srStatus}${spokenMark}"
      >
        <span>${item.position}</span>
        <span aria-hidden="true" style="font-size: 0.7rem;">${sym}</span>
      </button>
    `;
  }).join('');

  $('shad-progress-cells').querySelectorAll('[data-shad-jump]').forEach(btn => {
    btn.addEventListener('click', () => {
      stopAllAudioAndRecording();
      shadSentenceIdx = Number(btn.dataset.shadJump);
      resetShadowingSentenceStepState();
      renderShadowingView();
    });
  });

  $('btn-shad-prev').disabled = shadSentenceIdx <= 0;
  $('btn-shad-next').disabled = shadSentenceIdx >= total - 1;
  $('btn-shad-slow').setAttribute('aria-pressed', shadSlowRate ? 'true' : 'false');
  syncAccentButtons(learner?.preferred_accent || 'en-US');

  // Bước hiển thị
  $('shad-step-1').classList.toggle('hidden', shadStep !== 1);
  $('shad-step-2').classList.toggle('hidden', shadStep !== 2);
  $('shad-step-3').classList.toggle('hidden', shadStep !== 3);

  renderShadowingStep1(s);
  renderShadowingStep2(s);
  renderShadowingStep3(s);
}

function renderShadowingStep1(s) {
  const maskView = buildShadowingMaskView(
    s.text_en,
    $('shad-type-input').value,
    shadRevealedHints,
    shadCheckedOnce
  );

  $('shad-mask-box').innerHTML = maskView.tokens.map(tok => `
    <span class="mask-tok ${tok.matched ? 'matched' : (tok.hinted ? 'hinted' : '')}">${escapeHtml(tok.text)}</span>
  `).join('');

  if (s.answer_revealed) {
    $('shad-revealed-box').classList.remove('hidden');
    $('shad-full-en').textContent = s.text_en;
    $('shad-full-vi').textContent = s.translation_vi;
    $('shad-context-note').textContent = s.context_note ? `Ngữ cảnh: ${s.context_note}` : '';

    // Nhãn "Từ ôn lại" chỉ hiện SAU KHI mở đáp án (Mục 4A)
    const revTerms = s.review_terms || [];
    if (revTerms.length > 0) {
      $('shad-review-tags').classList.remove('hidden');
      $('shad-review-tags').innerHTML = revTerms.map(t => `
        <span class="inline-msg success" style="padding: 4px 10px; font-size: 0.8rem;">Từ ôn lại: ${escapeHtml(t)}</span>
      `).join('');
    } else {
      $('shad-review-tags').classList.add('hidden');
    }
  } else {
    $('shad-revealed-box').classList.add('hidden');
  }
}

function renderShadowingStep2(s) {
  const chunks = (s.chunked_en || s.text_en).split(/\s*\/\s*/).map(escapeHtml).join(' <span style="color: var(--green); font-weight: 800;">·</span> ');
  $('shad-chunked-en').innerHTML = chunks;
  $('shad-step2-vi').textContent = s.translation_vi;
}

function renderShadowingStep3(s) {
  const att = s.latest_attempt;
  if (!att) {
    $('shad-step3-summary').textContent = 'Chưa có kết quả chấm cho câu này.';
    $('shad-step3-words').innerHTML = '';
    $('shad-step3-note').textContent = '';
    return;
  }

  const band = scoreColorInfo(att.score);
  if (att.score_type === 'pronunciation') {
    $('shad-step3-summary').innerHTML = `<span class="${band.cls}" style="padding: 4px 10px; border-radius: 6px;">Điểm phát âm (${escapeHtml(att.locale)}): ${Math.round(att.score)}% · ${band.label}</span>`;
    $('shad-step3-words').innerHTML = renderWordScoreCardsHtml(att.feedback?.words || []);
    $('shad-step3-note').textContent = att.feedback?.note || '';
  } else {
    // Bản chép lời: chỉ hiển thị % khớp văn bản riêng, TUYỆT ĐỐI không gán % phát âm cho từng từ (Mục 4A.3)
    $('shad-step3-summary').innerHTML = `<span class="${band.cls}" style="padding: 4px 10px; border-radius: 6px;">% khớp văn bản (${escapeHtml(att.locale)}): ${Math.round(att.score)}% · ${band.label}</span>`;
    $('shad-step3-words').innerHTML = '';
    const tr = att.feedback?.transcript ? `Nội dung nhận dạng: "${att.feedback.transcript}". ` : '';
    $('shad-step3-note').textContent = tr + (att.feedback?.note || '');
  }
}

// ==================== GẮN KẾT SỰ KIỆN ====================

function bindEvents() {
  // Chuyển chế độ Đăng nhập / Tạo tài khoản
  $('tab-auth-login').addEventListener('click', () => {
    authMode = 'login';
    $('tab-auth-login').setAttribute('aria-pressed', 'true');
    $('tab-auth-register').setAttribute('aria-pressed', 'false');
    $('btn-auth-submit').textContent = 'Đăng nhập';
    showInlineMsg('auth-error', '');
  });

  $('tab-auth-register').addEventListener('click', () => {
    authMode = 'register';
    $('tab-auth-register').setAttribute('aria-pressed', 'true');
    $('tab-auth-login').setAttribute('aria-pressed', 'false');
    $('btn-auth-submit').textContent = 'Tạo tài khoản';
    showInlineMsg('auth-error', '');
  });

  $('auth-form').addEventListener('submit', async e => {
    e.preventDefault();
    showInlineMsg('auth-error', '');
    const email = $('auth-email').value.trim();
    const password = $('auth-password').value;
    const btn = $('btn-auth-submit');
    btn.disabled = true;

    try {
      const endpoint = authMode === 'register' ? '/api/auth/register' : '/api/auth/login';
      const tz = Intl.DateTimeFormat().resolvedOptions().timeZone || 'Asia/Ho_Chi_Minh';
      const res = await apiRequest(endpoint, {
        method: 'POST',
        body: { email, password, timezone: authMode === 'register' ? 'Asia/Ho_Chi_Minh' : tz }
      });
      learner = res.learner;
      capabilities = res.capabilities;
      setCsrfToken(res.csrf_token);
      lastSyncedIso = new Date().toISOString();
      enterAuthenticatedApp();
      await flushOfflineQueueAndSync();
    } catch (err) {
      showInlineMsg('auth-error', err.message || 'Không đăng nhập được.', 'error');
    } finally {
      btn.disabled = false;
    }
  });

  // Điều hướng 4 mục chính
  document.querySelectorAll('[data-route]').forEach(btn => {
    btn.addEventListener('click', () => navigateTo(btn.dataset.route));
  });

  // Màn 1: Nhập từ (Ctrl+V / ⌘V dán ảnh toàn cục, nút Dán ảnh, Chọn ảnh, Gõ từ)
  window.addEventListener('paste', async e => {
    if (!learner || currentRoute !== 'import') return;
    const items = e.clipboardData?.items || [];
    for (const item of items) {
      if (item.type && item.type.startsWith('image/')) {
        e.preventDefault();
        const file = item.getAsFile();
        if (file) await handleImageFileForOcr(file);
        return;
      }
    }
  });

  $('btn-paste-image').addEventListener('click', handleClipboardButtonPaste);
  $('lbl-choose-image').addEventListener('keydown', e => {
    if (e.key === 'Enter' || e.key === ' ') {
      e.preventDefault();
      $('file-choose-image').click();
    }
  });
  $('file-choose-image').addEventListener('change', async e => {
    const f = e.target.files?.[0];
    if (f) await handleImageFileForOcr(f);
    e.target.value = '';
  });

  $('btn-ocr-retry').addEventListener('click', () => {
    if (lastUploadedFile) runServerOcrOnFile(lastUploadedFile);
  });

  $('btn-manual-mode').addEventListener('click', () => {
    $('manual-input-panel').classList.remove('hidden');
    $('manual-words-textarea').focus();
  });

  $('btn-parse-manual').addEventListener('click', () => {
    parseTextIntoCandidates($('manual-words-textarea').value);
  });

  $('btn-clear-selection').addEventListener('click', () => {
    candidates = candidates.map(c => ({ ...c, selected: false }));
    renderCandidatesPanel();
  });

  $('btn-reparse-ocr').addEventListener('click', () => {
    parseTextIntoCandidates($('ocr-raw-textarea').value);
  });

  $('btn-add-candidate').addEventListener('click', () => {
    const val = $('extra-candidate-input').value.trim();
    if (!val) return;
    const norm = val.toLowerCase().replace(/\s+/g, ' ');
    if (!candidates.some(c => c.normalized_term === norm)) {
      candidates.push({ term: val, normalized_term: norm, selected: true });
    }
    $('extra-candidate-input').value = '';
    renderCandidatesPanel();
  });

  $('btn-merge-selected').addEventListener('click', () => {
    const selIndices = candidates.map((c, i) => (c.selected ? i : -1)).filter(i => i >= 0);
    if (selIndices.length < 2) {
      showInlineMsg('save-words-feedback', 'Chọn ít nhất 2 thẻ để gộp thành cụm từ.', 'warn');
      return;
    }
    const mergedTerm = selIndices.map(i => candidates[i].term).join(' ');
    const firstIdx = selIndices[0];
    const selSet = new Set(selIndices);
    const nextList = [];
    candidates.forEach((c, idx) => {
      if (idx === firstIdx) {
        nextList.push({ term: mergedTerm, normalized_term: mergedTerm.toLowerCase().replace(/\s+/g, ' '), selected: true });
      } else if (!selSet.has(idx)) {
        nextList.push(c);
      }
    });
    candidates = nextList;
    showInlineMsg('save-words-feedback', '');
    renderCandidatesPanel();
  });

  $('btn-split-selected').addEventListener('click', () => {
    const nextList = [];
    for (const c of candidates) {
      if (c.selected && c.term.includes(' ')) {
        for (const piece of c.term.split(/\s+/).filter(Boolean)) {
          nextList.push({ term: piece, normalized_term: piece.toLowerCase(), selected: true });
        }
      } else {
        nextList.push(c);
      }
    }
    candidates = nextList;
    renderCandidatesPanel();
  });

  $('btn-save-to-lesson').addEventListener('click', saveSelectedCandidatesToLesson);

  // Màn 2: Buổi học, Sửa từ, Học từ 3 lượt & Luyện đọc
  $('btn-lessons-go-import').addEventListener('click', () => navigateTo('import'));
  $('btn-empty-go-import').addEventListener('click', () => navigateTo('import'));
  $('link-empty-go-import').addEventListener('click', e => {
    e.preventDefault();
    navigateTo('import');
  });

  $('btn-study-all-lesson').addEventListener('click', () => {
    const lesson = getActiveLesson();
    if (!lesson) return;
    startStudySession(flattenLessonItems(lesson));
  });

  $('btn-refresh-lesson-meanings').addEventListener('click', async () => {
    const lesson = getActiveLesson();
    if (!lesson) return;
    if (!navigator.onLine) {
      showInlineMsg('lesson-refresh-msg', 'Cần kết nối mạng để làm mới nghĩa từ điển.', 'error');
      return;
    }
    const btn = $('btn-refresh-lesson-meanings');
    btn.disabled = true;
    btn.textContent = 'Đang tra lại...';
    showInlineMsg('lesson-refresh-msg', 'Đang tra lại nghĩa đầy đủ, IPA và câu ví dụ cho toàn bộ từ trong buổi học...', 'info');
    try {
      const res = await apiRequest('/api/lessons/refresh-dictionary', {
        method: 'POST',
        body: { lesson_id: lesson.id }
      });
      const idx = lessons.findIndex(l => l.id === res.lesson.id);
      if (idx >= 0) lessons[idx] = res.lesson;
      lastSyncedIso = res.synced_at || new Date().toISOString();
      if (learner) await saveUserCache(learner.user_id, 'lessons', lessons);
      renderNotebookView();
      showInlineMsg('lesson-refresh-msg', 'Đã cập nhật đầy đủ nghĩa tiếng Việt, IPA và câu ví dụ!', 'success');
    } catch (err) {
      showInlineMsg('lesson-refresh-msg', err.message || 'Chưa làm mới được nghĩa từ điển.', 'error');
    } finally {
      btn.disabled = false;
      btn.textContent = 'Làm mới nghĩa';
    }
  });

  $('btn-close-word-action').addEventListener('click', () => showLessonsSubView('notebook'));
  $('btn-go-study-item').addEventListener('click', () => {
    if (!selectedWordItem) return;
    const lesson = getActiveLesson();
    const others = flattenLessonItems(lesson).filter(x => x.id !== selectedWordItem.id && (x.completed_round || 0) < 3);
    // Đưa mục được chọn lên đầu hàng chờ, kèm tối đa 3 mục khác trong buổi học để đảm bảo giãn cách Lượt 3 tự nhiên
    startStudySession([selectedWordItem, ...others.slice(0, 3)]);
  });

  $('btn-go-voice-item').addEventListener('click', () => {
    if (selectedWordItem) openVoicePractice(selectedWordItem);
  });

  $('btn-relookup-word').addEventListener('click', async () => {
    if (!selectedWordItem) return;
    if (!navigator.onLine) {
      showInlineMsg('word-action-msg', 'Cần kết nối mạng để tra lại từ điển.', 'error');
      return;
    }
    const btn = $('btn-relookup-word');
    btn.disabled = true;
    const editedTerm = $('edit-word-term').value.trim() || selectedWordItem.term;
    showInlineMsg('word-action-msg', `Đang tra lại từ điển cho "${editedTerm}"...`, 'info');
    try {
      const res = await apiRequest('/api/words/relookup', {
        method: 'POST',
        body: { word_id: selectedWordItem.id, term: editedTerm }
      });
      selectedWordItem = res.word;
      updateWordInLocalLessons(res.word);
      openWordActionPanel(res.word);
      showInlineMsg('word-action-msg', 'Đã cập nhật nghĩa, IPA và câu ví dụ mới nhất!', 'success');
      renderNotebookView();
    } catch (err) {
      showInlineMsg('word-action-msg', err.message || 'Không tra lại được từ điển.', 'error');
    } finally {
      btn.disabled = false;
    }
  });

  $('btn-delete-word').addEventListener('click', async () => {
    if (!selectedWordItem) return;
    if (!navigator.onLine) {
      showInlineMsg('word-action-msg', 'Cần kết nối mạng để xóa mục từ trên máy chủ.', 'error');
      return;
    }
    const btn = $('btn-delete-word');
    btn.disabled = true;
    try {
      const res = await apiRequest('/api/words/delete', {
        method: 'POST',
        body: { word_id: selectedWordItem.id }
      });
      lessons = res.lessons || [];
      if (!lessons.some(l => l.id === activeLessonId)) {
        activeLessonId = lessons[0]?.id || null;
      }
      lastSyncedIso = res.synced_at || new Date().toISOString();
      if (learner) await saveUserCache(learner.user_id, 'lessons', lessons);
      selectedWordItem = null;
      showLessonsSubView('notebook');
      renderNotebookView();
    } catch (err) {
      showInlineMsg('word-action-msg', err.message || 'Không xóa được mục từ.', 'error');
    } finally {
      btn.disabled = false;
    }
  });

  $('btn-toggle-edit-word').addEventListener('click', () => {
    $('edit-word-form').classList.toggle('hidden');
  });

  $('edit-word-form').addEventListener('submit', async e => {
    e.preventDefault();
    if (!selectedWordItem) return;
    try {
      const examples = $('edit-examples-text').value.split(/\r?\n/).map(s => s.trim()).filter(Boolean);
      const res = await apiRequest('/api/words/update', {
        method: 'POST',
        body: {
          word_id: selectedWordItem.id,
          term: $('edit-word-term').value.trim() || selectedWordItem.term,
          meaning_vi: $('edit-meaning-vi').value,
          meaning_en: $('edit-meaning-en').value,
          ipa_gb: $('edit-ipa-gb').value,
          ipa_us: $('edit-ipa-us').value,
          examples
        }
      });
      selectedWordItem = res.word;
      $('word-action-title').textContent = `${res.word.term}${res.word.pos ? ` (${res.word.pos})` : ''}`;
      updateWordInLocalLessons(res.word);
      showInlineMsg('edit-word-msg', 'Đã cập nhật nội dung mục từ.', 'success');
      renderNotebookView();
    } catch (err) {
      showInlineMsg('edit-word-msg', err.message || 'Không lưu được thay đổi.', 'error');
    }
  });

  $('btn-exit-study').addEventListener('click', () => {
    showLessonsSubView('notebook');
    renderNotebookView();
  });
  $('btn-study-finish-back').addEventListener('click', () => {
    showLessonsSubView('notebook');
    renderNotebookView();
  });

  $('btn-save-quick-meaning').addEventListener('click', async () => {
    const mVi = $('study-quick-meaning-input').value.trim();
    if (!mVi || !currentStudyTask) return;
    try {
      const res = await apiRequest('/api/words/update', {
        method: 'POST',
        body: { word_id: currentStudyTask.word.id, meaning_vi: mVi }
      });
      currentStudyTask.word = res.word;
      updateWordInLocalLessons(res.word);
      presentNextStudyTask();
    } catch (err) {
      alert(err.message || 'Cần kết nối mạng để cập nhật nghĩa từ.');
    }
  });

  $('study-question-form').addEventListener('submit', handleStudyFormSubmit);

  // Luyện đọc BE/AE
  $('btn-exit-voice').addEventListener('click', () => {
    showLessonsSubView('notebook');
    renderNotebookView();
  });

  $('btn-vmode-word').addEventListener('click', () => {
    voiceMode = 'word';
    renderVoicePracticeView();
  });
  $('btn-vmode-sentence').addEventListener('click', () => {
    voiceMode = 'sentence';
    renderVoicePracticeView();
  });

  $('btn-vaccent-gb').addEventListener('click', () => setPreferredAccent('en-GB'));
  $('btn-vaccent-us').addEventListener('click', () => setPreferredAccent('en-US'));

  $('btn-voice-change-example').addEventListener('click', () => {
    if (!selectedWordItem?.examples?.length) return;
    voiceExampleIdx = (voiceExampleIdx + 1) % selectedWordItem.examples.length;
    renderVoicePracticeView();
  });

  $('btn-voice-listen').addEventListener('click', () => {
    const w = selectedWordItem;
    if (!w) return;
    const accent = learner?.preferred_accent || 'en-US';
    if (voiceMode === 'word') {
      const humanUrl = accent === 'en-GB' ? w.audio_gb_url : w.audio_us_url;
      playTextOrUrl(w.term, accent, humanUrl, false, 'voice-audio-source-note');
    } else {
      const ex = (w.examples || [])[voiceExampleIdx % Math.max(1, (w.examples || []).length)];
      if (ex) playTextOrUrl(ex, accent, '', false, 'voice-audio-source-note');
    }
  });

  $('btn-voice-record').addEventListener('click', () => {
    const w = selectedWordItem;
    if (!w) return;
    const accent = learner?.preferred_accent || 'en-US';
    const refText = voiceMode === 'sentence'
      ? (w.examples || [])[voiceExampleIdx % Math.max(1, (w.examples || []).length)]
      : w.term;
    if (!refText) return;

    startMicrophoneCapture({
      locale: accent,
      statusMsgId: 'voice-feedback-msg',
      recordBtnId: 'btn-voice-record',
      stopBtnId: 'btn-voice-stop',
      cancelBtnId: 'btn-voice-cancel',
      onFinishedAudio: async (b64Audio, mimeType, liveTranscript) => {
        try {
          const res = await apiRequest('/api/pronunciation/assess', {
            method: 'POST',
            body: {
              lesson_word_id: w.id,
              mode: voiceMode,
              locale: accent,
              reference_text: refText,
              target_word: w.term,
              audio_base64: b64Audio,
              mime_type: mimeType,
              client_transcript: liveTranscript,
              operation_id: newOperationId()
            }
          });
          showInlineMsg('voice-feedback-msg', '');
          $('voice-score-panel').classList.remove('hidden');
          const band = scoreColorInfo(res.score);
          const kindLabel = res.score_type === 'pronunciation' ? 'Điểm phát âm' : '% khớp văn bản';
          $('voice-score-headline').innerHTML = `<span class="${band.cls}" style="padding: 4px 10px; border-radius: 6px;">${kindLabel} (${escapeHtml(accent)}): ${Math.round(res.score)}% · ${band.label}</span>`;

          const tw = res.feedback?.target_word_result;
          if (voiceMode === 'sentence' && tw && tw.score !== null && tw.score !== undefined) {
            $('voice-target-word-score').textContent = `Kết quả riêng của từ mục tiêu "${w.term}": ${Math.round(tw.score)}%`;
          } else {
            $('voice-target-word-score').textContent = '';
          }

          $('voice-word-breakdown').innerHTML = res.score_type === 'pronunciation'
            ? renderWordScoreCardsHtml(res.feedback?.words || [])
            : '';
          $('voice-score-note').textContent = res.feedback?.note || '';
          refreshLessonsFromServerOrCache();
        } catch (err) {
          showInlineMsg('voice-feedback-msg', err.message || 'Chưa chấm được giọng đọc.', 'error');
        }
      }
    });
  });

  $('btn-voice-stop').addEventListener('click', () => {
    if (mediaRecorder && mediaRecorder.state !== 'inactive') mediaRecorder.stop();
  });
  $('btn-voice-cancel').addEventListener('click', () => {
    recordingCancelled = true;
    if (mediaRecorder && mediaRecorder.state !== 'inactive') mediaRecorder.stop();
  });

  // Xuất Google Docs
  $('btn-open-export').addEventListener('click', openExportScreen);
  $('btn-exit-export').addEventListener('click', () => showLessonsSubView('notebook'));

  $('btn-connect-google').addEventListener('click', async () => {
    try {
      const res = await apiRequest('/api/google/oauth/start');
      window.location.href = res.auth_url;
    } catch (err) {
      showInlineMsg('export-status-msg', err.message || 'Chưa khởi tạo được Google OAuth.', 'error');
    }
  });

  $('btn-export-preview').addEventListener('click', async () => {
    showInlineMsg('export-status-msg', '');
    const lessonId = $('export-lesson-select').value;
    const gmail = $('export-recipient-gmail').value.trim();
    if (!gmail || !gmail.includes('@')) {
      showInlineMsg('export-status-msg', 'Vui lòng nhập địa chỉ Gmail hợp lệ để nhận quyền xem.', 'error');
      return;
    }
    try {
      const res = await apiRequest('/api/exports/preview', {
        method: 'POST',
        body: { lesson_id: lessonId }
      });
      $('export-preview-pre').textContent = res.preview_text;
      $('export-preview-box').classList.remove('hidden');
    } catch (err) {
      showInlineMsg('export-status-msg', err.message || 'Không tạo được bản xem trước.', 'error');
    }
  });

  const runGoogleDocsExport = async () => {
    const lessonId = $('export-lesson-select').value;
    const gmail = $('export-recipient-gmail').value.trim();
    const btn = $('btn-export-confirm');
    btn.disabled = true;
    showInlineMsg('export-status-msg', 'Đang tạo và chia sẻ riêng tư trên Google Docs...', 'info');

    try {
      const res = await apiRequest('/api/exports/google-docs', {
        method: 'POST',
        body: {
          lesson_id: lessonId,
          recipient_email: gmail,
          confirmed: true,
          operation_id: newOperationId()
        }
      });

      if (res.partial_success && res.export) {
        lastExportFailedDoc = res.export;
        showInlineMsg('export-status-msg', res.error?.message || 'Đã tạo Google Docs nhưng chia sẻ bị lỗi.', 'warn');
        $('export-result-actions').classList.remove('hidden');
        $('link-open-gdoc').href = res.export.doc_url;
        $('btn-retry-share-gdoc').classList.remove('hidden');
        return;
      }

      lastExportFailedDoc = null;
      showInlineMsg('export-status-msg', `Đã tạo Google Docs và cấp quyền Người xem cho ${gmail}.`, 'success');
      $('export-result-actions').classList.remove('hidden');
      $('link-open-gdoc').href = res.export.doc_url;
      $('btn-retry-share-gdoc').classList.add('hidden');
    } catch (err) {
      showInlineMsg('export-status-msg', err.message || 'Xuất Google Docs thất bại.', 'error');
    } finally {
      btn.disabled = false;
    }
  };

  $('btn-export-confirm').addEventListener('click', runGoogleDocsExport);
  $('btn-retry-share-gdoc').addEventListener('click', runGoogleDocsExport);

  // Màn 3: Shadowing hằng ngày
  $('shad-history-select').addEventListener('change', e => {
    loadShadowingToday(e.target.value);
  });

  const playCurrentShadowingSentence = () => {
    const s = getCurrentShadowingSentence();
    if (!s) return;
    const accent = learner?.preferred_accent || 'en-US';
    playTextOrUrl(s.text_en, accent, '', shadSlowRate, 'shad-audio-note');
  };

  $('btn-shad-listen').addEventListener('click', playCurrentShadowingSentence);
  $('btn-shad-replay').addEventListener('click', playCurrentShadowingSentence);

  $('btn-shad-gb').addEventListener('click', () => setPreferredAccent('en-GB'));
  $('btn-shad-us').addEventListener('click', () => setPreferredAccent('en-US'));
  $('btn-shad-slow').addEventListener('click', () => {
    shadSlowRate = !shadSlowRate;
    $('btn-shad-slow').setAttribute('aria-pressed', shadSlowRate ? 'true' : 'false');
  });

  $('btn-shad-prev').addEventListener('click', () => {
    if (shadSentenceIdx > 0) {
      stopAllAudioAndRecording();
      shadSentenceIdx -= 1;
      resetShadowingSentenceStepState();
      renderShadowingView();
    }
  });
  $('btn-shad-next').addEventListener('click', () => {
    if (shadowingSet && shadSentenceIdx < shadowingSet.total_sentences - 1) {
      stopAllAudioAndRecording();
      shadSentenceIdx += 1;
      resetShadowingSentenceStepState();
      renderShadowingView();
    }
  });

  // Bước 1 Shadowing: Kiểm tra · Gợi ý 1 từ · Xem đáp án · Bỏ qua
  $('btn-shad-check').addEventListener('click', async () => {
    const s = getCurrentShadowingSentence();
    if (!s) return;
    const typed = $('shad-type-input').value;
    if (!typed.trim()) {
      showInlineMsg('shad-type-msg', 'Vui lòng nghe và nhập nội dung trước khi bấm Kiểm tra.', 'error');
      $('shad-type-input').focus();
      return;
    }
    showInlineMsg('shad-type-msg', '');
    shadCheckedOnce = true;

    const maskView = buildShadowingMaskView(s.text_en, typed, shadRevealedHints, true);
    const newStatus = maskView.allMatched ? 'matched' : 'mismatch';
    s.typing_status = newStatus;
    if (maskView.allMatched) s.answer_revealed = true;

    if (navigator.onLine) {
      try {
        const res = await apiRequest('/api/shadowing/typing', {
          method: 'POST',
          body: {
            sentence_id: s.id,
            typing_status: newStatus,
            answer_revealed: s.answer_revealed
          }
        });
        shadowingSet = res.shadowing_set;
      } catch (_) {}
    } else if (learner) {
      await enqueueOfflineOp(learner.user_id, '/api/shadowing/typing', {
        sentence_id: s.id,
        typing_status: newStatus,
        answer_revealed: s.answer_revealed
      });
      pendingOpsCount = (await listPendingOps(learner.user_id)).length;
      syncState = 'pending';
      updateSyncIndicators();
    }
    renderShadowingView();
  });

  $('btn-shad-hint-word').addEventListener('click', () => {
    const s = getCurrentShadowingSentence();
    if (!s) return;
    const refWords = parseReferenceWords(s.text_en);
    const currentView = buildShadowingMaskView(s.text_en, $('shad-type-input').value, shadRevealedHints, shadCheckedOnce);
    const nextHidden = currentView.tokens.find(t => !t.matched && !shadRevealedHints.has(t.index));
    if (nextHidden !== undefined) {
      shadRevealedHints.add(nextHidden.index);
      const wordLabel = refWords[nextHidden.index]?.display || '';
      announceSR(`Gợi ý vị trí ${nextHidden.index + 1}: ${wordLabel}`);
      renderShadowingStep1(s);
    }
  });

  $('btn-shad-reveal').addEventListener('click', async () => {
    const s = getCurrentShadowingSentence();
    if (!s) return;
    s.answer_revealed = true;
    if (navigator.onLine) {
      try {
        const res = await apiRequest('/api/shadowing/typing', {
          method: 'POST',
          body: { sentence_id: s.id, answer_revealed: true }
        });
        shadowingSet = res.shadowing_set;
      } catch (_) {}
    }
    renderShadowingView();
  });

  $('btn-shad-skip').addEventListener('click', () => {
    // Bỏ qua chuyển sang câu sau mà không tính hoàn thành (Mục 4A.1)
    if (shadowingSet && shadSentenceIdx < shadowingSet.total_sentences - 1) {
      stopAllAudioAndRecording();
      shadSentenceIdx += 1;
      resetShadowingSentenceStepState();
      renderShadowingView();
    }
  });

  $('btn-shad-to-step2').addEventListener('click', () => {
    shadStep = 2;
    showInlineMsg('shad-rec-msg', '');
    renderShadowingView();
  });

  $('btn-shad-back-step1').addEventListener('click', () => {
    stopAllAudioAndRecording();
    shadStep = 1;
    renderShadowingView();
  });

  $('btn-shad-record').addEventListener('click', () => {
    const s = getCurrentShadowingSentence();
    if (!s) return;
    // Dừng tiếng mẫu trước khi bật micro (Mục 4A.2)
    stopAllAudioAndRecording();
    const accent = learner?.preferred_accent || 'en-US';

    startMicrophoneCapture({
      locale: accent,
      statusMsgId: 'shad-rec-msg',
      recordBtnId: 'btn-shad-record',
      stopBtnId: 'btn-shad-rec-stop',
      cancelBtnId: 'btn-shad-rec-cancel',
      onFinishedAudio: async (b64Audio, mimeType, liveTranscript) => {
        try {
          const res = await apiRequest('/api/shadowing/assess', {
            method: 'POST',
            body: {
              sentence_id: s.id,
              locale: accent,
              reference_text: s.text_en,
              audio_base64: b64Audio,
              mime_type: mimeType,
              client_transcript: liveTranscript,
              operation_id: newOperationId()
            }
          });
          shadowingSet = res.shadowing_set;
          lastSyncedIso = res.synced_at || new Date().toISOString();
          if (learner) await saveUserCache(learner.user_id, 'shadowing_today', shadowingSet);
          showInlineMsg('shad-rec-msg', '');
          shadStep = 3;
          renderShadowingView();
        } catch (err) {
          showInlineMsg('shad-rec-msg', err.message || 'Chưa chấm được lượt nói.', 'error');
        }
      }
    });
  });

  $('btn-shad-rec-stop').addEventListener('click', () => {
    if (mediaRecorder && mediaRecorder.state !== 'inactive') mediaRecorder.stop();
  });
  $('btn-shad-rec-cancel').addEventListener('click', () => {
    recordingCancelled = true;
    if (mediaRecorder && mediaRecorder.state !== 'inactive') mediaRecorder.stop();
  });

  $('btn-shad-retry-speak').addEventListener('click', () => {
    shadStep = 2;
    renderShadowingView();
  });

  $('btn-shad-next-sentence').addEventListener('click', () => {
    if (shadowingSet && shadSentenceIdx < shadowingSet.total_sentences - 1) {
      shadSentenceIdx += 1;
    }
    resetShadowingSentenceStepState();
    renderShadowingView();
  });

  // Màn 4: Đồng bộ, Nhập khóa API & Đăng xuất an toàn
  $('btn-sync-retry').addEventListener('click', () => flushOfflineQueueAndSync());

  const refreshSavedApiKeysSummary = async () => {
    if (!navigator.onLine) return;
    try {
      const res = await apiRequest('/api/settings/api-keys');
      capabilities = res.capabilities || capabilities;
      if (res.azure_region) $('api-key-azure-region').value = res.azure_region;
      const list = res.keys || [];
      $('api-saved-summary').textContent = list.length
        ? 'Trạng thái trên máy chủ: ' + list.map(k => `${k.key_name} (${k.masked})`).join(' · ')
        : '';
    } catch (_) {}
  };

  $('btn-toggle-api-keys').addEventListener('click', () => {
    const panel = $('sync-api-keys-panel');
    const willOpen = panel.classList.contains('hidden');
    panel.classList.toggle('hidden', !willOpen);
    $('btn-toggle-api-keys').setAttribute('aria-expanded', willOpen ? 'true' : 'false');
    showInlineMsg('api-keys-msg', '');
    if (willOpen) {
      refreshSavedApiKeysSummary();
      $('api-key-value-input').focus();
    }
  });

  $('api-key-provider-select').addEventListener('change', e => {
    const v = e.target.value;
    $('api-custom-name-wrap').classList.toggle('hidden', v !== 'CUSTOM');
    $('api-azure-extra-wrap').classList.toggle('hidden', v !== 'AZURE_SPEECH_KEY');
    $('api-oxford-extra-wrap').classList.toggle('hidden', v !== 'OXFORD_APP_KEY');
    showInlineMsg('api-keys-msg', '');
  });

  $('sync-api-keys-panel').addEventListener('submit', async e => {
    e.preventDefault();
    if (!navigator.onLine) {
      showInlineMsg('api-keys-msg', 'Cần kết nối mạng tới máy chủ để lưu khóa API.', 'error');
      return;
    }
    const sel = $('api-key-provider-select').value;
    const keyName = sel === 'CUSTOM' ? $('api-key-custom-name').value.trim().toUpperCase() : sel;
    const keyValue = $('api-key-value-input').value.trim();
    if (!keyName) {
      showInlineMsg('api-keys-msg', 'Vui lòng nhập tên biến khóa API.', 'error');
      return;
    }
    const extraFields = {};
    if (sel === 'AZURE_SPEECH_KEY') {
      extraFields.AZURE_SPEECH_REGION = $('api-key-azure-region').value.trim() || 'southeastasia';
    } else if (sel === 'OXFORD_APP_KEY' && $('api-key-oxford-id').value.trim()) {
      extraFields.OXFORD_APP_ID = $('api-key-oxford-id').value.trim();
    }

    const btn = $('btn-save-api-key');
    btn.disabled = true;
    try {
      const res = await apiRequest('/api/settings/api-keys', {
        method: 'POST',
        body: { key_name: keyName, key_value: keyValue, extra_fields: extraFields }
      });
      capabilities = res.capabilities || capabilities;
      $('api-key-value-input').value = '';
      const list = res.keys || [];
      $('api-saved-summary').textContent = list.length
        ? 'Trạng thái trên máy chủ: ' + list.map(k => `${k.key_name} (${k.masked})`).join(' · ')
        : '';
      showInlineMsg(
        'api-keys-msg',
        keyValue ? `Đã lưu khóa ${keyName} trên máy chủ và kích hoạt ngay!` : `Đã xóa khóa ${keyName} trên máy chủ.`,
        'success'
      );
    } catch (err) {
      showInlineMsg('api-keys-msg', err.message || 'Không lưu được khóa API.', 'error');
    } finally {
      btn.disabled = false;
    }
  });

  $('btn-logout').addEventListener('click', async () => {
    if (!learner) return;
    const pending = await listPendingOps(learner.user_id);
    if (pending.length > 0) {
      const ok = confirm(`Còn ${pending.length} thao tác đang chờ đồng bộ chưa gửi lên máy chủ. Đăng xuất ngay bây giờ sẽ xóa dữ liệu chờ trên thiết bị này. Bạn vẫn muốn đăng xuất?`);
      if (!ok) return;
    }
    stopAllAudioAndRecording();
    const uid = learner.user_id;
    try {
      if (navigator.onLine) await apiRequest('/api/auth/logout', { method: 'POST', body: {} });
    } catch (_) {}
    await clearUserSensitiveData(uid);
    sessionStorage.removeItem('mamtu_last_uid');
    learner = null;
    lessons = [];
    shadowingSet = null;
    setCsrfToken('');
    showAuthGate();
  });

  // Tự động đồng bộ khi quay về foreground hoặc khi mạng trở lại (Mục 5 & Mục 6)
  document.addEventListener('visibilitychange', () => {
    if (document.visibilityState === 'hidden') {
      stopAllAudioAndRecording();
    } else if (document.visibilityState === 'visible' && learner) {
      flushOfflineQueueAndSync();
    }
  });

  window.addEventListener('online', () => {
    if (learner) flushOfflineQueueAndSync();
  });
  window.addEventListener('offline', () => {
    if (learner) {
      syncState = 'pending';
      updateSyncIndicators();
    }
  });
}

function registerServiceWorker() {
  if ('serviceWorker' in navigator) {
    window.addEventListener('load', () => {
      navigator.serviceWorker.register('/sw.js').catch(() => {});
    });
  }
}

setupVisualViewportKeyboardGuard();
bindEvents();
registerServiceWorker();
checkInitialSession();

