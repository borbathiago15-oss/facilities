// "Atrasado agora" — a conta única do sistema (facilities/atrasos.py, teste
// de estresse 3): as paradas da rota e as demandas com o prazo vencido em
// cada local. O Painel, o Rotas ao vivo, a Equipe de hoje e o portal do
// cliente escrevem o mesmo número e a mesma frase, que vêm prontos da API.
import { Ir } from './cadastros/comum';

export type AtrasoDoLocal = {
  /** Paradas da rota atrasadas no dia operacional de agora. */
  paradas: number;
  /** Demandas com o prazo vencido (chamados, avisos, visitas, pedidos, cobranças). */
  demandas: number;
  total: number;
  /** "2 paradas da rota e 1 chamado" — a frase pronta. */
  texto: string;
  url_demandas?: string | null;
  url_paradas?: string | null;
};

/** A linha "Atrasado agora: …" de um local; nada atrasado, nada na tela. */
export function AtrasadoAgora({ atraso, id, nome }: { atraso?: AtrasoDoLocal | null; id: string | number; nome?: string }) {
  if (!atraso || !atraso.total) return null;
  return (
    <p className="small mb-2" data-testid={`atrasado-agora-${id}`}>
      <span className="badge fc-dem fc-dem-atrasada">Atrasado agora</span>{' '}
      {nome && <b>{nome}: </b>}{atraso.texto}
      {atraso.url_demandas && <> · <Ir href={atraso.url_demandas}>ver as demandas atrasadas</Ir></>}
      {atraso.url_paradas && <> · <Ir href={atraso.url_paradas}>ver as rotas ao vivo</Ir></>}
    </p>
  );
}
