// O "Meu dia" da tela inicial de quem está no posto (teste de persona,
// 27/12/2026): o horário de hoje, o endereço da operação e quem é o
// supervisor — os dados vêm de `facilities/campo/meu_dia.py`.
//
// As frases com "hoje", "ontem" e "amanhã" são escritas AQUI, com o relógio
// de quem lê (em Brasília, `datas.ts`), e não copiadas do servidor: a cópia
// guardada no aparelho, aberta sem sinal no dia seguinte, não pode dizer
// "hoje" para o horário de ontem.
import { dataBr, diaDe, diaRelativo, hojeEmBrasilia } from '../datas';
import type { HorarioDoDia, MeuDia } from './tipos';

/** "segunda-feira" de um "aaaa-mm-dd" (o dia é uma data: não tem fuso). */
export function diaDaSemana(dia: string): string {
  const d = new Date(`${dia}T12:00:00Z`);
  if (Number.isNaN(d.getTime())) return '';
  return new Intl.DateTimeFormat('pt-BR', { weekday: 'long', timeZone: 'UTC' }).format(d);
}

function diaSeguinte(dia: string): string {
  const d = new Date(`${dia}T12:00:00Z`);
  d.setUTCDate(d.getUTCDate() + 1);
  return d.toISOString().slice(0, 10);
}

/** "das 07:00 às 15:00" — e, no turno que vira a noite, os dois dias: "das
 *  22:00 de ontem às 06:00 de hoje" (ninguém lê 22h como a hora de chegar
 *  hoje). */
export function textoDoHorario(h: HorarioDoDia, agora: Date = new Date()): string {
  if (!h.vira_o_dia || !h.dia) return `das ${h.inicio} às ${h.fim}`;
  return `das ${h.inicio} de ${diaRelativo(h.dia, agora)} às ${h.fim} de ${diaRelativo(diaSeguinte(h.dia), agora)}`;
}

/** De que dia é o "Meu dia" que a tela tem: "hoje", "ontem" ou a data. */
export function diaDoMeuDia(m: Pick<MeuDia, 'data'>, agora: Date = new Date()): string {
  const dia = m.data ? diaDe(m.data) : '';
  return !dia || dia === hojeEmBrasilia(agora) ? 'hoje' : diaRelativo(dia, agora);
}

/** O rótulo do horário: "Horário de hoje" só quando os dados são de hoje. */
export function rotuloDoHorario(m: Pick<MeuDia, 'data'>, agora: Date = new Date()): string {
  return `Horário de ${diaDoMeuDia(m, agora)}`;
}

/** O aviso de quem NÃO tem escala hoje: diz isso e qual é o próximo dia de
 *  trabalho ("amanhã (28/12, segunda-feira), das 07:00 às 15:00"). Com
 *  escala hoje, null. */
export function avisoDoMeuDia(m: MeuDia, agora: Date = new Date()): string | null {
  if (m.tem_escala_hoje) return null;
  if (!m.proximo) return m.aviso;
  const dia = diaDoMeuDia(m, agora);
  const naEscala = dia === 'hoje' ? 'Você não está na escala de hoje.' : `Você não estava na escala de ${dia}.`;
  const quando = diaRelativo(m.proximo.dia, agora);
  const semana = diaDaSemana(m.proximo.dia);
  const data = /^\d/.test(quando) ? `${quando} (${semana})` : `${quando} (${dataBr(m.proximo.dia).slice(0, 5)}, ${semana})`;
  const horas = Array.from(new Set(m.proximo.horarios.map((h) => textoDoHorario(h, agora)))).join(' e ');
  const onde = m.operacoes.length > 1 ? `, em ${m.operacoes.map((o) => o.local).join(' e ')}` : '';
  return `${naEscala} Seu próximo dia de trabalho: ${data}${horas ? `, ${horas}` : ''}${onde}.`;
}
