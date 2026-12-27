// Os dados das telas da conta, dos avisos e do Início (Fase 6a), como a API
// /api/v1 entrega. As datas e as horas já vêm escritas como a tela antiga
// escreve.

export type Numero = { rotulo: string; n: number; tom: string; icone: string; url: string };

export type ItemDaFila = {
  situacao: string; situacao_rotulo: string; tipo_rotulo: string; numero: string;
  titulo: string; local: string; prazo: string; link: string;
};

export type Atalho = { nome: string; icone: string; url: string; texto: string };

export type DadosDoInicio = {
  /** O recado de quem foi trazido de volta ao Início (o flash da antiga). */
  recados?: { tipo: string; texto: string }[];
  primeiro_nome: string; saudacao?: string; data: string; perfil: string; locais_na_carteira: number | null;
  abrir_chamado: string | null; numeros: Numero[]; primeiro: ItemDaFila[]; fila: string;
  atalhos: Atalho[];
  administrador: { empresas: string; clientes: string; estados: string; locais: string; pessoas: string } | null;
};

export type Aviso = { id: number; titulo: string; mensagem: string; nao_lido: boolean; em: string };

/** O alerta FIXO do sino (teste 360-2): demanda aberta num local sem ninguém
 * para ser avisado. Só some quando alguém passa a cuidar do local. */
export type AlertaFixo = {
  local_id: number; local: string; texto: string;
  chamados: { numero: string; titulo: string; link: string }[]; mais_chamados: number;
  ligar: string; demandas: string;
};

export type DadosDosAvisos = {
  avisos: Aviso[]; nao_lidos: number;
  fixos?: AlertaFixo[];
  quem_pode_cuidar?: { id: number; nome: string; perfil: string }[];
  pessoas?: string;
};

/** ``aviso``: só quando a segunda etapa é obrigatória no perfil e ainda não
 * está ativa — é o porquê de a trava ter trazido a pessoa para esta tela. */
export type DadosDaSeguranca = { ativo: boolean; aviso?: string };

/** O segredo da segunda etapa: só na memória da tela, até ativar ou sair. */
export type CodigoNovo = { segredo: string; qr: string };

export type DadosDaTrocaDeSenha = { primeiro_acesso: boolean; minimo: number };
