// Os dados das telas novas do aplicativo de campo da Fase 1d
// (facilities/telas/campo_app.py): os mesmos de equipes/app_equipe.html,
// materiais/app.html, visitas/app_lista.html e visitas/app_visita.html.
import type { LinksDoCampo } from '../tipos';
import type { AtrasoDoLocal } from '../../atrasos';

export type PresencaDoDia = {
  id: number;
  situacao: string;
  rotulo: string;
  cobertura: { funcionario: string; motivo: string; causa?: string | null; valor?: string | null } | null;
};

export type LinhaDaEquipe = {
  /** A escala de posto; ``null`` na linha que saiu da rota (``da_rota``). */
  escala_id: number | null;
  funcionario_id: number | null;
  funcionario: string;
  /** "Posto · 07:00 às 15:00 · Função", como a antiga escreve. */
  detalhe: string;
  presenca: PresencaDoDia | null;
  /** Quem está escalado na rota, sem escala de posto (teste de estresse):
   * a presença vai pela rota e pelo login da pessoa. */
  /** Sem acesso próprio (ASG), ``user_id`` vem nulo e vem o cadastro. */
  da_rota?: { rota_id: number; user_id: number | null; funcionario_id?: number };
  /** Teste de estresse 4: quem é a pessoa da linha (``u<login>`` ou
   *  ``f<cadastro>``) e se esta linha é OUTRO TURNO da pessoa da linha de
   *  cima — a tela escreve o nome uma vez só. */
  pessoa?: string | null;
  continua?: boolean;
};

/** O andamento de uma rota no dia. */
export type RotaDoDia = {
  id: number; nome: string; horario: string; quem: string | null;
  total: number; feitas: number; atrasadas: number; nao_feitas: number;
  pendentes?: number;
  /** O turno que começou ontem e atravessou a meia-noite (o noturno). */
  de_ontem?: boolean;
};

export type LocalDaEquipe = {
  id: number;
  nome: string;
  linhas: LinhaDaEquipe[];
  /** Quantas PESSOAS estão escaladas no dia (não quantas linhas). */
  pessoas?: number;
  /** Quem pode cobrir: o id do funcionário ou ``"u<id do login>"`` (pessoa
   * do campo ainda sem cadastro de funcionário). */
  cobridores: { id: number | string; nome: string }[];
  rotas?: RotaDoDia[];
  /** Quem é do local e não está na escala do dia (teste de estresse 2): o
   *  encarregado sem rota e o contato do cliente (o gestor do portal). */
  tambem?: { nome: string; papel: string; detalhe: string; tipo: 'encarregado' | 'contato' }[];
  /** Os avisos pelo QR em aberto. ``atrasados`` são os fora do prazo — os
   *  mesmos que "Atrasado agora" conta; ``texto`` é a frase pronta que diz
   *  isso (teste de estresse 4). */
  avisos?: { abertos: number; atrasados: number; no_prazo?: number; texto?: string } | null;
  /** O que está atrasado agora no local, pela conta única (as paradas da
   *  rota e as demandas com o prazo vencido). */
  atraso?: AtrasoDoLocal | null;
  url_rotas?: string | null;
};

export type DadosDaEquipe = {
  dia: string;
  data: string;
  e_hoje?: boolean;
  /** ``false`` para o encarregado: ele vê a equipe do dia, sem lançar a
   *  presença (teste de estresse 2). Ausente = lança (resposta antiga). */
  pode_lancar?: boolean;
  /** As causas possíveis de uma falta coberta: ``[código, nome]``. */
  causas?: [string, string][];
  ontem: string;
  amanha: string | null;
  situacoes: [string, string][];
  /** A tela única do supervisor, por cliente (teste de estresse). */
  cliente?: number | null;
  filtro?: { id: number | null; nome: string; url: string }[];
  clientes?: { id: number; nome: string; locais: LocalDaEquipe[]; sem_nada: string[] }[];
  url_avisos?: string;
  locais: LocalDaEquipe[];
  links: LinksDoCampo;
};

export type DadosDosMateriais = {
  locais: { id: number; nome: string }[];
  materiais: { id: number; nome: string; unidade: string }[];
  chamados: { id: number; rotulo: string }[];
  rotas: { id: number; rotulo: string }[];
  meus: { id: number; resumo: string; detalhe: string }[];
  links: LinksDoCampo;
};

export type DadosDasVisitas = {
  visitas: {
    id: number; nome: string; local: string; ate: string;
    /** O dia do vencimento, "aaaa-mm-dd": a tela escreve "hoje", "ontem" ou a data. */
    ate_dia?: string | null;
    selo: 'atrasada' | 'hoje' | null; url: string;
  }[];
  links: LinksDoCampo;
};

export type ItemDaVisita = {
  codigo: string;
  texto: string;
  tipo: string;
  obrigatorio: boolean;
  mostrar_se: { codigo: string; valor: string; texto: string } | null;
  minimo: string | null;
  maximo: string | null;
  opcoes: string[];
  exige_foto: boolean;
};

export type DadosDaVisita = {
  visita: {
    id: number; nome: string; local: string; status: string; situacao_rotulo: string;
    ate: string | null; quem_fez: string | null; feita_em: string | null; n_nao_conformes: number;
    chamado: { numero: string; status_rotulo: string; url: string } | null;
    observacao: string; supervisor: string | null;
  };
  fotos: { id: number; url: string; alt: string; legenda: string }[];
  /** ``valor_rotulo``: a resposta em palavras ("Não conforme", "Sem resposta"). */
  respostas: { codigo: string; texto: string; valor: string; valor_rotulo?: string }[];
  itens: ItemDaVisita[];
  exige_foto_antes: boolean;
  exige_foto_depois: boolean;
  pode_fazer: boolean;
  links: LinksDoCampo;
};
