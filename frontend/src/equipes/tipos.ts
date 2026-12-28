// Os dados que as telas da equipe e das visitas de supervisão recebem
// (facilities/telas/equipes.py): os mesmos das telas antigas, com as horas e
// as datas já escritas como elas escrevem.

import type { Rotina } from '../cadastros/comum';

export type Pares = [string, string][];
export type Local = { id: number; nome: string };

export type Funcionario = {
  id: number; nome: string; funcao: string; matricula: string; user_id: number | null;
  usa_app: boolean; ativo: boolean;
};

/** Uma pessoa da equipe do local (teste de estresse 4): o cadastro mais
 * quem está nas rotas, UMA PESSOA = UM REGISTRO e um login = um registro. */
export type PessoaDaEquipe = {
  /** ``f<id do cadastro>`` ou ``u<id do login>`` (quem só está na rota). */
  chave: string; nome: string; funcao: string; matricula: string; ativo: boolean;
  /** Quem é na equipe: "ASG (executa)", "Encarregado", "Supervisor"… */
  papel?: string; papel_rotulo?: string;
  /** cadastro = funcionário deste local; rota = está escalado numa rota daqui
   *  e ainda não tem cadastro; outro_local = o cadastro dele é de outro local. */
  origem: 'cadastro' | 'rota' | 'outro_local';
  outro_local: string | null;
  /** As rotas ativas deste local em que a pessoa está. */
  rotas: string[];
  /** O cadastro editável aqui (só quando é deste local). */
  funcionario: Funcionario | null;
  login: { id: number; nome: string; email: string } | null;
  /** O login de MESMO NOME escalado na rota, ainda não ligado ao cadastro. */
  ligar: { id: number; nome: string; email: string } | null;
  /** Os outros cadastros da mesma pessoa neste local (legado). */
  repetidos: Funcionario[];
};

export type Posto = {
  id: number; nome: string; hora_inicio: string; hora_fim: string;
  rota_id: number | null; rota: string | null; ativo: boolean;
};

export type Escala = {
  id: number; funcionario: string; posto: string; dias: string;
  data_inicio: string; data_fim: string | null;
  /** A escala lançada para começar depois de hoje (ainda não está em vigor). */
  futura?: boolean;
};

export type DadosDaEquipe = {
  local: Local; hoje: string; dias: Pares;
  funcionarios: Funcionario[]; postos: Posto[]; escalas: Escala[];
  /** A equipe do local, uma pessoa por registro (a resposta de antes não a tem). */
  equipe?: PessoaDaEquipe[];
  /** Quantas pessoas ATIVAS há na equipe: a fonte única da contagem
   *  (equipes.servico.contar_pessoas), a mesma de Cadastros. */
  total_de_pessoas?: number;
  /** Encarregados, supervisores e coordenadores fora da equipe (não contam). */
  acompanham?: { nome: string; papel: string; papel_rotulo: string }[];
  rotas: { id: number; nome: string }[];
  logins: { id: number; nome: string; email: string }[];
  pode_montar: boolean;
  links: { local: string; mes: string; visitas: string };
};

/** A célula da grade do mês (a letra, a classe e o ``title`` da antiga). */
export type Celula = { tipo: 'coberta' | 'faltou' | 'atrasou' | 'veio' | 'pendente' | 'previsto'; letra: string; titulo: string } | null;

/** O estado REAL do mês de uma tela mensal (telas.estado_do_mes): só é
 * "fechado" o mês que acabou; o corrente é "aberto" (parcial, até hoje). */
export type EstadoDoMes = { estado: 'fechado' | 'aberto' | 'futuro'; rotulo: string; texto: string };

export type DadosDoMes = {
  local: Local; mes: string; m: string; anterior: string; seguinte: string;
  estado?: EstadoDoMes;
  totais: { previstos: number; lancados: number; faltas: number; cobertas: number };
  dias: number[];
  linhas: { funcionario: string; posto: string; celulas: Celula[] }[];
  links: { equipe: string };
};

export type Programada = {
  id: number; nome: string; ativo: boolean; modelo_id: number; modelo: string;
  intervalo_dias: number; proxima_em: string; proxima_em_iso: string;
  supervisor_id: number | null; supervisor: string | null;
  /** Quem faz a visita, como a tela diz (visitas.servico.situacao_de_quem_faz):
   *  o nome, "qualquer supervisor da operação (…)" ou o alerta "Sem
   *  supervisor" com o motivo e a ação — nunca em branco. */
  quem_faz?: QuemFazAVisita;
  // Quando a visita da próxima data abre: se já está aberta (pelo "Abrir
  // agora"), se abre hoje ou depois; e se esta pessoa pode abrir já.
  abre: 'aberta' | 'hoje' | 'depois';
  visita_aberta: { url: string; situacao_rotulo: string } | null;
  pode_abrir_agora: boolean;
};

export type QuemFazAVisita = { texto: string; sem_supervisor: boolean; alerta: string | null; acao: string | null; nomes: string[] };

export type VisitaRecente = {
  id: number; nome: string; vencimento: string; quem_fez: string | null;
  status: string; situacao_rotulo: string; n_nao_conformes: number; url: string;
};

export type DadosDasVisitas = {
  local: Local;
  modelos: { id: number; nome: string }[];
  programadas: Programada[];
  recentes: VisitaRecente[];
  supervisores: { id: number; nome: string; perfil: string }[];
  /** A operação não tem supervisor ativo: o motivo e o que fazer. */
  sem_supervisor?: { alerta: string | null; acao: string | null } | null;
  hoje: string; pode_montar: boolean;
  // Quando a visita abre e o "Abrir agora" (teste 360).
  rotina: Rotina; pode_abrir: boolean;
  links: { checklists: string };
};
