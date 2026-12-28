import { QueryClient, QueryClientProvider } from '@tanstack/react-query';
import { render, screen, waitFor, within } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { MemoryRouter, Route, Routes, useLocation } from 'react-router';
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import { App } from '../App';
import type { CorpoDoRelatorio } from '../relatorios/tipos';
import {
  ChamadoDoPortal, CobrancaDoPortal, CobrancasDoPortal, InicioDoPortal, LocalDoPortal, RelatorioDoPortal,
  RelatoriosDoPortal,
} from './Portal';
import type {
  Acompanhamento, DadosDaCobranca, DadosDasCobrancas, DadosDoChamado, DadosDoInicio, DadosDoLocal, DadosDosAvisos,
} from './tipos';

let chamadas: { url: string; init?: RequestInit }[] = [];
let respostas: Record<string, { status: number; corpo: unknown }> = {};
const PADRAO = { status: 200, corpo: { recados: [{ tipo: 'success', texto: 'Cobrança CB-00009 enviada à coordenação da operação.' }], destino: '/novo/cliente/cobrancas/9' } };
beforeEach(() => {
  chamadas = [];
  respostas = {};
  vi.spyOn(window, 'scrollTo').mockImplementation(() => {});
  vi.spyOn(globalThis, 'fetch').mockImplementation(async (url, init) => {
    chamadas.push({ url: String(url), init });
    const r = respostas[String(url)] || PADRAO;
    return new Response(JSON.stringify(r.corpo), { status: r.status });
  });
});
afterEach(() => vi.restoreAllMocks());

function Onde() {
  const l = useLocation();
  return <span data-testid="onde">{l.pathname + l.search}</span>;
}

function abrir(no: React.ReactNode, url = '/') {
  return render(
    <MemoryRouter initialEntries={[url]}>
      <Routes><Route path="*" element={<>{no}<Onde /></>} /></Routes>
    </MemoryRouter>);
}

const SELO = { classe: 'text-bg-primary', texto: 'Respondida — confirme ou reabra' };
const COB = { id: 9, numero: 'CB-00009', titulo: 'Vidros', local: 'CD 1', prazo: '05/11/2026', situacao: SELO, url: '/novo/cliente/cobrancas/9' };

/** O acompanhamento como o servidor manda ao cliente: a função no lugar do
 * nome de quem é da equipe (``portal.servico``), a previsão e o próximo passo. */
function acompanha(extra: Partial<Acompanhamento> = {}): Acompanhamento {
  return {
    responsavel: { id: null, nome: 'Equipe da operação', rotulo: 'Equipe da operação', papel: 'encarregado',
      regra: 'encarregado da operação', atribuido: true, motivo: null, acao: null, acompanha: null },
    previsao: { quando: null, texto: 'Respondida em 02/11/2026 (o prazo era 05/11/2026)', tem: true, vencida: false, motivo: null, acao: null },
    proximo_passo: 'Leia a resposta e confirme que ficou bom, ou reabra com uma data nova.', ...extra };
}
const SEM_PREVISAO = { quando: null, texto: 'Sem previsão', tem: false, vencida: false,
  motivo: 'este chamado não tem prazo combinado', acao: 'Se precisar de uma data, abra uma cobrança com o prazo que você quer.' };

function inicio(extra: Partial<DadosDoInicio> = {}): DadosDoInicio {
  return {
    de: '2026-10-04', ate: '2026-11-02', de_br: '04/10/2026', ate_br: '02/11/2026', cobrancas: [COB],
    linhas: [{ id: 3, nome: 'CD 1', nota: { texto: '85,3 · Boa', faixa: 'boa' }, abertos: 2, url: '/novo/cliente/locais/3?de=2026-10-04&ate=2026-11-02' },
      { id: 4, nome: 'CD 2', nota: null, abertos: 0, url: '/novo/cliente/locais/4?de=2026-10-04&ate=2026-11-02' }],
    links: { cobrancas: '/novo/cliente/cobrancas' }, ...extra };
}

function local(extra: Partial<DadosDoLocal> = {}): DadosDoLocal {
  return {
    local: { id: 3, nome: 'CD 1' }, de: '2026-10-04', ate: '2026-11-02', nota: { texto: '85,3 · Boa', faixa: 'boa' },
    de_br: '04/10/2026', ate_br: '02/11/2026', cabecalho: [['Cliente:', 'Grupo GL'], ['Contrato:', 'Logística'], ['Operação:', 'CD 1']], de_teste: null,
    indicadores: [{ chave: 'aderencia', rotulo: 'Aderência à rota', pct: '50,0%', base: '1 de 2' },
      { chave: 'visitas', rotulo: 'Visitas conformes', pct: 'Sem dados', base: 'nada a medir' }],
    chamados: [{ id: 7, numero: 'CH-00007', titulo: 'Lâmpada', situacao: 'Atrasado', atrasado: true, fotos: 2, quando: 'prazo 01/11 10:00', url: '/novo/cliente/chamados/7',
      fotos_lista: [{ id: 21, url: '/cliente/fotos/chamado/21', alt: 'Foto do problema', legenda: 'Antes' },
        { id: 22, url: '/cliente/fotos/chamado/22', alt: 'Foto do serviço feito', legenda: 'Depois' }],
      acompanhamento: acompanha({ proximo_passo: 'A equipe vai atender o chamado.',
        previsao: { quando: '2026-11-01T13:00:00', texto: '01/11/2026 às 10:00', tem: true, vencida: true, motivo: null, acao: null } }) }],
    execucoes: [{ id: 5, onde: 'Banheiro · Pia', detalhe: 'Checklist · 01/11/2026 08:00 · Encarregado', nao_conformes: 1,
      fotos: [{ id: 11, url: '/cliente/fotos/checklist/11', alt: 'Foto depois do checklist' }] }],
    visitas: [], documentos: [{ id: 2, modelo: 'Checklist', nome: 'POP.pdf', url: '/cliente/documentos/2' }],
    links: { inicio: '/novo/cliente/', cobrar: '/novo/cliente/cobrancas?local=3' }, ...extra };
}

describe('suas operações', () => {
  it('mostra as cobranças em andamento, a nota e o período', async () => {
    abrir(<InicioDoPortal dados={inicio()} />, '/cliente/');
    // A língua é Cliente › Contrato › Operação: a tela não chama a operação de "local".
    expect(screen.getByRole('heading', { name: 'Suas operações' })).toBeInTheDocument();
    expect(screen.getByText(/Como está o serviço em cada operação/)).toBeInTheDocument();
    expect(document.body).not.toHaveTextContent(/[Ll]oca(l|is)\b/);
    expect(screen.getByText('Respondida — confirme ou reabra')).toHaveClass('text-bg-primary');
    expect(screen.getByText('85,3 · Boa')).toHaveClass('fc-nota-boa');
    // Sem nota e sem o porquê do servidor (resposta antiga): "Sem dados", nunca 0,0.
    expect(screen.getByTestId('nota-sem-dados')).toHaveTextContent('Sem dados: sem movimento no período');
    expect(document.body).not.toHaveTextContent('0,0');
    // A contagem no singular e no plural, sem "(s)".
    const emAberto = screen.getAllByTestId('em-aberto-do-local');
    expect(emAberto[0]).toHaveTextContent(/^2 chamados em aberto$/);
    expect(emAberto[1]).toHaveTextContent(/^nenhum chamado em aberto$/);
    expect(document.body).not.toHaveTextContent('(s)');
    expect(screen.queryByTestId('de-teste')).toBeNull();
    expect(screen.getByRole('link', { name: /Abrir uma cobrança/ })).toHaveAttribute('href', '/cliente/cobrancas');
    expect(screen.getByText(/Período de 04\/10\/2026 a 02\/11\/2026\./)).toBeInTheDocument();
    await userEvent.click(screen.getByRole('button', { name: 'Ver o período' }));
    expect(screen.getByTestId('onde')).toHaveTextContent('/cliente/?de=2026-10-04&ate=2026-11-02');
  });

  it('atrasado agora: os chamados e as cobranças do cliente com o prazo vencido, pela conta do sistema (teste de estresse 3)', () => {
    abrir(<InicioDoPortal dados={inicio({ linhas: [
      { id: 3, nome: 'CD 1', nota: null, abertos: 2, atrasados: 2, atrasados_texto: '1 chamado e 1 cobrança do cliente', url: '/novo/cliente/locais/3' },
      { id: 4, nome: 'CD 2', nota: null, abertos: 1, atrasados: 0, atrasados_texto: '', url: '/novo/cliente/locais/4' }] })} />, '/cliente/');
    const selos = screen.getAllByTestId('atrasado-agora-do-local');
    expect(selos).toHaveLength(1);
    expect(selos[0]).toHaveTextContent('Atrasado agora: 1 chamado e 1 cobrança do cliente');
    // Nada da operação interna: nem parada da rota, nem aviso pelo QR.
    expect(document.body).not.toHaveTextContent('parada');
  });

  it('sem nota: o local com movimento aparece "em andamento", não "sem movimento" (teste de estresse)', () => {
    const detalhe = 'Há movimento no período: 3 tarefas da rota a vencer. A nota só conta o que já venceu ou foi encerrado.';
    const { unmount } = abrir(<InicioDoPortal dados={inicio({ linhas: [
      { id: 5, nome: 'CD novo', nota: null, sem_nota: { situacao: 'em_andamento', texto: 'sem nota ainda', detalhe }, abertos: 0, url: '/novo/cliente/locais/5' },
      { id: 6, nome: 'CD parado', nota: null, sem_nota: { situacao: 'sem_movimento', texto: 'sem movimento no período', detalhe: '' }, abertos: 0, url: '/novo/cliente/locais/6' }] })} />);
    expect(screen.getByTestId('nota-em-andamento')).toHaveTextContent('em andamento, sem nota ainda');
    expect(screen.getByTestId('nota-em-andamento')).toHaveAttribute('title', detalhe);
    expect(screen.getByText('sem movimento no período')).toBeInTheDocument();
    unmount();
    // Na tela da operação, o porquê vem escrito.
    abrir(<LocalDoPortal dados={local({ nota: null, sem_nota: { situacao: 'em_andamento', texto: 'sem nota ainda', detalhe } })} />);
    expect(screen.getByTestId('sem-nota-detalhe')).toHaveTextContent(detalhe);
  });

  it('base pequena: o portal segue a régua do painel e não mostra nota enganosa (teste de estresse 2)', () => {
    const detalhe = 'Só 1 item apurado no período (aderência à rota: 0 de 1). A nota aparece com pelo menos 5 itens apurados ou quando o período fechar: com tão pouco, um item só decidiria a nota.';
    const pequena = { situacao: 'base_insuficiente' as const, texto: 'sem nota ainda: base pequena', detalhe };
    const { unmount } = abrir(<InicioDoPortal dados={inicio({ linhas: [
      { id: 5, nome: 'CD novo', nota: null, sem_nota: pequena, abertos: 1, avisos_qr: 2, url: '/novo/cliente/locais/5' }] })} />);
    expect(screen.getByTestId('nota-base-pequena')).toHaveTextContent('sem nota ainda: base pequena');
    expect(screen.getByTestId('nota-base-pequena')).toHaveAttribute('title', detalhe);
    expect(screen.queryByText(/Crítica/)).toBeNull();
    // O que está em aberto na operação: os chamados e os avisos pelo QR, cada um com o seu nome.
    expect(screen.getByTestId('em-aberto-do-local')).toHaveTextContent(/^1 chamado em aberto · 2 avisos pelo QR em aberto$/);
    unmount();
    abrir(<LocalDoPortal dados={local({ nota: null, sem_nota: pequena })} />);
    expect(screen.getByTestId('nota-base-pequena')).toBeInTheDocument();
    expect(screen.getByTestId('sem-nota-detalhe')).toHaveTextContent(detalhe);
  });

  it('sem operação nem cobrança: a tela diz por quê e o que fazer', () => {
    abrir(<InicioDoPortal dados={inicio({ linhas: [], cobrancas: [] })} />);
    expect(screen.getByTestId('portal-vazio')).toHaveTextContent(
      'Nenhuma operação ligada à sua conta ainda, por isso não há nota nem chamado para mostrar. Fale com o seu gerente na Trino para ligar a sua conta às operações do seu contrato.');
    expect(screen.queryByText('Cobranças em andamento')).toBeNull();
  });

  it('a operação de teste leva o selo "fora dos indicadores"; a de verdade, não', () => {
    abrir(<InicioDoPortal dados={inicio({ linhas: [
      { id: 3, nome: 'CD 1', nota: null, abertos: 0, de_teste: null, url: '/novo/cliente/locais/3' },
      { id: 8, nome: 'CD de teste', nota: null, abertos: 0, de_teste: 'Teste — fora dos indicadores', url: '/novo/cliente/locais/8' }] })} />);
    const selos = screen.getAllByTestId('de-teste');
    expect(selos).toHaveLength(1);
    expect(selos[0]).toHaveTextContent('Teste — fora dos indicadores');
    expect(selos[0].closest('a')).toHaveAttribute('href', '/cliente/locais/8');
  });

  it('a cobrança em andamento diz quem resolve (a função, sem nome), a previsão e o próximo passo', () => {
    abrir(<InicioDoPortal dados={inicio({ cobrancas: [{ ...COB, acompanhamento: acompanha() }] })} />);
    const linha = screen.getByRole('link', { name: /CB-00009/ });
    expect(within(linha).getByTestId('responsavel')).toHaveTextContent('Equipe da operação');
    expect(within(linha).getByTestId('previsao')).toHaveTextContent('Respondida em 02/11/2026 (o prazo era 05/11/2026)');
    expect(within(linha).getByTestId('proximo-passo')).toHaveTextContent('Leia a resposta e confirme que ficou bom, ou reabra com uma data nova.');
  });
});

describe('a operação', () => {
  it('mostra os indicadores, os chamados, os checklists e os POP/FIT do servidor', () => {
    abrir(<LocalDoPortal dados={local()} />, '/cliente/locais/3');
    // Cliente › Contrato › Operação, cada nível com o nome dele.
    expect(screen.getByTestId('cabecalho-da-operacao')).toHaveTextContent('Cliente: Grupo GLContrato: LogísticaOperação: CD 1');
    expect(screen.queryByTestId('de-teste')).toBeNull();
    expect(screen.getByText('50,0%')).toBeInTheDocument();
    // Sem o que medir: "Sem dados" e o porquê — nem 0%, nem travessão.
    const visitas = screen.getByTestId('indicador-visitas');
    expect(visitas).toHaveTextContent('Visitas conformesSem dadosnada a medir');
    expect(visitas).not.toHaveTextContent(/0,0|—/);
    expect(screen.getByText('Atrasado')).toHaveClass('fc-dem-atrasada');
    expect(screen.getByText('2 fotos')).toBeInTheDocument();
    expect(screen.getByText('1 item não conforme')).toBeInTheDocument();
    expect(document.body).not.toHaveTextContent(/\(s\)|\(ns\)/);
    expect(screen.getByAltText('Foto depois do checklist')).toHaveAttribute('src', '/cliente/fotos/checklist/11');
    expect(screen.getByRole('link', { name: /POP\.pdf/ })).toHaveAttribute('href', '/cliente/documentos/2');
    expect(screen.getByText('Nenhuma visita de supervisão feita nos últimos 30 dias.')).toBeInTheDocument();
    expect(screen.getByRole('link', { name: /Cobrar algo desta operação/ })).toHaveAttribute('href', '/cliente/cobrancas?local=3');
    expect(screen.getByRole('link', { name: 'Suas operações' })).toHaveAttribute('href', '/cliente/');
  });

  it('a foto do chamado fica à vista do cliente, pelo endereço do portal', () => {
    abrir(<LocalDoPortal dados={local()} />, '/cliente/locais/3');
    const fotos = screen.getByTestId('fotos-do-chamado-7');
    const antes = within(fotos).getByAltText('Foto do problema');
    expect(antes).toHaveAttribute('src', '/cliente/fotos/chamado/21');
    expect(antes.closest('a')).toHaveAttribute('href', '/cliente/fotos/chamado/21');
    expect(within(fotos).getByAltText('Foto do serviço feito')).toHaveAttribute('src', '/cliente/fotos/chamado/22');
    expect(fotos).toHaveTextContent('AntesDepois');
    // As miniaturas não ficam dentro do link da linha (link dentro de link).
    expect(screen.getByRole('link', { name: /CH-00007/ })).not.toContainElement(antes);
    // Tantas fotos quantas a contagem diz.
    expect(within(fotos).getAllByRole('img')).toHaveLength(2);
  });

  it('o chamado em aberto diz quem resolve, a previsão e o próximo passo; o resolvido, não', () => {
    const { unmount } = abrir(<LocalDoPortal dados={local()} />);
    const aberto = within(screen.getByTestId('chamado-7'));
    expect(aberto.getByTestId('responsavel')).toHaveTextContent('Equipe da operação');
    expect(aberto.getByTestId('previsao')).toHaveTextContent('01/11/2026 às 10:00');
    expect(aberto.getByTestId('proximo-passo')).toHaveTextContent('A equipe vai atender o chamado.');
    unmount();
    const resolvido = local().chamados[0];
    abrir(<LocalDoPortal dados={local({ chamados: [
      { ...resolvido, situacao: 'Resolvido — aguardando confirmação', atrasado: false, acompanhamento: null },
      { ...resolvido, id: 8, numero: 'CH-00008', fotos: 0, fotos_lista: [], acompanhamento: acompanha({ previsao: SEM_PREVISAO }) }] })} />);
    expect(within(screen.getByTestId('chamado-7')).queryByTestId('acompanhamento')).toBeNull();
    // Sem prazo combinado: "Sem previsão", com o motivo e o que fazer.
    const semPrazo = within(screen.getByTestId('chamado-8'));
    expect(semPrazo.getByTestId('sem-previsao')).toHaveTextContent('Sem previsão');
    expect(semPrazo.getByTestId('acompanhamento')).toHaveTextContent('este chamado não tem prazo combinado');
    expect(semPrazo.getByTestId('acompanhamento')).toHaveTextContent('Se precisar de uma data, abra uma cobrança com o prazo que você quer.');
    expect(screen.queryByTestId('fotos-do-chamado-8')).toBeNull();
  });

  it('a operação de teste leva o selo; a resposta antiga (sem cabeçalho) abre igual', () => {
    const { unmount } = abrir(<LocalDoPortal dados={local({ de_teste: 'Teste — fora dos indicadores' })} />);
    expect(within(screen.getByTestId('cabecalho-da-operacao')).getByTestId('de-teste')).toHaveTextContent('Teste — fora dos indicadores');
    unmount();
    const antiga = local();
    delete antiga.cabecalho; delete antiga.de_teste;
    antiga.chamados = antiga.chamados.map(({ fotos_lista: _f, acompanhamento: _a, ...resto }) => resto);
    abrir(<LocalDoPortal dados={antiga} />);
    expect(screen.queryByTestId('cabecalho-da-operacao')).toBeNull();
    expect(screen.getByText('2 fotos')).toBeInTheDocument();
    expect(screen.queryByTestId('fotos-do-chamado-7')).toBeNull();
    expect(screen.queryByTestId('acompanhamento')).toBeNull();
  });

  it('sem nada: os vazios e sem a seção dos POP/FIT', () => {
    abrir(<LocalDoPortal dados={local({ nota: null, chamados: [], execucoes: [], documentos: [] })} />);
    expect(screen.getByText('Nenhum chamado em aberto nem aberto nos últimos 90 dias nesta operação.')).toBeInTheDocument();
    expect(screen.getByText('Nenhum checklist feito nos últimos 30 dias.')).toBeInTheDocument();
    expect(screen.queryByText('Procedimentos (POP/FIT)')).toBeNull();
    expect(screen.getByTestId('nota-sem-dados')).toHaveTextContent('Sem dados: sem movimento no período');
  });
});

describe('o chamado', () => {
  const ch: DadosDoChamado = {
    id: 7, numero: 'CH-00007', titulo: 'Lâmpada', situacao: 'Aguardando peça', categoria: 'Elétrica', onde: null,
    aberto_em: '01/11/2026 08:00', prazo: '03/11/2026 08:00', aguardando: true, resolvido_em: null, solucao: null,
    fotos: [{ id: 4, url: '/cliente/fotos/chamado/4', alt: 'Foto do problema', legenda: 'Antes' }],
    local: { id: 3, nome: 'CD 1' }, links: { inicio: '/novo/cliente/', local: '/novo/cliente/locais/3', cobrar: '/novo/cliente/cobrancas?local=3' } };

  it('mostra só o que a antiga mostra', () => {
    abrir(<ChamadoDoPortal dados={ch} />);
    expect(screen.getByRole('heading', { name: 'CH-00007 · Lâmpada' })).toBeInTheDocument();
    expect(screen.getByText('(parado enquanto aguarda peça ou terceiro)')).toBeInTheDocument();
    expect(screen.queryByText('Onde')).toBeNull();
    expect(screen.queryByText('O que foi feito')).toBeNull();
    expect(screen.getByAltText('Foto do problema')).toHaveAttribute('src', '/cliente/fotos/chamado/4');
    expect(screen.getByRole('link', { name: 'CD 1' })).toHaveAttribute('href', '/cliente/locais/3');
    expect(screen.getByRole('link', { name: /Cobrar este assunto/ })).toHaveAttribute('href', '/cliente/cobrancas?local=3');
    expect(screen.getByRole('link', { name: 'Suas operações' })).toHaveAttribute('href', '/cliente/');
    // A resposta antiga, sem o acompanhamento, abre igual.
    expect(screen.queryByTestId('acompanhamento')).toBeNull();
  });

  it('em aberto: quem resolve (a função), a previsão e o que acontece agora', () => {
    abrir(<ChamadoDoPortal dados={{ ...ch, acompanhamento: acompanha({
      previsao: { quando: '2026-11-03T11:00:00', texto: '03/11/2026 às 08:00', tem: true, vencida: false, motivo: null, acao: null },
      proximo_passo: 'A equipe vai atender o chamado.' }) }} />);
    expect(screen.getByTestId('responsavel')).toHaveTextContent('Equipe da operação');
    expect(screen.getByTestId('previsao')).toHaveTextContent('03/11/2026 às 08:00');
    expect(screen.getByTestId('proximo-passo')).toHaveTextContent('A equipe vai atender o chamado.');
  });
});

describe('os relatórios', () => {
  it('a lista abre na tela nova e o PDF fica no servidor', () => {
    abrir(<RelatoriosDoPortal dados={{ relatorios: [{ id: 1, mes: 'Setembro de 2026', local: 'CD 1', url: '/novo/cliente/relatorios/3/2026-09', pdf: '/cliente/relatorios/3/2026-09/arquivo.pdf' }] }} />);
    expect(screen.getByRole('link', { name: 'Abrir' })).toHaveAttribute('href', '/cliente/relatorios/3/2026-09');
    expect(screen.getByRole('link', { name: /PDF/ })).toHaveAttribute('href', '/cliente/relatorios/3/2026-09/arquivo.pdf');
  });

  it('sem relatório liberado', () => {
    abrir(<RelatoriosDoPortal dados={{ relatorios: [] }} />);
    expect(screen.getByText('Nenhum relatório liberado ainda. A equipe libera o relatório de cada mês depois que ele fecha: ele aparece aqui no começo do mês seguinte.')).toBeInTheDocument();
  });

  it('o relatório: o corpo e o recado, sem nada da gestão', () => {
    const corpo: CorpoDoRelatorio = {
      nota: null, variacao: 'sem comparação com o mês anterior', indicadores: [], rotinas: [],
      chamados: { abertos: 0, resolvidos: 0, pct_no_prazo: '—', tempo_medio: '—', pendentes_no_fim: 0, lista: [], lista_cortada: false },
      ncs: { total: 0, corrigidas: 0, itens: [] }, ocorrencias: { total: 0, resolvidas: 0, pct_no_prazo: '—', tempo_medio: '—' },
      visitas: { programadas: 0, feitas: 0, conformes: 0 }, cobrancas: { abertas: 0, respondidas: 0, no_prazo: 0, encerradas: 0 },
      elogios: null, fotos: [] };
    abrir(<RelatorioDoPortal dados={{ local: { id: 3, nome: 'CD 1' }, mes: '2026-09', nome_do_mes: 'Setembro de 2026', recado: 'Oi, GL',
      corpo, links: { inicio: '/novo/cliente/relatorios', pdf: '/cliente/relatorios/3/2026-09/arquivo.pdf', xlsx: '/cliente/relatorios/3/2026-09/arquivo.xlsx' } }} />);
    expect(screen.getByText('Recado da coordenação')).toBeInTheDocument();
    expect(screen.getByText('Oi, GL')).toBeInTheDocument();
    expect(screen.getByRole('link', { name: /Baixar PDF/ })).toHaveAttribute('href', '/cliente/relatorios/3/2026-09/arquivo.pdf');
    expect(screen.queryByText('Antes de liberar')).toBeNull();
    expect(screen.queryByRole('button')).toBeNull();
  });
});

function cobrancas(extra: Partial<DadosDasCobrancas> = {}): DadosDasCobrancas {
  return {
    aba: 'cobrancas', locais: [{ id: 3, nome: 'CD 1' }, { id: 4, nome: 'CD 2' }], cobrancas: [COB],
    minimo: '2026-11-04', minimo_br: '04/11/2026', local_escolhido: null, abrir_aberto: false,
    abas: { cobrancas: '/novo/cliente/cobrancas', qr: '/novo/cliente/cobrancas?aba=qr' }, ...extra };
}

describe('as cobranças', () => {
  it('abre uma cobrança pelo mesmo caminho da antiga e vai à cobrança nova', async () => {
    abrir(<CobrancasDoPortal dados={cobrancas({ local_escolhido: 4, abrir_aberto: true })} />, '/cliente/cobrancas?local=4');
    expect(document.querySelector('details')).toHaveAttribute('open');
    expect(screen.getByLabelText('Operação')).toHaveValue('4');
    expect(screen.getByText(/Peça algo à coordenação da operação/)).toBeInTheDocument();
    expect(screen.getByLabelText('Quero a resposta até')).toHaveAttribute('min', '2026-11-04');
    expect(screen.getByText('A partir de 04/11/2026.')).toBeInTheDocument();
    expect(screen.getByRole('link', { name: 'Cobranças' })).toHaveClass('active');
    await userEvent.type(screen.getByLabelText('Quero a resposta até'), '2026-11-10');
    await userEvent.type(screen.getByLabelText('Assunto'), 'Vidros');
    await userEvent.type(screen.getByLabelText('O que precisa ser feito'), 'Limpar');
    await userEvent.click(screen.getByRole('button', { name: 'Enviar à coordenação' }));
    await waitFor(() => expect(chamadas).toHaveLength(1));
    expect(chamadas[0].url).toBe('/api/v1/cliente/cobrancas');
    const corpo = chamadas[0].init!.body as FormData;
    expect([corpo.get('client_id'), corpo.get('prazo'), corpo.get('titulo'), corpo.get('texto')]).toEqual(['4', '2026-11-10', 'Vidros', 'Limpar']);
    await waitFor(() => expect(screen.getByTestId('onde')).toHaveTextContent('/cliente/cobrancas/9'));
  });

  it('uma operação só: já escolhida; duas sem escolha: "Escolha"; sem cobrança', () => {
    const { unmount } = abrir(<CobrancasDoPortal dados={cobrancas({ locais: [{ id: 3, nome: 'CD 1' }] })} />);
    expect(screen.getByLabelText('Operação')).toHaveValue('3');
    expect(screen.queryByText('Escolha')).toBeNull();
    expect(document.querySelector('details')).not.toHaveAttribute('open');
    expect(screen.queryByTestId('lista-vazia')).toBeNull();
    unmount();
    abrir(<CobrancasDoPortal dados={cobrancas({ cobrancas: [], abrir_aberto: true })} />);
    expect(screen.getByLabelText('Operação')).toHaveValue('');
    // A resposta antiga (sem o motivo do servidor) também diz por quê e o que fazer.
    expect(screen.getByTestId('lista-vazia')).toHaveTextContent(
      'Você ainda não abriu nenhuma cobrança. Use "Abrir uma cobrança" para pedir algo à equipe com a data em que quer a resposta.');
  });

  it('a lista vazia diz por quê e o que fazer, com o texto do servidor', () => {
    const { unmount } = abrir(<CobrancasDoPortal dados={cobrancas({ cobrancas: [], locais: [], vazio: {
      motivo: 'Sua conta ainda não está ligada a nenhuma operação.',
      acao: 'Fale com a equipe da Trino para ligar a sua conta às operações do seu contrato.' } })} />);
    expect(screen.getByTestId('lista-vazia')).toHaveTextContent(
      'Sua conta ainda não está ligada a nenhuma operação. Fale com a equipe da Trino para ligar a sua conta às operações do seu contrato.');
    unmount();
    // Sem operação e sem o texto do servidor: o motivo certo, não "você não abriu".
    abrir(<CobrancasDoPortal dados={cobrancas({ cobrancas: [], locais: [] })} />);
    expect(screen.getByTestId('lista-vazia')).toHaveTextContent('Sua conta ainda não está ligada a nenhuma operação.');
  });

  it('cada cobrança da lista diz quem resolve, a previsão e o próximo passo', () => {
    abrir(<CobrancasDoPortal dados={cobrancas({ cobrancas: [{ ...COB, acompanhamento: acompanha() }] })} />);
    const linha = within(screen.getByRole('link', { name: /CB-00009/ }));
    expect(linha.getByTestId('responsavel')).toHaveTextContent('Equipe da operação');
    expect(linha.getByTestId('previsao')).toHaveTextContent('Respondida em 02/11/2026 (o prazo era 05/11/2026)');
    expect(linha.getByTestId('proximo-passo')).toHaveTextContent('Leia a resposta e confirme que ficou bom, ou reabra com uma data nova.');
  });

  it('a recusa do servidor volta à mesma tela (com o recado no estado da navegação)', async () => {
    respostas['/api/v1/cliente/cobrancas'] = { status: 400, corpo: { recados: [{ tipo: 'danger', texto: 'Escolha uma das suas operações.' }], destino: '/novo/cliente/cobrancas', error: 'Escolha uma das suas operações.' } };
    abrir(<CobrancasDoPortal dados={cobrancas({ abrir_aberto: true, local_escolhido: 3 })} />, '/cliente/cobrancas');
    await userEvent.type(screen.getByLabelText('Quero a resposta até'), '2026-11-10');
    await userEvent.type(screen.getByLabelText('Assunto'), 'x');
    await userEvent.type(screen.getByLabelText('O que precisa ser feito'), 'x');
    await userEvent.click(screen.getByRole('button', { name: 'Enviar à coordenação' }));
    await waitFor(() => expect(chamadas).toHaveLength(1));
    await waitFor(() => expect(screen.getByTestId('onde')).toHaveTextContent('/cliente/cobrancas'));
  });

  it('a aba dos avisos pelo QR, com os filtros', async () => {
    const avisos: DadosDosAvisos = {
      aba: 'qr', situacao: '', abas: cobrancas().abas,
      filtros: [['Todos', '/novo/cliente/cobrancas?aba=qr', true], ['Resolvida', '/novo/cliente/cobrancas?aba=qr&situacao=resolvida', false]],
      avisos: [{ id: 1, status: 'resolvida', situacao: 'Resolvida', titulo: 'Local sujo', onde: 'CD 1 · Banheiro · Pia', texto: 'Pia entupida', quando: '01/11 08:00', resolvido: '01/11 09:00', resolucao: 'Desentupida' }] };
    abrir(<CobrancasDoPortal dados={avisos} />, '/cliente/cobrancas?aba=qr');
    expect(screen.getByRole('link', { name: /Avisos pelo QR/ })).toHaveClass('active');
    expect(screen.getByText('Resolvida', { selector: '.badge' })).toHaveClass('fc-ocor-resolvida');
    expect(screen.getByText('CD 1 · Banheiro · Pia · "Pia entupida"')).toBeInTheDocument();
    expect(screen.getByText(/resolvido 01\/11 09:00: Desentupida/)).toBeInTheDocument();
    expect(screen.queryByText(/tarefa de/)).toBeNull();
    // O aviso que já teve desfecho não tem acompanhamento; sem foto, nada de imagem.
    expect(screen.queryByTestId('acompanhamento')).toBeNull();
    expect(screen.queryByRole('img', { name: 'Foto enviada por quem avisou' })).toBeNull();
    expect(screen.getByText(/pelo QR das suas operações/)).toBeInTheDocument();
    expect(screen.getByRole('link', { name: 'Todos' })).toHaveClass('btn-primary');
    await userEvent.click(screen.getByRole('link', { name: 'Resolvida' }));
    expect(screen.getByTestId('onde')).toHaveTextContent('/cliente/cobrancas?aba=qr&situacao=resolvida');
  });

  it('o aviso em aberto: quem resolve, a previsão, o próximo passo e a miniatura da foto (pelo endereço do portal)', () => {
    const avisos: DadosDosAvisos = {
      aba: 'qr', situacao: '', abas: cobrancas().abas, filtros: [['Todos', '/novo/cliente/cobrancas?aba=qr', true]], vazio: null,
      avisos: [{ id: 5, status: 'aberta', situacao: 'Recebida', titulo: 'Vazamento', onde: 'CD 1 · Banheiro · Pia', texto: null,
        quando: '02/11 08:00', resolvido: null, resolucao: null, tem_foto: true, foto: '/cliente/fotos/aviso/5',
        acompanhamento: acompanha({ proximo_passo: 'A equipe vai ao ponto resolver.',
          previsao: { quando: '2026-11-02T15:00:00', texto: 'hoje às 12:00', tem: true, vencida: false, motivo: null, acao: null } }) }] };
    abrir(<CobrancasDoPortal dados={avisos} />, '/cliente/cobrancas?aba=qr');
    const aviso = within(screen.getByTestId('aviso-5'));
    expect(aviso.getByTestId('responsavel')).toHaveTextContent('Equipe da operação');
    expect(aviso.getByTestId('previsao')).toHaveTextContent('hoje às 12:00');
    expect(aviso.getByTestId('proximo-passo')).toHaveTextContent('A equipe vai ao ponto resolver.');
    // A foto em miniatura, pelo endereço do portal (nunca o da equipe).
    const foto = aviso.getByRole('img', { name: 'Foto enviada por quem avisou' });
    expect(foto).toHaveAttribute('src', '/cliente/fotos/aviso/5');
    expect(foto.closest('a')).toHaveAttribute('href', '/cliente/fotos/aviso/5');
    expect(document.body.innerHTML).not.toContain('/rotas/ocorrencias');
  });

  it('o cliente vê o que foi decidido sobre o aviso, quando e o recado', () => {
    const avisos: DadosDosAvisos = {
      aba: 'qr', situacao: '', abas: cobrancas().abas, filtros: [['Todos', '/novo/cliente/cobrancas?aba=qr', true]], vazio: null,
      avisos: [{ id: 7, status: 'nao_realizada', situacao: 'Não será realizado neste momento', titulo: 'Local sujo', onde: 'CD 1 · Pátio', texto: null,
        quando: '02/11 08:00', resolvido: null, resolucao: null, acompanhamento: null,
        decisao: { rotulo: 'Não será realizado neste momento', quando: '02/11 10:15', recado: 'O pátio está em obra.' } }] };
    abrir(<CobrancasDoPortal dados={avisos} />, '/cliente/cobrancas?aba=qr');
    expect(within(screen.getByTestId('aviso-7')).getByTestId('aviso-decisao'))
      .toHaveTextContent('Não será realizado neste momento (02/11 10:15) · O pátio está em obra.');
  });

  it('lista longa de avisos tem busca pelo lugar ou problema', async () => {
    const avisos: DadosDosAvisos = {
      aba: 'qr', situacao: '', abas: cobrancas().abas, filtros: [['Todos', '/novo/cliente/cobrancas?aba=qr', true]], vazio: null,
      avisos: Array.from({ length: 9 }, (_, n) => ({ id: n + 1, status: 'aberta', situacao: 'Recebida', titulo: n === 4 ? 'Vazamento' : 'Local sujo',
        onde: `CD 1 · Sala ${n + 1}`, texto: null, quando: '02/11 08:00' })) };
    abrir(<CobrancasDoPortal dados={avisos} />, '/cliente/cobrancas?aba=qr');
    expect(screen.getAllByTestId(/^aviso-\d+$/)).toHaveLength(9);
    await userEvent.type(screen.getByLabelText('Buscar aviso'), 'vazamento');
    expect(screen.getAllByTestId(/^aviso-\d+$/).map((x) => x.dataset.testid)).toEqual(['aviso-5']);
    await userEvent.clear(screen.getByLabelText('Buscar aviso'));
    await userEvent.type(screen.getByLabelText('Buscar aviso'), 'piscina');
    expect(screen.queryAllByTestId(/^aviso-\d+$/)).toHaveLength(0);
    await userEvent.click(screen.getByRole('button', { name: /Limpar/ }));
    expect(screen.getAllByTestId(/^aviso-\d+$/)).toHaveLength(9);
  });

  it('os avisos vazios dizem por quê e o que fazer', () => {
    const base: DadosDosAvisos = { aba: 'qr', situacao: 'aberta', abas: cobrancas().abas, filtros: [['Todos', '/novo/cliente/cobrancas?aba=qr', false]], avisos: [] };
    const { unmount } = abrir(<CobrancasDoPortal dados={{ ...base, vazio: {
      motivo: 'Nenhum aviso pelo QR na situação "Recebida".', acao: 'Escolha "Todos" para ver os avisos das outras situações.' } }} />);
    expect(screen.getByTestId('lista-vazia')).toHaveTextContent(
      'Nenhum aviso pelo QR na situação "Recebida". Escolha "Todos" para ver os avisos das outras situações.');
    unmount();
    abrir(<CobrancasDoPortal dados={{ ...base, situacao: '' }} />);
    expect(screen.getByTestId('lista-vazia')).toHaveTextContent(
      'Nenhum aviso pelo QR nas suas operações. Os avisos aparecem aqui quando alguém lê o QR de um ponto e avisa um problema.');
  });
});

function cobranca(extra: Partial<DadosDaCobranca> = {}): DadosDaCobranca {
  return {
    id: 9, numero: 'CB-00009', titulo: 'Vidros', local: 'CD 1', situacao: SELO, prazo: '05/11/2026',
    respondida: true, aberta: false, minimo: '2026-11-04', minimo_br: '04/11/2026',
    eventos: [{ id: 1, quando: '01/11/2026 08:00', autor: 'Cliente GL', tipo: 'Cobrança aberta', prazo: '05/11/2026', texto: 'Limpar' },
      { id: 2, quando: '01/11/2026 10:00', autor: 'Coordenação', tipo: 'Resposta da coordenação', prazo: null, texto: 'Limpos.' }],
    links: { cobrancas: '/novo/cliente/cobrancas' }, ...extra };
}

describe('a cobrança', () => {
  it('respondida: confirmar e reabrir vão ao mesmo caminho da antiga', async () => {
    abrir(<CobrancaDoPortal dados={cobranca()} />, '/cliente/cobrancas/9');
    expect(screen.getByText('01/11/2026 10:00 · Coordenação ·', { exact: false })).toBeInTheDocument();
    expect(screen.getByText(/· prazo 05\/11\/2026/, { selector: 'div' })).toBeInTheDocument();
    expect(screen.getByLabelText('Novo prazo (a partir de 04/11/2026)')).toHaveAttribute('min', '2026-11-04');
    await userEvent.type(screen.getByLabelText('Comentário (opcional)'), 'Agora sim');
    await userEvent.click(screen.getByRole('button', { name: 'Confirmar e encerrar' }));
    await waitFor(() => expect(chamadas).toHaveLength(1));
    expect(chamadas[0].url).toBe('/api/v1/cliente/cobrancas/9/confirmar');
    expect((chamadas[0].init!.body as FormData).get('texto')).toBe('Agora sim');
  });

  it('aberta: o aviso do prazo; encerrada: só a trilha', () => {
    const { unmount } = abrir(<CobrancaDoPortal dados={cobranca({ respondida: false, aberta: true })} />);
    expect(screen.getByText('A coordenação da operação foi avisada e responde até 05/11/2026.')).toBeInTheDocument();
    expect(screen.queryByTestId('sem-quem-responda')).toBeNull();
    expect(screen.queryByRole('button')).toBeNull();
    unmount();
    abrir(<CobrancaDoPortal dados={cobranca({ respondida: false, aberta: false })} />);
    expect(screen.queryByRole('alert')).toBeNull();
    expect(screen.getByText('Histórico')).toBeInTheDocument();
  });

  it('diz quem resolve (a função, sem nome), a previsão e o próximo passo', () => {
    abrir(<CobrancaDoPortal dados={cobranca({ acompanhamento: acompanha() })} />, '/cliente/cobrancas/9');
    expect(screen.getByTestId('responsavel')).toHaveTextContent('Equipe da operação');
    expect(screen.getByTestId('previsao')).toHaveTextContent('Respondida em 02/11/2026 (o prazo era 05/11/2026)');
    expect(screen.getByTestId('proximo-passo')).toHaveTextContent('Leia a resposta e confirme que ficou bom, ou reabra com uma data nova.');
    expect(screen.getByRole('link', { name: 'Cobranças' })).toHaveAttribute('href', '/cliente/cobrancas');
  });

  it('aberta com o acompanhamento: o prazo vem no próximo passo, sem a promessa repetida', () => {
    const atrasou = 'A resposta está atrasada: o prazo que você escolheu (05/11/2026) passou. A equipe vê esta cobrança como atrasada.';
    abrir(<CobrancaDoPortal dados={cobranca({ respondida: false, aberta: true, sem_quem_responda: false,
      acompanhamento: acompanha({ proximo_passo: atrasou,
        previsao: { quando: '2026-11-06T02:59:00', texto: '05/11/2026 às 23:59', tem: true, vencida: true, motivo: null, acao: null } }) })} />);
    expect(screen.getByTestId('proximo-passo')).toHaveTextContent(atrasou);
    // A tela não diz "responde até" uma data que já passou.
    expect(document.body).not.toHaveTextContent('foi avisada e responde até');
    expect(screen.queryByTestId('sem-quem-responda')).toBeNull();
  });

  it('aberta e sem ninguém para responder: a tela não promete a resposta que ninguém recebe o aviso para dar', () => {
    const passo = 'Sua cobrança está registrada. Ainda não há uma pessoa da equipe ligada a esta operação para responder: a administração da Trino foi avisada e vai acionar a equipe responsável.';
    const naoAtribuido = { id: null, nome: null, rotulo: 'Não atribuído', papel: null, regra: null, atribuido: false,
      motivo: 'ainda não há uma pessoa da equipe ligada a esta operação',
      acao: 'A administração da Trino foi avisada e vai acionar a equipe responsável.', acompanha: null };
    const { unmount } = abrir(<CobrancaDoPortal dados={cobranca({ respondida: false, aberta: true, sem_quem_responda: true,
      acompanhamento: acompanha({ responsavel: naoAtribuido, proximo_passo: passo }) })} />);
    const alerta = screen.getByTestId('sem-quem-responda');
    expect(alerta).toHaveAttribute('role', 'alert');
    expect(alerta).toHaveTextContent('Sua cobrança está registrada, mas ainda não há uma pessoa da equipe ligada a esta operação para responder. A administração da Trino foi avisada e vai acionar a equipe responsável.');
    expect(screen.getByTestId('responsavel-nao-atribuido')).toHaveTextContent('Não atribuído');
    expect(screen.getByTestId('proximo-passo')).toHaveTextContent(passo);
    expect(document.body).not.toHaveTextContent('responde até');
    unmount();
    // A resposta sem o acompanhamento leva o mesmo alerta.
    abrir(<CobrancaDoPortal dados={cobranca({ respondida: false, aberta: true, sem_quem_responda: true })} />);
    expect(screen.getByTestId('sem-quem-responda')).toHaveTextContent('A administração da Trino foi avisada');
    expect(document.body).not.toHaveTextContent('responde até');
  });
});

describe('o portal abre pelo seu pedaço do build', () => {
  it('dentro da casca do cliente', async () => {
    respostas['/api/v1/eu'] = { status: 200, corpo: {
      id: 2, nome: 'Cliente GL', primeiro_nome: 'Cliente', perfil: 'Cliente', papel: 'cliente', cliente: true,
      avisos_nao_lidos: 0, menu: [], csrf: 'x', versao: '1',
      links: { inicio: '/cliente/', avisos: '/avisos', trocar_senha: '/t', seguranca: '/s', sair: '/sair' } } };
    respostas['/api/v1/cliente/locais/3'] = { status: 200, corpo: local() };
    render(
      <QueryClientProvider client={new QueryClient()}>
        <MemoryRouter initialEntries={['/cliente/locais/3']}><App /></MemoryRouter>
      </QueryClientProvider>);
    expect(await screen.findByRole('heading', { name: 'CD 1' })).toBeInTheDocument();
    expect(document.querySelector('[data-tela-pronta="portal-local"]')).not.toBeNull();
    expect(screen.getAllByText('Portal do cliente').length).toBeGreaterThan(0);
  });
});

describe('lista longa do portal tem busca', () => {
  const dez = <T,>(f: (n: number) => T) => Array.from({ length: 10 }, (_, i) => f(i + 1));
  async function filtra(rotulo: string, texto: string, some: string, fica: string, contagem: string) {
    const campo = screen.getByLabelText(rotulo);
    await userEvent.type(campo, texto);
    expect(screen.queryByText(some)).toBeNull();
    expect(screen.getByText(fica)).toBeInTheDocument();
    expect(screen.getByText(contagem)).toBeInTheDocument();
    await userEvent.clear(campo);
    await userEvent.type(campo, 'nada disso');
    expect(screen.getByTestId('busca-sem-resultado')).toHaveTextContent('Nada encontrado com “nada disso”');
    await userEvent.click(screen.getByRole('button', { name: 'Limpar a busca' }));
    expect(screen.getByText(some)).toBeInTheDocument();
  }

  it('operações e cobranças em andamento, na primeira tela', async () => {
    abrir(<InicioDoPortal dados={inicio({
      cobrancas: dez((n) => ({ ...COB, id: n, titulo: `Assunto ${n}` })),
      linhas: dez((n) => ({ id: n, nome: `Armazém ${n}`, nota: null, abertos: 0, url: `/novo/cliente/locais/${n}` })),
    })} />);
    await filtra('Buscar operação', 'armazem 7', 'Armazém 2', 'Armazém 7', '1 de 10 operações');
    await filtra('Buscar cobrança', 'assunto 7', 'Assunto 2', 'Assunto 7', '1 de 10 cobranças');
  });

  it('as cobranças', async () => {
    abrir(<CobrancasDoPortal dados={cobrancas({ cobrancas: dez((n) => ({ ...COB, id: n, titulo: `Assunto ${n}` })) })} />);
    await filtra('Buscar cobrança', 'assunto 7', 'Assunto 2', 'Assunto 7', '1 de 10 cobranças');
  });

  it('os relatórios', async () => {
    abrir(<RelatoriosDoPortal dados={{ relatorios: dez((n) => ({ id: `${n}`, mes: '11/2026', local: `Armazém ${n}`, url: `/novo/cliente/relatorios/${n}/2026-11`, pdf: `/cliente/relatorios/${n}/2026-11/arquivo.pdf` })) } as never} />);
    await filtra('Buscar relatório', 'armazem 7', 'Armazém 2', 'Armazém 7', '1 de 10 relatórios');
  });

  it('chamados, checklists, visitas e procedimentos da operação', async () => {
    abrir(<LocalDoPortal dados={local({
      chamados: dez((n) => ({ id: n, numero: `CH-${n}`, titulo: `Chamado ${n}`, situacao: 'Aberto', atrasado: false, quando: '01/11', fotos: 0, url: `/novo/cliente/chamados/${n}` })),
      execucoes: dez((n) => ({ id: n, onde: `Sala ${n}`, detalhe: '01/11', nao_conformes: 0, fotos: [] })),
      visitas: dez((n) => ({ id: n, nome: `Visita ${n}`, detalhe: '01/11', nao_conformes: 0, fotos: [] })),
      documentos: dez((n) => ({ id: n, modelo: `POP ${n}`, nome: `pop${n}.pdf`, url: `/cliente/documentos/${n}` })),
    })} />);
    await filtra('Buscar chamado', 'chamado 7', 'Chamado 2', 'Chamado 7', '1 de 10 chamados');
    await filtra('Buscar checklist', 'sala 7', 'Sala 2', 'Sala 7', '1 de 10 checklists');
    await filtra('Buscar visita', 'visita 7', 'Visita 2', 'Visita 7', '1 de 10 visitas');
    await filtra('Buscar procedimento', 'pop 7', 'POP 2', 'POP 7', '1 de 10 procedimentos');
  });
});

