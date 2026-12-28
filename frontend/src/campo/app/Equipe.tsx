// A equipe do dia no aplicativo de campo — a tela única do supervisor, por
// cliente (teste de estresse, 27/12/2026): em cada operação, quem está escalado
// (pela escala de posto OU pela rota), o andamento das rotas do dia e os
// avisos do público em aberto. Nasceu na Fase 1d como cópia de
// templates/equipes/app_equipe.html, que lia só a escala de posto.
// Os envios vão a /api/v1/campo/equipe/... e chamam a mesma ação da antiga
// (equipes.telas.acao_app_presenca e acao_app_cobertura).
import { useEffect, useState } from 'react';
import { useLocation } from 'react-router';
import { Destino } from '../CascaCampo';
import { linha } from '../turno/regras';
import { useEnvioDoCampo } from './comum';
import type { DadosDaEquipe, LinhaDaEquipe, LocalDaEquipe } from './tipos';
import { AtrasadoAgora } from '../../atrasos';
import { acha, CampoBusca, SemResultado } from '../../Busca';
import { diaRelativo, eHoje } from '../../datas';
import { plural } from '../../textos';

const API = '/api/v1/campo/equipe';

/** O título da tela: "Equipe de hoje (27/12/2026)" só quando o dia aberto é
 *  hoje EM BRASÍLIA, pelo relógio de quem lê; senão "de ontem", "de amanhã"
 *  ou a data. */
export function tituloDaEquipe(d: Pick<DadosDaEquipe, 'data' | 'dia'>, agora: Date = new Date()): string {
  const quando = diaRelativo(d.data, agora);
  return !quando || /^\d/.test(quando) ? `Equipe de ${d.dia}` : `Equipe de ${quando} (${d.dia})`;
}

/** Quem a busca acha: o nome da pessoa e o posto/horário/rota da linha. */
const textosDaLinha = (l: LinhaDaEquipe) => [l.funcionario, l.detalhe, l.presenca?.rotulo];
/** A pessoa de uma linha (a mesma em dois turnos conta uma vez). */
const pessoaDe = (l: LinhaDaEquipe) => l.pessoa || l.funcionario;

/** A âncora da linha: a escala de posto ou, na linha da rota, rota + pessoa. */
function ancora(l: LinhaDaEquipe) {
  return l.da_rota ? `rota-${l.da_rota.rota_id}-${l.da_rota.user_id ?? 'f' + l.da_rota.funcionario_id}`
    : `escala-${l.escala_id}`;
}

function Linha({ l, dia, cliente, situacoes, causas, cobridores, mandar, ocupado, lanca }: {
  l: LinhaDaEquipe; dia: string; cliente: number | null; situacoes: [string, string][];
  /** A lista das causas da falta (painel "Prejuízo e causa"). */
  causas: [string, string][];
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
      if (l.da_rota.user_id) fd.append('user_id', String(l.da_rota.user_id));
      else fd.append('funcionario_id', String(l.da_rota.funcionario_id));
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
  // Quem pode cobrir: todos do lugar, menos quem faltou.
  const podemCobrir = cobridores.filter((f) => String(f.id) !== String(l.funcionario_id));
  return (
    <div className={l.continua ? 'fc-app-item fc-app-continua' : 'fc-app-item'} id={ancora(l)} data-pessoa={l.pessoa || undefined}>
      <div className="d-flex flex-wrap align-items-center gap-2">
        {/* Teste de estresse 4: a mesma pessoa em outro turno do dia não vira
            "outra pessoa" — o nome fica uma vez; aqui, só o turno a mais. */}
        {l.continua
          ? <span className="small fw-semibold text-muted" data-testid="outro-turno"><i className="bi bi-arrow-return-right" aria-hidden="true"></i> {l.funcionario}: outro turno no mesmo dia</span>
          : <span className="fw-semibold text-break">{l.funcionario}</span>}
        {l.da_rota && <span className="badge text-bg-light" title="Escalado(a) na rota, sem escala de posto">Pela rota</span>}
        {p && <span className={`badge fc-pres-badge fc-pres-${p.situacao}`}>{p.rotulo}</span>}
      </div>
      <span className="small text-muted text-break">{l.detalhe}</span>
      {lanca && (
        <div className="d-flex flex-wrap gap-2 mt-2">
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
        <p className="small mt-2 mb-0 text-break"><i className="bi bi-arrow-left-right" aria-hidden="true"></i> Falta coberta por <b>{p.cobertura.funcionario}</b> — {p.cobertura.motivo}
          {p.cobertura.causa && <span className="d-block text-muted">Causa: {p.cobertura.causa}</span>}
          {p.cobertura.valor && <span className="d-block text-muted">Valor da cobertura: {p.cobertura.valor}</span>}
        </p>
      ) : (
        <>
          {/* A falta sem cobertura é dita com todas as letras: o posto está
              descoberto até alguém registrar quem cobre. */}
          <p className="small fw-semibold text-danger mt-2 mb-0" data-testid="falta-sem-cobertura">
            <i className="bi bi-exclamation-triangle" aria-hidden="true"></i> Falta SEM cobertura: ninguém está cobrindo este turno.
            {!lanca && ' Avise o supervisor ou a gestão: são eles que registram quem cobre.'}
          </p>
          {lanca && (podemCobrir.length === 0 ? (
            // Sem ninguém para escolher, a ação fica bloqueada com o motivo e
            // o que fazer — não um formulário com a lista vazia.
            <p className="small text-muted mt-1 mb-0" data-testid="sem-quem-cubra">
              Não dá para registrar a cobertura agora: não há outra pessoa ativa nesta operação para escolher.
              Cadastre quem vai cobrir (no site, em Pessoas e acessos, com esta operação liberada) e volte aqui.
            </p>
          ) : (
            <details className="mt-2">
              <summary className="fw-semibold small">Registrar quem cobriu esta falta</summary>
              <form method="post" className="mt-2" onSubmit={cobrir}>
                <label className="form-label small" htmlFor={`cq${p.id}`}>Quem cobriu</label>
                <select className="form-select mb-2" id={`cq${p.id}`} name="funcionario_id" required>
                  {podemCobrir.map((f) => <option value={f.id} key={f.id}>{f.nome}</option>)}
                </select>
                <label className="form-label small" htmlFor={`cm${p.id}`}>Motivo</label>
                <input className="form-control mb-2" id={`cm${p.id}`} name="motivo" required minLength={3} maxLength={300} placeholder="Ex.: atestado médico, folga trocada" />
                {/* Opcionais: quem está no posto não fica travado. */}
                {causas.length > 0 && (
                  <>
                    <label className="form-label small" htmlFor={`cc${p.id}`}>Causa (opcional)</label>
                    <select className="form-select mb-2" id={`cc${p.id}`} name="causa" defaultValue="">
                      <option value="">Não sei / não informar</option>
                      {causas.map(([k, v]) => <option value={k} key={k}>{v}</option>)}
                    </select>
                  </>
                )}
                <label className="form-label small" htmlFor={`cv${p.id}`}>Valor em R$ (opcional)</label>
                <input className="form-control" id={`cv${p.id}`} name="custo" inputMode="decimal" maxLength={20} placeholder="Ex.: 150,00" autoComplete="off" aria-describedby={`cvd${p.id}`} />
                <p className="form-text mt-1" id={`cvd${p.id}`}>Deixe vazio se não souber. Se a cobertura não teve custo extra, digite 0.</p>
                <button className="btn btn-primary w-100 fc-app-acao" type="submit" disabled={ocupado}>Registrar cobertura</button>
              </form>
            </details>
          ))}
        </>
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

/** Uma operação no dia: os avisos em aberto, as rotas e a equipe. Com a busca
 *  ligada, só as pessoas achadas (a operação sem nenhuma some da tela). */
function LocalDoDia({ loc, dados, mandar, ocupado, busca }: {
  loc: LocalDaEquipe; dados: DadosDaEquipe; mandar: (url: string, corpo: FormData) => void; ocupado: boolean;
  busca: string;
}) {
  const buscando = busca.trim() !== '';
  // A linha "outro turno" cuja primeira linha a busca tirou vira linha comum
  // (com o nome por extenso), para não ficar um "continua" sem dono.
  const linhas = loc.linhas.filter((l) => acha(textosDaLinha(l), busca))
    .map((l, i, lista) => (l.continua && (i === 0 || pessoaDe(lista[i - 1]) !== pessoaDe(l)) ? { ...l, continua: false } : l));
  if (buscando && linhas.length === 0) return null;
  // "começou ontem" só quando o dia aberto é hoje; num dia passado, "no dia anterior".
  const antes = eHoje(dados.data) ? 'ontem' : 'no dia anterior';
  const rotas = loc.rotas || [];
  const avisos = loc.avisos;
  const tambem = loc.tambem || [];
  const lanca = dados.pode_lancar !== false;
  return (
    <section className="fc-cartao mb-3" aria-labelledby={`tit-l${loc.id}`} data-local={loc.id}>
      <h3 className="h6 fw-bold text-break" id={`tit-l${loc.id}`}><i className="bi bi-geo-alt" aria-hidden="true"></i> {loc.nome}</h3>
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
              <span className="text-break">{linha(r.nome, `das ${r.horario}${r.de_ontem ? ` (começou ${antes})` : ''}`, r.quem && `quem faz: ${r.quem}`)}</span>
              {/* A rota sem ninguém é um alerta, com o que fazer — não um detalhe da linha. */}
              {!r.quem && <span className="badge text-bg-warning text-wrap text-start" data-testid={`rota-sem-ninguem-${r.id}`}>Ninguém escalado: escolha “Quem faz” na rota, no site</span>}
              {/* "0 de 0 tarefas feitas" não diz nada: sem tarefa, a rota não tem nada previsto no dia. */}
              <span className="badge text-bg-light">{r.total > 0 ? `${r.feitas} de ${plural(r.total, 'tarefa feita', 'tarefas feitas')}` : 'Nenhuma tarefa prevista'}</span>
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
      {loc.linhas.length > 0 ? linhas.map((l) => (
        <Linha l={l} dia={dados.data} cliente={dados.cliente ?? null} situacoes={dados.situacoes}
          causas={dados.causas ?? []} cobridores={loc.cobridores} mandar={mandar} ocupado={ocupado} lanca={lanca} key={ancora(l)} />
      )) : (
        <p className="small text-muted mb-0">Ninguém escalado nesta operação neste dia. Escale alguém na rota ("Quem faz") ou lance a escala de posto, no site.</p>
      )}
      {/* Teste de estresse 2: quem é da operação e não está na escala do dia —
          o encarregado sem rota e o contato do cliente (gestor do portal). */}
      {tambem.length > 0 && !buscando && (
        <div className="mt-2 pt-2 border-top" data-testid={`tambem-${loc.id}`}>
          <div className="small fw-semibold"><i className="bi bi-person-badge" aria-hidden="true"></i> Também nesta operação</div>
          {tambem.map((t, n) => (
            <div className="small py-1 text-break" key={n} data-tipo={t.tipo}>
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
  // A busca de pessoa (a equipe de um cliente passa fácil de 8 linhas): conta
  // PESSOAS, não linhas — quem tem dois turnos no dia é uma pessoa só.
  const [busca, setBusca] = useState('');
  const todas = clientes.flatMap((c) => c.locais.flatMap((loc) => loc.linhas));
  const pessoas = new Set(todas.map(pessoaDe)).size;
  const achadas = new Set(todas.filter((l) => acha(textosDaLinha(l), busca)).map(pessoaDe)).size;
  const buscando = busca.trim() !== '';
  return (
    <div data-tela-pronta="campo-equipe">
      {aviso}
      <h1 className="fc-titulo">{tituloDaEquipe(dados)}</h1>
      <p className="fc-sub">O dia de cada cliente num lugar só: quem está escalado (pela escala de posto ou pela rota), como andam as rotas e os avisos pelo QR em aberto. {dados.pode_lancar === false
        ? 'Você vê a equipe das suas operações; a presença (veio, faltou, atrasou) é lançada pelo supervisor ou pela gestão.'
        : 'Marque quem veio, quem faltou e quem atrasou. Se alguém cobriu a falta, registre quem foi e o motivo.'}</p>
      <div className="d-flex flex-wrap gap-2 mb-3">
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
      {temAlgo && (
        <CampoBusca id="busca-equipe" rotulo="Buscar pessoa" dica="Nome, posto ou rota" busca={busca} aoMudar={setBusca}
          achados={achadas} total={pessoas} um="pessoa escalada" varios="pessoas escaladas" />
      )}
      {temAlgo && buscando && achadas === 0 && (
        <SemResultado busca={busca} dica="o nome da pessoa, o posto ou a rota" limpar={() => setBusca('')} />
      )}
      {temAlgo ? clientes.map((c) => {
        // Com a busca ligada, o cliente sem ninguém achado some junto.
        const comGente = c.locais.filter((loc) => !buscando || loc.linhas.some((l) => acha(textosDaLinha(l), busca)));
        if (buscando ? comGente.length === 0 : !(c.locais.length > 0 || c.sem_nada.length > 0)) return null;
        return (
          <section className="mb-3" aria-label={c.nome || 'Operações'} key={c.id} data-cliente={c.id}>
            {c.nome && <h2 className="h6 fw-bold text-uppercase text-muted text-break"><i className="bi bi-building" aria-hidden="true"></i> {c.nome}</h2>}
            {comGente.map((loc) => <LocalDoDia loc={loc} dados={dados} mandar={mandar} ocupado={ocupado} busca={busca} key={loc.id} />)}
            {c.sem_nada.length > 0 && !buscando && (
              <p className="small text-muted text-break">Sem escala nem rota neste dia: {c.sem_nada.join(', ')}.</p>
            )}
          </section>
        );
      }) : (
        <div className="fc-cartao fc-vazio">Ninguém escalado neste dia nas suas operações. A equipe do dia sai de quem está escalado nas rotas (em cada rota, "Quem faz") e da escala de posto. A escala é lançada no site, em Rotas › Equipe.</div>
      )}
    </div>
  );
}
