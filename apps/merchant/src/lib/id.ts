/**
 * Gera um identificador único para chave de idempotência.
 *
 * `crypto.randomUUID` só existe em contexto seguro (HTTPS ou localhost). O
 * atendente abre o link do QR por `http://192.168.x.x`, que NÃO é contexto
 * seguro — e a chamada estoura com "randomUUID is not a function". Por isso o
 * fallback, que usa `crypto.getRandomValues` (disponível em HTTP) e, no pior
 * caso, `Math.random`.
 *
 * Aqui isso é aceitável: a chave só precisa não repetir entre requisições da
 * mesma pessoa, não é segredo nem token de autenticação.
 */
export function novoId(): string {
  const c = globalThis.crypto;

  if (typeof c?.randomUUID === 'function') {
    return c.randomUUID();
  }

  if (typeof c?.getRandomValues === 'function') {
    const bytes = c.getRandomValues(new Uint8Array(16));
    // Marca como UUID v4, para o formato continuar válido.
    bytes[6] = (bytes[6] & 0x0f) | 0x40;
    bytes[8] = (bytes[8] & 0x3f) | 0x80;
    const hex = Array.from(bytes, (b) => b.toString(16).padStart(2, '0')).join('');
    return `${hex.slice(0, 8)}-${hex.slice(8, 12)}-${hex.slice(12, 16)}-${hex.slice(16, 20)}-${hex.slice(20)}`;
  }

  return `${Date.now().toString(16)}-${Math.random().toString(16).slice(2, 14)}`;
}
