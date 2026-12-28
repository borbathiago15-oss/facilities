// A rota: as atividades (onde, o quê e quando), a escala (quem executa) e o
// turno (Fase 3b; a tela antiga era templates/rotas/rota.html com
// _campos_item.html e _campos_rota.html).
import { useState } from 'react';
import { CampoBusca, SemResultado, useBusca } from '../Busca';
import { Ir, Migalhas, RecadosDoEnvio, useFormulario } from '../cadastros/comum';
import { API, CamposRota, nomesDosDias } from './comum';
import { quemFaz } from './Turnos';
import type { DadosDaRota, ItemDaRota } from './tipos';

type PontoDaRota = DadosDaRota['pontos'][number];

/** O que o ponto recebe na inclusão e, se o checklist não combina, o alerta
 * (teste de estresse 3). ``modelo`` = null: o checklist automático — o que o
 * ponto já tem ou, sem nenhum, o que o nome, o ambiente ou o setor pedem. */
function checklistDoPonto(p: PontoDaRota, modelo: DadosDaRota['modelos'][number] | null): { texto: string; alerta: string | null } {
  if (modelo === null) {
    if (p.checklist) return { texto: p.checklist.nome, alerta: null };
    if (p.pede) return { texto: `${p.pede} (${p.pede_origem}; copiado da biblioteca)`, alerta: null };
    return { texto: 'Limpeza de recepção e escritório (o nome, o ambiente e o setor não dizem o tipo)', alerta: 'Confira: nada no nome, no ambiente ou no setor diz o tipo deste ponto.' };
  }
  const naoCombina = !!modelo.origem && !!p.pede && modelo.origem !== p.pede;
  return { texto: modelo.nome, alerta: naoCombina ? `${p.pede_origem}, este ponto pede o checklist de "${p.pede}".` : null };
}

/** Os pontos de "+ Incluir pontos na rota": cada um com o checklist que vai
 * receber, e o alerta quando o escolhido à mão não combina com o ambiente. */
function PontosEChecklist({ dados }: { dados: DadosDaRota }) {
  const auto = dados.checklist_automatico ?? 'auto';
  const [marcados, setMarcados] = useState<number[]>([]);
  const [escolha, setEscolha] = useState<string>(auto);
  const modelo = escolha === auto ? null : dados.modelos.find((m) => String(m.id) === escolha) ?? null;
  const pontos = useBusca(dados.pontos, (p) => [p.setor, p.ambiente, p.nome]);
  const pontosAchados = new Set(pontos.achados.map((p) => p.id));
  const escolhidos = dados.pontos.filter((p) => marcados.includes(p.id));
  const linhas = escolhidos.map((p) => ({ p, ...checklistDoPonto(p, modelo) }));
  const alertas = linhas.filter((x) => x.alerta);
  return (
    <>
      <fieldset className="col-12">
        <legend className="form-label small fw-semibold mb-1">Pontos (com QR) — marque um ou vários: todos recebem os mesmos horários</legend>
        {/* (Enter na busca não envia o formulário em volta.) */}
        <div onKeyDown={(ev) => { if (ev.key === 'Enter') ev.preventDefault(); }}>
          <CampoBusca id="busca-ponto" rotulo="Buscar ponto" dica="Setor, ambiente ou ponto" busca={pontos.busca} aoMudar={pontos.setBusca}
            achados={pontos.achados.length} total={dados.pontos.length} um="ponto" varios="pontos" />
        </div>
        {dados.pontos.length > 0 && pontos.achados.length === 0 && <SemResultado busca={pontos.busca} dica="setor, ambiente ou ponto" />}
        <div className="fc-pontos-lote">
          {dados.pontos.map((p) => (
            // O marcado continua à vista (e vai no envio) mesmo fora da busca.
            <label className="fc-ponto-opcao" key={p.id} hidden={!pontosAchados.has(p.id) && !marcados.includes(p.id)}>
              <input className="form-check-input" type="checkbox" name="ponto_id" value={p.id} checked={marcados.includes(p.id)}
                onChange={(ev) => setMarcados((atuais) => (ev.target.checked ? [...atuais, p.id] : atuais.filter((x) => x !== p.id)))} />{' '}
              <span>{p.ambiente} · {p.nome}<small>{p.setor}</small></span>
            </label>))}
        </div>
      </fieldset>
      <div className="col-md-4"><label className="form-label small fw-semibold" htmlFor="imnovo">Checklist</label>
        <select className="form-select" id="imnovo" name="modelo_id" required value={escolha} onChange={(ev) => setEscolha(ev.target.value)}>
          <option value={auto}>Automático: o checklist de cada ponto</option>
          {dados.modelos.map((m) => <option value={m.id} key={m.id}>{m.nome}</option>)}
        </select>
        <div className="form-text">{modelo === null ? 'Cada ponto entra com o checklist dele: o da área ou, sem nenhum, o que o nome, o ambiente ou o setor pedem.' : 'Todos os pontos marcados entram com este checklist.'}</div></div>
      {linhas.length > 0 && (
        <div className="col-12" data-testid="checklist-dos-pontos">
          <div className="small fw-semibold">O checklist de cada ponto marcado ({linhas.length})</div>
          <ul className="small mb-1 ps-3">
            {linhas.map(({ p, texto, alerta }) => (
              <li key={p.id} data-testid={`checklist-do-ponto-${p.id}`}>
                {p.ambiente} · {p.nome}: <b>{texto}</b>
                {alerta && <> <span className="badge text-bg-warning">Confira</span> <span>{alerta}</span></>}
              </li>))}
          </ul>
          {alertas.length > 0 && modelo !== null && (
            <div className="alert alert-warning small py-2 mb-0" role="alert" data-testid="alerta-de-checklist">
              O checklist escolhido não combina com {alertas.length === 1 ? '1 ponto marcado' : `${alertas.length} pontos marcados`}. Você pode incluir assim mesmo, ou escolher "Automático" para cada ponto entrar com o checklist dele.
            </div>)}
        </div>)}
    </>
  );
}

function CamposItem({ item, dados }: { item: ItemDaRota | null; dados: DadosDaRota }) {
  const sfx = item ? String(item.id) : 'novo';
  const r = dados.rota;
  return (
    <div className="row g-2">
      {item ? (
        <>
          <div className="col-md-5"><label className="form-label small fw-semibold" htmlFor={`ip${sfx}`}>Ponto (com QR)</label>
            <select className="form-select" id={`ip${sfx}`} name="ponto_id" required defaultValue={String(item.ponto_id)}>{dados.pontos.map((p) => <option value={p.id} key={p.id}>{p.setor} · {p.ambiente} · {p.nome}</option>)}</select></div>
          <div className="col-md-4"><label className="form-label small fw-semibold" htmlFor={`im${sfx}`}>Checklist</label>
            <select className="form-select" id={`im${sfx}`} name="modelo_id" required defaultValue={String(item.modelo_id)}>{dados.modelos.map((m) => <option value={m.id} key={m.id}>{m.nome}</option>)}</select></div>
        </>
      ) : <PontosEChecklist dados={dados} />}
      <div className="col-md-3"><label className="form-label small fw-semibold" htmlFor={`io${sfx}`}>Ordem{!item && ' (do primeiro)'}</label>
        <input className="form-control" id={`io${sfx}`} name="ordem" inputMode="numeric" defaultValue={item ? String(item.ordem) : ''} /></div>
      <div className="col-md-7"><label className="form-label small fw-semibold" htmlFor={`ih${sfx}`}>Horários fixos</label>
        <input className="form-control" id={`ih${sfx}`} name="horarios" defaultValue={item ? item.horarios : ''} placeholder="Ex.: 07:00, 09:00, 11:00, 13:00" /></div>
      <div className="col-md-5"><label className="form-label small fw-semibold" htmlFor={`if${sfx}`}>e/ou a cada (minutos)</label>
        <input className="form-control" id={`if${sfx}`} name="frequencia_min" type="number" min={15} max={720} defaultValue={item && item.frequencia_min ? item.frequencia_min : ''} placeholder="Ex.: 60 (de hora em hora)" /></div>
      <div className="col-md-3"><label className="form-label small fw-semibold" htmlFor={`it${sfx}`}>Tempo previsto (minutos)</label>
        <input className="form-control" id={`it${sfx}`} name="tempo_previsto_min" type="number" min={1} max={480} defaultValue={item && item.tempo_previsto_min ? item.tempo_previsto_min : ''} placeholder="Ex.: 30" /></div>
      <fieldset className="col-md-5"><legend className="form-label small fw-semibold mb-1">Só nestes dias (vazio = todos os dias da rota)</legend>
        <div className="d-flex flex-wrap gap-1">{dados.dias.filter(([k]) => r.dias_semana.includes(k)).map(([k, v]) => (
          <label className="border rounded px-2 py-1 small" key={k}><input type="checkbox" name="dias_semana" value={k} defaultChecked={!!item && !!item.dias_semana && item.dias_semana.includes(k)} /> {v}</label>
        ))}</div></fieldset>
      <div className="col-md-4"><label className="form-label small fw-semibold" htmlFor={`ipd${sfx}`}>Horários diferentes num dia</label>
        <input className="form-control" id={`ipd${sfx}`} name="horarios_por_dia" defaultValue={item ? item.horarios_por_dia.map(([d, hs]) => `${d}: ${hs}`).join('; ') : ''} placeholder="Ex.: sáb: 07:00, 09:30" /></div>
    </div>
  );
}

/** A rota modelo e os turnos dela: o que vale para todos e o que é só deste. */
function TurnosDaRota({ dados }: { dados: DadosDaRota }) {
  const m = dados.roteiro;
  if (!m) return null;
  const lista = `/novo/rotas/locais/${dados.rota.local.id}`;
  if (m.turnos.length < 2) {
    return <p className="small text-muted">Para fazer esta mesma rota em outro turno (sem cadastrar área nem QR de novo) ou copiar para outra operação, use a <Ir href={lista}>lista de rotas da operação</Ir>.</p>;
  }
  return (
    <section className="fc-cartao mb-3" aria-labelledby="tit-turnos">
      <h2 className="h6 fw-bold" id="tit-turnos"><i className="bi bi-clock-history"></i> Turnos da rota “{m.nome}”</h2>
      <p className="small text-muted mb-2">Áreas, ordem e checklists valem para todos os turnos. Horários, responsável e registros são de cada um.</p>
      <ul className="list-unstyled small mb-1">
        {m.turnos.map((t) => (
          <li className="border-top py-1" key={t.id} data-testid={`turno-da-rota-${t.id}`}>
            {t.id === dados.rota.id
              ? <b>{t.turno} · {t.inicio} às {t.fim} (você está neste)</b>
              : <Ir href={`/novo/rotas/${t.id}`}>{t.turno} · {t.inicio} às {t.fim}</Ir>}
            {!t.ativa && ' · desativado'} · {t.responsaveis.length ? `Responsável: ${quemFaz(t.responsaveis, dados.dias)}` : 'Sem responsável'}
          </li>))}
      </ul>
      <Ir className="small" href={lista}>Incluir outro turno ou copiar para outra operação</Ir>
    </section>
  );
}

/** O que a linha diz sobre HOJE. A frase vem pronta do servidor (a régua do
 * agendador): "hoje: 07:00, 09:00" só quando a agenda gera tarefa hoje; fora
 * do dia da rota, no feriado, com a rota desativada ou a área excluída, "não
 * roda hoje (o motivo) · próxima: …". Sem a frase (resposta antiga), as horas
 * de hoje ou "não roda hoje" — nunca "hoje: nenhum". */
function deHoje(it: ItemDaRota): string {
  if (it.hoje_texto) return it.hoje_texto;
  return it.hoje.length ? `hoje: ${it.hoje.join(', ')}` : 'não roda hoje';
}

/** A linha de resumo de uma atividade, como a tela antiga escreve. */
function resumo(it: ItemDaRota, dias: DadosDaRota['dias']): string {
  const partes: string[] = [];
  let horas = '';
  if (it.horarios) horas += `Horários: ${it.horarios}`;
  if (it.horarios && it.frequencia_min) horas += ' · ';
  if (it.frequencia_min) horas += `a cada ${it.frequencia_min} min`;
  if (horas) partes.push(horas);
  if (it.tempo_previsto_min) partes.push(`· ${it.tempo_previsto_min} min previstos`);
  if (it.dias_semana) partes.push(`· só ${nomesDosDias(it.dias_semana, dias)}`);
  for (const [d, hs] of it.horarios_por_dia) partes.push(`· ${d}: ${hs}`);
  partes.push(`· ${deHoje(it)}`);
  return partes.join(' ');
}

export function Rota({ dados }: { dados: DadosDaRota }) {
  const { submeter, mandar, ocupado, aviso } = useFormulario();
  const r = dados.rota;
  const base = `${API}/${r.id}`;
  const pode = dados.pode_montar;
  // Quantos turnos a rota modelo tem (a área é de todos; o horário, de cada um).
  const nTurnos = dados.roteiro?.turnos.length ?? 1;
  const varios = nTurnos > 1;
  // Teste de estresse 4: as linhas com checklist LEGADO, diferente do que o
  // ponto pede. A conta vem do servidor; sem ela (resposta antiga), das linhas.
  const divergentes = dados.divergentes ?? dados.itens.filter((it) => it.ativo && it.divergencia).length;
  const atividades = useBusca(dados.itens, (it) => [it.ponto, it.modelo, it.horarios]);
  const atividadesAchadas = new Set(atividades.achados.map((it) => it.id));
  return (
    <div data-tela-pronta="rotas-rota">
      <Migalhas itens={[['Rotas', '/novo/rotas/'], [r.local.nome, `/novo/rotas/locais/${r.local.id}`], [r.nome, null]]} />
      <RecadosDoEnvio />{aviso}
      <h1 className="fc-titulo">{r.nome}</h1>
      <p className="fc-sub">{r.turno} · {r.inicio} às {r.fim}{r.intervalo_inicio && r.intervalo_fim && ` · intervalo ${r.intervalo_inicio} às ${r.intervalo_fim}`} · tolerância de {r.tolerancia_min} min · {nomesDosDias(r.dias_semana, dados.dias)}{!r.ativa && <> · <strong>desativada</strong></>}</p>
      {dados.agenda && (
        <p className={`alert ${dados.agenda.tem_hoje ? 'alert-info' : 'alert-warning'} small py-2`} data-agenda-de-hoje={dados.agenda.tem_hoje ? 'sim' : 'nao'}>
          <i className="bi bi-calendar-check"></i> {dados.agenda.texto}
        </p>
      )}
      <TurnosDaRota dados={dados} />
      {r.observacoes && (
        <section className="fc-cartao mb-3" aria-labelledby="tit-obs">
          <h2 className="h6 fw-bold" id="tit-obs"><i className="bi bi-info-circle"></i> Observações do plano</h2>
          <p className="small mb-0 fc-texto-livre">{r.observacoes}</p>
        </section>
      )}

      <section className="fc-cartao mb-3" aria-labelledby="tit-ativ">
        <h2 className="h6 fw-bold" id="tit-ativ"><i className="bi bi-list-check"></i> Atividades (onde, o quê e quando)</h2>
        {divergentes > 0 && (
          <div className="alert alert-warning small py-2 d-flex flex-wrap align-items-center gap-2" role="alert" data-testid="checklists-divergentes">
            <span><i className="bi bi-exclamation-triangle" aria-hidden="true"></i> <b>{divergentes === 1 ? '1 linha está' : `${divergentes} linhas estão`} com checklist antigo, diferente do que o ambiente do ponto pede.</b> São escolhas de antes de o sistema ler o ambiente, ou feitas à mão; nada foi trocado sozinho. Cada linha abaixo diz o que tem e o que o ponto pede.</span>
            {pode && (
              <button className="btn btn-warning btn-sm fw-bold" type="button" disabled={ocupado} data-testid="acertar-todos"
                onClick={() => mandar(`${base}/checklists/acertar`)}>
                {divergentes === 1 ? 'Acertar esta linha' : `Acertar as ${divergentes} linhas`}
              </button>)}
          </div>
        )}
        <CampoBusca id="busca-atividade" rotulo="Buscar atividade" dica="Ponto, checklist ou horário" busca={atividades.busca} aoMudar={atividades.setBusca}
          achados={atividades.achados.length} total={dados.itens.length} um="atividade" varios="atividades" />
        {dados.itens.length > 0 && atividades.achados.length === 0 && <SemResultado busca={atividades.busca} dica="ponto, checklist ou horário" limpar={() => atividades.setBusca('')} />}
        {dados.itens.length ? dados.itens.map((it) => (
          // Escondida, e não retirada: o que foi mexido em "Alterar" continua lá.
          <div className={`border-top py-2${it.ativo ? '' : ' text-muted'}`} key={it.id} data-atividade={it.id} hidden={!atividadesAchadas.has(it.id)}>
            <div className="d-flex flex-wrap gap-2 align-items-center">
              <span className="fw-semibold">{it.ponto}</span>
              <span className="small">{it.modelo}</span>
              {!it.ativo && <span className="badge text-bg-secondary">fora da rota</span>}
              {it.ativo && it.area_ativa === false && <span className="badge text-bg-secondary" data-testid={`area-excluida-${it.id}`}>área excluída: não gera tarefa</span>}
              {it.ativo && it.divergencia && <span className="badge text-bg-warning" data-testid={`divergente-${it.id}`}>Checklist antigo, divergente</span>}
            </div>
            {it.ativo && it.divergencia && (
              <div className="small d-flex flex-wrap align-items-center gap-2 mt-1" data-testid={`divergencia-${it.id}`}>
                <span>{it.divergencia.texto}</span>
                {pode && (
                  <button className="btn btn-outline-primary btn-sm" type="button" disabled={ocupado}
                    onClick={() => mandar(`${base}/itens/${it.id}/checklist/acertar`)}>
                    Usar o de “{it.divergencia.pede}”
                  </button>)}
              </div>
            )}
            <div className="small text-muted">{resumo(it, dados.dias)}</div>
            {pode && (
              <details className="mt-1"><summary className="small">Alterar</summary>
                <form method="post" className="mt-2" onSubmit={submeter(`${base}/itens/${it.id}`)}>
                  <CamposItem item={it} dados={dados} />
                  <button className="btn btn-primary btn-sm fw-bold mt-2" type="submit" disabled={ocupado}>Salvar</button>
                </form>
                <form method="post" className="mt-2" onSubmit={submeter(`${base}/itens/${it.id}`)}>
                  <input type="hidden" name="ativo" value={it.ativo ? '0' : '1'} />
                  <button className="btn btn-outline-secondary btn-sm" type="submit" disabled={ocupado}>{it.ativo ? (varios ? 'Tirar de todos os turnos' : 'Tirar da rota') : (varios ? 'Voltar em todos os turnos' : 'Voltar para a rota')}</button>
                </form>
              </details>
            )}
          </div>
        )) : <p className="small text-muted">Nenhuma atividade ainda.</p>}
        {pode && (!dados.pontos.length || !dados.modelos.length ? (
          <div className="alert alert-warning small mt-2">Para incluir atividades, a operação precisa de {!dados.pontos.length && <Ir href={dados.links.estrutura}>pontos com QR</Ir>}{!dados.pontos.length && !dados.modelos.length && ' e de '}{!dados.modelos.length && <Ir href={`/novo/rotas/locais/${r.local.id}`}>checklist publicado</Ir>}.</div>
        ) : (
          <details className="mt-2" open={!dados.itens.length}><summary className="fw-semibold">+ Incluir pontos na rota</summary>
            {/* (A chave: depois de incluir, os pontos marcados voltam a zero.) */}
            {varios && <p className="small alert alert-info py-2 mt-2 mb-0" data-testid="como-entra-nos-turnos">A área entra nos {nTurnos} turnos desta rota. Neste, com os horários que você escrever; nos outros, com os mesmos horários contados a partir do início de cada turno (1 hora depois do começo aqui é 1 hora depois do começo lá). Ajuste em cada um.</p>}
            <form method="post" className="mt-2" onSubmit={submeter(`${base}/itens`)} key={`novo-${dados.itens.length}`}>
              <CamposItem item={null} dados={dados} />
              <button className="btn btn-primary btn-sm fw-bold mt-2" type="submit" disabled={ocupado}>Incluir</button>
            </form>
          </details>
        ))}
      </section>

      <section className="fc-cartao mb-3" aria-labelledby="tit-esc">
        <h2 className="h6 fw-bold" id="tit-esc"><i className="bi bi-person-badge"></i> Quem executa (escala)</h2>
        {pode && dados.escalas.length > 0 && <p className="small text-muted mb-1">Para trocar o responsável, encerre a escala atual e escale a outra pessoa.{varios && ' Os outros turnos não mudam.'}</p>}
        {dados.escalas.length ? dados.escalas.map((e) => (
          <div className="d-flex flex-wrap gap-2 align-items-center border-top py-2" key={e.id}>
            <span className="fw-semibold">{e.nome}</span>
            <span className="small text-muted">{nomesDosDias(e.dias_semana, dados.dias)} · desde {e.desde}{e.ate && ` até ${e.ate}`}</span>
            {pode && (
              <form method="post" className="ms-auto m-0" onSubmit={submeter(`${base}/escalas/${e.id}/encerrar`)}>
                <button className="btn btn-outline-secondary btn-sm" type="submit" disabled={ocupado}>Encerrar escala</button>
              </form>
            )}
          </div>
        )) : <p className="small text-muted">Ninguém escalado: as tarefas aparecem para todo o pessoal da operação.</p>}
        {/* Sem ninguém para escalar, a tela diz por quê e o que fazer — no
            lugar de um seletor vazio que só deixa escolher "Escolha". */}
        {pode && dados.sem_quem_escalar && (
          <div className="alert alert-warning small mt-2 mb-0" role="alert" data-testid="sem-quem-escalar">{dados.sem_quem_escalar}</div>
        )}
        {pode && !dados.sem_quem_escalar && (
          <details className="mt-2"><summary className="fw-semibold">+ Escalar pessoa</summary>
            <form method="post" className="mt-2" onSubmit={submeter(`${base}/escalas`)}>
              <div className="row g-2">
                <div className="col-md-4"><label className="form-label small fw-semibold" htmlFor="epes">Pessoa</label>
                  <select className="form-select" id="epes" name="user_id" required defaultValue=""><option value="">Escolha</option>{dados.pessoas.map((p) => <option value={p.id} key={p.id}>{p.nome} — {p.perfil}</option>)}</select></div>
                <div className="col-6 col-md-2"><label className="form-label small fw-semibold" htmlFor="eini">A partir de</label><input className="form-control" id="eini" name="data_inicio" type="date" defaultValue={dados.hoje} required /></div>
                <div className="col-6 col-md-2"><label className="form-label small fw-semibold" htmlFor="efim">Até (opcional)</label><input className="form-control" id="efim" name="data_fim" type="date" /></div>
                <fieldset className="col-md-4"><legend className="form-label small fw-semibold mb-1">Dias</legend>
                  <div className="d-flex flex-wrap gap-1">{dados.dias.map(([k, v]) => <label className="border rounded px-2 py-1 small" key={k}><input type="checkbox" name="dias_semana" value={k} defaultChecked={r.dias_semana.includes(k)} /> {v}</label>)}</div></fieldset>
              </div>
              <button className="btn btn-primary btn-sm fw-bold mt-2" type="submit" disabled={ocupado}>Escalar</button>
            </form>
          </details>
        )}
      </section>

      {pode && (
        <details className="fc-cartao mb-3"><summary className="fw-bold">{varios ? 'Alterar este turno (nome, horário, tolerância, dias)' : 'Alterar a rota (turno, horário, tolerância, dias)'}</summary>
          <form method="post" className="mt-3" onSubmit={submeter(base)}>
            <CamposRota r={r} dias={dados.dias} />
            <button className="btn btn-primary fw-bold mt-2" type="submit" disabled={ocupado}>Salvar</button>
          </form>
          <form method="post" className="mt-3" onSubmit={submeter(`${base}/ativo`)}>
            <input type="hidden" name="ativo" value={r.ativa ? '0' : '1'} />
            <button className="btn btn-outline-secondary btn-sm" type="submit" disabled={ocupado}>{r.ativa ? (varios ? 'Desativar só este turno' : 'Desativar a rota') : (varios ? 'Reativar este turno' : 'Reativar a rota')}</button>
          </form>
        </details>
      )}
    </div>
  );
}
