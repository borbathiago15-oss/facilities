// Os chamados (Fase 4a): a lista, abrir e o chamado. As telas antigas eram
// templates/chamados/index.html, novo.html, ver.html e _selo.html, com os
// mesmos textos, campos e classes (app.css). Os envios levam o próprio
// formulário (FormData, com as fotos) para o MESMO caminho da antiga abaixo
// de /api/v1, que chama a MESMA ação (chamados.rotas.acao_*).
import { useEffect, useState } from 'react';
import { useNavigate } from 'react-router';
import { chamar } from '../api';
import { CampoBusca, SemResultado, useBusca } from '../Busca';
import { Ir, Migalhas, RecadosDoEnvio, useFormulario } from '../cadastros/comum';
import { envioDoOperador, lerOperador } from '../campo/operador';
import { juntar } from '../nomes';
import { LinhasDoAcompanhamento } from '../Responsavel';
import { ouSemDados, palavra, plural } from '../textos';
import type { Avisados, DadosDaLista, DadosDoChamado, DadosDoNovo, ResumoDoChamado, SeloDoPrazo } from './tipos';

export const API = '/api/v1/chamados';

/** O endereço da lista com os parâmetros na ordem do ``url_for`` da antiga
 * (o vazio e o ``None`` ficam de fora). */
export function urlDaLista(params: [string, string | number | null | undefined][]): string {
  const q = params.filter(([, v]) => v !== null && v !== undefined && v !== '')
    .map(([k, v]) => `${encodeURIComponent(k)}=${encodeURIComponent(String(v))}`).join('&');
  return '/novo/chamados/' + (q ? '?' + q : '');
}

/** O formulário como a busca de um GET (todos os campos, os vazios também). */
export function buscaDoFormulario(form: HTMLFormElement): string {
  const q = new URLSearchParams();
  new FormData(form).forEach((v, k) => q.append(k, typeof v === 'string' ? v : ''));
  return q.toString();
}

// ── Os selos (templates/chamados/_selo.html) ──────────────────────────────

export function SeloPrioridade({ ch }: { ch: ResumoDoChamado }) {
  return <span className={`ch-pri ch-pri-${ch.prioridade}`}>{ch.prioridade_rotulo}</span>;
}

export function SeloStatus({ ch }: { ch: ResumoDoChamado }) {
  return <span className={`ch-st ch-st-${ch.status}`}>{ch.status_rotulo}</span>;
}

export function SeloPrazo({ selo }: { selo: SeloDoPrazo }) {
  if (!selo) return null;
  if (selo.tipo === 'ok') return <span className="ch-prazo ok">{selo.texto}</span>;
  if (selo.tipo === 'atrasado') {
    return <span className="ch-prazo atrasado"><i className="bi bi-exclamation-triangle"></i> {selo.texto}</span>;
  }
  // O chamado em aberto sem prazo diz isso (o motivo e o que fazer ficam na
  // linha "Previsão") — antes não aparecia nada no lugar do prazo.
  if (selo.tipo === 'sem_prazo') return <span className="ch-prazo" data-testid="sem-prazo">{selo.texto}</span>;
  return <span className={selo.perto ? 'ch-prazo perto' : 'ch-prazo'}>{selo.texto}</span>;
}

/** A linha de baixo do chamado na lista: operação, área, onde e categoria,
 * sem repetir nome (a regra única de ``nomes``). O servidor já manda pronta
 * (``linha``); a resposta antiga, sem ela, é juntada aqui pela mesma regra. */
export function linhaDoChamado(ch: ResumoDoChamado): string {
  return ch.linha ?? juntar(ch.operacao ?? ch.contrato, ch.area, ch.onde ?? ch.local, ch.categoria_rotulo);
}

/** O nome do alerta do chamado sem dono — o urgente tem o dele (a mesma regra
 * de ``chamados.servico.alerta_sem_dono``). */
export function alertaSemDono(urgente: boolean | undefined): string {
  return urgente ? 'Chamado urgente não atribuído' : 'Chamado não atribuído';
}

/** O selo do chamado em aberto sem ninguém que possa atender: diz que não
 * foi atribuído e em que fila ele espera. */
export function SeloSemResponsavel({ ch }: { ch: ResumoDoChamado }) {
  if (!ch.sem_responsavel) return null;
  const urgente = ch.prioridade === 'urgente';
  return (
    <span className={urgente ? 'badge text-bg-danger' : 'badge text-bg-warning'} data-testid="sem-responsavel">
      <i className="bi bi-exclamation-triangle" aria-hidden="true"></i> {alertaSemDono(urgente)}{ch.fila_rotulo && ` · fila ${ch.fila_rotulo}`}
    </span>
  );
}

/** O selo da operação de teste (fora dos indicadores). */
function SeloDeTeste({ texto }: { texto?: string | null }) {
  return texto ? <span className="badge text-bg-secondary" data-testid="de-teste">{texto}</span> : null;
}

/** O que a lista vazia diz em cada aba: por que está vazia e o que fazer. */
const VAZIO: Record<string, string> = {
  abertos: 'Nenhum chamado em aberto.',
  atrasados: 'Nenhum chamado atrasado.',
  sem_responsavel: 'Nenhum chamado sem responsável.',
  meus: 'Nenhum chamado com você.',
  confirmar: 'Nada aguardando confirmação.',
  todos: 'Nenhum chamado aqui.',
};

/** O título da seção dos avisos do QR segue a aba: a lista dela é filtrada
 * pela aba, e "em aberto (N)" com só os atrasados na tela era o número errado. */
const AVISOS_DA_ABA: Record<string, string> = {
  atrasados: 'Avisos do público pelo QR fora do prazo',
  sem_responsavel: 'Avisos do público pelo QR sem responsável',
  meus: 'Avisos do público pelo QR com você',
};

// ── A lista ───────────────────────────────────────────────────────────────

export function Lista({ dados }: { dados: DadosDaLista }) {
  const navegar = useNavigate();
  const { client_id: cid, visao, prioridade, categoria, numeros: n } = dados;
  const filtrar = (ev: React.ChangeEvent<HTMLSelectElement>) => {
    navegar('/chamados/?' + buscaDoFormulario(ev.currentTarget.form!));
  };
  const { busca, setBusca, achados } = useBusca(dados.chamados, (ch) => [
    ch.numero, ch.titulo, linhaDoChamado(ch), ch.responsavel, ch.acompanhamento?.responsavel.rotulo,
    ch.fila_rotulo, ch.status_rotulo, ch.prioridade_rotulo]);
  const qr = useBusca(dados.avisos_do_qr ?? [], (a) => [
    a.titulo, a.onde, a.situacao, a.responsavel, a.acompanhamento?.responsavel.rotulo]);
  // A lista vazia diz por quê (a aba, a operação e o filtro) e o que fazer.
  const comFiltro = !!(prioridade || categoria);
  const ondeVale = (cid ? 'Vale para a operação escolhida' : 'Vale para todas as suas operações')
    + (comFiltro ? ', com o filtro de prioridade ou de categoria acima' : '') + '.';
  const oQueFazer = comFiltro ? ' Tire o filtro para ver os demais.'
    : (visao === 'todos' ? (dados.pode_abrir ? ' Para registrar um problema, use “Abrir chamado”.' : '')
      : ' Os demais chamados estão na aba “Todos”.');
  const tituloDosAvisos = AVISOS_DA_ABA[visao] ?? 'Avisos do público pelo QR em aberto';
  return (
    <div data-tela-pronta="chamados">
      <RecadosDoEnvio />
      <div className="d-flex align-items-start justify-content-between flex-wrap gap-2">
        <div>
          <h1 className="fc-titulo">Chamados</h1>
          <p className="fc-sub">Ordens de serviço de manutenção: quem pediu, quem atende e o prazo.</p>
        </div>
        {dados.pode_abrir && (
          <Ir className="btn btn-primary fw-bold" href={'/novo/chamados/novo' + (cid ? `?client_id=${cid}` : '')}><i className="bi bi-plus-lg"></i> Abrir chamado</Ir>
        )}
      </div>

      <div className="ch-numeros">
        <Ir className="ch-num" href={urlDaLista([['client_id', cid], ['visao', 'abertos']])}><b>{n.em_aberto}</b><span>{palavra(n.em_aberto, 'chamado em aberto', 'chamados em aberto')}</span></Ir>
        {/* Teste de estresse 2: o cartão acima conta só chamados. Os avisos
            do público pelo QR em aberto têm o cartão deles, que desce à lista. */}
        {n.avisos_qr !== undefined && (() => {
          const classe = n.avisos_qr_atrasados ? 'ch-num alerta' : 'ch-num';
          // Teste de estresse 4: "deles" — os fora do prazo estão DENTRO dos
          // em aberto (não se somam a eles), e o nome é o da conta única.
          const miolo = <><b>{n.avisos_qr}</b>{' '}<span>{palavra(n.avisos_qr, 'aviso pelo QR em aberto', 'avisos pelo QR em aberto')}{!!n.avisos_qr_atrasados && (n.avisos_qr === 1 ? ', fora do prazo' : ` (${n.avisos_qr_atrasados} deles fora do prazo)`)}</span></>;
          // Com a lista dos avisos na página, o cartão desce a ela; se a
          // visão ou o filtro a esconderam, leva à visão que a mostra; sem
          // aviso nenhum, é só o número.
          if (dados.avisos_do_qr?.length) return <a className={classe} href="#tit-avisos-qr" data-testid="cartao-avisos-qr">{miolo}</a>;
          if (n.avisos_qr > 0) return <Ir className={classe} href={urlDaLista([['client_id', cid], ['visao', 'abertos']])} data-testid="cartao-avisos-qr">{miolo}</Ir>;
          return <div className={classe} data-testid="cartao-avisos-qr">{miolo}</div>;
        })()}
        <Ir className={n.atrasados ? 'ch-num alerta' : 'ch-num'} href={urlDaLista([['client_id', cid], ['visao', 'atrasados']])}><b>{n.atrasados}</b><span>{palavra(n.atrasados, 'atrasado', 'atrasados')}</span></Ir>
        {/* Teste 360 (27/12/2026): o chamado em aberto sem ninguém que possa
            atender tem o contador dele, que leva à aba "Sem responsável". */}
        {n.sem_responsavel !== undefined && (
          <Ir className={n.sem_responsavel ? 'ch-num alerta' : 'ch-num'} data-testid="cartao-sem-responsavel"
            href={urlDaLista([['client_id', cid], ['visao', 'sem_responsavel']])}><b>{n.sem_responsavel}</b><span>sem responsável</span></Ir>
        )}
        <Ir className="ch-num" href={urlDaLista([['client_id', cid], ['visao', 'confirmar']])}><b>{n.aguardando_confirmacao}</b><span>aguardando confirmação</span></Ir>
        {/* Sem base (nenhum resolvido com prazo no período), "Sem dados" —
            nunca "—" nem 0%. */}
        <div className="ch-num" title={n.base_no_prazo}><b>{ouSemDados(n.pct_no_prazo)}</b><span>resolvidos no prazo ({plural(n.dias, 'dia', 'dias')})</span></div>
        <div className="ch-num"><b>{ouSemDados(n.tempo_medio)}</b><span>tempo médio até resolver</span></div>
      </div>
      {(n.base_no_prazo || n.de_teste) && (
        <p className="small text-muted mb-2" data-testid="base-dos-numeros">
          {n.base_no_prazo && <>“Resolvidos no prazo” mede só o chamado que tinha prazo: {n.base_no_prazo}. </>}
          {n.de_teste}
        </p>
      )}

      <form className="ch-filtros" method="get" onSubmit={(ev) => ev.preventDefault()}>
        <select className="form-select form-select-sm" name="client_id" aria-label="Operação" defaultValue={cid ?? ''} onChange={filtrar}>
          <option value="">Todas as minhas operações</option>
          {dados.contratos.map((c) => <option value={c.id} key={c.id}>{c.rotulo || c.nome}</option>)}
        </select>
        <select className="form-select form-select-sm" name="prioridade" aria-label="Prioridade" defaultValue={prioridade} onChange={filtrar}>
          <option value="">Toda prioridade</option>
          {dados.prioridades.map(([k, v]) => <option value={k} key={k}>{v}</option>)}
        </select>
        <select className="form-select form-select-sm" name="categoria" aria-label="Categoria" defaultValue={categoria} onChange={filtrar}>
          <option value="">Toda categoria</option>
          {dados.categorias.map(([k, v]) => <option value={k} key={k}>{v}</option>)}
        </select>
        <input type="hidden" name="visao" value={visao} />
      </form>

      {/* Uma aba acesa só: a da visão que veio do servidor (a do endereço). */}
      <nav className="ch-abas" aria-label="Visões">
        {dados.visoes.map(([k, v]) => (
          <Ir className={k === visao ? 'ativo' : undefined} key={k} aria-current={k === visao ? 'page' : undefined}
            href={urlDaLista([['client_id', cid], ['visao', k], ['prioridade', prioridade], ['categoria', categoria]])}>{v}</Ir>
        ))}
      </nav>

      {dados.cortada && (
        <p className="small text-muted mb-2">Mostrando os {dados.por_pagina} chamados mais recentes. Para achar um mais antigo, escolha a operação, a prioridade ou a categoria acima.</p>
      )}
      <CampoBusca id="busca-chamados" rotulo="Buscar chamado" dica="Número, título, operação, área ou responsável"
        busca={busca} aoMudar={setBusca} achados={achados.length} total={dados.chamados.length} um="chamado" varios="chamados" />
      <div className="ch-lista">
        {achados.map((ch) => (
          <Ir className={ch.atrasado ? 'ch-item atrasado' : 'ch-item'} href={`/novo/chamados/${ch.id}`} key={ch.id}>
            <div className="ch-item-topo flex-wrap">
              <span className="ch-num-os">{ch.numero}</span>
              <SeloPrioridade ch={ch} /> <SeloStatus ch={ch} /> <SeloSemResponsavel ch={ch} /> <SeloDeTeste texto={ch.de_teste} />
              <span className="ms-auto"><SeloPrazo selo={ch.prazo_selo} /></span>
            </div>
            <div className="ch-item-tit">{ch.titulo}</div>
            <div className="ch-item-meta">{linhaDoChamado(ch)}</div>
            {/* Responsável, previsão e próximo passo — os três, sempre. */}
            {ch.acompanhamento
              ? <div className="mt-1"><LinhasDoAcompanhamento dados={ch.acompanhamento} /></div>
              : <div className="ch-item-meta">{ch.responsavel ? `Responsável: ${ch.responsavel}`
                : <span className="badge text-bg-warning" data-testid="sem-responsavel">Sem responsável</span>}</div>}
          </Ir>
        ))}
        {!dados.chamados.length && (
          <div className="fc-cartao fc-vazio" data-testid="lista-vazia">{VAZIO[visao] ?? VAZIO.todos} <span>{ondeVale}{oQueFazer}</span></div>
        )}
        {!!dados.chamados.length && !achados.length && (
          <SemResultado busca={busca} dica="número, título, operação, área ou responsável" limpar={() => setBusca('')} />
        )}
      </div>

      {/* Os avisos do público pelo QR em aberto (teste de estresse): são
          demanda como o chamado — quem procurava aqui não achava. */}
      {!!dados.avisos_do_qr?.length && (
        <section className="mt-4" aria-labelledby="tit-avisos-qr" data-testid="avisos-do-qr">
          <h2 className="h6 fw-bold" id="tit-avisos-qr"><i className="bi bi-qr-code" aria-hidden="true"></i> {tituloDosAvisos} ({dados.avisos_do_qr.length})</h2>
          <p className="small text-muted mb-2">Quem está no local avisou pelo QR do ponto. O aviso não vira chamado: toque nele para atender onde ele é resolvido.</p>
          <CampoBusca id="busca-avisos-qr" rotulo="Buscar aviso" dica="Problema, local, situação ou responsável"
            busca={qr.busca} aoMudar={qr.setBusca} achados={qr.achados.length} total={dados.avisos_do_qr.length} um="aviso" varios="avisos" />
          {!qr.achados.length && (
            <SemResultado busca={qr.busca} dica="problema, local, situação ou responsável" limpar={() => qr.setBusca('')} />
          )}
          <div className="ch-lista">
            {qr.achados.map((a) => (
              <Ir className={a.atrasada ? 'ch-item atrasado' : 'ch-item'} href={a.url} key={a.id}>
                <div className="ch-item-topo flex-wrap">
                  <span className="ch-num-os">Aviso do QR</span>
                  <span className="badge text-bg-light">{a.situacao}</span>
                  <span className="ms-auto small">{a.atrasada
                    ? <span className="badge text-bg-danger">prazo estourado{a.prazo && ` · ${a.prazo}`}</span>
                    : (a.prazo ? `atender até ${a.prazo}` : 'sem prazo')}</span>
                </div>
                <div className="ch-item-tit">{a.titulo}</div>
                <div className="ch-item-meta">{juntar(a.onde, `recebido ${a.quando}`)}</div>
                {a.acompanhamento
                  ? <div className="mt-1"><LinhasDoAcompanhamento dados={a.acompanhamento} /></div>
                  : <div className="ch-item-meta">{a.responsavel ? `Responsável: ${a.responsavel}`
                    : <span className="badge text-bg-warning">Sem responsável</span>}</div>}
              </Ir>
            ))}
          </div>
        </section>
      )}
    </div>
  );
}

// ── Abrir ─────────────────────────────────────────────────────────────────

/** O que a tela sabe, ANTES de salvar, do chamado que vai nascer na operação
 * escolhida: quem recebe o aviso, quem será o responsável automático (ou
 * que não haverá) e a régua de prazo que vale. ``de``: de qual escolha é a
 * resposta (a operação e, se for uma área com QR, a área). */
type Previsto = { de: string; avisados: Avisados | null; erro: boolean };

function chaveDoPrevisto(contrato: string, area: string): string {
  // Só a área com QR (``ponto:<id>``) entra na regra do responsável.
  return area.startsWith('ponto:') ? `${contrato}|${area}` : contrato;
}

/** Busca o ``Previsto`` da operação (e da área com QR) escolhida. A que já
 * veio com a tela não é buscada de novo. */
export function usePrevisto(contrato: string, area: string, inicial: Avisados | null): Previsto & { pronto: boolean } {
  const chave = contrato ? chaveDoPrevisto(contrato, area) : '';
  const [estado, setEstado] = useState<Previsto>(
    { de: inicial ? String(inicial.client_id) : '', avisados: inicial, erro: false });
  useEffect(() => {
    if (!chave || estado.de === chave) return;
    let vale = true;
    const [cid, ponto] = chave.split('|');
    chamar<Avisados>(`/chamados/avisados?client_id=${encodeURIComponent(cid)}`
      + (ponto ? `&area_id=${encodeURIComponent(ponto)}` : ''))
      // Resposta fora do formato (um servidor antigo, um proxy): vale como
      // "não deu para conferir" — a tela nunca quebra o formulário por isto.
      .then((a) => {
        if (!vale) return;
        const ok = !!a && Array.isArray(a.pessoas);
        setEstado({ de: chave, avisados: ok ? a : null, erro: !ok });
      })
      .catch(() => { if (vale) setEstado({ de: chave, avisados: null, erro: true }); });
    return () => { vale = false; };
  }, [chave, estado.de]);
  return { ...estado, pronto: !!chave && estado.de === chave };
}

/** Quem será avisado deste chamado, ANTES de salvar (teste 360, 26/12/2026):
 * a lista sai da mesma regra do aviso (os vínculos de cada pessoa com a
 * operação). Sem ninguém, a tela diz com todas as letras. O responsável
 * automático aparece no quadro dele (``QuemSeraOResponsavel``), não aqui. */
export function QuemSeraAvisado({ contrato, previsto }: { contrato: string; previsto: Previsto & { pronto: boolean } }) {
  const titulo = <h2 className="h6 fw-bold mb-1" id="quem-avisado">Quem será avisado ao salvar</h2>;
  if (!contrato) {
    return <section className="fc-quem-avisado small text-muted" aria-labelledby="quem-avisado">{titulo}Escolha a operação para ver quem recebe o aviso deste chamado.</section>;
  }
  if (!previsto.pronto) {
    return <section className="fc-quem-avisado small text-muted" aria-labelledby="quem-avisado" aria-busy="true">{titulo}Conferindo quem será avisado…</section>;
  }
  const a = previsto.avisados;
  if (previsto.erro || !a) {
    return (
      <section className="fc-quem-avisado alert alert-secondary small mb-0" aria-labelledby="quem-avisado">{titulo}
        Não foi possível conferir agora quem será avisado. O chamado pode ser aberto assim mesmo: depois de salvar, a tela diz se alguém foi avisado.
      </section>
    );
  }
  const resp = a.responsavel;
  const outroResponsavel = !!resp?.atribuido && !resp.e_voce;
  if (a.pessoas.length) {
    return (
      <section className="fc-quem-avisado alert alert-info small mb-0" aria-labelledby="quem-avisado">{titulo}
        <p className="mb-1">{a.pessoas.length === 1
          ? 'Uma pessoa recebe o aviso no sino do sistema (é da gestão ou da supervisão ligada a esta operação)'
          : `${a.pessoas.length} pessoas recebem o aviso no sino do sistema (são a gestão e a supervisão ligadas a esta operação)`}
          {outroResponsavel && ', além do responsável'}:</p>
        <ul className="mb-0">{a.pessoas.map((p, n) => <li key={n}><strong>{p.nome}</strong> — {p.perfil}</li>)}</ul>
      </section>
    );
  }
  if (a.so_voce) {
    return (
      <section className="fc-quem-avisado alert alert-secondary small mb-0" aria-labelledby="quem-avisado">{titulo}
        <strong>Ninguém além de você.</strong> Você é a única pessoa da gestão ou da supervisão ligada a esta operação: o chamado fica salvo na sua fila, sem aviso para mais ninguém{outroResponsavel && ' além do responsável'}.
      </section>
    );
  }
  if (outroResponsavel) {
    return (
      <section className="fc-quem-avisado alert alert-warning small mb-0" aria-labelledby="quem-avisado">{titulo}
        <strong>Só o responsável será avisado.</strong> Não há gestor nem supervisor ligado a esta operação para acompanhar o chamado. O administrador é alertado de que a operação está sem gestão.
      </section>
    );
  }
  return (
    <section className="fc-quem-avisado alert alert-warning small mb-0" role="alert" aria-labelledby="quem-avisado">{titulo}
      <strong>Ninguém será avisado deste chamado.</strong> Não há gestor nem supervisor ligado a esta operação. O chamado fica salvo e o administrador é alertado de que ele ficou sem destinatário — mas, se for urgente, avise a gestão por telefone ou mensagem.
    </section>
  );
}

/** Quem será o RESPONSÁVEL do chamado, ANTES de salvar (teste 360,
 * 27/12/2026): a pessoa da rota de hoje ou o encarregado da operação, com a
 * regra ao lado. Sem nenhum dos dois, o alerta "Chamado não atribuído", com
 * o motivo e o que fazer — e a fila de atendimento passa a ser obrigatória
 * (o campo aparece aqui dentro). Nenhum chamado nasce sem dono e sem fila. */
export function QuemSeraOResponsavel({ contrato, previsto, filas, fila, sugestao, aoEscolherFila, urgente }: {
  contrato: string; previsto: Previsto & { pronto: boolean };
  filas: [string, string][]; fila: string; sugestao: string; aoEscolherFila: (fila: string) => void;
  urgente?: boolean;
}) {
  const titulo = <h2 className="h6 fw-bold mb-1" id="quem-responsavel">Quem será o responsável</h2>;
  if (!contrato) {
    return <section className="fc-quem-avisado small text-muted" aria-labelledby="quem-responsavel">{titulo}Escolha a operação para ver quem será o responsável por este chamado.</section>;
  }
  if (!previsto.pronto) {
    return <section className="fc-quem-avisado small text-muted" aria-labelledby="quem-responsavel" aria-busy="true">{titulo}Conferindo quem será o responsável…</section>;
  }
  const resp = previsto.avisados?.responsavel;
  const campo = (obrigatoria: boolean) => !!filas.length && (
    <div className="mt-2" style={{ maxWidth: '100%' }}>
      <label className="form-label small fw-semibold mb-1" htmlFor="fila">Fila de atendimento {obrigatoria
        ? <span className="text-danger">(obrigatória)</span>
        : <span className="text-muted fw-normal">(por garantia)</span>}</label>
      <select className="form-select" id="fila" name="fila" required={obrigatoria} value={fila}
        style={{ maxWidth: '100%' }} aria-describedby="fila-ajuda" onChange={(ev) => aoEscolherFila(ev.target.value)}>
        <option value="">Escolha a fila…</option>
        {filas.map(([k, v]) => <option value={k} key={k}>{v}</option>)}
      </select>
      <div className="form-text" id="fila-ajuda">
        {sugestao ? `Sugestão pela categoria escolhida: ${filas.find(([k]) => k === sugestao)?.[1] ?? sugestao}. ` : ''}
        O chamado espera nessa fila até alguém da gestão ou da supervisão atribuir.
      </div>
    </div>
  );
  if (previsto.erro || !resp) {
    return (
      <section className="fc-quem-avisado alert alert-secondary small mb-0" aria-labelledby="quem-responsavel">{titulo}
        Não foi possível conferir agora quem será o responsável. O chamado pode ser aberto assim mesmo: se a operação não tiver ninguém na rota hoje nem encarregado, ele fica na fila de atendimento abaixo, marcado como não atribuído, e a tela avisa depois de salvar.
        {campo(false)}
      </section>
    );
  }
  if (resp.atribuido) {
    return (
      <section className="fc-quem-avisado alert alert-info small mb-0" aria-labelledby="quem-responsavel" data-testid="responsavel-automatico">{titulo}
        Responsável automático: <strong>{resp.e_voce ? 'você' : resp.nome}</strong>{resp.regra && ` (${resp.regra})`}.
        {resp.e_voce ? ' O chamado já nasce com você.' : ' O chamado já nasce com essa pessoa, que recebe o aviso.'} A gestão ou a supervisão pode trocar o responsável depois.
      </section>
    );
  }
  return (
    <section className={`fc-quem-avisado alert ${urgente ? 'alert-danger' : 'alert-warning'} small mb-0`} role="alert" aria-labelledby="quem-responsavel" data-testid="chamado-nao-atribuido">{titulo}
      <strong>{alertaSemDono(urgente)}.</strong> Este chamado vai nascer sem responsável: {resp.motivo}. Escolha a fila de atendimento: ele fica nela, com o alerta de não atribuído, e a gestão e a supervisão da operação são avisadas para atribuir. {resp.acao}
      {campo(true)}
    </section>
  );
}

export function Novo({ dados }: { dados: DadosDoNovo }) {
  const { submeter, ocupado, aviso } = useFormulario();
  const um = dados.contratos.length === 1;
  const inicial = um ? String(dados.contratos[0].id)
    : (dados.contratos.some((c) => c.id === dados.client_id) ? String(dados.client_id) : '');
  const [contrato, setContrato] = useState(inicial);
  const [area, setArea] = useState('');
  const [categoria, setCategoria] = useState('outro');
  const [filaEscolhida, setFila] = useState<string | null>(null);
  const [prioridade, setPrioridade] = useState('media');
  const areas = dados.areas[contrato] || [];
  const previsto = usePrevisto(contrato, area, dados.avisados ?? null);
  // A fila sugerida é a da categoria; quem escolhe outra fica com a escolha.
  const sugestao = dados.fila_da_categoria?.[categoria] ?? '';
  const fila = filaEscolhida ?? sugestao;
  const regua = previsto.pronto ? previsto.avisados?.regua : undefined;
  // Celular compartilhado: o chamado sai no nome de quem está operando o
  // aparelho nesta operação (a marca da casca diz de que conta é a escolha).
  const conta = Number(document.querySelector<HTMLMetaElement>('meta[name="usuario-id"]')?.content) || 0;
  const op = conta ? lerOperador(conta) : null;
  const operador = op && String(op.local_id) === contrato ? op : null;
  return (
    <div data-tela-pronta="chamados-novo">
      <Migalhas itens={[['Chamados', '/novo/chamados/'], ['Abrir', null]]} />
      <RecadosDoEnvio />{aviso}
      <div className="fc-cartao" style={{ maxWidth: '720px' }}>
        <h1 className="fc-titulo">Abrir chamado</h1>
        <p className="fc-sub">Diga o que está errado e onde. O chamado já nasce com responsável: quem está na rota da operação hoje ou, sem essa pessoa, o encarregado dela. Sem nenhum dos dois, você escolhe a fila de atendimento e a gestão atribui. Antes de salvar, a tela mostra quem será o responsável e quem recebe o aviso.</p>
        <form method="post" encType="multipart/form-data" onSubmit={submeter(`${API}/`)}>
          <div className="row g-3">
            <div className="col-md-6">
              <label className="form-label small fw-semibold" htmlFor="client_id">Operação</label>
              <select className="form-select" id="client_id" name="client_id" required value={contrato}
                onChange={(ev) => { setContrato(ev.target.value); setArea(''); }}>
                {!um && <option value="">Escolha…</option>}
                {dados.contratos.map((c) => <option value={c.id} key={c.id}>{c.rotulo || c.nome}</option>)}
              </select>
            </div>
            <div className="col-md-6">
              <label className="form-label small fw-semibold" htmlFor="area_id">Área / serviço <span className="text-muted fw-normal">(opcional)</span></label>
              {/* A caixa nunca fica desligada sem dizer por quê (teste 360-3):
                  sem operação, ela pede a operação; sem área na operação, diz
                  que não há e para onde vai o "onde". */}
              <select className="form-select" id="area_id" name="area_id" value={area}
                onChange={(ev) => setArea(ev.target.value)} aria-describedby="area-ajuda">
                <option value="">{!contrato ? 'Escolha a operação primeiro'
                  : (areas.length ? 'Escolha a área (opcional)' : 'Esta operação ainda não tem área cadastrada')}</option>
                {areas.map((a) => <option value={a.id} key={a.id}>{a.nome}</option>)}
              </select>
              <div className="form-text" id="area-ajuda">
                {!contrato ? 'As áreas aparecem depois de escolher a operação.'
                  : (areas.length ? 'São as áreas cadastradas nesta operação.'
                    : 'Sem problema: diga onde é no campo “Onde?”, logo abaixo.')}
              </div>
            </div>
            <div className="col-12">
              <label className="form-label small fw-semibold" htmlFor="titulo">O que está errado?</label>
              <input className="form-control" id="titulo" name="titulo" required maxLength={200} placeholder="Ex.: Torneira do banheiro masculino vazando" />
            </div>
            <div className="col-md-6">
              <label className="form-label small fw-semibold" htmlFor="local">Onde?</label>
              <input className="form-control" id="local" name="local" maxLength={200} placeholder="Ex.: Bloco B, 2º andar" />
            </div>
            <div className="col-md-3">
              <label className="form-label small fw-semibold" htmlFor="categoria">Categoria</label>
              <select className="form-select" id="categoria" name="categoria" value={categoria} onChange={(ev) => setCategoria(ev.target.value)}>
                {dados.categorias.map(([k, v]) => <option value={k} key={k}>{v}</option>)}
              </select>
            </div>
            <div className="col-md-3">
              <label className="form-label small fw-semibold" htmlFor="prioridade">Prioridade</label>
              <select className="form-select" id="prioridade" name="prioridade" value={prioridade} onChange={(ev) => setPrioridade(ev.target.value)}>
                {dados.prioridades.map(([k, v]) => <option value={k} key={k}>{v}</option>)}
              </select>
            </div>
            <div className="col-12">
              {/* A régua de prazo que VALE na operação escolhida, com a origem
                  (a do cliente ou a padrão do sistema) — não uma régua fixa. */}
              <p className="small text-muted mb-0" id="regua-prazo">
                {!contrato ? 'O prazo para resolver aparece depois de escolher a operação: cada cliente pode ter a régua de prazo dele.'
                  : (!previsto.pronto ? 'Conferindo o prazo que vale nesta operação…'
                    : (regua?.texto ?? 'Não foi possível conferir agora o prazo que vale nesta operação. Depois de salvar, o chamado mostra o prazo calculado.'))}
              </p>
            </div>
            <div className="col-12">
              <label className="form-label small fw-semibold" htmlFor="descricao">Detalhes <span className="text-muted fw-normal">(opcional)</span></label>
              <textarea className="form-control" id="descricao" name="descricao" rows={3}></textarea>
            </div>
            <div className="col-12">
              <label className="form-label small fw-semibold" htmlFor="arquivo">Fotos <span className="text-muted fw-normal">(opcional, até 6)</span></label>
              <input className="form-control" id="arquivo" name="arquivo" type="file" accept="image/*,application/pdf" multiple />
            </div>
            <div className="col-12">
              <QuemSeraOResponsavel contrato={contrato} previsto={previsto} filas={dados.filas ?? []}
                fila={fila} sugestao={sugestao} aoEscolherFila={setFila} urgente={prioridade === 'urgente'} />
            </div>
            <div className="col-12">
              <QuemSeraAvisado contrato={contrato} previsto={previsto} />
            </div>
          </div>
          {operador && (
            <div className="small mt-3" data-testid="chamado-do-operador">
              {operador.id ? <input type="hidden" name="assumido_id" value={operador.id} />
                : <input type="hidden" name="operador" value={JSON.stringify(envioDoOperador(operador, operador.local_id).operador)} />}
              Este chamado sai no nome de <b>{operador.nome}</b>, que está operando este celular.{' '}
              <Ir href="/novo/app/operador">Trocar</Ir>
            </div>
          )}
          <button className="btn btn-primary fw-bold mt-3" type="submit" disabled={ocupado}>Abrir chamado</button>
        </form>
      </div>
    </div>
  );
}

// ── O chamado ─────────────────────────────────────────────────────────────

function Acao({ nome, url, enviar, children, ...resto }: {
  nome: string; url: string; enviar: (url: string) => (ev: React.FormEvent<HTMLFormElement>) => void;
  children: React.ReactNode;
} & Omit<React.FormHTMLAttributes<HTMLFormElement>, 'onSubmit'>) {
  return (
    <form method="post" onSubmit={enviar(url)} {...resto}>
      <input type="hidden" name="acao" value={nome} />
      {children}
    </form>
  );
}

export function Ver({ dados }: { dados: DadosDoChamado }) {
  const { submeter, ocupado, aviso } = useFormulario();
  const { chamado: ch, acoes } = dados;
  const historico = useBusca(dados.eventos, (e) => [e.autor, e.rotulo, e.quando, e.texto]);
  const url = `${API}/${ch.id}/acao`;
  const tem = (a: string) => acoes.includes(a);
  const antes = dados.anexos.filter((a) => a.momento === 'antes');
  const depois = dados.anexos.filter((a) => a.momento === 'depois');
  // Sem responsável que possa atender (nunca atribuído, ou o gravado está
  // inativo ou perdeu a operação): a tela trata como "não atribuído".
  const semDono = !!ch.sem_responsavel || (ch.sem_responsavel === undefined && !ch.responsavel_id);
  const quem = ch.acompanhamento?.responsavel;
  // N9: ninguém para receber o chamado — a troca fica bloqueada, com o motivo.
  const semTecnicos = dados.sem_tecnicos
    ?? (dados.tecnicos.length ? null : 'Não há ninguém disponível para receber este chamado: nenhuma pessoa ativa está ligada a esta operação. Ligue alguém à operação em Pessoas e acessos e atribua de novo.');
  const atual = dados.tecnicos.some((t) => t.id === ch.responsavel_id) ? ch.responsavel_id! : '';
  return (
    <div data-tela-pronta="chamado">
      <Migalhas itens={[['Chamados', `/novo/chamados/?client_id=${ch.client_id}`], [ch.numero, null]]} />
      <RecadosDoEnvio />{aviso}
      <div className={ch.atrasado ? 'ch-cab atrasado' : 'ch-cab'}>
        <div className="d-flex flex-wrap gap-2 align-items-center">
          <span className="ch-num-os">{ch.numero}</span>
          <SeloPrioridade ch={ch} /> <SeloStatus ch={ch} /> <SeloPrazo selo={ch.prazo_selo} /> <SeloDeTeste texto={ch.de_teste} />
        </div>
        <h1 className="fc-titulo mt-2">{ch.titulo}</h1>
        {/* O alerta do chamado sem dono: em que fila está, por quê e o que fazer. */}
        {semDono && ['aberto', 'em_atendimento', 'aguardando'].includes(ch.status) && (
          <div className={`alert ${ch.prioridade === 'urgente' ? 'alert-danger' : 'alert-warning'} py-2 small`} role="alert" data-testid="chamado-nao-atribuido">
            <strong>{alertaSemDono(ch.prioridade === 'urgente')}.</strong>{ch.fila_rotulo && <> Está na fila <b>{ch.fila_rotulo}</b>.</>}
            {quem && !quem.atribuido && <> Motivo: {quem.motivo}. {quem.acao}</>}
            {ch.responsavel_inativo && <> O responsável gravado, {ch.responsavel_inativo}, está inativo ou não cuida mais desta operação.</>}
          </div>
        )}
        <dl className="ch-dados">
          <div><dt>Operação</dt><dd>{juntar(ch.operacao ?? ch.contrato, ch.area)}</dd></div>
          {(ch.onde ?? ch.local) && <div><dt>Onde</dt><dd>{ch.onde ?? ch.local}</dd></div>}
          <div><dt>Categoria</dt><dd>{ch.categoria_rotulo}</dd></div>
          {ch.fila_rotulo && <div><dt>Fila</dt><dd>{ch.fila_rotulo}</dd></div>}
          <div><dt>Pedido por</dt><dd>{juntar(ch.solicitante, ch.aberto_em)}</dd></div>
          {!ch.acompanhamento && <div><dt>Responsável</dt><dd>{ch.responsavel || <span className="badge text-bg-warning">Não atribuído</span>}</dd></div>}
          <div><dt>Prazo</dt><dd>{ch.prazo}</dd></div>
          {ch.origem === 'ocorrencia' && <div><dt>Origem</dt><dd>Ocorrência da passagem de turno</dd></div>}
          {ch.origem === 'preventiva' && <div><dt>Origem</dt><dd>Manutenção preventiva programada</dd></div>}
          {ch.origem === 'visita' && ch.visita && <div><dt>Origem</dt><dd><a href={ch.visita}>Visita de supervisão</a></dd></div>}
          {ch.pausa && <div><dt>Tempo parado</dt><dd>{ch.pausa}</dd></div>}
        </dl>
        {/* Responsável, previsão e próximo passo — os três, sempre (N6). */}
        {ch.acompanhamento && <div className="mb-2"><LinhasDoAcompanhamento dados={ch.acompanhamento} /></div>}
        {ch.descricao && <p className="ch-desc">{ch.descricao}</p>}
        {ch.origem === 'preventiva' && ['aberto', 'em_atendimento'].includes(ch.status) && (
          <div className="alert alert-info py-2 small">Para fazer esta preventiva: no aplicativo, abra <b>Meu turno</b>, leia o QR do ponto e toque em <b>Fazer a preventiva</b>. Ao terminar o checklist, a ordem fica resolvida.</div>
        )}
        {ch.status === 'aguardando' && ch.motivo_espera && <div className="alert alert-warning py-2 small mb-0"><b>Aguardando:</b> {ch.motivo_espera}</div>}
        {ch.solucao && ['resolvido', 'fechado'].includes(ch.status) && <div className="alert alert-success py-2 small mb-0"><b>O que foi feito:</b> {ch.solucao}</div>}
      </div>

      {acoes.length > 0 && (
        <div className="fc-cartao mt-3">
          <h2 className="h6 fw-bold mb-3">O que fazer agora</h2>
          <div className="ch-acoes">
            {tem('iniciar') && (
              <Acao nome="iniciar" url={url} enviar={submeter}>
                <button className="btn btn-primary fw-bold" type="submit" disabled={ocupado}><i className="bi bi-play-fill"></i> Iniciar atendimento</button>
              </Acao>
            )}
            {tem('retomar') && (
              <Acao nome="retomar" url={url} enviar={submeter}>
                <button className="btn btn-primary fw-bold" type="submit" disabled={ocupado}><i className="bi bi-play-fill"></i> Retomar atendimento</button>
              </Acao>
            )}
            {tem('confirmar') && (
              <Acao nome="confirmar" url={url} enviar={submeter}>
                <button className="btn btn-success fw-bold" type="submit" disabled={ocupado}><i className="bi bi-check2-circle"></i> Ficou bom — fechar</button>
              </Acao>
            )}
          </div>

          {tem('resolver') && (
            <details className="ch-acao" open>
              <summary>Resolver</summary>
              <Acao nome="resolver" url={url} enviar={submeter} encType="multipart/form-data">
                <textarea className="form-control mb-2" name="texto" rows={2} required placeholder="O que foi feito (ex.: troquei o reparo da torneira)" aria-label="O que foi feito"></textarea>
                {/* Teste 360-2: a foto é obrigatória onde o cliente pediu (tipo ou área). */}
                <label className="form-label small" htmlFor="arq-resolver">Foto do serviço feito{' '}
                  {ch.foto_de_conclusao
                    ? <span className="text-danger fw-semibold" data-testid="foto-obrigatoria">(obrigatória: neste cliente, {ch.foto_de_conclusao} só se conclui com foto)</span>
                    : <span className="text-muted">(opcional)</span>}
                </label>
                <input className="form-control mb-2" id="arq-resolver" name="arquivo" type="file"
                  accept={ch.foto_de_conclusao ? 'image/*' : 'image/*,application/pdf'} multiple required={!!ch.foto_de_conclusao} />
                <button className="btn btn-success fw-bold" type="submit" disabled={ocupado}>Marcar como resolvido</button>
              </Acao>
            </details>
          )}
          {tem('aguardar') && (
            <details className="ch-acao">
              <summary>Pôr em espera</summary>
              <Acao nome="aguardar" url={url} enviar={submeter}>
                <input className="form-control mb-2" name="texto" required maxLength={300} placeholder="O que está faltando (peça, terceiro, acesso…)" aria-label="O que está faltando" />
                <button className="btn btn-outline-secondary" type="submit" disabled={ocupado}>Aguardar</button>
              </Acao>
            </details>
          )}
          {tem('reabrir') && (
            <details className="ch-acao">
              <summary>Não ficou bom — reabrir</summary>
              <Acao nome="reabrir" url={url} enviar={submeter}>
                <textarea className="form-control mb-2" name="texto" rows={2} required placeholder="O que ainda não está bom" aria-label="O que ainda não está bom"></textarea>
                <button className="btn btn-outline-danger" type="submit" disabled={ocupado}>Reabrir</button>
              </Acao>
            </details>
          )}
          {tem('atribuir') && (
            <details className="ch-acao" open={semDono}>
              <summary>{semDono ? 'Atribuir a alguém da equipe' : 'Trocar responsável'}</summary>
              {semTecnicos ? (
                // N9: sem ninguém disponível, não há seletor vazio nem botão:
                // a tela diz por que não dá e o que fazer.
                <div className="alert alert-warning py-2 small mb-0" role="alert" data-testid="sem-quem-atribuir">
                  <strong>{semDono ? 'Não dá para atribuir agora.' : 'Não dá para trocar o responsável agora.'}</strong> {semTecnicos}
                </div>
              ) : (
                <>
                  <Acao nome="atribuir" url={url} enviar={submeter} className="d-flex flex-wrap gap-2">
                    <select className="form-select" name="responsavel_id" required style={{ maxWidth: '320px' }} defaultValue={atual} aria-label="Responsável">
                      <option value="">Escolha…</option>
                      {dados.tecnicos.map((t) => <option value={t.id} key={t.id}>{t.nome} — {t.perfil}</option>)}
                    </select>
                    <button className="btn btn-primary" type="submit" disabled={ocupado}>Atribuir</button>
                  </Acao>
                  <p className="small text-muted mt-2 mb-0">Quem pode receber: as pessoas ativas ligadas a esta operação — a equipe da rota, o encarregado, os técnicos, a supervisão e a gestão.
                    {quem && !quem.atribuido && quem.acompanha && <> Hoje o chamado está com a gestão ({quem.acompanha.nome}).</>}</p>
                </>
              )}
            </details>
          )}
          {tem('prioridade') && (
            <details className="ch-acao">
              <summary>Mudar prioridade</summary>
              <Acao nome="prioridade" url={url} enviar={submeter} className="d-flex flex-wrap gap-2">
                <select className="form-select" name="prioridade" style={{ maxWidth: '200px' }} defaultValue={ch.prioridade} aria-label="Prioridade">
                  {dados.prioridades.map(([k, v]) => <option value={k} key={k}>{v}</option>)}
                </select>
                <input className="form-control" name="texto" maxLength={200} placeholder="Motivo (opcional)" style={{ maxWidth: '320px' }} aria-label="Motivo" />
                <button className="btn btn-outline-secondary" type="submit" disabled={ocupado}>Salvar</button>
              </Acao>
              <p className="small text-muted mt-2 mb-0">O prazo é recalculado a partir da abertura.</p>
            </details>
          )}
          {tem('comentar') && (
            <details className="ch-acao">
              <summary>Comentar</summary>
              <Acao nome="comentar" url={url} enviar={submeter}>
                <textarea className="form-control mb-2" name="texto" rows={2} required aria-label="Comentário"></textarea>
                <button className="btn btn-outline-secondary" type="submit" disabled={ocupado}>Comentar</button>
              </Acao>
            </details>
          )}
          {tem('cancelar') && (
            <details className="ch-acao">
              <summary className="text-danger">Cancelar chamado</summary>
              <Acao nome="cancelar" url={url} enviar={submeter}>
                <input className="form-control mb-2" name="texto" required maxLength={300} placeholder="Por que está sendo cancelado (duplicado, aberto por engano…)" aria-label="Por que está sendo cancelado" />
                <button className="btn btn-outline-danger" type="submit" disabled={ocupado}>Cancelar chamado</button>
              </Acao>
            </details>
          )}
        </div>
      )}

      <div className="row g-3 mt-0">
        <div className="col-lg-7">
          <div className="fc-cartao">
            <h2 className="h6 fw-bold mb-3">Histórico</h2>
            <CampoBusca id="busca-historico" rotulo="Buscar no histórico" dica="Pessoa, o que fez, data ou texto"
              busca={historico.busca} aoMudar={historico.setBusca} achados={historico.achados.length} total={dados.eventos.length} um="registro" varios="registros" />
            {!!dados.eventos.length && !historico.achados.length && (
              <SemResultado busca={historico.busca} dica="pessoa, o que fez, data ou texto" limpar={() => historico.setBusca('')} />
            )}
            <ol className="ch-trilha">
              {historico.achados.map((e, i) => (
                <li className={`ev-${e.tipo}`} key={i}>
                  <div><b>{e.autor}</b> {e.rotulo} <time>{e.quando}</time></div>
                  {e.texto && <p>{e.texto}</p>}
                </li>
              ))}
            </ol>
          </div>
        </div>
        <div className="col-lg-5">
          <div className="fc-cartao">
            {/* O contador sai das linhas de arquivo que existem (N8). */}
            <h2 className="h6 fw-bold mb-3">Fotos e arquivos <span className="text-muted fw-normal" data-testid="total-de-arquivos">({plural(dados.anexos.length, 'arquivo', 'arquivos', 'nenhum')})</span></h2>
            {([['Antes', antes], ['Depois', depois]] as const).map(([titulo, lista]) => lista.length > 0 && (
              <div key={titulo}>
                <div className="small fw-semibold text-muted mb-1">{titulo}</div>
                <div className="ch-anexos mb-2">
                  {lista.map((a) => (
                    <a href={a.url} target="_blank" rel="noopener" key={a.id}>
                      {a.imagem ? <img src={a.url} alt={a.nome} loading="lazy" /> : <span className="ch-arq"><i className="bi bi-file-earmark"></i> {a.nome}</span>}
                    </a>
                  ))}
                </div>
              </div>
            ))}
            {!dados.anexos.length && <p className="small text-muted">Nenhum arquivo neste chamado{dados.pode_anexar ? ': anexe a foto do problema ou do serviço feito abaixo.' : '.'}</p>}
            {dados.pode_anexar && (
              <form method="post" encType="multipart/form-data" className="mt-2" onSubmit={submeter(`${API}/${ch.id}/anexos`)}>
                <input className="form-control form-control-sm mb-2" name="arquivo" type="file" accept="image/*,application/pdf" multiple required aria-label="Arquivos" />
                <div className="d-flex flex-wrap gap-2 align-items-center">
                  <select className="form-select form-select-sm" name="momento" style={{ maxWidth: '150px' }} aria-label="De quando">
                    <option value="antes">do problema</option><option value="depois">do serviço feito</option>
                  </select>
                  <button className="btn btn-sm btn-outline-secondary" type="submit" disabled={ocupado}>Anexar</button>
                </div>
              </form>
            )}
          </div>
          <div className="fc-cartao mt-3">
            <h2 className="h6 fw-bold mb-2">Material usado</h2>
            {dados.consumos.length ? dados.consumos.map((c, i) => (
              <div className="d-flex flex-wrap gap-2 border-top py-1 small" key={i}>
                <span className="fw-semibold">{juntar(`${c.quantidade} ${c.unidade}`, c.material)}</span>
                <span className="text-muted">{juntar(c.pessoa, c.quando)}</span>
                {dados.ve_custo && <span className="ms-auto">{c.valor}</span>}
              </div>
            )) : <p className="small text-muted">Nenhum material lançado nesta OS.</p>}
            {dados.materiais.length > 0 && (
              <form method="post" className="mt-2" onSubmit={submeter(`/api/v1/materiais/locais/${ch.client_id}/consumo`)}>
                <input type="hidden" name="chamado_id" value={ch.id} />
                <input type="hidden" name="voltar" value="chamado" />
                <label className="visually-hidden" htmlFor="chm">Material</label>
                <select className="form-select form-select-sm mb-2" id="chm" name="material_id" required>{dados.materiais.map((m) => <option value={m.id} key={m.id}>{m.nome} ({m.unidade})</option>)}</select>
                <div className="d-flex flex-wrap gap-2">
                  <label className="visually-hidden" htmlFor="chq">Quantidade</label>
                  <input className="form-control form-control-sm" id="chq" name="quantidade" required inputMode="decimal" placeholder="Quantidade" />
                  <button className="btn btn-sm btn-outline-secondary text-nowrap" type="submit" disabled={ocupado}>Lançar material</button>
                </div>
              </form>
            )}
          </div>
        </div>
      </div>
    </div>
  );
}
