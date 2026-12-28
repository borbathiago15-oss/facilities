// O início do aplicativo visto por quem assumiu o celular compartilhado: a
// chegada, as contagens e o "Meu dia" são DESSA pessoa e da rota/turno que ela
// escolheu — nunca os da conta aberta no aparelho nem os de outro turno. Sai
// só do que já veio do servidor, então vale também sem sinal.
import type { Operador } from './operador';
import type { InicioDoCampo, LocalDoTurno, MeuDia } from './tipos';

export type InicioVisto = {
  dados: InicioDoCampo;
  /** Operações da conta que saem da tela enquanto alguém opera em outra. */
  ocultas: number;
};

export function inicioDoOperador(d: InicioDoCampo, op: Operador | null, dia: string): InicioVisto {
  const cartao = op ? d.turno.find((l) => l.local_id === op.local_id) : undefined;
  if (!op || !cartao) return { dados: d, ocultas: 0 };
  const n = cartao.por_rota?.[String(op.rota_id)] ?? { total: 0, abertas: 0, de_ontem: 0 };
  const chegada = cartao.chegadas_operadores?.[op.chave] ?? null;
  const situacao: LocalDoTurno['situacao'] = chegada ? 'chegou' : cartao.entrada ? 'sem_chegada' : 'sem_entrada';
  const meu: LocalDoTurno = {
    ...cartao,
    situacao,
    chegou_as: chegada?.hora ?? null,
    chegou_dia: chegada?.dia ?? null,
    tarefas: n.total,
    abertas: n.abertas,
    de_ontem: n.de_ontem,
    url: situacao === 'sem_chegada' ? d.links.ler_qr : cartao.url_turno ?? cartao.url,
  };
  return {
    ocultas: d.turno.length - 1,
    dados: {
      ...d,
      turno: [meu],
      meu_dia: meuDiaDoOperador(d, op, meu, dia),
      ocorrencias: d.ocorrencias.map((o) => ({ ...o, sua: !!op.user_id && o.responsavel_id === op.user_id })),
    },
  };
}

/** O "Meu dia" de quem assumiu: o horário do turno escolhido, o endereço e o
 *  supervisor da operação. */
function meuDiaDoOperador(d: InicioDoCampo, op: Operador, l: LocalDoTurno, dia: string): MeuDia | null {
  const posto = l.posto ?? d.meu_dia?.operacoes.find((o) => o.local_id === op.local_id);
  if (!posto) return null;
  const horarios = op.rota && op.inicio && op.fim ? [{
    local_id: op.local_id, rotulo: op.rota, turno: op.turno ?? '', inicio: op.inicio, fim: op.fim,
    dia, de_ontem: false, vira_o_dia: false, texto: `das ${op.inicio} às ${op.fim}`,
  }] : [];
  return {
    data: dia, tem_escala_hoje: true, aviso: null, proximo: null,
    operacoes: [{ local_id: op.local_id, local: l.local, onde: posto.onde, horarios,
                  endereco: posto.endereco, supervisor: posto.supervisor }],
  };
}
