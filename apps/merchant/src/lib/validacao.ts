/**
 * Validação de CNPJ e senha no cliente.
 *
 * ESPELHO de backend/app/core/cnpj.py e password_policy.py.
 * Isto é feedback para a pessoa enquanto digita — NUNCA a barreira. O servidor
 * roda as mesmas regras no submit, e é lá que a decisão vale.
 */

// ==========================================================================
// CNPJ
// ==========================================================================
const PESOS_DV1 = [5, 4, 3, 2, 9, 8, 7, 6, 5, 4, 3, 2];
const PESOS_DV2 = [6, 5, 4, 3, 2, 9, 8, 7, 6, 5, 4, 3, 2];

export function limparCnpj(valor: string): string {
  return (valor || '').replace(/[^0-9A-Za-z]/g, '').toUpperCase();
}

export function formatarCnpj(valor: string): string {
  const c = limparCnpj(valor).slice(0, 14);
  if (c.length <= 2) return c;
  if (c.length <= 5) return `${c.slice(0, 2)}.${c.slice(2)}`;
  if (c.length <= 8) return `${c.slice(0, 2)}.${c.slice(2, 5)}.${c.slice(5)}`;
  if (c.length <= 12) return `${c.slice(0, 2)}.${c.slice(2, 5)}.${c.slice(5, 8)}/${c.slice(8)}`;
  return `${c.slice(0, 2)}.${c.slice(2, 5)}.${c.slice(5, 8)}/${c.slice(8, 12)}-${c.slice(12)}`;
}

/** Valor do caractere: dígitos viram o próprio número, letras viram 17..42. */
const valorCaractere = (c: string) => c.charCodeAt(0) - 48;

function digito(base: string): number {
  const pesos = base.length === 12 ? PESOS_DV1 : PESOS_DV2;
  const soma = base
    .split('')
    .reduce((acc, c, i) => acc + valorCaractere(c) * pesos[i], 0);
  const resto = soma % 11;
  return resto < 2 ? 0 : 11 - resto;
}

export function calcularDv(base12: string): string {
  const base = base12.toUpperCase();
  const d1 = digito(base);
  return `${d1}${digito(base + d1)}`;
}

export function cnpjTemDvValido(valor: string): boolean {
  const c = limparCnpj(valor);
  if (c.length !== 14) return false;
  if (!/^[0-9A-Z]{12}[0-9]{2}$/.test(c)) return false;
  if (new Set(c).size === 1) return false; // 00000000000000 e afins
  return c.slice(12) === calcularDv(c.slice(0, 12));
}

// ==========================================================================
// Senha
// ==========================================================================
export const TAMANHO_MINIMO_SENHA = 10;
const MIN_TRECHO_COMUM = 5;

const COMUNS = [
  '123456789', '1234567890', '12345678', 'senha123', 'senha@123',
  'password', 'password1', 'password123', 'qwerty123', 'abc12345',
  'admin123', 'brasil123', 'mudar123', 'trocar123', 'acesso123',
  '1q2w3e4r', '1qaz2wsx', 'iloveyou', 'corinthians', 'flamengo',
];

const SEQUENCIAS = [
  '0123456789',
  'abcdefghijklmnopqrstuvwxyz',
  'qwertyuiop',
  'asdfghjkl',
  'zxcvbnm',
];

export interface ResultadoSenha {
  valida: boolean;
  forca: number; // 0 a 4
  requisitos: Record<string, boolean>;
  erros: string[];
}

function normalizar(texto: string): string {
  return (texto || '')
    .normalize('NFKD')
    .replace(/[\u0300-\u036f]/g, '')
    .toLowerCase();
}

function temSequencia(senha: string, tamanho = 4): boolean {
  const baixa = senha.toLowerCase();
  return SEQUENCIAS.some((serie) => {
    for (let i = 0; i <= serie.length - tamanho; i++) {
      const trecho = serie.slice(i, i + tamanho);
      const invertido = trecho.split('').reverse().join('');
      if (baixa.includes(trecho) || baixa.includes(invertido)) return true;
    }
    return false;
  });
}

/** Maior pedaço idêntico entre duas strings. */
function maiorTrechoComum(a: string, b: string): number {
  if (!a || !b) return 0;
  let anterior = new Array(b.length + 1).fill(0);
  let melhor = 0;
  for (let i = 1; i <= a.length; i++) {
    const atual = new Array(b.length + 1).fill(0);
    for (let j = 1; j <= b.length; j++) {
      if (a[i - 1] === b[j - 1]) {
        atual[j] = anterior[j - 1] + 1;
        if (atual[j] > melhor) melhor = atual[j];
      }
    }
    anterior = atual;
  }
  return melhor;
}

function fragmentosDoContexto(contexto: Record<string, string | undefined>): string[] {
  const fragmentos: string[] = [];
  for (const [chave, valor] of Object.entries(contexto)) {
    if (!valor) continue;
    if (chave === 'cnpj') {
      const digitos = valor.replace(/\D/g, '');
      if (digitos.length >= 8) fragmentos.push(digitos.slice(0, 8));
      continue;
    }
    let normalizado = normalizar(valor);
    if (chave === 'email') normalizado = normalizado.split('@')[0];
    fragmentos.push(...normalizado.split(/[^a-z0-9]+/).filter((p) => p.length >= 4));
  }
  return fragmentos;
}

export function avaliarSenha(
  senha: string,
  contexto: Record<string, string | undefined> = {},
): ResultadoSenha {
  const s = senha || '';

  const requisitos: Record<string, boolean> = {
    tamanho: s.length >= TAMANHO_MINIMO_SENHA,
    minuscula: /[a-z]/.test(s),
    maiuscula: /[A-Z]/.test(s),
    numero: /\d/.test(s),
    especial: /[^A-Za-z0-9]/.test(s),
  };

  const erros: string[] = [];
  if (!requisitos.tamanho) erros.push(`Use pelo menos ${TAMANHO_MINIMO_SENHA} caracteres.`);
  if (!requisitos.minuscula) erros.push('Inclua ao menos uma letra minúscula.');
  if (!requisitos.maiuscula) erros.push('Inclua ao menos uma letra maiúscula.');
  if (!requisitos.numero) erros.push('Inclua ao menos um número.');
  if (!requisitos.especial) erros.push('Inclua ao menos um caractere especial.');

  const baixa = normalizar(s);

  const semComum = !COMUNS.some((c) => baixa.includes(c));
  if (!semComum) erros.push('Esta senha contém uma sequência muito comum.');

  const semSequencia = !temSequencia(s);
  if (!semSequencia) erros.push("Evite sequências como '1234' ou 'abcd'.");

  const semRepeticao = !/(.)\1{2,}/.test(s);
  if (!semRepeticao) erros.push('Evite repetir o mesmo caractere várias vezes seguidas.');

  const fragmentos = fragmentosDoContexto(contexto);
  const semContexto = fragmentos.every(
    (f) => maiorTrechoComum(baixa, f) < MIN_TRECHO_COMUM,
  );
  if (!semContexto) erros.push('A senha não pode conter seu e-mail, o nome da loja ou o CNPJ.');

  requisitos.sem_padrao_obvio = semComum && semSequencia && semRepeticao;
  requisitos.sem_dados_pessoais = semContexto;

  return {
    valida: erros.length === 0,
    forca: calcularForca(s, requisitos),
    requisitos,
    erros,
  };
}

function calcularForca(senha: string, requisitos: Record<string, boolean>): number {
  if (!senha) return 0;
  let pontos = Object.values(requisitos).filter(Boolean).length;
  if (senha.length >= 16) pontos += 2;
  else if (senha.length >= 12) pontos += 1;
  if (new Set(senha).size >= 10) pontos += 1;
  return Math.max(0, Math.min(4, pontos - 3));
}
