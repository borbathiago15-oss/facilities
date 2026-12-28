// O nome de um lugar, escrito de um jeito só (teste 360, 27/12/2026). É a
// MESMA regra de `facilities/nomes.py` — leia o cabeçalho de lá. Os casos de
// `nomes.casos.json` rodam nos dois lados, para um não se afastar do outro.
//
// O que a tela faz com isto: em vez de `{t.ambiente} · {t.ponto}` (que no
// cadastro simplificado sai "Banheiro 01 · Banheiro 01"), escreve
// `{juntar(t.ambiente, t.ponto)}`.

export const SEPARADOR = ' · ';

/** Os nomes dos três níveis de cima, como a tela escreve (decisão do dono,
 *  27/12/2026): Cliente › Contrato › Operação. A operação é o cadastro que
 *  antes aparecia como "Local", "Contrato" ou "Centro de custo". */
export const ROTULO_CLIENTE = 'Cliente';
export const ROTULO_CONTRATO = 'Contrato';
export const ROTULO_OPERACAO = 'Operação';

type Parte = string | null | undefined | false;

const PONTAS = /^[\s·\-–—/|,;:]+|[\s·\-–—/|,;:]+$/g;

/** O nome reduzido ao que importa para comparar: sem acento, em minúsculas,
 *  só letras e números, um espaço entre as palavras. */
export function chave(texto: Parte): string {
  return String(texto || '').normalize('NFD').replace(/\p{Mn}/gu, '').toLowerCase()
    .replace(/[^\p{L}\p{N}]+/gu, ' ').trim();
}

/** Os dois textos são o mesmo nome (sem ligar para caixa, acento, espaço e
 *  pontuação)? Vazio não é igual a nada. */
export function mesmoNome(a: Parte, b: Parte): boolean {
  const ka = chave(a);
  return !!ka && ka === chave(b);
}

function limpo(texto: Parte): string {
  return String(texto || '').replace(/\s+/g, ' ').replace(PONTAS, '');
}

function pedacos(partes: Parte[]): string[] {
  const saida: string[] = [];
  for (const parte of partes) {
    if (parte === null || parte === undefined || parte === false) continue;
    for (const pedaco of String(parte).split('·')) {
      const p = limpo(pedaco);
      if (p && chave(p)) saida.push(p);
    }
  }
  return saida;
}

/** As palavras de `menor` aparecem, juntas e na ordem, dentro de `maior`
 *  (que tem mais palavras)? Só número não conta. */
function contido(menor: string, maior: string): boolean {
  const a = menor.split(' ');
  const b = maior.split(' ');
  if (!menor || a.length >= b.length || !/\p{L}/u.test(menor)) return false;
  for (let i = 0; i + a.length <= b.length; i += 1) {
    if (a.every((palavra, n) => b[i + n] === palavra)) return true;
  }
  return false;
}

/** Os segmentos que `juntar` escreve, na ordem, já sem repetição. */
export function segmentos(...partes: Parte[]): string[] {
  const ps = pedacos(partes);
  const chaves = ps.map((p) => chave(p));
  const saida: string[] = [];
  const vistos = new Set<string>();
  ps.forEach((pedaco, i) => {
    const k = chaves[i];
    if (vistos.has(k)) return;
    // O nível de cima já escrito dentro de um nível de baixo não repete.
    if (chaves.slice(i + 1).some((depois) => contido(k, depois))) return;
    vistos.add(k);
    saida.push(pedaco);
  });
  return saida;
}

/** Os níveis de um lugar numa linha só, do geral para o específico, sem
 *  repetir nome e com separador de verdade. */
export function juntar(...partes: Parte[]): string {
  return segmentos(...partes).join(SEPARADOR);
}

/** O complemento de um título: `partes` juntas, sem o que o título já diz.
 *  Devolve '' quando não sobra nada. */
export function semRepetir(titulo: Parte, ...partes: Parte[]): string {
  const doTitulo = pedacos([titulo]).map((p) => chave(p));
  return segmentos(...partes)
    .filter((p) => !doTitulo.includes(chave(p)) && !doTitulo.some((t) => contido(chave(p), t)))
    .join(SEPARADOR);
}
