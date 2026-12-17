export class ApiError extends Error {
  code;
  retryable;
  status;
  details;
  operationId;
  constructor(code, retryable = false, status = 0, details = {}, operationId) {
    super(code);
    this.code = code;
    this.retryable = retryable;
    this.status = status;
    this.details = details;
    this.operationId = operationId;
  }
}
export function mutationKey() {
  return crypto.randomUUID();
}
export { moduleApi } from './modules.js';
