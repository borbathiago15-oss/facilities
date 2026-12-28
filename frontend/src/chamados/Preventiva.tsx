// Os planos preventivos da operação (Fase 4a; a tela antiga era
// templates/preventiva/local.html, com os mesmos textos, campos e classes).
// Os envios vão ao mesmo caminho da antiga abaixo de /api/v1 e chamam a
// mesma ação (preventiva.telas.acao_*).
import { useState } from 'react';
import { CampoBusca, SemResultado, useBusca } from '../Busca';
import { Confirmacao, Ir, Migalhas, QuandoAbre, RecadosDoEnvio, useFormulario } from '../cadastros/comum';
import { juntar } from '../nomes';
import { LinhasDoAcompanhamento, Responsavel } from '../Responsavel';
import { plural } from '../textos';
import type { DadosDaPreventiva, PlanoPreventivo } from './tipos';

const API = '/api/v1/preventiva';

/** O item desativado só vem no "Editar" do plano que ainda o usa (o seletor
 * não cai na primeira opção); no "Novo plano", só os ativos. */
const desativado = (x: { ativo: boolean }) => (x.ativo ? '' : ' (desativado)');

/** Os campos do plano (a macro ``campos`` da antiga): o novo e os de editar. */
export function CamposDoPlano({ p, sufixo, dados }: { p: PlanoPreventivo | null; sufixo: string; dados: DadosDaPreventiva }) {
  // O responsável gravado que não está entre quem pode receber a ordem.
  const inativo = !!p && !!p.responsavel_id && (p.responsavel_inativo ?? !dados.tecnicos.some((t) => t.id === p.responsavel_id));
  const semQuemEscolher = !dados.tecnicos.length && !inativo;
  return (
    <div className="row g-2">
      <div className="col-md-6"><label className="form-label small" htmlFor={`nome${sufixo}`}>Nome do plano</label>
        <input className="form-control" id={`nome${sufixo}`} name="nome" required maxLength={150} defaultValue={p ? p.nome : ''} placeholder="Ex.: Limpeza do filtro do ar-condicionado" /></div>
      <div className="col-md-6"><label className="form-label small" htmlFor={`ponto${sufixo}`}>Onde o técnico lê o QR</label>
        <select className="form-select" id={`ponto${sufixo}`} name="ponto_id" required defaultValue={p ? p.ponto_id : undefined}>
          {dados.pontos.filter((pt) => pt.ativo || p?.ponto_id === pt.id).map((pt) => <option value={pt.id} key={pt.id}>{pt.rotulo}{desativado(pt)}</option>)}</select></div>
      <div className="col-md-6"><label className="form-label small" htmlFor={`modelo${sufixo}`}>Checklist que ele vai fazer</label>
        <select className="form-select" id={`modelo${sufixo}`} name="modelo_id" required defaultValue={p ? p.modelo_id : undefined}>
          {dados.modelos.filter((m) => m.ativo || p?.modelo_id === m.id).map((m) => <option value={m.id} key={m.id}>{m.nome}{desativado(m)}</option>)}</select></div>
      <div className="col-md-6"><label className="form-label small" htmlFor={`eq${sufixo}`}>Equipamento (opcional)</label>
        <select className="form-select" id={`eq${sufixo}`} name="equipamento_id" defaultValue={p && p.equipamento_id ? p.equipamento_id : ''}>
          <option value="">Nenhum</option>
          {dados.equipamentos.filter((e) => e.ativo || p?.equipamento_id === e.id).map((e) => <option value={e.id} key={e.id}>{e.nome}{desativado(e)}</option>)}</select></div>
      <div className="col-6 col-md-3"><label className="form-label small" htmlFor={`int${sufixo}`}>A cada quantos dias</label>
        <input className="form-control" id={`int${sufixo}`} name="intervalo_dias" type="number" min={1} max={730} required defaultValue={p ? p.intervalo_dias : 30} /></div>
      <div className="col-6 col-md-3"><label className="form-label small" htmlFor={`prox${sufixo}`}>Próximo vencimento</label>
        <input className="form-control" id={`prox${sufixo}`} name="proxima_em" type="date" required defaultValue={p ? p.proxima_em_iso : dados.hoje} /></div>
      <div className="col-6 col-md-3"><label className="form-label small" htmlFor={`ant${sufixo}`}>Abrir quantos dias antes</label>
        <input className="form-control" id={`ant${sufixo}`} name="antecedencia_dias" type="number" min={0} max={60} defaultValue={p ? p.antecedencia_dias : 0} /></div>
      <div className="col-6 col-md-3"><label className="form-label small" htmlFor={`pri${sufixo}`}>Prioridade</label>
        <select className="form-select" id={`pri${sufixo}`} name="prioridade" defaultValue={p ? p.prioridade : 'media'}>
          {dados.prioridades.map(([k, v]) => <option value={k} key={k}>{v}</option>)}</select></div>
      <div className="col-md-6"><label className="form-label small" htmlFor={`resp${sufixo}`}>Responsável pela ordem</label>
        {semQuemEscolher ? (
          // N9: sem ninguém disponível não há seletor vazio — a tela diz por
          // que não dá para escolher e o que fazer (o plano segue sem responsável).
          <>
            <input type="hidden" name="responsavel_id" value="" />
            <div className="alert alert-warning py-2 small mb-0" role="alert" id={`resp${sufixo}`} data-testid="sem-quem-escolher">{dados.sem_tecnicos
              ?? 'Não há ninguém disponível para ser o responsável do plano: nenhuma pessoa ativa está ligada a esta operação. Ligue alguém à operação em Pessoas e acessos — ou salve o plano sem responsável: a ordem vai para quem estiver na rota no dia, ou para o encarregado.'}</div>
          </>
        ) : (
          <>
            <select className="form-select" id={`resp${sufixo}`} name="responsavel_id" defaultValue={p && p.responsavel_id ? p.responsavel_id : ''}
              aria-describedby={`resp-ajuda${sufixo}`}>
              <option value="">Sem responsável no plano</option>
              {/* O responsável gravado que não atende mais a operação continua
                  na lista, marcado como inativo: salvar outro campo não o troca
                  por outra pessoa em silêncio. */}
              {inativo && p && <option value={p.responsavel_id!}>{p.responsavel} (inativo: não atende mais esta operação)</option>}
              {dados.tecnicos.map((t) => <option value={t.id} key={t.id}>{t.perfil ? `${t.nome} — ${t.perfil}` : t.nome}</option>)}</select>
            <div className="form-text" id={`resp-ajuda${sufixo}`}>Sem responsável no plano, a ordem vai para quem estiver na rota da operação no dia; sem essa pessoa, para o encarregado.
              {inativo && ' O responsável atual está inativo: escolha outra pessoa.'}</div>
          </>
        )}
      </div>
    </div>
  );
}

/** Quando a ordem do próximo vencimento abre: já aberta (pelo "Abrir
 * agora"), hoje (na próxima passada da rotina), atrasada (a data de abrir já
 * passou e a rotina ainda não abriu — não é "hoje") ou no dia marcado. */
export function AberturaDoPlano({ p, aCadaMin }: { p: PlanoPreventivo; aCadaMin: number }) {
  if (p.abre === 'aberta') {
    return (
      <span>A ordem do vencimento {p.proxima_em} <strong>já está aberta</strong>
        {p.ordem_aberta && <>: <Ir href={p.ordem_aberta.url}>{p.ordem_aberta.numero}</Ir></>}. Na data, a rotina só agenda o ciclo seguinte.</span>
    );
  }
  if (p.abre === 'hoje') {
    return <span>A ordem <strong>abre hoje</strong>, na próxima passada da rotina (em até {aCadaMin} minutos).</span>;
  }
  if (p.abre === 'atrasada') {
    return (
      <span data-testid="abertura-atrasada">A ordem devia ter aberto em <strong>{p.abre_em}</strong> e a rotina automática ainda não abriu: ela abre na próxima passada (em até {aCadaMin} minutos). Se a rotina estiver parada, use “Abrir agora”.</span>
    );
  }
  return <span>A ordem abre sozinha em <strong>{p.abre_em}</strong>, a partir da 0h{p.antecedencia_dias > 0 && ` (${plural(p.antecedencia_dias, 'dia', 'dias')} antes do vencimento)`}.</span>;
}

/** Quem a tela diz que recebe a ordem ao "Abrir agora": o responsável do
 * plano; sem ele (ou inativo), quem a regra indica; sem ninguém, a gestão. */
function quemRecebe(p: PlanoPreventivo): string {
  if (p.responsavel && !p.responsavel_inativo) return p.responsavel;
  if (p.quem_recebe?.atribuido && p.quem_recebe.nome) return p.quem_recebe.nome;
  return 'a gestão e a supervisão da operação (a ordem fica sem responsável, na fila)';
}

export function Preventiva({ dados }: { dados: DadosDaPreventiva }) {
  const { submeter, mandar, ocupado, aviso } = useFormulario();
  const loc = dados.local;
  // "Abrir agora": a pergunta aparece NA TELA, embaixo do plano (teste 360-2
  // — a caixa do navegador não aparecia em todo aparelho e o botão parecia
  // morto). Confirmou: abre a ordem e a tela volta com o recado e o link dela.
  const [perguntando, setPerguntando] = useState<number | null>(null);
  const abrirAgora = (p: PlanoPreventivo) => {
    mandar(`${API}/${p.id}/abrir-agora`);
  };
  const podeCadastrar = dados.pontos.some((x) => x.ativo) && dados.modelos.some((x) => x.ativo);
  const { busca, setBusca, achados } = useBusca(dados.planos, (p) => [
    p.nome, p.ponto, p.equipamento, p.modelo, p.responsavel, p.prioridade_rotulo]);
  return (
    <div data-tela-pronta="preventiva">
      <Migalhas itens={[[loc.nome, dados.links.checklists], ['Preventivas', null]]} />
      <RecadosDoEnvio />{aviso}
      <h1 className="fc-titulo">{juntar('Preventivas', loc.rotulo || loc.nome)}
        {loc.de_teste && <> <span className="badge text-bg-secondary align-middle fs-6" data-testid="de-teste">{loc.de_teste}</span></>}</h1>
      <p className="fc-sub">O que se faz de tempos em tempos, sem esperar quebrar. Na data, o sistema abre a ordem de serviço sozinho; o técnico lê o QR do ponto e faz o checklist no aplicativo.</p>

      {dados.pode_montar && !podeCadastrar && (
        <div className="alert alert-warning">Para cadastrar um plano, a operação precisa de pelo menos um ponto com QR e um checklist publicado.
          {' '}<Ir href={dados.links.pontos}>Pontos da operação</Ir> · <Ir href={dados.links.checklists}>Checklists</Ir></div>
      )}

      <QuandoAbre rotina={dados.rotina} oQue="a ordem" podeAbrir={dados.pode_abrir}
        noDia="Cada plano mostra o dia em que a ordem dele abre: o vencimento menos os dias de antecedência." />

      <section className="fc-cartao mb-3" aria-labelledby="tit-planos">
        <h2 className="h6 fw-bold" id="tit-planos"><i className="bi bi-calendar2-week"></i> Planos desta operação</h2>
        <CampoBusca id="busca-planos" rotulo="Buscar plano" dica="Nome, ponto, equipamento, checklist ou responsável"
          busca={busca} aoMudar={setBusca} achados={achados.length} total={dados.planos.length} um="plano" varios="planos" />
        {!dados.planos.length && (
          <p className="small text-muted" data-testid="sem-planos">Nenhum plano preventivo ainda. <span>{dados.pode_montar
            ? (podeCadastrar ? 'Cadastre o primeiro em “Novo plano”, logo abaixo.' : 'Antes, cadastre um ponto com QR e publique um checklist (os atalhos estão no aviso acima).')
            : 'Os planos são cadastrados pela gestão da operação.'}</span></p>
        )}
        {!!dados.planos.length && !achados.length && (
          <SemResultado busca={busca} dica="nome, ponto, equipamento, checklist ou responsável" limpar={() => setBusca('')} />
        )}
        {achados.map((p) => (
          <div className="border-top py-2" key={p.id}>
            <div className="d-flex flex-wrap gap-2 align-items-center">
              <span className="fw-semibold">{p.nome}</span>
              {!p.ativo && <span className="badge text-bg-secondary">desativado</span>}
              <span className="small text-muted">{juntar(p.ponto, p.equipamento, `a cada ${plural(p.intervalo_dias, 'dia', 'dias')}`)}</span>
              {p.ativo && (p.proxima_vencida
                ? <span className="small ms-auto" data-testid="vencimento-passado">vencimento <strong>{p.proxima_em}</strong> (já passou)</span>
                : <span className="small ms-auto">próximo vencimento <strong>{p.proxima_em}</strong></span>)}
            </div>
            <div className="small text-muted">{juntar(`Checklist: ${p.modelo}`, p.prioridade_rotulo,
              p.responsavel ? (p.responsavel_inativo ? `${p.responsavel} (inativo)` : p.responsavel) : 'sem responsável no plano')}</div>
            {/* Quem recebe a próxima ordem, pela regra única do responsável:
                com o responsável do plano inativo (ou sem ele), a pessoa da
                rota ou o encarregado; sem ninguém, o alerta com o que fazer. */}
            {p.ativo && p.quem_recebe && (p.responsavel_inativo || !p.responsavel || !p.quem_recebe.atribuido || p.quem_recebe.nome !== p.responsavel) && (
              <div className="small mt-1" data-testid="quem-recebe">
                {p.responsavel_inativo && <span className="d-block text-danger">O responsável do plano, {p.responsavel}, está inativo ou não cuida mais desta operação{dados.pode_montar ? ': troque em “Editar”.' : '.'}</span>}
                Quem recebe a próxima ordem: <Responsavel quem={p.quem_recebe} />
              </div>
            )}
            {p.ativo && (
              <div className="d-flex flex-wrap gap-2 align-items-center small mt-1" data-abertura={p.abre}>
                <i className="bi bi-alarm" aria-hidden="true"></i> <AberturaDoPlano p={p} aCadaMin={dados.rotina.a_cada_min} />
                {p.pode_abrir_agora && perguntando !== p.id && (
                  <button className="btn btn-outline-primary btn-sm fw-bold ms-auto" type="button" disabled={ocupado}
                    aria-label={`Abrir agora a ordem de ${p.nome}`} onClick={() => setPerguntando(p.id)}>
                    <i className="bi bi-play-fill" aria-hidden="true"></i> Abrir agora</button>
                )}
                {p.pode_abrir_agora && perguntando === p.id && (
                  <Confirmacao sim="Sim, abrir a ordem agora" ocupado={ocupado}
                    pergunta={<>Abrir agora a ordem de <strong>{p.nome}</strong>, com vencimento em {p.proxima_em}? O aviso sai na hora para {quemRecebe(p)}.</>}
                    aoConfirmar={() => abrirAgora(p)} aoCancelar={() => setPerguntando(null)} />
                )}
              </div>
            )}
            {p.ciclos.length > 0 && (
              <ul className="list-unstyled small mb-1 mt-1">
                {p.ciclos.map((c, i) => (
                  // "Venceu" só para a data que já passou; a do futuro "Vence".
                  <li key={i}>{c.quando ?? `Vencimento em ${c.vencimento}`} ·{' '}
                    {c.chamado ? <><Ir href={c.chamado.url}>{c.chamado.numero}</Ir> — {c.chamado.status_rotulo}</> : 'sem ordem'}
                    {/* A ordem vencida e não feita: há quantos dias, quem
                        resolve, a previsão e o próximo passo. */}
                    {c.atraso && <> <span className="badge text-bg-danger" data-testid="ordem-vencida">{c.atraso}</span></>}
                    {c.acompanhamento && <div className="mt-1"><LinhasDoAcompanhamento dados={c.acompanhamento} /></div>}
                  </li>
                ))}
              </ul>
            )}
            {dados.pode_montar && (
              <details className="mt-1">
                <summary className="small fw-semibold">Editar</summary>
                <form method="post" className="mt-2" onSubmit={submeter(`${API}/${p.id}`)}>
                  <CamposDoPlano p={p} sufixo={String(p.id)} dados={dados} />
                  <button className="btn btn-primary btn-sm fw-bold mt-2" type="submit" disabled={ocupado}>Salvar</button>
                </form>
                <form method="post" className="mt-2" onSubmit={submeter(`${API}/${p.id}`)}>
                  <input type="hidden" name="ativo" value={p.ativo ? '0' : '1'} />
                  <button className="btn btn-outline-secondary btn-sm" type="submit" disabled={ocupado}>{p.ativo ? 'Desativar plano' : 'Reativar plano'}</button>
                </form>
              </details>
            )}
          </div>
        ))}
      </section>

      {dados.pode_montar && podeCadastrar && (
        <section className="fc-cartao" aria-labelledby="tit-novo">
          <h2 className="h6 fw-bold" id="tit-novo"><i className="bi bi-plus-circle"></i> Novo plano</h2>
          <form method="post" onSubmit={submeter(`${API}/locais/${loc.id}`)}>
            <CamposDoPlano p={null} sufixo="novo" dados={dados} />
            <button className="btn btn-primary fw-bold mt-2" type="submit" disabled={ocupado}>Cadastrar plano</button>
          </form>
        </section>
      )}
    </div>
  );
}
