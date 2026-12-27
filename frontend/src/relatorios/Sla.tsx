// O cumprimento do SLA dos avisos do público pelo QR (teste de estresse):
// por cliente e categoria, no período. O SLA de cada categoria é o do cliente
// (Cadastros › Clientes) ou, sem valor, o padrão da categoria. A planilha é
// servida pelo servidor (só link).
import { useNavigate } from 'react-router';
import { Ir, Migalhas, RecadosDoEnvio, buscaDoFormulario } from '../cadastros/comum';
import type { ContaDoSla, DadosDoSla } from './tipos';

function Cumprimento({ c }: { c: ContaDoSla }) {
  return c.faixa ? <span className={`badge fc-nota fc-nota-${c.faixa}`}>{c.pct}</span> : <span className="text-muted">—</span>;
}

function Numeros({ c }: { c: ContaDoSla }) {
  return (
    <>
      <td className="text-end">{c.recebidos}</td><td className="text-end">{c.no_prazo}</td><td className="text-end">{c.fora_do_prazo}</td>
      <td className="text-end">{c.estourados ? <span className="badge fc-dem fc-dem-atrasada">{c.estourados}</span> : 0}</td>
      <td className="text-end text-muted">{c.em_aberto_no_prazo}</td>
      {/* Fora do cumprimento, mas dentro dos recebidos: sem estas duas a
          linha não fechava (teste de estresse 3). */}
      <td className="text-end text-muted">{c.sem_prazo}</td><td className="text-end text-muted">{c.legado ?? 0}</td>
      <td className="text-end"><Cumprimento c={c} /></td><td className="text-end">{c.tempo_medio}</td>
    </>
  );
}

export function CumprimentoDoSla({ dados }: { dados: DadosDoSla }) {
  const navegar = useNavigate();
  const t = dados.total;
  return (
    <div data-tela-pronta="relatorios-sla">
      <RecadosDoEnvio />
      <Migalhas itens={[['Relatórios', dados.links.relatorios], ['SLA dos avisos pelo QR', null]]} />
      <h1 className="fc-titulo">SLA dos avisos pelo QR</h1>
      <p className="fc-sub">O prazo de atendimento dos avisos que o público manda pelo QR, por cliente e por categoria: quantos chegaram no período, quantos foram resolvidos dentro e fora do prazo e quantos estouraram e continuam em aberto. O cumprimento é o que foi resolvido no prazo sobre o que já tem resultado (resolvido, ou estourado em aberto).</p>
      <form className="d-flex flex-wrap gap-2 mb-3" method="get"
        onSubmit={(ev) => { ev.preventDefault(); navegar('/relatorios/sla?' + buscaDoFormulario(ev.currentTarget)); }}>
        <label className="visually-hidden" htmlFor="sde">De</label><input className="form-control w-auto" type="date" id="sde" name="de" defaultValue={dados.de} />
        <label className="visually-hidden" htmlFor="sate">Até</label><input className="form-control w-auto" type="date" id="sate" name="ate" defaultValue={dados.ate} />
        <button className="btn btn-outline-primary" type="submit">Ver</button>
        <a className="btn btn-outline-secondary ms-auto" href={dados.links.xlsx}><i className="bi bi-file-earmark-excel" aria-hidden="true"></i> Baixar em Excel</a>
      </form>
      <div className="d-flex flex-wrap gap-2 mb-3" data-testid="sla-resumo">
        <div className="fc-cartao py-2 px-3"><div className="small text-muted">Avisos recebidos</div><div className="fs-4 fw-bold">{t.recebidos}</div></div>
        <div className="fc-cartao py-2 px-3"><div className="small text-muted">Cumprimento do SLA</div><div className="fs-4 fw-bold">{t.pct}</div><div className="small text-muted">{t.no_prazo} de {t.medidos} no prazo</div></div>
        <div className="fc-cartao py-2 px-3"><div className="small text-muted">Estourados em aberto</div><div className="fs-4 fw-bold">{t.estourados}</div></div>
        <div className="fc-cartao py-2 px-3"><div className="small text-muted">Tempo médio de solução</div><div className="fs-4 fw-bold">{t.tempo_medio}</div></div>
        <div className="fc-cartao py-2 px-3"><div className="small text-muted">Fora do cumprimento</div><div className="fs-4 fw-bold">{t.fora_do_cumprimento ?? (t.recebidos - t.medidos)}</div><div className="small text-muted">{t.em_aberto_no_prazo} em aberto no prazo · {t.sem_prazo} sem prazo · {t.legado ?? 0} legado</div></div>
      </div>
      {t.fechamento && <p className="small" data-testid="sla-fechamento"><strong>A conta fecha:</strong> {t.fechamento}.</p>}
      {!!t.sem_prazo_em_aberto && (
        <p className="small" data-testid="sla-sem-prazo"><span className="badge text-bg-warning">Sem prazo em aberto</span>{' '}
          {t.sem_prazo_em_aberto} aviso(s) do período continuam em aberto sem prazo: ninguém é cobrado por eles.{' '}
          {dados.links.sanear && <Ir href={dados.links.sanear}>Dar prazo e responsável em Demandas</Ir>}</p>)}
      {!dados.clientes.length && <div className="fc-cartao fc-vazio">Nenhum local na sua carteira.</div>}
      {dados.clientes.map((cli, n) => (
        <section className="fc-cartao p-0 mb-3" aria-labelledby={`sla-c${n + 1}`} key={cli.cliente_id ?? 'sem'}>
          <h2 className="h6 fw-bold px-3 pt-3" id={`sla-c${n + 1}`}>{cli.cliente} <span className="small text-muted fw-normal">· cumprimento {cli.total.pct}</span></h2>
          {cli.categorias.length ? (
            <div className="fc-mes-rolar"><table className="table table-sm mb-0 align-middle">
              <thead><tr><th scope="col">Categoria</th><th scope="col">SLA</th><th scope="col" className="text-end">Recebidos</th><th scope="col" className="text-end">No prazo</th><th scope="col" className="text-end">Fora do prazo</th><th scope="col" className="text-end">Estourados em aberto</th><th scope="col" className="text-end">Em aberto no prazo</th><th scope="col" className="text-end">Sem prazo</th><th scope="col" className="text-end">Legado</th><th scope="col" className="text-end">Cumprimento</th><th scope="col" className="text-end">Tempo médio</th></tr></thead>
              <tbody>
                {cli.categorias.map((cat) => (
                  <tr key={cat.tipo}><th scope="row" className="small">{cat.rotulo}</th><td className="small">{cat.sla}<br /><span className="text-muted">{cat.origem}</span></td><Numeros c={cat} /></tr>
                ))}
                <tr className="fw-semibold"><th scope="row" className="small">Total do cliente</th><td></td><Numeros c={cli.total} /></tr>
              </tbody>
            </table></div>
          ) : <p className="small text-muted px-3 mb-2">Nenhum aviso pelo QR no período.</p>}
          <details className="px-3 pb-3 pt-2"><summary className="small fw-semibold">Ver o SLA de cada categoria deste cliente</summary>
            <ul className="small mb-0 mt-1">{cli.sla.map((x) => <li key={x.tipo}>{x.rotulo}: <b>{x.prazo}</b> <span className="text-muted">({x.origem})</span></li>)}</ul>
          </details>
        </section>
      ))}
      <p className="small text-muted">Entram os avisos recebidos de {dados.de_br} a {dados.ate_br}. O prazo de cada aviso é gravado quando ele chega: mudar o SLA depois não mexe no que já está aberto. Os recebidos são sempre a soma das seis colunas seguintes. Ficam fora do cumprimento o aviso ainda dentro do prazo, o aviso sem prazo e o legado — o aviso antigo, sem prazo e sem responsável, encerrado sem atendimento no saneamento das Demandas: ele não conta como resolvido nem como estourado.{' '}
        {dados.links.clientes && <Ir href={dados.links.clientes}>Definir o SLA de cada cliente em Cadastros › Clientes</Ir>}</p>
    </div>
  );
}
