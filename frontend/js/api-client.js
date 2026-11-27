// Giao tiếp HTTP/JSON với Backend cùng miền của Mầm Từ (có đính kèm CSRF Token & mã lỗi chuẩn)

let csrfToken = '';

export function setCsrfToken(token) {
  csrfToken = token || '';
}

export class ApiClientError extends Error {
  constructor(code, message, status = 400, payload = null) {
    super(message);
    this.code = code;
    this.status = status;
    this.payload = payload;
  }
}

export async function apiRequest(path, { method = 'GET', body = null, timeoutMs = 28000 } = {}) {
  const controller = new AbortController();
  const timer = setTimeout(() => controller.abort(), timeoutMs);

  const headers = { Accept: 'application/json' };
  if (body !== null) {
    headers['Content-Type'] = 'application/json';
  }
  if (method !== 'GET' && csrfToken) {
    headers['X-CSRF-Token'] = csrfToken;
  }

  let res;
  try {
    res = await fetch(path, {
      method,
      headers,
      credentials: 'same-origin',
      body: body !== null ? JSON.stringify(body) : undefined,
      signal: controller.signal
    });
  } catch (err) {
    clearTimeout(timer);
    if (err && err.name === 'AbortError') {
      throw new ApiClientError('NETWORK_TIMEOUT', 'Yêu cầu quá thời gian chờ. Vui lòng kiểm tra mạng và thử lại.', 0);
    }
    throw new ApiClientError('NETWORK_OFFLINE', 'Không có kết nối mạng tới máy chủ.', 0);
  }
  clearTimeout(timer);

  let data = null;
  try {
    data = await res.json();
  } catch (_) {
    throw new ApiClientError('INVALID_RESPONSE', `Máy chủ phản hồi không hợp lệ (${res.status}).`, res.status);
  }

  // Mã 207 dùng riêng cho trường hợp tạo Google Docs thành công nhưng bước chia sẻ bị lỗi một phần
  if (res.status === 207 && data?.partial_success) {
    return data;
  }

  if (!res.ok || data?.ok === false) {
    const code = data?.error?.code || 'REQUEST_FAILED';
    const message = data?.error?.message || 'Không thực hiện được thao tác.';
    throw new ApiClientError(code, message, res.status, data);
  }

  return data;
}

