// A equipe do dia no aplicativo de campo — a tela única do supervisor, por
// cliente (teste de estresse, 27/12/2026): em cada local, quem está escalado
// (pela escala de posto OU pela rota), o andamento das rotas do dia e os
// avisos do público em aberto. Nasceu na Fase 1d como cópia de
// templates/equipes/app_equipe.html, que lia só a escala de posto.
// Os envios vão a /api/v1/campo/equipe/... e chamam a mesma ação da antiga
// (equipes.telas.acao_app_presenca e acao_app_cobertura).
import { useEffect } from 'react';
import { useLocation } from 'react-router';
import { Destino } from '../CascaCampo';
import { useEnvioDoCampo } from './comum';
import type { DadosDaEquipe, LinhaDaEquipe, LocalDaEquipe } from './tipos';
import { AtrasadoAgora } from '../../atrasos';

const API = '/api/v1/campo/equipe';

function plural(n: number, um: string, varios: string) {
  return `${n} ${n === 1 ? um : varios}`;
}

/** A âncora da linha: a escala de posto ou, na linha da rota, rota + pessoa. */
function ancora(l: LinhaDaEquipe) {
  return l.da_rota ? `rota-${l.da_rota.rota_id}-${l.da_rota.user_id}` : `escala-${l.escala_id}`;
}

function Linha({ l, dia, cliente, situacoes, cobridores, mandar, ocupado, lanca }: {
  l: LinhaDaEquipe; dia: string; cliente: number | null; situacoes: [string, string][];
  cobridores: { id: number | string; nome: string }[];
  mandar: (url: string, corpo: FormData) => void; ocupado: boolean;
  /** Quem só vê a equipe (o encarregado) não tem os botões da presença. */
  lanca: boolean;
}) {
  const p = l.presenca;
  const marcar = (situacao: string) => {
    const fd = new FormData();
    if (l.da_rota) {
      fd.append('rota_id', String(l.da_rota.rota_id));
      fd.append('user_id', String(l.da_rota.user_id));
    } else {
      fd.append('escala_id', String(l.escala_id));
    }
    fd.append('data', dia);
    fd.append('situacao', situacao);
    if (cliente !== null) fd.append('cliente', String(cliente));
    mandar(`${API}/presenca`, fd);
  };
  const cobrir = (ev: React.FormEvent<HTMLFormElement>) => {
    ev.preventDefault();
    if (!p) return;
    const fd = new FormData(ev.currentTarget);
    // "u7" = pessoa do campo ainda sem cadastro de funcionário: vai o login.
    const quem = String(fd.get('funcionario_id') || '');
    if (quem.startsWith('u')) {
      fd.delete('funcionario_id');
      fd.append('user_id', quem.slice(1));
    }
    if (cliente !== null) fd.append('cliente', String(cliente));
    mandar(`${API}/presencas/${p.id}/cobertura`, fd);
  };
  return (
    <div className={l.continua ? 'fc-app-item fc-app-continua' : 'fc-app-item'} id={ancora(l)} data-pessoa={l.pessoa || undefined}>
      <div className="d-flex flex-wrap align-items-center gap-2">
        {/* Teste de estresse 4: a mesma pessoa em outro turno do dia não vira
            "outra pessoa" — o nome fica uma vez; aqui, só o turno a mais. */}
        {l.continua
          ? <span className="small fw-semibold text-muted" data-testid="outro-turno"><i className="bi bi-arrow-return-right" aria-hidden="true"></i> {l.funcionario}: outro turno no mesmo dia</span>
          : <span className="fw-semibold">{l.funcionario}</span>}
        {l.da_rota && <span className="badge text-bg-light" title="Escalado(a) na rota, sem escala de posto">Pela rota</span>}
        {p && <span className={`badge fc-pres-badge fc-pres-${p.situacao}`}>{p.rotulo}</span>}
      </div>
      <span className="small text-muted">{l.detalhe}</span>
      {lanca && (
        <div className="d-flex gap-2 mt-2">
          {situacoes.map(([k, v]) => {
            const marcada = p?.situacao === k;
            return (
              <button className={`btn ${marcada ? 'btn-primary' : 'btn-outline-primary'} flex-fill fc-app-acao`}
                type="button" key={k} aria-pressed={marcada || undefined} disabled={ocupado}
                onClick={() => marcar(k)}>{v}</button>
            );
          })}
        </div>
      )}
      {!lanca && !p && <span className="small text-muted">Presença ainda não lançada.</span>}
      {p && p.situacao === 'faltou' && (p.cobertura ? (
        <p className="small mt-2 mb-0"><i className="bi bi-arrow-left-right" aria-hidden="true"></i> Coberto por <b>{p.cobertura.funcionario}</b> — {p.cobertura.motivo}</p>
      ) : lanca && (
        <details className="mt-2">
          <summary className="fw-semibold small">Alguém cobriu esta falta?</summary>
          <form method="post" className="mt-2" onSubmit={cobrir}>
            <label className="form-label small" htmlFor={`cq${p.id}`}>Quem cobriu</label>
            <select className="form-select mb-2" id={`cq${p.id}`} name="funcionario_id" required>
              {cobridores.filter((f) => String(f.id) !== String(l.funcionario_id)).map((f) => <option value={f.id} key={f.id}>{f.nome}</option>)}
            </select>
            <label className="form-label small" htmlFor={`cm${p.id}`}>Motivo</label>
            <input className="form-control mb-2" id={`cm${p.id}`} name="motivo" required minLength={3} maxLength={300} placeholder="Ex.: atestado médico, folga trocada" />
            <button className="btn btn-primary w-100 fc-app-acao" type="submit" disabled={ocupado}>Registrar cobertura</button>
          </form>
        </details>
      ))}
    </div>
  );
}

/** A frase dos avisos pelo QR quando a API não a mandou pronta (a de antes
 * do teste de estresse 4): o total e, dentro dele, os fora do prazo. */
export function fraseDosAvisos(abertos: number, atrasados: number): string {
  const total = plural(abertos, 'aviso pelo QR em aberto', 'avisos pelo QR em aberto');
  if (!atrasados) return `${total}, ${abertos === 1 ? 'que não está fora do prazo' : 'nenhum fora do prazo'}.`;
  if (atrasados >= abertos) return `${total}, ${abertos === 1 ? 'fora do prazo' : 'todos fora do prazo'}.`;
  return `${total}: ${atrasados} fora do prazo e ${abertos - atrasados} no prazo ou sem prazo.`;
}

/** Um local no dia: os avisos em aberto, as rotas e a equipe. */
function LocalDoDia({ loc, dados, mandar, ocupado }: {
  loc: LocalDaEquipe; dados: DadosDaEquipe; mandar: (url: string, corpo: FormData) => void; ocupado: boolean;
}) {
  const rotas = loc.rotas || [];
  const avisos = loc.avisos;
  const tambem = loc.tambem || [];
  const lanca = dados.pode_lancar !== false;
  return (
    <section className="fc-cartao mb-3" aria-labelledby={`tit-l${loc.id}`} data-local={loc.id}>
      <h3 className="h6 fw-bold" id={`tit-l${loc.id}`}><i className="bi bi-geo-alt" aria-hidden="true"></i> {loc.nome}</h3>
      {/* A mesma conta do Painel e do Rotas ao vivo (teste de estresse 3). */}
      <AtrasadoAgora atraso={loc.atraso} id={loc.id} />
      {/* Teste de estresse 4: uma frase só, com o nome da conta única ("aviso
          pelo QR"). Antes eram dois selos ("N avisos do público em aberto" e
          "N fora do prazo") logo abaixo de "Atrasado agora: N avisos pelo QR":
          o mesmo aviso parecia contado duas vezes. Os números não mudaram. */}
      {avisos && avisos.abertos > 0 && (
        <p className="small mb-2" data-testid={`avisos-${loc.id}`}>
          <Destino className="badge text-bg-warning text-decoration-none" href={dados.url_avisos || '/novo/app/'}>
            <i className="bi bi-megaphone" aria-hidden="true"></i> Avisos pelo QR
          </Destino>{' '}
          {avisos.texto || fraseDosAvisos(avisos.abertos, avisos.atrasados)}
        </p>
      )}
      {rotas.length > 0 && (
        <div className="mb-2" data-testid={`rotas-${loc.id}`}>
          <div className="small fw-semibold"><i className="bi bi-list-check" aria-hidden="true"></i> Rotas do dia</div>
          {rotas.map((r) => (
            <div className="small d-flex flex-wrap align-items-center gap-2 py-1" key={`${r.id}-${r.de_ontem ? 'ontem' : 'hoje'}`} data-testid={`rota-do-dia-${r.id}${r.de_ontem ? '-ontem' : ''}`}>
              <span>{r.nome} · das {r.horario}{r.de_ontem ? ' (começou ontem)' : ''}{r.quem ? ` · quem faz: ${r.quem}` : ' · ninguém escalado'}</span>
              <span className="badge text-bg-light">{r.feitas} de {plural(r.total, 'tarefa feita', 'tarefas feitas')}</span>
              {r.atrasadas > 0 && <span className="badge text-bg-danger">{plural(r.atrasadas, 'atrasada', 'atrasadas')}</span>}
              {r.nao_feitas > 0 && <span className="badge text-bg-secondary">{plural(r.nao_feitas, 'não feita', 'não feitas')}</span>}
            </div>
          ))}
          {loc.url_rotas && <a className="small" href={loc.url_rotas}>Ver as tarefas do dia no site</a>}
        </div>
      )}
      {loc.pessoas !== undefined && loc.linhas.length > 0 && (
        <div className="small fw-semibold" data-testid={`pessoas-${loc.id}`}><i className="bi bi-people" aria-hidden="true"></i> Equipe do dia: {plural(loc.pessoas, 'pessoa', 'pessoas')}</div>
      )}
      {loc.linhas.length > 0 ? loc.linhas.map((l) => (
        <Linha l={l} dia={dados.data} cliente={dados.cliente ?? null} situacoes={dados.situacoes}
          cobridores={loc.cobridores} mandar={mandar} ocupado={ocupado} lanca={lanca} key={ancora(l)} />
      )) : (
        <p className="small text-muted mb-0">Ninguém escalado neste local neste dia. Escale alguém na rota ("Quem faz") ou lance a escala de posto, no site.</p>
      )}
      {/* Teste de estresse 2: quem é do local e não está na escala do dia —
          o encarregado sem rota e o contato do cliente (gestor do portal). */}
      {tambem.length > 0 && (
        <div className="mt-2 pt-2 border-top" data-testid={`tambem-${loc.id}`}>
          <div className="small fw-semibold"><i className="bi bi-person-badge" aria-hidden="true"></i> Também neste local</div>
          {tambem.map((t, n) => (
            <div className="small py-1" key={n} data-tipo={t.tipo}>
              <span className="fw-semibold">{t.nome}</span> <span className={`badge ${t.tipo === 'contato' ? 'text-bg-info' : 'text-bg-light'}`}>{t.papel}</span>{' '}
              <span className="text-muted">{t.detalhe}</span>
            </div>
          ))}
        </div>
      )}
    </section>
  );
}

export function Equipe({ dados }: { dados: DadosDaEquipe }) {
  const { mandar, ocupado, aviso } = useEnvioDoCampo();
  const { hash } = useLocation();
  // Depois de marcar, volta à pessoa marcada (o ``#escala-<id>`` da antiga).
  useEffect(() => {
    if (hash) document.getElementById(hash.slice(1))?.scrollIntoView?.({ block: 'center' });
  }, [hash, dados]);
  // Por cliente; a resposta antiga (só ``locais``) vira um grupo sem nome.
  const clientes = dados.clientes ?? [{ id: -1, nome: '', locais: dados.locais, sem_nada: [] }];
  const temAlgo = clientes.some((c) => c.locais.length > 0);
  const filtro = dados.filtro || [];
  return (
    <div data-tela-pronta="campo-equipe">
      {aviso}
      <h1 className="fc-titulo">Equipe · {dados.dia}</h1>
      <p className="fc-sub">O dia de cada cliente num lugar só: quem está escalado (pela escala de posto ou pela rota), como andam as rotas e os avisos pelo QR em aberto. {dados.pode_lancar === false
        ? 'Você vê a equipe dos seus locais; a presença (veio, faltou, atrasou) é lançada pelo supervisor ou pela gestão.'
        : 'Marque quem veio, quem faltou e quem atrasou. Se alguém cobriu a falta, registre quem foi e o motivo.'}</p>
      <div className="d-flex gap-2 mb-3">
        <Destino className="btn btn-outline-secondary flex-fill" href={dados.ontem}><i className="bi bi-chevron-left" aria-hidden="true"></i> Dia anterior</Destino>
        {dados.amanha && <Destino className="btn btn-outline-secondary flex-fill" href={dados.amanha}>Dia seguinte <i className="bi bi-chevron-right" aria-hidden="true"></i></Destino>}
      </div>
      {filtro.length > 0 && (
        <nav className="d-flex flex-wrap gap-2 mb-3" aria-label="Escolher o cliente">
          {filtro.map((f) => {
            const atual = (f.id ?? null) === (dados.cliente ?? null);
            return (
              <Destino className={`btn btn-sm ${atual ? 'btn-primary' : 'btn-outline-primary'}`} href={f.url}
                aria-current={atual ? 'page' : undefined} key={f.id ?? 'todos'}>{f.nome}</Destino>
            );
          })}
        </nav>
      )}
      {temAlgo ? clientes.map((c) => (c.locais.length > 0 || c.sem_nada.length > 0) && (
        <section className="mb-3" aria-label={c.nome || 'Locais'} key={c.id} data-cliente={c.id}>
          {c.nome && <h2 className="h6 fw-bold text-uppercase text-muted"><i className="bi bi-building" aria-hidden="true"></i> {c.nome}</h2>}
          {c.locais.map((loc) => <LocalDoDia loc={loc} dados={dados} mandar={mandar} ocupado={ocupado} key={loc.id} />)}
          {c.sem_nada.length > 0 && (
            <p className="small text-muted">Sem escala nem rota neste dia: {c.sem_nada.join(', ')}.</p>
          )}
        </section>
      )) : (
        <div className="fc-cartao fc-vazio">Ninguém escalado neste dia nos seus locais. A equipe do dia sai de quem está escalado nas rotas (em cada rota, "Quem faz") e da escala de posto. A escala é lançada no site, em Rotas › Equipe.</div>
      )}
    </div>
  );
}
