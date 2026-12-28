// Os dados do painel (Fase 4c), como a API /api/v1/painel entrega: as notas
// e as porcentagens já escritas como a tela antiga escreve (``85,3``).

import type { Acompanhamento } from '../Responsavel';
import type { AtrasoDoLocal } from '../atrasos';
import type { SemNota } from '../relatorios/tipos';

/** Um pedaço da série (um dia, uma semana ou um mês do período). Sem dado:
 *  ``valor`` null e ``texto`` "Sem dados" — a tela não desenha barra. */
export type PontoDaTendencia = { rotulo: string; valor: number | null; texto: string };

/** A tendência de um número (a nota média ou um indicador): o período, o
 *  período anterior e a variação — que só vem quando os dois têm valor. */
export type ItemDaTendencia = {
  chave: string; rotulo: string;
  atual: string; anterior: string; tem_atual: boolean; tem_anterior: boolean;
  /** A frase: "+2,5 pontos sobre o período anterior" ou "Sem dados para comparar: …". */
  variacao: string;
  /** 'sobe' | 'desce' | 'igual' | null (sem comparação: sem seta). */
  sentido: string | null;
  serie: PontoDaTendencia[];
};

export type Tendencia = {
  /** "por dia" | "por semana" | "por mês". */
  passo: string;
  /** O período anterior, por extenso: "04/11/2026 a 30/11/2026". */
  anterior: string;
  itens: ItemDaTendencia[];
};

export type LinhaDoPainel = {
  local_id: number; local: string; nota: string | null; faixa: string | null;
  /** Sem nota: em andamento (há movimento, nada venceu ainda) ou sem movimento. */
  sem_nota?: SemNota | null;
  indicadores: ({ pct: string; base: string } | null)[];
  elogios: { media: string; total: number } | null;
  /** O total atrasado agora: as demandas com o prazo vencido e as paradas da
   *  rota atrasadas (a conta única, a mesma do Rotas ao vivo). */
  atrasadas: number; atrasadas_url: string;
  /** Com o que está atrasado: quem resolve, a previsão e o próximo passo. */
  atraso?: (AtrasoDoLocal & { acompanhamento?: Acompanhamento | null }) | null;
};

export type DadosDoPainel = {
  de: string; ate: string; de_br: string; ate_br: string;
  faixa_critica: number; faixa_boa: number;
  indicadores: string[];
  resumo: { media: string; faixas: [string, number][]; sem_dado: number; em_andamento?: number; base_insuficiente?: number };
  /** Quantos itens apurados o período aberto precisa para a nota aparecer. */
  base_minima?: number;
  /** A evolução no período e contra o período anterior (visão executiva). */
  tendencia?: Tendencia | null;
  /** Operações de teste ou de estresse que ficaram fora do painel. */
  de_teste_fora?: number;
  linhas: LinhaDoPainel[];
  grupos: { cliente: string; media: string; linhas: LinhaDoPainel[] }[] | null;
};
