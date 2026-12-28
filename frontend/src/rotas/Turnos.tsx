// A lista de rotas da operação (regra do dono, 28/12/2026): a rota é o MODELO
// (áreas com QR e checklists, uma vez só) e cada TURNO dela tem horário,
// responsável e registros próprios. Daqui sai "Incluir turno" e "Copiar para
// outra operação".
import { CampoBusca, SemResultado, useBusca } from '../Busca';
import { Ir, useFormulario } from '../cadastros/comum';
import { juntar } from '../nomes';
import { plural } from '../textos';
import { API, CamposRota, nomesDosDias } from './comum';
import type { DadosDoLocal, Dias, Responsavel } from './tipos';

type Turno = DadosDoLocal['rotas'][number];
type Grupo = { chave: string; nome: string; areas: number | null; copiadaDe: string | null; turnos: Turno[] };

/** Os turnos juntos pela rota modelo, na ordem em que o servidor manda. */
export function agrupar(dados: DadosDoLocal): Grupo[] {
  const modelos = new Map((dados.roteiros ?? []).map((m) => [m.id, m]));
  const grupos = new Map<string, Grupo>();
  for (const r of dados.rotas) {
    const chave = r.roteiro_id ? `m${r.roteiro_id}` : `r${r.id}`;
    const m = r.roteiro_id ? modelos.get(r.roteiro_id) : undefined;
    if (!grupos.has(chave)) grupos.set(chave, { chave, nome: m?.nome ?? r.nome, areas: m?.areas ?? null, copiadaDe: m?.copiada_de ?? null, turnos: [] });
    grupos.get(chave)!.turnos.push(r);
  }
  return [...grupos.values()].map((g) => ({ ...g, turnos: [...g.turnos].sort((a, b) => Number(b.ativa) - Number(a.ativa) || a.inicio.localeCompare(b.inicio)) }));
}

/** "Ana (seg, ter) · Bia (a partir de 05/01)". */
export function quemFaz(lista: Responsavel[], dias: Dias): string {
  return lista.map((p) => {
    const partes = [p.dias_semana && dias.length ? nomesDosDias(p.dias_semana, dias) : '', p.desde ? `a partir de ${p.desde}` : ''].filter(Boolean);
    return partes.length ? `${p.nome} (${partes.join('; ')})` : p.nome;
  }).join(' · ');
}

const minutos = (h: string) => { const [a, b] = h.split(':').map(Number); return a * 60 + b; };
const hora = (m: number) => { const t = ((m % 1440) + 1440) % 1440; return `${String(Math.floor(t / 60)).padStart(2, '0')}:${String(t % 60).padStart(2, '0')}`; };

/** O turno novo vem sugerido logo depois do último, com a mesma duração.
 * Depois de um turno de dia inteiro não há o que sugerir ("23:59 às 23:58"):
 * os horários ficam em branco, para quem inclui escrever. */
function sugestao(turnos: Turno[]): { inicio: string; fim: string } {
  const ultimo = turnos.filter((t) => t.ativa).at(-1) ?? turnos[0];
  const duracao = (minutos(ultimo.fim) - minutos(ultimo.inicio) + 1440) % 1440 || 480;
  if (duracao >= 23 * 60) return { inicio: '', fim: '' };
  return { inicio: ultimo.fim, fim: hora(minutos(ultimo.fim) + duracao) };
}

function IncluirTurno({ grupo, dias }: { grupo: Grupo; dias: Dias }) {
  const { submeter, ocupado, aviso } = useFormulario();
  const s = sugestao(grupo.turnos);
  const base = grupo.turnos.find((t) => t.ativa) ?? grupo.turnos[0];
  const id = grupo.chave;
  return (
    <details className="mt-2">
      <summary className="fw-semibold">Incluir turno</summary>
      <p className="small text-muted mb-2">As mesmas áreas, QR e checklists: nada é cadastrado de novo. Os horários das áreas vêm do turno escolhido, contados a partir do início (o que é 1 hora depois do começo lá fica 1 hora depois do começo aqui). Depois você ajusta. Responsável e registros são só do turno novo.</p>
      {aviso}
      <form method="post" onSubmit={submeter(`${API}/${base.id}/turnos`)}>
        <div className="row g-2">
          <div className="col-md-3"><label className="form-label small fw-semibold" htmlFor={`tn${id}`}>Turno</label>
            <input className="form-control" id={`tn${id}`} name="turno" required maxLength={50} placeholder="Ex.: Tarde ou 2º Turno" /></div>
          <div className="col-6 col-md-2"><label className="form-label small fw-semibold" htmlFor={`ti${id}`}>Início</label>
            <input className="form-control" id={`ti${id}`} name="hora_inicio" type="time" required defaultValue={s.inicio} /></div>
          <div className="col-6 col-md-2"><label className="form-label small fw-semibold" htmlFor={`tf${id}`}>Fim</label>
            <input className="form-control" id={`tf${id}`} name="hora_fim" type="time" required defaultValue={s.fim} /></div>
          <div className="col-md-5"><label className="form-label small fw-semibold" htmlFor={`tb${id}`}>Copiar os horários das áreas de</label>
            <select className="form-select" id={`tb${id}`} name="turno_base_id" defaultValue={String(base.id)}>
              {grupo.turnos.map((t) => <option value={t.id} key={t.id}>{t.turno} ({t.inicio} às {t.fim})</option>)}
            </select></div>
          <fieldset className="col-md-7"><legend className="form-label small fw-semibold mb-1">Dias da semana</legend>
            <div className="d-flex flex-wrap gap-2">{dias.map(([k, v]) => (
              <label className="border rounded px-2 py-1 small" key={k}><input type="checkbox" name="dias_semana" value={k} defaultChecked={!base.dias_semana || base.dias_semana.includes(k)} /> {v}</label>
            ))}</div></fieldset>
          <div className="col-md-5"><label className="form-label small fw-semibold" htmlFor={`tm${id}`}>Nome (opcional)</label>
            <input className="form-control" id={`tm${id}`} name="nome" maxLength={150} placeholder={`${grupo.nome} - turno`} /></div>
        </div>
        <button className="btn btn-primary btn-sm fw-bold mt-2" type="submit" disabled={ocupado}>Incluir turno</button>
      </form>
    </details>
  );
}

function Copiar({ grupo, destinos }: { grupo: Grupo; destinos: NonNullable<DadosDoLocal['destinos']> }) {
  const { submeter, ocupado, aviso } = useFormulario();
  const id = grupo.chave;
  return (
    <details className="mt-2">
      <summary className="fw-semibold">Copiar para outra operação</summary>
      <p className="small text-muted mb-2">Cria lá uma rota nova, com as mesmas áreas, ordem, turnos e horários. Usa as áreas de lá quando o setor, o ambiente e o ponto têm o mesmo nome; cria as que faltam, com QR novo para imprimir. Não leva responsável, leituras, fotos nem histórico. Mudar a cópia não muda esta.</p>
      {aviso}
      {destinos.length ? (
        <form method="post" className="d-flex flex-wrap gap-2 align-items-end" onSubmit={submeter(`${API}/${grupo.turnos[0].id}/copiar`)}>
          <div className="flex-grow-1"><label className="form-label small fw-semibold" htmlFor={`cd${id}`}>Operação de destino</label>
            <select className="form-select" id={`cd${id}`} name="destino_id" required defaultValue="">
              <option value="">Escolha a operação</option>
              {destinos.map((d) => <option value={d.id} key={d.id}>{juntar(d.cliente, d.nome)}</option>)}
            </select></div>
          <button className="btn btn-outline-primary btn-sm fw-bold" type="submit" disabled={ocupado}>Copiar</button>
        </form>
      ) : <p className="small mb-0">Você não tem outra operação para onde copiar.</p>}
    </details>
  );
}

export function RotasDaOperacao({ dados }: { dados: DadosDoLocal }) {
  const { submeter, ocupado, aviso } = useFormulario();
  const loc = dados.local;
  const grupos = agrupar(dados);
  const busca = useBusca(grupos, (g) => [g.nome, ...g.turnos.flatMap((t) => [t.nome, t.turno, ...(t.responsaveis ?? []).map((p) => p.nome)])]);
  // A busca é refeita quando a lista muda; a comparação é pela chave do grupo.
  const achados = new Set(busca.achados.map((g) => g.chave));
  return (
    <section className="fc-cartao" aria-labelledby="tit-rotas">
      <h2 className="h6 fw-bold" id="tit-rotas"><i className="bi bi-signpost-split"></i> Rotas</h2>
      <p className="small text-muted mb-2">Cada rota é montada uma vez (áreas com QR, ordem e checklists). Cada turno dela tem o seu horário, responsável e registros.</p>
      <CampoBusca id="busca-rota" rotulo="Buscar rota" dica="Nome, turno ou responsável" busca={busca.busca} aoMudar={busca.setBusca}
        achados={busca.achados.length} total={grupos.length} um="rota" varios="rotas" />
      {grupos.length > 0 && busca.achados.length === 0 && <SemResultado busca={busca.busca} dica="nome, turno ou responsável" limpar={() => busca.setBusca('')} />}
      {grupos.length ? grupos.filter((g) => achados.has(g.chave)).map((g) => (
        <article className="border-top py-3" key={g.chave} data-roteiro={g.chave} aria-label={`Rota ${g.nome}`}>
          <h3 className="h6 fw-bold mb-1">{g.nome} <span className="badge text-bg-light">{plural(g.turnos.length, 'turno', 'turnos')}</span></h3>
          <p className="small text-muted mb-2">
            {g.areas !== null && <>Modelo: {plural(g.areas, 'área', 'áreas')}, para todos os turnos.</>}
            {g.copiadaDe && <> Copiada de {g.copiadaDe}.</>}
          </p>
          <ul className="list-unstyled mb-0">
            {g.turnos.map((t) => {
              const quem = t.responsaveis ?? [];
              return (
                <li className="border rounded p-2 mb-2" key={t.id} data-turno={t.id}>
                  <Ir className="d-flex flex-wrap gap-2 align-items-center text-reset text-decoration-none" href={`/novo/rotas/${t.id}`}>
                    <span className="fw-semibold">{t.turno}</span>
                    <span className="small">{t.inicio} às {t.fim}</span>
                    <span className="small text-muted">{t.nome !== g.nome && <>{t.nome} · </>}{plural(t.atividades, 'atividade', 'atividades')}</span>
                    {!t.ativa && <span className="badge text-bg-secondary">desativada</span>}
                    {/* Teste de estresse 4: linha de checklist antigo, diferente do que o ambiente pede. */}
                    {(t.divergentes ?? 0) > 0 && <span className="badge text-bg-warning" data-testid={`rota-divergente-${t.id}`}>{t.divergentes === 1 ? '1 checklist antigo, divergente' : `${t.divergentes} checklists antigos, divergentes`}</span>}
                    <i className="bi bi-chevron-right ms-auto" aria-hidden="true"></i>
                  </Ir>
                  <div className="small d-flex flex-wrap gap-2 align-items-center" data-testid={`responsavel-${t.id}`}>
                    {quem.length
                      ? <span><i className="bi bi-person" aria-hidden="true"></i> Responsável: <b>{quemFaz(quem, dados.dias)}</b></span>
                      : <><span className="badge text-bg-warning">Sem responsável</span><span>Escale alguém em “Quem executa”; até lá, as tarefas aparecem para todo o pessoal da operação.</span></>}
                    {dados.pode_montar && <Ir href={`/novo/rotas/${t.id}`} aria-label={`${quem.length ? 'Trocar responsável' : 'Escalar responsável'}: ${t.turno} de ${g.nome}`}>{quem.length ? 'Trocar responsável' : 'Escalar'}</Ir>}
                  </div>
                </li>
              );
            })}
          </ul>
          {dados.pode_montar && (
            <>
              <IncluirTurno grupo={g} dias={dados.dias} />
              <Copiar grupo={g} destinos={dados.destinos ?? []} />
            </>
          )}
        </article>
      )) : <p className="small text-muted">Nenhuma rota ainda.</p>}
      {dados.pode_montar && (
        <div className="border-top pt-2">
          <Ir className="btn btn-outline-primary fw-bold mt-2" href={`/novo/rotas/locais/${loc.id}/rota-pronta`}><i className="bi bi-magic" aria-hidden="true"></i> Usar uma rota pronta</Ir>{' '}
          <Ir className="btn btn-outline-primary fw-bold mt-2" href={`/novo/rotas/locais/${loc.id}/importar-plano`}><i className="bi bi-file-earmark-spreadsheet" aria-hidden="true"></i> Importar plano (planilha)</Ir>
          <details className="mt-2">
            <summary className="fw-semibold">Criar rota do zero</summary>
            <p className="small text-muted mt-2 mb-0">Para a mesma rota em outro turno, não crie de novo: use “Incluir turno” na rota.</p>
            {aviso}
            <form method="post" className="mt-2" onSubmit={submeter(`${API}/locais/${loc.id}/rotas`)}>
              <CamposRota dias={dados.dias} />
              <button className="btn btn-primary fw-bold mt-2" type="submit" disabled={ocupado}>Criar rota</button>
            </form>
          </details>
        </div>
      )}
    </section>
  );
}
