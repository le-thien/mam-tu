// Bộ nhớ đệm & Hàng chờ thao tác Offline trên IndexedDB (Mục 5 & Mục 6)
// - KHÔNG dùng localStorage làm cơ chế đồng bộ.
// - Tách toàn bộ cache & hàng chờ theo `user_id`.
// - Có cảnh báo khi còn thao tác chờ gửi và dọn sạch toàn bộ dữ liệu tài khoản khi đăng xuất.

const DB_NAME = 'mam_tu_client_db';
const DB_VERSION = 1;

function openClientDB() {
  return new Promise((resolve, reject) => {
    const req = indexedDB.open(DB_NAME, DB_VERSION);
    req.onupgradeneeded = () => {
      const db = req.result;
      if (!db.objectStoreNames.contains('cache_by_user')) {
        db.createObjectStore('cache_by_user', { keyPath: 'cache_key' });
      }
      if (!db.objectStoreNames.contains('outbox_ops')) {
        const store = db.createObjectStore('outbox_ops', { keyPath: 'operation_id' });
        store.createIndex('by_user', 'user_id', { unique: false });
      }
    };
    req.onsuccess = () => resolve(req.result);
    req.onerror = () => reject(req.error);
  });
}

export function newOperationId() {
  if (crypto && typeof crypto.randomUUID === 'function') {
    return crypto.randomUUID();
  }
  return `op-${Date.now()}-${Math.random().toString(36).slice(2, 10)}`;
}

export async function saveUserCache(userId, namespace, data) {
  if (!userId) return;
  const db = await openClientDB();
  return new Promise((resolve, reject) => {
    const tx = db.transaction('cache_by_user', 'readwrite');
    tx.objectStore('cache_by_user').put({
      cache_key: `${userId}:${namespace}`,
      user_id: userId,
      namespace,
      data,
      updated_at: new Date().toISOString()
    });
    tx.oncomplete = () => resolve();
    tx.onerror = () => reject(tx.error);
  });
}

export async function loadUserCache(userId, namespace) {
  if (!userId) return null;
  const db = await openClientDB();
  return new Promise((resolve, reject) => {
    const tx = db.transaction('cache_by_user', 'readonly');
    const req = tx.objectStore('cache_by_user').get(`${userId}:${namespace}`);
    req.onsuccess = () => resolve(req.result ? req.result.data : null);
    req.onerror = () => reject(req.error);
  });
}

export async function enqueueOfflineOp(userId, endpoint, payload, operationId = newOperationId()) {
  const db = await openClientDB();
  const record = {
    operation_id: operationId,
    user_id: userId,
    endpoint,
    payload: { ...payload, operation_id: operationId },
    created_at: new Date().toISOString()
  };
  return new Promise((resolve, reject) => {
    const tx = db.transaction('outbox_ops', 'readwrite');
    tx.objectStore('outbox_ops').put(record);
    tx.oncomplete = () => resolve(record);
    tx.onerror = () => reject(tx.error);
  });
}

export async function listPendingOps(userId) {
  if (!userId) return [];
  const db = await openClientDB();
  return new Promise((resolve, reject) => {
    const tx = db.transaction('outbox_ops', 'readonly');
    const idx = tx.objectStore('outbox_ops').index('by_user');
    const req = idx.getAll(IDBKeyRange.only(userId));
    req.onsuccess = () => {
      const list = req.result || [];
      list.sort((a, b) => a.created_at.localeCompare(b.created_at));
      resolve(list);
    };
    req.onerror = () => reject(req.error);
  });
}

export async function removePendingOp(operationId) {
  const db = await openClientDB();
  return new Promise((resolve, reject) => {
    const tx = db.transaction('outbox_ops', 'readwrite');
    tx.objectStore('outbox_ops').delete(operationId);
    tx.oncomplete = () => resolve();
    tx.onerror = () => reject(tx.error);
  });
}

export async function clearUserSensitiveData(userId) {
  if (!userId) return;
  const db = await openClientDB();
  return new Promise((resolve, reject) => {
    const tx = db.transaction(['cache_by_user', 'outbox_ops'], 'readwrite');
    const cacheStore = tx.objectStore('cache_by_user');
    const outboxStore = tx.objectStore('outbox_ops');

    const cReq = cacheStore.openCursor();
    cReq.onsuccess = e => {
      const cursor = e.target.result;
      if (cursor) {
        if (cursor.value.user_id === userId) cursor.delete();
        cursor.continue();
      }
    };

    const oReq = outboxStore.index('by_user').openCursor(IDBKeyRange.only(userId));
    oReq.onsuccess = e => {
      const cursor = e.target.result;
      if (cursor) {
        cursor.delete();
        cursor.continue();
      }
    };

    tx.oncomplete = () => resolve();
    tx.onerror = () => reject(tx.error);
  });
}

