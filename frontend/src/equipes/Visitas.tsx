// As visitas de supervisão da operação (Fase 4b; a tela antiga era
// templates/visitas/local.html). Os envios vão ao mesmo caminho da antiga
// abaixo de /api/v1 e chamam a mesma ação (visitas.telas.acao_*). A visita
// em si (o checklist do supervisor) é a do aplicativo de campo novo
// (/novo/app/visitas/<id>, Fase 1d).
import { useState } from 'react';
import { CampoBusca, SemResultado, useBusca } from '../Busca';
import { Confirmacao, Ir, Migalhas, QuandoAbre, RecadosDoEnvio, useFormulario } from '../cadastros/comum';
import { juntar } from '../nomes';
import { plural } from '../textos';
import type { DadosDasVisitas, Programada, QuemFazAVisita, VisitaRecente } from './tipos';

const API = '/api/v1/visitas';

/** Os campos da programação (a macro ``campos`` da antiga). */
export function CamposDaVisita({ p, sufixo, dados }: { p: Programada | null; sufixo: string; dados: DadosDasVisitas }) {
  return (
    <div className="row g-2">
      <div className="col-md-6"><label className="form-label small" htmlFor={`vn${sufixo}`}>Nome da visita</label>
        <input className="form-control" id={`vn${sufixo}`} name="nome" required maxLength={150} defaultValue={p ? p.nome : ''} placeholder="Ex.: Visita semanal de qualidade" /></div>
      <div className="col-md-6"><label className="form-label small" htmlFor={`vm${sufixo}`}>Checklist da visita</label>
        <select className="form-select" id={`vm${sufixo}`} name="modelo_id" required defaultValue={p ? p.modelo_id : undefined}>
          {dados.modelos.map((m) => <option value={m.id} key={m.id}>{m.nome}</option>)}</select></div>
      <div className="col-6 col-md-3"><label className="form-label small" htmlFor={`vi${sufixo}`}>A cada quantos dias</label>
        <input className="form-control" id={`vi${sufixo}`} name="intervalo_dias" type="number" min={1} max={365} required defaultValue={p ? p.intervalo_dias : 7} /></div>
      <div className="col-6 col-md-3"><label className="form-label small" htmlFor={`vp${sufixo}`}>Próxima visita</label>
        <input className="form-control" id={`vp${sufixo}`} name="proxima_em" type="date" required defaultValue={p ? p.proxima_em_iso : dados.hoje} /></div>
      <div className="col-md-6"><label className="form-label small" htmlFor={`vs${sufixo}`}>Quem faz</label>
        <select className="form-select" id={`vs${sufixo}`} name="supervisor_id" defaultValue={p && p.supervisor_id ? p.supervisor_id : ''}>
          <option value="">{dados.supervisores.length ? 'Qualquer supervisor da operação' : 'Sem supervisor — ninguém para escolher'}</option>
          {dados.supervisores.map((s) => <option value={s.id} key={s.id}>{s.nome} ({s.perfil})</option>)}</select>
        {dados.sem_supervisor && <div className="form-text text-danger" data-testid="campo-sem-supervisor">Sem supervisor: {dados.sem_supervisor.alerta}. {dados.sem_supervisor.acao}</div>}</div>
    </div>
  );
}

/** Quem faz a visita, como o servidor diz. A resposta de antes (sem
 * `quem_faz`) cai na mesma regra: o nome, ou o alerta — nunca em branco. */
export function quemFaz(p: Programada, dados: DadosDasVisitas): QuemFazAVisita {
  if (p.quem_faz) return p.quem_faz;
  if (p.supervisor) return { texto: p.supervisor, sem_supervisor: false, alerta: null, acao: null, nomes: [p.supervisor] };
  const supervisores = dados.supervisores.filter((s) => s.perfil === 'Supervisor').map((s) => s.nome);
  if (supervisores.length) {
    return { texto: supervisores.length > 1 ? `qualquer supervisor da operação (${supervisores.join(', ')})` : supervisores[0],
      sem_supervisor: false, alerta: null, acao: null, nomes: supervisores };
  }
  return { texto: 'Sem supervisor', sem_supervisor: true, nomes: [],
    alerta: dados.sem_supervisor?.alerta ?? 'esta operação não tem supervisor ativo para fazer a visita',
    acao: dados.sem_supervisor?.acao ?? 'Ligue um supervisor a esta operação em Pessoas e acessos.' };
}

/** O selo "Sem supervisor", com o motivo e a ação. */
export function SemSupervisor({ quem }: { quem: QuemFazAVisita }) {
  return (
    <span data-testid="sem-supervisor">
      <span className="badge text-bg-warning"><i className="bi bi-exclamation-triangle" aria-hidden="true"></i> Sem supervisor</span>
      <span className="d-block small text-muted">Motivo: {quem.alerta}. {quem.acao}</span>
    </span>
  );
}

/** A cor do selo da visita recente (a mesma regra da antiga). */
export function classeDoSelo(v: VisitaRecente): string {
  if (v.status === 'feita' && v.n_nao_conformes) return 'text-bg-warning';
  if (v.status === 'feita') return 'text-bg-success';
  if (v.status === 'perdida') return 'text-bg-danger';
  return 'text-bg-light';
}

/** Quando a visita da próxima data abre: já aberta (pelo "Abrir agora"),
 * hoje (na próxima passada da rotina) ou no dia marcado. */
export function AberturaDaVisita({ p, aCadaMin }: { p: Programada; aCadaMin: number }) {
  if (p.abre === 'aberta') {
    return (
      <span>A visita de {p.proxima_em} <strong>já foi aberta</strong>
        {p.visita_aberta && <> (<a href={p.visita_aberta.url}>{p.visita_aberta.situacao_rotulo}</a>)</>}. Na data, a rotina só agenda a seguinte.</span>
    );
  }
  if (p.abre === 'hoje') {
    return <span>A visita <strong>abre hoje</strong>, na próxima passada da rotina (em até {aCadaMin} minutos).</span>;
  }
  return <span>A visita abre sozinha em {p.proxima_em}, <strong>a partir da 0h</strong>.</span>;
}

export function Visitas({ dados }: { dados: DadosDasVisitas }) {
  const { submeter, mandar, ocupado, aviso } = useFormulario();
  const loc = dados.local;
  // "Abrir agora": a pergunta aparece NA TELA, embaixo da programação (teste
  // 360-2 — a caixa do navegador não aparecia em todo aparelho e o botão
  // parecia morto). Confirmou: abre a visita e a tela volta com o recado.
  const [perguntando, setPerguntando] = useState<number | null>(null);
  const abrirAgora = (p: Programada) => {
    mandar(`${API}/programadas/${p.id}/abrir-agora`);
  };
  const temModelo = dados.modelos.length > 0;
  const programadas = useBusca(dados.programadas, (p) => [p.nome, p.modelo, p.supervisor, p.quem_faz?.texto, p.proxima_em]);
  const recentes = useBusca(dados.recentes, (v) => [v.nome, v.quem_fez, v.situacao_rotulo, v.vencimento]);
  return (
    <div data-tela-pronta="visitas-local">
      <Migalhas itens={[[loc.nome, dados.links.checklists], ['Visitas de supervisão', null]]} />
      <RecadosDoEnvio />{aviso}
      <h1 className="fc-titulo">{juntar('Visitas de supervisão', loc.nome)}</h1>
      <p className="fc-sub">Na data, a visita abre sozinha e avisa quem faz. O supervisor faz o checklist no aplicativo; o que estiver não conforme abre um chamado para a gestão.</p>

      {dados.pode_montar && !temModelo && (
        <div className="alert alert-warning">Para programar uma visita, a operação precisa de um checklist publicado. <Ir href={dados.links.checklists}>Checklists da operação</Ir></div>
      )}
      {/* A operação sem supervisor: o alerta, com o motivo e o que fazer. */}
      {dados.sem_supervisor && (
        <div className="alert alert-warning" role="alert" data-testid="operacao-sem-supervisor">
          <strong><i className="bi bi-exclamation-triangle" aria-hidden="true"></i> Sem supervisor.</strong> Motivo: {dados.sem_supervisor.alerta}. {dados.sem_supervisor.acao}
        </div>
      )}

      <QuandoAbre rotina={dados.rotina} oQue="a visita" podeAbrir={dados.pode_abrir}
        noDia={'A visita abre no dia marcado em "próxima", em cada programação.'} />

      <section className="fc-cartao mb-3" aria-labelledby="tit-prog">
        <h2 className="h6 fw-bold" id="tit-prog"><i className="bi bi-calendar2-week"></i> Programação</h2>
        <CampoBusca id="busca-programadas" rotulo="Buscar programação" dica="Nome, checklist, quem faz ou data" busca={programadas.busca} aoMudar={programadas.setBusca}
          achados={programadas.achados.length} total={dados.programadas.length} um="programação" varios="programações" />
        {dados.programadas.length > 0 && programadas.achados.length === 0 && <SemResultado busca={programadas.busca} dica="nome, checklist, quem faz ou data" limpar={() => programadas.setBusca('')} />}
        {dados.programadas.length ? programadas.achados.map((p) => {
          const quem = quemFaz(p, dados);
          return (
          <div className="border-top py-2" key={p.id} data-testid={`programada-${p.id}`}>
            <div className="fc-linha">
              <span className="fw-semibold fc-quebra">{p.nome}</span>
              {!p.ativo && <span className="badge text-bg-secondary">desativada</span>}
              <span className="small text-muted fc-quebra">{juntar(p.modelo, `a cada ${plural(p.intervalo_dias, 'dia', 'dias')}`)}</span>
              {!quem.sem_supervisor && <span className="small text-muted fc-quebra" data-testid={`quem-faz-${p.id}`}>Quem faz: {quem.texto}</span>}
              {p.ativo && <span className="small ms-auto">próxima <strong>{p.proxima_em}</strong></span>}
            </div>
            {quem.sem_supervisor && <SemSupervisor quem={quem} />}
            {p.ativo && (
              <div className="d-flex flex-wrap gap-2 align-items-center small mt-1" data-abertura={p.abre}>
                <i className="bi bi-alarm" aria-hidden="true"></i> <AberturaDaVisita p={p} aCadaMin={dados.rotina.a_cada_min} />
                {p.pode_abrir_agora && perguntando !== p.id && (
                  <button className="btn btn-outline-primary btn-sm fw-bold ms-auto" type="button" disabled={ocupado}
                    aria-label={`Abrir agora a visita ${p.nome}`} onClick={() => setPerguntando(p.id)}>
                    <i className="bi bi-play-fill" aria-hidden="true"></i> Abrir agora</button>
                )}
                {p.pode_abrir_agora && perguntando === p.id && (
                  <Confirmacao sim="Sim, abrir a visita agora" ocupado={ocupado}
                    pergunta={<>Abrir agora a visita <strong>{p.nome}</strong>, para fazer até {p.proxima_em}? {quem.nomes.length
                      ? <>O aviso sai na hora para {quem.nomes.join(', ')}.</>
                      : <><strong>Ninguém será avisado</strong>: {quem.alerta}.</>}</>}
                    aoConfirmar={() => abrirAgora(p)} aoCancelar={() => setPerguntando(null)} />
                )}
              </div>
            )}
            {dados.pode_montar && (
              <details className="mt-1">
                <summary className="small fw-semibold">Editar</summary>
                <form method="post" className="mt-2" onSubmit={submeter(`${API}/programadas/${p.id}`)}>
                  <CamposDaVisita p={p} sufixo={String(p.id)} dados={dados} />
                  <button className="btn btn-primary btn-sm fw-bold mt-2" type="submit" disabled={ocupado}>Salvar</button>
                </form>
                <form method="post" className="mt-2" onSubmit={submeter(`${API}/programadas/${p.id}`)}>
                  <input type="hidden" name="ativo" value={p.ativo ? '0' : '1'} />
                  <button className="btn btn-outline-secondary btn-sm" type="submit" disabled={ocupado}>{p.ativo ? 'Desativar' : 'Reativar'}</button>
                </form>
              </details>
            )}
          </div>
          );
        }) : <p className="small text-muted">Nenhuma visita programada ainda.{dados.pode_montar ? (temModelo ? ' Programe a primeira logo abaixo.' : ' Publique um checklist para poder programar.') : ' Quem programa as visitas é a gestão da operação.'}</p>}
        {dados.pode_montar && temModelo && (
          <details className="mt-2" open={!dados.programadas.length}>
            <summary className="fw-semibold">Programar visita</summary>
            <form method="post" className="mt-2" onSubmit={submeter(`${API}/locais/${loc.id}`)}>
              <CamposDaVisita p={null} sufixo="nova" dados={dados} />
              <button className="btn btn-primary fw-bold mt-2" type="submit" disabled={ocupado}>Programar</button>
            </form>
          </details>
        )}
      </section>

      <section className="fc-cartao" aria-labelledby="tit-rec">
        <h2 className="h6 fw-bold" id="tit-rec"><i className="bi bi-clock-history"></i> Visitas recentes</h2>
        <CampoBusca id="busca-visitas" rotulo="Buscar visita" dica="Nome, quem fez, situação ou data" busca={recentes.busca} aoMudar={recentes.setBusca}
          achados={recentes.achados.length} total={dados.recentes.length} um="visita" varios="visitas" />
        {dados.recentes.length > 0 && recentes.achados.length === 0 && <SemResultado busca={recentes.busca} dica="nome, quem fez, situação ou data" limpar={() => recentes.setBusca('')} />}
        {dados.recentes.length ? recentes.achados.map((v) => (
          <a className="fc-linha border-top py-2 text-reset text-decoration-none" href={v.url} key={v.id}>
            <span className="fw-semibold fc-quebra">{v.nome}</span>
            <span className="small text-muted fc-quebra">{juntar(`até ${v.vencimento}`, v.quem_fez)}</span>
            <span className={`badge ${classeDoSelo(v)} ms-auto`}>{juntar(v.situacao_rotulo, v.n_nao_conformes > 0 ? plural(v.n_nao_conformes, 'item não conforme', 'itens não conformes') : null)}</span>
          </a>
        )) : <p className="small text-muted">Nenhuma visita ainda. As visitas aparecem aqui depois que a primeira programação abrir.</p>}
      </section>
    </div>
  );
}
