// O painel por perfil (Fase 4c; a tela antiga era templates/paineis/painel.html):
// a nota de cada operação da carteira, os indicadores, os elogios do público
// e o que está atrasado agora (que leva ao painel de demandas novo).
//
// Visão executiva (teste de persona, 27/12/2026): a TENDÊNCIA — a evolução no
// período e a variação contra o período anterior, com a seta e o valor. O que
// não tem dado diz "Sem dados" (nunca 0, nunca uma barra no zero), e a
// variação só aparece quando os dois períodos têm número.
import { useNavigate } from 'react-router';
import { CampoBusca, SemResultado, acha, useBusca } from '../Busca';
import { PrevisaoDoItem, Responsavel } from '../Responsavel';
import { Ir, RecadosDoEnvio, buscaDoFormulario } from '../cadastros/comum';
import { SEM_DADOS, plural } from '../textos';
import { AbasDoPainel } from './Abas';
import type { DadosDoPainel, ItemDaTendencia, LinhaDoPainel, Tendencia } from './tipos';

/** A seta da variação: ▲ subiu, ▼ caiu, = igual. Sem comparação, nada. */
export function Seta({ sentido }: { sentido: string | null }) {
  if (sentido === 'sobe') return <span className="text-success fw-bold" aria-label="subiu">▲</span>;
  if (sentido === 'desce') return <span className="text-danger fw-bold" aria-label="caiu">▼</span>;
  if (sentido === 'igual') return <span className="text-muted fw-bold" aria-label="igual">=</span>;
  return null;
}

const ALTURA_DA_BARRA = 56;

function ItemDaTendenciaNaTela({ item, anterior }: { item: ItemDaTendencia; anterior: string }) {
  return (
    <div className="fc-cartao py-2 px-3 flex-grow-1" style={{ minWidth: '15rem' }} data-testid={`tendencia-${item.chave}`}>
      <div className="small text-muted">{item.rotulo}</div>
      <div className="fs-4 fw-bold" data-testid={`tendencia-${item.chave}-atual`}>{item.atual}</div>
      <div className="small" data-testid={`tendencia-${item.chave}-variacao`}>
        <Seta sentido={item.sentido} /> {item.variacao}
      </div>
      <div className="small text-muted">Período anterior ({anterior}): {item.anterior}</div>
      {/* A série: uma barra por pedaço do período. Sem dado NÃO tem barra
          (uma barra no zero diria "nota zero"): fica escrito "Sem dados". */}
      <ol className="list-unstyled d-flex gap-2 align-items-end mb-0 mt-2 fc-mes-rolar" aria-label={`Evolução de ${item.rotulo}`}>
        {item.serie.map((p) => (
          <li className="text-center small flex-shrink-0" key={p.rotulo} style={{ minWidth: '3.25rem' }} data-testid="balde">
            {p.valor !== null
              ? <>
                <div className="fw-semibold">{p.texto}</div>
                <div className="bg-primary rounded-top mx-auto" data-testid="barra"
                  style={{ width: '1.5rem', height: `${Math.max(2, Math.round((ALTURA_DA_BARRA * Math.min(100, p.valor)) / 100))}px` }}></div>
              </>
              : <div className="text-muted" style={{ minHeight: '2.5rem' }} data-testid="balde-sem-dados">{SEM_DADOS}</div>}
            <div className="text-muted border-top">{p.rotulo}</div>
          </li>
        ))}
      </ol>
    </div>
  );
}

export function TendenciaDoPainel({ tendencia }: { tendencia: Tendencia }) {
  return (
    <section className="mb-3" aria-labelledby="tit-tendencia">
      <h2 className="h6 fw-bold" id="tit-tendencia"><i className="bi bi-graph-up" aria-hidden="true"></i> Tendência</h2>
      <p className="small text-muted mb-2">A evolução {tendencia.passo} dentro do período e a comparação com o período anterior, do mesmo tamanho ({tendencia.anterior}). Onde não há o que medir aparece "{SEM_DADOS}" — não é zero.</p>
      <div className="d-flex flex-wrap gap-2">
        {tendencia.itens.map((item) => <ItemDaTendenciaNaTela item={item} anterior={tendencia.anterior} key={item.chave} />)}
      </div>
    </section>
  );
}

function Nota({ x }: { x: LinhaDoPainel }) {
  if (x.nota !== null) return <span className={`badge fc-nota fc-nota-${x.faixa}`}>{x.nota}</span>;
  const s = x.sem_nota;
  if (s?.situacao === 'em_andamento') {
    return <span><span className="badge text-bg-light">em andamento</span>{s.detalhe && <span className="d-block small text-muted">{s.detalhe}</span>}</span>;
  }
  // Teste de estresse 2: pouco apurado não vira "0,0 · Crítica".
  if (s?.situacao === 'base_insuficiente') {
    return <span data-testid="base-pequena"><span className="badge text-bg-light">sem nota ainda: base pequena</span>{s.detalhe && <span className="d-block small text-muted">{s.detalhe}</span>}</span>;
  }
  // Nada para medir no período: "Sem dados" (ausência não é zero).
  return <span className="small text-muted" title={s?.detalhe || undefined}>{SEM_DADOS}{s && <span className="d-block">sem movimento no período</span>}</span>;
}

function Tabela({ linhas, indicadores }: { linhas: LinhaDoPainel[]; indicadores: string[] }) {
  return (
    // No celular cada operação vira um cartão, com o rótulo de cada número.
    <div className="table-responsive">
      <table className="table table-sm mb-0 align-middle tab-cartao">
        <thead><tr><th scope="col">Operação</th><th scope="col" className="text-center">Nota</th>{indicadores.map((v) => <th scope="col" className="text-center small" key={v}>{v}</th>)}<th scope="col" className="text-center small">Elogios do público</th><th scope="col" className="text-center small">Atrasado agora</th></tr></thead>
        <tbody>{linhas.map((x) => (
          <tr key={x.local_id}>
            <td className="small fw-semibold" data-rot="Operação">{x.local}</td>
            <td className="text-center" data-rot="Nota"><Nota x={x} /></td>
            {x.indicadores.map((i, n) => (
              <td className="text-center small" key={n} data-rot={indicadores[n]}>{i ? <span>{i.pct}<br /><span className="text-muted">{i.base}</span></span> : <span className="text-muted">{SEM_DADOS}</span>}</td>
            ))}
            {/* A média de estrelas só existe com avaliação: sem nenhuma, "Sem dados". */}
            <td className="text-center small" data-rot="Elogios do público">{x.elogios
              ? <span><span className="fc-nota-estrelas"><i className="bi bi-star-fill" aria-hidden="true"></i> {x.elogios.media}</span><br /><span className="text-muted">{plural(x.elogios.total, 'avaliação', 'avaliações')}</span></span>
              : <span className="text-muted">{SEM_DADOS}</span>}</td>
            {/* Teste de estresse 3: o número é o da conta única — as demandas
                com o prazo vencido E as paradas da rota atrasadas —, com as
                partes escritas embaixo. Só com paradas, o número leva ao
                Rotas ao vivo; com demandas, à fila de Demandas. Todo atraso
                diz quem resolve, a previsão e o próximo passo. */}
            <td className="text-center" data-rot="Atrasado agora" data-testid={`atrasado-${x.local_id}`}>{x.atrasadas ? <span>
              <Ir className="badge fc-dem fc-dem-atrasada text-decoration-none" href={x.atraso?.url_demandas || x.atraso?.url_paradas || x.atrasadas_url}>{x.atrasadas}</Ir>
              {x.atraso && <span className="d-block small text-muted">{x.atraso.texto}</span>}
              {x.atraso?.url_demandas && x.atraso?.url_paradas && <Ir className="d-block small" href={x.atraso.url_paradas}>ver as rotas ao vivo</Ir>}
              {x.atraso?.acompanhamento && (
                <span className="d-block small text-start mt-1" data-testid={`acompanhamento-${x.local_id}`}>
                  <span className="d-block"><b>Responsável:</b> <Responsavel quem={x.atraso.acompanhamento.responsavel} /></span>
                  <span className="d-block"><b>Previsão:</b> <PrevisaoDoItem previsao={x.atraso.acompanhamento.previsao} /></span>
                  <span className="d-block"><b>Próximo passo:</b> {x.atraso.acompanhamento.proximo_passo}</span>
                </span>
              )}
            </span> : <span className="small text-muted">0</span>}</td>
          </tr>
        ))}</tbody>
      </table>
    </div>
  );
}

export function Painel({ dados }: { dados: DadosDoPainel }) {
  const navegar = useNavigate();
  const r = dados.resumo;
  const semMovimento = r.sem_dado - (r.em_andamento ?? 0) - (r.base_insuficiente ?? 0);
  const fora = dados.de_teste_fora ?? 0;
  // Carteira longa tem busca (a partir de 8 operações): pelo nome da operação
  // ou do cliente.
  const clienteDe = new Map<number, string>();
  (dados.grupos || []).forEach((g) => g.linhas.forEach((x) => clienteDe.set(x.local_id, g.cliente)));
  const { busca, setBusca, achados, buscando } = useBusca(dados.linhas, (x) => [x.local, clienteDe.get(x.local_id)]);
  const visiveis = new Set(achados.map((x) => x.local_id));
  const grupos = dados.grupos
    ? dados.grupos.map((g) => ({ ...g, linhas: buscando ? g.linhas.filter((x) => visiveis.has(x.local_id) || acha([g.cliente], busca)) : g.linhas }))
      .filter((g) => g.linhas.length)
    : null;
  return (
    <div data-tela-pronta="painel">
      <RecadosDoEnvio />
      <h1 className="fc-titulo">Painel</h1>
      <AbasDoPainel ativa="notas" de={dados.de} ate={dados.ate} />
      <p className="fc-sub">A nota de cada operação é a média, com pesos iguais, dos indicadores que já têm o que medir no período: só entra o que venceu ou foi encerrado — tarefa que ainda vai vencer e chamado em aberto não contam.{dados.base_minima ? ` Com o período ainda aberto, a nota só aparece com pelo menos ${dados.base_minima} itens apurados: com menos, um item só decidiria a nota.` : ''} Abaixo de {dados.faixa_critica}: crítica; de {dados.faixa_critica} até menos de {dados.faixa_boa}: atenção; {dados.faixa_boa} ou mais: boa.</p>
      <form className="d-flex flex-wrap gap-2 mb-3 align-items-center" method="get"
        onSubmit={(ev) => { ev.preventDefault(); navegar('/painel?' + buscaDoFormulario(ev.currentTarget)); }}>
        <label className="small fw-semibold" htmlFor="pde">De</label><input className="form-control w-auto" type="date" id="pde" name="de" defaultValue={dados.de} />
        <label className="small fw-semibold" htmlFor="pate">Até</label><input className="form-control w-auto" type="date" id="pate" name="ate" defaultValue={dados.ate} />
        <button className="btn btn-outline-primary" type="submit">Ver</button>
        <Ir className="btn btn-outline-secondary ms-auto" href={`/novo/relatorios/sla?de=${dados.de}&ate=${dados.ate}`}><i className="bi bi-stopwatch" aria-hidden="true"></i> SLA dos avisos pelo QR</Ir>
      </form>
      {fora > 0 && <p className="small text-muted" data-testid="de-teste-fora"><i className="bi bi-info-circle" aria-hidden="true"></i> {plural(fora, 'operação de teste ficou', 'operações de teste ficaram')} fora deste painel: teste e estresse não entram em nota, média nem tendência.</p>}
      <div className="d-flex flex-wrap gap-2 mb-3">
        <div className="fc-cartao py-2 px-3"><div className="small text-muted">Nota média</div><div className="fs-4 fw-bold" data-testid="nota-media">{r.media}</div></div>
        {r.faixas.map(([rotulo, n]) => <div className="fc-cartao py-2 px-3" key={rotulo}><div className="small text-muted">{rotulo}</div><div className="fs-4 fw-bold">{n}</div></div>)}
        {/* Sem nota não é tudo a mesma coisa (teste de estresse): a operação
            com tarefa a vencer ou chamado em aberto está "em andamento". */}
        {(r.em_andamento ?? 0) > 0 && <div className="fc-cartao py-2 px-3"><div className="small text-muted">Em andamento, sem nota ainda</div><div className="fs-4 fw-bold">{r.em_andamento}</div></div>}
        {(r.base_insuficiente ?? 0) > 0 && <div className="fc-cartao py-2 px-3" data-testid="cartao-base-pequena"><div className="small text-muted">Base pequena, sem nota ainda</div><div className="fs-4 fw-bold">{r.base_insuficiente}</div></div>}
        {semMovimento > 0 && <div className="fc-cartao py-2 px-3"><div className="small text-muted">{SEM_DADOS} (sem movimento)</div><div className="fs-4 fw-bold">{semMovimento}</div></div>}
      </div>
      {dados.tendencia && dados.linhas.length > 0 && <TendenciaDoPainel tendencia={dados.tendencia} />}
      {dados.linhas.length > 0 && (
        <CampoBusca id="busca-painel" rotulo="Buscar operação" dica="Nome da operação ou do cliente" busca={busca} aoMudar={setBusca}
          achados={achados.length} total={dados.linhas.length} um="operação" varios="operações" />
      )}
      {!dados.linhas.length ? (
        <div className="fc-cartao fc-vazio" data-testid="painel-vazio">
          Nenhuma operação na sua carteira{fora > 0 ? ' além das de teste' : ''}. O painel mostra as operações às quais você está ligado; peça a um administrador para ligar você às operações em Pessoas e acessos.
        </div>
      ) : buscando && !achados.length && !(grupos && grupos.length) ? (
        <div className="fc-cartao"><SemResultado busca={busca} dica="o nome da operação ou do cliente" limpar={() => setBusca('')} /></div>
      ) : grupos ? grupos.map((g, n) => (
        <section className="fc-cartao p-0 mb-3" aria-labelledby={`tit-g${n + 1}`} key={g.cliente}>
          <h2 className="h6 fw-bold px-3 pt-3 d-flex flex-wrap gap-2 align-items-baseline" id={`tit-g${n + 1}`}>
            <span>{g.cliente}</span> <span className="small text-muted fw-normal">Nota média: {g.media}</span>
          </h2>
          <Tabela linhas={g.linhas} indicadores={dados.indicadores} />
        </section>
      )) : <section className="fc-cartao p-0"><Tabela linhas={achados} indicadores={dados.indicadores} /></section>}
      <p className="small text-muted mt-2">O período vai de {dados.de_br} a {dados.ate_br}. Os mesmos números saem pela integração com o Trino Intelligence. Os elogios do público (1 a 5 estrelas, pelo QR dos pontos) não entram na nota.</p>
    </div>
  );
}
