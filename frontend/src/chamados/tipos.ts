// Os dados que as telas dos chamados, das demandas e da preventiva recebem
// (facilities/telas/chamados.py): os mesmos das telas antigas, com as horas,
// as datas e os números já escritos como elas escrevem.

import type { Rotina } from '../cadastros/comum';
import type { Acompanhamento, QuemResolve } from '../Responsavel';

export type Pares = [string, string][];

/** O selo do prazo (templates/chamados/_selo.html). */
export type SeloDoPrazo = { tipo: 'ok' | 'atrasado' | 'vence' | 'parado' | 'sem_prazo'; perto: boolean; texto: string } | null;

export type ResumoDoChamado = {
  id: number; numero: string; titulo: string;
  prioridade: string; prioridade_rotulo: string; status: string; status_rotulo: string;
  prazo_selo: SeloDoPrazo; atrasado: boolean;
  contrato: string; area: string | null; local: string; categoria_rotulo: string;
  responsavel: string | null;
  /** Cliente · Contrato · Operação, sem repetir nome. */
  operacao?: string;
  /** O "Onde?" do chamado, passado pela regra única (sem nome repetido). */
  onde?: string;
  /** A linha de baixo da lista, pronta: operação, área, onde e categoria. */
  linha?: string;
  /** A fila de atendimento (manutenção, limpeza, segurança, gestão). */
  fila?: string; fila_rotulo?: string;
  /** Em aberto e sem ninguém que possa atender (nunca atribuído, ou o
   *  responsável gravado está inativo ou perdeu a operação). */
  sem_responsavel?: boolean;
  /** O nome do responsável gravado que não pode mais atender. */
  responsavel_inativo?: string | null;
  /** Responsável, previsão e próximo passo — os três, sempre (N6). */
  acompanhamento?: Acompanhamento;
  /** O selo da operação de teste ("Teste — fora dos indicadores"). */
  de_teste?: string | null;
};

export type Numeros = {
  em_aberto: number; atrasados: number; aguardando_confirmacao: number; dias: number;
  pct_no_prazo: string; tempo_medio: string;
  /** Os avisos do público pelo QR em aberto nos mesmos locais (teste de
   *  estresse 2): o cartão "em aberto" conta só chamados. */
  avisos_qr?: number; avisos_qr_atrasados?: number;
  /** Os chamados em aberto sem ninguém que possa atender. */
  sem_responsavel?: number;
  /** De onde sai o "% no prazo": só o resolvido que tinha prazo é medido. */
  base_no_prazo?: string;
  /** O que ficou fora dos números por ser de operação de teste (ou nulo). */
  de_teste?: string | null;
};

export type DadosDaLista = {
  chamados: ResumoDoChamado[]; cortada: boolean; por_pagina: number;
  contratos: Operacao[]; client_id: number | null;
  visao: string; visoes: Pares; prioridade: string; categoria: string;
  prioridades: Pares; categorias: Pares; numeros: Numeros; pode_abrir: boolean;
  /** Os avisos do público pelo QR em aberto nos mesmos locais (teste de
   *  estresse): aparecem aqui também; o link leva aonde o aviso é atendido. */
  avisos_do_qr?: AvisoDoQr[];
};

export type AvisoDoQr = {
  id: number; titulo: string; onde: string; situacao: string; quando: string;
  prazo: string | null; atrasada: boolean; responsavel: string | null; url: string;
  acompanhamento?: Acompanhamento;
};

/** Uma operação (o registro ``clients``) nas listas de escolha: ``rotulo``
 * traz o cliente e o contrato na frente (Cliente · Contrato · Operação). */
export type Operacao = { id: number; nome: string; rotulo?: string };

/** A régua de prazo que vale numa operação, com a origem de cada valor. */
export type ReguaDePrazo = {
  cliente: string | null; do_cliente: boolean; origem: string; texto: string;
  itens: { prioridade: string; rotulo: string; prazo: string; origem: 'cliente' | 'padrao'; origem_rotulo: string }[];
};

/** Quem recebe o aviso de um chamado novo num local (a lista de antes de
 * salvar). ``so_voce``: ninguém mais, porque só quem abre cuida do local. */
export type Avisados = {
  client_id: number; pessoas: { nome: string; perfil: string }[]; so_voce: boolean;
  /** Quem será o responsável automático (a pessoa da rota de hoje ou o
   *  encarregado) — ou, com ``atribuido`` falso, o motivo e o que fazer. */
  responsavel?: QuemResolve & { e_voce?: boolean };
  /** A régua de prazo efetiva desta operação. */
  regua?: ReguaDePrazo;
};

export type DadosDoNovo = {
  contratos: Operacao[];
  /** As áreas de cada contrato: as da Passagem (id numérico) e as do local
   *  que têm QR (``ponto:<id>``). */
  areas: Record<string, { id: number | string; nome: string }[]>;
  client_id: number | null; prioridades: Pares; categorias: Pares;
  // Do contrato já escolhido (um só, ou o do endereço); dos outros, a tela pede.
  avisados?: Avisados | null;
  /** As filas de atendimento e a que cada categoria sugere. */
  filas?: Pares; fila_da_categoria?: Record<string, string>;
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
  /** N9: por que não dá para atribuir (ninguém disponível) — ou nulo. */
  sem_tecnicos?: string | null;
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
  /** Cliente · Contrato · Operação, sem repetir nome. */
  operacao?: string;
  /** O chamado em aberto sem ninguém que possa atender, e a fila dele. */
  sem_responsavel?: boolean; fila_rotulo?: string | null;
  /** Prioridade urgente (o alerta de sem responsável tem nome próprio). */
  urgente?: boolean;
  /** "Vencida há N dias": a ordem preventiva que passou do prazo. */
  vencida?: string | null;
  /** Responsável, previsão e próximo passo — os três, sempre (N6). */
  acompanhamento?: Acompanhamento | null;
  /** O pedido de insumo: quem pediu (não é o responsável pelo pedido). */
  pedido_por?: string | null;
  /** O selo da operação de teste (fora dos cartões de contagem). */
  de_teste?: string | null;
};

export type DadosDasDemandas = {
  itens: ItemDaDemanda[]; locais: Operacao[];
  local: number | null; tipo: string; situacao: string;
  tipos: Pares; situacoes: Pares; contagem: Record<string, number>;
  /** Quantas demandas de operações de teste ficaram fora dos cartões. */
  fora_por_teste?: string | null;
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
  /** O próximo vencimento já passou (a rotina ainda não abriu a ordem). */
  proxima_vencida?: boolean;
  /** O responsável gravado não atende mais esta operação (inativo). */
  responsavel_inativo?: boolean;
  /** Quem recebe a próxima ordem, pela regra única do responsável. */
  quem_recebe?: QuemResolve;
  // ``quando``: "Vence em 05/11/2026" / "Venceu em 01/10/2026" / "Vence hoje".
  ciclos: { vencimento: string; quando?: string; vencido?: boolean;
    /** Só na ordem vencida e não feita: "Vencida há N dias" e o
     *  responsável, a previsão e o próximo passo dela. */
    atraso?: string | null; acompanhamento?: Acompanhamento | null;
    chamado: { url: string; numero: string; status_rotulo: string } | null }[];
  // Quando a ordem do próximo vencimento abre: o dia; se já está aberta (pelo
  // "Abrir agora"), se abre hoje, se a data de abrir já passou (atrasada) ou
  // se é depois; e se esta pessoa pode abrir já.
  abre_em: string; abre: 'aberta' | 'hoje' | 'atrasada' | 'depois';
  ordem_aberta: { numero: string; url: string } | null;
  pode_abrir_agora: boolean;
};

export type DadosDaPreventiva = {
  // Quando a ordem abre e o "Abrir agora" (teste 360).
  rotina: Rotina; pode_abrir: boolean;
  local: { id: number; nome: string; rotulo?: string; de_teste?: string | null };
  planos: PlanoPreventivo[];
  // Com o item desativado que um plano ainda usa (só no "Editar" dele).
  modelos: { id: number; nome: string; ativo: boolean }[];
  pontos: { id: number; rotulo: string; ativo: boolean }[];
  equipamentos: { id: number; nome: string; ativo: boolean }[];
  tecnicos: { id: number; nome: string; perfil?: string }[];
  /** N9: por que não há quem escolher como responsável — ou nulo. */
  sem_tecnicos?: string | null;
  prioridades: Pares; hoje: string; pode_montar: boolean;
  links: { pontos: string; checklists: string };
};
