// As páginas do portal do cliente (Fase 5): cada uma busca os dados na API
// (o mesmo endereço da tela antiga abaixo de /api/v1, com a mesma query
// string) e desenha a tela. Este arquivo é o ponto de entrada do pedaço
// "portal" do build (carregado só quando uma destas telas abre).
import { useQuery } from '@tanstack/react-query';
import { useLocation, useParams } from 'react-router';
import { buscarEu } from '../api';
import { Pagina } from '../cadastros/comum';
import {
  ChamadoDoPortal, CobrancaDoPortal, CobrancasDoPortal, InicioDoPortal, LocalDoPortal, RelatorioDoPortal,
  RelatoriosDoPortal,
} from './Portal';
import { FaixaDaPrevia, Previa } from './previa';
import type {
  DadosDaCobranca, DadosDasCobrancas, DadosDoChamado, DadosDoInicio, DadosDoLocal, DadosDoRelatorio,
  DadosDosAvisos, DadosDosRelatorios,
} from './tipos';

/** Toda tela do portal: se é o administrador no "Ver como" de um cliente, ela
 *  diz que é a prévia e desliga os envios. */
function ComPrevia({ children }: { children: React.ReactNode }) {
  const eu = useQuery({ queryKey: ['eu'], queryFn: buscarEu, staleTime: Infinity }).data;
  const previa = !!eu?.cliente && !!eu.ver_como;
  return <Previa.Provider value={previa}>{previa && <FaixaDaPrevia />}{children}</Previa.Provider>;
}

export function PaginaInicio() {
  const { search } = useLocation();
  return <ComPrevia><Pagina<DadosDoInicio> api={`/cliente/${search}`}>{(d) => <InicioDoPortal dados={d} />}</Pagina></ComPrevia>;
}

export function PaginaLocal() {
  const { id } = useParams();
  const { search } = useLocation();
  return <ComPrevia><Pagina<DadosDoLocal> api={`/cliente/locais/${id}${search}`}>{(d) => <LocalDoPortal dados={d} />}</Pagina></ComPrevia>;
}

export function PaginaChamado() {
  const { id } = useParams();
  return <ComPrevia><Pagina<DadosDoChamado> api={`/cliente/chamados/${id}`}>{(d) => <ChamadoDoPortal dados={d} />}</Pagina></ComPrevia>;
}

export function PaginaRelatorios() {
  return <ComPrevia><Pagina<DadosDosRelatorios> api="/cliente/relatorios">{(d) => <RelatoriosDoPortal dados={d} />}</Pagina></ComPrevia>;
}

export function PaginaRelatorio() {
  const { id, mes } = useParams();
  return <ComPrevia><Pagina<DadosDoRelatorio> api={`/cliente/relatorios/${id}/${encodeURIComponent(mes || '')}`}>{(d) => <RelatorioDoPortal dados={d} />}</Pagina></ComPrevia>;
}

export function PaginaCobrancas() {
  const { search } = useLocation();
  return <ComPrevia><Pagina<DadosDasCobrancas | DadosDosAvisos> api={`/cliente/cobrancas${search}`}>{(d) => <CobrancasDoPortal dados={d} />}</Pagina></ComPrevia>;
}

export function PaginaCobranca() {
  const { id } = useParams();
  return <ComPrevia><Pagina<DadosDaCobranca> api={`/cliente/cobrancas/${id}`}>{(d) => <CobrancaDoPortal dados={d} />}</Pagina></ComPrevia>;
}
