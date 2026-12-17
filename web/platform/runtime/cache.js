import { ApiError } from '../../sdk/api/client.js';
import { snapshot } from './storage.js';
export class AccountApi {
  transport;
  accountId = null;
  generation = 0;
  constructor(transport) {
    this.transport = transport;
  }
  setAccount(id) {
    this.generation++;
    this.accountId = id;
  }
  async download(path) {
    const generation = this.generation;
    if (!this.transport.download) throw new ApiError('feature_unavailable');
    const value = await this.transport.download(path);
    if (generation !== this.generation) throw new ApiError('authentication_required');
    return value;
  }
  async request(path, method = 'GET', body, key) {
    const owner = this.accountId,
      generation = this.generation;
    const firstPage = path === '/subscriptions' || path === '/subscriptions?limit=50&offset=0';
    try {
      const result = await this.transport.request(path, method, body, key);
      if (generation !== this.generation) throw new ApiError('authentication_required');
      if (owner != null && generation === this.generation && method === 'GET' && firstPage) {
        snapshot(owner, 'subscriptions', result);
        window.dispatchEvent(new Event('subscriptions-synchronized'));
      }
      if (owner != null) window.dispatchEvent(new Event('account-request-succeeded'));
      return result;
    } catch (error) {
      if (
        owner != null &&
        generation === this.generation &&
        method === 'GET' &&
        error instanceof ApiError &&
        (error.code === 'network_unavailable' || error.status >= 500)
      ) {
        const cached = snapshot(owner, 'subscriptions');
        if (cached) {
          let result;
          if (firstPage) result = cached.data;
          else if (/^\/subscriptions\/\d+$/.test(path))
            result = cached.data.items.find((item) => String(item.id) === path.split('/').pop());
          if (result) {
            window.dispatchEvent(new CustomEvent('account-cache-used', { detail: cached.updated }));
            return result;
          }
        }
      }
      throw error;
    }
  }
}
