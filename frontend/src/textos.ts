// Os textos que se repetem em toda tela, escritos de um jeito só (teste 360,
// 27/12/2026). É a MESMA regra de `facilities/textos.py`.

/** O que a tela escreve quando NÃO HÁ o dado (nota, média, percentual, tempo
 *  médio): nunca "0,0", que é uma nota; nunca um campo vazio, que não diz
 *  nada. Zero só aparece quando o zero foi medido. */
export const SEM_DADOS = 'Sem dados';

/** "1 aviso", "3 avisos": a contagem com a palavra no número certo, no lugar
 *  do "aviso(s)" que a tela escrevia. `nenhum`: o texto do zero ("nenhum
 *  aviso"); sem ele, "0 avisos". */
export function plural(n: number, um: string, varios: string, nenhum?: string): string {
  if (!n && nenhum !== undefined) return nenhum;
  return `${n} ${n === 1 ? um : varios}`;
}

/** Só a palavra, no número certo ("operação" / "operações"). */
export function palavra(n: number, um: string, varios: string): string {
  return n === 1 ? um : varios;
}

/** O valor, ou "Sem dados" quando ele não existe (nulo, indefinido, vazio ou
 *  o "—" que a API antiga mandava). Zero é dado: aparece. */
export function ouSemDados(valor: string | number | null | undefined, sufixo = ''): string {
  if (valor === null || valor === undefined || valor === '' || valor === '—') return SEM_DADOS;
  return `${valor}${sufixo}`;
}
