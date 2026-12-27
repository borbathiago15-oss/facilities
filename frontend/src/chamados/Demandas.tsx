// O painel de demandas (Fase 4a; a tela antiga era templates/demandas/painel.html,
// com os mesmos textos e classes): tudo que espera alguém, numa fila só. Os
// itens levam à tela de cada um — a nova onde já existe (chamados, o dia do
// local), a de sempre nas outras (visitas, insumos, cobranças).
import { useNavigate } from 'react-router';
import { useState } from 'react';
import { Confirmacao, Ir, RecadosDoEnvio, useFormulario } from '../cadastros/comum';
import { buscaDoFormulario } from './Chamados';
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
        <li className="mb-1"><strong>Preventiva</strong>: nasce sozinha do plano preventivo do local, alguns dias antes do vencimento. Na tela Preventivas do local dá para ver o dia em que abre e adiantar com "Abrir agora".{links.rotina && <> <Ir href={links.rotina}>Rotina dos locais</Ir></>}</li>
        <li className="mb-1"><strong>Aviso do público</strong>: nasce quando alguém no local lê o QR de uma área e avisa de um problema. Não se cria por aqui.{links.estrutura && <> <Ir href={links.estrutura}>Estrutura e QR dos locais</Ir></>}</li>
        <li className="mb-1"><strong>Visita de supervisão</strong>: nasce sozinha da visita programada do local, no dia marcado. Na tela Visitas do local dá para adiantar com "Abrir agora".{links.rotina && <> <Ir href={links.rotina}>Rotina dos locais</Ir></>}</li>
        <li className="mb-1"><strong>Pedido de insumo</strong>: nasce no aplicativo de campo, quando alguém do posto pede material.{links.app && <> <Ir href={links.app}>Aplicativo de campo</Ir></>}</li>
        <li><strong>Cobrança do cliente</strong>: nasce no portal do cliente, quando o cliente cobra uma providência. <a href={links.cobrancas}>Cobranças do cliente</a></li>
      </ul>
    </details>
  );
}

/** Teste de estresse 2: os avisos do QR que ficaram em aberto SEM PRAZO e SEM
 * RESPONSÁVEL (abertos antes de o aviso ganhar prazo e dono, ou em local sem
 * equipe na hora) e a ação em massa sobre eles — dar responsável e prazo,
 * ou marcar como legado. Age no local do filtro; sem filtro, em todos os
 * locais de quem olha. Nada é apagado. */
function Saneamento({ dados }: { dados: DadosDasDemandas }) {
  const { mandar, ocupado, aviso } = useFormulario();
  // A pergunta antes de marcar ou reabrir fica na própria tela (o
  // ``window.confirm`` não aparece no aplicativo instalado).
  const [perguntando, setPerguntando] = useState<'legado' | 'reabrir' | null>(null);
  const s = dados.saneamento;
  if (!s || (s.total === 0 && s.legados === 0)) return null;
  const local = dados.locais.find((l) => l.id === dados.local);
  const onde = local ? `em ${local.nome}` : 'em todos os seus locais';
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
            <strong>{s.total}</strong> aviso(s) do público {onde} estão em aberto sem prazo e sem ninguém responsável{s.mais_antigo && <> — o mais antigo espera desde <strong>{s.mais_antigo}</strong></>}. Ninguém é cobrado por eles. Trate todos de uma vez; nada é apagado.
          </p>
          <form className="d-flex flex-wrap align-items-end gap-2 mb-2" method="post"
            onSubmit={(ev) => { ev.preventDefault(); agir('prazo', { dias: String(new FormData(ev.currentTarget).get('dias') || '') }); }}>
            <div>
              <label className="form-label small fw-semibold mb-1" htmlFor="san-dias">Prazo para tratar (dias)</label>
              <input className="form-control form-control-sm" id="san-dias" name="dias" type="number" min={1} max={s.prazo_maximo_dias}
                defaultValue={s.prazo_padrao_dias} required style={{ width: '7rem' }} />
            </div>
            <button className="btn btn-primary btn-sm fw-bold" type="submit" disabled={ocupado}>
              Dar responsável e prazo aos {s.total}
            </button>
          </form>
          <p className="small text-muted mb-2">O responsável é quem assume o local: o supervisor; sem ele, o coordenador; sem ele, o gerente. Cada um recebe um aviso só no sino, com a quantidade.</p>
          {s.antigos > 0 ? (
            <div className="d-flex flex-wrap align-items-center gap-2">
              <button className="btn btn-outline-secondary btn-sm" type="button" disabled={ocupado}
                onClick={() => setPerguntando('legado')}>
                Marcar como legado os {s.antigos} com mais de {s.dias_para_legado} dias
              </button>
              <span className="small text-muted">Legado = aviso antigo encerrado sem atendimento: sai da fila, não conta como resolvido nem como atrasado.</span>
              {perguntando === 'legado' && (
                <Confirmacao ocupado={ocupado} sim={`Marcar ${s.antigos} como legado`}
                  pergunta={`Marcar como legado ${s.antigos} aviso(s) com mais de ${s.dias_para_legado} dias? Eles saem da fila, continuam gravados e podem ser reabertos aqui.`}
                  aoConfirmar={() => { setPerguntando(null); agir('legado'); }} aoCancelar={() => setPerguntando(null)} />
              )}
            </div>
          ) : <p className="small text-muted mb-0">Nenhum deles tem mais de {s.dias_para_legado} dias: são recentes demais para virar legado.</p>}
        </>
      ) : <p className="small mb-2">Nenhum aviso do público sem prazo e sem responsável {onde}.</p>}
      {s.legados > 0 && (
        <p className="small mt-2 mb-0" data-testid="saneamento-legados">
          {s.legados} aviso(s) marcados como legado {onde}.{' '}
          <button className="btn btn-link btn-sm p-0 align-baseline" type="button" disabled={ocupado}
            onClick={() => setPerguntando('reabrir')}>
            Reabrir (voltam à fila)
          </button>
        </p>
      )}
      {perguntando === 'reabrir' && (
        <Confirmacao ocupado={ocupado} sim={`Reabrir ${s.legados}`}
          pergunta={`Reabrir ${s.legados} aviso(s) legado(s)? Eles voltam à fila, sem prazo e sem responsável.`}
          aoConfirmar={() => { setPerguntando(null); agir('reabrir'); }} aoCancelar={() => setPerguntando(null)} />
      )}
    </section>
  );
}

export function Demandas({ dados }: { dados: DadosDasDemandas }) {
  const navegar = useNavigate();
  const rotuloSituacao = Object.fromEntries(dados.situacoes);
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
      <div className="d-flex flex-wrap gap-2 mb-3">
        {dados.situacoes.map(([k, v]) => (
          <Ir className={`fc-cartao py-2 px-3 text-reset text-decoration-none${dados.situacao === k ? ' border-primary' : ''}`}
            href={urlDaSituacao(k, dados.local, dados.tipo)} key={k}>
            <div className="small text-muted">{v}</div><div className="fs-4 fw-bold">{dados.contagem[k]}</div></Ir>
        ))}
      </div>
      <form className="d-flex flex-wrap gap-2 mb-3" method="get"
        onSubmit={(ev) => { ev.preventDefault(); navegar('/demandas/?' + buscaDoFormulario(ev.currentTarget)); }}>
        <label className="visually-hidden" htmlFor="flocal">Local</label>
        <select className="form-select w-auto" id="flocal" name="local" defaultValue={dados.local ?? ''}>
          <option value="">Todos os locais</option>
          {dados.locais.map((l) => <option value={l.id} key={l.id}>{l.nome}</option>)}
        </select>
        <label className="visually-hidden" htmlFor="ftipo">Tipo</label>
        <select className="form-select w-auto" id="ftipo" name="tipo" defaultValue={dados.tipo}>
          <option value="">Todos os tipos</option>
          {dados.tipos.map(([k, v]) => <option value={k} key={k}>{v}</option>)}
        </select>
        <label className="visually-hidden" htmlFor="fsit">Situação</label>
        <select className="form-select w-auto" id="fsit" name="situacao" defaultValue={dados.situacao}>
          <option value="">Todas as situações</option>
          {dados.situacoes.map(([k, v]) => <option value={k} key={k}>{v}</option>)}
        </select>
        <button className="btn btn-outline-primary" type="submit">Filtrar</button>
      </form>
      <div className="fc-cartao p-0">
        {dados.itens.length ? dados.itens.map((i, n) => (
          <Ir className="d-flex flex-wrap gap-2 align-items-center border-bottom px-3 py-2 text-reset text-decoration-none" href={i.link} key={n}>
            <span className={`badge fc-dem fc-dem-${i.situacao}`}>{rotuloSituacao[i.situacao]}</span>
            <span className="badge text-bg-light">{i.tipo_rotulo}</span>
            {i.numero && <span className="small fw-semibold">{i.numero}</span>}
            <span className="fw-semibold">{i.titulo}</span>
            <span className="small text-muted">{i.local} · {i.estado}{i.responsavel && ` · ${i.responsavel}`}</span>
            <span className="small ms-auto">{i.prazo && `prazo até ${i.prazo}`}</span>
            {/* O andamento do aviso do público: fica aberto até a equipe concluir. */}
            {i.historico && i.historico.length > 0 && (
              <span className="small text-muted w-100" data-testid="historico-da-demanda">
                <i className="bi bi-clock-history" aria-hidden="true"></i> {i.historico.join(' · ')} · <strong>aberto até a equipe concluir</strong>
              </span>
            )}
          </Ir>
        )) : <div className="fc-vazio">Nenhuma demanda esperando. Tudo em dia.</div>}
      </div>
    </div>
  );
}
