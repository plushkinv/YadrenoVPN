import { ApiError } from './client.js';
/** A single facade on direct pages, Mini Apps and the administrator's application frame. */
export function moduleApi(api, moduleId) {
  const segment = (value) => {
    if (!/^[a-z][a-z0-9_]{0,63}$/.test(value)) throw new ApiError('invalid_request');
    return value;
  };
  const base = '/modules/' + segment(moduleId);
  return {
    async query(name, inputs = {}) {
      const response = await api.request(
        base + '/queries/' + segment(name) + '?inputs=' + encodeURIComponent(JSON.stringify(inputs))
      );
      return response.result;
    },
    command(name, inputs, key) {
      return api.request(base + '/operations/' + segment(name), 'POST', inputs, key);
    },
    status(operationId) {
      return api.request(base + '/operations/' + encodeURIComponent(operationId));
    },
    upload(file) {
      const body = new FormData();
      body.append('file', file, file.name);
      return api.request(base + '/files', 'POST', body);
    },
    download(fileId) {
      if (!api.download) throw new ApiError('feature_unavailable');
      return api.download(base + '/files/' + encodeURIComponent(fileId));
    },
  };
}
