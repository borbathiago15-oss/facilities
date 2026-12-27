// Os dados do painel (Fase 4c), como a API /api/v1/painel entrega: as notas
// e as porcentagens já escritas como a tela antiga escreve (``85,3``).

import type { AtrasoDoLocal } from '../atrasos';
import type { SemNota } from '../relatorios/tipos';

export type LinhaDoPainel = {
  local_id: number; local: string; nota: string | null; faixa: string | null;
  /** Sem nota: em andamento (há movimento, nada venceu ainda) ou sem movimento. */
  sem_nota?: SemNota | null;
  indicadores: ({ pct: string; base: string } | null)[];
  elogios: { media: string; total: number } | null;
  /** O total atrasado agora: as demandas com o prazo vencido e as paradas da
   *  rota atrasadas (a conta única, a mesma do Rotas ao vivo). */
  atrasadas: number; atrasadas_url: string;
  atraso?: AtrasoDoLocal | null;
};

export type DadosDoPainel = {
  de: string; ate: string; de_br: string; ate_br: string;
  faixa_critica: number; faixa_boa: number;
  indicadores: string[];
  resumo: { media: string; faixas: [string, number][]; sem_dado: number; em_andamento?: number; base_insuficiente?: number };
  /** Quantos itens apurados o período aberto precisa para a nota aparecer. */
  base_minima?: number;
  linhas: LinhaDoPainel[];
  grupos: { cliente: string; media: string; linhas: LinhaDoPainel[] }[] | null;
};
