// As telas dos relatórios do cliente na gestão (Fase 4c; as antigas são
// templates/relatorios/inicio.html, cliente.html e o corpo de
// _relatorio.html, com os mesmos textos, campos e classes). Os envios vão ao
// mesmo caminho da antiga abaixo de /api/v1 e chamam a mesma ação
// (relatorios.telas.acao_agir). O PDF, o Excel e as fotos continuam servidos
// pelo servidor (só links); o portal do cliente continua o antigo.
import { useState } from 'react';
import { CampoBusca, SemResultado, useBusca } from '../Busca';
import { Confirmacao, Ir, Migalhas, RecadosDoEnvio, useFormulario } from '../cadastros/comum';
import { juntar } from '../nomes';
import { Seta } from '../paineis/Painel';
import { SEM_DADOS, ouSemDados, plural } from '../textos';
import type { CorpoDoRelatorio, DadosDaPrevia, DadosDoInicio, DadosDoRelatorio, PeriodoDoMes } from './tipos';

const API = '/api/v1/relatorios';

/** A situação do mês: "Mês fechado" SÓ quando fechou; o mês em aberto diz
 *  até que dia os números vão ("parcial até hoje (27/12)"). */
export function SeloDoPeriodo({ periodo }: { periodo?: PeriodoDoMes | null }) {
  if (!periodo) return null;
  return (
    <span className={`badge ${periodo.situacao === 'fechado' ? 'text-bg-secondary' : 'text-bg-warning'}`} data-testid="periodo-do-mes" title={periodo.texto}>
      {periodo.rotulo}
    </span>
  );
}

/** O selo da operação de teste ou de estresse: fora dos indicadores. */
function SeloDeTeste({ rotulo }: { rotulo?: string | null }) {
  return rotulo ? <span className="badge text-bg-info" data-testid="de-teste">{rotulo}</span> : null;
}

// ── Início: um por operação e por mês ─────────────────────────────────────

export function InicioDosRelatorios({ dados }: { dados: DadosDoInicio }) {
  const futuro = dados.periodo?.situacao === 'futuro';
  const { busca, setBusca, achados, buscando } = useBusca(dados.locais, (l) => [l.nome, l.cliente, l.contrato]);
  return (
    <div data-tela-pronta="relatorios">
      <RecadosDoEnvio />
      <div className="fc-ola"><div>
        <h1 className="fc-titulo">Relatório do cliente</h1>
        <p className="fc-sub mb-0">Um por operação e por mês: a nota, as rotinas feitas, os chamados, o que foi corrigido e as fotos. Confira, troque as fotos se quiser e libere — o cliente vê no portal e baixa em PDF.</p>
      </div></div>
      <div className="d-flex flex-wrap align-items-center gap-2 mb-3">
        <Ir className="btn btn-outline-secondary" href={dados.links.anterior} aria-label="Mês anterior"><i className="bi bi-chevron-left"></i></Ir>
        <span className="fw-bold">{dados.nome_do_mes}</span>
        <SeloDoPeriodo periodo={dados.periodo} />
        {/* Depois do mês de hoje não há relatório: o botão fica apagado. */}
        {dados.links.seguinte
          ? <Ir className="btn btn-outline-secondary" href={dados.links.seguinte} aria-label="Mês seguinte"><i className="bi bi-chevron-right"></i></Ir>
          : <button type="button" className="btn btn-outline-secondary" disabled aria-label="Mês seguinte (ainda não começou)" title="O mês seguinte ainda não começou"><i className="bi bi-chevron-right"></i></button>}
        {/* O cumprimento do SLA dos avisos do QR, por cliente e categoria. */}
        <Ir className="btn btn-outline-primary ms-auto" href="/novo/relatorios/sla"><i className="bi bi-stopwatch" aria-hidden="true"></i> SLA dos avisos pelo QR</Ir>
      </div>
      {/* A tela abre no mês ATUAL (teste 360-3). Ele ainda não pode ser
          liberado: a tela diz isso e leva ao mês que fechou. */}
      {dados.em_andamento && !futuro && (
        <p className="small text-muted mb-3" data-testid="mes-em-andamento">
          Este mês ainda não fechou: os números mudam até o fim dele e a liberação para o cliente abre no dia 1º do mês seguinte. Até lá, cada operação mostra a prévia.{' '}
          <Ir href={dados.links.anterior}>Ver {dados.nome_do_anterior ? dados.nome_do_anterior : 'o mês anterior'}, que já fechou</Ir>
        </p>
      )}
      {futuro ? (
        // O mês que ainda não começou não tem número nenhum: a tela diz isso,
        // em vez de uma lista com cara de resultado.
        <div className="fc-cartao fc-vazio" data-testid="mes-futuro">
          {dados.periodo?.texto} <Ir href={dados.links.anterior}>Ver {dados.nome_do_anterior ? dados.nome_do_anterior : 'o mês anterior'}</Ir>
        </div>
      ) : (
        <>
          <CampoBusca id="busca-relatorio" rotulo="Buscar operação" dica="Nome da operação, do cliente ou do contrato" busca={busca} aoMudar={setBusca}
            achados={achados.length} total={dados.locais.length} um="operação" varios="operações" />
          <div className="fc-cartao p-0">
            {achados.length ? achados.map((l) => (
              <Ir className="fc-fila-item" href={l.url} key={l.id}>
                <span className={`badge ${l.liberado ? 'text-bg-success' : 'text-bg-light'}`}>{l.liberado ? 'Liberado' : 'Não liberado'}</span>
                {/* Cliente › Contrato na linha de cima, a operação embaixo — sem repetir nome. */}
                <span className="fc-fila-tit"><span className="small text-muted">{juntar(l.cliente, l.contrato)}</span>{l.nome} <SeloDeTeste rotulo={l.de_teste} /></span>
                <span className="small text-muted fc-fila-local">{l.liberado && `em ${l.liberado_em}`}</span>
                <i className="bi bi-chevron-right" aria-hidden="true"></i>
              </Ir>
            )) : buscando
              ? <SemResultado busca={busca} dica="o nome da operação, do cliente ou do contrato" limpar={() => setBusca('')} />
              : <div className="fc-vazio" data-testid="relatorios-vazio">Nenhuma operação na sua carteira, por isso não há relatório para mostrar. Peça a um administrador para ligar você às operações em Pessoas e acessos.</div>}
          </div>
        </>
      )}
    </div>
  );
}

// ── O corpo do relatório (o mesmo da tela da gestão e do portal) ──────────

export function CorpoDoRelatorioDoMes({ c, recado }: { c: CorpoDoRelatorio; recado: string }) {
  const ch = c.chamados;
  const colunasDasRotinas = (c.rotinas_em_aberto ? 8 : 6) + (c.rotinas_colunas?.do_mes ? 1 : 0);
  const agenda = c.rotinas_colunas?.agenda ?? 'Previstas';
  return (
    <>
      {/* O topo: Cliente › Contrato › Operação, cada nível com o nome dele, e
          a situação do mês ("Mês fechado" só quando fechou). */}
      {(c.cabecalho?.length || c.periodo || c.de_teste) && (
        <section className="fc-cartao mb-3" aria-label="De quem é o relatório e de que período" data-testid="cabecalho-do-relatorio">
          {!!c.cabecalho?.length && (
            <dl className="row small mb-2">{c.cabecalho.map(([rotulo, nome]) => (
              <div className="d-flex flex-wrap gap-2" key={rotulo}><dt className="fw-semibold">{rotulo}</dt><dd className="mb-0">{nome}</dd></div>
            ))}</dl>
          )}
          <div className="d-flex flex-wrap gap-2 align-items-center">
            <SeloDoPeriodo periodo={c.periodo} /><SeloDeTeste rotulo={c.de_teste} />
            {c.periodo && <span className="small text-muted">{c.periodo.texto}</span>}
          </div>
        </section>
      )}
      <section className="fc-cartao mb-3" aria-labelledby="r-nota">
        <h2 className="h6 fw-bold" id="r-nota">Nota do mês</h2>
        <div className="fc-rel-nota">
          <div className="fc-rel-grande">
            {/* Sem nota não é "sem movimento" (teste de estresse): com tarefa a
                vencer ou chamado em aberto, a tela diz que o mês está em
                andamento e o que há nele. */}
            {c.nota ? <span className={`badge fc-nota fc-nota-${c.nota.faixa} fs-4`}>{c.nota.texto}</span>
              : <span className="text-muted" data-testid="sem-nota">{c.sem_nota ? c.sem_nota.texto : `${SEM_DADOS}: sem movimento no mês`}</span>}
            {/* A variação só tem seta quando os dois meses têm nota. */}
            <div className="small text-muted mt-1" data-testid="variacao"><Seta sentido={c.variacao_sentido ?? null} /> {c.variacao}</div>
          </div>
          {c.indicadores.map((i) => (
            <div className="fc-rel-ind" key={i.chave}><div className="small text-muted">{i.rotulo}</div><div className={i.pct === SEM_DADOS ? 'fw-semibold text-muted' : 'fs-5 fw-bold'}>{ouSemDados(i.pct)}</div><div className="small text-muted">{i.base}</div></div>
          ))}
        </div>
        {!c.nota && c.sem_nota?.detalhe && <p className="small text-muted mb-0 mt-2" data-testid="sem-nota-detalhe">{c.sem_nota.detalhe}</p>}
      </section>
      {c.andamento && (
        <section className="fc-cartao mb-3" aria-labelledby="r-andamento" data-testid="mes-em-andamento">
          <h2 className="h6 fw-bold d-flex flex-wrap gap-2 align-items-center" id="r-andamento">Mês em andamento <span className="badge text-bg-light fw-normal">parcial até {c.andamento.apurado_ate}</span></h2>
          {c.andamento.frases.map((frase, n) => <p className={`small ${n === c.andamento!.frases.length - 1 ? 'mb-0' : 'mb-1'}`} key={n}>{frase}</p>)}
        </section>
      )}
      {recado && <section className="fc-cartao mb-3 fc-rel-recado"><h2 className="h6 fw-bold">Recado da coordenação</h2><p className="mb-0 fc-texto-livre">{recado}</p></section>}

      <section className="fc-cartao p-0 mb-3" aria-labelledby="r-rot">
        <h2 className="h6 fw-bold px-3 pt-3" id="r-rot">Rotinas por ambiente</h2>
        {/* No celular cada ambiente vira um cartão, com o rótulo de cada número. */}
        <div className="table-responsive"><table className="table table-sm mb-0 align-middle tab-cartao">
          <thead><tr><th scope="col">Ambiente</th>
            {/* Mês em andamento (teste de estresse 3): o previsto para o mês
                inteiro, separado do que já está na agenda. */}
            {c.rotinas_colunas?.do_mes && <th scope="col" className="text-end">Previstas no mês</th>}
            <th scope="col" className="text-end">{agenda}</th><th scope="col" className="text-end">No prazo</th><th scope="col" className="text-end">Com atraso</th><th scope="col" className="text-end">Não feitas</th>
            {/* As tarefas em aberto, separadas (teste de estresse): a vencida
                conta contra a aderência; a que ainda vai vencer, não. */}
            {c.rotinas_em_aberto && <><th scope="col" className="text-end">Vencidas em aberto</th><th scope="col" className="text-end">A vencer</th></>}
            <th scope="col" className="text-end">Aderência</th></tr></thead>
          <tbody>{c.rotinas.length ? c.rotinas.map((r) => (
            <tr key={r.ambiente}><td className="small fw-semibold" data-rot="Ambiente">{r.ambiente}</td>
              {c.rotinas_colunas?.do_mes && <td className="text-end fw-semibold" data-rot="Previstas no mês">{r.previstas_no_mes ?? r.previstas}</td>}
              <td className="text-end" data-rot={agenda}>{r.previstas}</td><td className="text-end" data-rot="No prazo">{r.no_prazo}</td><td className="text-end" data-rot="Com atraso">{r.com_atraso}</td><td className="text-end" data-rot="Não feitas">{r.nao_feitas}</td>
              {c.rotinas_em_aberto && <><td className="text-end" data-rot="Vencidas em aberto">{r.vencidas ?? 0}</td><td className="text-end text-muted" data-rot="A vencer">{r.a_vencer ?? 0}</td></>}
              {/* Sem tarefa apurada a aderência é "Sem dados" (não 0%). */}
              <td className="text-end fw-semibold" data-rot="Aderência">{ouSemDados(r.pct)}</td></tr>
          )) : <tr><td colSpan={colunasDasRotinas} className="fc-vazio" data-rot="">Nenhuma rotina programada no mês: nada a medir. As rotinas aparecem aqui quando a operação tiver rota com tarefas no mês.</td></tr>}</tbody>
        </table></div>
        {c.rotinas.length > 0 && c.rotinas_colunas?.nota && <p className="small text-muted px-3 pt-2 mb-0" data-testid="rotinas-do-mes">{c.rotinas_colunas.nota}</p>}
        {c.rotinas_em_aberto && c.rotinas.length > 0 && c.rotinas_nota && <p className="small text-muted px-3 py-2 mb-0" data-testid="rotinas-nota">{c.rotinas_nota}</p>}
      </section>

      <section className="fc-cartao mb-3" aria-labelledby="r-ch">
        <h2 className="h6 fw-bold" id="r-ch">Chamados</h2>
        {/* Cada número com a base dele; sem base é "Sem dados" (não 0%). */}
        <div className="d-flex flex-wrap gap-3 mb-2 small" data-testid="numeros-dos-chamados">
          <span><b className="fs-5">{ch.abertos}</b> {ch.abertos === 1 ? 'aberto no mês' : 'abertos no mês'}</span>
          <span><b className="fs-5">{ch.resolvidos}</b> {ch.resolvidos === 1 ? 'resolvido' : 'resolvidos'}</span>
          <span><b className={ch.pct_no_prazo === SEM_DADOS ? 'text-muted' : 'fs-5'}>{ouSemDados(ch.pct_no_prazo)}</b> no prazo</span>
          <span><b className={ch.tempo_medio === SEM_DADOS ? 'text-muted' : 'fs-5'}>{ouSemDados(ch.tempo_medio)}</b> tempo médio de solução</span>
          <span><b className="fs-5">{ch.pendentes_no_fim}</b> em aberto {c.periodo && c.periodo.situacao !== 'fechado' ? 'até agora' : 'no fim do mês'}</span>
        </div>
        {ch.resumo && <p className="small mb-1" data-testid="resumo-dos-chamados">{ch.resumo}</p>}
        {/* O que os números medem (uma definição só, escrita na tela). */}
        {!!ch.notas?.length && <ul className="small text-muted mb-2" data-testid="notas-dos-chamados">{ch.notas.map((n) => <li key={n}>{n}</li>)}</ul>}
        {ch.lista.length > 0 ? (
          <>
            <div className="table-responsive"><table className="table table-sm mb-0 small tab-cartao">
              <thead><tr><th scope="col">Nº</th><th scope="col">Assunto</th><th scope="col">Tipo</th><th scope="col">Aberto</th><th scope="col">Resolvido</th><th scope="col">Situação</th></tr></thead>
              <tbody>{ch.lista.map((x) => (
                <tr key={x.numero}>
                  <td data-rot="Nº">{x.numero}</td><td data-rot="Assunto">{x.titulo}</td><td data-rot="Tipo">{x.categoria}</td>
                  <td data-rot="Aberto"><span>{x.aberto_em}{x.de_antes && <span className="text-muted"> (antes do mês)</span>}</span></td>
                  <td data-rot="Resolvido">{x.resolvido_em}</td><td data-rot="Situação">{x.situacao}</td>
                </tr>
              ))}</tbody>
            </table></div>
            {ch.lista_cortada && !ch.notas?.length && <p className="small text-muted mb-0 mt-1">A lista mostra os primeiros chamados; o Excel traz os mesmos números.</p>}
          </>
        ) : <p className="small text-muted mb-0">Nenhum chamado aberto nem resolvido no mês.</p>}
      </section>

      <div className="row g-3 mb-3">
        <div className="col-md-6"><section className="fc-cartao h-100"><h2 className="h6 fw-bold">O que não estava conforme</h2>
          <p className="small mb-1" data-testid="resumo-das-ncs">{c.ncs.resumo ?? `${plural(c.ncs.total, 'item não conforme', 'itens não conformes')} nos checklists; ${plural(c.ncs.corrigidas, 'já corrigido por chamado', 'já corrigidos por chamado')}.`}</p>
          {c.ncs.itens.length > 0 && <ol className="small mb-0">{c.ncs.itens.map(([item, vezes]) => <li key={item}>{item} <span className="text-muted">({vezes}×)</span></li>)}</ol>}
        </section></div>
        <div className="col-md-6"><section className="fc-cartao h-100"><h2 className="h6 fw-bold">Avisos pelo QR, visitas e cobranças</h2>
          {/* As mesmas frases do PDF e do Excel: sem "0 de 0", sem "(s)". */}
          <ul className="small mb-0" data-testid="linhas-do-mes">
            {c.linhas_do_mes
              ? c.linhas_do_mes.map(([oQue, frase]) => <li key={oQue}><b>{oQue}:</b> {frase}</li>)
              : <>
                <li><b>Avisos pelo QR:</b> {c.ocorrencias.total ? `${plural(c.ocorrencias.total, 'recebido', 'recebidos')}, ${plural(c.ocorrencias.resolvidas, 'resolvido', 'resolvidos')}, ${ouSemDados(c.ocorrencias.pct_no_prazo)} no prazo, tempo médio ${ouSemDados(c.ocorrencias.tempo_medio)}` : 'Nenhum aviso recebido no mês.'}</li>
                <li><b>Visitas de supervisão:</b> {c.visitas.programadas ? `${plural(c.visitas.feitas, 'feita', 'feitas')} de ${plural(c.visitas.programadas, 'prevista', 'previstas')}; ${c.visitas.conformes} sem item não conforme` : 'Nenhuma visita prevista no mês.'}</li>
                <li><b>Cobranças do cliente:</b> {c.cobrancas.abertas ? `${plural(c.cobrancas.abertas, 'aberta', 'abertas')}, ${plural(c.cobrancas.respondidas, 'respondida', 'respondidas')} (${c.cobrancas.no_prazo} no prazo), ${plural(c.cobrancas.encerradas, 'encerrada', 'encerradas')}` : 'Nenhuma cobrança aberta no mês.'}</li>
              </>}
          </ul>
        </section></div>
      </div>

      {c.elogios && (
        <section className="fc-cartao mb-3" aria-labelledby="r-elogios">
          <h2 className="h6 fw-bold" id="r-elogios">Elogios do público</h2>
          {c.elogios.total ? (
            <>
              <p className="small mb-2" data-testid="resumo-dos-elogios"><span className="fc-nota-estrelas"><i className="bi bi-star-fill" aria-hidden="true"></i> {c.elogios.media} de 5</span> em {plural(c.elogios.total, 'avaliação', 'avaliações')} pelo QR dos pontos no mês.</p>
              {c.elogios.comentarios.length > 0 && <ul className="small mb-0">{c.elogios.comentarios.map((x, n) => (
                <li key={n}>"{x.texto}" <span className="text-muted">({juntar(`${x.nota} ${x.estrelas}`, x.onde, x.quando)})</span></li>
              ))}</ul>}
            </>
            // Sem avaliação não há média: "Sem dados" (a média de ninguém não é zero).
          ) : <p className="small text-muted mb-0" data-testid="resumo-dos-elogios">{c.elogios.resumo ?? `Média de estrelas: ${SEM_DADOS} — nenhuma avaliação pelo QR no mês.`}</p>}
          {/* Teste 360-2: os pedidos de limpeza que o público fez pelo mesmo QR. */}
          {c.elogios.pedidos_limpeza && (
            <p className="small mb-0 mt-2" data-testid="pedidos-limpeza">
              <i className="bi bi-droplet" aria-hidden="true"></i>{' '}
              {c.elogios.pedidos_limpeza_resumo
                ? c.elogios.pedidos_limpeza_resumo
                : c.elogios.pedidos_limpeza.total
                  ? <><strong>Pedidos de limpeza pelo QR:</strong> {c.elogios.pedidos_limpeza.total} no mês — {plural(c.elogios.pedidos_limpeza.concluidos, 'concluído pela equipe', 'concluídos pela equipe')} e {c.elogios.pedidos_limpeza.abertos} em aberto. Tempo médio até concluir: {ouSemDados(c.elogios.pedidos_limpeza.tempo_medio)}.</>
                  : <><strong>Pedidos de limpeza pelo QR:</strong> nenhum no mês.</>}
            </p>
          )}
        </section>
      )}

      <section className="fc-cartao mb-3" aria-labelledby="r-fotos">
        {/* O número ao lado é a contagem das fotos que estão aqui embaixo. */}
        <h2 className="h6 fw-bold" id="r-fotos">Fotos do mês{c.fotos.length > 0 && <>{' '}<span className="small text-muted fw-normal" data-testid="fotos-total">({plural(c.fotos.length, 'foto', 'fotos')})</span></>}</h2>
        {c.fotos.length ? (
          <div className="fc-rel-fotos">{c.fotos.map((f) => (
            <figure className="m-0" key={f.ref}><a href={f.url} target="_blank" rel="noopener"><img src={f.url} alt={f.legenda} loading="lazy" /></a><figcaption className="small text-muted">{f.legenda}</figcaption></figure>
          ))}</div>
        ) : <p className="small text-muted mb-0">Nenhuma foto no relatório deste mês: nenhuma foi tirada nos checklists, chamados ou visitas, ou nenhuma foi escolhida.</p>}
      </section>
    </>
  );
}

// ── O relatório do mês na gestão ──────────────────────────────────────────

/** A PRÉVIA do relatório como o cliente vê (teste 360, 26/12/2026): a mesma
 * página do portal (o título, o recado e o corpo), dentro de uma moldura que
 * diz com todas as letras que é prévia. Só leitura: nada é liberado aqui. */
export function PreviaDoRelatorio({ dados }: { dados: DadosDaPrevia }) {
  const p = dados.previa;
  const liberada = p.versao === 'liberada';
  return (
    <div data-tela-pronta="relatorio-previa">
      <Migalhas itens={[['Relatórios', '/novo/relatorios'], [dados.local.nome, dados.links.relatorio], ['Prévia', null]]} />
      <section className="fc-previa-faixa mb-3" role="note" aria-labelledby="previa-tit">
        <div>
          <h1 className="h5 fw-bold mb-1" id="previa-tit"><i className="bi bi-eye" aria-hidden="true"></i> PRÉVIA: como o cliente vê</h1>
          <p className="mb-1">
            {liberada
              ? <>Esta é a versão que <strong>o cliente tem hoje no portal</strong>, liberada em {p.liberado_em}.</>
              : p.liberado
                ? <>Assim o relatório <strong>ficaria se fosse liberado de novo agora</strong>. O cliente continua vendo a versão liberada em {p.liberado_em}.</>
                : <>Assim o cliente <strong>veria</strong> o relatório se ele fosse liberado agora. <strong>Ele ainda não foi liberado</strong>: o cliente não vê nada deste mês.</>}
          </p>
          <p className="small mb-0">Abrir esta prévia <strong>não libera nem muda nada</strong>: só a equipe vê esta página.
            {!p.mes_fechado && ' O mês ainda está em andamento: os números mudam até o fim dele, e a liberação real só abre no dia 1º do mês seguinte.'}
            {' '}A liberação de verdade fica na tela do relatório, no botão "Liberar para o cliente".</p>
        </div>
        <div className="d-flex flex-wrap gap-2 mt-2">
          <Ir className="btn btn-dark btn-sm fw-bold" href={dados.links.relatorio}><i className="bi bi-arrow-left" aria-hidden="true"></i> Voltar ao relatório</Ir>
          {p.liberado && (liberada
            ? <Ir className="btn btn-outline-dark btn-sm" href={dados.links.atual}>Ver como ficaria com os números de agora</Ir>
            : <Ir className="btn btn-outline-dark btn-sm" href={dados.links.liberada}>Ver a versão que o cliente tem hoje</Ir>)}
        </div>
      </section>

      <div className="fc-previa-moldura" aria-label="O que o cliente vê">
        <div className="fc-ola"><div>
          <h2 className="fc-titulo">{dados.local.nome}</h2>
          <p className="fc-sub mb-0">{dados.nome_do_mes}</p>
        </div>
        <div className="d-flex flex-wrap gap-2">
          <a className="btn btn-primary" href={dados.links.pdf}><i className="bi bi-file-earmark-pdf" aria-hidden="true"></i> Baixar PDF</a>
          <a className="btn btn-outline-primary" href={dados.links.xlsx}><i className="bi bi-file-earmark-spreadsheet" aria-hidden="true"></i> Excel</a>
        </div></div>
        <CorpoDoRelatorioDoMes c={dados.corpo} recado={dados.recado} />
      </div>
    </div>
  );
}

/** A pergunta da liberação REAL (teste 360): diz quem passa a ver, o quê e
 * que não é prévia nem teste. */
export function perguntaDaLiberacao(dados: DadosDoRelatorio): string {
  return `LIBERAÇÃO REAL — não é prévia nem teste.\n\n${dados.cliente || 'O cliente'} passa a ver no portal o relatório de ${dados.nome_do_mes} da operação ${dados.local.nome}, com os números, as fotos e o recado de agora. A versão fica congelada como está.\n\nLiberar para o cliente?`;
}

/** A pergunta antes de tirar o relatório do cliente: a versão que ele tinha
 *  é descartada, e isso não se desfaz. */
export function perguntaDaRetirada(dados: DadosDoRelatorio): string {
  return `${dados.cliente || 'O cliente'} deixa de ver no portal o relatório de ${dados.nome_do_mes} da operação ${dados.local.nome}. A versão que ele tinha é descartada: se liberar de novo, vão os números de agora.\n\nRetirar do cliente?`;
}

export function RelatorioDoCliente({ dados }: { dados: DadosDoRelatorio }) {
  const { submeter, mandar, ocupado, aviso } = useFormulario();
  const loc = dados.local;
  const caminho = (acao: string) => `${API}/cliente/${loc.id}/${dados.mes}/${acao}`;
  const agir = (acao: string) => submeter(caminho(acao));
  // Liberar e retirar mudam o que o cliente vê: a confirmação aparece na
  // própria tela. (A janela do navegador pode ser suprimida — no aplicativo
  // instalado, por exemplo —, e o botão parecia não fazer nada.) A prévia não
  // passa por aqui.
  const [pedindo, setPedindo] = useState<'' | 'liberar' | 'recolher'>('');
  const pedir = (acao: 'liberar' | 'recolher') => () => setPedindo(acao);
  const confirmacao = (sim: string, pergunta: string) => (
    <Confirmacao pergunta={<span className="d-block fc-texto-livre">{pergunta}</span>} sim={sim} ocupado={ocupado}
      aoConfirmar={() => mandar(caminho(pedindo), new FormData())} aoCancelar={() => setPedindo('')} />
  );
  const e = dados.escolha;
  return (
    <div data-tela-pronta="relatorio-cliente">
      <Migalhas itens={[['Relatórios', dados.links.inicio], [loc.nome, null]]} />
      <RecadosDoEnvio />{aviso}
      <div className="fc-ola"><div>
        <h1 className="fc-titulo">{loc.nome}</h1>
        {/* (O cliente e o contrato estão no cabeçalho do relatório, abaixo.) */}
        <p className="fc-sub mb-0 d-flex flex-wrap gap-2 align-items-center"><span>{dados.nome_do_mes}</span>
          {dados.liberado_em
            ? <span className="badge text-bg-success">Liberado ao cliente em {dados.liberado_em}</span>
            : <span className="badge text-bg-light">Ainda não liberado ao cliente</span>}</p>
      </div>
      <div className="d-flex flex-wrap gap-2">
        <Ir className="btn btn-outline-dark fw-semibold" href={dados.links.previa}><i className="bi bi-eye" aria-hidden="true"></i> Ver como o cliente vê (prévia)</Ir>
        <a className="btn btn-outline-primary" href={dados.links.pdf}><i className="bi bi-file-earmark-pdf" aria-hidden="true"></i> PDF</a>
        <a className="btn btn-outline-primary" href={dados.links.xlsx}><i className="bi bi-file-earmark-spreadsheet" aria-hidden="true"></i> Excel</a>
      </div></div>

      {dados.pode_gerir && (
        <section className="fc-cartao mb-3 fc-rel-gestao" aria-labelledby="r-ges">
          <h2 className="h6 fw-bold" id="r-ges">Antes de liberar</h2>
          <ol className="small mb-2"><li>Confira os números abaixo.</li><li>Troque as fotos, se quiser (a amostra automática já vem escolhida).</li><li>Deixe um recado, se quiser.</li><li>Veja a <Ir href={dados.links.previa}>prévia como o cliente vê</Ir>: ela não libera nada.</li><li>Libere: o cliente passa a ver no portal.</li></ol>
          <form method="post" className="mb-2" onSubmit={agir('recado')}>
            <label className="form-label small fw-semibold" htmlFor="recado">Recado ao cliente (opcional)</label>
            <textarea className="form-control mb-2" id="recado" name="recado" rows={2} maxLength={1500} defaultValue={dados.recado} placeholder="Ex.: Em setembro reforçamos a limpeza do 2º andar por causa do evento."></textarea>
            <button className="btn btn-sm btn-outline-primary" type="submit" disabled={ocupado}>Salvar recado</button>
          </form>
          <h3 className="h6 fw-bold mt-3 mb-1" id="r-lib"><i className="bi bi-send-check" aria-hidden="true"></i> Liberação real</h3>
          <p className="small mb-2">Liberar é de verdade: o cliente passa a ver este relatório no portal e a versão fica congelada. Para só conferir como fica, use a <Ir href={dados.links.previa}>prévia</Ir> — ela não libera nada.</p>
          {dados.mes_fechado ? (
            <div className="d-flex flex-wrap gap-2">
              {dados.liberado_em ? (
                <>
                  {dados.mudou.length > 0 && (
                    <>
                      <div className="alert alert-warning small w-100 mb-0">
                        <strong>Os números mudaram depois da liberação.</strong> O cliente continua vendo a versão de {dados.liberado_em}.
                        <ul className="mb-1">{dados.mudou.map(([oQue, antes, agora]) => <li key={oQue}>{oQue}: {antes} → {agora}</li>)}</ul>
                        Se a correção deve chegar ao cliente, libere de novo.
                      </div>
                      {pedindo !== 'liberar' && <button className="btn btn-primary fw-bold" type="button" disabled={ocupado} onClick={pedir('liberar')}><i className="bi bi-send-check" aria-hidden="true"></i> Liberar a versão atual</button>}
                    </>
                  )}
                  {pedindo !== 'recolher' && <button className="btn btn-outline-danger" type="button" disabled={ocupado} onClick={pedir('recolher')}>Retirar do cliente</button>}
                </>
              ) : (
                pedindo !== 'liberar' && <button className="btn btn-primary fw-bold" type="button" disabled={ocupado} onClick={pedir('liberar')}><i className="bi bi-send-check" aria-hidden="true"></i> Liberar para o cliente</button>
              )}
              {pedindo === 'liberar' && confirmacao('Sim, liberar para o cliente', perguntaDaLiberacao(dados))}
              {pedindo === 'recolher' && confirmacao('Sim, retirar do cliente', perguntaDaRetirada(dados))}
            </div>
          ) : <p className="small text-muted mb-0">O mês ainda não acabou: a liberação abre no dia 1º do mês seguinte. Até lá, a prévia mostra como o cliente veria.</p>}
          {/* O estado de agora, para quem volta à tela depois. */}
          {dados.liberacao && (
            <div className="mt-2" data-testid="liberacao">
              {dados.liberacao.impedimentos.length > 0 ? (
                <p className="small fw-bold mb-1"><i className="bi bi-exclamation-triangle-fill text-warning" aria-hidden="true"></i> Liberado, mas o cliente ainda não consegue ver.</p>
              ) : null}
              <p className="small mb-1">{dados.liberacao.impedimentos.length === 0 && <i className="bi bi-check-circle-fill text-success" aria-hidden="true"></i>} {dados.liberacao.texto}</p>
              {dados.liberacao.impedimentos.map((motivo) => <p className="alert alert-warning small mb-1" key={motivo}>{motivo}</p>)}
            </div>
          )}
        </section>
      )}

      <CorpoDoRelatorioDoMes c={dados.corpo} recado={dados.recado} />

      {e && e.todas.length > 0 && (
        <section className="fc-cartao mb-3" aria-labelledby="r-esc">
          <h2 className="h6 fw-bold" id="r-esc">Escolher as fotos ({plural(e.todas.length, 'foto', 'fotos')} no mês; o relatório leva até {e.fotos_max})</h2>
          <p className="small text-muted">{e.automatica ? 'Hoje vale a amostra automática.' : 'Hoje valem as fotos escolhidas pela gestão.'} Marque as que vão no relatório.</p>
          <form method="post" onSubmit={agir('fotos')}>
            <div className="fc-rel-escolha">
              {e.todas.map((f) => (
                <label className="fc-rel-opcao" key={f.ref}><input className="form-check-input" type="checkbox" name="foto" value={f.ref} defaultChecked={f.escolhida} />
                  <img src={f.url} alt="" loading="lazy" /><span className="small">{f.legenda}</span></label>
              ))}
            </div>
            <div className="d-flex flex-wrap gap-2 mt-2">
              <button className="btn btn-primary" type="submit" disabled={ocupado}>Salvar as fotos</button>
            </div>
          </form>
          {!e.automatica && (
            <form method="post" className="mt-2" onSubmit={agir('amostra')}><button className="btn btn-sm btn-outline-secondary" type="submit" disabled={ocupado}>Voltar para a amostra automática</button></form>
          )}
        </section>
      )}
    </div>
  );
}
