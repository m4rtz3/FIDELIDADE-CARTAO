/**
 * Marca da plataforma.
 *
 * Antes era um badge de texto "FIDELIDADE" repetido em 5 telas (login,
 * cabeçalho, carimbo...). Centralizar num componente único significa trocar
 * a arte da marca num lugar só — sem isso, a próxima atualização de logo
 * exigiria caçar as mesmas 5 telas de novo.
 *
 * As duas resoluções (logo-40, logo-96) existem porque a mesma imagem em
 * 1532px seria overkill numa badge de cabeçalho e ficaria borrada ampliada
 * na tela de login — servir do tamanho certo evita as duas coisas.
 */

interface Props {
  tamanho?: 'pequeno' | 'grande';
  className?: string;
}

const ALTURAS = { pequeno: 'h-8', grande: 'h-16' } as const;
const ARQUIVOS = { pequeno: '/logo-40.png', grande: '/logo-96.png' } as const;

export function Logo({ tamanho = 'pequeno', className = '' }: Props) {
  return (
    <img
      src={ARQUIVOS[tamanho]}
      alt="Fidelidade"
      className={`-rotate-3 ${ALTURAS[tamanho]} w-auto object-contain ${className}`}
    />
  );
}

export default Logo;
