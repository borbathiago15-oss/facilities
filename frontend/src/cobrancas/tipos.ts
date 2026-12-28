// Os dados das telas das cobranças do cliente vistas pela equipe (Fase 5),
// como a API /api/v1/cobrancas/... entrega (as datas já escritas como a
// tela antiga escreve).
import type { Abas, DadosDosAvisos, Evento, Filtro, Selo, ContaDaPrevia } from '../portal/tipos';
import type { Acompanhamento } from '../Responsavel';

/** Por que a lista está vazia e o que fazer (``portal.servico.lista_vazia_da_equipe``
 * e ``avisos_vazios``). */
export type Vazio = { motivo: string; acao: string };

export type CobrancaNaLista = {
  id: number; numero: string; titulo: string; local: string; autor: string; prazo: string; situacao: Selo; url: string;
  /** Responsável, previsão e próximo passo (``facilities/responsavel.py``). */
  acompanhamento?: Acompanhamento;
  /** Aberta e sem ninguém da equipe ligado à operação para responder. */
  sem_quem_responda?: boolean;
};

export type DadosDaLista = {
  aba: 'cobrancas'; status: string; filtros: Filtro[];
  itens: CobrancaNaLista[];
  abas: Abas;
  vazio?: Vazio | null;
  /** Só do administrador: as contas para conferir o portal na prévia. */
  previa_do_portal?: ContaDaPrevia[];
};

/** A aba dos avisos pelo QR, com o motivo da lista vazia que a API manda. */
export type DadosDosAvisosDaEquipe = DadosDosAvisos & { vazio?: Vazio | null };

export type DadosDaListaOuAvisos = DadosDaLista | DadosDosAvisosDaEquipe;

export type DadosDaCobranca = {
  id: number; numero: string; titulo: string; local: string; autor: string; situacao: string; prazo: string;
  reaberturas: number; status: string; pode_responder: boolean; eventos: Evento[];
  links: { lista: string };
  acompanhamento?: Acompanhamento;
  sem_quem_responda?: boolean;
};
