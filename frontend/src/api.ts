let csrf = '';
export function setCsrf(value: string) {
  csrf = value;
}
export class ApiError extends Error {
  constructor(
    public code: string,
    message: string,
  ) {
    super(message);
  }
}
export async function api(path: string, method = 'GET', body?: unknown) {
  const res = await fetch('/api/v1' + path, {
    method,
    headers: { 'Content-Type': 'application/json', 'X-CSRF-Token': csrf },
    body: body === undefined ? undefined : JSON.stringify(body),
  });
  const data = await res.json();
  if (!data.ok) throw new ApiError(data.error.code, data.error.message);
  return data.data;
}
export function cryptoId() {
  return (
    globalThis.crypto?.randomUUID?.() ??
    'r-' +
      Date.now().toString(36) +
      '-' +
      Array.from(crypto.getRandomValues(new Uint32Array(3)), (n) => n.toString(36)).join('')
  );
}
