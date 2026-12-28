// As cobranças do cliente vistas pela equipe (Fase 5; as antigas são
// templates/portal/interno_lista.html, interno_avisos_qr.html e
// interno_ver.html, com os mesmos textos, campos e classes). A resposta vai
// ao mesmo caminho da antiga abaixo de /api/v1 e chama a mesma ação
// (portal.telas.acao_responder). Os avisos pelo QR levam ao dia do local na
// rotina nova.
//
// Teste 360 (27/12/2026): cada cobrança mostra responsável, previsão e
// próximo passo (``facilities/responsavel.py``, pela ``Responsavel.tsx``); a
// cobrança aberta sem ninguém para responder leva o alerta; a lista vazia
// diz por quê e o que fazer; e a lista longa tem busca.
import { CampoBusca, SemResultado, useBusca } from '../Busca';
import { Ir, Migalhas, RecadosDoEnvio, useFormulario } from '../cadastros/comum';
import { SEPARADOR, juntar } from '../nomes';
import { AbasDasCobrancas, AvisosPeloQr, Filtros, Trilha } from '../portal/comum';
import { VerPortalComoCliente } from '../portal/previa';
import { LinhasDoAcompanhamento } from '../Responsavel';
import { plural } from '../textos';
import type { DadosDaCobranca, DadosDaLista, DadosDaListaOuAvisos, DadosDosAvisosDaEquipe, Vazio } from './tipos';

export function ListaDasCobrancas({ dados }: { dados: DadosDaListaOuAvisos }) {
  // Uma aba acesa só: a que veio do servidor (a do endereço).
  return dados.aba === 'qr' ? <AvisosDaEquipe dados={dados} /> : <Lista dados={dados} />;
}

/** A lista vazia diz POR QUÊ está vazia e O QUE FAZER (o servidor manda os
 * dois; a resposta antiga, sem eles, recebe os daqui, pelo filtro). */
function ListaVazia({ vazio }: { vazio: Vazio }) {
  return (
    <div className="fc-vazio" data-testid="lista-vazia">
      <strong className="d-block">{vazio.motivo}</strong> <span>{vazio.acao}</span>
    </div>
  );
}

function AvisosDaEquipe({ dados }: { dados: DadosDosAvisosDaEquipe }) {
  const vazio = dados.vazio ?? (dados.situacao
    ? { motivo: 'Nenhum aviso pelo QR nesta situação.', acao: 'Escolha "Todos" para ver os avisos das outras situações.' }
    : { motivo: 'Nenhum aviso pelo QR nas suas operações.',
      acao: 'Os avisos aparecem aqui quando alguém lê o QR de um ponto e avisa um problema.' });
  return (
    <div data-tela-pronta="cobrancas-avisos-qr">
      <RecadosDoEnvio />
      <h1 className="fc-titulo">Cobranças do cliente</h1>
      <p className="fc-sub">O que o público avisou pelo QR dos pontos. Cada aviso vira a tarefa "Checar aviso" de quem está escalado no ponto; sem ninguém escalado, vai para o supervisor.</p>
      <AbasDasCobrancas abas={dados.abas} ativa="qr" />
      <Filtros filtros={dados.filtros} />
      {dados.avisos.length
        ? <AvisosPeloQr avisos={dados.avisos} />
        : <div className="fc-cartao p-0"><ListaVazia vazio={vazio} /></div>}
    </div>
  );
}

function Lista({ dados }: { dados: DadosDaLista }) {
  const { busca, setBusca, achados } = useBusca(dados.itens, (c) => [
    c.numero, c.titulo, c.local, c.autor, c.situacao.texto, c.acompanhamento?.responsavel.rotulo]);
  const vazio = dados.vazio ?? (dados.status
    ? { motivo: 'Nenhuma cobrança nesta situação.', acao: 'Escolha "Todas" para ver as cobranças das outras situações.' }
    : { motivo: 'Nenhum cliente abriu cobrança nas suas operações.',
      acao: 'Quando um cliente abrir uma cobrança pelo portal, ela aparece aqui com o prazo que ele escolheu.' });
  return (
    <div data-tela-pronta="cobrancas">
      <RecadosDoEnvio />
      <h1 className="fc-titulo">Cobranças do cliente</h1>
      <p className="fc-sub">O que o cliente pediu pelo portal, com a data que ele escolheu. A coordenação responde; só o cliente encerra ou reabre.</p>
      <AbasDasCobrancas abas={dados.abas} ativa="cobrancas" />
      {dados.previa_do_portal && <VerPortalComoCliente contas={dados.previa_do_portal} />}
      <Filtros filtros={dados.filtros} />
      <CampoBusca id="busca-cobrancas" rotulo="Buscar cobrança" dica="Número, título, operação, cliente ou responsável"
        busca={busca} aoMudar={setBusca} achados={achados.length} total={dados.itens.length} um="cobrança" varios="cobranças" />
      <div className="fc-cartao p-0">
        {achados.map((c) => (
          <Ir className="d-flex flex-wrap gap-2 align-items-center border-bottom px-3 py-2 text-reset text-decoration-none" href={c.url} key={c.id}>
            <span className={`badge ${c.situacao.classe}`}>{c.situacao.texto}</span>
            {c.sem_quem_responda && (
              <span className="badge text-bg-warning" data-testid="sem-quem-responda">
                <i className="bi bi-exclamation-triangle" aria-hidden="true"></i> Sem ninguém para responder
              </span>
            )}
            <span className="small fw-semibold">{c.numero}</span>
            <span className="fw-semibold">{c.titulo}</span>
            <span className="small text-muted">{juntar(c.local, c.autor)}</span>
            <span className="small ms-auto">prazo {c.prazo}</span>
            {/* Responsável, previsão e próximo passo — os três, sempre. */}
            {c.acompanhamento && <div className="w-100"><LinhasDoAcompanhamento dados={c.acompanhamento} /></div>}
          </Ir>
        ))}
        {!dados.itens.length && <ListaVazia vazio={vazio} />}
        {!!dados.itens.length && !achados.length && (
          <SemResultado busca={busca} dica="número, título, operação, cliente ou responsável" limpar={() => setBusca('')} />
        )}
      </div>
    </div>
  );
}

export function CobrancaDaEquipe({ dados }: { dados: DadosDaCobranca }) {
  const { submeter, ocupado, aviso } = useFormulario();
  return (
    <div data-tela-pronta="cobranca">
      <Migalhas itens={[['Cobranças do cliente', dados.links.lista], [dados.numero, null]]} />
      <RecadosDoEnvio />{aviso}
      <h1 className="fc-titulo">{dados.numero} · {dados.titulo}</h1>
      <p className="fc-sub">{juntar(dados.local, `pedida por ${dados.autor}`)}{SEPARADOR}<span className="fw-semibold">{dados.situacao}</span>{SEPARADOR}prazo {dados.prazo}{dados.reaberturas > 0 && `${SEPARADOR}reaberta ${plural(dados.reaberturas, 'vez', 'vezes')}`}</p>
      {/* A cobrança aberta que ninguém da equipe recebe: o alerta, com o motivo;
          o que fazer vem no próximo passo (ou aqui, na resposta antiga). */}
      {dados.sem_quem_responda && (
        <div className="alert alert-warning" role="alert" data-testid="sem-quem-responda">
          <strong>Ninguém recebe o aviso desta cobrança.</strong> Não há gestor nem supervisor ligado a esta operação para responder ao cliente.
          {dados.acompanhamento ? ' O que fazer está em “Próximo passo”, logo abaixo.'
            : ' Ligue um gestor ou um supervisor à operação em Pessoas e acessos.'}
        </div>
      )}
      {/* Responsável, previsão e próximo passo — os três, sempre. */}
      {dados.acompanhamento && (
        <div className="fc-cartao fc-estreito mb-3"><LinhasDoAcompanhamento dados={dados.acompanhamento} /></div>
      )}
      {dados.pode_responder ? (
        <div className="fc-cartao fc-estreito mb-3">
          <form method="post" onSubmit={submeter(`/api/v1/cobrancas/${dados.id}/responder`)}>
            <label className="form-label small fw-semibold" htmlFor="rtex">Resposta para o cliente</label>
            <textarea className="form-control mb-2" id="rtex" name="texto" rows={4} maxLength={4000} required></textarea>
            <p className="form-text">O cliente vê o texto assinado como "Coordenação", sem o seu nome.</p>
            <button className="btn btn-primary fw-bold" type="submit" disabled={ocupado}>Responder</button>
          </form>
        </div>
      ) : dados.status === 'aberta' ? (
        <div className="alert alert-info">Quem responde é a coordenação ou a supervisão da operação.</div>
      ) : dados.status === 'respondida' ? (
        <div className="alert alert-info">Respondida. Esperando o cliente confirmar ou reabrir.</div>
      ) : null}
      <Trilha eventos={dados.eventos} />
    </div>
  );
}
