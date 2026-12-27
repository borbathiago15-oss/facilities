// O que as telas dos Cadastros têm em comum (Fase 3a da migração para
// React): a busca dos dados (uma por abertura: depois de cada envio a tela
// se refaz do zero, como a antiga depois do redirecionamento), o envio dos
// formulários e os recados de uma vez só.
//
// Os formulários são os mesmos das telas antigas (os mesmos nomes de campo):
// o envio leva o próprio formulário (FormData) para o MESMO caminho abaixo de
// /api/v1/cadastros, que chama a MESMA ação da antiga. A resposta traz o
// recado (o flash da antiga) e o endereço de volta, já na tela nova.
import { useQuery } from '@tanstack/react-query';
import { type ReactNode, useEffect, useState } from 'react';
import { Link, useLocation, useNavigate } from 'react-router';
import { chamar, enviarBruto } from '../api';
import { Recados } from '../passagem/Recados';

export type Recado = { tipo: string; texto: string; link?: { url: string; rotulo: string } };
export type Resposta = { recados?: Recado[]; destino?: string; error?: string };

const SEM_CONEXAO = 'Sem conexão com o servidor. Confira a internet e tente de novo.';

/** ``/novo/x`` → ``/x`` (o endereço dentro do roteador); os outros, null. */
export function dentroDoRoteador(url: string): string | null {
  return url.startsWith('/novo/') ? url.slice('/novo'.length) : null;
}

/** Os dados da tela: uma busca por abertura (``location.key``), sem cópia. */
export function useDados<T>(api: string) {
  const local = useLocation();
  return useQuery({
    queryKey: ['cadastros', api, local.key],
    queryFn: () => chamar<T>(api),
    gcTime: 0,
    staleTime: Infinity,
    refetchOnReconnect: false,
    retry: false,
  });
}

/** Espera os dados; erro com "Tentar de novo", como as outras telas novas. */
export function Pagina<T>({ api, children }: { api: string; children: (dados: T) => ReactNode }) {
  const q = useDados<T>(api);
  if (q.isPending) return <p className="text-muted" role="status">Carregando…</p>;
  if (q.isError) {
    return (
      <div role="alert">
        <p>{q.error.message}</p>
        <button className="btn btn-primary" type="button" onClick={() => q.refetch()}>Tentar de novo</button>
      </div>
    );
  }
  return <>{children(q.data)}</>;
}

/** Os recados que o envio deixou (vêm no ``state`` da navegação). Lidos, saem
 * do histórico: recarregar a página não os mostra de novo (como o flash). */
export function RecadosDoEnvio() {
  const local = useLocation();
  const [recados] = useState<Recado[]>(() => (local.state as { recados?: Recado[] } | null)?.recados || []);
  useEffect(() => {
    const h = window.history.state;
    if (h && h.usr) window.history.replaceState({ ...h, usr: null }, '');
  }, []);
  return <Recados servidor={recados} />;
}

/** O caminho de migalhas do topo (o ``breadcrumb`` das telas antigas). */
export function Migalhas({ itens }: { itens: [string, string | null][] }) {
  if (!itens.length) return null;
  return (
    <nav aria-label="breadcrumb"><ol className="breadcrumb">
      {itens.map(([rotulo, url], n) => (url
        ? <li className="breadcrumb-item" key={n}><Ir href={url}>{rotulo}</Ir></li>
        : <li className="breadcrumb-item active" aria-current="page" key={n}>{rotulo}</li>))}
    </ol></nav>
  );
}

/** Link: tela nova navega sem recarregar; tela antiga (ou PDF) abre normal. */
export function Ir({ href, children, ...resto }: { href: string; children: ReactNode } &
  Omit<React.AnchorHTMLAttributes<HTMLAnchorElement>, 'href'>) {
  const dentro = dentroDoRoteador(href);
  if (dentro !== null && !resto.target) return <Link to={dentro} {...resto}>{children}</Link>;
  return <a href={href} {...resto}>{children}</a>;
}

/** Leva ao endereço de volta com os recados; tela antiga, navega normal. */
export function useIr() {
  const navegar = useNavigate();
  return (destino: string, recados: Recado[] = []) => {
    const dentro = dentroDoRoteador(destino);
    if (dentro === null) { window.location.assign(destino); return; }
    navegar(dentro, { state: { recados } });
    window.scrollTo(0, 0);
  };
}

/** Envia o corpo (o formulário, ou um objeto vira JSON) e devolve a resposta
 * do servidor; sem sinal, a resposta é o erro de conexão. */
export async function enviar(url: string, corpo: FormData | Record<string, unknown>): Promise<{ ok: boolean; dados: Resposta }> {
  const opcoes: RequestInit = corpo instanceof FormData
    ? { method: 'POST', body: corpo }
    : { method: 'POST', body: JSON.stringify(corpo), headers: { 'Content-Type': 'application/json' } };
  let r: Response;
  try {
    r = await enviarBruto(url, { ...opcoes, headers: { Accept: 'application/json', ...(opcoes.headers || {}) } });
  } catch {
    return { ok: false, dados: { error: SEM_CONEXAO } };
  }
  if (r.status === 401) {
    const volta = window.location.pathname + window.location.search;
    window.location.assign(`/login?next=${encodeURIComponent(volta)}`);
    return { ok: false, dados: { error: 'Sessão expirada. Entre de novo.' } };
  }
  const dados = (await r.json().catch(() => null)) as Resposta | null;
  if (!dados) return { ok: false, dados: { error: 'Algo deu errado. Tente de novo.' } };
  return { ok: r.ok, dados };
}

/** O endereço de volta é a tela em que a pessoa já está? (Só o caminho: a
 *  busca — ``?aba=rotas`` — e a âncora não mudam de tela.) */
export function naMesmaTela(destino: string): boolean {
  try {
    const alvo = new URL(destino, window.location.origin);
    return alvo.origin === window.location.origin
      && alvo.pathname.replace(/\/+$/, '') === window.location.pathname.replace(/\/+$/, '');
  } catch {
    return false;
  }
}

/** O envio de formulário das telas dos cadastros: manda, e vai ao endereço
 * de volta com o recado (o mesmo caminho da tela antiga depois do POST).
 * Sem endereço (falta de sinal, erro de servidor), o recado aparece aqui. */
export function useFormulario() {
  const ir = useIr();
  const [ocupado, setOcupado] = useState(false);
  const [erro, setErro] = useState<string | null>(null);
  /** Manda o corpo (um formulário pronto ou um objeto, que vai como JSON). */
  const mandar = (url: string, corpo: FormData | Record<string, unknown> = {}) => {
    if (ocupado) return;
    setOcupado(true);
    setErro(null);
    enviar(url, corpo).then(({ dados }) => {
      setOcupado(false);
      // Teste de estresse 2: a recusa que volta à MESMA tela (centro de custo
      // repetido, horário inválido…) não navega — navegar recarregava a
      // página e apagava tudo o que a pessoa tinha digitado. O recado
      // aparece aqui e o formulário fica como está, para corrigir e reenviar.
      if (dados.error && dados.destino && naMesmaTela(dados.destino)) {
        setErro(dados.error);
        window.scrollTo(0, 0);
        return;
      }
      if (dados.destino) { ir(dados.destino, dados.recados); return; }
      setErro(dados.error || 'Algo deu errado. Tente de novo.');
      window.scrollTo(0, 0);
    });
  };
  const enviarFormulario = (url: string, form: HTMLFormElement) => mandar(url, new FormData(form));
  const submeter = (url: string) => (ev: React.FormEvent<HTMLFormElement>) => {
    ev.preventDefault();
    enviarFormulario(url, ev.currentTarget);
  };
  const aviso = erro
    ? <Recados servidor={[{ tipo: 'danger', texto: erro }]} key={erro} />
    : null;
  return { submeter, enviarFormulario, mandar, ocupado, aviso };
}

/** Copia um texto para a área de transferência. ``navigator.clipboard`` só
 *  existe em endereço seguro (https); fora dele, tenta o jeito antigo (um
 *  campo escondido e ``copy``). Devolve se copiou. */
export async function copiarTexto(texto: string): Promise<boolean> {
  try {
    if (navigator.clipboard?.writeText) {
      await navigator.clipboard.writeText(texto);
      return true;
    }
  } catch {
    // Sem permissão: cai no jeito antigo.
  }
  try {
    const campo = document.createElement('textarea');
    campo.value = texto;
    campo.setAttribute('readonly', '');
    campo.style.position = 'fixed';
    campo.style.opacity = '0';
    document.body.appendChild(campo);
    campo.select();
    const copiou = document.execCommand('copy');
    campo.remove();
    return copiou;
  } catch {
    return false;
  }
}

/** O código da etiqueta (o que sai impresso embaixo do QR e a pessoa digita
 *  no aplicativo quando a câmera não abre), o endereço público do QR À VISTA,
 *  o "Abrir link" (a página pública do ponto, numa aba nova — é o que o
 *  cliente externo vê ao ler o QR) e o botão que copia o endereço, com a
 *  confirmação à vista (teste 360, 26/12/2026; "Abrir link" e o endereço
 *  visível, teste 360-2). Se o navegador não deixar copiar, o endereço já
 *  está escrito na tela e ainda aparece num campo para copiar à mão: o botão
 *  nunca falha em silêncio. */
export function CodigoDoQr({ codigo, link, nome }: { codigo: string; link: string; nome: string }) {
  const [estado, setEstado] = useState<'' | 'copiado' | 'falhou'>('');
  useEffect(() => {
    if (estado !== 'copiado') return;
    const t = window.setTimeout(() => setEstado(''), 2500);
    return () => window.clearTimeout(t);
  }, [estado]);
  const copiou = estado === 'copiado';
  return (
    <span className="d-inline-flex flex-wrap align-items-center gap-2 fc-codigo-qr">
      <span className="small text-muted">Código da etiqueta: <code className="user-select-all">{codigo}</code></span>
      {/* ``?publico=1``: quem está logado também vê a página do visitante
          (sem isso, o endereço do QR leva a gestão à ficha do ponto). */}
      <a className="btn btn-sm btn-outline-primary" href={`${link}?publico=1`} target="_blank" rel="noopener"
        aria-label={`Abrir o link público do QR de ${nome} em outra aba`} data-testid="abrir-link-qr">
        <i className="bi bi-box-arrow-up-right" aria-hidden="true"></i> Abrir link
      </a>
      <button type="button" className={`btn btn-sm ${copiou ? 'btn-success' : 'btn-outline-secondary'}`}
        aria-label={`Copiar o link público do QR de ${nome}`}
        onClick={async () => setEstado(await copiarTexto(link) ? 'copiado' : 'falhou')}>
        <i className={`bi ${copiou ? 'bi-check2' : 'bi-clipboard'}`} aria-hidden="true"></i>{' '}
        {copiou ? 'Link copiado' : 'Copiar link'}
      </button>
      <span className="visually-hidden" role="status">{copiou ? `Link do QR de ${nome} copiado.` : ''}</span>
      <span className="small text-muted w-100">Link público (abre sem senha):{' '}
        <code className="user-select-all text-break" data-testid="url-publica-qr">{link}</code></span>
      {estado === 'falhou' && (
        <span className="d-flex flex-wrap align-items-center gap-1 w-100">
          <span className="small text-danger">Este navegador não deixou copiar. Copie daqui:</span>
          <input className="form-control form-control-sm" readOnly value={link} aria-label={`Link público do QR de ${nome}`}
            onFocus={(ev) => ev.currentTarget.select()} />
        </span>
      )}
    </span>
  );
}

/** ``%03d`` do número da etiqueta (QR 001). */
export function tresDigitos(n: number): string {
  return String(n).padStart(3, '0');
}

/** A busca de um formulário GET (o ``?de=&ate=`` do custo e do painel). */
export function buscaDoFormulario(form: HTMLFormElement): string {
  const q = new URLSearchParams();
  new FormData(form).forEach((v, k) => q.append(k, typeof v === 'string' ? v : ''));
  return q.toString();
}

/** A rotina automática (rotas.servico.situacao_da_rotina): de quanto em quanto
 *  passa, quando passou pela última vez, quem a chamou, se está parada e — se
 *  uma etapa falhou — o erro (teste 360-2). */
export type Rotina = {
  a_cada_min: number; parada: boolean; ultima: string | null;
  origem?: string | null; ok?: boolean | null; erro?: string | null;
  tarefas_geradas?: number; pode_rodar?: boolean; so_os_seus?: boolean; rodar?: string;
};

/** A pergunta antes de um envio que não se desfaz, NA PRÓPRIA TELA (teste
 *  360-2). Antes era o ``window.confirm`` do navegador: no aplicativo
 *  instalado, no navegador embutido e com "não mostrar mais diálogos"
 *  marcado, a caixa não aparece, a resposta é "não" e o botão parecia não
 *  fazer nada. Aqui a pergunta é um quadro da página, com os dois botões. */
export function Confirmacao({ pergunta, sim, ocupado, aoConfirmar, aoCancelar }: {
  pergunta: ReactNode; sim: string; ocupado?: boolean; aoConfirmar: () => void; aoCancelar: () => void;
}) {
  return (
    <div className="alert alert-primary small mt-2 mb-1 w-100" role="alertdialog" aria-label="Confirmação"
      data-testid="confirmacao">
      <p className="mb-2">{pergunta}</p>
      <div className="d-flex flex-wrap gap-2">
        <button className="btn btn-primary btn-sm fw-bold" type="button" disabled={ocupado} autoFocus
          onClick={aoConfirmar}>{ocupado ? 'Enviando…' : sim}</button>
        <button className="btn btn-outline-secondary btn-sm" type="button" disabled={ocupado}
          onClick={aoCancelar}>Cancelar</button>
      </div>
    </div>
  );
}

/** O quadro "quando abre" das preventivas e das visitas (teste 360,
 *  26/12/2026): diz o dia e a hora em que a rotina abre, quando ela passou
 *  pela última vez e que existe o "Abrir agora". Rotina parada vira alerta.
 *
 *  Teste 360-2: a última passada vem com quem a chamou e com o erro, se
 *  houve; e quem abre ordem e visita pode RODAR a rotina na hora, daqui. */
export function QuandoAbre({ rotina, oQue, noDia, podeAbrir }: {
  rotina: Rotina; oQue: string; noDia: string; podeAbrir: boolean;
}) {
  const ir = useIr();
  const [rodando, setRodando] = useState(false);
  const [falha, setFalha] = useState<string | null>(null);
  const rodar = () => {
    if (rodando || !rotina.rodar) return;
    setRodando(true);
    setFalha(null);
    const volta = window.location.pathname + window.location.search;
    enviar(rotina.rodar, { volta }).then(({ dados }) => {
      setRodando(false);
      if (dados.destino) { ir(dados.destino, dados.recados); return; }
      setFalha(dados.error || 'A rotina não rodou. Tente de novo.');
    });
  };
  const comErro = rotina.ok === false && !!rotina.ultima;
  const ultima = rotina.ultima
    ? `${rotina.ultima}${rotina.origem ? `, ${rotina.origem}` : ''}`
    : null;
  return (
    <section className="fc-cartao mb-3" aria-labelledby="tit-quando-abre">
      <h2 className="h6 fw-bold" id="tit-quando-abre"><i className="bi bi-alarm" aria-hidden="true"></i> Quando {oQue} abre</h2>
      <p className="small mb-1">{noDia} Nesse dia, abre sozinha <strong>a partir da 0h (horário de Brasília)</strong>, na primeira passada da rotina automática do sistema, que passa <strong>a cada {rotina.a_cada_min} minutos</strong>. Com a data de hoje, abre na próxima passada.</p>
      {rotina.parada ? (
        <div className="alert alert-warning small mb-1" role="alert" data-testid="rotina-parada">
          <strong>A rotina automática está parada.</strong>{' '}
          {ultima ? `A última passada foi em ${ultima}.` : 'Ela ainda não passou nenhuma vez neste sistema.'}{' '}
          Enquanto ela não voltar, nada abre sozinho{rotina.pode_rodar
            ? ': use o botão "Rodar a rotina agora" (abre o que é de hoje) e avise o administrador do sistema.'
            : (podeAbrir ? ': use o "Abrir agora" e avise o administrador do sistema.' : ': avise o administrador do sistema.')}
        </div>
      ) : (
        <p className="small text-muted mb-1" data-testid="rotina-ultima">Última passada da rotina: {ultima}
          {comErro ? '' : ` — sem erro${rotina.tarefas_geradas ? `, ${rotina.tarefas_geradas} tarefa(s) de rota gerada(s)` : ''}`}.</p>
      )}
      {comErro && (
        <div className="alert alert-danger small mb-1" role="alert" data-testid="rotina-erro">
          <strong>A última passada da rotina teve erro em uma etapa</strong> (as outras etapas valeram). O que o servidor registrou:
          <pre className="mb-0 mt-1 small" style={{ whiteSpace: 'pre-wrap' }}>{rotina.erro || 'sem detalhe registrado'}</pre>
          Mostre esta mensagem ao administrador do sistema.
        </div>
      )}
      {rotina.pode_rodar && rotina.rodar && (
        <div className="d-flex flex-wrap gap-2 align-items-center mb-1">
          <button className="btn btn-outline-primary btn-sm fw-bold" type="button" disabled={rodando} onClick={rodar}>
            <i className="bi bi-arrow-repeat" aria-hidden="true"></i> {rodando ? 'Rodando a rotina…' : 'Rodar a rotina agora'}
          </button>
          <span className="small text-muted">Faz na hora o que a rotina faria{rotina.so_os_seus ? ', nos locais que você cuida' : ''}: gera as tarefas de rota de hoje e abre as ordens preventivas e as visitas que já venceram a data. Não duplica nada.</span>
        </div>
      )}
      {falha && <div className="alert alert-danger small mb-1" role="alert">{falha}</div>}
      {podeAbrir && <p className="small text-muted mb-0">Para testar ou adiantar um só, use o botão <strong>Abrir agora</strong>: abre na hora, com o mesmo aviso, e a rotina continua igual (na data, ela encontra o que já foi aberto e não abre de novo).</p>}
    </section>
  );
}
