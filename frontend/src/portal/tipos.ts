// Os dados das telas do portal do cliente (Fase 5), como a API
// /api/v1/cliente/... entrega: as datas, as horas e as notas já escritas
// como a tela antiga escreve, e só o que a antiga mostra ao cliente.
import type { Acompanhamento } from '../Responsavel';
import type { CorpoDoRelatorio, SemNota } from '../relatorios/tipos';

export type { Acompanhamento, SemNota };
/** Por que a lista está vazia e o que fazer (``portal.servico.lista_vazia_do_cliente``
 *  e ``avisos_vazios``). */
export type Vazio = { motivo: string; acao: string };
export type Selo = { classe: string; texto: string };
export type Nota = { texto: string; faixa: string } | null;
export type Abas = { cobrancas: string; qr: string };
/** [rótulo, endereço, ativo] — os botões de filtro das telas antigas. */
export type Filtro = [string, string, boolean];

export type CobrancaNaLista = {
  id: number; numero: string; titulo: string; local: string; prazo: string; situacao: Selo; url: string;
  /** Quem resolve (a função, sem o nome de quem é da equipe), a previsão e o
   *  próximo passo (``portal.servico.acompanhamento_da_cobranca_para_o_cliente``). */
  acompanhamento?: Acompanhamento | null;
};

export type DadosDoInicio = {
  de: string; ate: string; de_br: string; ate_br: string;
  cobrancas: CobrancaNaLista[];
  linhas: {
    id: number; nome: string; nota: Nota; sem_nota?: SemNota | null; abertos: number; avisos_qr?: number;
    atrasados?: number; atrasados_texto?: string; url: string;
    /** O selo "Teste — fora dos indicadores" da operação de teste. */
    de_teste?: string | null;
  }[];
  links: { cobrancas: string };
};

export type Foto = { id: number; url: string; alt: string };

export type DadosDoLocal = {
  local: { id: number; nome: string }; de: string; ate: string; de_br?: string; ate_br?: string;
  nota: Nota; sem_nota?: SemNota | null;
  /** [["Cliente:", nome], ["Contrato:", nome], ["Operação:", nome]]. */
  cabecalho?: [string, string][];
  de_teste?: string | null;
  /** ``pct``: "Sem dados" quando não há o que medir (não é 0%). */
  indicadores: { chave: string; rotulo: string; pct: string; base: string }[];
  chamados: {
    id: number; numero: string; titulo: string; situacao: string; atrasado: boolean; fotos: number; quando: string; url: string;
    /** As fotos do chamado que o cliente pode ver (as mesmas da contagem). */
    fotos_lista?: (Foto & { legenda: string })[];
    /** Do chamado em aberto: quem resolve, a previsão e o próximo passo. */
    acompanhamento?: Acompanhamento | null;
  }[];
  execucoes: { id: number; onde: string; detalhe: string; nao_conformes: number; fotos: Foto[] }[];
  visitas: { id: number; nome: string; detalhe: string; nao_conformes: number; fotos: Foto[] }[];
  documentos: { id: number; modelo: string; nome: string; url: string }[];
  links: { inicio: string; cobrar: string };
};

export type DadosDoChamado = {
  id: number; numero: string; titulo: string; situacao: string; categoria: string; onde: string | null;
  aberto_em: string; prazo: string; aguardando: boolean; resolvido_em: string | null; solucao: string | null;
  fotos: (Foto & { legenda: string })[];
  acompanhamento?: Acompanhamento | null;
  local: { id: number; nome: string };
  links: { inicio: string; local: string; cobrar: string };
};

export type DadosDosRelatorios = {
  relatorios: { id: number; mes: string; local: string; url: string; pdf: string }[];
};

export type DadosDoRelatorio = {
  local: { id: number; nome: string }; mes: string; nome_do_mes: string; recado: string;
  corpo: CorpoDoRelatorio;
  links: { inicio: string; pdf: string; xlsx: string };
};

/** Uma conta de cliente que o administrador pode abrir na prévia (só leitura). */
export type ContaDaPrevia = { id: number; nome: string; cliente: string; url: string };

export type AvisoPeloQr = {
  id: number; status: string; situacao: string; titulo: string; onde: string; texto: string | null; quando: string;
  // Do cliente:
  resolvido?: string | null; resolucao?: string | null;
  /** O que quem resolve decidiu sobre o aviso, quando e o recado. */
  decisao?: { rotulo: string; quando: string; recado: string | null } | null;
  // Da equipe:
  atrasada?: boolean; responsavel?: string | null; url?: string;
  /** Do aviso em aberto: quem resolve, a previsão e o próximo passo (para o
   *  cliente, a função no lugar do nome). Nulo no aviso que já teve desfecho. */
  acompanhamento?: Acompanhamento | null;
  /** Quem avisou mandou foto; ``foto`` é o endereço dela para quem pode ver
   *  (a equipe e o cliente têm cada um o seu). */
  tem_foto?: boolean; foto?: string | null;
};

export type DadosDosAvisos = {
  aba: 'qr'; situacao: string; filtros: Filtro[]; avisos: AvisoPeloQr[]; abas: Abas;
  vazio?: Vazio | null;
};

export type DadosDasCobrancas = {
  aba: 'cobrancas';
  locais: { id: number; nome: string }[];
  cobrancas: CobrancaNaLista[];
  minimo: string; minimo_br: string; local_escolhido: number | null; abrir_aberto: boolean;
  abas: Abas;
  vazio?: Vazio | null;
};

export type Evento = { id: number; quando: string; autor: string; tipo: string; prazo: string | null; texto: string | null };

export type DadosDaCobranca = {
  id: number; numero: string; titulo: string; local: string; situacao: Selo; prazo: string;
  respondida: boolean; aberta: boolean; minimo: string; minimo_br: string;
  eventos: Evento[];
  acompanhamento?: Acompanhamento | null;
  /** Aberta e sem ninguém da equipe ligado à operação para responder. */
  sem_quem_responda?: boolean;
  links: { cobrancas: string };
};
