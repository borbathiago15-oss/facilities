// O painel de demandas (Fase 4a; a tela antiga era templates/demandas/painel.html,
// com os mesmos textos e classes): tudo que espera alguém, numa fila só. Os
// itens levam à tela de cada um — a nova onde já existe (chamados, o dia da
// operação), a de sempre nas outras (visitas, insumos, cobranças).
//
// Cada demanda diz quem resolve, para quando e o que acontece agora
// (``acompanhamento``, N6); o chamado em aberto sem ninguém que possa atender
// leva o selo "Chamado não atribuído · fila X" (o urgente, "Chamado urgente
// não atribuído"), e a preventiva vencida diz há quantos dias.
import { useNavigate } from 'react-router';
import { useState } from 'react';
import { CampoBusca, SemResultado, useBusca } from '../Busca';
import { Confirmacao, Ir, RecadosDoEnvio, useFormulario } from '../cadastros/comum';
import { juntar } from '../nomes';
import { LinhasDoAcompanhamento } from '../Responsavel';
import { plural } from '../textos';
import { alertaSemDono, buscaDoFormulario } from './Chamados';
import type { DadosDasDemandas } from './tipos';

/** O ``url_for('demandas.painel', situacao=k, local=cid, tipo=tipo)`` da
 * antiga: o local fica de fora quando não há; o tipo vai mesmo vazio. */
export function urlDaSituacao(situacao: string, local: number | null, tipo: string): string {
  const partes = [`situacao=${encodeURIComponent(situacao)}`];
  if (local !== null && local !== undefined) partes.push(`local=${local}`);
  partes.push(`tipo=${encodeURIComponent(tipo)}`);
  return '/novo/demandas/?' + partes.join('&');
}

/** De onde nasce cada tipo de demanda (teste 360, 26/12/2026). Só o chamado
 * se cria à mão — é o que o "Nova demanda" abre; as outras nascem sozinhas,
 * cada uma na sua origem, com o atalho quando o perfil abre aquela tela. */
function DeOndeVem({ links }: { links: DadosDasDemandas['links'] }) {
  return (
    <details className="fc-cartao mb-3">
      <summary className="fw-semibold">
        {links.novo_chamado
          ? '"Nova demanda" abre um chamado. As outras demandas nascem sozinhas — veja de onde'
          : 'De onde vem cada demanda'}
      </summary>
      <ul className="small mt-2 mb-0 ps-3">
        <li className="mb-1"><strong>Chamado</strong>: aberto por alguém da equipe — por aqui{links.novo_chamado
          ? ' (o botão "Nova demanda", acima)'
          : ' (pelo botão "Nova demanda", para quem abre chamado; o seu perfil só acompanha)'}, pela tela de Chamados ou pelo aplicativo de campo.</li>
        <li className="mb-1"><strong>Preventiva</strong>: nasce sozinha do plano preventivo da operação, alguns dias antes do vencimento. Na tela Preventivas da operação dá para ver o dia em que abre e adiantar com "Abrir agora".{links.rotina && <> <Ir href={links.rotina}>Rotina das operações</Ir></>}</li>
        <li className="mb-1"><strong>Aviso do público</strong>: nasce quando alguém no local lê o QR de uma área e avisa de um problema. Não se cria por aqui.{links.estrutura && <> <Ir href={links.estrutura}>Estrutura e QR das operações</Ir></>}</li>
        <li className="mb-1"><strong>Visita de supervisão</strong>: nasce sozinha da visita programada da operação, no dia marcado. Na tela Visitas da operação dá para adiantar com "Abrir agora".{links.rotina && <> <Ir href={links.rotina}>Rotina das operações</Ir></>}</li>
        <li className="mb-1"><strong>Pedido de insumo</strong>: nasce no aplicativo de campo, quando alguém do posto pede material.{links.app && <> <Ir href={links.app}>Aplicativo de campo</Ir></>}</li>
        <li><strong>Cobrança do cliente</strong>: nasce no portal do cliente, quando o cliente cobra uma providência. <a href={links.cobrancas}>Cobranças do cliente</a></li>
      </ul>
    </details>
  );
}

/** Teste de estresse 2: os avisos do QR que ficaram em aberto SEM PRAZO e SEM
 * RESPONSÁVEL (abertos antes de o aviso ganhar prazo e dono, ou em operação
 * sem equipe na hora) e a ação em massa sobre eles — dar responsável e prazo,
 * ou marcar como legado. Age na operação do filtro; sem filtro, em todas as
 * operações de quem olha. Nada é apagado. */
function Saneamento({ dados }: { dados: DadosDasDemandas }) {
  const { mandar, ocupado, aviso } = useFormulario();
  // A pergunta antes de marcar ou reabrir fica na própria tela (o
  // ``window.confirm`` não aparece no aplicativo instalado).
  const [perguntando, setPerguntando] = useState<'legado' | 'reabrir' | null>(null);
  const s = dados.saneamento;
  if (!s || (s.total === 0 && s.legados === 0)) return null;
  const local = dados.locais.find((l) => l.id === dados.local);
  const onde = local ? `em ${local.rotulo || local.nome}` : 'em todas as suas operações';
  const agir = (acao: string, extra: Record<string, string> = {}) => mandar('/api/v1/demandas/avisos-antigos', {
    acao, ...(dados.local ? { local: String(dados.local) } : {}), ...extra,
  });
  return (
    <section className="fc-cartao mb-3 border-warning" aria-labelledby="tit-saneamento" data-testid="saneamento">
      {aviso}
      <h2 className="h6 fw-bold" id="tit-saneamento"><i className="bi bi-broom" aria-hidden="true"></i> Avisos do QR sem prazo e sem responsável</h2>
      {s.total > 0 ? (
        <>
          <p className="small mb-2" data-testid="saneamento-resumo">
            <strong>{s.total}</strong> {s.total === 1 ? 'aviso' : 'avisos'} do público {onde} {s.total === 1 ? 'está' : 'estão'} em aberto sem prazo e sem ninguém responsável{s.mais_antigo && <> — {s.total === 1 ? 'espera' : 'o mais antigo espera'} desde <strong>{s.mais_antigo}</strong></>}. {s.total === 1 ? 'Ninguém é cobrado por ele. Trate agora; nada é apagado.' : 'Ninguém é cobrado por eles. Trate todos de uma vez; nada é apagado.'}
          </p>
          <form className="d-flex flex-wrap align-items-end gap-2 mb-2" method="post"
            onSubmit={(ev) => { ev.preventDefault(); agir('prazo', { dias: String(new FormData(ev.currentTarget).get('dias') || '') }); }}>
            <div>
              <label className="form-label small fw-semibold mb-1" htmlFor="san-dias">Prazo para tratar (dias)</label>
              <input className="form-control form-control-sm" id="san-dias" name="dias" type="number" min={1} max={s.prazo_maximo_dias}
                defaultValue={s.prazo_padrao_dias} required style={{ width: '7rem' }} />
            </div>
            <button className="btn btn-primary btn-sm fw-bold" type="submit" disabled={ocupado}>
              {s.total === 1 ? 'Dar responsável e prazo ao aviso' : `Dar responsável e prazo aos ${s.total}`}
            </button>
          </form>
          <p className="small text-muted mb-2">O responsável é quem assume a operação: o supervisor; sem ele, o coordenador; sem ele, o gerente. Cada um recebe um aviso só no sino, com a quantidade.</p>
          {s.antigos > 0 ? (
            <div className="d-flex flex-wrap align-items-center gap-2">
              <button className="btn btn-outline-secondary btn-sm" type="button" disabled={ocupado}
                onClick={() => setPerguntando('legado')}>
                {s.antigos === 1 ? `Marcar como legado o aviso com mais de ${s.dias_para_legado} dias`
                  : `Marcar como legado os ${s.antigos} com mais de ${s.dias_para_legado} dias`}
              </button>
              <span className="small text-muted">Legado = aviso antigo encerrado sem atendimento: sai da fila, não conta como resolvido nem como atrasado.</span>
              {perguntando === 'legado' && (
                <Confirmacao ocupado={ocupado} sim={`Marcar ${s.antigos} como legado`}
                  pergunta={s.antigos === 1
                    ? `Marcar como legado 1 aviso com mais de ${s.dias_para_legado} dias? Ele sai da fila, continua gravado e pode ser reaberto aqui.`
                    : `Marcar como legado ${s.antigos} avisos com mais de ${s.dias_para_legado} dias? Eles saem da fila, continuam gravados e podem ser reabertos aqui.`}
                  aoConfirmar={() => { setPerguntando(null); agir('legado'); }} aoCancelar={() => setPerguntando(null)} />
              )}
            </div>
          ) : <p className="small text-muted mb-0">{s.total === 1
            ? `Ele não tem mais de ${s.dias_para_legado} dias: é recente demais para virar legado.`
            : `Nenhum deles tem mais de ${s.dias_para_legado} dias: são recentes demais para virar legado.`}</p>}
        </>
      ) : <p className="small mb-2">Nenhum aviso do público sem prazo e sem responsável {onde}.</p>}
      {s.legados > 0 && (
        <p className="small mt-2 mb-0" data-testid="saneamento-legados">
          {plural(s.legados, 'aviso marcado como legado', 'avisos marcados como legado')} {onde}.{' '}
          <button className="btn btn-link btn-sm p-0 align-baseline" type="button" disabled={ocupado}
            onClick={() => setPerguntando('reabrir')}>
            {s.legados === 1 ? 'Reabrir (volta à fila)' : 'Reabrir (voltam à fila)'}
          </button>
        </p>
      )}
      {perguntando === 'reabrir' && (
        <Confirmacao ocupado={ocupado} sim={`Reabrir ${s.legados}`}
          pergunta={s.legados === 1 ? 'Reabrir 1 aviso legado? Ele volta à fila, sem prazo e sem responsável.'
            : `Reabrir ${s.legados} avisos legados? Eles voltam à fila, sem prazo e sem responsável.`}
          aoConfirmar={() => { setPerguntando(null); agir('reabrir'); }} aoCancelar={() => setPerguntando(null)} />
      )}
    </section>
  );
}

export function Demandas({ dados }: { dados: DadosDasDemandas }) {
  const navegar = useNavigate();
  const rotuloSituacao = Object.fromEntries(dados.situacoes);
  const { busca, setBusca, achados } = useBusca(dados.itens, (i) => [
    i.numero, i.titulo, i.operacao ?? i.local, i.tipo_rotulo, i.estado, i.responsavel,
    i.acompanhamento?.responsavel.rotulo, i.fila_rotulo]);
  // A fila vazia diz por quê: nada esperando de verdade, ou o filtro escondeu.
  const filtros = [dados.local ? 'operação' : '', dados.tipo ? 'tipo' : '', dados.situacao ? 'situação' : ''].filter(Boolean);
  return (
    <div data-tela-pronta="demandas">
      <RecadosDoEnvio />
      <div className="d-flex flex-wrap justify-content-between align-items-start gap-2">
        <h1 className="fc-titulo mb-0">Demandas</h1>
        {dados.links.novo_chamado && (
          <Ir className="btn btn-primary fw-bold" href={dados.links.novo_chamado}>
            <i className="bi bi-plus-lg" aria-hidden="true"></i> Nova demanda
          </Ir>
        )}
      </div>
      <p className="fc-sub mt-2">Tudo que espera alguém, numa fila só: chamados, preventivas, avisos do público pelo QR, visitas, pedidos de insumo e cobranças do cliente. O atrasado vem primeiro.</p>
      <DeOndeVem links={dados.links} />
      <Saneamento dados={dados} />
      <p className="small"><a href={dados.links.cobrancas}><i className="bi bi-megaphone" aria-hidden="true"></i> Todas as cobranças do cliente, inclusive as respondidas e encerradas</a></p>
      {/* Um cartão aceso só: o da situação do filtro. */}
      <div className="d-flex flex-wrap gap-2 mb-2">
        {dados.situacoes.map(([k, v]) => (
          <Ir className={`fc-cartao py-2 px-3 text-reset text-decoration-none${dados.situacao === k ? ' border-primary' : ''}`}
            aria-current={dados.situacao === k ? 'true' : undefined}
            href={urlDaSituacao(k, dados.local, dados.tipo)} key={k}>
            <div className="small text-muted">{v}</div><div className="fs-4 fw-bold">{dados.contagem[k]}</div></Ir>
        ))}
      </div>
      {dados.fora_por_teste && <p className="small text-muted mb-2" data-testid="fora-por-teste">{dados.fora_por_teste}</p>}
      <form className="d-flex flex-wrap gap-2 mb-3 mt-2" method="get"
        onSubmit={(ev) => { ev.preventDefault(); navegar('/demandas/?' + buscaDoFormulario(ev.currentTarget)); }}>
        <label className="visually-hidden" htmlFor="flocal">Operação</label>
        <select className="form-select w-auto" id="flocal" name="local" defaultValue={dados.local ?? ''} style={{ maxWidth: '100%' }}>
          <option value="">Todas as operações</option>
          {dados.locais.map((l) => <option value={l.id} key={l.id}>{l.rotulo || l.nome}</option>)}
        </select>
        <label className="visually-hidden" htmlFor="ftipo">Tipo</label>
        <select className="form-select w-auto" id="ftipo" name="tipo" defaultValue={dados.tipo} style={{ maxWidth: '100%' }}>
          <option value="">Todos os tipos</option>
          {dados.tipos.map(([k, v]) => <option value={k} key={k}>{v}</option>)}
        </select>
        <label className="visually-hidden" htmlFor="fsit">Situação</label>
        <select className="form-select w-auto" id="fsit" name="situacao" defaultValue={dados.situacao} style={{ maxWidth: '100%' }}>
          <option value="">Todas as situações</option>
          {dados.situacoes.map(([k, v]) => <option value={k} key={k}>{v}</option>)}
        </select>
        <button className="btn btn-outline-primary" type="submit">Filtrar</button>
      </form>
      <CampoBusca id="busca-demandas" rotulo="Buscar demanda" dica="Número, título, operação, tipo ou responsável"
        busca={busca} aoMudar={setBusca} achados={achados.length} total={dados.itens.length} um="demanda" varios="demandas" />
      <div className="fc-cartao p-0">
        {achados.map((i, n) => (
          <Ir className="d-flex flex-wrap gap-2 align-items-center border-bottom px-3 py-2 text-reset text-decoration-none" href={i.link} key={n}>
            <span className={`badge fc-dem fc-dem-${i.situacao}`}>{rotuloSituacao[i.situacao]}</span>
            <span className="badge text-bg-light">{i.tipo_rotulo}</span>
            {i.sem_responsavel && (
              <span className={i.urgente ? 'badge text-bg-danger' : 'badge text-bg-warning'} data-testid="demanda-sem-responsavel">
                <i className="bi bi-exclamation-triangle" aria-hidden="true"></i> {alertaSemDono(i.urgente)}{i.fila_rotulo && ` · fila ${i.fila_rotulo}`}
              </span>
            )}
            {i.vencida && <span className="badge text-bg-danger" data-testid="demanda-vencida">{i.vencida}</span>}
            {i.de_teste && <span className="badge text-bg-secondary" data-testid="de-teste">{i.de_teste}</span>}
            {i.numero && <span className="small fw-semibold">{i.numero}</span>}
            <span className="fw-semibold">{i.titulo}</span>
            {/* Com o acompanhamento, o responsável vai na linha dele (abaixo);
                o pedido de insumo diz quem PEDIU, que não é o responsável. */}
            <span className="small text-muted">{juntar(i.operacao ?? i.local, i.estado,
              i.pedido_por ? `pedido por ${i.pedido_por}` : (i.acompanhamento ? '' : i.responsavel))}</span>
            <span className="small ms-auto">{i.prazo && `prazo até ${i.prazo}`}</span>
            {i.acompanhamento && <div className="w-100"><LinhasDoAcompanhamento dados={i.acompanhamento} /></div>}
            {/* O andamento do aviso do público: fica aberto até a equipe concluir. */}
            {i.historico && i.historico.length > 0 && (
              <span className="small text-muted w-100" data-testid="historico-da-demanda">
                <i className="bi bi-clock-history" aria-hidden="true"></i> {juntar(...i.historico)} · <strong>aberto até a equipe concluir</strong>
              </span>
            )}
          </Ir>
        ))}
        {!dados.itens.length && (
          <div className="fc-vazio" data-testid="demandas-vazias">{filtros.length
            ? `Nenhuma demanda com o filtro escolhido (${filtros.join(', ')}). Para ver as demais, deixe os filtros em “Todas as operações”, “Todos os tipos” e “Todas as situações” e toque em Filtrar.`
            : 'Nenhuma demanda esperando. Tudo em dia.'}</div>
        )}
        {!!dados.itens.length && !achados.length && (
          <SemResultado busca={busca} dica="número, título, operação, tipo ou responsável" limpar={() => setBusca('')} />
        )}
      </div>
    </div>
  );
}
