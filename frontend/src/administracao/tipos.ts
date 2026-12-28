// Os dados das telas das pessoas e dos locais do administrador (Fase 6a),
// como a API /api/v1/admin/... entrega. A leitura nunca traz senha nem hash.

export type Pessoa = {
  id: number; nome: string; email: string; perfil: string; perfil_rotulo: string;
  ativo: boolean; todos_os_locais: boolean; superior_id: number | null;
  cliente_id: number | null; locais: number[]; locais_nomes: string[]; permissoes: string[];
  segunda_etapa: boolean; propria: boolean; alcance: string; cadeia: { nome: string; perfil: string }[];
  // "Ver como": a equipe ativa (fora a própria conta, outro administrador e o cliente).
  pode_ver_como: boolean;
  /** O "Ver como" desta pessoa é somente leitura (a conta de cliente). */
  ver_como_so_ver?: boolean;
  /** Convidada que ainda não criou a senha (teste 360-3). */
  convite_pendente?: boolean;
};

/** Uma linha do registro do "Ver como": quem viu como quem, quando e como saiu. */
export type RegistroDoVerComo = {
  id: number; admin: string; pessoa: string; perfil: string; inicio: string;
  fim: string | null; como_terminou: string | null; agir: boolean; envios: number;
};

export type DadosDasPessoas = {
  pessoas: Pessoa[];
  locais: { id: number; nome: string; ativo: boolean }[];
  perfis: [string, string][];
  permissoes: [string, string][];
  /** ``papel``: o perfil interno — o encarregado só é oferecido como superior de um ASG. */
  superiores: { id: number; nome: string; perfil: string; papel?: string; pendente?: boolean }[];
  /** A quem cada perfil pode responder — a tabela que o servidor confere
   *  (teste de estresse 4). */
  superiores_por_perfil?: Record<string, string[]>;
  clientes: { id: number; nome: string }[];
  ver_como: RegistroDoVerComo[];
};

/** A senha temporária recém-criada: só na memória da tela, até sair dela. */
export type SenhaNova = { texto: string; senha: string };

export type Local = {
  id: number; nome: string; centro_de_custo: string; endereco: string;
  /** Custo de referência de uma cobertura, como no campo ("189,90" ou ''). */
  valor_cobertura?: string;
  responsavel_id: number | null; responsavel: string | null;
  cliente_id: number | null; cliente: string | null;
  estado_id: number | null; estado: string | null; ativo: boolean;
  contrato?: string | null; contrato_id?: number | null;
  de_teste_marcada?: boolean; selo_de_teste?: string | null;
  responsavel_ativo?: boolean; pessoas?: number;
  links: { estrutura: string; passagem: string };
};

export type DadosDosLocais = {
  locais: Local[];
  // ``pendente``: convidado que ainda não aceitou o convite (teste 360-3).
  gestores: { id: number; nome: string; pendente?: boolean }[];
  clientes: { id: number; nome: string; ativo: boolean; contratos?: { id: number; nome: string }[] }[];
  estados: { id: number; nome: string; ativo: boolean }[];
  links: { empresas: string; clientes: string; estados: string };
};
