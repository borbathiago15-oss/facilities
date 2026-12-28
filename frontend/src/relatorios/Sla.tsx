// O cumprimento do SLA dos avisos pelo QR (teste de estresse):
// por cliente e categoria, no período. O SLA de cada categoria é o do cliente
// (Cadastros › Clientes) ou, sem valor, o padrão da categoria. A planilha é
// servida pelo servidor (só link).
import { useNavigate } from 'react-router';
import { CampoBusca, SemResultado, useBusca } from '../Busca';
import { Ir, Migalhas, RecadosDoEnvio, buscaDoFormulario } from '../cadastros/comum';
import { SEM_DADOS, ouSemDados, plural } from '../textos';
import type { ContaDoSla, DadosDoSla } from './tipos';

/** O cumprimento: a porcentagem com a faixa — ou "Sem dados" quando nenhum
 *  aviso com prazo teve resultado (não é 0%, nem traço). */
function Cumprimento({ c }: { c: ContaDoSla }) {
  return c.faixa ? <span className={`badge fc-nota fc-nota-${c.faixa}`}>{c.pct}</span> : <span className="text-muted">{SEM_DADOS}</span>;
}

/** "3 de 4 no prazo" — ou a frase de que não há o que medir (nunca "0 de 0"). */
export function medidos(c: ContaDoSla): string {
  if (c.medidos_texto) return c.medidos_texto;
  return c.medidos ? `${c.no_prazo} de ${c.medidos} no prazo` : 'nada a medir: nenhum aviso com prazo teve resultado no período';
}

function Numeros({ c }: { c: ContaDoSla }) {
  return (
    <>
      <td className="text-end" data-rot="Recebidos">{c.recebidos}</td><td className="text-end" data-rot="No prazo">{c.no_prazo}</td><td className="text-end" data-rot="Fora do prazo">{c.fora_do_prazo}</td>
      <td className="text-end" data-rot="Estourados em aberto">{c.estourados ? <span className="badge fc-dem fc-dem-atrasada">{c.estourados}</span> : 0}</td>
      <td className="text-end text-muted" data-rot="Em aberto no prazo">{c.em_aberto_no_prazo}</td>
      <td className="text-end text-muted" data-rot="Não serão realizados">{c.nao_realizados ?? 0}</td>
      {/* Fora do cumprimento, mas dentro dos recebidos: sem estas duas a
          linha não fechava (teste de estresse 3). */}
      <td className="text-end text-muted" data-rot="Sem prazo">{c.sem_prazo}</td><td className="text-end text-muted" data-rot="Legado">{c.legado ?? 0}</td>
      <td className="text-end" data-rot="Cumprimento"><Cumprimento c={c} /></td><td className="text-end" data-rot="Tempo médio">{ouSemDados(c.tempo_medio)}</td>
    </>
  );
}

export function CumprimentoDoSla({ dados }: { dados: DadosDoSla }) {
  const navegar = useNavigate();
  const t = dados.total;
  const fora = dados.de_teste_fora ?? 0;
  // Muitos clientes: a busca acha pelo nome do cliente ou da categoria.
  const { busca, setBusca, achados, buscando } = useBusca(dados.clientes, (c) => [c.cliente, ...c.categorias.map((x) => x.rotulo)]);
  return (
    <div data-tela-pronta="relatorios-sla">
      <RecadosDoEnvio />
      <Migalhas itens={[['Relatórios', dados.links.relatorios], ['SLA dos avisos pelo QR', null]]} />
      <h1 className="fc-titulo">SLA dos avisos pelo QR</h1>
      <p className="fc-sub">O prazo de atendimento dos avisos que o público manda pelo QR, por cliente e por categoria: quantos chegaram no período, quantos foram resolvidos dentro e fora do prazo e quantos estouraram e continuam em aberto. O cumprimento é o que foi resolvido no prazo sobre o que já tem resultado (resolvido, ou estourado em aberto).</p>
      <form className="d-flex flex-wrap gap-2 mb-3 align-items-center" method="get"
        onSubmit={(ev) => { ev.preventDefault(); navegar('/relatorios/sla?' + buscaDoFormulario(ev.currentTarget)); }}>
        <label className="small fw-semibold" htmlFor="sde">De</label><input className="form-control w-auto" type="date" id="sde" name="de" defaultValue={dados.de} />
        <label className="small fw-semibold" htmlFor="sate">Até</label><input className="form-control w-auto" type="date" id="sate" name="ate" defaultValue={dados.ate} />
        <button className="btn btn-outline-primary" type="submit">Ver</button>
        <a className="btn btn-outline-secondary ms-auto" href={dados.links.xlsx}><i className="bi bi-file-earmark-excel" aria-hidden="true"></i> Baixar em Excel</a>
      </form>
      <div className="d-flex flex-wrap gap-2 mb-3" data-testid="sla-resumo">
        <div className="fc-cartao py-2 px-3"><div className="small text-muted">Avisos recebidos</div><div className="fs-4 fw-bold">{t.recebidos}</div></div>
        <div className="fc-cartao py-2 px-3"><div className="small text-muted">Cumprimento do SLA</div><div className="fs-4 fw-bold">{ouSemDados(t.pct)}</div><div className="small text-muted" data-testid="sla-medidos">{medidos(t)}</div></div>
        <div className="fc-cartao py-2 px-3"><div className="small text-muted">Estourados em aberto</div><div className="fs-4 fw-bold">{t.estourados}</div></div>
        <div className="fc-cartao py-2 px-3"><div className="small text-muted">Tempo médio de solução</div><div className="fs-4 fw-bold">{ouSemDados(t.tempo_medio)}</div></div>
        <div className="fc-cartao py-2 px-3"><div className="small text-muted">Fora do cumprimento</div><div className="fs-4 fw-bold">{t.fora_do_cumprimento ?? (t.recebidos - t.medidos)}</div><div className="small text-muted">{t.em_aberto_no_prazo} em aberto no prazo, {t.sem_prazo} sem prazo, {plural(t.legado ?? 0, 'legado', 'legados')}{t.nao_realizados_fora ? `, ${plural(t.nao_realizados_fora, 'não será realizado', 'não serão realizados')}` : ''}</div></div>
      </div>
      {t.fechamento && <p className="small" data-testid="sla-fechamento"><strong>A conta fecha:</strong> {t.fechamento}.</p>}
      {!!t.sem_prazo_em_aberto && (
        <p className="small" data-testid="sla-sem-prazo"><span className="badge text-bg-warning">Sem prazo em aberto</span>{' '}
          {plural(t.sem_prazo_em_aberto, 'aviso do período continua', 'avisos do período continuam')} em aberto sem prazo: ninguém é cobrado por {t.sem_prazo_em_aberto === 1 ? 'ele' : 'eles'}.{' '}
          {dados.links.sanear && <Ir href={dados.links.sanear}>Dar prazo e responsável em Demandas</Ir>}</p>)}
      {fora > 0 && <p className="small text-muted" data-testid="de-teste-fora"><i className="bi bi-info-circle" aria-hidden="true"></i> {plural(fora, 'operação de teste ficou', 'operações de teste ficaram')} fora desta conta: teste e estresse não entram no cumprimento.</p>}
      {!dados.clientes.length && (
        <div className="fc-cartao fc-vazio" data-testid="sla-vazio">
          Nenhuma operação na sua carteira{fora > 0 ? ' além das de teste' : ''}, por isso não há aviso para medir. Peça a um administrador para ligar você às operações em Pessoas e acessos.
        </div>
      )}
      <CampoBusca id="busca-sla" rotulo="Buscar cliente" dica="Nome do cliente ou da categoria" busca={busca} aoMudar={setBusca}
        achados={achados.length} total={dados.clientes.length} um="cliente" varios="clientes" />
      {buscando && !achados.length && <div className="fc-cartao mb-3"><SemResultado busca={busca} dica="o nome do cliente ou da categoria" limpar={() => setBusca('')} /></div>}
      {achados.map((cli, n) => (
        <section className="fc-cartao p-0 mb-3" aria-labelledby={`sla-c${n + 1}`} key={cli.cliente_id ?? 'sem'}>
          <h2 className="h6 fw-bold px-3 pt-3 d-flex flex-wrap gap-2 align-items-baseline" id={`sla-c${n + 1}`}>
            <span>{cli.cliente}</span> <span className="small text-muted fw-normal">Cumprimento: {ouSemDados(cli.total.pct)}</span>
          </h2>
          {cli.categorias.length ? (
            // No celular cada categoria vira um cartão, com o rótulo de cada número.
            <div className="table-responsive"><table className="table table-sm mb-0 align-middle tab-cartao">
              <thead><tr><th scope="col">Categoria</th><th scope="col">SLA</th><th scope="col" className="text-end">Recebidos</th><th scope="col" className="text-end">No prazo</th><th scope="col" className="text-end">Fora do prazo</th><th scope="col" className="text-end">Estourados em aberto</th><th scope="col" className="text-end">Em aberto no prazo</th><th scope="col" className="text-end">Não serão realizados</th><th scope="col" className="text-end">Sem prazo</th><th scope="col" className="text-end">Legado</th><th scope="col" className="text-end">Cumprimento</th><th scope="col" className="text-end">Tempo médio</th></tr></thead>
              <tbody>
                {cli.categorias.map((cat) => (
                  <tr key={cat.tipo}>
                    <td className="small fw-semibold" data-rot="Categoria">{cat.rotulo}</td>
                    {/* "Sem prazo" uma vez só, com de onde vem a decisão. */}
                    <td className="small" data-rot="SLA"><span>{cat.sla}<br /><span className="text-muted">{cat.origem}</span></span></td>
                    <Numeros c={cat} />
                  </tr>
                ))}
                <tr className="fw-semibold"><td className="small" data-rot="Categoria">Total do cliente</td><td data-rot="SLA"><span className="text-muted small fw-normal">todas as categorias</span></td><Numeros c={cli.total} /></tr>
              </tbody>
            </table></div>
          ) : <p className="small text-muted px-3 mb-2">Nenhum aviso pelo QR no período: nada a medir para este cliente.</p>}
          <details className="px-3 pb-3 pt-2"><summary className="small fw-semibold">Ver o SLA de cada categoria deste cliente</summary>
            <ul className="small mb-0 mt-1">{cli.sla.map((x) => (
              <li key={x.tipo}>{x.rotulo}: {x.sem_prazo
                // Sem prazo: o motivo e o que fazer (a tela escrevia "sem
                // prazo (sem prazo (decisão do cliente))").
                ? <span data-testid="sla-sem-prazo-da-categoria"><b>Sem prazo</b> — {x.motivo}. {x.acao}</span>
                : <><b>{x.prazo}</b> <span className="text-muted">({x.origem})</span></>}</li>
            ))}</ul>
          </details>
        </section>
      ))}
      <p className="small text-muted">Entram os avisos recebidos de {dados.de_br} a {dados.ate_br}. O prazo de cada aviso é gravado quando ele chega: mudar o SLA depois não mexe no que já está aberto. Os recebidos são sempre a soma das seis colunas seguintes. Ficam fora do cumprimento o aviso ainda dentro do prazo, o aviso sem prazo e o legado — o aviso antigo, sem prazo e sem responsável, encerrado sem atendimento no saneamento das Demandas: ele não conta como resolvido nem como estourado.{' '}
        {dados.links.clientes && <Ir href={dados.links.clientes}>Definir o SLA de cada cliente em Cadastros › Clientes</Ir>}</p>
    </div>
  );
}
