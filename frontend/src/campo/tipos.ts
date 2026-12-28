// O que /api/v1/campo/inicio entrega (facilities/telas/campo.py).
import type { Acompanhamento } from '../Responsavel';

/** Os endereços da moldura do campo (``/api/v1/campo/links``). */
export type LinksDoCampo = { ler_qr: string; site: string; instalar: string; passagem: string | null; chamados: string | null };

export type LocalDoTurno = {
  local_id: number;
  local: string;
  situacao: 'sem_chegada' | 'chegou' | 'sem_entrada';
  entrada: string | null;
  chegou_as: string | null;
  /** O dia (Brasília) da chegada, "aaaa-mm-dd": a do turno da noite é de ontem. */
  chegou_dia?: string | null;
  tarefas: number;
  abertas: number;
  /** Quantas das tarefas são do turno que começou ontem e ainda corre. */
  de_ontem?: number;
  url: string;
  url_turno?: string;
  /** Celular compartilhado: as contagens de cada rota/turno (todas as
   *  tarefas, não as da conta) e a chegada de cada operador. */
  por_rota?: Record<string, { total: number; abertas: number; de_ontem: number }>;
  chegadas_operadores?: Record<string, { hora: string; dia?: string }>;
  posto?: Pick<OperacaoDoMeuDia, 'onde' | 'endereco' | 'supervisor'>;
};

/** Um horário de trabalho de quem está no posto (`campo/meu_dia.py`). */
export type HorarioDoDia = {
  local_id: number; rotulo: string; turno: string; inicio: string; fim: string;
  /** O dia em que o turno COMEÇA, "aaaa-mm-dd". */
  dia: string; de_ontem: boolean; vira_o_dia: boolean; texto: string;
};

/** O endereço e o supervisor de uma operação — nunca em branco: sem o dado,
 *  vêm o motivo e o que fazer. */
export type OperacaoDoMeuDia = {
  local_id: number; local: string; onde?: string;
  horarios: HorarioDoDia[];
  endereco: { tem: boolean; texto: string; acao: string | null };
  supervisor: { tem: boolean; nomes: string[]; texto: string; motivo: string | null; acao: string | null };
};

/** O "Meu dia" da tela inicial do auxiliar (ASG, encarregado, técnico). */
export type MeuDia = {
  /** O dia (Brasília) em que o servidor montou estes dados. */
  data: string;
  tem_escala_hoje: boolean;
  aviso: string | null;
  proximo: { dia: string; quando: string; texto: string; horarios: HorarioDoDia[] } | null;
  operacoes: OperacaoDoMeuDia[];
  outras_operacoes?: number;
};

export type Ocorrencia = {
  id: number; local: string; ambiente: string; titulo: string; ponto: string;
  /** Operação · área · ponto numa linha, sem repetir nome (`nomes.onde`). */
  onde?: string;
  hora: string | null; texto: string; sua: boolean; url: string;
  responsavel_id?: number | null;
  /** O horário por extenso: "aberto às 10:15" ou "aberto em 20/12 às 10:15". */
  aberto?: string;
};

export type InicioDoCampo = {
  hoje: string;
  /** O dia (Brasília, "aaaa-mm-dd") e o instante (UTC) em que estes dados
   *  saíram do servidor: a tela só escreve "hoje" enquanto este for o dia. */
  data?: string;
  agora?: string;
  tem_locais: boolean;
  turno: LocalDoTurno[];
  /** Só para quem está no posto (ASG, encarregado, técnico). */
  meu_dia?: MeuDia | null;
  material: string | null;
  equipe: string | null;
  /** O encarregado só vê a equipe do dia (não lança a presença). */
  equipe_so_ver?: boolean;
  visitas: { url: string; abertas: number } | null;
  ocorrencias: Ocorrencia[];
  tarefas: { id: number; titulo: string; turno: string; data: string; dia?: string; quando?: string; url: string }[];
  pendencias: { id: number; titulo: string; desde: string | null; url: string }[];
  chamados: {
    id: number; titulo: string; prazo: string | null; url: string; numero?: string;
    /** Responsável, previsão e próximo passo (`Responsavel.tsx`). */
    acompanhamento?: Acompanhamento;
  }[] | null;
  passagem: { nome: string; url: string }[] | null;
  links: LinksDoCampo;
};
