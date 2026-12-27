// Os dados que as telas dos chamados, das demandas e da preventiva recebem
// (facilities/telas/chamados.py): os mesmos das telas antigas, com as horas,
// as datas e os números já escritos como elas escrevem.

import type { Rotina } from '../cadastros/comum';

export type Pares = [string, string][];

/** O selo do prazo (templates/chamados/_selo.html). */
export type SeloDoPrazo = { tipo: 'ok' | 'atrasado' | 'vence' | 'parado'; perto: boolean; texto: string } | null;

export type ResumoDoChamado = {
  id: number; numero: string; titulo: string;
  prioridade: string; prioridade_rotulo: string; status: string; status_rotulo: string;
  prazo_selo: SeloDoPrazo; atrasado: boolean;
  contrato: string; area: string | null; local: string; categoria_rotulo: string;
  responsavel: string | null;
};

export type Numeros = {
  em_aberto: number; atrasados: number; aguardando_confirmacao: number; dias: number;
  pct_no_prazo: string; tempo_medio: string;
  /** Os avisos do público pelo QR em aberto nos mesmos locais (teste de
   *  estresse 2): o cartão "em aberto" conta só chamados. */
  avisos_qr?: number; avisos_qr_atrasados?: number;
};

export type DadosDaLista = {
  chamados: ResumoDoChamado[]; cortada: boolean; por_pagina: number;
  contratos: { id: number; nome: string }[]; client_id: number | null;
  visao: string; visoes: Pares; prioridade: string; categoria: string;
  prioridades: Pares; categorias: Pares; numeros: Numeros; pode_abrir: boolean;
  /** Os avisos do público pelo QR em aberto nos mesmos locais (teste de
   *  estresse): aparecem aqui também; o link leva aonde o aviso é atendido. */
  avisos_do_qr?: AvisoDoQr[];
};

export type AvisoDoQr = {
  id: number; titulo: string; onde: string; situacao: string; quando: string;
  prazo: string | null; atrasada: boolean; responsavel: string | null; url: string;
};

/** Quem recebe o aviso de um chamado novo num local (a lista de antes de
 * salvar). ``so_voce``: ninguém mais, porque só quem abre cuida do local. */
export type Avisados = {
  client_id: number; pessoas: { nome: string; perfil: string }[]; so_voce: boolean;
};

export type DadosDoNovo = {
  contratos: { id: number; nome: string }[];
  /** As áreas de cada contrato: as da Passagem (id numérico) e as do local
   *  que têm QR (``ponto:<id>``). */
  areas: Record<string, { id: number | string; nome: string }[]>;
  client_id: number | null; prioridades: Pares; categorias: Pares;
  // Do contrato já escolhido (um só, ou o do endereço); dos outros, a tela pede.
  avisados?: Avisados | null;
};

export type DadosDoChamado = {
  chamado: ResumoDoChamado & {
    client_id: number; solicitante: string; aberto_em: string; responsavel_id: number | null;
    prazo: string; origem: string; visita: string | null; pausa: string | null;
    descricao: string; motivo_espera: string; solucao: string;
    /** Por que só se conclui com foto (regra do cliente) — ou nulo: opcional. */
    foto_de_conclusao?: string | null;
  };
  acoes: string[];
  tecnicos: { id: number; nome: string; perfil: string }[];
  prioridades: Pares;
  eventos: { tipo: string; autor: string; rotulo: string; quando: string; texto: string }[];
  anexos: { id: number; nome: string; momento: string; imagem: boolean; url: string }[];
  pode_anexar: boolean;
  consumos: { quantidade: string; unidade: string; material: string; pessoa: string; quando: string; valor: string | null }[];
  ve_custo: boolean;
  materiais: { id: number; nome: string; unidade: string }[];
};

export type ItemDaDemanda = {
  tipo: string; tipo_rotulo: string; situacao: string; situacao_rotulo: string;
  numero: string; titulo: string; local: string; estado: string; responsavel: string;
  prazo: string | null; link: string;
  // O andamento do aviso do público ("26/12 10:02 — Recebido pelo QR do local").
  historico?: string[];
};

export type DadosDasDemandas = {
  itens: ItemDaDemanda[]; locais: { id: number; nome: string }[];
  local: number | null; tipo: string; situacao: string;
  tipos: Pares; situacoes: Pares; contagem: Record<string, number>;
  /** Teste de estresse 2: os avisos do QR sem prazo e sem responsável (no
   *  local do filtro) e os já marcados como legado. Ausente/``null`` = este
   *  perfil não faz o saneamento. */
  saneamento?: {
    total: number; antigos: number; legados: number; mais_antigo: string | null;
    dias_para_legado: number; prazo_padrao_dias: number; prazo_maximo_dias: number;
  } | null;
  // ``novo_chamado``: o "Nova demanda" (só para quem abre chamado). Os outros
  // são os atalhos para onde cada demanda nasce, quando o perfil abre a tela.
  links: {
    cobrancas: string; novo_chamado?: string | null; rotina?: string | null;
    estrutura?: string | null; app?: string | null;
  };
};

export type PlanoPreventivo = {
  id: number; nome: string; ativo: boolean; ponto_id: number; ponto: string;
  equipamento_id: number | null; equipamento: string | null; modelo_id: number; modelo: string;
  intervalo_dias: number; antecedencia_dias: number; proxima_em: string; proxima_em_iso: string;
  prioridade: string; prioridade_rotulo: string; responsavel_id: number | null; responsavel: string | null;
  ciclos: { vencimento: string; chamado: { url: string; numero: string; status_rotulo: string } | null }[];
  // Quando a ordem do próximo vencimento abre: o dia; se já está aberta (pelo
  // "Abrir agora"), se abre hoje ou depois; e se esta pessoa pode abrir já.
  abre_em: string; abre: 'aberta' | 'hoje' | 'depois';
  ordem_aberta: { numero: string; url: string } | null;
  pode_abrir_agora: boolean;
};

export type DadosDaPreventiva = {
  // Quando a ordem abre e o "Abrir agora" (teste 360).
  rotina: Rotina; pode_abrir: boolean;
  local: { id: number; nome: string };
  planos: PlanoPreventivo[];
  // Com o item desativado que um plano ainda usa (só no "Editar" dele).
  modelos: { id: number; nome: string; ativo: boolean }[];
  pontos: { id: number; rotulo: string; ativo: boolean }[];
  equipamentos: { id: number; nome: string; ativo: boolean }[];
  tecnicos: { id: number; nome: string }[];
  prioridades: Pares; hoje: string; pode_montar: boolean;
  links: { pontos: string; checklists: string };
};
