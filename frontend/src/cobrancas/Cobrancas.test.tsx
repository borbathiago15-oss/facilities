import { QueryClient, QueryClientProvider } from '@tanstack/react-query';
import { render, screen, waitFor, within } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { MemoryRouter, Route, Routes, useLocation } from 'react-router';
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import { App } from '../App';
import type { Acompanhamento } from '../Responsavel';
import { CobrancaDaEquipe, ListaDasCobrancas } from './Cobrancas';
import type { DadosDaCobranca, DadosDaLista, DadosDosAvisosDaEquipe } from './tipos';

let chamadas: { url: string; init?: RequestInit }[] = [];
let respostas: Record<string, { status: number; corpo: unknown }> = {};
const PADRAO = { status: 200, corpo: { recados: [{ tipo: 'success', texto: 'Resposta enviada. O cliente confirma ou reabre pelo portal.' }], destino: '/novo/cobrancas/9' } };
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

const ABAS = { cobrancas: '/novo/cobrancas/', qr: '/novo/cobrancas/?aba=qr' };

function lista(extra: Partial<DadosDaLista> = {}): DadosDaLista {
  return {
    aba: 'cobrancas', status: '', abas: ABAS,
    filtros: [['Todas', '/novo/cobrancas/', true], ['Encerrada', '/novo/cobrancas/?status=fechada', false]],
    itens: [{ id: 9, numero: 'CB-00009', titulo: 'Vidros', local: 'CD 1', autor: 'Cliente GL', prazo: '05/11/2026',
      situacao: { classe: 'fc-dem fc-dem-atrasada', texto: 'Atrasada' }, url: '/novo/cobrancas/9' }], ...extra };
}

// Responsável, previsão e próximo passo, como ``portal.servico.acompanhamento_da_cobranca`` manda.
const COM_A_BIA: Acompanhamento = {
  responsavel: { id: 12, nome: 'Bia', papel: 'encarregado', regra: 'encarregado da operação', rotulo: 'Bia (encarregado da operação)',
    atribuido: true, motivo: null, acao: null, acompanha: null },
  previsao: { quando: '2026-11-05T23:59:00', texto: '05/11/2026', tem: true, vencida: true, motivo: null, acao: null },
  proximo_passo: 'Responder ao cliente agora: o prazo que ele escolheu (05/11/2026) já passou.',
};
const SEM_NINGUEM: Acompanhamento = {
  responsavel: { id: null, nome: null, papel: null, regra: null, rotulo: 'Não atribuído', atribuido: false,
    motivo: 'não há ninguém escalado na rota desta operação hoje nem encarregado ativo ligado a ela',
    acao: 'Escale alguém na rota (Rotina das operações) ou ligue um encarregado à operação (Pessoas e acessos).',
    acompanha: null },
  previsao: { quando: '2026-11-05T23:59:00', texto: '05/11/2026', tem: true, vencida: false, motivo: null, acao: null },
  proximo_passo: 'Ligar um gestor ou um supervisor a esta operação (Pessoas e acessos) para responder: hoje ninguém recebe o aviso desta cobrança. Os administradores foram avisados.',
};

function cobranca(extra: Partial<DadosDaCobranca> = {}): DadosDaCobranca {
  return {
    id: 9, numero: 'CB-00009', titulo: 'Vidros', local: 'CD 1', autor: 'Cliente GL', situacao: 'Aguardando a coordenação',
    prazo: '05/11/2026', reaberturas: 1, status: 'aberta', pode_responder: true,
    eventos: [{ id: 1, quando: '01/11/2026 08:00', autor: 'Cliente GL', tipo: 'Cobrança aberta', prazo: '05/11/2026', texto: 'Limpar' }],
    links: { lista: '/novo/cobrancas/' }, ...extra };
}

describe('a lista das cobranças da equipe', () => {
  it('mostra os selos e os filtros como a antiga', async () => {
    abrir(<ListaDasCobrancas dados={lista()} />, '/cobrancas/');
    expect(screen.getByText('Atrasada')).toHaveClass('fc-dem-atrasada');
    expect(screen.getByText('CD 1 · Cliente GL')).toBeInTheDocument();
    expect(screen.getByRole('link', { name: 'Todas' })).toHaveClass('btn-primary');
    expect(screen.getByRole('link', { name: /CB-00009/ })).toHaveAttribute('href', '/cobrancas/9');
    await userEvent.click(screen.getByRole('link', { name: 'Encerrada' }));
    expect(screen.getByTestId('onde')).toHaveTextContent('/cobrancas/?status=fechada');
  });

  it('uma aba acesa só: a que veio do servidor', () => {
    const { unmount } = abrir(<ListaDasCobrancas dados={lista()} />);
    expect(document.querySelectorAll('.nav-tabs .nav-link.active')).toHaveLength(1);
    expect(screen.getByRole('link', { name: 'Cobranças' })).toHaveAttribute('aria-current', 'page');
    expect(screen.getByRole('link', { name: /Avisos pelo QR/ })).not.toHaveAttribute('aria-current');
    unmount();
    const avisos: DadosDosAvisosDaEquipe = {
      aba: 'qr', situacao: '', abas: ABAS, filtros: [['Todos', '/novo/cobrancas/?aba=qr', true]], avisos: [] };
    abrir(<ListaDasCobrancas dados={avisos} />);
    expect(document.querySelectorAll('.nav-tabs .nav-link.active')).toHaveLength(1);
    expect(screen.getByRole('link', { name: /Avisos pelo QR/ })).toHaveAttribute('aria-current', 'page');
    expect(screen.getByRole('link', { name: 'Cobranças' })).not.toHaveAttribute('aria-current');
  });

  it('vazia: diz por quê e o que fazer (o motivo e a ação que o servidor manda)', () => {
    const { unmount } = abrir(<ListaDasCobrancas dados={lista({ itens: [], status: 'fechada', vazio: {
      motivo: 'Nenhuma cobrança na situação "Encerrada".', acao: 'Escolha "Todas" para ver as cobranças das outras situações.' } })} />);
    expect(screen.getByTestId('lista-vazia')).toHaveTextContent(
      'Nenhuma cobrança na situação "Encerrada". Escolha "Todas" para ver as cobranças das outras situações.');
    unmount();
    // A resposta antiga (sem "vazio") não deixa a tela muda: o motivo e a ação saem pelo filtro.
    abrir(<ListaDasCobrancas dados={lista({ itens: [] })} />);
    expect(screen.getByTestId('lista-vazia')).toHaveTextContent(
      'Nenhum cliente abriu cobrança nas suas operações. Quando um cliente abrir uma cobrança pelo portal, ela aparece aqui com o prazo que ele escolheu.');
    // Lista vazia não tem o que buscar.
    expect(screen.queryByRole('search')).toBeNull();
  });

  it('os avisos pelo QR vazios também dizem por quê e o que fazer', () => {
    const avisos: DadosDosAvisosDaEquipe = {
      aba: 'qr', situacao: 'aberta', abas: ABAS, filtros: [['Todos', '/novo/cobrancas/?aba=qr', false]], avisos: [],
      vazio: { motivo: 'Nenhum aviso pelo QR na situação "Recebida".', acao: 'Escolha "Todos" para ver os avisos das outras situações.' } };
    const { unmount } = abrir(<ListaDasCobrancas dados={avisos} />);
    expect(screen.getByTestId('lista-vazia')).toHaveTextContent(
      'Nenhum aviso pelo QR na situação "Recebida". Escolha "Todos" para ver os avisos das outras situações.');
    unmount();
    abrir(<ListaDasCobrancas dados={{ ...avisos, situacao: '', vazio: undefined }} />);
    expect(screen.getByTestId('lista-vazia')).toHaveTextContent(
      'Nenhum aviso pelo QR nas suas operações. Os avisos aparecem aqui quando alguém lê o QR de um ponto e avisa um problema.');
  });

  it('a lista longa dos avisos pelo QR tem busca: acha pelo local ou pelo problema', async () => {
    const avisos: DadosDosAvisosDaEquipe = {
      aba: 'qr', situacao: '', abas: ABAS, filtros: [['Todos', '/novo/cobrancas/?aba=qr', true]],
      avisos: Array.from({ length: 9 }, (_, i) => ({ id: 60 + i, status: 'recebida', situacao: 'Recebida',
        titulo: i === 4 ? 'Vaso entupido' : `Sujeira ${i}`, onde: i === 4 ? 'CD 1 · Vestiário' : 'CD 1 · Copa',
        texto: null, quando: '27/12 08:00' })) };
    abrir(<ListaDasCobrancas dados={avisos} />);
    await userEvent.type(screen.getByLabelText('Buscar aviso'), 'vestiario');
    expect(screen.getByText('Vaso entupido')).toBeInTheDocument();
    expect(screen.queryByText('Sujeira 0')).toBeNull();
    await userEvent.clear(screen.getByLabelText('Buscar aviso'));
    await userEvent.type(screen.getByLabelText('Buscar aviso'), 'nada disso');
    expect(screen.getByTestId('busca-sem-resultado')).toBeInTheDocument();
    // A lista escondida pela busca não é "nenhum aviso".
    expect(screen.queryByTestId('lista-vazia')).toBeNull();
  });

  it('cada cobrança traz responsável, previsão e próximo passo; sem quem responda, o alerta', () => {
    const base = lista().itens[0];
    abrir(<ListaDasCobrancas dados={lista({ itens: [
      { ...base, acompanhamento: COM_A_BIA, sem_quem_responda: false },
      { ...base, id: 10, numero: 'CB-00010', titulo: 'Jardim', url: '/novo/cobrancas/10', acompanhamento: SEM_NINGUEM, sem_quem_responda: true }] })} />);
    const vidros = screen.getByRole('link', { name: /CB-00009/ });
    expect(within(vidros).queryByTestId('sem-quem-responda')).toBeNull();
    expect(within(vidros).getByTestId('responsavel')).toHaveTextContent('Bia (encarregado da operação)');
    expect(within(vidros).getByTestId('previsao')).toHaveTextContent('05/11/2026 (vencida)');
    expect(within(vidros).getByTestId('proximo-passo')).toHaveTextContent('Responder ao cliente agora');
    const jardim = screen.getByRole('link', { name: /CB-00010/ });
    expect(within(jardim).getByTestId('sem-quem-responda')).toHaveTextContent('Sem ninguém para responder');
    expect(within(jardim).getByTestId('responsavel-nao-atribuido')).toHaveTextContent('Não atribuído');
    expect(within(jardim).getByTestId('proximo-passo')).toHaveTextContent('Ligar um gestor ou um supervisor a esta operação');
  });

  it('lista longa tem busca; sem resultado, diz o que tentar', async () => {
    const base = lista().itens[0];
    const itens = Array.from({ length: 9 }, (_, i) => ({
      ...base, id: 20 + i, numero: `CB-0002${i}`, titulo: i === 4 ? 'Jardim' : `Vidros ${i}`, url: `/novo/cobrancas/${20 + i}` }));
    abrir(<ListaDasCobrancas dados={lista({ itens })} />);
    expect(screen.getByTestId('busca-cobrancas-achados')).toHaveTextContent('9 cobranças');
    await userEvent.type(screen.getByLabelText('Buscar cobrança'), 'jardim');
    expect(screen.getByTestId('busca-cobrancas-achados')).toHaveTextContent('1 de 9 cobranças');
    expect(screen.getAllByRole('link', { name: /CB-0002/ })).toHaveLength(1);
    await userEvent.clear(screen.getByLabelText('Buscar cobrança'));
    await userEvent.type(screen.getByLabelText('Buscar cobrança'), 'telhado');
    expect(screen.getByTestId('busca-sem-resultado')).toHaveTextContent('Nada encontrado com “telhado”.');
    // Não é a lista vazia: há cobranças, a busca é que não achou.
    expect(screen.queryByTestId('lista-vazia')).toBeNull();
    await userEvent.click(screen.getByRole('button', { name: 'Limpar a busca' }));
    expect(screen.getAllByRole('link', { name: /CB-0002/ })).toHaveLength(9);
  });

  it('os avisos pelo QR levam ao dia do local na rotina nova', () => {
    const avisos: DadosDosAvisosDaEquipe = {
      aba: 'qr', situacao: '', abas: ABAS, filtros: [['Todos', '/novo/cobrancas/?aba=qr', true]],
      avisos: [{ id: 1, status: 'aberta', situacao: 'Recebida', titulo: 'Local sujo', onde: 'CD 1 · Banheiro · Pia', texto: null,
        quando: '01/11 08:00', atrasada: true, responsavel: 'Eva', url: '/novo/rotas/locais/3/dia?data=2026-11-01' }] };
    abrir(<ListaDasCobrancas dados={avisos} />);
    expect(screen.getByText('Fora do prazo')).toBeInTheDocument();
    expect(screen.getByText(/tarefa de Eva/)).toBeInTheDocument();
    expect(screen.getByRole('link', { name: /Local sujo/ })).toHaveAttribute('href', '/rotas/locais/3/dia?data=2026-11-01');
  });
});

describe('a cobrança na equipe', () => {
  it('responder vai ao mesmo caminho da antiga', async () => {
    abrir(<CobrancaDaEquipe dados={cobranca()} />, '/cobrancas/9');
    expect(screen.getByText(/CD 1 · pedida por Cliente GL/)).toBeInTheDocument();
    expect(screen.getByText(/reaberta 1 vez$/)).toBeInTheDocument();
    // Com quem responda, sem alerta.
    expect(screen.queryByTestId('sem-quem-responda')).toBeNull();
    await userEvent.type(screen.getByLabelText('Resposta para o cliente'), 'Limpos.');
    await userEvent.click(screen.getByRole('button', { name: 'Responder' }));
    await waitFor(() => expect(chamadas).toHaveLength(1));
    expect(chamadas[0].url).toBe('/api/v1/cobrancas/9/responder');
    expect((chamadas[0].init!.body as FormData).get('texto')).toBe('Limpos.');
  });

  it('quem não responde e a respondida: os avisos da antiga', () => {
    const { unmount } = abrir(<CobrancaDaEquipe dados={cobranca({ pode_responder: false })} />);
    expect(screen.getByText('Quem responde é a coordenação ou a supervisão da operação.')).toBeInTheDocument();
    expect(screen.queryByRole('button')).toBeNull();
    unmount();
    abrir(<CobrancaDaEquipe dados={cobranca({ pode_responder: false, status: 'respondida', reaberturas: 0 })} />);
    expect(screen.getByText('Respondida. Esperando o cliente confirmar ou reabrir.')).toBeInTheDocument();
    expect(screen.queryByText(/reaberta/)).toBeNull();
  });

  it('mostra responsável, previsão e próximo passo; sem ninguém para responder, o alerta com o que fazer', () => {
    const { unmount } = abrir(<CobrancaDaEquipe dados={cobranca({ reaberturas: 2, acompanhamento: COM_A_BIA, sem_quem_responda: false })} />);
    expect(screen.getByText(/reaberta 2 vezes$/)).toBeInTheDocument();
    expect(screen.getByTestId('responsavel')).toHaveTextContent('Bia (encarregado da operação)');
    expect(screen.getByTestId('previsao')).toHaveTextContent('05/11/2026 (vencida)');
    expect(screen.getByTestId('proximo-passo')).toHaveTextContent('Responder ao cliente agora: o prazo que ele escolheu (05/11/2026) já passou.');
    expect(screen.queryByTestId('sem-quem-responda')).toBeNull();
    unmount();
    abrir(<CobrancaDaEquipe dados={cobranca({ pode_responder: false, acompanhamento: SEM_NINGUEM, sem_quem_responda: true })} />);
    const alerta = screen.getByTestId('sem-quem-responda');
    expect(alerta).toHaveAttribute('role', 'alert');
    expect(alerta).toHaveTextContent('Ninguém recebe o aviso desta cobrança. Não há gestor nem supervisor ligado a esta operação para responder ao cliente.');
    expect(screen.getByTestId('proximo-passo')).toHaveTextContent('Ligar um gestor ou um supervisor a esta operação (Pessoas e acessos) para responder');
    expect(screen.getByTestId('responsavel-nao-atribuido')).toHaveTextContent('Não atribuído');
  });
});

describe('as cobranças abrem pelo seu pedaço do build', () => {
  it('dentro da casca', async () => {
    respostas['/api/v1/eu'] = { status: 200, corpo: {
      id: 1, nome: 'Admin', primeiro_nome: 'Admin', perfil: 'Administrador', papel: 'master', cliente: false,
      avisos_nao_lidos: 0, menu: [], csrf: 'x', versao: '1',
      links: { inicio: '/', avisos: '/avisos', trocar_senha: '/t', seguranca: '/s', sair: '/sair' } } };
    respostas['/api/v1/cobrancas/9'] = { status: 200, corpo: cobranca() };
    render(
      <QueryClientProvider client={new QueryClient()}>
        <MemoryRouter initialEntries={['/cobrancas/9']}><App /></MemoryRouter>
      </QueryClientProvider>);
    expect(await screen.findByRole('heading', { name: 'CB-00009 · Vidros' })).toBeInTheDocument();
    expect(document.querySelector('[data-tela-pronta="cobranca"]')).not.toBeNull();
  });
});
