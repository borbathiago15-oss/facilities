// O que /api/v1/campo/turno entrega: o MESMO JSON que a tela antiga leva
// embutido (rotas.telas._dados_do_turno), mais os endereços da moldura.

export type Tarefa = {
  id: number;
  ponto: string;                 // o código do QR
  ponto_nome: string;
  ambiente: string;
  local: string;
  local_id: number;
  rota: string;
  hora: string;
  previsto: string;              // ISO, UTC
  tolerancia: number;            // minutos
  fim_turno: string;
  versao: number;
  minha: boolean;
  escalado: string;
  /** De que rota e de quem é: o celular compartilhado mostra como "Sua" a da
   *  rota que a pessoa assumiu (``funcionario_id``: quem não tem login). */
  rota_id?: number;
  user_id?: number | null;
  funcionario_id?: number | null;
  status: string;                // a situação no servidor ("prevista" = em aberto)
  situacao: string;
  tempo_previsto_min: number | null;
  /** Onde é, numa linha sem repetir nome — quando o servidor já manda. */
  onde?: string | null;
};

export type ItemDoChecklist = {
  codigo: string;
  texto: string;
  tipo: string;                  // sim_nao, conforme, numero, escolha, data_hora, texto
  problema_se?: string;
  exige_foto?: boolean;
  mostrar_se?: { codigo: string; valor: string } | null;
  como_fazer?: string;
  foto_ref_url?: string;
  minimo?: number | null;
  maximo?: number | null;
  opcoes?: string[];
};

export type Versao = {
  id: number;
  modelo: string;
  numero: number;
  procedimento: string;
  itens: ItemDoChecklist[];
  materiais: string;
  epi: string;
  documentos: { nome: string; url: string }[];
  foto_antes: boolean;
  foto_depois: boolean;
};

export type Ponto = {
  id: number;
  nome: string;
  ambiente: string;
  descricao: string;
  local: string;
  local_id: number;
  entrada: boolean;
  extras: number[];
  escopo: number[];
};

export type Preventiva = {
  id: number; numero: string; titulo: string; ponto: string; ponto_nome: string;
  ambiente: string; versao: number; vence: string; atrasada: boolean; minha: boolean; responsavel_id?: number | null;
};

export type OcorrenciaDoPonto = {
  id: number; ponto: string; ponto_nome: string; ambiente: string; tipo: string;
  minha: boolean; responsavel: string; responsavel_id?: number | null; texto: string; hora: string; status: string;
  prazo: string; atrasada: boolean;
  /** Onde é, numa linha sem repetir nome — quando o servidor já manda. */
  onde?: string | null;
  /** "aberto às 10:15" / "aberto em 20/12 às 10:15" — quando o servidor já
   * manda o dia (``hora`` sozinha não diz de que dia é o aviso). */
  aberto?: string | null;
};

/** A chegada na operação. ``guardada``: confirmada sem sinal, está só no
 * aparelho e AINDA NÃO foi registrada pelo servidor (``data``/``em``: o dia,
 * em Brasília, e o instante dela); ``sem_localizacao``: a liberada pelo
 * supervisor, quando o servidor mandar a marca (nunca aparece como
 * localizada). */
export type Chegada = {
  id?: number; hora: string; data?: string; em?: number; guardada?: boolean; sem_localizacao?: boolean;
};

export type LocalDaCarteira = {
  id: number;
  nome: string;
  entrada: string | null;
  entrada_nome: string | null;
  chegada: Chegada | null;
  /** A chegada de quem assumiu este aparelho, pela chave da pessoa. */
  chegadas_operadores?: Record<string, Chegada>;
};

export type Vocabulario = Record<string, string>;

export type DadosDoTurno = {
  usuario: number;
  agora: string;
  tarefas: Tarefa[];
  versoes: Record<string, Versao>;
  pontos: Record<string, Ponto>;
  preventivas: Preventiva[];
  motivos: Vocabulario;
  motivos_atraso: Vocabulario;
  motivos_nao_feito: Vocabulario;
  motivos_atraso_ordem?: string[];
  motivos_nao_feito_ordem?: string[];
  motivos_troca: Vocabulario;
  motivos_troca_ordem?: string[];
  tolerancia_atraso_min: number;
  locais: LocalDaCarteira[];
  situacoes: Vocabulario;
  ocorrencias: OcorrenciaDoPonto[];
  /** A operação em que alguém assumiu o celular compartilhado (preenchido no
   *  aparelho, ``comOperador``). */
  operando_local?: number;
};

export type LinksDoCampo = {
  ler_qr: string; site: string; instalar: string; passagem: string | null; chamados: string | null;
};

export type RespostaDoTurno = { dados: DadosDoTurno; links: LinksDoCampo };

/** O motivo de ir a outra área (troca de área, 27/10/2026). */
export type Troca = { motivo: string; rotulo: string; texto?: string; em?: number };

/** O motivo de um item "Não deu". */
export type MotivoNaoDeu = {
  motivo: string; rotulo: string; texto?: string; material_id?: number; material_nome?: string;
};
