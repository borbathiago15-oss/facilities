// Os dados das telas da rotina dos locais (Fase 3b), como a API os entrega
// (facilities/telas/rotas.py). Saem das MESMAS funções das telas antigas
// (rotas.telas.contexto_*).

import type { AtrasoDoLocal } from '../atrasos';

export type Dias = [string, string][];

export type LinksDoLocal = { preventiva: string; equipe: string; visitas: string; estrutura: string };

export type DadosDoInicio = {
  locais: { id: number; nome: string; cliente: string | null; links: LinksDoLocal }[];
  pode_montar: boolean;
};

/** Quem está escalado num turno; ``desde``: só quando ainda não começou. */
export type Responsavel = { nome: string; dias_semana: string; desde: string | null };

export type DadosDoLocal = {
  local: { id: number; nome: string };
  modelos: { id: number; nome: string; versao: number | null; copia: boolean }[];
  biblioteca: { id: number; nome: string }[];
  /** ``divergentes``: linhas com checklist diferente do que o ponto pede (estresse 4). */
  /** Cada linha é um TURNO; ``roteiro_id``: a rota modelo dele. */
  rotas: { id: number; nome: string; turno: string; inicio: string; fim: string; atividades: number; ativa: boolean; divergentes?: number;
    roteiro_id?: number | null; dias_semana?: string; responsaveis?: Responsavel[] }[];
  /** As rotas modelo: áreas e checklists montados uma vez. */
  roteiros?: { id: number; nome: string; areas: number; copiada_de: string | null }[];
  /** As outras operações da carteira, para onde dá para copiar. */
  destinos?: { id: number; nome: string; cliente: string | null }[];
  pode_montar: boolean;
  ve_estrutura: boolean;
  dias: Dias;
  links: LinksDoLocal;
};

export type DadosDaBiblioteca = {
  modelos: { id: number; nome: string; versao: number | null }[];
  rotas_prontas: { id: number; segmento: string; nome: string; ambientes: number; inicio: string; fim: string; ativa: boolean }[];
  pode_montar: boolean;
};

export type RotaModelo = {
  id: number; nome: string; segmento: string; descricao: string; turno: string; inicio: string;
  fim: string; tolerancia_min: number; dias_semana: string; ativa: boolean;
};

export type DadosDaRotaPronta = {
  modelo: RotaModelo | null;
  linhas: { setor: string; ambiente: string; checklist_id: number | null; horarios: string; quantidade: number; tempo_previsto_min: number | '' }[];
  checklists: { id: number; nome: string }[];
  dias: Dias;
  pode_montar: boolean;
};

export type DadosDeAplicar = {
  local: { id: number; nome: string };
  opcoes: { id: number; segmento: string; nome: string }[];
  modelo: RotaModelo | null;
  linhas: { setor: string; ambiente: string; checklist_id: number; checklist: string; horarios: string; tempo_previsto_min: number | '' }[];
  dias: Dias;
};

export type DadosDoPlano = { local: { id: number; nome: string }; dias: Dias };

export type Previa = {
  avisos: string[];
  blocos: { setor: string; nome: string; atividades: number; existe: boolean }[];
  checklists: { nome: string; itens: string[]; materiais: string; epi: string; existe: boolean }[];
  rotas: {
    nome: string; existe: boolean; turno: string; hora_inicio: string; hora_fim: string;
    intervalo_inicio: string; intervalo_fim: string; dias_semana: string; tolerancia_min: number;
    responsavel: string; observacoes: string;
    itens: { ordem: number; horario: string; tempo_previsto_min: number | null; bloco: string;
      checklist: string; dias_semana: string; horarios_por_dia: [string, string][] }[];
  }[];
};

export type RespostaDaPrevia = { previa: Previa; chave: string; ja_existem: string[] };

export type ItemDoChecklist = {
  codigo: string; texto: string; tipo: string; obrigatorio: boolean; exige_foto: boolean;
  opcoes: string; minimo: string; maximo: string; problema_se: string; mostrar_se: string;
  como_fazer: string; referencia: string | null; foto_ref?: string;
};

export type DadosDoModelo = {
  modelo: { id: number; nome: string; descricao: string; local: { id: number; nome: string } | null;
    exige_foto_antes: boolean; exige_foto_depois: boolean };
  versao: { numero: number; publicada_em: string; materiais: string; epi: string } | null;
  itens: ItemDoChecklist[];
  linhas_em_branco: number;
  tipos: [string, string][];
  pode_montar: boolean;
  documentos: { id: number; nome: string; url: string; enviado_em: string; visivel_cliente: boolean }[];
  limite_docs: number;
};

export type DadosDosFeriados = {
  local: { id: number; nome: string };
  ano: number;
  lista: { data: string; passou: boolean; nome: string; id: number | null }[];
  rotas_param: string[];
  pode_montar: boolean;
};

export type Rota = {
  id: number; nome: string; turno: string; inicio: string; fim: string; intervalo_inicio: string;
  intervalo_fim: string; tolerancia_min: number; dias_semana: string; ativa: boolean;
  observacoes: string; presencas_por_turno: number; presenca_prazo_min: number;
  funciona_em_feriado: boolean; local: { id: number; nome: string };
};

export type ItemDaRota = {
  id: number; ativo: boolean; ponto_id: number; ponto: string; modelo_id: number; modelo: string;
  ordem: number; horarios: string; frequencia_min: number | null; tempo_previsto_min: number | null;
  dias_semana: string; horarios_por_dia: [string, string][];
  /** As horas que a agenda gera de verdade HOJE para esta linha — vazio quando
   *  ela não roda hoje (não é dia da rota, feriado, rota desativada, área
   *  excluída). */
  hoje: string[];
  roda_hoje?: boolean;
  /** A frase pronta do servidor: "hoje: 07:00, 09:00" ou "não roda hoje
   *  (sábado não é dia desta rota) · próxima: seg 29/12 às 07:00". */
  hoje_texto?: string;
  /** ``false``: a área (o ponto com QR) foi excluída ou desativada — a linha
   *  não gera tarefa nem entra nas contagens. */
  area_ativa?: boolean;
  /** Teste de estresse 4: a linha com checklist LEGADO, diferente do que o
   *  ponto pede (pelo nome, pelo ambiente ou pelo setor) — o que ela tem, o
   *  que o ponto pede e a frase da tela. ``null``: combina. */
  divergencia?: { tem: string; pede: string; origem: string; texto: string } | null;
};

export type DadosDaRota = {
  rota: Rota;
  itens: ItemDaRota[];
  /** Quantas linhas ativas estão com checklist divergente (estresse 4). */
  divergentes?: number;
  /** ``checklist``: o que o ponto já tem; ``pede``: o modelo que o nome, o
   *  ambiente ou o setor dele pedem (``pede_origem``: "pelo ambiente"). */
  pontos: { id: number; setor: string; ambiente: string; nome: string;
    checklist?: { id: number; nome: string } | null; pede?: string | null; pede_origem?: string | null }[];
  /** ``origem``: o modelo da biblioteca de que o checklist é cópia. */
  modelos: { id: number; nome: string; origem?: string | null }[];
  /** O valor do campo "Checklist" que pede o checklist de cada ponto. */
  checklist_automatico?: string;
  /** ``id``: o login ou, para quem não tem acesso próprio, "f<cadastro>". */
  pessoas: { id: number | string; nome: string; perfil: string }[];
  /** Sem ninguém para escalar: por quê e o que fazer (a frase do servidor),
   *  no lugar do seletor vazio. Com gente para escalar, ``null``. */
  sem_quem_escalar?: string | null;
  escalas: { id: number; nome: string; dias_semana: string; desde: string; ate: string | null }[];
  pode_montar: boolean;
  dias: Dias;
  hoje: string;
  /** A rota modelo deste turno e os turnos dela. */
  roteiro?: { id: number; nome: string; turnos: { id: number; turno: string; nome: string; inicio: string; fim: string;
    ativa: boolean; responsaveis: Responsavel[] }[] } | null;
  // As tarefas de hoje que já estão na agenda ou, sem nenhuma, por quê e
  // quando é a primeira (teste 360-3).
  agenda?: { texto: string; tem_hoje: boolean };
  links: { estrutura: string };
};

export type Gps = { situacao: string | null; texto: string; precisao: number | null };

export type DadosDoDia = {
  local: { id: number; nome: string };
  data: string; data_br: string; data_curta: string;
  aderencia: { no_prazo: number; base: number; pct: number | null };
  tarefas: {
    id: number; hora: string; ambiente: string; ponto: string; modelo: string; rota: string;
    situacao: string; situacao_rotulo: string;
    execucao: { id: number; pessoa: string; inicio: string; fim: string; sem_sinal: boolean;
      nao_conformes: number; gps: Gps; adiantada: boolean; motivo_troca: string; motivo_troca_texto: string } | null;
    nao_realizada: { motivo: string; texto: string; chamado: string | null } | null;
    pessoa: string | null;
  }[];
  ocorrencias: {
    id: number; hora: string; ambiente: string; ponto: string; titulo: string; responsavel: string | null;
    texto: string; foto: string | null; status: string; situacao: string; atrasada: boolean;
    prazo: string | null; resolvida: { quem: string; hora: string; resolucao: string } | null;
    /** Aviso antigo encerrado como legado no saneamento (não se atende aqui). */
    legado?: boolean;
    // O andamento, passo a passo ("10:02 — Recebido pelo QR").
    historico?: string[];
  }[];
  elogios: { id: number; hora: string; ambiente: string; ponto: string; nota: number; texto: string; responsavel: string | null }[];
  chegadas: { id: number; hora: string; pessoa: string; com_camera: boolean; gps: Gps }[];
  presencas: { id: number; hora: string; pessoa: string; rota: string; status: string; respondida: string | null }[];
  extras: { id: number; hora: string; ponto: string; modelo: string; pessoa: string; gps: Gps;
    motivo_troca: string; motivo_troca_texto: string }[];
  pode_atender: boolean;
};

export type DadosDaExecucao = {
  execucao: {
    id: number; client_id: number; ambiente: string; ponto: string; modelo: string; versao: number;
    extra: boolean; pessoa: string; lido_em: string; concluida_em: string; sem_sinal: boolean;
    recebida_em: string; gps: Gps | null; tarefa: { hora: string; rota: string } | null;
    adiantada: boolean; motivo_troca: string; motivo_troca_texto: string; observacao: string; dia: string;
  };
  respostas: { codigo: string; texto: string; resposta: string; corrigida: boolean; original: string }[];
  itens: { codigo: string; texto: string; valor: string }[];
  fotos: { id: number; url: string; momento: string; rotulo: string }[];
  nao_conformidades: { id: number; item_texto: string; resposta: string; chamado: string | null }[];
  correcoes: { quando: string; autor: string; motivo: string }[];
  pode_corrigir: boolean;
};

// ── Rotas ao vivo (27/12/2026) ────────────────────────────────────────────
/** A conta das paradas — a mesma para a rota, o turno, o local e o resumo. */
export interface ContaAoVivo {
  total: number; feitas: number; pendentes: number; atrasadas: number; nao_feitas: number;
  desvios: number; pct: number | null;
}
export interface DesvioAoVivo {
  tipo: 'nao_realizada' | 'nao_conforme'; onde: string; hora: string; data?: string; texto: string;
  chamado: { numero: string; situacao: string; url: string } | null;
}
export interface RotaAoVivo extends ContaAoVivo {
  id: number; nome: string; horario: string; auxiliar: string | null; tambem: string[];
  estado: 'em_rota' | 'nao_comecou' | 'aguardando' | 'concluida' | 'encerrada'; estado_rotulo: string;
  /** ``data`` ("dd/mm/aaaa"): só na madrugada, na virada do dia e no turno
   *  que atravessa a meia-noite — aí a hora sai com a data completa (teste de
   *  estresse 4). A parada do dia vem só com a hora. */
  ultima: { onde: string; hora: string; data?: string } | null;
  proxima: { onde: string; hora: string; data?: string; atrasada: boolean } | null;
  terminou: string | null;
  terminou_data?: string | null;
  atrasadas_lista: { onde: string; hora: string; data?: string }[]; atrasadas_mais: number;
  desvios_lista: DesvioAoVivo[];
  /** O horário com as duas datas, quando a rota vira a noite. */
  periodo?: string | null;
}
export interface TurnoAoVivo extends ContaAoVivo {
  nome: string; horario: string; de_ontem: boolean;
  /** "das 22:00 de 27/12/2026 às 06:00 de 28/12/2026": o turno que atravessa a meia-noite. */
  periodo?: string | null;
  estado: 'em_andamento' | 'nao_comecou' | 'encerrado'; estado_rotulo: string;
  tempo_pct: number | null; em_rota: number; rotas_concluidas: number; rotas: RotaAoVivo[];
}
export interface LocalAoVivo extends ContaAoVivo {
  id: number; nome: string; url_dia: string; turnos: TurnoAoVivo[];
  /** O que está atrasado agora no local: as paradas e as demandas (a conta única). */
  atraso?: AtrasoDoLocal | null;
}
export interface DadosAoVivo {
  agora: string; data_br: string; atualiza_a_cada_s: number;
  clientes: { id: number; nome: string }[]; cliente: number | null;
  locais: { id: number; nome: string }[]; local: number | null;
  turnos: string[]; turno: string;
  resumo: ContaAoVivo & { em_rota: number; rotas: number; rotas_concluidas: number };
  grupos: { cliente: { id: number; nome: string }; locais: LocalAoVivo[]; sem_rota: { id: number; nome: string; atraso?: AtrasoDoLocal | null }[] }[];
}
