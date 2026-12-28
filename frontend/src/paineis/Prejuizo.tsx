// "Prejuízo e causa": quanto custou cobrir as faltas, por causa e por
// operação. Feito para a Diretoria: o resumo em um minuto em cima, o detalhe
// embaixo, e cada número leva aos lançamentos que o geraram.
//
// Os textos de dinheiro e as datas vêm prontos da API (/api/v1/painel/
// prejuizo). O que não se sabe aparece como "Sem dados" ou "Sem valor",
// nunca como zero; a barra só existe quando há número.
import { useRef, useState } from 'react';
import { useNavigate } from 'react-router';
import { CampoBusca, SemResultado, useBusca } from '../Busca';
import { Ir, RecadosDoEnvio, buscaDoFormulario } from '../cadastros/comum';
import { SEM_DADOS, plural } from '../textos';
import { AbasDoPainel } from './Abas';
import type { CausaDoPrejuizo, DadosDoPrejuizo, OperacaoDoPrejuizo, RegistroDoPrejuizo, ResumoDoPrejuizo } from './tipos';

/** Quantos lançamentos a lista mostra de cada vez. */
const PAGINA = 50;

/** Uma contagem de presença: sem presença lançada não é zero. */
const contagem = (r: ResumoDoPrejuizo, n: number) => (r.presencas ? String(n) : SEM_DADOS);

/** A barra de uma linha (uma medida só, um tom só): o comprimento é a parte
 *  do maior valor. Sem número não há barra. */
function Barra({ valor, maior }: { valor: number | null; maior: number }) {
  if (!valor || maior <= 0) return null;
  return (
    <div className="bg-primary rounded-end mt-1" data-testid="barra-prejuizo" aria-hidden="true"
      style={{ height: '.5rem', width: `${Math.max(2, Math.round((valor * 100) / maior))}%` }}></div>
  );
}

/** A seta do custo: subir é ruim (vermelho), cair é bom (verde). */
function SetaDoCusto({ sentido }: { sentido: string | null }) {
  if (sentido === 'sobe') return <span className="text-danger fw-bold" aria-label="subiu">▲</span>;
  if (sentido === 'desce') return <span className="text-success fw-bold" aria-label="caiu">▼</span>;
  if (sentido === 'igual') return <span className="text-muted fw-bold" aria-label="igual">=</span>;
  return null;
}

function Cartao({ rotulo, valor, detalhe, teste }: { rotulo: string; valor: string; detalhe?: string; teste: string }) {
  return (
    <div className="fc-cartao py-2 px-3 flex-grow-1" style={{ minWidth: '9rem' }} data-testid={teste}>
      <div className="small text-muted">{rotulo}</div>
      <div className="fs-4 fw-bold text-break">{valor}</div>
      {detalhe && <div className="small text-muted">{detalhe}</div>}
    </div>
  );
}

function EmUmMinuto({ dados }: { dados: DadosDoPrejuizo }) {
  const d = dados.destaque;
  const causa = dados.causas.find((c) => c.valor);
  const operacoes = dados.grupos.flatMap((g) => g.linhas);
  const operacao = operacoes.reduce<OperacaoDoPrejuizo | null>(
    (maior, o) => (o.valor && (!maior || o.valor > (maior.valor ?? 0)) ? o : maior), null);
  return (
    <section className="mb-3" aria-labelledby="tit-resumo">
      <h2 className="visually-hidden" id="tit-resumo">Resumo do período</h2>
      <div className="d-flex flex-wrap gap-2">
        <div className="fc-cartao py-2 px-3 w-100" data-testid="custo-total">
          <div className="small text-muted">Custo de cobrir as faltas, de {dados.de_br} a {dados.ate_br}</div>
          <div className="fs-2 fw-bold text-break">{d.total_texto}</div>
          {d.estado === 'valor' && <div className="small">Informado: {d.informado} · Estimado: {d.estimado}</div>}
          {dados.incompleto.length > 0 && (
            <div className="small text-danger fw-semibold" data-testid="incompleto">
              <i className="bi bi-exclamation-triangle" aria-hidden="true"></i> Total incompleto: {dados.incompleto.join('; ')}.
            </div>
          )}
          <div className="small mt-1" data-testid="comparacao"><SetaDoCusto sentido={dados.comparacao.sentido} /> {dados.comparacao.texto}</div>
          <div className="small text-muted">Período anterior: {dados.comparacao.periodo}.</div>
        </div>
        <Cartao teste="faltas" rotulo="Faltas (turnos)" valor={contagem(d, d.faltas)} detalhe={d.presencas ? plural(d.atrasos, 'atraso', 'atrasos', 'nenhum atraso') : 'nenhuma presença lançada'} />
        <Cartao teste="sem-cobertura" rotulo="Faltas sem cobertura" valor={contagem(d, d.sem_cobertura)} detalhe="turno descoberto" />
        <Cartao teste="sem-valor" rotulo="Coberturas sem valor" valor={contagem(d, d.sem_valor)} detalhe="fora da soma" />
      </div>
      {(causa || operacao) && (
        <p className="mt-2 mb-0" data-testid="em-um-minuto">
          {causa && <>Causa que mais pesou: <b>{causa.rotulo}</b> ({causa.total_texto}{causa.parte !== null && `, ${causa.parte}% do custo`}). </>}
          {operacao && operacoes.length > 1 && <>Operação que mais custou: <b>{operacao.operacao}</b> ({operacao.total_texto}).</>}
        </p>
      )}
    </section>
  );
}

function Lacunas({ dados }: { dados: DadosDoPrejuizo }) {
  if (!dados.lacunas.length) return null;
  return (
    <section className="fc-cartao mb-3" aria-labelledby="tit-lacunas" data-testid="lacunas">
      <h2 className="h6 fw-bold" id="tit-lacunas"><i className="bi bi-info-circle" aria-hidden="true"></i> Onde faltam dados</h2>
      <ul className="mb-0 ps-3">
        {dados.lacunas.map((l) => (
          <li className="small mb-1 text-break" key={l.chave} data-testid={`lacuna-${l.chave}`}>
            {l.texto} <span className="d-block"><b>O que fazer:</b> {l.fazer}</span>
          </li>
        ))}
      </ul>
    </section>
  );
}

function PorCausa({ causas, escolher }: { causas: CausaDoPrejuizo[]; escolher: (codigo: string) => void }) {
  const maior = Math.max(0, ...causas.map((c) => c.valor ?? 0));
  return (
    <section className="fc-cartao mb-3" aria-labelledby="tit-causas" data-testid="por-causa">
      <h2 className="h6 fw-bold" id="tit-causas">Por causa</h2>
      {!causas.length ? <p className="small text-muted mb-0">Nenhuma cobertura registrada no período.</p> : (
        <ul className="list-unstyled mb-0">
          {causas.map((c) => (
            <li className="py-2 border-bottom" key={c.codigo} data-testid={`causa-${c.codigo}`}>
              <div className="d-flex flex-wrap gap-2 align-items-baseline">
                <span className="fw-semibold">{c.rotulo}</span>
                <span className="ms-auto fw-bold">{c.total_texto}</span>
              </div>
              <Barra valor={c.valor} maior={maior} />
              <div className="small text-muted">
                {plural(c.coberturas, 'cobertura', 'coberturas')}
                {c.parte !== null && ` · ${c.parte}% do custo`}
                {c.sem_valor > 0 && ` · ${c.sem_valor} sem valor`}
                {' · '}<button type="button" className="btn btn-link btn-sm p-0 align-baseline" onClick={() => escolher(c.codigo)}>ver lançamentos<span className="visually-hidden"> de {c.rotulo}</span></button>
              </div>
            </li>
          ))}
        </ul>
      )}
    </section>
  );
}

function Tendencia({ dados }: { dados: DadosDoPrejuizo }) {
  const maior = Math.max(0, ...dados.serie.map((p) => p.valor ?? 0));
  return (
    <section className="fc-cartao mb-3" aria-labelledby="tit-serie" data-testid="tendencia-do-custo">
      <h2 className="h6 fw-bold" id="tit-serie">Tendência {dados.passo}</h2>
      {!dados.serie.length ? <p className="small text-muted mb-0">O período ainda não começou.</p> : (
        <ol className="list-unstyled mb-0">
          {dados.serie.map((p) => (
            <li className="py-1" key={p.rotulo} data-testid="ponto-da-serie">
              <div className="d-flex flex-wrap gap-2 align-items-baseline small">
                <span className="text-muted">{p.rotulo}</span>
                <span className="ms-auto fw-semibold">{p.total_texto}{p.sem_valor > 0 && p.estado === 'valor' && ' (incompleto)'}</span>
              </div>
              <Barra valor={p.valor} maior={maior} />
            </li>
          ))}
        </ol>
      )}
    </section>
  );
}

function PorOperacao({ dados, escolher }: { dados: DadosDoPrejuizo; escolher: (id: number) => void }) {
  const todas = dados.grupos.flatMap((g) => g.linhas.map((o) => ({ grupo: g.grupo, o })));
  const { busca, setBusca, achados } = useBusca(todas, (x) => [x.o.operacao, x.grupo]);
  const visiveis = new Set(achados.map((x) => x.o.id));
  const grupos = dados.grupos.map((g) => ({ ...g, linhas: g.linhas.filter((o) => visiveis.has(o.id)) })).filter((g) => g.linhas.length);
  return (
    <section className="mb-3" aria-labelledby="tit-operacoes">
      <h2 className="h6 fw-bold" id="tit-operacoes">Por operação</h2>
      <CampoBusca id="busca-operacao-prejuizo" rotulo="Buscar operação" dica="Nome da operação ou do cliente" busca={busca} aoMudar={setBusca}
        achados={achados.length} total={todas.length} um="operação" varios="operações" />
      {!grupos.length && <div className="fc-cartao"><SemResultado busca={busca} dica="o nome da operação ou do cliente" limpar={() => setBusca('')} /></div>}
      {grupos.map((g) => (
        <div className="fc-cartao p-0 mb-2" key={g.grupo}>
          <h3 className="h6 px-3 pt-3 d-flex flex-wrap gap-2 align-items-baseline">
            <span className="fw-bold">{g.grupo}</span>
            <span className="small text-muted fw-normal">Custo: {g.resumo.total_texto}</span>
          </h3>
          <div className="table-responsive">
            <table className="table table-sm mb-0 align-middle tab-cartao">
              <thead><tr>
                <th scope="col">Operação</th><th scope="col" className="text-end">Custo</th><th scope="col" className="text-center">Faltas</th>
                <th scope="col" className="text-center">Sem cobertura</th><th scope="col" className="text-center">Sem valor</th>
                <th scope="col" className="text-center">Dias com presença</th><th scope="col">Referência por cobertura</th>
              </tr></thead>
              <tbody>{g.linhas.map((o) => (
                <tr key={o.id} data-testid={`operacao-${o.id}`}>
                  <td className="fw-semibold" data-rot="Operação"><div>
                    {o.operacao}
                    <span className="d-block small fw-normal">
                      {o.faltas > 0 && <><button type="button" className="btn btn-link btn-sm p-0 me-2 align-baseline" onClick={() => escolher(o.id)}>ver lançamentos<span className="visually-hidden"> de {o.operacao}</span></button></>}
                      <Ir href={o.url_mes}>equipe do mês<span className="visually-hidden"> de {o.operacao}</span></Ir>
                    </span>
                  </div></td>
                  <td className="text-end fw-bold" data-rot="Custo"><div>{o.total_texto}{o.estado === 'valor' && o.n_estimado > 0 && <span className="d-block small fw-normal text-muted">{o.estimado} estimado</span>}</div></td>
                  <td className="text-center" data-rot="Faltas">{contagem(o, o.faltas)}</td>
                  <td className="text-center" data-rot="Sem cobertura">{contagem(o, o.sem_cobertura)}</td>
                  <td className="text-center" data-rot="Sem valor">{contagem(o, o.sem_valor)}</td>
                  <td className="text-center" data-rot="Dias com presença">{o.dias_lancados}</td>
                  <td className="small" data-rot="Referência"><div>
                    {o.referencia || <span className="text-muted">Sem referência</span>}
                    {o.url_referencia && <Ir className="d-block" href={o.url_referencia}>{o.referencia ? 'alterar' : 'informar o valor'}<span className="visually-hidden"> de {o.operacao}</span></Ir>}
                  </div></td>
                </tr>
              ))}</tbody>
            </table>
          </div>
        </div>
      ))}
    </section>
  );
}

function Lancamento({ x }: { x: RegistroDoPrejuizo }) {
  return (
    <tr data-testid={`lancamento-${x.id}`}>
      <td className="small" data-rot="Data"><Ir href={x.url}>{x.data}</Ir></td>
      <td className="small" data-rot="Operação e posto"><div>{x.operacao}<span className="d-block text-muted">{x.posto}</span></div></td>
      <td className="small" data-rot="Quem faltou">{x.faltou}</td>
      <td className="small" data-rot="Quem cobriu">{x.cobriu || <span className="text-danger fw-semibold">Ninguém</span>}</td>
      <td className="small" data-rot="Causa e motivo"><div>
        {x.causa_rotulo && <b className="d-block">{x.causa_rotulo}</b>}
        {x.motivo && <span className="d-block text-break">{x.motivo}</span>}
        {x.observacao && <span className="d-block text-muted text-break">Observação: {x.observacao}</span>}
        {!x.causa_rotulo && !x.observacao && '—'}
      </div></td>
      <td className="small text-end" data-rot="Valor"><div>
        <b className="d-block">{x.valor_texto ?? (x.origem === 'sem_valor' ? 'Sem valor' : '—')}</b>
        <span className="text-muted">{x.origem === 'sem_valor' ? 'sem custo informado nem referência' : x.origem_rotulo}</span>
      </div></td>
      <td className="small" data-rot="Registrado por"><div>{x.registrado_por || '—'}<span className="d-block text-muted">{x.registrado_em}</span></div></td>
    </tr>
  );
}

function Saidas({ linhas }: { linhas: DadosDoPrejuizo['material']['linhas'] }) {
  const { busca, setBusca, achados } = useBusca(linhas, (m) => [m.data, m.operacao, m.material, m.motivo, m.registrado_por]);
  return (
    <details>
      <summary className="small fw-semibold">Ver as saídas</summary>
      <div className="mt-2">
        <CampoBusca id="busca-saida" rotulo="Buscar saída" dica="Material, operação ou motivo" busca={busca} aoMudar={setBusca}
          achados={achados.length} total={linhas.length} um="saída" varios="saídas" />
      </div>
      {!achados.length ? <SemResultado busca={busca} dica="o material, a operação ou o motivo" limpar={() => setBusca('')} /> : (
        <div className="table-responsive mt-2">
          <table className="table table-sm mb-0 align-middle tab-cartao">
            <thead><tr><th scope="col">Data</th><th scope="col">Operação</th><th scope="col">Material</th><th scope="col">Motivo</th><th scope="col" className="text-end">Valor</th></tr></thead>
            <tbody>{achados.map((m) => (
              <tr key={m.id}>
                <td className="small" data-rot="Data"><Ir href={m.url}>{m.data}</Ir></td>
                <td className="small" data-rot="Operação">{m.operacao}</td>
                <td className="small" data-rot="Material"><div>{m.material}<span className="d-block text-muted">{m.quantidade}</span></div></td>
                <td className="small" data-rot="Motivo"><div>{m.motivo || '—'}<span className="d-block text-muted">por {m.registrado_por}</span></div></td>
                <td className="small text-end fw-semibold" data-rot="Valor">{m.valor_texto ?? 'Sem preço'}</td>
              </tr>
            ))}</tbody>
          </table>
        </div>
      )}
    </details>
  );
}

export function Prejuizo({ dados }: { dados: DadosDoPrejuizo }) {
  const navegar = useNavigate();
  const [contrato, setContrato] = useState(dados.contrato ? String(dados.contrato) : '');
  const [local, setLocal] = useState(dados.local ? String(dados.local) : '');
  const [causa, setCausa] = useState('');
  const [operacao, setOperacao] = useState<number | null>(null);
  const [mostrando, setMostrando] = useState(PAGINA);
  const lista = useRef<HTMLElement>(null);

  const operacoesDoFiltro = dados.opcoes.operacoes.filter((o) => !contrato || String(o.contrato_id) === contrato);
  const recorte = dados.registros.filter((x) => (!causa || x.causa === causa) && (operacao === null || x.local_id === operacao));
  const { busca, setBusca, achados } = useBusca(recorte, (x) => [x.data, x.operacao, x.posto, x.faltou, x.cobriu, x.causa_rotulo, x.motivo, x.observacao, x.origem_rotulo]);
  const nomeDaOperacao = dados.opcoes.operacoes.find((o) => o.id === operacao)?.nome;
  const irParaALista = () => {
    setMostrando(PAGINA);
    setBusca('');
    lista.current?.scrollIntoView?.({ behavior: 'smooth' });
  };
  const fora = dados.de_teste_fora;

  return (
    <div data-tela-pronta="prejuizo">
      <RecadosDoEnvio />
      <h1 className="fc-titulo">Painel</h1>
      <AbasDoPainel ativa="prejuizo" de={dados.de} ate={dados.ate} />
      <p className="fc-sub">Quanto custou cobrir as faltas, por causa e por operação. O valor é o informado no lançamento; sem ele, o valor de referência da operação, marcado como estimado (mudar a referência muda as estimativas, inclusive as antigas); sem os dois, a cobertura fica "sem valor" e não entra na soma.</p>
      <form className="row g-2 mb-3 align-items-end" method="get"
        onSubmit={(ev) => {
          ev.preventDefault();
          const q = new URLSearchParams(buscaDoFormulario(ev.currentTarget));
          ['contrato', 'local'].forEach((k) => { if (!q.get(k)) q.delete(k); });
          navegar(`/painel/prejuizo?${q.toString()}`);
        }}>
        <div className="col-6 col-md-2"><label className="form-label small fw-semibold mb-1" htmlFor="pjde">De</label><input className="form-control" type="date" id="pjde" name="de" defaultValue={dados.de} /></div>
        <div className="col-6 col-md-2"><label className="form-label small fw-semibold mb-1" htmlFor="pjate">Até</label><input className="form-control" type="date" id="pjate" name="ate" defaultValue={dados.ate} /></div>
        <div className="col-12 col-md-3"><label className="form-label small fw-semibold mb-1" htmlFor="pjct">Contrato</label>
          <select className="form-select" id="pjct" name="contrato" value={contrato} onChange={(ev) => { setContrato(ev.target.value); setLocal(''); }}>
            <option value="">Todos os contratos</option>
            {dados.opcoes.contratos.map((c) => <option value={c.id} key={c.id}>{c.nome}</option>)}
          </select></div>
        <div className="col-12 col-md-3"><label className="form-label small fw-semibold mb-1" htmlFor="pjop">Operação</label>
          <select className="form-select" id="pjop" name="local" value={local} onChange={(ev) => setLocal(ev.target.value)}>
            <option value="">Todas as operações</option>
            {operacoesDoFiltro.map((o) => <option value={o.id} key={o.id}>{o.nome}</option>)}
          </select></div>
        <div className="col-12 col-md-auto d-flex gap-2">
          <button className="btn btn-outline-primary" type="submit">Ver</button>
          <a className="btn btn-outline-secondary" href={dados.planilha} download><i className="bi bi-file-earmark-spreadsheet" aria-hidden="true"></i> Planilha</a>
        </div>
      </form>
      {fora > 0 && <p className="small text-muted" data-testid="de-teste-fora"><i className="bi bi-info-circle" aria-hidden="true"></i> {plural(fora, 'operação de teste ficou', 'operações de teste ficaram')} fora deste painel: teste e estresse não entram na conta.</p>}
      {!dados.operacoes_no_filtro ? (
        <div className="fc-cartao fc-vazio" data-testid="prejuizo-vazio">
          {dados.opcoes.operacoes.length
            ? 'Nenhuma operação neste filtro. Escolha outro contrato ou outra operação.'
            : 'Nenhuma operação na sua carteira. O painel mostra as operações às quais você está ligado; peça a um administrador para ligar você às operações em Pessoas e acessos.'}
        </div>
      ) : (
        <>
          <EmUmMinuto dados={dados} />
          <Lacunas dados={dados} />
          <PorCausa causas={dados.causas} escolher={(c) => { setCausa(c); setOperacao(null); irParaALista(); }} />
          <Tendencia dados={dados} />
          <PorOperacao dados={dados} escolher={(id) => { setOperacao(id); setCausa(''); irParaALista(); }} />

          <section className="fc-cartao mb-3" aria-labelledby="tit-lancamentos" ref={lista} data-testid="lancamentos">
            <h2 className="h6 fw-bold" id="tit-lancamentos">Faltas e coberturas, uma a uma</h2>
            {(causa || operacao !== null) && (
              <p className="small mb-2" data-testid="recorte">
                Mostrando só {causa ? <>a causa <b>{dados.causas.find((c) => c.codigo === causa)?.rotulo}</b></> : <>a operação <b>{nomeDaOperacao}</b></>}.{' '}
                <button type="button" className="btn btn-link btn-sm p-0 align-baseline" onClick={() => { setCausa(''); setOperacao(null); setMostrando(PAGINA); }}>Ver tudo</button>
              </p>
            )}
            {!dados.registros.length ? (
              <p className="small text-muted mb-0">{dados.destaque.presencas ? 'Nenhuma falta lançada no período.' : `${SEM_DADOS}: nenhuma presença foi lançada no período.`}</p>
            ) : (
              <>
                <CampoBusca id="busca-prejuizo" rotulo="Buscar" dica="Nome, posto, causa ou motivo" busca={busca} aoMudar={setBusca}
                  achados={achados.length} total={recorte.length} um="lançamento" varios="lançamentos" />
                {!achados.length ? <SemResultado busca={busca} dica="o nome de quem faltou ou cobriu, o posto, a causa ou o motivo" limpar={() => setBusca('')} /> : (
                  <div className="table-responsive">
                    <table className="table table-sm mb-0 align-middle tab-cartao">
                      <thead><tr><th scope="col">Data</th><th scope="col">Operação e posto</th><th scope="col">Quem faltou</th><th scope="col">Quem cobriu</th><th scope="col">Causa e motivo</th><th scope="col" className="text-end">Valor</th><th scope="col">Registrado por</th></tr></thead>
                      <tbody>{achados.slice(0, mostrando).map((x) => <Lancamento x={x} key={x.id} />)}</tbody>
                    </table>
                  </div>
                )}
                {achados.length > mostrando && (
                  <button type="button" className="btn btn-outline-primary btn-sm mt-2" onClick={() => setMostrando(mostrando + PAGINA)}>Mostrar mais</button>
                )}
                {dados.total_de_registros > dados.registros.length && (
                  <p className="small text-muted mt-2 mb-0">A tela traz os {dados.registros.length} lançamentos mais recentes de {dados.total_de_registros}. A planilha tem todos.</p>
                )}
              </>
            )}
          </section>

          <section className="fc-cartao mb-3" aria-labelledby="tit-material" data-testid="material">
            <h2 className="h6 fw-bold" id="tit-material">Saída de material (perda ou devolução)</h2>
            <p className="small text-muted mb-2">Fica à parte: não entra no custo das faltas. O registro de saída não separa perda de devolução: confira o motivo de cada uma.</p>
            <p className="fs-5 fw-bold mb-1">{dados.material.total_texto}</p>
            {dados.material.saidas > 0 && (
              <>
                <p className="small text-muted">{plural(dados.material.saidas, 'saída', 'saídas')}{dados.material.sem_preco > 0 && `, ${dados.material.sem_preco} sem preço (fora da soma)`}.</p>
                <Saidas linhas={dados.material.linhas} />
              </>
            )}
          </section>
        </>
      )}
    </div>
  );
}
