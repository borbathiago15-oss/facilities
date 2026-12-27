// As páginas dos relatórios do cliente (Fase 4c): cada uma busca os dados na
// API (o mesmo endereço da tela antiga abaixo de /api/v1, com a mesma query
// string) e desenha a tela. Este arquivo é o ponto de entrada do pedaço
// "relatorios" do build (carregado só quando uma destas telas abre).
import { useLocation, useParams } from 'react-router';
import { Pagina } from '../cadastros/comum';
import { InicioDosRelatorios, PreviaDoRelatorio, RelatorioDoCliente } from './Relatorios';
import { CumprimentoDoSla } from './Sla';
import type { DadosDaPrevia, DadosDoInicio, DadosDoRelatorio, DadosDoSla } from './tipos';

export function PaginaInicio() {
  const { search } = useLocation();
  return <Pagina<DadosDoInicio> api={`/relatorios/${search}`}>{(d) => <InicioDosRelatorios dados={d} />}</Pagina>;
}

export function PaginaCliente() {
  const { id, mes } = useParams();
  return <Pagina<DadosDoRelatorio> api={`/relatorios/cliente/${id}/${encodeURIComponent(mes || '')}`}>{(d) => <RelatorioDoCliente dados={d} />}</Pagina>;
}

/** A prévia "como o cliente vê" (teste 360): só leitura. */
export function PaginaPrevia() {
  const { id, mes } = useParams();
  const { search } = useLocation();
  return <Pagina<DadosDaPrevia> api={`/relatorios/cliente/${id}/${encodeURIComponent(mes || '')}/previa${search}`}>{(d) => <PreviaDoRelatorio dados={d} />}</Pagina>;
}

/** O cumprimento do SLA dos avisos pelo QR (teste de estresse). */
export function PaginaSla() {
  const { search } = useLocation();
  return <Pagina<DadosDoSla> api={`/relatorios/sla${search}`}>{(d) => <CumprimentoDoSla dados={d} />}</Pagina>;
}
