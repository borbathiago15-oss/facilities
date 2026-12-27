// As páginas da rotina dos locais (Fase 3b): cada uma busca os dados na API
// (o mesmo endereço da tela antiga abaixo de /api/v1, com a mesma query
// string) e desenha a tela. Este arquivo é o ponto de entrada do pedaço
// "rotas" do build (carregado só quando uma destas telas abre).
import { useQuery } from '@tanstack/react-query';
import { useRef } from 'react';
import { useLocation, useParams } from 'react-router';
import { chamar } from '../api';
import { Pagina } from '../cadastros/comum';
import { Dia, Execucao, Feriados } from './Acompanhamento';
import { AoVivo, INTERVALO_AO_VIVO } from './AoVivo';
import { Biblioteca, Inicio, Local } from './Inicio';
import { Modelo } from './Modelo';
import { ImportarPlano } from './Plano';
import { Aplicar, RotaPronta } from './Prontas';
import { Rota } from './Rota';
import type {
  DadosAoVivo, DadosDaBiblioteca, DadosDaExecucao, DadosDaRota, DadosDaRotaPronta, DadosDeAplicar, DadosDoDia,
  DadosDoInicio, DadosDoLocal, DadosDoModelo, DadosDoPlano, DadosDosFeriados,
} from './tipos';

export function PaginaInicio() {
  return <Pagina<DadosDoInicio> api="/rotas/inicio">{(d) => <Inicio dados={d} />}</Pagina>;
}

export function PaginaLocal() {
  const { id } = useParams();
  return <Pagina<DadosDoLocal> api={`/rotas/locais/${id}`}>{(d) => <Local dados={d} />}</Pagina>;
}

export function PaginaBiblioteca() {
  return <Pagina<DadosDaBiblioteca> api="/rotas/biblioteca">{(d) => <Biblioteca dados={d} />}</Pagina>;
}

export function PaginaRotaPronta() {
  const { id } = useParams();
  return <Pagina<DadosDaRotaPronta> api={`/rotas/biblioteca/rotas/${id || 'nova'}`}>{(d) => <RotaPronta dados={d} />}</Pagina>;
}

export function PaginaAplicar() {
  const { id } = useParams();
  const { search } = useLocation();
  return <Pagina<DadosDeAplicar> api={`/rotas/locais/${id}/rota-pronta${search}`}>{(d) => <Aplicar dados={d} />}</Pagina>;
}

export function PaginaImportarPlano() {
  const { id } = useParams();
  return <Pagina<DadosDoPlano> api={`/rotas/locais/${id}/importar-plano`}>{(d) => <ImportarPlano dados={d} />}</Pagina>;
}

export function PaginaModelo() {
  const { id } = useParams();
  return <Pagina<DadosDoModelo> api={`/rotas/modelos/${id}`}>{(d) => <Modelo dados={d} />}</Pagina>;
}

export function PaginaRota() {
  const { id } = useParams();
  return <Pagina<DadosDaRota> api={`/rotas/${id}`}>{(d) => <Rota dados={d} />}</Pagina>;
}

export function PaginaFeriados() {
  const { id } = useParams();
  const { search } = useLocation();
  return <Pagina<DadosDosFeriados> api={`/rotas/locais/${id}/feriados${search}`}>{(d) => <Feriados dados={d} />}</Pagina>;
}

export function PaginaDia() {
  const { id } = useParams();
  const { search } = useLocation();
  return <Pagina<DadosDoDia> api={`/rotas/locais/${id}/dia${search}`}>{(d) => <Dia dados={d} />}</Pagina>;
}

export function PaginaExecucao() {
  const { id } = useParams();
  return <Pagina<DadosDaExecucao> api={`/rotas/execucoes/${id}`}>{(d) => <Execucao dados={d} />}</Pagina>;
}

/** Rotas ao vivo: busca ao abrir e de novo a cada minuto (e quando a aba
 * volta a ser vista). A primeira busca garante as tarefas de hoje no
 * servidor; as seguintes só leem (``atualizando=1``). Se uma atualização
 * falha, a tela fica com o que já tinha e avisa. */
export function PaginaAoVivo() {
  const { search } = useLocation();
  const api = `/rotas/ao-vivo${search}`;
  const jaBuscou = useRef<string | null>(null);
  const q = useQuery({
    queryKey: ['rotas-ao-vivo', api],
    queryFn: () => {
      const soLer = jaBuscou.current === api;
      jaBuscou.current = api;
      return chamar<DadosAoVivo>(soLer ? `${api}${search ? '&' : '?'}atualizando=1` : api);
    },
    gcTime: 0,
    staleTime: 0,
    retry: false,
    refetchInterval: INTERVALO_AO_VIVO,
  });
  if (q.data) {
    return <AoVivo dados={q.data} atualizando={q.isFetching} aoAtualizar={() => { q.refetch(); }} falhou={q.isRefetchError} />;
  }
  if (q.isPending) return <p className="text-muted" role="status">Carregando…</p>;
  return (
    <div role="alert">
      <p>{q.error?.message}</p>
      <button className="btn btn-primary" type="button" onClick={() => q.refetch()}>Tentar de novo</button>
    </div>
  );
}
