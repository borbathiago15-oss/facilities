// O que a API das telas dos Cadastros entrega (facilities/telas/cadastros.py).

export type Id = { id: number; nome: string };

// ── Cadastros ────────────────────────────────────────────────────────────

/** O contrato da operação e a marca de teste, que a API manda em toda operação. */
export type DaOperacao = {
  contrato?: string | null; contrato_id?: number | null;
  de_teste?: boolean; de_teste_marcada?: boolean; selo_de_teste?: string | null;
};
export type ContratoParaEscolher = { id: number; nome: string; unico?: boolean };
export type OperacaoDoCliente = DaOperacao & { id: number; nome: string; estado: string | null; ativo?: boolean; pessoas?: number };
export type ContratoDoCliente = { id: number; nome: string; ativo: boolean; unico: boolean; operacoes: OperacaoDoCliente[] };

export type DadosDoInicio = {
  locais: (DaOperacao & { id: number; nome: string; cliente: string | null; estado: string | null })[];
  e_admin: boolean;
  pode_novo_contrato: boolean;
  n_empresas: number;
  n_clientes: number;
  n_estados: number;
  links: { locais_admin: string };
};

export type Empresa = { id: number; nome: string; cnpj: string; ativo: boolean };
export type DadosDasEmpresas = { empresas: Empresa[] };

export type Cliente = {
  id: number; nome: string; centro_custo: string; empresa_id: number; gerente_id: number | null;
  gerente: string | null; ativo: boolean; prazo_pedido_insumo_horas: number | null;
  mostrar_nome_executor: boolean; regua: Record<string, number>; prazos: Record<string, number>;
  locais: OperacaoDoCliente[];
  contratos?: ContratoDoCliente[];
  de_teste_marcada?: boolean;
  selo_de_teste?: string | null;
  /** Onde a foto de conclusão do chamado é obrigatória (teste 360-2). */
  foto_conclusao?: { tipos: string[]; areas: number[] };
  /** As áreas dos locais deste cliente ("Local · Área"). */
  areas?: Id[];
};
export type DadosDosClientes = {
  clientes: Cliente[];
  empresas: { id: number; nome: string; ativo: boolean }[];
  gerentes: Id[];
  tipos_ocorrencia: [string, string][];
  /** O SLA padrão (minutos) de cada categoria de aviso do QR: vale para o
   *  cliente que deixa o campo vazio. */
  prazos_padrao?: Record<string, number>;
  prioridades: [string, string][];
  categorias_de_chamado?: [string, string][];
  regua_padrao: Record<string, number>;
  pode_mostrar_nome: boolean;
};

export type DadosDosEstados = { estados: { id: number; nome: string; sigla: string; ativo: boolean }[] };

export type Ponto = {
  id: number; nome: string; descricao: string; ativo: boolean; equipamento_id: number | null;
  equipamento: string | null;
  // O código impresso embaixo do QR, o endereço público dele e o da etiqueta.
  codigo: string; link_publico: string; etiqueta: string; etiqueta_previa: string;
};
export type Equipamento = {
  id: number; nome: string; patrimonio: string; fabricante: string; modelo: string; ativo: boolean;
};
export type Ambiente = {
  id: number; nome: string; descricao: string; ativo: boolean; pontos: Ponto[]; equipamentos: Equipamento[];
};
export type Setor = { id: number; nome: string; ativo: boolean; ambientes: Ambiente[] };
export type DadosDoLocal = {
  local: DaOperacao & { id: number; nome: string; cliente: string | null; estado: string | null; subcentro: string };
  setores: Setor[];
  todos_setores: { id: number; nome: string; ambientes: Id[] }[];
  com_inativos: boolean;
  pode_alterar: boolean;
  links: { etiquetas: string; etiquetas_previa: string };
};

export type DadosDaTrilha = {
  local: Id | null;
  entidade: string | null;
  entidades: [string, string][];
  eventos: {
    id: number; entidade: string; acao: string; entidade_id: number; quando: string; autor: string;
    com_antes: boolean; mudancas: [string, string, string][];
  }[];
};

// ── Cliente, centro de custo, áreas e rotas ──────────────────────────────

export type DadosDosCentrosClientes = {
  clientes: { id: number; nome: string; selo_de_teste?: string | null; centros: (DaOperacao & { id: number; nome: string; centro_custo: string })[] }[];
  pode_criar: boolean;
};

export type DadosDoCentrosCliente = {
  cliente: Id;
  centros: (DaOperacao & { id: number; nome: string; centro_custo: string; areas: number; rotas: number })[];
  estados: Id[];
  contratos?: ContratoParaEscolher[];
};

export type DadosDoCentro = {
  local: {
    id: number; nome: string; centro_custo: string; cliente: Id | null; marcada: boolean;
    marcada_em: string | null;
    /** "189,90", como vem no campo; '' sem referência. */
    valor_cobertura?: string;
  };
  aba: string;
  areas: {
    id: number; nome: string; numero: number; entrada: boolean; checklist_id: number | null;
    codigo: string; link_publico: string; etiqueta: string; etiqueta_previa: string;
    /** Teste de estresse 2: o nome do checklist atual, o modelo que a área
     *  pede (pelo nome, pelo ambiente ou pelo setor), o alerta quando os dois
     *  não combinam e o que o "Usar o sugerido" manda. */
    checklist?: string | null; sugerido?: string | null; sugerido_por?: string | null;
    alerta?: { tipo: 'incompativel' | 'sem_palavra' | 'sem_checklist'; texto: string } | null;
    trocar_para?: number | null;
  }[];
  checklists: Id[];
  /** Os modelos da biblioteca da Trino que o centro ainda não copiou:
   *  escolher um na área copia o modelo para o centro. */
  biblioteca?: Id[];
  raio: number;
  rotas: { id: number; nome: string; turno: string; inicio: string; fim: string; ativa: boolean; areas: number; tolerancia_min?: number }[];
  /** A criação simples da rota: a tolerância que vem preenchida e o prazo
   *  (SLA) dos avisos do público pelo QR do cliente, por categoria. */
  tolerancia_padrao?: number;
  sla?: { tipo: string; rotulo: string; prazo: string; origem: string }[];
  sla_onde?: string | null;
  links: { etiquetas: string; etiquetas_previa: string };
};

export type DadosDaRota = {
  local: Id;
  rota: { id: number; nome: string; turno: string; inicio: string; fim: string; dias: string[]; tolerancia_min?: number };
  /** ``dia_seguinte``: no turno noturno, o horário depois da meia-noite. */
  linhas: { hora: string; item_id: number; area: string; checklist: string; dia_seguinte?: boolean;
    /** Tirar este horário tira a área da rota, de todos os turnos. */
    sai_de_todos?: boolean }[];
  areas: Id[];
  /** Os outros turnos da mesma rota modelo (nomes). */
  outros_turnos?: string[];
  /** O ``id`` é o do login, ou ``'f<id>'`` para o ASG sem login. */
  pessoas: { id: number | string; nome: string }[];
  escalados: { nome: string; desde: string }[];
  hoje: string;
  vazias: number;
  links: { avancado: string };
};

// ── Novo contrato e convites ─────────────────────────────────────────────

export type Passos = { atual: number; local: Id | null; cliente: Id | null };
/** ``pessoas``: todo mundo do local, cada um uma vez; ``convites``: dessas
 *  pessoas, quantas ainda não aceitaram o convite (teste de estresse 3: a
 *  convidada era somada como pessoa E como convite). ``equipe``: as contas do
 *  local — quem trabalha nele E os ``contatos`` do cliente (o gestor do
 *  portal ligado ao local). */
export type Andamento = { pontos: number; entrada: boolean; rotas: number; equipe: number; convites: number; contatos?: number; pessoas?: number;
  /** A equipe da operação, com e sem login (a conta da tela "Equipe"). */
  pessoas_na_equipe?: number;
  pendencias?: Pendencia[]; implantacao?: { completa: boolean; concluida_em: string | null } };

/** Um item que falta para concluir a implantação, com a ação e o caminho. */
export type Pendencia = { chave: string; falta: string; acao: string; link?: string | null; rotulo_do_link?: string | null };

export type DadosDoNovoContrato = {
  clientes: {
    id: number; nome: string; centro_custo: string; logo: string | null;
    selo_de_teste?: string | null;
    locais: (DaOperacao & { id: number; nome: string; andamento: Andamento })[];
  }[];
  pode_criar: boolean;
  empresas: Id[];
  passos: Passos;
};

export type DadosDoNovoLocal = {
  cliente: { id: number; nome: string; logo: string | null };
  estados: Id[];
  pode_logo: boolean;
  contratos?: ContratoParaEscolher[];
  contrato_padrao_id?: number | null;
  passos: Passos;
};

export type DadosDaEstrutura = {
  local: Id;
  setores: { id: number; nome: string; ambientes: { nome: string; pontos: { numero: number; nome: string; entrada: boolean; codigo: string; link_publico: string; etiqueta: string; etiqueta_previa: string }[] }[] }[];
  andamento: Andamento;
  passos: Passos;
  links: { importar: string; etiquetas: string; etiquetas_previa: string; rotas: string };
};

export type DadosDaEquipe = {
  local: { id: number; nome: string; cliente_id: number | null; cliente?: string | null };
  perfis: [string, string][];
  eu: { nome: string; e_admin: boolean; papel?: string };
  /** A quem cada função pode responder — a tabela que o servidor confere
   *  (teste de estresse 4). */
  superiores_por_perfil?: Record<string, string[]>;
  // ``pendente``: convidada que ainda não aceitou o convite (teste 360-3).
  // Só quem cuida do cliente deste local (teste de estresse).
  /** ``papel``: o perfil interno — o encarregado só é oferecido como superior
   *  quando a função escolhida é ASG. */
  superiores: { id: number; nome: string; perfil: string; papel?: string; pendente?: boolean }[];
  /** O único encarregado deste local (aceito ou com o convite pendente): vem
   *  escolhido em "Responde a" quando a função é ASG. */
  encarregado_do_local?: number | null;
  // Os locais do cliente deste local; os dos outros clientes, à parte.
  locais: Id[];
  outros_locais?: { cliente: string; locais: Id[] }[];
  clientes: Id[];
  convites: { id: number; nome: string; perfil: string; situacao: string }[];
  equipe: {
    id: number; nome: string; perfil: string; locais: number[]; locais_nomes: string[];
    todos_os_locais: boolean; pode_alterar: boolean; pendente?: boolean;
    /** Conta do PORTAL DO CLIENTE (o gestor do lado do cliente), mostrada
     *  como "Contato do cliente": o nome do cliente cujos locais ela vê.
     *  ``locais_nomes`` são os locais de que ela é o contato (vazio = todos). */
    portal?: string;
  }[];
  andamento?: Andamento;
  pendencias?: Pendencia[];
  passos: Passos;
  links: { concluir: string };
};

export type ConviteCriado = {
  convite: { nome: string; email: string };
  perfil: string;
  locais: string[];
  enviado: boolean | null;
  link: string;
  whatsapp: string;
  email: string;
  local: Id | null;
  passos: Passos | null;
};

export type DadosDosConvites = {
  convites: {
    id: number; nome: string; email: string; perfil: string; situacao: string; onde: string;
    criado_por: string; criado_em: string;
  }[];
  /** Quem pode configurar a passagem (R10): os encarregados da carteira. */
  encarregados: { id: number; nome: string; locais: string; autorizado: boolean }[];
};

// A tela das etiquetas de QR do local (teste 360-2): a prévia e o arquivo.
export type EtiquetaDoQr = {
  id: number; nome: string; ambiente: string; setor: string; codigo: string; numero: number | null;
  entrada: boolean; link_publico: string;
  /** A linha "ambiente · setor" pronta, a mesma do PDF ('' não ganha linha). */
  onde: string;
  // As casas do QR, linha a linha ('1' = escura): as mesmas do PDF.
  qr: string[];
};
/** As linhas "Cliente:/Contrato:/Operação:" e os textos fixos da etiqueta, os
 *  mesmos do PDF (facilities/cadastros/etiquetas.py). */
export type TextosDaEtiqueta = {
  linhas: { rotulo: string; valor: string }[]; faixa_da_entrada: string; rodape: string;
};
export type DadosDasEtiquetas = {
  local: Id;
  cliente: string | null;
  contrato?: string | null;
  textos: TextosDaEtiqueta;
  so_alguns: boolean;
  etiquetas: EtiquetaDoQr[];
  links: { abrir: string; baixar: string; todas: string; local: string };
};
