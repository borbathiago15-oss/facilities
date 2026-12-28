// As contas da tela "Armazenamento de fotos" (sem React, para testar sozinhas).
import type { PainelDoArmazenamento } from './tipos';

/** 0 → "0 KB"; 1536 → "1,5 KB"; 3_500_000 → "3,3 MB"; em pt-BR. */
export function tamanho(bytes: number): string {
  const unidades = ['KB', 'MB', 'GB', 'TB'];
  let v = bytes / 1024;
  let i = 0;
  while (v >= 1024 && i < unidades.length - 1) {
    v /= 1024;
    i += 1;
  }
  const casas = v >= 100 || v === 0 ? 0 : 1;
  return `${v.toLocaleString('pt-BR', { minimumFractionDigits: casas, maximumFractionDigits: casas })} ${unidades[i]}`;
}

export const SEM_TAMANHO = 'tamanho não anotado';

/** O peso de um conjunto de fotos em que `semTamanho` delas não têm o tamanho
 * anotado (tamanho desconhecido não é zero): sem nenhum byte conhecido, diz
 * "tamanho não anotado" em vez de "0 KB"; com parte conhecida, "pelo menos". */
export function peso(bytes: number, semTamanho = 0): string {
  if (!semTamanho) return tamanho(bytes);
  return bytes ? `pelo menos ${tamanho(bytes)}` : SEM_TAMANHO;
}

export function fotos(n: number): string {
  return `${n.toLocaleString('pt-BR')} ${n === 1 ? 'foto' : 'fotos'}`;
}

/** Quantas fotos passaram do prazo, e quanto pesam (ver `peso`). Um pedaço
 * de frase, sem ponto: a tela põe o ponto final. */
export function resumoDoPrazo(p: PainelDoArmazenamento['pendentes']): string {
  if (!p.fotos) return 'nenhuma foto passou do prazo';
  return `${fotos(p.fotos)} (${peso(p.bytes, p.sem_tamanho)})`;
}

/** Largura da barra de cada mês, em % do maior mês (o maior = 100). */
export function barras(meses: { bytes: number }[]): number[] {
  const maior = Math.max(0, ...meses.map((m) => m.bytes));
  return meses.map((m) => (maior ? Math.round((m.bytes / maior) * 100) : 0));
}

/** O que impede começar agora, ou null se pode. */
export function porQueNaoComeca(d: PainelDoArmazenamento): string | null {
  if (!d.destino.disponivel) return 'O destino do arquivo não está configurado neste servidor.';
  if (d.em_andamento) return 'Já há um arquivamento em andamento.';
  if (!d.pendentes.fotos) return `Nenhuma foto com mais de ${d.dias} dias.`;
  return null;
}

/** "120 de 300 fotos (40%)". */
export function progresso(arquivadas: number, previstas: number): string {
  const pct = previstas ? Math.min(100, Math.round((arquivadas / previstas) * 100)) : 100;
  return `${arquivadas.toLocaleString('pt-BR')} de ${fotos(previstas)} (${pct}%)`;
}

export function diasValidos(texto: string, min: number, max: number): number | null {
  if (!/^\d+$/.test(texto.trim())) return null;
  const n = Number(texto.trim());
  return n >= min && n <= max ? n : null;
}
