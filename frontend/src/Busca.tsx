// A busca das listas longas, um jeito só para o sistema inteiro (auditoria
// tela a tela, 27/12/2026: listas de dezenas de linhas sem como achar uma).
//
// A regra da casa: toda lista que pode passar de `LISTA_LONGA` linhas tem o
// campo de busca em cima dela. A busca é feita na tela (os dados já estão
// nela), sem olhar maiúsculas nem acentos, e TODAS as palavras digitadas têm
// de aparecer ("armazem 1" acha "GL Armazém 1"). O contador diz quantas
// linhas ficaram, e a lista vazia por causa da busca diz isso — não fica um
// vazio mudo.
//
//   const { busca, setBusca, achados } = useBusca(linhas, (x) => [x.nome, x.cliente]);
//   <CampoBusca id="busca-x" rotulo="Buscar operação" dica="Nome ou cliente"
//     busca={busca} aoMudar={setBusca} achados={achados.length} total={linhas.length}
//     um="operação" varios="operações" />
//   {achados.length === 0 && busca.trim() ? <SemResultado busca={busca} dica="…" /> : …}
import { useMemo, useState } from 'react';
import { chave } from './nomes';
import { plural } from './textos';

/** A partir de quantas linhas a lista ganha a busca. */
export const LISTA_LONGA = 8;

/** Os `textos` (campos de uma linha) têm todas as palavras da `busca`?
 *  Sem olhar maiúsculas, acentos nem pontuação. Busca vazia acha tudo. */
export function acha(textos: Array<string | number | null | undefined>, busca: string): boolean {
  const palavras = chave(busca).split(' ').filter(Boolean);
  if (!palavras.length) return true;
  const onde = chave(textos.filter((t) => t !== null && t !== undefined && t !== '').join(' '));
  return palavras.every((p) => onde.includes(p));
}

/** O estado da busca de uma lista: o texto digitado e as linhas que ficam. */
export function useBusca<T>(itens: readonly T[], textosDe: (item: T) => Array<string | number | null | undefined>) {
  const [busca, setBusca] = useState('');
  // `textosDe` costuma ser uma função escrita na hora: a conta depende só da
  // lista e do texto digitado.
  // eslint-disable-next-line react-hooks/exhaustive-deps
  const achados = useMemo(() => itens.filter((item) => acha(textosDe(item), busca)), [itens, busca]);
  return { busca, setBusca, achados, buscando: busca.trim() !== '' };
}

type CampoBuscaProps = {
  /** O id do campo (único na tela). */
  id: string;
  /** O rótulo visível: "Buscar operação". */
  rotulo: string;
  /** O que dá para digitar: "Nome, cliente ou contrato". */
  dica: string;
  busca: string;
  aoMudar: (texto: string) => void;
  achados: number;
  total: number;
  /** A palavra da contagem: "operação" / "operações". */
  um: string;
  varios: string;
  /** Mostrar mesmo em lista curta (padrão: só a partir de `LISTA_LONGA`). */
  sempre?: boolean;
};

/** O campo de busca com o contador ("3 de 42 operações"). Em lista curta
 *  não aparece (a menos de `sempre`), para não poluir a tela de quem tem
 *  cinco linhas. */
export function CampoBusca({ id, rotulo, dica, busca, aoMudar, achados, total, um, varios, sempre }: CampoBuscaProps) {
  if (!sempre && total < LISTA_LONGA && !busca.trim()) return null;
  return (
    <div className="d-flex flex-wrap gap-2 align-items-center mb-2" role="search">
      <label className="form-label small fw-semibold mb-0" htmlFor={id}>{rotulo}</label>
      <input className="form-control w-auto flex-grow-1" style={{ minWidth: '10rem', maxWidth: '100%' }} type="search" id={id}
        value={busca} onChange={(ev) => aoMudar(ev.target.value)} placeholder={dica} maxLength={100} autoComplete="off" />
      <span className="small text-muted" role="status" data-testid={`${id}-achados`}>
        {busca.trim() ? `${achados} de ${plural(total, um, varios)}` : plural(total, um, varios)}
      </span>
    </div>
  );
}

/** A lista ficou vazia POR CAUSA da busca: diz isso, e o que tentar. */
export function SemResultado({ busca, dica, limpar }: { busca: string; dica: string; limpar?: () => void }) {
  return (
    <div className="fc-vazio" data-testid="busca-sem-resultado">
      Nada encontrado com “{busca.trim()}”. Confira a grafia ou busque por outro dado: {dica}.
      {limpar && <> <button type="button" className="btn btn-link btn-sm p-0 align-baseline" onClick={limpar}>Limpar a busca</button></>}
    </div>
  );
}
