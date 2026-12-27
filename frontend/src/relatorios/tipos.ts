// Os dados das telas dos relatórios do cliente (Fase 4c), como a API
// /api/v1/relatorios/... entrega: os números já escritos como a tela antiga
// escreve (``85,3``, ``85,3%``, ``24,0 h``, "—").

export type LocalDoMes = {
  id: number; nome: string; cliente: string; liberado: boolean; liberado_em: string | null; url: string;
};

export type DadosDoInicio = {
  mes: string; nome_do_mes: string; locais: LocalDoMes[];
  /** O mês aberto ainda não acabou (não pode ser liberado) e o nome do mês
   *  anterior a ele, para a tela apontar o que já fechou. */
  em_andamento?: boolean; nome_do_anterior?: string;
  links: { anterior: string; seguinte: string };
};

export type Foto = { ref: string; legenda: string; url: string };

/** Por que o local está sem nota (teste de estresse): ``em_andamento`` (há
 *  movimento, nada venceu nem foi encerrado ainda) ou ``sem_movimento``. */
export type SemNota = { situacao: 'em_andamento' | 'sem_movimento' | 'base_insuficiente'; texto: string; detalhe: string };

export type CorpoDoRelatorio = {
  nota: { texto: string; faixa: string } | null;
  sem_nota?: SemNota | null;
  variacao: string;
  indicadores: { chave: string; rotulo: string; pct: string; base: string }[];
  rotinas: {
    ambiente: string; previstas: number; no_prazo: number; com_atraso: number; nao_feitas: number;
    /** As tarefas em aberto, separadas: as que já venceram e as que vão vencer. */
    vencidas?: number; a_vencer?: number; pct: string;
    /** Mês em andamento: o mês inteiro, pela programação atual das rotas. */
    previstas_no_mes?: number | null;
  }[];
  /** Como a tabela chama a contagem (teste de estresse 3): no mês em
   *  andamento, a agenda gerada ("Já na agenda") fica separada do previsto
   *  para o mês inteiro (``do_mes``); ``nota`` explica as duas. */
  rotinas_colunas?: { agenda: string; do_mes: boolean; nota: string | null };
  /** Mostrar as colunas das tarefas em aberto, e o que elas querem dizer. */
  rotinas_em_aberto?: boolean; rotinas_nota?: string;
  /** O mês que ainda não fechou: até onde vai a apuração e a projeção do
   *  fechamento, nas mesmas frases do PDF. Ausente/nulo no mês fechado. */
  andamento?: {
    apurado_ate: string; dias_restantes: number;
    /** ``a_vencer`` = ``a_vencer_hoje`` + ``a_vencer_depois`` (as que o
     *  agendador já gerou para os próximos dias); ``programadas`` são só as
     *  ainda não geradas; ``total_do_mes`` = apuradas + a_vencer + programadas
     *  (teste de estresse 2: cada tarefa contada uma vez). */
    tarefas: {
      apuradas: number; no_prazo: number; vencidas: number; a_vencer: number; programadas: number; faltam: number;
      a_vencer_hoje?: number; a_vencer_depois?: number; previstas?: number; total_do_mes?: number;
    };
    aderencia: { no_ritmo: string; melhor: string }; nota: { no_ritmo: string; melhor: string };
    frases: string[];
  } | null;
  chamados: {
    abertos: number; resolvidos: number; pct_no_prazo: string; tempo_medio: string; pendentes_no_fim: number;
    lista: { numero: string; titulo: string; categoria: string; aberto_em: string; resolvido_em: string; situacao: string }[];
    lista_cortada: boolean;
  };
  ncs: { total: number; corrigidas: number; itens: [string, number][] };
  ocorrencias: { total: number; resolvidas: number; pct_no_prazo: string; tempo_medio: string };
  visitas: { programadas: number; feitas: number; conformes: number };
  cobrancas: { abertas: number; respondidas: number; no_prazo: number; encerradas: number };
  elogios: {
    total: number; media: string;
    comentarios: { texto: string; nota: number; estrelas: string; onde: string; quando: string }[];
    // Os pedidos de limpeza pelo QR (teste 360-2); relatório de antes: sem.
    pedidos_limpeza?: { total: number; concluidos: number; abertos: number; tempo_medio: string } | null;
  } | null;
  fotos: Foto[];
};

export type DadosDoRelatorio = {
  local: { id: number; nome: string }; cliente: string | null; mes: string; nome_do_mes: string;
  liberado_em: string | null; recado: string; pode_gerir: boolean; mes_fechado: boolean;
  mudou: [string, string, string][];
  corpo: CorpoDoRelatorio;
  escolha: { todas: (Foto & { escolhida: boolean })[]; automatica: boolean; fotos_max: number } | null;
  links: { inicio: string; previa: string; pdf: string; xlsx: string };
};

/** A prévia "como o cliente vê" (teste 360): o corpo e o recado que o portal
 * entrega, e de qual versão — a que o cliente tem hoje (``liberada``) ou a de
 * agora (``atual``, como ficaria se liberasse). Só leitura. */
export type DadosDaPrevia = {
  local: { id: number; nome: string }; cliente: string | null; mes: string; nome_do_mes: string;
  recado: string; corpo: CorpoDoRelatorio;
  previa: {
    versao: 'atual' | 'liberada'; liberado: boolean; liberado_em: string | null;
    mes_fechado: boolean; pode_gerir: boolean;
  };
  links: { relatorio: string; atual: string; liberada: string; pdf: string; xlsx: string };
};

/** O cumprimento do SLA dos avisos do público pelo QR (teste de estresse),
 * como a API /api/v1/relatorios/sla entrega: por cliente e categoria. */
export type ContaDoSla = {
  recebidos: number; resolvidos: number; no_prazo: number; fora_do_prazo: number; estourados: number;
  em_aberto_no_prazo: number; sem_prazo: number; medidos: number;
  /** Teste de estresse 3: o aviso antigo encerrado no saneamento tem a
   *  parcela dele; ``recebidos`` é sempre no prazo + fora + estourados + em
   *  aberto no prazo + sem prazo + legado (``fechamento`` é a conta por extenso). */
  legado?: number; sem_prazo_em_aberto?: number; fora_do_cumprimento?: number; fechamento?: string;
  pct: string; faixa: string | null; tempo_medio: string;
};

export type DadosDoSla = {
  de: string; ate: string; de_br: string; ate_br: string;
  total: ContaDoSla;
  clientes: {
    cliente_id: number | null; cliente: string; total: ContaDoSla;
    categorias: (ContaDoSla & { tipo: string; rotulo: string; sla: string; origem: string })[];
    sla: { tipo: string; rotulo: string; prazo: string; origem: string }[];
  }[];
  links: { xlsx: string; relatorios: string; painel: string; clientes: string | null; sanear?: string | null };
};
