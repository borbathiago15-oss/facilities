// Rotas ao vivo (pedido do dono do produto, 27/12/2026): o andamento das
// rotas de HOJE, agora, para o gestor do contrato — por cliente, local e
// turno, cada rota com o auxiliar, as paradas feitas, as pendentes, as
// atrasadas, as não feitas, o desvio em aberto, o percentual do turno e o
// que já terminou. O detalhe, parada por parada, continua na tela do dia do
// local; esta tela só junta e se atualiza sozinha.
import { useNavigate } from 'react-router';
import { Ir, Migalhas } from '../cadastros/comum';
import type { ContaAoVivo, DadosAoVivo, LocalAoVivo, RotaAoVivo, TurnoAoVivo } from './tipos';
import { AtrasadoAgora } from '../atrasos';

const BASE = '/rotas/ao-vivo';

/** De quanto em quanto tempo a tela se atualiza sozinha. */
export const INTERVALO_AO_VIVO = 60_000;

/** O endereço da tela com os filtros (dentro do roteador, sem o ``/novo``). */
export function enderecoAoVivo(f: { cliente?: number | null; local?: number | null; turno?: string }): string {
  const q = new URLSearchParams();
  if (f.cliente !== null && f.cliente !== undefined) q.set('cliente', String(f.cliente));
  if (f.local) q.set('local', String(f.local));
  if (f.turno) q.set('turno', f.turno);
  const s = q.toString();
  return s ? `${BASE}?${s}` : BASE;
}

const pct = (v: number | null) => (v === null ? '—' : `${v}%`);
const paradas = (n: number) => (n === 1 ? '1 parada' : `${n} paradas`);

// O vermelho fica para o que pede ação (parada atrasada sem ninguém); o que
// está andando é informação (azul), e o que terminou bem, verde.
const COR_DA_ROTA: Record<RotaAoVivo['estado'], string> = {
  em_rota: 'text-bg-info', nao_comecou: 'text-bg-warning', aguardando: 'text-bg-light',
  concluida: 'text-bg-success', encerrada: 'text-bg-warning',
};
const corDaRota = (r: RotaAoVivo) => (r.estado === 'nao_comecou' && r.atrasadas > 0 ? 'text-bg-danger' : COR_DA_ROTA[r.estado]);
const COR_DO_TURNO: Record<TurnoAoVivo['estado'], string> = {
  em_andamento: 'text-bg-info', nao_comecou: 'text-bg-light', encerrado: 'text-bg-secondary',
};
/** "Rota Manhã"; a rota que já se chama "Rota do administrativo" não repete a palavra. */
const nomeDaRota = (nome: string) => (/^rota(\s|$)/i.test(nome) ? nome : `Rota ${nome}`);

/** A hora de uma parada dentro da frase. Na madrugada, na virada do dia e no
 * turno que atravessa a meia-noite ela vem com a data completa (teste de
 * estresse 4): "em 28/12/2026 às 00:30". De dia, "às 09:10". */
export function quando(x: { hora: string; data?: string | null }): string {
  return x.data ? `em ${x.data} às ${x.hora}` : `às ${x.hora}`;
}
/** A mesma hora, curta, para listas: "28/12/2026 00:30" ou "09:10". */
export function quandoCurto(x: { hora: string; data?: string | null }): string {
  return x.data ? `${x.data} ${x.hora}` : x.hora;
}

/** O que separa um número do seguinte para quem LÊ o texto da tela (leitor de
 * tela, copiar e colar): na tela os números ficam lado a lado, cada um na sua
 * caixa; no texto saíam colados ("4 de 10 feitas2 pendentes"). */
const Sep = () => <span className="visually-hidden">; </span>;

/** Os números de uma rota, de um turno ou de um local, sempre na mesma ordem. */
function Conta({ c, id }: { c: ContaAoVivo; id: string }) {
  return (
    <ul className="rv-conta" data-testid={`conta-${id}`}>
      <li><b>{c.feitas}</b> de {c.total} feita{c.feitas === 1 ? '' : 's'}<Sep /></li>
      <li><b>{c.pendentes}</b> pendente{c.pendentes === 1 ? '' : 's'}<Sep /></li>
      <li className={c.atrasadas ? 'rv-alerta' : ''}><b>{c.atrasadas}</b> atrasada{c.atrasadas === 1 ? '' : 's'}<Sep /></li>
      <li className={c.nao_feitas ? 'rv-aviso' : ''}><b>{c.nao_feitas}</b> não feita{c.nao_feitas === 1 ? '' : 's'}<Sep /></li>
      <li className={c.desvios ? 'rv-alerta' : ''}><b>{c.desvios}</b> desvio{c.desvios === 1 ? '' : 's'} em aberto</li>
    </ul>
  );
}

function Barra({ feito, tempo, rotulo }: { feito: number | null; tempo?: number | null; rotulo: string }) {
  return (
    <div className="rv-barra" role="img" aria-label={rotulo}>
      <span className="rv-barra-feito" style={{ width: `${feito ?? 0}%` }}></span>
      {tempo !== null && tempo !== undefined && <span className="rv-barra-tempo" style={{ left: `${tempo}%` }}></span>}
    </div>
  );
}

function Rota({ r }: { r: RotaAoVivo }) {
  // Teste de estresse 4: cada fato da rota na sua linha, com respiro — o
  // que já fez, o que vem agora, o que atrasou e o que saiu do combinado
  // saíam num bloco só, uma frase colada na outra.
  const terminou = r.terminou ? ` ${quando({ hora: r.terminou, data: r.terminou_data })}` : '';
  return (
    <li className="rv-rota" data-testid={`rota-${r.id}`}>
      <div className="rv-rota-topo">
        <span className="rv-rota-quem">
          <i className="bi bi-person-walking" aria-hidden="true"></i>{' '}
          {r.auxiliar ? <b>{r.auxiliar}</b> : <b className="text-danger">Ninguém escalado</b>}
          {r.tambem.length > 0 && <span className="text-muted"> (também fez parada: {r.tambem.join(', ')})</span>}
        </span>{' '}
        <span className={`badge ${corDaRota(r)}`} data-testid={`estado-rota-${r.id}`}>{r.estado_rotulo}</span>{' '}
        <span className="rv-rota-pct">{pct(r.pct)} das paradas</span>
      </div>
      <div className="small text-muted rv-rota-nome">
        {nomeDaRota(r.nome)} · {r.periodo || r.horario}
      </div>
      <Conta c={r} id={`rota-${r.id}`} />
      <div className="rv-fatos" data-testid={`onde-rota-${r.id}`}>
        {r.estado === 'concluida' && <p>Terminou{terminou}: as {paradas(r.total)} foram feitas.</p>}
        {r.estado === 'encerrada' && <p>Encerrada{terminou}: {r.feitas} de {paradas(r.total)} feita{r.feitas === 1 ? '' : 's'}, {r.nao_feitas} não feita{r.nao_feitas === 1 ? '' : 's'}.</p>}
        {r.estado === 'em_rota' && r.ultima && <p><span className="rv-rotulo">Última parada feita:</span> {r.ultima.onde}, {quando(r.ultima)}. </p>}
        {r.estado === 'em_rota' && !r.ultima && <p>Passou no ponto, mas ainda não fez nenhuma parada. </p>}
        {r.estado === 'nao_comecou' && <p>Nenhuma parada feita até agora. </p>}
        {r.proxima && (r.proxima.atrasada
          ? <p className="rv-alerta"><span className="rv-rotulo">Está devendo:</span> {r.proxima.onde}, que era {quando(r.proxima)}.</p>
          : <p><span className="rv-rotulo">Próxima parada:</span> {r.proxima.onde}, {quando(r.proxima)}.</p>)}
      </div>
      {r.atrasadas_lista.length > 0 && (
        <div className="rv-atrasadas rv-alerta" data-testid={`atrasadas-rota-${r.id}`}>
          <span className="rv-rotulo"><i className="bi bi-alarm" aria-hidden="true"></i> Atrasadas:</span>{' '}
          <ul>
            {r.atrasadas_lista.map((a, n) => {
              const ultima = n === r.atrasadas_lista.length - 1;
              return <li key={n}>{a.onde} ({quandoCurto(a)}){ultima ? (r.atrasadas_mais > 0 ? ' ' : '.') : '; '}</li>;
            })}
            {r.atrasadas_mais > 0 && <li>e mais {r.atrasadas_mais}.</li>}
          </ul>
        </div>)}
      {r.desvios_lista.length > 0 && (
        <ul className="rv-desvios" data-testid={`desvios-rota-${r.id}`}>
          {r.desvios_lista.map((d, n) => (
            <li key={n}>
              <i className="bi bi-exclamation-triangle" aria-hidden="true"></i> <b>{d.onde}</b>, {quando(d)}: {d.texto}{' '}
              {d.chamado
                ? <>— chamado <Ir href={d.chamado.url}>{d.chamado.numero}</Ir> ({d.chamado.situacao.toLowerCase()}).</>
                : <>— sem chamado aberto.</>}{' '}
            </li>))}
        </ul>)}
    </li>
  );
}

function Turno({ t, local }: { t: TurnoAoVivo; local: LocalAoVivo }) {
  const id = `${local.id}-${t.nome}`;
  return (
    <section className="rv-turno" aria-label={`${local.nome}: ${t.nome}`} data-testid={`turno-${id}`}>
      <h4 className="rv-turno-nome">
        {/* O turno que atravessa a meia-noite diz as duas datas (estresse 4). */}
        {t.nome} <small>{t.periodo || t.horario}{t.de_ontem && ' (começou ontem)'}</small>{' '}
        <span className={`badge ${COR_DO_TURNO[t.estado]}`}>{t.estado_rotulo}</span>
      </h4>
      <p className="small mb-1" data-testid={`pct-${id}`}>
        <b>{pct(t.pct)}</b> das paradas do turno feitas ({t.feitas} de {t.total})
        {t.estado === 'em_andamento' && t.tempo_pct !== null && <> · {t.tempo_pct}% do horário do turno já passou</>}
        {' '}· {t.rotas_concluidas} de {t.rotas.length} rota{t.rotas.length === 1 ? '' : 's'} terminada{t.rotas.length === 1 ? '' : 's'}
      </p>
      <Barra feito={t.pct} tempo={t.estado === 'em_andamento' ? t.tempo_pct : null}
        rotulo={`${pct(t.pct)} das paradas do turno feitas`} />
      <ul className="rv-rotas">
        {t.rotas.map((r) => <Rota r={r} key={r.id} />)}
      </ul>
    </section>
  );
}

export function AoVivo({ dados, atualizando, aoAtualizar, falhou }: {
  dados: DadosAoVivo; atualizando?: boolean; aoAtualizar?: () => void; falhou?: boolean;
}) {
  const navegar = useNavigate();
  const r = dados.resumo;
  const filtro = { cliente: dados.cliente, local: dados.local, turno: dados.turno };
  const semNada = dados.grupos.every((g) => g.locais.length === 0);
  return (
    <div data-tela-pronta="rotas-ao-vivo">
      <Migalhas itens={[['Rotas', '/novo/rotas/'], ['Rotas ao vivo', null]]} />
      <h1 className="fc-titulo">Rotas ao vivo</h1>
      <p className="fc-sub">As rotas de hoje ({dados.data_br}), agora: quem está em rota, o que já foi feito, o que falta, o que atrasou e o que saiu do combinado — por cliente, operação e turno. O turno que começou ontem e virou a noite fica aqui até o fim do dia: a madrugada dele conta em hoje. A parada da madrugada e a do turno que vira a noite aparecem com a data completa (dia/mês/ano) junto da hora.</p>
      <div className="d-flex flex-wrap gap-2 align-items-center mb-3">
        <button className="btn btn-outline-primary btn-sm" type="button" onClick={aoAtualizar} disabled={atualizando || !aoAtualizar}>
          <i className="bi bi-arrow-clockwise" aria-hidden="true"></i> {atualizando ? 'Atualizando…' : 'Atualizar agora'}
        </button>
        <span className="small text-muted" role="status" data-testid="atualizado">
          Atualizado às {dados.agora} · atualiza sozinha a cada {dados.atualiza_a_cada_s >= 60 ? `${Math.round(dados.atualiza_a_cada_s / 60)} min` : `${dados.atualiza_a_cada_s} s`}
        </span>
      </div>

      {falhou && (
        <div className="alert alert-warning" role="alert">
          Não deu para atualizar agora (sem conexão?). O que está na tela é de {dados.agora}; a tela tenta de novo sozinha.
        </div>)}

      <form className="fc-cartao mb-3 row g-2 align-items-end" aria-label="Filtros" onSubmit={(ev) => ev.preventDefault()}>
        <div className="col-sm-4">
          <label className="form-label small fw-semibold" htmlFor="rv-cliente">Cliente</label>
          <select className="form-select" id="rv-cliente" value={dados.cliente === null ? '' : String(dados.cliente)}
            // Trocar o cliente tira o local: o local é de um cliente só.
            onChange={(ev) => navegar(enderecoAoVivo({ cliente: ev.target.value === '' ? null : Number(ev.target.value), turno: dados.turno }))}>
            <option value="">Todos os clientes</option>
            {dados.clientes.map((c) => <option value={c.id} key={c.id}>{c.nome}</option>)}
          </select>
        </div>
        <div className="col-sm-4">
          <label className="form-label small fw-semibold" htmlFor="rv-local">Operação</label>
          <select className="form-select" id="rv-local" value={dados.local === null ? '' : String(dados.local)}
            onChange={(ev) => navegar(enderecoAoVivo({ ...filtro, local: ev.target.value === '' ? null : Number(ev.target.value) }))}>
            <option value="">{dados.cliente === null ? 'Todas as operações' : 'Todas as operações deste cliente'}</option>
            {dados.locais.map((l) => <option value={l.id} key={l.id}>{l.nome}</option>)}
          </select>
        </div>
        <div className="col-sm-4">
          <label className="form-label small fw-semibold" htmlFor="rv-turno">Turno</label>
          <select className="form-select" id="rv-turno" value={dados.turno}
            onChange={(ev) => navegar(enderecoAoVivo({ ...filtro, turno: ev.target.value }))}>
            <option value="">Todos os turnos de hoje</option>
            {dados.turnos.map((t) => <option value={t} key={t}>{t}</option>)}
          </select>
        </div>
      </form>

      <div className="ch-numeros rv-numeros" data-testid="resumo">
        <div className="ch-num" data-testid="n-em-rota"><b>{r.em_rota}</b>{' '}<span>{r.em_rota === 1 ? 'auxiliar em rota agora' : 'auxiliares em rota agora'}</span></div>
        <div className="ch-num" data-testid="n-feitas"><b>{r.feitas} de {r.total}</b>{' '}<span>paradas feitas ({pct(r.pct)})</span></div>
        <div className="ch-num" data-testid="n-pendentes"><b>{r.pendentes}</b>{' '}<span>{r.pendentes === 1 ? 'pendente, ainda no horário' : 'pendentes, ainda no horário'}</span></div>
        <div className={`ch-num${r.atrasadas ? ' alerta' : ''}`} data-testid="n-atrasadas"><b>{r.atrasadas}</b>{' '}<span>{r.atrasadas === 1 ? 'atrasada' : 'atrasadas'}</span></div>
        <div className="ch-num" data-testid="n-nao-feitas"><b>{r.nao_feitas}</b>{' '}<span>{r.nao_feitas === 1 ? 'não feita' : 'não feitas'}</span></div>
        <div className={`ch-num${r.desvios ? ' alerta' : ''}`} data-testid="n-desvios"><b>{r.desvios}</b>{' '}<span>{r.desvios === 1 ? 'desvio em aberto' : 'desvios em aberto'}</span></div>
        <div className="ch-num" data-testid="n-terminadas"><b>{r.rotas_concluidas} de {r.rotas}</b>{' '}<span>rotas terminadas</span></div>
      </div>
      <p className="small text-muted">
        <b>Parada</b> é um ponto da rota num horário. <b>Atrasada</b> é a que passou do horário (mais a tolerância) e ninguém fez. <b>Não feita</b> é a dada como não realizada, com motivo, ou a que o turno acabou sem fazer. <b>Desvio em aberto</b> é a parada não realizada ou o item do checklist com problema, enquanto o chamado dele não é resolvido.
      </p>

      {semNada && (
        <div className="fc-cartao fc-vazio" data-testid="sem-rota-hoje">
          {dados.turno ? `Nenhuma rota do turno "${dados.turno}" hoje nestas operações.` : 'Nenhuma rota com parada hoje nestas operações.'}
        </div>)}

      {dados.grupos.map((g) => (
        <section className="rv-cliente" aria-labelledby={`rv-cli-${g.cliente.id}`} key={g.cliente.id} data-testid={`cliente-${g.cliente.id}`}>
          <h2 className="rv-cliente-nome" id={`rv-cli-${g.cliente.id}`}><small>Cliente</small> {g.cliente.nome}</h2>
          {g.locais.map((l) => (
            <section className="fc-cartao mb-3" aria-labelledby={`rv-loc-${l.id}`} key={l.id} data-testid={`local-${l.id}`}>
              <div className="d-flex flex-wrap gap-2 align-items-baseline justify-content-between rv-local-topo">
                <h3 className="h5 fw-bold mb-1" id={`rv-loc-${l.id}`}>{l.nome}</h3>{' '}
                <Ir className="small" href={l.url_dia}><i className="bi bi-calendar-check" aria-hidden="true"></i> Ver o dia desta operação, parada por parada</Ir>
              </div>
              {/* O que está atrasado agora no local, pela conta única: as
                  paradas daqui e as demandas com o prazo vencido (teste de
                  estresse 3 — o Painel e a Equipe de hoje dizem o mesmo). */}
              <AtrasadoAgora atraso={l.atraso} id={`local-${l.id}`} />
              {l.turnos.length > 1 && <Conta c={l} id={`local-${l.id}`} />}
              {l.turnos.map((t) => <Turno t={t} local={l} key={`${t.nome}-${t.de_ontem}`} />)}
            </section>))}
          {g.sem_rota.length > 0 && (
            <p className="small text-muted" data-testid={`sem-rota-${g.cliente.id}`}>
              Sem rota {dados.turno ? `do turno "${dados.turno}" ` : ''}hoje: {g.sem_rota.map((x) => x.nome).join(', ')}.
            </p>)}
          {g.sem_rota.map((x) => <AtrasadoAgora atraso={x.atraso} id={`local-${x.id}`} nome={x.nome} key={x.id} />)}
        </section>))}
    </div>
  );
}
