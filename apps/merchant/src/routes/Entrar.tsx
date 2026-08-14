import { useEffect, useMemo, useRef, useState } from 'react';
import { auth, sessao, ErroApi, api, type Loja } from '../lib/api';
import {
  avaliarSenha,
  formatarCnpj,
  limparCnpj,
  cnpjTemDvValido,
  type ResultadoSenha,
} from '../lib/validacao';
import Logo from '../components/Logo';

interface ConsultaCnpj {
  cnpj: string;
  cnpj_formatado: string;
  status: string;
  valido: boolean;
  disponivel: boolean;
  razao_social: string | null;
  nome_fantasia: string | null;
  situacao: string | null;
  municipio: string | null;
  uf: string | null;
  mensagem: string | null;
}

export function Entrar({ aoEntrar }: { aoEntrar: () => void }) {
  const [modo, setModo] = useState<'entrar' | 'cadastrar' | 'esqueci' | 'redefinir'>('entrar');
  const [email, setEmail] = useState('');
  const [senha, setSenha] = useState('');
  const [nome, setNome] = useState('');
  const [cnpj, setCnpj] = useState('');
  const [razao, setRazao] = useState('');
  const [fantasia, setFantasia] = useState('');
  const [lojas, setLojas] = useState<Loja[]>([]);
  const [erro, setErro] = useState<string | null>(null);
  const [ocupado, setOcupado] = useState(false);
  const [emailReset, setEmailReset] = useState('');
  const [codigoReset, setCodigoReset] = useState('');
  const [novaSenha, setNovaSenha] = useState('');
  const [dicaReset, setDicaReset] = useState<string | null>(null);

  // --- CNPJ ---
  const [consulta, setConsulta] = useState<ConsultaCnpj | null>(null);
  const [consultando, setConsultando] = useState(false);
  const [erroCnpj, setErroCnpj] = useState<string | null>(null);
  const ultimoConsultado = useRef('');

  const digitosCnpj = limparCnpj(cnpj);
  const cnpjCompleto = digitosCnpj.length === 14;
  const dvOk = cnpjCompleto && cnpjTemDvValido(digitosCnpj);

  // Consulta a Receita quando o CNPJ fica completo E passa nos dígitos
  // verificadores. Checar o DV antes evita queimar chamada de rede a cada
  // tecla — e o DV pega a maioria dos erros de digitação sozinho.
  useEffect(() => {
    if (modo !== 'cadastrar') return;
    if (!dvOk) {
      setConsulta(null);
      setErroCnpj(cnpjCompleto ? 'CNPJ inválido — confira os números.' : null);
      return;
    }
    if (ultimoConsultado.current === digitosCnpj) return;

    const timer = setTimeout(async () => {
      ultimoConsultado.current = digitosCnpj;
      setConsultando(true);
      setErroCnpj(null);
      try {
        const dados = await api.get<ConsultaCnpj>(`/auth/cnpj/${digitosCnpj}`);
        setConsulta(dados);
        // Razão social digitada à mão diverge da Receita cedo ou tarde.
        // Se a Receita respondeu, ela manda.
        if (dados.razao_social) setRazao(dados.razao_social);
        if (dados.nome_fantasia && !fantasia) setFantasia(dados.nome_fantasia);
      } catch (e) {
        setErroCnpj(e instanceof ErroApi ? e.message : 'Não deu para consultar o CNPJ.');
      } finally {
        setConsultando(false);
      }
    }, 400);
    return () => clearTimeout(timer);
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [digitosCnpj, dvOk, modo]);

  // --- Senha ---
  // Avaliada localmente só para feedback: a mesma regra roda no servidor.
  const forcaSenha: ResultadoSenha = useMemo(
    () => avaliarSenha(senha, { email, loja: fantasia, cnpj: digitosCnpj }),
    [senha, email, fantasia, digitosCnpj],
  );

  const podeEnviar =
    modo === 'entrar'
      ? email.length > 0 && senha.length > 0
      : dvOk &&
        consulta?.valido !== false &&
        consulta?.disponivel !== false &&
        forcaSenha.valida &&
        nome.trim().length >= 2 &&
        razao.trim().length >= 2 &&
        fantasia.trim().length >= 2;

  const forcaNovaSenha = useMemo(
    () => avaliarSenha(novaSenha, { email: emailReset }),
    [novaSenha, emailReset],
  );

  const pedirCodigoReset = async () => {
    if (!emailReset.trim()) {
      setErro('Informe o e-mail da sua conta.');
      return;
    }
    setOcupado(true);
    setErro(null);
    try {
      const r = await auth.esqueciSenha(emailReset.trim());
      setModo('redefinir');
      setDicaReset(r.codigo_de_teste ? `Código para teste: ${r.codigo_de_teste}` : null);
    } catch (e) {
      setErro(e instanceof ErroApi ? e.message : 'Não deu para enviar o código.');
    } finally {
      setOcupado(false);
    }
  };

  const confirmarNovaSenha = async () => {
    if (!forcaNovaSenha.valida) {
      setErro('A senha nova ainda não atende aos requisitos.');
      return;
    }
    setOcupado(true);
    setErro(null);
    try {
      const resposta = await auth.redefinirSenha(emailReset.trim(), codigoReset.trim(), novaSenha);
      sessao.salvar(resposta);
      aoEntrar();
    } catch (e) {
      setErro(e instanceof ErroApi ? e.message : 'Não deu para trocar a senha.');
    } finally {
      setOcupado(false);
    }
  };

  const submeter = async (tenantId?: string) => {
    setOcupado(true);
    setErro(null);
    try {
      const resposta =
        modo === 'entrar'
          ? await auth.entrar(email, senha, tenantId)
          : await auth.cadastrar({
              email,
              full_name: nome,
              password: senha,
              cnpj: digitosCnpj,
              legal_name: razao,
              trade_name: fantasia,
            });

      if (!resposta.access_token && resposta.available_tenants.length > 1) {
        setLojas(resposta.available_tenants);
        return;
      }
      sessao.salvar(resposta);
      aoEntrar();
    } catch (e) {
      setErro(e instanceof ErroApi ? e.message : 'Não deu para continuar.');
    } finally {
      setOcupado(false);
    }
  };

  if (modo === 'esqueci' || modo === 'redefinir') {
    return (
      <Moldura
        titulo={modo === 'esqueci' ? 'Esqueceu a senha?' : 'Nova senha'}
        subtitulo={
          modo === 'esqueci'
            ? 'Informe o e-mail da sua conta. Enviamos um código.'
            : `Digite o código enviado para ${emailReset} e escolha uma nova senha.`
        }
      >
        {modo === 'esqueci' ? (
          <div className="space-y-3">
            <div>
              <label className="rotulo" htmlFor="email-reset">E-mail</label>
              <input
                id="email-reset"
                type="email"
                className="campo"
                value={emailReset}
                onChange={(e) => setEmailReset(e.target.value)}
                onKeyDown={(e) => e.key === 'Enter' && void pedirCodigoReset()}
                autoFocus
              />
            </div>
            {erro && <p className="text-sm text-carimbo">{erro}</p>}
            <button onClick={() => void pedirCodigoReset()} className="btn-primario w-full" disabled={ocupado}>
              {ocupado ? 'Enviando…' : 'Enviar código'}
            </button>
          </div>
        ) : (
          <div className="space-y-3">
            <div>
              <label className="rotulo" htmlFor="codigo-reset">Código de 6 dígitos</label>
              <input
                id="codigo-reset"
                className="campo text-center font-mono text-2xl tracking-[0.4em]"
                inputMode="numeric"
                maxLength={7}
                placeholder="000000"
                value={codigoReset}
                onChange={(e) => setCodigoReset(e.target.value)}
                autoFocus
              />
            </div>
            {dicaReset && (
              <p className="rounded-lg bg-papel-sombra/60 px-3 py-2 font-mono text-xs text-grafite/70">
                {dicaReset}
              </p>
            )}
            <div>
              <label className="rotulo" htmlFor="nova-senha">Nova senha</label>
              <input
                id="nova-senha"
                type="password"
                className="campo"
                value={novaSenha}
                onChange={(e) => setNovaSenha(e.target.value)}
                onKeyDown={(e) => e.key === 'Enter' && void confirmarNovaSenha()}
              />
              {novaSenha.length > 0 && <ForcaDaSenha resultado={forcaNovaSenha} />}
            </div>
            {erro && <p className="text-sm text-carimbo">{erro}</p>}
            <button onClick={() => void confirmarNovaSenha()} className="btn-primario w-full" disabled={ocupado}>
              {ocupado ? 'Trocando…' : 'Trocar senha e entrar'}
            </button>
          </div>
        )}
        <button
          onClick={() => { setModo('entrar'); setErro(null); }}
          className="mt-4 w-full text-sm text-tinta underline underline-offset-4"
        >
          Voltar para o login
        </button>
      </Moldura>
    );
  }

  if (lojas.length > 1) {
    return (
      <Moldura titulo="Qual loja?" subtitulo="Sua conta opera mais de um CNPJ.">
        <ul className="space-y-2">
          {lojas.map((loja) => (
            <li key={loja.id}>
              <button onClick={() => void submeter(loja.id)} className="btn-secundario w-full justify-between">
                <span>{loja.trade_name}</span>
                <span className="font-mono text-xs uppercase text-grafite/50">{loja.role}</span>
              </button>
            </li>
          ))}
        </ul>
      </Moldura>
    );
  }

  return (
    <Moldura
      titulo={modo === 'entrar' ? 'Entrar no painel' : 'Criar sua loja'}
      subtitulo={
        modo === 'entrar'
          ? 'Gerencie os cartões fidelidade do seu estabelecimento.'
          : 'Comece pelo CNPJ. Você cria os cartões em seguida.'
      }
    >
      <form
        className="space-y-3"
        onSubmit={(e) => {
          e.preventDefault();
          void submeter();
        }}
      >
        {modo === 'cadastrar' && (
          <>
            <div>
              <label className="rotulo" htmlFor="nome">Seu nome</label>
              <input id="nome" className="campo" value={nome} onChange={(e) => setNome(e.target.value)} required />
            </div>

            <div>
              <label className="rotulo" htmlFor="cnpj">CNPJ</label>
              <input
                id="cnpj"
                className="campo font-mono"
                inputMode="numeric"
                value={cnpj}
                maxLength={18}
                placeholder="00.000.000/0000-00"
                onChange={(e) => setCnpj(formatarCnpj(e.target.value))}
                aria-invalid={cnpjCompleto && !dvOk}
                aria-describedby="cnpj-status"
                required
              />
              <div id="cnpj-status" aria-live="polite">
                <StatusCnpj consultando={consultando} erro={erroCnpj} consulta={consulta} />
              </div>
            </div>

            <div>
              <label className="rotulo" htmlFor="razao">
                Razão social
                {consulta?.razao_social && (
                  <span className="ml-1 font-normal normal-case tracking-normal text-grafite/50">
                    · da Receita
                  </span>
                )}
              </label>
              <input
                id="razao"
                className="campo"
                value={razao}
                onChange={(e) => setRazao(e.target.value)}
                readOnly={Boolean(consulta?.razao_social)}
                required
              />
            </div>

            <div>
              <label className="rotulo" htmlFor="fantasia">Nome que o cliente vê</label>
              <input
                id="fantasia"
                className="campo"
                value={fantasia}
                onChange={(e) => setFantasia(e.target.value)}
                placeholder="Café da Esquina"
                required
              />
            </div>
          </>
        )}

        <div>
          <label className="rotulo" htmlFor="email">E-mail</label>
          <input id="email" type="email" className="campo" value={email} onChange={(e) => setEmail(e.target.value)} required />
        </div>

        <div>
          <label className="rotulo" htmlFor="senha">Senha</label>
          <input
            id="senha"
            type="password"
            className="campo"
            value={senha}
            onChange={(e) => setSenha(e.target.value)}
            aria-describedby={modo === 'cadastrar' ? 'requisitos-senha' : undefined}
            required
          />
          {modo === 'cadastrar' && senha.length > 0 && <ForcaDaSenha resultado={forcaSenha} />}
        </div>

        {erro && <p className="text-sm text-carimbo">{erro}</p>}

        <button type="submit" className="btn-primario w-full" disabled={ocupado || !podeEnviar}>
          {ocupado ? 'Aguarde…' : modo === 'entrar' ? 'Entrar' : 'Criar loja'}
        </button>
      </form>

      {modo === 'entrar' && (
        <button
          onClick={() => { setModo('esqueci'); setEmailReset(email); setErro(null); }}
          className="mt-2 w-full text-center text-sm text-tinta underline underline-offset-4"
        >
          Esqueci minha senha
        </button>
      )}

      <button
        onClick={() => {
          setModo(modo === 'entrar' ? 'cadastrar' : 'entrar');
          setErro(null);
        }}
        className="mt-4 w-full text-sm text-tinta underline underline-offset-4"
      >
        {modo === 'entrar' ? 'Ainda não tenho loja cadastrada' : 'Já tenho conta'}
      </button>
    </Moldura>
  );
}

function StatusCnpj({
  consultando,
  erro,
  consulta,
}: {
  consultando: boolean;
  erro: string | null;
  consulta: ConsultaCnpj | null;
}) {
  if (erro) return <p className="mt-1.5 text-sm text-carimbo">{erro}</p>;
  if (consultando) return <p className="mt-1.5 text-sm text-grafite/50">Consultando a Receita…</p>;
  if (!consulta) return null;

  if (!consulta.disponivel) {
    return (
      <p className="mt-1.5 text-sm text-carimbo">
        Já existe uma loja com este CNPJ. Entre com sua conta.
      </p>
    );
  }

  if (!consulta.valido) {
    return <p className="mt-1.5 text-sm text-carimbo">{consulta.mensagem}</p>;
  }

  if (consulta.status === 'indisponivel') {
    // Não trava o cadastro: o backend marca a loja como não verificada e a
    // operação revisa depois.
    return (
      <p className="mt-1.5 text-sm text-grafite/60">
        Não deu para consultar a Receita agora. Você pode continuar — confirmamos
        os dados depois.
      </p>
    );
  }

  return (
    <p className="mt-1.5 text-sm text-completo">
      CNPJ ativo{consulta.municipio ? ` · ${consulta.municipio}/${consulta.uf}` : ''}
    </p>
  );
}

const ROTULOS_REQUISITO: Record<string, string> = {
  tamanho: 'Pelo menos 10 caracteres',
  minuscula: 'Uma letra minúscula',
  maiuscula: 'Uma letra maiúscula',
  numero: 'Um número',
  especial: 'Um caractere especial (!@#$%&*)',
  sem_padrao_obvio: 'Sem sequências óbvias (1234, aaaa)',
  sem_dados_pessoais: 'Não contém seu e-mail, loja ou CNPJ',
};

function ForcaDaSenha({ resultado }: { resultado: ResultadoSenha }) {
  const cores = ['bg-carimbo', 'bg-carimbo', 'bg-amber-500', 'bg-tinta-fraca', 'bg-completo'];
  const nomes = ['Muito fraca', 'Fraca', 'Razoável', 'Boa', 'Forte'];

  return (
    <div id="requisitos-senha" className="mt-2 space-y-2">
      <div className="flex items-center gap-2">
        <div className="flex h-1.5 flex-1 gap-1" aria-hidden="true">
          {[0, 1, 2, 3].map((i) => (
            <div
              key={i}
              className={`h-full flex-1 rounded-full transition-colors ${
                i < resultado.forca ? cores[resultado.forca] : 'bg-papel-borda'
              }`}
            />
          ))}
        </div>
        <span className="font-mono text-xs text-grafite/60">{nomes[resultado.forca]}</span>
      </div>

      <ul className="space-y-1">
        {Object.entries(ROTULOS_REQUISITO).map(([chave, rotulo]) => {
          const ok = resultado.requisitos[chave];
          return (
            <li
              key={chave}
              className={`flex items-center gap-2 text-xs ${ok ? 'text-completo' : 'text-grafite/50'}`}
            >
              <span aria-hidden="true" className="font-mono">{ok ? '✓' : '○'}</span>
              <span>{rotulo}</span>
              <span className="sr-only">{ok ? 'atendido' : 'pendente'}</span>
            </li>
          );
        })}
      </ul>
    </div>
  );
}

function Moldura({ titulo, subtitulo, children }: { titulo: string; subtitulo: string; children: React.ReactNode }) {
  return (
    <main className="mx-auto flex min-h-screen max-w-md flex-col justify-center px-6 py-12">
      <div className="mb-8">
        <div className="mb-3 inline-block">
          <Logo tamanho="grande" />
        </div>
        <h1 className="font-display text-3xl font-extrabold tracking-tight text-tinta-forte">{titulo}</h1>
        <p className="mt-1 text-grafite/60">{subtitulo}</p>
      </div>
      <div className="cartela p-6">{children}</div>
    </main>
  );
}

export default Entrar;