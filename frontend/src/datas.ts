// As datas relativas ("hoje", "ontem", "amanhã") escritas de um jeito só
// (teste 360, 27/12/2026). É a MESMA regra de `facilities/tempo.py`
// (`dia_relativo`): só é "hoje" o que é do dia de hoje EM BRASÍLIA — não no
// fuso do aparelho, que pode estar em outro estado ou com o relógio errado.

const FUSO = 'America/Sao_Paulo';

/** O dia de hoje em Brasília, "aaaa-mm-dd". `agora`: para o teste. */
export function hojeEmBrasilia(agora: Date = new Date()): string {
  // "en-CA" escreve aaaa-mm-dd.
  return new Intl.DateTimeFormat('en-CA', {
    timeZone: FUSO, year: 'numeric', month: '2-digit', day: '2-digit',
  }).format(agora);
}

/** O dia (em Brasília) de um instante ISO ("2026-12-27T01:30:00Z"). Um
 *  "aaaa-mm-dd" puro passa direto: é uma data, não tem fuso para converter. */
export function diaDe(instante: string): string {
  if (/^\d{4}-\d{2}-\d{2}$/.test(instante)) return instante;
  const d = new Date(instante);
  return Number.isNaN(d.getTime()) ? '' : hojeEmBrasilia(d);
}

function dias(a: string, b: string): number {
  const [aa, am, ad] = a.split('-').map(Number);
  const [ba, bm, bd] = b.split('-').map(Number);
  return Math.round((Date.UTC(aa, am - 1, ad) - Date.UTC(ba, bm - 1, bd)) / 86400000);
}

/** "dd/mm/aaaa" de um "aaaa-mm-dd". */
export function dataBr(dia: string): string {
  const [a, m, d] = dia.split('-');
  return a && m && d ? `${d}/${m}/${a}` : dia;
}

/** O dia como a tela escreve: "hoje", "ontem", "amanhã" — ou a data
 *  (dd/mm/aaaa) quando não é nenhum dos três. `dia`: "aaaa-mm-dd" ou um
 *  instante ISO. Nunca devolve "hoje" para o que não é de hoje. */
export function diaRelativo(dia: string | null | undefined, agora: Date = new Date()): string {
  if (!dia) return '';
  const d = diaDe(dia);
  if (!d) return '';
  const diferenca = dias(d, hojeEmBrasilia(agora));
  if (diferenca === 0) return 'hoje';
  if (diferenca === -1) return 'ontem';
  if (diferenca === 1) return 'amanhã';
  return dataBr(d);
}

/** O dia (ou o instante) é de hoje, em Brasília? */
export function eHoje(dia: string | null | undefined, agora: Date = new Date()): boolean {
  return !!dia && diaDe(dia) === hojeEmBrasilia(agora);
}
