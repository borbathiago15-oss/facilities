// As telas do portal do cliente (Fase 5; as antigas são templates/portal/
// inicio.html, local.html, chamado.html, relatorios.html, relatorio.html,
// cobrancas.html, avisos_qr.html e cobranca.html, com os mesmos textos,
// campos e classes). Os envios vão ao mesmo caminho da antiga abaixo de
// /api/v1 e chamam a mesma ação (portal.telas.acao_*). As fotos, os POP/FIT,
// o PDF e o Excel continuam servidos pelo servidor (só links).
//
// Teste 360 (27/12/2026): a língua é Cliente › Contrato › Operação (o que a
// tela chamava de "local" é a operação); toda cobrança, chamado e aviso em
// aberto mostra quem resolve (a função, sem o nome de quem é da equipe), a
// previsão e o próximo passo; a foto do chamado aparece na tela da operação;
// o que não tem o que medir diz "Sem dados" (não zero); e a lista vazia diz
// por quê e o que fazer.
import { useLocation, useNavigate } from 'react-router';
import { CampoBusca, SemResultado, useBusca } from '../Busca';
import { Ir, Migalhas, RecadosDoEnvio, buscaDoFormulario, useFormulario } from '../cadastros/comum';
import { SEPARADOR } from '../nomes';
import { CorpoDoRelatorioDoMes } from '../relatorios/Relatorios';
import { LinhasDoAcompanhamento } from '../Responsavel';
import { SEM_DADOS, ouSemDados, plural } from '../textos';
import { AbasDasCobrancas, AvisosPeloQr, Filtros, ListaVazia, Trilha } from './comum';
import { NadaEEnviado, usePrevia } from './previa';
import type {
  CobrancaNaLista, DadosDaCobranca, DadosDasCobrancas, DadosDoChamado, DadosDoInicio, DadosDoLocal,
  DadosDoRelatorio, DadosDosAvisos, DadosDosRelatorios, Nota, Selo, SemNota,
} from './tipos';

const API = '/api/v1/cliente';
const INICIO = '/novo/cliente/';
/** O nome da primeira tela do portal (o mesmo do menu). */
const OPERACOES = 'Suas operações';

/** O selo da operação de teste ou de estresse: fora dos indicadores. */
function SeloDeTeste({ rotulo }: { rotulo?: string | null }) {
  return rotulo ? <span className="badge text-bg-info" data-testid="de-teste">{rotulo}</span> : null;
}

/** A nota da operação — e, sem nota, o porquê (teste de estresse): "em
 * andamento" quando há movimento que ainda não venceu nem foi encerrado, e
 * "Sem dados: sem movimento" só quando não há nada no período (nunca 0,0). */
function NotaDoLocal({ nota, semNota }: { nota: Nota; semNota?: SemNota | null }) {
  if (nota) return <span className={`badge fc-nota fc-nota-${nota.faixa}`}>{nota.texto}</span>;
  if (semNota?.situacao === 'em_andamento') {
    return <span className="badge text-bg-light" title={semNota.detalhe} data-testid="nota-em-andamento">em andamento, sem nota ainda</span>;
  }
  if (semNota?.situacao === 'base_insuficiente') {
    // Teste de estresse 2: a mesma régua do painel — pouco apurado não é nota.
    return <span className="badge text-bg-light" title={semNota.detalhe} data-testid="nota-base-pequena">sem nota ainda: base pequena</span>;
  }
  return <span className="small text-muted" data-testid="nota-sem-dados">{semNota ? semNota.texto : `${SEM_DADOS}: sem movimento no período`}</span>;
}

function SeloDaCobranca({ s }: { s: Selo }) {
  return <span className={`badge ${s.classe}`}>{s.texto}</span>;
}

/** O ``?de=&ate=`` da tela (a macro ``periodo`` de ``_nota.html``). */
function Periodo({ de, ate }: { de: string; ate: string }) {
  const navegar = useNavigate();
  const { pathname } = useLocation();
  return (
    <form className="d-flex flex-wrap gap-2 mb-3" method="get"
      onSubmit={(ev) => { ev.preventDefault(); navegar(pathname + '?' + buscaDoFormulario(ev.currentTarget)); }}>
      <label className="visually-hidden" htmlFor="pde">De</label><input className="form-control w-auto" type="date" id="pde" name="de" defaultValue={de} />
      <label className="visually-hidden" htmlFor="pate">Até</label><input className="form-control w-auto" type="date" id="pate" name="ate" defaultValue={ate} />
      <button className="btn btn-outline-primary" type="submit">Ver o período</button>
    </form>
  );
}

function LinhaDaCobranca({ c, borda }: { c: CobrancaNaLista; borda: string }) {
  return (
    <Ir className={`d-flex flex-wrap gap-2 align-items-center ${borda} px-3 py-2 text-reset text-decoration-none`} href={c.url}>
      <SeloDaCobranca s={c.situacao} />
      <span className="small fw-semibold">{c.numero}</span>
      <span className="fw-semibold">{c.titulo}</span>
      <span className="small text-muted">{c.local}</span>
      <span className="small ms-auto">prazo {c.prazo}</span>
      {/* Quem resolve, a previsão e o próximo passo — os três, sempre. */}
      {c.acompanhamento && <div className="w-100"><LinhasDoAcompanhamento dados={c.acompanhamento} /></div>}
    </Ir>
  );
}

const DICA_DA_COBRANCA = 'o número, o assunto, a operação ou a situação';
const textosDaCobranca = (c: CobrancaNaLista) => [c.numero, c.titulo, c.local, c.situacao.texto, c.prazo];

function BuscaDeCobrancas({ id, lista, total }: { id: string; lista: ReturnType<typeof useBusca<CobrancaNaLista>>; total: number }) {
  return (
    <CampoBusca id={id} rotulo="Buscar cobrança" dica="Número, assunto, operação ou situação" busca={lista.busca} aoMudar={lista.setBusca}
      achados={lista.achados.length} total={total} um="cobrança" varios="cobranças" />
  );
}

// ── Suas operações ────────────────────────────────────────────────────────

export function InicioDoPortal({ dados }: { dados: DadosDoInicio }) {
  const operacoes = useBusca(dados.linhas, (x) => [x.nome, x.de_teste]);
  const cobrancas = useBusca(dados.cobrancas, textosDaCobranca);
  return (
    <div data-tela-pronta="portal-inicio">
      <RecadosDoEnvio />
      <h1 className="fc-titulo">{OPERACOES}</h1>
      <p className="fc-sub">Como está o serviço em cada operação: a nota do período, os chamados e as fotos dos checklists. Precisa de algo? Abra uma cobrança e escolha a data em que quer a resposta.</p>
      <Ir className="btn btn-primary fw-bold mb-3" href={dados.links.cobrancas}><i className="bi bi-megaphone"></i> Abrir uma cobrança</Ir>

      {dados.cobrancas.length > 0 && (
        <section className="fc-cartao p-0 mb-3" aria-labelledby="tit-cob">
          <h2 className="h6 fw-bold px-3 pt-3" id="tit-cob">Cobranças em andamento</h2>
          <div className="px-3"><BuscaDeCobrancas id="busca-cobranca-em-andamento" lista={cobrancas} total={dados.cobrancas.length} /></div>
          {cobrancas.achados.map((c) => <LinhaDaCobranca c={c} borda="border-top" key={c.id} />)}
          {cobrancas.buscando && !cobrancas.achados.length && <SemResultado busca={cobrancas.busca} dica={DICA_DA_COBRANCA} limpar={() => cobrancas.setBusca('')} />}
        </section>
      )}

      <Periodo de={dados.de} ate={dados.ate} />
      {!dados.linhas.length ? (
        <div className="fc-cartao fc-vazio" data-testid="portal-vazio">Nenhuma operação ligada à sua conta ainda, por isso não há nota nem chamado para mostrar. Fale com o seu gerente na Trino para ligar a sua conta às operações do seu contrato.</div>
      ) : (
        <>
        <CampoBusca id="busca-operacao" rotulo="Buscar operação" dica="Nome da operação" busca={operacoes.busca} aoMudar={operacoes.setBusca}
          achados={operacoes.achados.length} total={dados.linhas.length} um="operação" varios="operações" />
        <div className="fc-cartao p-0">
          {operacoes.buscando && !operacoes.achados.length && <SemResultado busca={operacoes.busca} dica="o nome da operação" limpar={() => operacoes.setBusca('')} />}
          {operacoes.achados.map((x) => (
            <Ir className="d-flex flex-wrap gap-2 align-items-center border-bottom px-3 py-3 text-reset text-decoration-none" href={x.url} key={x.id}>
              <span className="fw-semibold">{x.nome}</span>
              <SeloDeTeste rotulo={x.de_teste} />
              <NotaDoLocal nota={x.nota} semNota={x.sem_nota} />
              <span className="small text-muted ms-auto" data-testid="em-aberto-do-local">
                {plural(x.abertos, 'chamado em aberto', 'chamados em aberto', 'nenhum chamado em aberto')}
                {(x.avisos_qr ?? 0) > 0 && `${SEPARADOR}${plural(x.avisos_qr ?? 0, 'aviso pelo QR em aberto', 'avisos pelo QR em aberto')}`}
              </span>
              {/* A mesma conta de atraso do sistema (teste de estresse 3), só
                  com o que é do cliente: os chamados e as cobranças dele. */}
              {(x.atrasados ?? 0) > 0 && <span className="badge fc-dem fc-dem-atrasada" data-testid="atrasado-agora-do-local">Atrasado agora: {x.atrasados_texto}</span>}
              <i className="bi bi-chevron-right" aria-hidden="true"></i>
            </Ir>
          ))}
        </div>
        </>
      )}
      <p className="small text-muted mt-2">Período de {dados.de_br} a {dados.ate_br}. A nota é a média dos indicadores que tiveram movimento no período; com o período ainda aberto e poucos itens apurados, ela espera a base para não enganar.</p>
    </div>
  );
}

// ── A operação ────────────────────────────────────────────────────────────

function SeloConforme({ n }: { n: number }) {
  return n
    ? <span className="badge fc-dem fc-dem-atrasada">{plural(n, 'item não conforme', 'itens não conformes')}</span>
    : <span className="badge text-bg-light">Tudo conforme</span>;
}

function Miniaturas({ fotos }: { fotos: { id: number; url: string; alt: string }[] }) {
  if (!fotos.length) return null;
  return (
    <div className="d-flex flex-wrap gap-2 mt-2">
      {fotos.map((f) => <a href={f.url} target="_blank" rel="noopener" key={f.id}><img className="fc-miniatura" src={f.url} alt={f.alt} loading="lazy" /></a>)}
    </div>
  );
}

export function LocalDoPortal({ dados }: { dados: DadosDoLocal }) {
  const chamados = useBusca(dados.chamados, (c) => [c.numero, c.titulo, c.situacao, c.quando]);
  const checklists = useBusca(dados.execucoes, (e) => [e.onde, e.detalhe]);
  const visitas = useBusca(dados.visitas, (v) => [v.nome, v.detalhe]);
  const documentos = useBusca(dados.documentos, (d) => [d.modelo, d.nome]);
  return (
    <div data-tela-pronta="portal-local">
      <Migalhas itens={[[OPERACOES, dados.links.inicio], [dados.local.nome, null]]} />
      <RecadosDoEnvio />
      <h1 className="fc-titulo">{dados.local.nome}</h1>
      {/* Cliente › Contrato › Operação, cada nível com o nome dele. */}
      {(!!dados.cabecalho?.length || dados.de_teste) && (
        <div className="d-flex flex-wrap gap-3 align-items-center small mb-2" data-testid="cabecalho-da-operacao">
          {dados.cabecalho?.map(([rotulo, nome]) => <span key={rotulo}><span className="fw-semibold">{rotulo}</span> {nome}</span>)}
          <SeloDeTeste rotulo={dados.de_teste} />
        </div>
      )}
      <p className="fc-sub">Nota do período: <NotaDoLocal nota={dados.nota} semNota={dados.sem_nota} /></p>
      {!dados.nota && dados.sem_nota?.detalhe && <p className="small text-muted" data-testid="sem-nota-detalhe">{dados.sem_nota.detalhe}</p>}
      <Ir className="btn btn-outline-primary fw-bold mb-3" href={dados.links.cobrar}><i className="bi bi-megaphone"></i> Cobrar algo desta operação</Ir>
      <Periodo de={dados.de} ate={dados.ate} />

      <section className="mb-4" aria-labelledby="tit-ind">
        <h2 className="h5 fw-bold" id="tit-ind">Indicadores</h2>
        <div className="d-flex flex-wrap gap-2">
          {dados.indicadores.map((i) => (
            <div className="fc-cartao py-2 px-3" key={i.chave} data-testid={`indicador-${i.chave}`}><div className="small text-muted">{i.rotulo}</div>
              {/* Sem o que medir é "Sem dados" (não 0%), com o porquê embaixo. */}
              <div className={ouSemDados(i.pct) === SEM_DADOS ? 'fs-5 fw-semibold text-muted' : 'fs-4 fw-bold'}>{ouSemDados(i.pct)}</div>
              <div className="small text-muted">{i.base}</div></div>
          ))}
        </div>
      </section>

      <section className="mb-4" aria-labelledby="tit-ch">
        <h2 className="h5 fw-bold" id="tit-ch">Chamados</h2>
        <p className="small text-muted">Os em aberto e os abertos nos últimos 90 dias.</p>
        <CampoBusca id="busca-chamado" rotulo="Buscar chamado" dica="Número, assunto ou situação" busca={chamados.busca} aoMudar={chamados.setBusca}
          achados={chamados.achados.length} total={dados.chamados.length} um="chamado" varios="chamados" />
        <div className="fc-cartao p-0">
          {chamados.buscando && !chamados.achados.length && <SemResultado busca={chamados.busca} dica="o número, o assunto ou a situação" limpar={() => chamados.setBusca('')} />}
          {dados.chamados.length ? chamados.achados.map((ch) => (
            <div className="border-bottom" key={ch.id} data-testid={`chamado-${ch.id}`}>
              <Ir className="d-flex flex-wrap gap-2 align-items-center px-3 py-2 text-reset text-decoration-none" href={ch.url}>
                <span className="small fw-semibold">{ch.numero}</span>
                <span className="fw-semibold">{ch.titulo}</span>
                <span className={`badge ${ch.atrasado ? 'fc-dem fc-dem-atrasada' : 'text-bg-light'}`}>{ch.situacao}</span>
                {ch.fotos > 0 && <span className="small text-muted"><i className="bi bi-camera" aria-hidden="true"></i> {plural(ch.fotos, 'foto', 'fotos')}</span>}
                <span className="small ms-auto">{ch.quando}</span>
              </Ir>
              {/* A evidência à vista: as fotos do chamado, pelo endereço do
                  portal (as mesmas da contagem acima). Fora do link da linha. */}
              {!!ch.fotos_lista?.length && (
                <div className="d-flex flex-wrap gap-2 px-3 pb-2" data-testid={`fotos-do-chamado-${ch.id}`}>
                  {ch.fotos_lista.map((f) => (
                    <figure className="m-0" key={f.id}><a href={f.url} target="_blank" rel="noopener"><img className="fc-miniatura" src={f.url} alt={f.alt} loading="lazy" /></a>
                      <figcaption className="small text-muted">{f.legenda}</figcaption></figure>
                  ))}
                </div>
              )}
              {/* O chamado em aberto: quem resolve, a previsão e o próximo passo. */}
              {ch.acompanhamento && <div className="px-3 pb-2"><LinhasDoAcompanhamento dados={ch.acompanhamento} /></div>}
            </div>
          )) : <div className="fc-vazio">Nenhum chamado em aberto nem aberto nos últimos 90 dias nesta operação.</div>}
        </div>
      </section>

      <section aria-labelledby="tit-ex">
        <h2 className="h5 fw-bold" id="tit-ex">Checklists dos últimos 30 dias</h2>
        <CampoBusca id="busca-checklist" rotulo="Buscar checklist" dica="Lugar, data ou quem fez" busca={checklists.busca} aoMudar={checklists.setBusca}
          achados={checklists.achados.length} total={dados.execucoes.length} um="checklist" varios="checklists" />
        <div className="fc-cartao p-0">
          {checklists.buscando && !checklists.achados.length && <SemResultado busca={checklists.busca} dica="o lugar ou a data" limpar={() => checklists.setBusca('')} />}
          {dados.execucoes.length ? checklists.achados.map((ex) => (
            <div className="border-bottom px-3 py-2" key={ex.id}>
              <div className="d-flex flex-wrap gap-2 align-items-center">
                <span className="fw-semibold">{ex.onde}</span>
                <span className="small text-muted">{ex.detalhe}</span>
                <SeloConforme n={ex.nao_conformes} />
              </div>
              <Miniaturas fotos={ex.fotos} />
            </div>
          )) : <div className="fc-vazio">Nenhum checklist feito nos últimos 30 dias.</div>}
        </div>
      </section>

      <section className="mt-4" aria-labelledby="tit-vis">
        <h2 className="h5 fw-bold" id="tit-vis">Visitas de supervisão dos últimos 30 dias</h2>
        <CampoBusca id="busca-visita" rotulo="Buscar visita" dica="Nome ou data" busca={visitas.busca} aoMudar={visitas.setBusca}
          achados={visitas.achados.length} total={dados.visitas.length} um="visita" varios="visitas" />
        <div className="fc-cartao p-0">
          {visitas.buscando && !visitas.achados.length && <SemResultado busca={visitas.busca} dica="o nome ou a data" limpar={() => visitas.setBusca('')} />}
          {dados.visitas.length ? visitas.achados.map((v) => (
            <div className="border-bottom px-3 py-2" key={v.id}>
              <div className="d-flex flex-wrap gap-2 align-items-center">
                <span className="fw-semibold">{v.nome}</span>
                <span className="small text-muted">{v.detalhe}</span>
                <SeloConforme n={v.nao_conformes} />
              </div>
              <Miniaturas fotos={v.fotos} />
            </div>
          )) : <div className="fc-vazio">Nenhuma visita de supervisão feita nos últimos 30 dias.</div>}
        </div>
      </section>
      {dados.documentos.length > 0 && (
        <section className="mt-4" aria-labelledby="tit-docs">
          <h2 className="h5 fw-bold" id="tit-docs">Procedimentos (POP/FIT)</h2>
          <CampoBusca id="busca-documento" rotulo="Buscar procedimento" dica="Nome do procedimento" busca={documentos.busca} aoMudar={documentos.setBusca}
            achados={documentos.achados.length} total={dados.documentos.length} um="procedimento" varios="procedimentos" />
          <div className="fc-cartao p-0">
            {documentos.buscando && !documentos.achados.length && <SemResultado busca={documentos.busca} dica="o nome do procedimento" limpar={() => documentos.setBusca('')} />}
            {documentos.achados.map((d) => (
              <a className="d-flex flex-wrap gap-2 align-items-center border-bottom px-3 py-2 text-reset text-decoration-none" href={d.url} key={d.id}>
                <i className="bi bi-file-earmark-text" aria-hidden="true"></i>
                <span className="fw-semibold">{d.modelo}</span>
                <span className="small text-muted">{d.nome}</span>
                <span className="small ms-auto">Baixar</span>
              </a>
            ))}
          </div>
        </section>
      )}
    </div>
  );
}

// ── O chamado ─────────────────────────────────────────────────────────────

export function ChamadoDoPortal({ dados }: { dados: DadosDoChamado }) {
  const linha = (rotulo: string, valor: React.ReactNode) => (
    <><dt className="col-sm-4">{rotulo}</dt><dd className="col-sm-8">{valor}</dd></>
  );
  return (
    <div data-tela-pronta="portal-chamado">
      <Migalhas itens={[[OPERACOES, dados.links.inicio], [dados.local.nome, dados.links.local], [dados.numero, null]]} />
      <h1 className="fc-titulo">{dados.numero}{SEPARADOR}{dados.titulo}</h1>
      <div className="fc-cartao fc-estreito">
        <dl className="row mb-0">
          {linha('Situação', dados.situacao)}
          {linha('Tipo', dados.categoria)}
          {dados.onde && linha('Onde', dados.onde)}
          {linha('Aberto em', dados.aberto_em)}
          {linha('Prazo', <>{dados.prazo}{dados.aguardando && <> <span className="small text-muted">(parado enquanto aguarda peça ou terceiro)</span></>}</>)}
          {dados.resolvido_em && linha('Resolvido em', dados.resolvido_em)}
          {dados.solucao && linha('O que foi feito', dados.solucao)}
        </dl>
      </div>
      {/* Quem resolve (a função), a previsão e o que acontece agora. */}
      {dados.acompanhamento && (
        <div className="fc-cartao fc-estreito mt-3"><LinhasDoAcompanhamento dados={dados.acompanhamento} /></div>
      )}
      {dados.fotos.length > 0 && (
        <>
          <h2 className="h5 fw-bold mt-4">Fotos</h2>
          <div className="d-flex flex-wrap gap-2">
            {dados.fotos.map((a) => (
              <figure className="m-0" key={a.id}><a href={a.url} target="_blank" rel="noopener"><img className="fc-miniatura" src={a.url} alt={a.alt} loading="lazy" /></a>
                <figcaption className="small text-muted">{a.legenda}</figcaption></figure>
            ))}
          </div>
        </>
      )}
      <p className="mt-3"><Ir className="btn btn-outline-primary" href={dados.links.cobrar}><i className="bi bi-megaphone"></i> Cobrar este assunto</Ir></p>
    </div>
  );
}

// ── Os relatórios ─────────────────────────────────────────────────────────

export function RelatoriosDoPortal({ dados }: { dados: DadosDosRelatorios }) {
  const { busca, setBusca, achados, buscando } = useBusca(dados.relatorios, (r) => [r.local, r.mes]);
  return (
    <div data-tela-pronta="portal-relatorios">
      <h1 className="fc-titulo">Relatórios mensais</h1>
      <p className="fc-sub">O resumo de cada mês das suas operações: a nota, as rotinas feitas, os chamados e as fotos. Abra na tela ou baixe em PDF.</p>
      <CampoBusca id="busca-relatorio" rotulo="Buscar relatório" dica="Operação ou mês" busca={busca} aoMudar={setBusca}
        achados={achados.length} total={dados.relatorios.length} um="relatório" varios="relatórios" />
      <div className="fc-cartao p-0">
        {buscando && !achados.length && <SemResultado busca={busca} dica="o nome da operação ou o mês" limpar={() => setBusca('')} />}
        {dados.relatorios.length ? achados.map((r) => (
          <div className="fc-fila-item" key={r.id}>
            <span className="badge text-bg-light">{r.mes}</span>
            <span className="fc-fila-tit">{r.local}</span>
            <Ir className="btn btn-sm btn-outline-primary" href={r.url}>Abrir</Ir>
            <a className="btn btn-sm btn-primary" href={r.pdf}><i className="bi bi-file-earmark-pdf" aria-hidden="true"></i> PDF</a>
          </div>
        )) : <div className="fc-vazio">Nenhum relatório liberado ainda. A equipe libera o relatório de cada mês depois que ele fecha: ele aparece aqui no começo do mês seguinte.</div>}
      </div>
    </div>
  );
}

export function RelatorioDoPortal({ dados }: { dados: DadosDoRelatorio }) {
  return (
    <div data-tela-pronta="portal-relatorio">
      <Migalhas itens={[['Relatórios', dados.links.inicio], [dados.local.nome, null]]} />
      <div className="fc-ola"><div>
        <h1 className="fc-titulo">{dados.local.nome}</h1>
        <p className="fc-sub mb-0">{dados.nome_do_mes}</p>
      </div>
      <div className="d-flex flex-wrap gap-2">
        <a className="btn btn-primary" href={dados.links.pdf}><i className="bi bi-file-earmark-pdf" aria-hidden="true"></i> Baixar PDF</a>
        <a className="btn btn-outline-primary" href={dados.links.xlsx}><i className="bi bi-file-earmark-spreadsheet" aria-hidden="true"></i> Excel</a>
      </div></div>
      <CorpoDoRelatorioDoMes c={dados.corpo} recado={dados.recado} />
    </div>
  );
}

// ── As cobranças ──────────────────────────────────────────────────────────

export function CobrancasDoPortal({ dados }: { dados: DadosDasCobrancas | DadosDosAvisos }) {
  return dados.aba === 'qr' ? <AvisosDoPortal dados={dados} /> : <ListaDeCobrancas dados={dados} />;
}

function AvisosDoPortal({ dados }: { dados: DadosDosAvisos }) {
  return (
    <div data-tela-pronta="portal-avisos-qr">
      <Migalhas itens={[[OPERACOES, INICIO], ['Avisos pelo QR', null]]} />
      <h1 className="fc-titulo">Cobranças</h1>
      <p className="fc-sub">O que as pessoas avisaram pelo QR das suas operações e o que a equipe fez. Cada aviso vai direto para quem cuida do ponto no dia.</p>
      <AbasDasCobrancas abas={dados.abas} ativa="qr" />
      <Filtros filtros={dados.filtros} />
      <AvisosPeloQr avisos={dados.avisos} vazio={dados.vazio} />
    </div>
  );
}

function ListaDeCobrancas({ dados }: { dados: DadosDasCobrancas }) {
  const { submeter, ocupado, aviso } = useFormulario();
  const previa = usePrevia();
  const lista = useBusca(dados.cobrancas, textosDaCobranca);
  // Por que a lista está vazia e o que fazer (o servidor manda; a resposta
  // antiga, sem os dois, recebe os daqui).
  const vazio = dados.vazio ?? (dados.locais.length
    ? { motivo: 'Você ainda não abriu nenhuma cobrança.',
      acao: 'Use "Abrir uma cobrança" para pedir algo à equipe com a data em que quer a resposta.' }
    : { motivo: 'Sua conta ainda não está ligada a nenhuma operação.',
      acao: 'Fale com a equipe da Trino para ligar a sua conta às operações do seu contrato.' });
  return (
    <div data-tela-pronta="portal-cobrancas">
      <Migalhas itens={[[OPERACOES, INICIO], ['Cobranças', null]]} />
      <RecadosDoEnvio />{aviso}
      <h1 className="fc-titulo">Cobranças</h1>
      <p className="fc-sub">Peça algo à coordenação da operação e escolha até quando quer a resposta (no mínimo 24 horas). Quando ela responder, você confirma que ficou bom ou reabre.</p>
      <AbasDasCobrancas abas={dados.abas} ativa="cobrancas" />

      {dados.locais.length > 0 && (
        <details className="fc-cartao mb-3" open={dados.abrir_aberto}>
          <summary className="fw-bold">Abrir uma cobrança</summary>
          <form method="post" className="mt-3" onSubmit={submeter(`${API}/cobrancas`)}>
            <div className="row g-2">
              <div className="col-md-6"><label className="form-label small fw-semibold" htmlFor="cloc">Operação</label>
                <select className="form-select" id="cloc" name="client_id" required defaultValue={dados.local_escolhido != null && dados.locais.some((l) => l.id === dados.local_escolhido) ? String(dados.local_escolhido) : (dados.locais.length > 1 ? '' : String(dados.locais[0].id))}>
                  {dados.locais.length > 1 && <option value="">Escolha</option>}
                  {dados.locais.map((l) => <option value={l.id} key={l.id}>{l.nome}</option>)}
                </select></div>
              <div className="col-md-6"><label className="form-label small fw-semibold" htmlFor="cprazo">Quero a resposta até</label>
                <input className="form-control" id="cprazo" name="prazo" type="date" min={dados.minimo} required />
                <div className="form-text">A partir de {dados.minimo_br}.</div></div>
              <div className="col-12"><label className="form-label small fw-semibold" htmlFor="ctit">Assunto</label>
                <input className="form-control" id="ctit" name="titulo" maxLength={200} required placeholder="Ex.: Limpeza do banheiro do 2º andar" /></div>
              <div className="col-12"><label className="form-label small fw-semibold" htmlFor="ctex">O que precisa ser feito</label>
                <textarea className="form-control" id="ctex" name="texto" rows={4} maxLength={4000} required></textarea></div>
            </div>
            <button className="btn btn-primary fw-bold mt-3" type="submit" disabled={ocupado || previa}>Enviar à coordenação</button>
            <NadaEEnviado />
          </form>
        </details>
      )}

      <BuscaDeCobrancas id="busca-cobranca" lista={lista} total={dados.cobrancas.length} />
      <div className="fc-cartao p-0">
        {lista.buscando && !lista.achados.length && <SemResultado busca={lista.busca} dica={DICA_DA_COBRANCA} limpar={() => lista.setBusca('')} />}
        {dados.cobrancas.length
          ? lista.achados.map((c) => <LinhaDaCobranca c={c} borda="border-bottom" key={c.id} />)
          : <ListaVazia vazio={vazio} />}
      </div>
    </div>
  );
}

export function CobrancaDoPortal({ dados }: { dados: DadosDaCobranca }) {
  const { submeter, ocupado, aviso } = useFormulario();
  const previa = usePrevia();
  const agir = (acao: string) => submeter(`${API}/cobrancas/${dados.id}/${acao}`);
  return (
    <div data-tela-pronta="portal-cobranca">
      <Migalhas itens={[['Cobranças', dados.links.cobrancas], [dados.numero, null]]} />
      <RecadosDoEnvio />{aviso}
      <h1 className="fc-titulo">{dados.numero}{SEPARADOR}{dados.titulo}</h1>
      <p className="fc-sub">{dados.local}{SEPARADOR}<SeloDaCobranca s={dados.situacao} />{SEPARADOR}prazo {dados.prazo}</p>
      {/* Quem resolve (a função, sem o nome), a previsão e o próximo passo. */}
      {dados.acompanhamento && (
        <div className="fc-cartao fc-estreito mb-3"><LinhasDoAcompanhamento dados={dados.acompanhamento} /></div>
      )}

      {dados.respondida ? (
        <div className="row g-3">
          <div className="col-md-6"><div className="fc-cartao h-100">
            <h2 className="h6 fw-bold">Ficou bom?</h2>
            <form method="post" onSubmit={agir('confirmar')}>
              <label className="form-label small" htmlFor="ctex">Comentário (opcional)</label>
              <textarea className="form-control mb-2" id="ctex" name="texto" rows={2} maxLength={4000}></textarea>
              <button className="btn btn-success fw-bold" type="submit" disabled={ocupado || previa}>Confirmar e encerrar</button>
              <NadaEEnviado />
            </form>
          </div></div>
          <div className="col-md-6"><div className="fc-cartao h-100">
            <h2 className="h6 fw-bold">Ainda não ficou bom</h2>
            <form method="post" onSubmit={agir('reabrir')}>
              <label className="form-label small" htmlFor="rtex">O que falta</label>
              <textarea className="form-control mb-2" id="rtex" name="texto" rows={2} maxLength={4000} required></textarea>
              <label className="form-label small" htmlFor="rprazo">Novo prazo (a partir de {dados.minimo_br})</label>
              <input className="form-control mb-2" id="rprazo" name="prazo" type="date" min={dados.minimo} required />
              <button className="btn btn-outline-danger fw-bold" type="submit" disabled={ocupado || previa}>Reabrir</button>
              <NadaEEnviado />
            </form>
          </div></div>
        </div>
      ) : dados.aberta ? (
        // Sem ninguém da equipe ligado à operação para responder, a tela diz
        // a verdade: está registrada e a administração foi avisada — não
        // promete uma resposta que hoje ninguém recebe o aviso para dar.
        dados.sem_quem_responda ? (
          <div className="alert alert-warning" role="alert" data-testid="sem-quem-responda">
            <strong>Sua cobrança está registrada, mas ainda não há uma pessoa da equipe ligada a esta operação para responder.</strong>{' '}
            A administração da Trino foi avisada e vai acionar a equipe responsável.
          </div>
        ) : !dados.acompanhamento ? (
          // Com o acompanhamento, o "Próximo passo" acima já diz até quando a
          // equipe responde — ou que a resposta atrasou.
          <div className="alert alert-info">A coordenação da operação foi avisada e responde até {dados.prazo}.</div>
        ) : null
      ) : null}
      <Trilha eventos={dados.eventos} />
    </div>
  );
}
