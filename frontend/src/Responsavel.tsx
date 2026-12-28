// Quem resolve para o cliente, a previsão e o próximo passo — do mesmo jeito
// em atraso, cobrança e chamado (teste de persona, 27/12/2026). O servidor
// manda os dicionários de `facilities/responsavel.py`; aqui só se desenha.
// Nenhum dos três fica em branco: sem responsável ou sem previsão, a tela
// mostra o alerta com o motivo e o que fazer.

/** `responsavel.exibir()` / `QuemResolve.para_tela()` do servidor. */
export type QuemResolve = {
  id: number | null;
  nome: string | null;
  /** 'rota' | 'encarregado' | 'atribuido' | null */
  papel: string | null;
  /** "na rota hoje" | "encarregado da operação" | null */
  regra: string | null;
  rotulo: string;
  atribuido: boolean;
  motivo: string | null;
  acao: string | null;
  /** A gestão que está com o item (acompanha e cobra; não é quem resolve). */
  acompanha?: { id: number; nome: string; perfil: string } | null;
};

/** `responsavel.previsao()` do servidor. */
export type Previsao = {
  quando: string | null;
  texto: string;
  tem: boolean;
  vencida: boolean;
  motivo: string | null;
  acao: string | null;
};

/** `responsavel.acompanhamento()` do servidor. */
export type Acompanhamento = { responsavel: QuemResolve; previsao: Previsao; proximo_passo: string };

/** O responsável: o nome (e por que é ele), ou o alerta "Não atribuído".
 *  `curto`: só o selo, com o motivo e a ação na dica (para célula de tabela). */
export function Responsavel({ quem, curto }: { quem: QuemResolve; curto?: boolean }) {
  if (quem.atribuido) {
    return (
      <span data-testid="responsavel">
        {quem.nome}{quem.regra && <span className="text-muted small"> ({quem.regra})</span>}
        {quem.acompanha && !curto && <span className="d-block small text-muted">Acompanha: {quem.acompanha.nome} ({quem.acompanha.perfil})</span>}
      </span>
    );
  }
  const porque = `${quem.motivo || ''}. ${quem.acao || ''}`.trim();
  return (
    <span data-testid="responsavel-nao-atribuido">
      <span className="badge text-bg-warning" title={porque}><i className="bi bi-exclamation-triangle"></i> {quem.rotulo}</span>
      {!curto && <span className="d-block small text-muted">{quem.motivo ? `Motivo: ${quem.motivo}. ` : ''}{quem.acao}</span>}
      {quem.acompanha && !curto && <span className="d-block small text-muted">Está com a gestão: {quem.acompanha.nome} ({quem.acompanha.perfil})</span>}
    </span>
  );
}

/** A previsão: "hoje às 14:00" (vencida em vermelho), ou "Sem previsão" com
 *  o motivo e a ação. */
export function PrevisaoDoItem({ previsao, curto }: { previsao: Previsao; curto?: boolean }) {
  if (previsao.tem) {
    return (
      <span data-testid="previsao" className={previsao.vencida ? 'text-danger fw-semibold' : undefined}>
        {previsao.texto}{previsao.vencida && ' (vencida)'}
      </span>
    );
  }
  const porque = `${previsao.motivo || ''}. ${previsao.acao || ''}`.trim();
  return (
    <span data-testid="sem-previsao">
      <span className="badge text-bg-warning" title={porque}><i className="bi bi-exclamation-triangle"></i> {previsao.texto}</span>
      {!curto && <span className="d-block small text-muted">{previsao.motivo ? `Motivo: ${previsao.motivo}. ` : ''}{previsao.acao}</span>}
    </span>
  );
}

/** As três linhas juntas — Responsável, Previsão, Próximo passo —, para o
 *  cartão ou o detalhe de um atraso, de uma cobrança ou de um chamado. */
export function LinhasDoAcompanhamento({ dados, curto }: { dados: Acompanhamento; curto?: boolean }) {
  return (
    <dl className="row small mb-0" data-testid="acompanhamento">
      <dt className="col-sm-4 col-md-3">Responsável</dt>
      <dd className="col-sm-8 col-md-9 mb-1"><Responsavel quem={dados.responsavel} curto={curto} /></dd>
      <dt className="col-sm-4 col-md-3">Previsão</dt>
      <dd className="col-sm-8 col-md-9 mb-1"><PrevisaoDoItem previsao={dados.previsao} curto={curto} /></dd>
      <dt className="col-sm-4 col-md-3">Próximo passo</dt>
      <dd className="col-sm-8 col-md-9 mb-0" data-testid="proximo-passo">{dados.proximo_passo}</dd>
    </dl>
  );
}
