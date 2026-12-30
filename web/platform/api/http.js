import { ApiError } from '../../sdk/api/client.js';
/** No mutation retry, speculative completion, or offline mutation queue. */
export class HttpApi {
  csrf = document.cookie.split('; ').find((value) => value.startsWith('__Host-yadreno_csrf=')) ?? '';
  async request(path, method = 'GET', body, idempotencyKey) {
    return this.perform(path, method, body, idempotencyKey);
  }
  async download(path) {
    return this.perform(path, 'GET', undefined, undefined, true);
  }
  async perform(path, method, body, idempotencyKey, binary = false) {
    if (!path.startsWith('/') || path.startsWith('//') || path.includes('\\') || path.includes('#'))
      throw new ApiError('invalid_request');
    const headers = { Accept: 'application/json' };
    let expectedCookie = this.csrf;
    const currentCookie = () =>
      document.cookie.split('; ').find((value) => value.startsWith('__Host-yadreno_csrf=')) ?? '';
    const checkIdentity = () => {
      const cookie = currentCookie();
      if (cookie !== expectedCookie) {
        if (cookie !== this.csrf) {
          this.csrf = cookie;
          window.dispatchEvent(new Event('account-changed'));
        }
        throw new ApiError('authentication_required');
      }
    };
    checkIdentity();
    if (method === 'GET' && !navigator.onLine) throw new ApiError('network_unavailable', true);
    if (method === 'POST') {
      if (!navigator.onLine) throw new ApiError('offline');
      if (!(body instanceof FormData)) headers['Content-Type'] = 'application/json';
      const csrf = document.cookie.split('; ').find((value) => value.startsWith('__Host-yadreno_csrf='));
      if (csrf) headers['X-CSRF-Token'] = decodeURIComponent(csrf.slice(csrf.indexOf('=') + 1));
      if (idempotencyKey) headers['Idempotency-Key'] = idempotencyKey;
    }
    let response, value;
    const controller = new AbortController();
    // Let the server return its classified failure after the 45 s Hub read budget.
    const stateRead = method === 'GET' && path === '/admin/ui/editor';
    const timeoutMs = body instanceof FormData || binary ? 120000 : stateRead ? 50000 : 15000;
    const timeout = setTimeout(() => controller.abort(), timeoutMs);
    try {
      response = await fetch('/api/v1' + path, {
        method,
        headers,
        credentials: 'same-origin',
        cache: 'no-store',
        signal: controller.signal,
        body: method === 'POST' ? (body instanceof FormData ? body : JSON.stringify(body ?? {})) : undefined,
      });
      if (
        method === 'POST' &&
        [
          '/auth/login',
          '/auth/register',
          '/auth/telegram',
          '/auth/telegram/web/finish',
          '/account/telegram/link/finish',
          '/account/credentials',
          '/auth/logout',
          '/auth/password/reset',
        ].includes(path)
      )
        expectedCookie = this.csrf = currentCookie();
      else checkIdentity();
      try {
        value = binary && response.ok ? await response.blob() : await response.json();
      } catch {
        throw new ApiError('invalid_response', true, response.status);
      }
      checkIdentity();
    } catch (error) {
      if (error instanceof ApiError) throw error;
      throw new ApiError('network_unavailable', true);
    } finally {
      clearTimeout(timeout);
    }
    if (!response.ok) {
      const error = value;
      if (
        response.status === 401 &&
        ['authentication_required', 'reauthentication_required'].includes(error.code ?? '')
      )
        window.dispatchEvent(new Event('account-expired'));
      throw new ApiError(
        error.code ?? 'request_failed',
        Boolean(error.retryable),
        response.status,
        error.details,
        error.operation_id
      );
    }
    if (method === 'POST' && value && typeof value === 'object' && 'ok' in value && value.ok === false) {
      const rejected = value;
      throw new ApiError(
        rejected.reason ?? rejected.error ?? 'action_unavailable',
        Boolean(rejected.retryable),
        response.status
      );
    }
    return value;
  }
}
