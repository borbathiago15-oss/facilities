// Celular compartilhado do armazém (regra do dono do produto, 28/12/2026): a
// pessoa escolhe o nome e a rota/turno neste aparelho, sem sair e entrar no
// aplicativo. A conta aberta continua sendo quem autoriza; o nome escolhido
// só diz a QUEM cada registro é atribuído.
//
// A escolha mora no aparelho (por conta) e vai JUNTO de cada registro no
// momento em que ele é feito — inclusive o que fica na fila sem sinal: o que
// sobe depois da troca continua de quem fez.
import { chamar, ErroDaApi } from '../api';
import { useSyncExternalStore } from 'react';

export type Operador = {
  /** O número do registro da troca no servidor; ``null``: escolhido sem sinal,
   *  ainda não registrado (vai junto do primeiro envio). */
  id: number | null;
  local_id: number;
  local: string;
  /** ``f<cadastro da equipe>`` ou ``u<login>``. */
  chave: string;
  nome: string;
  user_id: number | null;
  funcionario_id: number | null;
  rota_id: number | null;
  rota: string | null;
  turno: string | null;
  /** O horário do turno escolhido ("06:00"). */
  inicio?: string | null;
  fim?: string | null;
  /** O instante da troca (ISO). */
  em: string;
  /** A troca anterior deste aparelho, que esta encerra. */
  anterior?: number | null;
};

export type PessoaDaLista = {
  chave: string; nome: string; funcao: string; user_id: number | null; funcionario_id: number | null;
};
export type RotaDaLista = { id: number; nome: string; turno: string; inicio: string; fim: string };
export type LocalDosOperadores = { id: number; nome: string; pessoas: PessoaDaLista[]; rotas: RotaDaLista[] };
export type ListaDeOperadores = { usuario: number; locais: LocalDosOperadores[] };

/** Depois disso a escolha não vale mais: o nome de ontem não assina o
 *  registro de hoje sem ninguém perceber. */
export const VALIDADE_DO_OPERADOR_MS = 16 * 60 * 60000;

export const chaveOperador = (conta: number) => `trino-operador-${conta}`;

const ouvintes = new Set<() => void>();
function avisar() { ouvintes.forEach((f) => f()); }

function texto(conta: number): string {
  try { return localStorage.getItem(chaveOperador(conta)) || ''; } catch { return ''; }
}

function ler(bruto: string, agora: number): Operador | null {
  try {
    const op = JSON.parse(bruto) as Operador | null;
    if (!op || !op.chave || !op.local_id) return null;
    return agora - Date.parse(op.em) < VALIDADE_DO_OPERADOR_MS ? op : null;
  } catch { return null; }
}

/** Quem está operando este aparelho (``null``: os registros são da conta). */
export function lerOperador(conta: number, agora = Date.now()): Operador | null {
  return ler(texto(conta), agora);
}

export function gravarOperador(conta: number, op: Operador | null) {
  try {
    if (op) localStorage.setItem(chaveOperador(conta), JSON.stringify(op));
    else localStorage.removeItem(chaveOperador(conta));
  } catch { /* aparelho sem espaço: vale a conta */ }
  avisar();
}

/** O operador na tela, atualizado quando a escolha muda. */
export function useOperador(conta: number): Operador | null {
  const bruto = useSyncExternalStore(
    (f) => { ouvintes.add(f); return () => { ouvintes.delete(f); }; },
    () => texto(conta),
  );
  return ler(bruto, Date.now());
}

/** O que cada registro leva ao servidor: a troca já registrada
 *  (``assumido_id``) ou a feita sem sinal (``operador``). Registro de outra
 *  operação não leva nada: é da conta aberta. */
export function envioDoOperador(op: Operador | null, localId: number | null | undefined): Record<string, unknown> {
  if (!op || op.local_id !== localId) return {};
  if (op.id) return { assumido_id: op.id };
  return { operador: { local: op.local_id, chave: op.chave, rota_id: op.rota_id,
                       anterior: op.anterior ?? null, em: op.em } };
}

function registrar(op: Pick<Operador, 'local_id' | 'chave' | 'rota_id' | 'anterior' | 'em'>) {
  return chamar<{ operador: Operador }>('/campo/operador', {
    method: 'POST',
    body: JSON.stringify({ local: op.local_id, chave: op.chave, rota_id: op.rota_id,
                           anterior: op.anterior ?? null, em: op.em }),
  });
}

/** Assume o aparelho. Sem sinal, a troca fica no aparelho e é registrada
 *  quando o sinal voltar; a recusa do servidor é devolvida como erro. */
export async function assumir(
  conta: number, local: LocalDosOperadores, pessoa: PessoaDaLista, rota: RotaDaLista | null,
): Promise<Operador> {
  const atual = lerOperador(conta);
  const escolha: Operador = {
    id: null, local_id: local.id, local: local.nome, chave: pessoa.chave, nome: pessoa.nome,
    user_id: pessoa.user_id, funcionario_id: pessoa.funcionario_id,
    rota_id: rota?.id ?? null, rota: rota?.nome ?? null, turno: rota?.turno ?? null,
    inicio: rota?.inicio ?? null, fim: rota?.fim ?? null,
    em: new Date().toISOString(), anterior: atual?.id ?? atual?.anterior ?? null,
  };
  try {
    const { operador } = await registrar(escolha);
    gravarOperador(conta, operador);
    return operador;
  } catch (e) {
    if ((e as ErroDaApi).status !== 0) throw e;
    gravarOperador(conta, escolha);
    return escolha;
  }
}

/** Volta os registros para a conta aberta no aparelho. Sem sinal, a escolha
 *  sai do aparelho e o turno anterior fica sem a hora de encerramento. */
export async function voltarParaAConta(conta: number): Promise<void> {
  const atual = lerOperador(conta);
  gravarOperador(conta, null);
  const id = atual?.id ?? atual?.anterior;
  if (!id) return;
  await chamar('/campo/operador', { method: 'POST', body: JSON.stringify({ encerrar: id }) }).catch(() => {});
}

/** A troca feita sem sinal, registrada assim que houver (a hora é a da troca). */
export async function sincronizarOperador(conta: number): Promise<void> {
  const op = lerOperador(conta);
  if (!op || op.id || navigator.onLine === false) return;
  try {
    const { operador } = await registrar(op);
    // Só se ninguém trocou enquanto o pedido ia.
    if (lerOperador(conta)?.em === op.em) gravarOperador(conta, operador);
  } catch { /* segue no aparelho: vai junto do próximo envio */ }
}
