import { QueryClient, QueryClientProvider } from '@tanstack/react-query';
import { fireEvent, render, screen, waitFor, within } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { MemoryRouter, Route, Routes, useLocation } from 'react-router';
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import { App } from '../App';
import { Lista, Novo, SeloPrazo, Ver, urlDaLista } from './Chamados';
import { Demandas, urlDaSituacao } from './Demandas';
import { Preventiva } from './Preventiva';
import type { DadosDaLista, DadosDaPreventiva, DadosDasDemandas, DadosDoChamado, ResumoDoChamado } from './tipos';

let chamadas: { url: string; init?: RequestInit }[] = [];
let respostas: Record<string, { status: number; corpo: unknown }> = {};
const PADRAO = { status: 200, corpo: { recados: [{ tipo: 'success', texto: 'Feito.' }], destino: '/novo/chamados/7' } };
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

const PRI: [string, string][] = [['urgente', 'Urgente'], ['alta', 'Alta'], ['media', 'Média'], ['baixa', 'Baixa']];
const CAT: [string, string][] = [['eletrica', 'Elétrica'], ['outro', 'Outro']];

function resumo(extra: Partial<ResumoDoChamado> = {}): ResumoDoChamado {
  return { id: 7, numero: 'OS-00007', titulo: 'Torneira vazando', prioridade: 'alta', prioridade_rotulo: 'Alta',
    status: 'aberto', status_rotulo: 'Aberto', prazo_selo: { tipo: 'atrasado', perto: false, texto: 'atrasado há 2h' },
    atrasado: true, contrato: 'CD 1', area: 'Limpeza', local: 'Copa', categoria_rotulo: 'Hidráulica', responsavel: null, ...extra };
}

// O que o servidor manda de ``facilities/responsavel.py``: quem resolve (ou o
// alerta "Não atribuído", com o motivo e o que fazer), a previsão e o passo.
const NAO_ATRIBUIDO = { id: null, nome: null, papel: null, regra: null, rotulo: 'Não atribuído', atribuido: false,
  motivo: 'ninguém foi atribuído a este chamado', acao: 'Atribua o chamado a alguém da equipe.', acompanha: null };
const COM_O_CAIO = { id: 11, nome: 'Caio', papel: 'atribuido', regra: null, rotulo: 'Caio', atribuido: true,
  motivo: null, acao: null, acompanha: null };
const PREVISAO = { quando: '2026-11-02T11:00:00', texto: 'amanhã às 08:00', tem: true, vencida: false, motivo: null, acao: null };
const SEM_PREVISAO = { quando: null, texto: 'Sem previsão', tem: false, vencida: false,
  motivo: 'este chamado não tem prazo', acao: 'Mude a prioridade do chamado para o prazo ser calculado.' };
/** O chamado em aberto que espera na fila, sem ninguém que possa atender. */
const NA_FILA: Partial<ResumoDoChamado> = { responsavel: null, sem_responsavel: true, fila: 'manutencao', fila_rotulo: 'Manutenção',
  operacao: 'Grupo GL · CD 1', onde: 'Copa', linha: 'Grupo GL · CD 1 · Limpeza · Copa · Hidráulica',
  acompanhamento: { responsavel: NAO_ATRIBUIDO, previsao: PREVISAO, proximo_passo: 'Atribuir um responsável: Atribua o chamado a alguém da equipe.' } };

function lista(extra: Partial<DadosDaLista> = {}): DadosDaLista {
  return { chamados: [resumo()], cortada: false, por_pagina: 100, contratos: [{ id: 3, nome: 'CD 1' }, { id: 4, nome: 'CD 2' }],
    client_id: 3, visao: 'abertos', visoes: [['abertos', 'Em aberto'], ['todos', 'Todos']], prioridade: 'alta', categoria: '',
    prioridades: PRI, categorias: CAT, pode_abrir: true,
    numeros: { em_aberto: 4, atrasados: 1, aguardando_confirmacao: 0, dias: 30, pct_no_prazo: '66,7%', tempo_medio: '2,5 dias' }, ...extra };
}

function chamado(extra: Partial<DadosDoChamado> = {}): DadosDoChamado {
  return {
    chamado: { ...resumo(), client_id: 3, solicitante: 'Ana', aberto_em: '01/11/2026 08:00', responsavel_id: null,
      prazo: '02/11/2026 08:00', origem: 'manual', visita: null, pausa: null, descricao: 'Pinga', motivo_espera: '', solucao: '' },
    acoes: ['comentar', 'atribuir', 'prioridade', 'cancelar', 'iniciar'],
    tecnicos: [{ id: 11, nome: 'Caio', perfil: 'Técnico' }], prioridades: PRI,
    eventos: [{ tipo: 'aberto', autor: 'Ana', rotulo: 'abriu o chamado', quando: '01/11/2026 08:00', texto: '' }],
    anexos: [{ id: 5, nome: 'f.png', momento: 'antes', imagem: true, url: '/chamados/anexos/5' }],
    pode_anexar: true, consumos: [], ve_custo: true, materiais: [{ id: 2, nome: 'Fita', unidade: 'un' }], ...extra };
}

describe('a lista', () => {
  it('traz também os avisos do público pelo QR em aberto, com o link de onde se atende (teste de estresse)', () => {
    abrir(<Lista dados={lista({ avisos_do_qr: [
      { id: 31, titulo: 'Local sujo', onde: 'CD 1 · Banheiro · Porta', situacao: 'Recebida', quando: '27/12 08:00',
        prazo: '27/12 08:30', atrasada: true, responsavel: 'Sueli', url: '/novo/rotas/locais/3/dia' },
      { id: 32, titulo: 'Algo quebrado', onde: 'CD 1 · Copa · Pia', situacao: 'Em atendimento', quando: '27/12 09:00',
        prazo: null, atrasada: false, responsavel: null, url: '/novo/rotas/locais/3/dia' }] })} />, '/chamados/');
    const avisos = screen.getByTestId('avisos-do-qr');
    expect(within(avisos).getByRole('heading', { level: 2 })).toHaveTextContent('Avisos do público pelo QR em aberto (2)');
    const sujo = within(avisos).getByText('Local sujo').closest('a')!;
    expect(sujo).toHaveAttribute('href', '/rotas/locais/3/dia');
    expect(sujo).toHaveClass('ch-item', 'atrasado');
    expect(sujo).toHaveTextContent('prazo estourado · 27/12 08:30');
    expect(sujo).toHaveTextContent('CD 1 · Banheiro · Porta · recebido 27/12 08:00');
    expect(sujo).toHaveTextContent('Responsável: Sueli');
    const quebrado = within(avisos).getByText('Algo quebrado').closest('a')!;
    expect(quebrado).not.toHaveClass('atrasado');
    expect(quebrado).toHaveTextContent('sem prazo');
    // Sem dono, o selo de alerta — não um "sem responsável" em letra miúda.
    expect(within(quebrado).getByText('Sem responsável')).toHaveClass('badge', 'text-bg-warning');
  });

  it('o aviso do QR com o acompanhamento mostra responsável, previsão e próximo passo', () => {
    abrir(<Lista dados={lista({ avisos_do_qr: [
      { id: 33, titulo: 'Falta papel', onde: 'CD 1 · Banheiro', situacao: 'Recebida', quando: '27/12 08:00', prazo: null,
        atrasada: false, responsavel: null, url: '/novo/rotas/locais/3/dia',
        acompanhamento: { responsavel: { ...NAO_ATRIBUIDO, motivo: 'não há ninguém escalado na rota desta operação hoje nem encarregado ativo ligado a ela',
          acao: 'Escale alguém na rota (Rotina das operações) ou ligue um encarregado à operação (Pessoas e acessos).' },
        previsao: SEM_PREVISAO, proximo_passo: 'Atribuir um responsável.' } }] })} />, '/chamados/');
    const aviso = within(screen.getByTestId('avisos-do-qr')).getByText('Falta papel').closest('a')!;
    expect(within(aviso).getByTestId('responsavel-nao-atribuido')).toHaveTextContent('Não atribuído');
    expect(within(aviso).getByTestId('responsavel-nao-atribuido')).toHaveTextContent('Escale alguém na rota');
    expect(within(aviso).getByTestId('sem-previsao')).toHaveTextContent('Sem previsão');
    expect(within(aviso).getByTestId('proximo-passo')).toHaveTextContent('Atribuir um responsável.');
  });

  it('sem aviso do QR em aberto, a seção não aparece', () => {
    abrir(<Lista dados={lista({ avisos_do_qr: [] })} />, '/chamados/');
    expect(screen.queryByTestId('avisos-do-qr')).toBeNull();
  });

  it('mostra os números, os selos e os links como a tela antiga', () => {
    abrir(<Lista dados={lista()} />, '/chamados/');
    expect(screen.getByText('66,7%')).toBeInTheDocument();
    expect(screen.getByText('2,5 dias')).toBeInTheDocument();
    expect(screen.getByText('atrasado').closest('a')).toHaveClass('ch-num', 'alerta');
    expect(screen.getByText('atrasado há 2h')).toHaveClass('ch-prazo', 'atrasado');
    expect(screen.getByText('Torneira vazando').closest('a')).toHaveAttribute('href', '/chamados/7');
    expect(screen.getByText('Torneira vazando').closest('a')).toHaveClass('ch-item', 'atrasado');
    // Sem dono, o selo de alerta na linha do chamado.
    expect(screen.getByTestId('sem-responsavel')).toHaveTextContent('Sem responsável');
    expect(screen.getByTestId('sem-responsavel')).toHaveClass('badge', 'text-bg-warning');
    // As abas guardam o filtro; os números do topo só a operação.
    expect(screen.getByRole('link', { name: 'Todos' })).toHaveAttribute('href', '/chamados/?client_id=3&visao=todos&prioridade=alta');
    expect(screen.getByRole('link', { name: 'Em aberto' })).toHaveClass('ativo');
    // Teste de estresse 2: o cartão diz o que conta — chamados.
    expect(screen.getByText('chamados em aberto').closest('a')).toHaveAttribute('href', '/chamados/?client_id=3&visao=abertos');
    expect(screen.getByRole('link', { name: /Abrir chamado/ })).toHaveAttribute('href', '/chamados/novo?client_id=3');
  });

  it('o chamado não atribuído tem o alerta na linha, o contador no topo e a aba dele', () => {
    abrir(<Lista dados={lista({
      chamados: [resumo(NA_FILA), resumo({ id: 8, numero: 'OS-00008', titulo: 'Lâmpada', responsavel: 'Caio', sem_responsavel: false,
        fila_rotulo: 'Manutenção', acompanhamento: { responsavel: COM_O_CAIO, previsao: PREVISAO, proximo_passo: 'Aguardando Caio iniciar o atendimento.' } })],
      visoes: [['abertos', 'Em aberto'], ['sem_responsavel', 'Sem responsável'], ['todos', 'Todos']],
      numeros: { em_aberto: 2, atrasados: 1, aguardando_confirmacao: 0, dias: 30, pct_no_prazo: 'Sem dados', tempo_medio: 'Sem dados',
        sem_responsavel: 1, base_no_prazo: 'nenhum chamado resolvido com prazo no período', de_teste: null } })} />, '/chamados/');
    // Na linha: o selo "Chamado não atribuído", com a fila em que ele espera.
    const naFila = screen.getByText('Torneira vazando').closest('a')!;
    expect(within(naFila).getByTestId('sem-responsavel')).toHaveTextContent('Chamado não atribuído · fila Manutenção');
    expect(naFila).toHaveTextContent('Grupo GL · CD 1 · Limpeza · Copa · Hidráulica');
    // Responsável, previsão e próximo passo — os três, em toda linha.
    expect(within(naFila).getByTestId('responsavel-nao-atribuido')).toHaveTextContent('Não atribuído');
    expect(within(naFila).getByTestId('responsavel-nao-atribuido')).toHaveTextContent(
      'Motivo: ninguém foi atribuído a este chamado. Atribua o chamado a alguém da equipe.');
    expect(within(naFila).getByTestId('previsao')).toHaveTextContent('amanhã às 08:00');
    expect(within(naFila).getByTestId('proximo-passo')).toHaveTextContent('Atribuir um responsável');
    const comDono = screen.getByText('Lâmpada').closest('a')!;
    expect(within(comDono).queryByTestId('sem-responsavel')).toBeNull();
    expect(within(comDono).getByTestId('responsavel')).toHaveTextContent('Caio');
    expect(within(comDono).getByTestId('proximo-passo')).toHaveTextContent('Aguardando Caio iniciar o atendimento.');
    // No topo: o contador, em alerta, que leva à aba "Sem responsável".
    const cartao = screen.getByTestId('cartao-sem-responsavel');
    expect(cartao).toHaveTextContent('1sem responsável');
    expect(cartao).toHaveClass('ch-num', 'alerta');
    expect(cartao).toHaveAttribute('href', '/chamados/?client_id=3&visao=sem_responsavel');
    expect(screen.getByRole('link', { name: 'Sem responsável' })).toHaveAttribute(
      'href', '/chamados/?client_id=3&visao=sem_responsavel&prioridade=alta');
    // Uma aba acesa só: a da visão que veio do servidor.
    expect(document.querySelectorAll('.ch-abas .ativo')).toHaveLength(1);
    expect(screen.getByRole('link', { name: 'Em aberto' })).toHaveAttribute('aria-current', 'page');
    // Sem base, "Sem dados" — e a tela diz de onde sai a conta do "no prazo".
    expect(screen.getAllByText('Sem dados')).toHaveLength(2);
    expect(screen.getByTestId('base-dos-numeros')).toHaveTextContent(
      '“Resolvidos no prazo” mede só o chamado que tinha prazo: nenhum chamado resolvido com prazo no período.');
  });

  it('sem chamado sem responsável, o contador não fica em alerta; a operação de teste leva o selo', () => {
    abrir(<Lista dados={lista({ chamados: [resumo({ responsavel: 'Caio', de_teste: 'Teste — fora dos indicadores' })],
      numeros: { em_aberto: 1, atrasados: 0, aguardando_confirmacao: 0, dias: 30, pct_no_prazo: '66,7%', tempo_medio: '2,5 dias',
        sem_responsavel: 0, base_no_prazo: '3 chamados resolvidos com prazo',
        de_teste: '2 chamados em aberto de operações de teste não entram nestes números.' } })} />, '/chamados/');
    expect(screen.getByTestId('cartao-sem-responsavel')).not.toHaveClass('alerta');
    expect(screen.getByTestId('de-teste')).toHaveTextContent('Teste — fora dos indicadores');
    expect(screen.getByTestId('base-dos-numeros')).toHaveTextContent('não entram nestes números');
  });

  it('a lista longa tem busca: acha pelo número, pelo título ou pelo responsável', async () => {
    const muitos = Array.from({ length: 9 }, (_, i) => resumo({ id: 20 + i, numero: `OS-000${20 + i}`,
      titulo: i === 4 ? 'Portão travado' : `Lâmpada ${i}`, responsavel: i === 4 ? 'Sueli' : 'Caio' }));
    abrir(<Lista dados={lista({ chamados: muitos })} />, '/chamados/');
    await userEvent.type(screen.getByLabelText('Buscar chamado'), 'sueli');
    expect(screen.getByText('Portão travado')).toBeInTheDocument();
    expect(screen.queryByText('Lâmpada 0')).toBeNull();
    await userEvent.clear(screen.getByLabelText('Buscar chamado'));
    await userEvent.type(screen.getByLabelText('Buscar chamado'), 'nada disso');
    expect(screen.getByTestId('busca-sem-resultado')).toBeInTheDocument();
  });

  it('o urgente sem responsável leva o nome do alerta dele na linha do chamado', () => {
    abrir(<Lista dados={lista({ chamados: [resumo({ ...NA_FILA, prioridade: 'urgente', prioridade_rotulo: 'Urgente' })] })} />, '/chamados/');
    expect(screen.getByTestId('sem-responsavel')).toHaveTextContent('Chamado urgente não atribuído · fila Manutenção');
    expect(screen.getByTestId('sem-responsavel')).toHaveClass('badge', 'text-bg-danger');
  });

  it('a lista longa dos avisos do QR tem busca: acha pelo local ou pelo problema', async () => {
    const avisos = Array.from({ length: 9 }, (_, i) => ({ id: 40 + i, titulo: i === 4 ? 'Vaso entupido' : `Sujeira ${i}`,
      onde: i === 4 ? 'CD 1 · Vestiário' : 'CD 1 · Copa', situacao: 'Recebida', quando: '27/12 08:00', prazo: null,
      atrasada: false, responsavel: null, url: '/novo/rotas/locais/3/dia' }));
    abrir(<Lista dados={lista({ avisos_do_qr: avisos })} />, '/chamados/');
    const secao = screen.getByTestId('avisos-do-qr');
    await userEvent.type(within(secao).getByLabelText('Buscar aviso'), 'vestiario');
    expect(within(secao).getByText('Vaso entupido')).toBeInTheDocument();
    expect(within(secao).queryByText('Sujeira 0')).toBeNull();
    expect(within(secao).getByTestId('busca-avisos-qr-achados')).toHaveTextContent('1 de 9 avisos');
    await userEvent.clear(within(secao).getByLabelText('Buscar aviso'));
    await userEvent.type(within(secao).getByLabelText('Buscar aviso'), 'nada disso');
    expect(within(secao).getByTestId('busca-sem-resultado')).toBeInTheDocument();
  });

  it('o filtro vai ao endereço com o formulário inteiro, como o GET da antiga', async () => {
    abrir(<Lista dados={lista()} />, '/chamados/');
    await userEvent.selectOptions(screen.getByLabelText('Categoria'), 'eletrica');
    expect(screen.getByTestId('onde')).toHaveTextContent('/chamados/?client_id=3&prioridade=alta&categoria=eletrica&visao=abertos');
  });

  it('sem chamado, o texto de cada aba; quem só lê não vê "Abrir chamado"', () => {
    const { unmount } = abrir(<Lista dados={lista({ chamados: [], visao: 'atrasados', pode_abrir: false })} />);
    // A lista vazia diz por quê (a aba, a operação, o filtro) e o que fazer.
    expect(screen.getByTestId('lista-vazia')).toHaveTextContent(
      'Nenhum chamado atrasado. Vale para a operação escolhida, com o filtro de prioridade ou de categoria acima. '
      + 'Tire o filtro para ver os demais.');
    expect(screen.queryByRole('link', { name: /Abrir chamado/ })).toBeNull();
    unmount();
    abrir(<Lista dados={lista({ chamados: [], visao: 'sem_responsavel', client_id: null, prioridade: '' })} />);
    expect(screen.getByTestId('lista-vazia')).toHaveTextContent(
      'Nenhum chamado sem responsável. Vale para todas as suas operações. Os demais chamados estão na aba “Todos”.');
  });

  it('a lista cortada avisa como a antiga', () => {
    abrir(<Lista dados={lista({ cortada: true })} />);
    expect(screen.getByText(/Mostrando os 100 chamados mais recentes/)).toBeInTheDocument();
  });

  it('o endereço da lista deixa de fora o vazio', () => {
    expect(urlDaLista([['client_id', null], ['visao', 'todos'], ['prioridade', '']])).toBe('/novo/chamados/?visao=todos');
  });
});

describe('os selos', () => {
  it('cada tipo de prazo tem a classe da antiga', () => {
    const { rerender } = render(<SeloPrazo selo={{ tipo: 'vence', perto: true, texto: 'vence em 2h' }} />);
    expect(screen.getByText('vence em 2h')).toHaveClass('ch-prazo', 'perto');
    rerender(<SeloPrazo selo={{ tipo: 'vence', perto: false, texto: 'vence 05/11 10:00' }} />);
    expect(screen.getByText('vence 05/11 10:00').className).toBe('ch-prazo');
    rerender(<SeloPrazo selo={{ tipo: 'ok', perto: false, texto: 'resolvido 01/11 10:00' }} />);
    expect(screen.getByText('resolvido 01/11 10:00')).toHaveClass('ch-prazo', 'ok');
    // "Aguardando": o relógio do prazo está parado (D8), sem vermelho nem ícone.
    rerender(<SeloPrazo selo={{ tipo: 'parado', perto: false, texto: 'prazo parado' }} />);
    expect(screen.getByText('prazo parado').className).toBe('ch-prazo');
    expect(document.querySelector('.ch-prazo i')).toBeNull();
    // Em aberto e sem prazo: o selo diz "sem prazo" (antes não aparecia nada).
    rerender(<SeloPrazo selo={{ tipo: 'sem_prazo', perto: false, texto: 'sem prazo' }} />);
    expect(screen.getByTestId('sem-prazo')).toHaveTextContent('sem prazo');
    rerender(<SeloPrazo selo={null} />);
    expect(document.querySelector('.ch-prazo')).toBeNull();
  });
});

describe('abrir', () => {
  const FILAS: [string, string][] = [['manutencao', 'Manutenção'], ['limpeza', 'Limpeza e conservação'],
    ['seguranca', 'Segurança e portaria'], ['gestao', 'Gestão e administração']];
  const dados = { contratos: [{ id: 3, nome: 'CD 1', rotulo: 'Grupo GL · CD 1' }, { id: 4, nome: 'CD 2', rotulo: 'CD 2' }],
    client_id: null, areas: { 3: [{ id: 8, nome: 'Limpeza' }] }, prioridades: PRI, categorias: CAT,
    filas: FILAS, fila_da_categoria: { eletrica: 'manutencao', outro: 'gestao' } };
  // O que o servidor diz ANTES de salvar: quem será o responsável automático
  // (ou que não haverá), quem recebe o aviso e a régua de prazo que vale.
  const ENCARREGADA = { id: 5, nome: 'Bia', papel: 'encarregado', regra: 'encarregado da operação',
    rotulo: 'Bia (encarregado da operação)', atribuido: true, motivo: null, acao: null, acompanha: null, e_voce: false };
  const NINGUEM = { id: null, nome: null, papel: null, regra: null, rotulo: 'Não atribuído', atribuido: false,
    motivo: 'não há ninguém escalado na rota desta operação hoje nem encarregado ativo ligado a ela',
    acao: 'Escale alguém na rota (Rotina das operações) ou ligue um encarregado à operação (Pessoas e acessos).',
    acompanha: null, e_voce: false };
  const REGUA = { cliente: 'Grupo GL', do_cliente: false, origem: 'padrão do sistema', itens: [],
    texto: 'Prazo para resolver: urgente 4 h · alta 24 h · média 3 dias · baixa 7 dias. Origem: padrão do sistema.' };

  it('as áreas seguem a operação escolhida; a caixa nunca fica desligada e diz o que falta (teste 360-3)', async () => {
    abrir(<Novo dados={{ ...dados, areas: { 3: [{ id: 8, nome: 'Limpeza' }, { id: 'ponto:21', nome: 'Banheiro 01' }] } }} />,
      '/chamados/novo');
    const area = () => screen.getByLabelText(/Área \/ serviço/) as HTMLSelectElement;
    expect(screen.getByLabelText('Operação')).toHaveValue('');
    // A operação aparece com o cliente na frente (Cliente › Contrato › Operação).
    expect(screen.getByRole('option', { name: 'Grupo GL · CD 1' })).toHaveValue('3');
    // Sem operação: a caixa pede a operação, em vez de ficar cinza e muda.
    expect(area()).not.toBeDisabled();
    expect(area().options[0].textContent).toBe('Escolha a operação primeiro');
    expect(document.getElementById('area-ajuda')!.textContent).toBe('As áreas aparecem depois de escolher a operação.');
    await userEvent.selectOptions(screen.getByLabelText('Operação'), '3');
    expect(area()).not.toBeDisabled();
    expect(screen.getByRole('option', { name: 'Limpeza' })).toBeInTheDocument();
    // A área da operação que tem QR entra na lista, e vai como ``ponto:<id>``.
    await userEvent.selectOptions(area(), 'Banheiro 01');
    expect(area()).toHaveValue('ponto:21');
    // A operação sem área nenhuma: a caixa diz isso e para onde vai o "onde".
    await userEvent.selectOptions(screen.getByLabelText('Operação'), '4');
    expect(area()).not.toBeDisabled();
    expect(area()).toHaveValue('');
    expect(area().options).toHaveLength(1);
    expect(area().options[0].textContent).toBe('Esta operação ainda não tem área cadastrada');
    expect(document.getElementById('area-ajuda')!.textContent).toContain('diga onde é no campo “Onde?”');
    expect(screen.getByLabelText('Categoria')).toHaveValue('outro');
    expect(screen.getByLabelText('Prioridade')).toHaveValue('media');
  });

  it('uma operação só já vem escolhida, sem "Escolha…"', () => {
    abrir(<Novo dados={{ ...dados, contratos: [{ id: 3, nome: 'CD 1' }] }} />);
    expect(screen.getByLabelText('Operação')).toHaveValue('3');
    expect(screen.queryByRole('option', { name: 'Escolha…' })).toBeNull();
  });

  it('antes de salvar, diz quem será o responsável automático e a régua de prazo, com a origem', async () => {
    respostas['/api/v1/chamados/avisados?client_id=3'] = { status: 200, corpo: {
      client_id: 3, so_voce: false, pessoas: [{ nome: 'Gustavo', perfil: 'Gerente' }], responsavel: ENCARREGADA, regua: REGUA } };
    abrir(<Novo dados={dados} />, '/chamados/novo');
    // Sem operação escolhida, os dois quadros e o prazo pedem a operação.
    expect(screen.getByRole('region', { name: 'Quem será o responsável' })).toHaveTextContent(
      'Escolha a operação para ver quem será o responsável por este chamado.');
    expect(document.getElementById('regua-prazo')).toHaveTextContent('O prazo para resolver aparece depois de escolher a operação');
    expect(document.getElementById('fila')).toBeNull();
    await userEvent.selectOptions(screen.getByLabelText('Operação'), '3');
    const quadro = await screen.findByTestId('responsavel-automatico');
    expect(quadro).toHaveTextContent('Responsável automático: Bia (encarregado da operação).');
    expect(quadro).toHaveTextContent('O chamado já nasce com essa pessoa, que recebe o aviso.');
    // Com responsável automático, a fila não é pedida.
    expect(document.getElementById('fila')).toBeNull();
    expect(screen.queryByTestId('chamado-nao-atribuido')).toBeNull();
    // O prazo herdado aparece como herdado, com a origem — nada é gravado.
    expect(document.getElementById('regua-prazo')).toHaveTextContent(
      'Prazo para resolver: urgente 4 h · alta 24 h · média 3 dias · baixa 7 dias. Origem: padrão do sistema.');
    expect(screen.getByRole('region', { name: 'Quem será avisado ao salvar' })).toHaveTextContent(
      'Uma pessoa recebe o aviso no sino do sistema (é da gestão ou da supervisão ligada a esta operação), além do responsável:');
  });

  it('quando o responsável automático é quem abre, a tela diz "você"', () => {
    abrir(<Novo dados={{ ...dados, client_id: 3, avisados: { client_id: 3, pessoas: [], so_voce: false,
      responsavel: { ...ENCARREGADA, e_voce: true }, regua: { ...REGUA, do_cliente: true, origem: 'régua do cliente Grupo GL',
        texto: 'Prazo para resolver: urgente 2 h. Origem: régua do cliente Grupo GL.' } } }} />);
    expect(screen.getByTestId('responsavel-automatico')).toHaveTextContent(
      'Responsável automático: você (encarregado da operação). O chamado já nasce com você.');
    expect(document.getElementById('regua-prazo')).toHaveTextContent('Origem: régua do cliente Grupo GL.');
  });

  it('sem ninguém para receber, o alerta "Chamado não atribuído" e a fila obrigatória', async () => {
    respostas['/api/v1/chamados/'] = { status: 200, corpo: { recados: [{ tipo: 'warning',
      texto: 'Chamado OS-00009 aberto. ATENÇÃO: chamado não atribuído — está na fila Limpeza e conservação.' }], destino: '/novo/chamados/9' } };
    abrir(<Novo dados={{ ...dados, client_id: 3, avisados: { client_id: 3, so_voce: false,
      pessoas: [{ nome: 'Gustavo', perfil: 'Gerente' }], responsavel: NINGUEM, regua: REGUA } }} />, '/chamados/novo');
    const alerta = screen.getByTestId('chamado-nao-atribuido');
    expect(alerta).toHaveAttribute('role', 'alert');
    expect(alerta).toHaveTextContent('Chamado não atribuído. Este chamado vai nascer sem responsável: '
      + 'não há ninguém escalado na rota desta operação hoje nem encarregado ativo ligado a ela.');
    expect(alerta).toHaveTextContent('Escale alguém na rota (Rotina das operações) ou ligue um encarregado à operação');
    // A fila é obrigatória, e vem sugerida pela categoria ("Outro" → Gestão).
    const fila = screen.getByLabelText(/Fila de atendimento/) as HTMLSelectElement;
    expect(fila).toBeRequired();
    expect(fila).toHaveValue('gestao');
    expect(within(alerta).getByText('(obrigatória)')).toBeInTheDocument();
    expect(document.getElementById('fila-ajuda')).toHaveTextContent('Sugestão pela categoria escolhida: Gestão e administração.');
    await userEvent.selectOptions(screen.getByLabelText('Categoria'), 'eletrica');
    expect(fila).toHaveValue('manutencao');
    // Quem escolhe outra fila fica com a escolha, mesmo trocando a categoria.
    await userEvent.selectOptions(fila, 'limpeza');
    await userEvent.selectOptions(screen.getByLabelText('Categoria'), 'outro');
    expect(fila).toHaveValue('limpeza');
    await userEvent.type(screen.getByLabelText('O que está errado?'), 'Lixo no pátio');
    await userEvent.click(screen.getByRole('button', { name: 'Abrir chamado' }));
    await waitFor(() => expect(screen.getByTestId('onde')).toHaveTextContent('/chamados/9'));
    expect((chamadas[0].init!.body as FormData).get('fila')).toBe('limpeza');
  });

  it('escolhida a prioridade urgente, o alerta antes de salvar é o do urgente', async () => {
    abrir(<Novo dados={{ ...dados, client_id: 3, avisados: { client_id: 3, so_voce: false,
      pessoas: [{ nome: 'Gustavo', perfil: 'Gerente' }], responsavel: NINGUEM, regua: REGUA } }} />, '/chamados/novo');
    expect(screen.getByTestId('chamado-nao-atribuido')).toHaveTextContent('Chamado não atribuído.');
    await userEvent.selectOptions(screen.getByLabelText('Prioridade'), 'urgente');
    expect(screen.getByTestId('chamado-nao-atribuido')).toHaveTextContent('Chamado urgente não atribuído.');
    expect(screen.getByLabelText(/Fila de atendimento/)).toBeRequired();
  });

  it('envia o formulário (com as fotos) e vai ao chamado com o recado', async () => {
    respostas['/api/v1/chamados/'] = { status: 200, corpo: { recados: [{ tipo: 'success', texto: 'Chamado OS-00009 aberto.' }], destino: '/novo/chamados/9' } };
    abrir(<Novo dados={{ ...dados, client_id: 3, avisados: { client_id: 3, pessoas: [], so_voce: true } }} />, '/chamados/novo');
    await userEvent.type(screen.getByLabelText('O que está errado?'), 'Lâmpada');
    await userEvent.upload(screen.getByLabelText(/Fotos/), new File(['x'], 'a.png', { type: 'image/png' }));
    await userEvent.click(screen.getByRole('button', { name: 'Abrir chamado' }));
    await waitFor(() => expect(screen.getByTestId('onde')).toHaveTextContent('/chamados/9'));
    const corpo = chamadas[0].init!.body as FormData;
    expect(chamadas[0].url).toBe('/api/v1/chamados/');
    expect(corpo.get('client_id')).toBe('3');
    expect(corpo.get('titulo')).toBe('Lâmpada');
    // (o jsdom não põe no FormData o arquivo do ``upload``: basta o campo ir)
    expect(corpo.has('arquivo')).toBe(true);
  });

  it('antes de salvar, diz quem será avisado; sem operação escolhida, pede a operação', async () => {
    respostas['/api/v1/chamados/avisados?client_id=3'] = { status: 200, corpo: {
      client_id: 3, so_voce: false,
      pessoas: [{ nome: 'Gustavo', perfil: 'Gerente' }, { nome: 'Sueli', perfil: 'Supervisor' }] } };
    abrir(<Novo dados={dados} />, '/chamados/novo');
    expect(screen.getByText(/Escolha a operação para ver quem recebe o aviso/)).toBeInTheDocument();
    await userEvent.selectOptions(screen.getByLabelText('Operação'), '3');
    expect(await screen.findByText('Gustavo')).toBeInTheDocument();
    const caixa = screen.getByRole('region', { name: 'Quem será avisado ao salvar' });
    expect(caixa).toHaveTextContent('2 pessoas recebem o aviso');
    expect(caixa).toHaveTextContent('Gustavo — Gerente');
    expect(caixa).toHaveTextContent('Sueli — Supervisor');
    expect(chamadas.map((c) => c.url)).toEqual(['/api/v1/chamados/avisados?client_id=3']);
  });

  it('sem ninguém para avisar, o aviso é explícito antes de salvar', async () => {
    respostas['/api/v1/chamados/avisados?client_id=4'] = { status: 200, corpo: { client_id: 4, pessoas: [], so_voce: false } };
    // A operação que já veio escolhida traz a lista com a tela: sem busca.
    abrir(<Novo dados={{ ...dados, client_id: 3, avisados: { client_id: 3, pessoas: [{ nome: 'Gustavo', perfil: 'Gerente' }], so_voce: false } }} />);
    expect(screen.getByText('Gustavo')).toBeInTheDocument();
    expect(screen.getByText(/Uma pessoa recebe o aviso/)).toBeInTheDocument();
    expect(chamadas).toHaveLength(0);
    await userEvent.selectOptions(screen.getByLabelText('Operação'), '4');
    const alerta = await screen.findByRole('alert');
    expect(alerta).toHaveTextContent('Ninguém será avisado deste chamado.');
    expect(alerta).toHaveTextContent('o administrador é alertado');
    expect(screen.queryByText('Gustavo')).toBeNull();
  });

  it('quando só quem abre cuida do local, diz "ninguém além de você"', () => {
    abrir(<Novo dados={{ ...dados, client_id: 3, avisados: { client_id: 3, pessoas: [], so_voce: true } }} />);
    expect(screen.getByText('Ninguém além de você.')).toBeInTheDocument();
    expect(screen.queryByRole('alert')).toBeNull();
  });

  it('se a conferência falhar, o chamado ainda pode ser aberto', async () => {
    respostas['/api/v1/chamados/avisados?client_id=4'] = { status: 500, corpo: { error: 'x' } };
    abrir(<Novo dados={dados} />);
    await userEvent.selectOptions(screen.getByLabelText('Operação'), '4');
    expect(await screen.findByText(/Não foi possível conferir agora quem será avisado/)).toBeInTheDocument();
    // Sem saber se haverá responsável, a fila fica à mão "por garantia" (não obrigatória).
    expect(screen.getByRole('region', { name: 'Quem será o responsável' })).toHaveTextContent(
      'Não foi possível conferir agora quem será o responsável.');
    expect(screen.getByLabelText(/Fila de atendimento/)).not.toBeRequired();
    expect(document.getElementById('regua-prazo')).toHaveTextContent('Não foi possível conferir agora o prazo que vale nesta operação.');
    expect(screen.getByRole('button', { name: 'Abrir chamado' })).not.toBeDisabled();
  });
});

describe('o chamado', () => {
  it('mostra só as ações disponíveis, abertas como na antiga', () => {
    abrir(<Ver dados={chamado()} />);
    expect(screen.getByRole('button', { name: /Iniciar atendimento/ })).toBeInTheDocument();
    expect(screen.queryByText('Resolver')).toBeNull();
    // Sem responsável, a atribuição já vem aberta — a qualquer pessoa da equipe.
    expect(screen.getByText('Atribuir a alguém da equipe').closest('details')).toHaveAttribute('open');
    expect(screen.getByRole('option', { name: 'Caio — Técnico' })).toHaveValue('11');
    expect(screen.getByText('Mudar prioridade').closest('details')).not.toHaveAttribute('open');
    expect(screen.getByRole('link', { name: 'Chamados' })).toHaveAttribute('href', '/chamados/?client_id=3');
    expect(screen.getByAltText('f.png').closest('a')).toHaveAttribute('href', '/chamados/anexos/5');
    expect(screen.getByText('Pinga')).toHaveClass('ch-desc');
  });

  it('o chamado não atribuído traz o alerta com a fila, o motivo e o que fazer', () => {
    const d = chamado();
    d.chamado = { ...d.chamado, ...NA_FILA, responsavel_id: null,
      acompanhamento: { responsavel: NAO_ATRIBUIDO, previsao: PREVISAO, proximo_passo: 'Atribuir um responsável: Atribua o chamado a alguém da equipe.' } };
    abrir(<Ver dados={d} />);
    const alerta = screen.getByTestId('chamado-nao-atribuido');
    expect(alerta).toHaveAttribute('role', 'alert');
    expect(alerta).toHaveTextContent('Chamado não atribuído. Está na fila Manutenção. '
      + 'Motivo: ninguém foi atribuído a este chamado. Atribua o chamado a alguém da equipe.');
    // Responsável, previsão e próximo passo — os três, sempre.
    const linhas = screen.getByTestId('acompanhamento');
    expect(within(linhas).getByTestId('responsavel-nao-atribuido')).toHaveTextContent('Não atribuído');
    expect(within(linhas).getByTestId('previsao')).toHaveTextContent('amanhã às 08:00');
    expect(within(linhas).getByTestId('proximo-passo')).toHaveTextContent('Atribuir um responsável');
    expect(screen.getByText('Fila').nextElementSibling).toHaveTextContent('Manutenção');
    expect(screen.getByText('Operação').nextElementSibling).toHaveTextContent('Grupo GL · CD 1 · Limpeza');
  });

  it('o urgente sem responsável traz no detalhe o alerta do urgente', () => {
    abrir(<Ver dados={chamado({ chamado: { ...chamado().chamado, ...NA_FILA, prioridade: 'urgente', prioridade_rotulo: 'Urgente' } })} />, '/chamados/7');
    const alerta = screen.getByTestId('chamado-nao-atribuido');
    expect(alerta).toHaveTextContent('Chamado urgente não atribuído. Está na fila Manutenção.');
    expect(alerta).toHaveClass('alert-danger');
  });

  it('o histórico comprido tem busca: acha pela pessoa ou pelo texto', async () => {
    const eventos = Array.from({ length: 9 }, (_, i) => ({ tipo: 'comentario', autor: i === 4 ? 'Sueli' : 'Ana',
      rotulo: 'comentou', quando: '01/11/2026 08:00', texto: i === 4 ? 'Peça encomendada' : `Passo ${i}` }));
    abrir(<Ver dados={chamado({ eventos })} />, '/chamados/7');
    await userEvent.type(screen.getByLabelText('Buscar no histórico'), 'encomendada');
    expect(screen.getByText('Peça encomendada')).toBeInTheDocument();
    expect(screen.queryByText('Passo 0')).toBeNull();
    expect(screen.getByTestId('busca-historico-achados')).toHaveTextContent('1 de 9 registros');
  });

  it('com responsável, sem alerta: a ação vira "Trocar responsável", fechada, com o atual escolhido', () => {
    const d = chamado();
    d.chamado = { ...d.chamado, responsavel: 'Caio', responsavel_id: 11, sem_responsavel: false, fila_rotulo: 'Manutenção',
      acompanhamento: { responsavel: COM_O_CAIO, previsao: PREVISAO, proximo_passo: 'Aguardando Caio iniciar o atendimento.' } };
    abrir(<Ver dados={d} />);
    expect(screen.queryByTestId('chamado-nao-atribuido')).toBeNull();
    expect(screen.getByText('Trocar responsável').closest('details')).not.toHaveAttribute('open');
    expect(screen.getByLabelText('Responsável')).toHaveValue('11');
    expect(within(screen.getByTestId('acompanhamento')).getByTestId('responsavel')).toHaveTextContent('Caio');
    expect(screen.getByTestId('proximo-passo')).toHaveTextContent('Aguardando Caio iniciar o atendimento.');
  });

  it('o responsável gravado que ficou inativo conta como não atribuído, e a tela diz quem era', () => {
    const d = chamado();
    d.chamado = { ...d.chamado, responsavel: 'Caio', responsavel_id: 11, sem_responsavel: true, responsavel_inativo: 'Caio',
      fila_rotulo: 'Manutenção' };
    abrir(<Ver dados={d} />);
    expect(screen.getByTestId('chamado-nao-atribuido')).toHaveTextContent(
      'O responsável gravado, Caio, está inativo ou não cuida mais desta operação.');
  });

  it('sem ninguém disponível, a troca de responsável fica bloqueada com o motivo e o que fazer', () => {
    const frase = 'Não há ninguém disponível para receber este chamado: nenhuma pessoa ativa (encarregado, técnico, supervisor, '
      + 'coordenador ou gerente) está ligada a esta operação. Ligue alguém à operação em Pessoas e acessos e atribua de novo. '
      + 'O responsável não foi trocado.';
    const { unmount } = abrir(<Ver dados={chamado({ tecnicos: [], sem_tecnicos: frase })} />);
    let bloqueio = screen.getByTestId('sem-quem-atribuir');
    expect(bloqueio).toHaveAttribute('role', 'alert');
    expect(bloqueio).toHaveTextContent('Não dá para atribuir agora. ' + frase);
    // Nem seletor vazio, nem botão que não leva a lugar nenhum.
    expect(screen.queryByLabelText('Responsável')).toBeNull();
    expect(screen.queryByRole('button', { name: 'Atribuir' })).toBeNull();
    unmount();
    // Com responsável gravado: o mesmo bloqueio, dito como troca.
    const d = chamado({ tecnicos: [], sem_tecnicos: frase });
    d.chamado = { ...d.chamado, responsavel: 'Caio', responsavel_id: 11, sem_responsavel: false };
    abrir(<Ver dados={d} />);
    bloqueio = screen.getByTestId('sem-quem-atribuir');
    expect(bloqueio).toHaveTextContent('Não dá para trocar o responsável agora. ' + frase);
    expect(screen.queryByRole('button', { name: 'Atribuir' })).toBeNull();
  });

  it('sem prazo, a tela diz "Sem prazo" e a previsão traz o motivo e o que fazer', () => {
    const d = chamado();
    d.chamado = { ...d.chamado, prazo: 'Sem prazo', atrasado: false, prazo_selo: { tipo: 'sem_prazo', perto: false, texto: 'sem prazo' },
      responsavel: 'Caio', responsavel_id: 11, sem_responsavel: false,
      acompanhamento: { responsavel: COM_O_CAIO, previsao: SEM_PREVISAO, proximo_passo: 'Aguardando Caio iniciar o atendimento.' } };
    abrir(<Ver dados={d} />);
    expect(screen.getByTestId('sem-prazo')).toHaveTextContent('sem prazo');
    expect(screen.getByText('Prazo').nextElementSibling).toHaveTextContent('Sem prazo');
    const previsao = screen.getByTestId('sem-previsao');
    expect(previsao).toHaveTextContent('Sem previsão');
    expect(previsao).toHaveTextContent('Motivo: este chamado não tem prazo. Mude a prioridade do chamado para o prazo ser calculado.');
  });

  it('sem ação, sem o cartão "O que fazer agora"', () => {
    abrir(<Ver dados={chamado({ acoes: [], pode_anexar: false, materiais: [] })} />);
    expect(screen.queryByText('O que fazer agora')).toBeNull();
    expect(screen.queryByRole('button', { name: 'Anexar' })).toBeNull();
    expect(screen.queryByRole('button', { name: 'Lançar material' })).toBeNull();
  });

  it('a ação vai ao mesmo caminho da antiga, com o mesmo campo "acao"', async () => {
    respostas['/api/v1/chamados/7/acao'] = { status: 200, corpo: { recados: [{ tipo: 'success', texto: 'Atribuído.' }], destino: '/novo/chamados/7' } };
    abrir(<Ver dados={chamado()} />, '/chamados/7');
    await userEvent.selectOptions(screen.getByLabelText('Responsável'), '11');
    await userEvent.click(screen.getByRole('button', { name: 'Atribuir' }));
    await waitFor(() => expect(chamadas).toHaveLength(1));
    const corpo = chamadas[0].init!.body as FormData;
    expect(corpo.get('acao')).toBe('atribuir');
    expect(corpo.get('responsavel_id')).toBe('11');
  });

  it('a recusa do servidor aparece no topo', async () => {
    respostas['/api/v1/chamados/7/acao'] = { status: 400, corpo: { error: 'Escreva o comentário.' } };
    abrir(<Ver dados={chamado()} />, '/chamados/7');
    fireEvent.submit(screen.getByRole('button', { name: 'Comentar' }).closest('form')!);
    expect(await screen.findByText('Escreva o comentário.')).toBeInTheDocument();
  });

  it('o material vai à mesma ação do formulário antigo, de volta ao chamado', async () => {
    abrir(<Ver dados={chamado()} />, '/chamados/7');
    await userEvent.type(screen.getByLabelText('Quantidade'), '1,5');
    await userEvent.click(screen.getByRole('button', { name: 'Lançar material' }));
    await waitFor(() => expect(chamadas).toHaveLength(1));
    expect(chamadas[0].url).toBe('/api/v1/materiais/locais/3/consumo');
    const corpo = chamadas[0].init!.body as FormData;
    expect([corpo.get('material_id'), corpo.get('quantidade'), corpo.get('chamado_id'), corpo.get('voltar')]).toEqual(['2', '1,5', '7', 'chamado']);
  });

  it('a espera, a solução e o tempo parado como a antiga escreve', () => {
    const d = chamado({ acoes: ['retomar', 'resolver'] });
    d.chamado = { ...d.chamado, status: 'aguardando', motivo_espera: 'Peça', pausa: '1 h 5 min aguardando (somado ao prazo)', origem: 'preventiva' };
    abrir(<Ver dados={d} />);
    expect(screen.getByText('Aguardando:').parentElement).toHaveTextContent('Aguardando: Peça');
    expect(screen.getByText('1 h 5 min aguardando (somado ao prazo)')).toBeInTheDocument();
    expect(screen.getByText('Manutenção preventiva programada')).toBeInTheDocument();
    expect(screen.queryByText(/Para fazer esta preventiva/)).toBeNull();      // só aberta ou em atendimento
    expect(screen.getByText('Resolver').closest('details')).toHaveAttribute('open');
    // Sem regra no cliente, a foto do serviço feito é opcional.
    expect(screen.queryByTestId('foto-obrigatoria')).toBeNull();
    expect(document.getElementById('arq-resolver')).not.toBeRequired();
  });

  it('onde o cliente pediu, a foto de conclusão é obrigatória e a tela diz por quê', () => {
    const d = chamado({ acoes: ['resolver'] });
    d.chamado = { ...d.chamado, status: 'em_atendimento', foto_de_conclusao: 'o tipo "Limpeza"' };
    abrir(<Ver dados={d} />);
    expect(screen.getByTestId('foto-obrigatoria')).toHaveTextContent(
      '(obrigatória: neste cliente, o tipo "Limpeza" só se conclui com foto)');
    const campo = document.getElementById('arq-resolver') as HTMLInputElement;
    expect(campo).toBeRequired();
    expect(campo).toHaveAttribute('accept', 'image/*');
  });
});

describe('as demandas', () => {
  const dados: DadosDasDemandas = {
    itens: [{ tipo: 'chamado', tipo_rotulo: 'Chamado', situacao: 'atrasada', situacao_rotulo: 'Atrasada', numero: 'OS-00007',
      titulo: 'Torneira', local: 'CD 1', estado: 'Aberto', responsavel: 'Caio', prazo: '01/11 08:00', link: '/novo/chamados/7' },
    { tipo: 'insumo', tipo_rotulo: 'Pedido de insumo', situacao: 'sem_prazo', situacao_rotulo: 'Sem prazo', numero: '',
      titulo: 'Papel', local: 'CD 1', estado: 'Novo', responsavel: '', prazo: null, link: '/materiais/pedidos' }],
    locais: [{ id: 3, nome: 'CD 1' }], local: null, tipo: '', situacao: 'atrasada',
    tipos: [['chamado', 'Chamado'], ['insumo', 'Pedido de insumo']],
    situacoes: [['atrasada', 'Atrasada'], ['sem_prazo', 'Sem prazo']], contagem: { atrasada: 1, sem_prazo: 1 },
    links: { cobrancas: '/cobrancas/' } };

  it('os itens levam à tela nova onde já existe, e às antigas nas outras', () => {
    abrir(<Demandas dados={dados} />);
    expect(screen.getByText('Torneira').closest('a')).toHaveAttribute('href', '/chamados/7');
    expect(screen.getByText('Papel').closest('a')).toHaveAttribute('href', '/materiais/pedidos');
    expect(screen.getByText('prazo até 01/11 08:00')).toBeInTheDocument();
    expect(screen.getByText('CD 1 · Aberto · Caio')).toBeInTheDocument();
    expect(screen.getAllByText('Atrasada')[0].closest('a')).toHaveClass('border-primary');
  });

  it('"Nova demanda" abre o chamado, e a tela diz de onde vêm as outras', () => {
    abrir(<Demandas dados={{ ...dados, links: {
      cobrancas: '/novo/cobrancas/', novo_chamado: '/novo/chamados/novo?client_id=3',
      rotina: '/novo/rotas/', estrutura: '/novo/cadastros/', app: '/novo/app' } }} />);
    // O botão leva ao formulário do chamado, já na operação do filtro.
    expect(screen.getByRole('link', { name: 'Nova demanda' })).toHaveAttribute('href', '/chamados/novo?client_id=3');
    const origem = screen.getByText(/"Nova demanda" abre um chamado\. As outras demandas nascem sozinhas/).closest('details')!;
    const itens = within(origem).getAllByRole('listitem').map((li) => li.textContent);
    expect(itens.map((t) => t!.split(':')[0])).toEqual(['Chamado', 'Preventiva', 'Aviso do público',
      'Visita de supervisão', 'Pedido de insumo', 'Cobrança do cliente']);
    expect(itens[1]).toContain('nasce sozinha do plano preventivo da operação');
    expect(itens[2]).toContain('lê o QR de uma área');
    // Os atalhos para a origem de cada uma.
    const atalhos = within(origem).getAllByRole('link').map((a) => [a.textContent, a.getAttribute('href')]);
    expect(atalhos).toEqual([
      ['Rotina das operações', '/rotas/'],
      ['Estrutura e QR das operações', '/cadastros/'], ['Rotina das operações', '/rotas/'],
      ['Aplicativo de campo', '/app'], ['Cobranças do cliente', '/novo/cobrancas/']]);
  });

  it('quem só acompanha (Diretoria) não tem o botão, mas vê de onde cada demanda vem', () => {
    abrir(<Demandas dados={{ ...dados, links: { cobrancas: '/novo/cobrancas/', novo_chamado: null,
      rotina: '/novo/rotas/', estrutura: null, app: '/novo/app' } }} />);
    expect(screen.queryByRole('link', { name: 'Nova demanda' })).toBeNull();
    const origem = screen.getByText('De onde vem cada demanda').closest('details')!;
    expect(within(origem).getAllByRole('listitem')[0]).toHaveTextContent('o seu perfil só acompanha');
    expect(within(origem).queryByRole('link', { name: 'Estrutura e QR das operações' })).toBeNull();
    expect(within(origem).getAllByRole('link', { name: 'Rotina das operações' })).toHaveLength(2);
  });

  it('cada demanda traz responsável, previsão e próximo passo; o chamado sem dono leva o alerta', () => {
    abrir(<Demandas dados={{ ...dados, fora_por_teste: '1 demanda de operação de teste fica fora da contagem.', itens: [
      { ...dados.itens[0], operacao: 'Grupo GL · CD 1', responsavel: '', sem_responsavel: true, fila_rotulo: 'Manutenção',
        acompanhamento: { responsavel: NAO_ATRIBUIDO, previsao: { ...PREVISAO, texto: '01/11/2026 às 08:00', vencida: true },
          proximo_passo: 'Atribuir um responsável: Atribua o chamado a alguém da equipe.' } },
      { ...dados.itens[1], operacao: 'Grupo GL · CD 1', pedido_por: 'Ana', sem_responsavel: false,
        acompanhamento: { responsavel: { ...COM_O_CAIO, regra: 'na rota hoje', papel: 'rota' }, previsao: SEM_PREVISAO,
          proximo_passo: 'Separar o material pedido.' } }] }} />);
    const torneira = screen.getByText('Torneira').closest('a')!;
    expect(within(torneira).getByTestId('demanda-sem-responsavel')).toHaveTextContent('Chamado não atribuído · fila Manutenção');
    // A operação vem com o cliente na frente.
    expect(torneira).toHaveTextContent('Grupo GL · CD 1 · Aberto');
    expect(within(torneira).getByTestId('responsavel-nao-atribuido')).toHaveTextContent(
      'Motivo: ninguém foi atribuído a este chamado. Atribua o chamado a alguém da equipe.');
    expect(within(torneira).getByTestId('previsao')).toHaveTextContent('01/11/2026 às 08:00 (vencida)');
    expect(within(torneira).getByTestId('proximo-passo')).toHaveTextContent('Atribuir um responsável');
    // O pedido de insumo diz quem PEDIU (que não é o responsável) e, sem
    // prazo, "Sem previsão" com o motivo e o que fazer.
    const papel = screen.getByText('Papel').closest('a')!;
    expect(within(papel).queryByTestId('demanda-sem-responsavel')).toBeNull();
    expect(papel).toHaveTextContent('Grupo GL · CD 1 · Novo · pedido por Ana');
    expect(within(papel).getByTestId('responsavel')).toHaveTextContent('Caio (na rota hoje)');
    expect(within(papel).getByTestId('sem-previsao')).toHaveTextContent('Motivo: este chamado não tem prazo.');
    expect(within(papel).getByTestId('proximo-passo')).toHaveTextContent('Separar o material pedido.');
    expect(screen.getByTestId('fora-por-teste')).toHaveTextContent('1 demanda de operação de teste fica fora da contagem.');
    // Um cartão de situação aceso só: o do filtro.
    expect(document.querySelectorAll('a.border-primary')).toHaveLength(1);
    expect(screen.getAllByText('Atrasada')[0].closest('a')).toHaveAttribute('aria-current', 'true');
  });

  it('o urgente sem dono leva o alerta do urgente, e a preventiva vencida diz há quantos dias', () => {
    abrir(<Demandas dados={{ ...dados, itens: [
      { ...dados.itens[0], urgente: true, sem_responsavel: true, fila_rotulo: 'Manutenção' },
      { ...dados.itens[0], tipo: 'preventiva', tipo_rotulo: 'Preventiva', titulo: 'Preventiva: Filtro', link: '/novo/chamados/8',
        vencida: 'Vencida há 3 dias' }] }} />);
    const torneira = screen.getByText('Torneira').closest('a')!;
    expect(within(torneira).getByTestId('demanda-sem-responsavel')).toHaveTextContent('Chamado urgente não atribuído · fila Manutenção');
    expect(within(torneira).queryByTestId('demanda-vencida')).toBeNull();
    const filtro = screen.getByText('Preventiva: Filtro').closest('a')!;
    expect(within(filtro).getByTestId('demanda-vencida')).toHaveTextContent('Vencida há 3 dias');
  });

  it('a fila vazia diz por quê: nada esperando, ou o filtro escondeu — e o que fazer', () => {
    const { unmount } = abrir(<Demandas dados={{ ...dados, itens: [], situacao: '' }} />);
    expect(screen.getByTestId('demandas-vazias')).toHaveTextContent('Nenhuma demanda esperando. Tudo em dia.');
    unmount();
    abrir(<Demandas dados={{ ...dados, itens: [], local: 3, tipo: 'insumo' }} />);
    expect(screen.getByTestId('demandas-vazias')).toHaveTextContent(
      'Nenhuma demanda com o filtro escolhido (operação, tipo, situação). Para ver as demais, deixe os filtros em '
      + '“Todas as operações”, “Todos os tipos” e “Todas as situações” e toque em Filtrar.');
  });

  it('os cartões e o filtro vão aos endereços da antiga', async () => {
    expect(urlDaSituacao('hoje', null, '')).toBe('/novo/demandas/?situacao=hoje&tipo=');
    expect(urlDaSituacao('hoje', 3, 'chamado')).toBe('/novo/demandas/?situacao=hoje&local=3&tipo=chamado');
    abrir(<Demandas dados={dados} />, '/demandas/');
    await userEvent.selectOptions(screen.getByLabelText('Tipo'), 'insumo');
    await userEvent.click(screen.getByRole('button', { name: 'Filtrar' }));
    expect(screen.getByTestId('onde')).toHaveTextContent('/demandas/?local=&tipo=insumo&situacao=atrasada');
  });
});

describe('a preventiva', () => {
  function prev(extra: Partial<DadosDaPreventiva> = {}): DadosDaPreventiva {
    return {
      local: { id: 3, nome: 'CD 1' },
      planos: [{ id: 5, nome: 'Filtro', ativo: true, ponto_id: 2, ponto: 'Copa · Pia', equipamento_id: null, equipamento: null,
        modelo_id: 9, modelo: 'Limpeza', intervalo_dias: 30, antecedencia_dias: 2, proxima_em: '10/11/2026',
        proxima_em_iso: '2026-11-10', prioridade: 'alta', prioridade_rotulo: 'Alta', responsavel_id: 11, responsavel: 'Caio',
        ciclos: [{ vencimento: '10/10/2026', chamado: { url: '/novo/chamados/7', numero: 'OS-00007', status_rotulo: 'Fechado' } },
          { vencimento: '10/09/2026', chamado: null }],
        abre_em: '08/11/2026', abre: 'depois', ordem_aberta: null, pode_abrir_agora: true }],
      modelos: [{ id: 9, nome: 'Limpeza', ativo: true }],
      pontos: [{ id: 1, rotulo: 'Hall · Porta', ativo: true }, { id: 2, rotulo: 'Copa · Pia', ativo: true }],
      equipamentos: [], tecnicos: [{ id: 11, nome: 'Caio' }], prioridades: PRI, hoje: '2026-11-02', pode_montar: true,
      rotina: { a_cada_min: 5, parada: false, ultima: '02/11/2026 às 09:35' }, pode_abrir: true,
      links: { pontos: '/novo/cadastros/locais/3', checklists: '/novo/rotas/locais/3' }, ...extra };
  }

  it('a ordem vencida e não feita mostra há quantos dias, o responsável, a previsão e o próximo passo', () => {
    const base = prev();
    abrir(<Preventiva dados={prev({ planos: [{ ...base.planos[0], ciclos: [
      { vencimento: '30/10/2026', quando: 'Venceu em 30/10/2026', vencido: true, atraso: 'Vencida há 3 dias',
        acompanhamento: { responsavel: COM_O_CAIO, previsao: { ...PREVISAO, texto: '30/10/2026 às 23:59', vencida: true },
          proximo_passo: 'Caio faz o checklist no aplicativo, lendo o QR do ponto: a preventiva está vencida.' },
        chamado: { url: '/novo/chamados/8', numero: 'OS-00008', status_rotulo: 'Aberto' } },
      base.planos[0].ciclos[0]] }] })} />);
    const ordem = screen.getByRole('link', { name: 'OS-00008' }).closest('li')!;
    expect(within(ordem).getByTestId('ordem-vencida')).toHaveTextContent('Vencida há 3 dias');
    expect(within(ordem).getByTestId('responsavel')).toHaveTextContent('Caio');
    expect(within(ordem).getByTestId('previsao')).toHaveTextContent('30/10/2026 às 23:59 (vencida)');
    expect(within(ordem).getByTestId('proximo-passo')).toHaveTextContent('a preventiva está vencida');
    // A ordem em dia continua numa linha só.
    expect(screen.getAllByTestId('ordem-vencida')).toHaveLength(1);
    expect(screen.getAllByTestId('acompanhamento')).toHaveLength(1);
  });

  it('diz o dia e a hora em que a ordem abre, e a última passada da rotina', () => {
    abrir(<Preventiva dados={prev()} />);
    const quadro = screen.getByRole('region', { name: 'Quando a ordem abre' });
    expect(quadro).toHaveTextContent('a partir da 0h (horário de Brasília)');
    expect(quadro).toHaveTextContent('a cada 5 minutos');
    expect(quadro).toHaveTextContent('Última passada da rotina: 02/11/2026 às 09:35 — sem erro.');
    expect(screen.getByText('08/11/2026').tagName).toBe('STRONG');
    expect(screen.getByText(/\(2 dias antes do vencimento\)/)).toBeInTheDocument();
    expect(screen.queryByRole('alert')).toBeNull();
  });

  it('abre hoje: diz que é na próxima passada; já aberta: mostra a ordem e tira o botão', () => {
    const base = prev();
    abrir(<Preventiva dados={prev({ planos: [
      { ...base.planos[0], abre: 'hoje' },
      { ...base.planos[0], id: 6, nome: 'Extintor', abre: 'aberta', pode_abrir_agora: false,
        ordem_aberta: { numero: 'OS-00012', url: '/novo/chamados/12' } }] })} />);
    expect(screen.getByText(/na próxima passada da rotina \(em até 5 minutos\)/)).toBeInTheDocument();
    expect(screen.getByRole('link', { name: 'OS-00012' })).toHaveAttribute('href', '/chamados/12');
    expect(screen.getAllByRole('button', { name: /Abrir agora/ })).toHaveLength(1);
  });

  it('rotina parada vira alerta, com a última passada', () => {
    abrir(<Preventiva dados={prev({ rotina: { a_cada_min: 5, parada: true, ultima: '01/11/2026 às 08:00' } })} />);
    const alerta = screen.getByRole('alert');
    expect(alerta).toHaveTextContent('A rotina automática está parada.');
    expect(alerta).toHaveTextContent('A última passada foi em 01/11/2026 às 08:00.');
  });

  it('"Abrir agora" pergunta na própria tela e envia; cancelando, não envia', async () => {
    // A caixa do navegador não aparece em todo aparelho (teste 360-2): a
    // pergunta é um quadro da página.
    const caixaDoNavegador = vi.spyOn(window, 'confirm');
    abrir(<Preventiva dados={prev()} />, '/preventiva/locais/3');
    await userEvent.click(screen.getByRole('button', { name: 'Abrir agora a ordem de Filtro' }));
    const pergunta = screen.getByRole('alertdialog', { name: 'Confirmação' });
    expect(pergunta).toHaveTextContent('Abrir agora a ordem de Filtro, com vencimento em 10/11/2026?');
    expect(pergunta).toHaveTextContent('O aviso sai na hora para Caio.');
    await userEvent.click(within(pergunta).getByRole('button', { name: 'Cancelar' }));
    expect(screen.queryByRole('alertdialog')).toBeNull();
    expect(chamadas).toHaveLength(0);
    await userEvent.click(screen.getByRole('button', { name: 'Abrir agora a ordem de Filtro' }));
    await userEvent.click(screen.getByRole('button', { name: 'Sim, abrir a ordem agora' }));
    await waitFor(() => expect(chamadas.map((c) => c.url)).toEqual(['/api/v1/preventiva/5/abrir-agora']));
    expect(caixaDoNavegador).not.toHaveBeenCalled();
  });

  it('o servidor recusou o "Abrir agora": o erro aparece na tela', async () => {
    respostas['/api/v1/preventiva/5/abrir-agora'] = { status: 400, corpo: {
      error: 'O checklist deste plano não está publicado.',
      recados: [{ tipo: 'danger', texto: 'O checklist deste plano não está publicado.' }] } };
    abrir(<Preventiva dados={prev()} />, '/preventiva/locais/3');
    await userEvent.click(screen.getByRole('button', { name: 'Abrir agora a ordem de Filtro' }));
    await userEvent.click(screen.getByRole('button', { name: 'Sim, abrir a ordem agora' }));
    expect(await screen.findByText('O checklist deste plano não está publicado.')).toBeInTheDocument();
  });

  it('a última passada com erro mostra o que o servidor registrou', () => {
    abrir(<Preventiva dados={prev({ rotina: { a_cada_min: 5, parada: false, ultima: '02/11/2026 às 09:35',
      origem: 'pelo servidor do sistema', ok: false, erro: 'preventivas: RuntimeError: plano sem checklist' } })} />);
    expect(screen.getByTestId('rotina-ultima')).toHaveTextContent(
      'Última passada da rotina: 02/11/2026 às 09:35, pelo servidor do sistema.');
    const erro = screen.getByTestId('rotina-erro');
    expect(erro).toHaveTextContent('A última passada da rotina teve erro em uma etapa');
    expect(erro).toHaveTextContent('preventivas: RuntimeError: plano sem checklist');
  });

  it('"Rodar a rotina agora" envia com a tela de volta; quem não pode, não vê o botão', async () => {
    const { unmount } = abrir(<Preventiva dados={prev()} />, '/preventiva/locais/3');
    expect(screen.queryByRole('button', { name: /Rodar a rotina agora/ })).toBeNull();
    unmount();
    abrir(<Preventiva dados={prev({ rotina: { a_cada_min: 5, parada: true, ultima: null, pode_rodar: true,
      so_os_seus: true, rodar: '/api/v1/rotina/rodar' } })} />, '/preventiva/locais/3');
    expect(screen.getByRole('alert')).toHaveTextContent('use o botão "Rodar a rotina agora"');
    expect(screen.getByText(/nos locais que você cuida/)).toBeInTheDocument();
    await userEvent.click(screen.getByRole('button', { name: /Rodar a rotina agora/ }));
    await waitFor(() => expect(chamadas.map((c) => c.url)).toEqual(['/api/v1/rotina/rodar']));
    expect(String(chamadas[0].init?.body)).toContain('volta');
  });

  it('quem só consulta não vê o "Abrir agora"', () => {
    const base = prev();
    abrir(<Preventiva dados={prev({ pode_montar: false, pode_abrir: false,
      planos: [{ ...base.planos[0], pode_abrir_agora: false }] })} />);
    expect(screen.queryByRole('button', { name: /Abrir agora/ })).toBeNull();
  });

  it('mostra o plano como a antiga e os campos de editar já preenchidos', () => {
    abrir(<Preventiva dados={prev()} />);
    expect(screen.getByText('Copa · Pia · a cada 30 dias')).toBeInTheDocument();
    expect(screen.getByText('10/11/2026').tagName).toBe('STRONG');
    expect(screen.getByText('Checklist: Limpeza · Alta · Caio')).toBeInTheDocument();
    expect(screen.getByRole('link', { name: 'OS-00007' })).toHaveAttribute('href', '/chamados/7');
    expect(screen.getByText(/sem ordem/)).toBeInTheDocument();
    expect(document.getElementById('ponto5')).toHaveValue('2');
    expect(document.getElementById('prox5')).toHaveValue('2026-11-10');
    expect(document.getElementById('pri5')).toHaveValue('alta');
    expect(document.getElementById('proxnovo')).toHaveValue('2026-11-02');
    expect(document.getElementById('prinovo')).toHaveValue('media');
    expect(document.getElementById('intnovo')).toHaveValue(30);
  });

  it('o responsável do plano inativo: a tela diz, e mostra quem recebe a próxima ordem pela regra', async () => {
    const base = prev();
    abrir(<Preventiva dados={prev({
      local: { id: 3, nome: 'CD 1', rotulo: 'Grupo GL · CD 1', de_teste: 'Teste — fora dos indicadores' },
      tecnicos: [{ id: 12, nome: 'Bia', perfil: 'Encarregado' }],
      planos: [
        { ...base.planos[0], responsavel_inativo: true, proxima_vencida: true,
          quem_recebe: { id: 12, nome: 'Bia', papel: 'encarregado', regra: 'encarregado da operação',
            rotulo: 'Bia (encarregado da operação)', atribuido: true, motivo: null, acao: null },
          ciclos: [{ vencimento: '10/10/2026', quando: 'Venceu em 10/10/2026', vencido: true, chamado: null }] },
        { ...base.planos[0], id: 6, nome: 'Extintor', responsavel_id: null, responsavel: null, responsavel_inativo: false,
          quem_recebe: { id: null, nome: null, papel: null, regra: null, rotulo: 'Não atribuído', atribuido: false,
            motivo: 'não há ninguém escalado na rota desta operação hoje nem encarregado ativo ligado a ela',
            acao: 'Escale alguém na rota (Rotina das operações) ou ligue um encarregado à operação (Pessoas e acessos).' } }] })} />);
    // A operação com o cliente na frente, e o selo da operação de teste.
    expect(screen.getByRole('heading', { level: 1 })).toHaveTextContent('Preventivas · Grupo GL · CD 1');
    expect(screen.getByTestId('de-teste')).toHaveTextContent('Teste — fora dos indicadores');
    const [filtro, extintor] = screen.getAllByTestId('quem-recebe');
    expect(filtro).toHaveTextContent('O responsável do plano, Caio, está inativo ou não cuida mais desta operação: troque em “Editar”.');
    expect(filtro).toHaveTextContent('Quem recebe a próxima ordem: Bia (encarregado da operação)');
    expect(screen.getByText('Checklist: Limpeza · Alta · Caio (inativo)')).toBeInTheDocument();
    expect(screen.getByTestId('vencimento-passado')).toHaveTextContent('vencimento 10/11/2026 (já passou)');
    expect(screen.getByText(/Venceu em 10\/10\/2026/)).toBeInTheDocument();
    // Sem responsável no plano e sem ninguém pela regra: o alerta, com o motivo e o que fazer.
    expect(within(extintor).getByTestId('responsavel-nao-atribuido')).toHaveTextContent('Não atribuído');
    expect(within(extintor).getByTestId('responsavel-nao-atribuido')).toHaveTextContent('Escale alguém na rota');
    expect(screen.getByText('Checklist: Limpeza · Alta · sem responsável no plano')).toBeInTheDocument();
    // O "Abrir agora" diz para quem o aviso sai de verdade.
    await userEvent.click(screen.getByRole('button', { name: 'Abrir agora a ordem de Filtro' }));
    expect(screen.getByRole('alertdialog', { name: 'Confirmação' })).toHaveTextContent('O aviso sai na hora para Bia.');
    await userEvent.click(within(screen.getByRole('alertdialog')).getByRole('button', { name: 'Cancelar' }));
    await userEvent.click(screen.getByRole('button', { name: 'Abrir agora a ordem de Extintor' }));
    expect(screen.getByRole('alertdialog', { name: 'Confirmação' })).toHaveTextContent(
      'O aviso sai na hora para a gestão e a supervisão da operação (a ordem fica sem responsável, na fila).');
  });

  it('sem ninguém disponível para ser o responsável, o campo vira o aviso com o motivo e o que fazer', () => {
    const frase = 'Não há ninguém disponível para ser o responsável do plano: nenhuma pessoa ativa está ligada a esta operação.';
    abrir(<Preventiva dados={prev({ planos: [], tecnicos: [], sem_tecnicos: frase })} />);
    const aviso = screen.getByTestId('sem-quem-escolher');
    expect(aviso).toHaveAttribute('role', 'alert');
    expect(aviso).toHaveTextContent(frase);
    // Nada de seletor vazio: o plano é salvo sem responsável.
    expect(document.querySelector('select[name="responsavel_id"]')).toBeNull();
    expect(document.querySelector('input[name="responsavel_id"]')).toHaveValue('');
    expect(screen.getByTestId('sem-planos')).toHaveTextContent('Nenhum plano preventivo ainda. Cadastre o primeiro em “Novo plano”, logo abaixo.');
  });

  it('desativar manda o mesmo campo "ativo" da antiga', async () => {
    abrir(<Preventiva dados={prev()} />, '/preventiva/locais/3');
    fireEvent.submit(screen.getByRole('button', { name: 'Desativar plano' }).closest('form')!);
    await waitFor(() => expect(chamadas).toHaveLength(1));
    expect(chamadas[0].url).toBe('/api/v1/preventiva/5');
    expect((chamadas[0].init!.body as FormData).get('ativo')).toBe('0');
  });

  it('o "Editar" mantém o ponto, o checklist e o equipamento desativados do plano; o "Novo plano" não os mostra', () => {
    const base = prev();
    abrir(<Preventiva dados={prev({
      planos: [{ ...base.planos[0], equipamento_id: 4, equipamento: 'Ar' }],
      pontos: [{ id: 1, rotulo: 'Hall · Porta', ativo: true }, { id: 2, rotulo: 'Copa · Pia', ativo: false }],
      modelos: [{ id: 8, nome: 'Geral', ativo: true }, { id: 9, nome: 'Limpeza', ativo: false }],
      equipamentos: [{ id: 3, nome: 'Ar novo', ativo: true }, { id: 4, nome: 'Ar', ativo: false }],
    })} />);
    for (const [campo, valor, rotulo] of [['ponto', '2', 'Copa · Pia (desativado)'], ['modelo', '9', 'Limpeza (desativado)'],
      ['eq', '4', 'Ar (desativado)']]) {
      const editar = document.getElementById(`${campo}5`) as HTMLSelectElement;
      expect(editar).toHaveValue(valor);
      expect(editar.selectedOptions[0].textContent).toBe(rotulo);
      const novo = document.getElementById(`${campo}novo`) as HTMLSelectElement;
      expect([...novo.options].map((o) => o.value)).not.toContain(valor);
    }
  });

  it('só com ponto ou checklist desativados, o aviso no lugar do "Novo plano"', () => {
    abrir(<Preventiva dados={prev({ modelos: [{ id: 9, nome: 'Limpeza', ativo: false }] })} />);
    expect(screen.getByText(/precisa de pelo menos um ponto com QR/)).toBeInTheDocument();
    expect(screen.queryByText('Novo plano')).toBeNull();
  });

  it('sem ponto ou sem checklist publicado, o aviso no lugar do "Novo plano"', () => {
    abrir(<Preventiva dados={prev({ modelos: [], planos: [] })} />);
    expect(screen.getByText(/precisa de pelo menos um ponto com QR/)).toBeInTheDocument();
    expect(screen.queryByText('Novo plano')).toBeNull();
    expect(screen.getByText('Nenhum plano preventivo ainda.')).toBeInTheDocument();
  });
});

describe('as telas abrem pelo seu pedaço do build', () => {
  it('"/chamados/novo" é a tela de abrir (e não um chamado de id "novo")', async () => {
    respostas['/api/v1/eu'] = { status: 200, corpo: {
      id: 1, nome: 'Admin', primeiro_nome: 'Admin', perfil: 'Administrador', papel: 'master', cliente: false,
      avisos_nao_lidos: 0, menu: [], csrf: 'x', versao: '1',
      links: { inicio: '/', avisos: '/avisos', trocar_senha: '/t', seguranca: '/s', sair: '/sair' } } };
    respostas['/api/v1/chamados/novo?client_id=3'] = { status: 200, corpo: { contratos: [{ id: 3, nome: 'CD 1' }], areas: {},
      client_id: 3, prioridades: PRI, categorias: CAT } };
    render(
      <QueryClientProvider client={new QueryClient()}>
        <MemoryRouter initialEntries={['/chamados/novo?client_id=3']}><App /></MemoryRouter>
      </QueryClientProvider>);
    expect(await screen.findByRole('heading', { name: 'Abrir chamado' })).toBeInTheDocument();
    expect(chamadas.map((c) => c.url)).toContain('/api/v1/chamados/novo?client_id=3');
  });
});

// ── Teste de estresse 2 ───────────────────────────────────────────────────

describe('o cartão dos avisos do QR em Chamados (teste de estresse 2)', () => {
  const numeros = { em_aberto: 1, atrasados: 0, aguardando_confirmacao: 0, dias: 30, pct_no_prazo: '—', tempo_medio: '—' };
  const aviso = { id: 31, titulo: 'Local sujo', onde: 'CD 1 · Banheiro · Porta', situacao: 'Recebida', quando: '27/12 08:00',
    prazo: '27/12 08:30', atrasada: true, responsavel: 'Sueli', url: '/novo/rotas/locais/3/dia' };

  it('"em aberto" conta chamados; os avisos do QR têm o cartão deles, que desce à lista', () => {
    abrir(<Lista dados={lista({ numeros: { ...numeros, avisos_qr: 2, avisos_qr_atrasados: 1 }, avisos_do_qr: [aviso] })} />, '/chamados/');
    expect(screen.getByText('chamado em aberto')).toBeInTheDocument();          // 1 chamado: singular
    const cartao = screen.getByTestId('cartao-avisos-qr');
    expect(cartao).toHaveTextContent('2 avisos pelo QR em aberto (1 deles fora do prazo)');
    expect(cartao).toHaveClass('ch-num', 'alerta');
    expect(cartao).toHaveAttribute('href', '#tit-avisos-qr');
    expect(document.getElementById('tit-avisos-qr')).not.toBeNull();
  });

  it('com a lista escondida pela visão, o cartão leva à visão que a mostra; sem aviso, é só o número', () => {
    const { unmount } = abrir(<Lista dados={lista({ numeros: { ...numeros, avisos_qr: 1, avisos_qr_atrasados: 0 }, avisos_do_qr: [] })} />, '/chamados/');
    const cartao = screen.getByTestId('cartao-avisos-qr');
    expect(cartao).toHaveTextContent('1 aviso pelo QR em aberto');
    expect(cartao).not.toHaveClass('alerta');
    expect(cartao).toHaveAttribute('href', '/chamados/?client_id=3&visao=abertos');
    unmount();
    abrir(<Lista dados={lista({ numeros: { ...numeros, avisos_qr: 0, avisos_qr_atrasados: 0 }, avisos_do_qr: [] })} />, '/chamados/');
    expect(screen.getByTestId('cartao-avisos-qr').tagName).toBe('DIV');
    expect(screen.getByTestId('cartao-avisos-qr')).toHaveTextContent('0 avisos pelo QR em aberto');
  });

  it('resposta antiga, sem a conta dos avisos: o cartão não aparece', () => {
    abrir(<Lista dados={lista({ numeros })} />, '/chamados/');
    expect(screen.queryByTestId('cartao-avisos-qr')).toBeNull();
  });
});

describe('o saneamento dos avisos antigos do QR nas Demandas (teste de estresse 2)', () => {
  const base: DadosDasDemandas = {
    itens: [], locais: [{ id: 3, nome: 'CD 1' }], local: 3, tipo: 'publico', situacao: '',
    tipos: [['publico', 'Aviso do público']], situacoes: [['sem_prazo', 'Sem prazo']], contagem: { sem_prazo: 4 },
    links: { cobrancas: '/cobrancas/' } };
  const saneamento = { total: 4, antigos: 3, legados: 0, mais_antigo: '10/11/2026', dias_para_legado: 7,
    prazo_padrao_dias: 3, prazo_maximo_dias: 30 };
  const SANEAR = '/api/v1/demandas/avisos-antigos';
  const enviado = () => JSON.parse(String(chamadas.find((c) => c.url === SANEAR)!.init!.body));

  it('conta os avisos sem prazo e sem responsável e dá prazo e dono a todos de uma vez', async () => {
    respostas[SANEAR] = { status: 200, corpo: { recados: [{ tipo: 'success', texto: '4 aviso(s) do QR agora têm responsável.' }],
      destino: '/novo/demandas/?tipo=publico&local=3' } };
    abrir(<Demandas dados={{ ...base, saneamento }} />, '/demandas/?tipo=publico&local=3');
    const bloco = screen.getByTestId('saneamento');
    expect(screen.getByTestId('saneamento-resumo')).toHaveTextContent(
      '4 avisos do público em CD 1 estão em aberto sem prazo e sem ninguém responsável — o mais antigo espera desde 10/11/2026.');
    expect(bloco).toHaveTextContent('nada é apagado');
    expect(screen.getByLabelText('Prazo para tratar (dias)')).toHaveValue(3);
    await userEvent.clear(screen.getByLabelText('Prazo para tratar (dias)'));
    await userEvent.type(screen.getByLabelText('Prazo para tratar (dias)'), '5');
    await userEvent.click(screen.getByRole('button', { name: 'Dar responsável e prazo aos 4' }));
    await waitFor(() => expect(screen.getByTestId('onde')).toHaveTextContent('/demandas/?tipo=publico&local=3'));
    expect(enviado()).toEqual({ acao: 'prazo', local: '3', dias: '5' });
  });

  it('marcar como legado pergunta antes, na própria tela, e só então envia', async () => {
    respostas[SANEAR] = { status: 200, corpo: { recados: [], destino: '/novo/demandas/?tipo=publico' } };
    abrir(<Demandas dados={{ ...base, local: null, saneamento }} />, '/demandas/?tipo=publico');
    expect(screen.getByTestId('saneamento-resumo')).toHaveTextContent('em todas as suas operações');
    await userEvent.click(screen.getByRole('button', { name: 'Marcar como legado os 3 com mais de 7 dias' }));
    const pergunta = screen.getByTestId('confirmacao');
    expect(pergunta).toHaveTextContent('Eles saem da fila, continuam gravados e podem ser reabertos aqui.');
    expect(chamadas.filter((c) => c.url === SANEAR)).toHaveLength(0);
    // Cancelar não envia nada.
    await userEvent.click(within(pergunta).getByRole('button', { name: 'Cancelar' }));
    expect(screen.queryByTestId('confirmacao')).toBeNull();
    expect(chamadas.filter((c) => c.url === SANEAR)).toHaveLength(0);
    await userEvent.click(screen.getByRole('button', { name: 'Marcar como legado os 3 com mais de 7 dias' }));
    await userEvent.click(screen.getByRole('button', { name: 'Marcar 3 como legado' }));
    await waitFor(() => expect(chamadas.filter((c) => c.url === SANEAR)).toHaveLength(1));
    expect(enviado()).toEqual({ acao: 'legado' });               // sem filtro de local: toda a carteira
  });

  it('aviso recente não vira legado; os legados podem ser reabertos', async () => {
    respostas[SANEAR] = { status: 200, corpo: { recados: [], destino: '/novo/demandas/?tipo=publico&local=3' } };
    abrir(<Demandas dados={{ ...base, saneamento: { ...saneamento, total: 1, antigos: 0, legados: 2 } }} />, '/demandas/');
    expect(screen.queryByRole('button', { name: /Marcar como legado/ })).toBeNull();
    // Um aviso só: a frase vai no singular.
    expect(screen.getByTestId('saneamento-resumo')).toHaveTextContent('1 aviso do público em CD 1 está em aberto');
    expect(screen.getByText('Ele não tem mais de 7 dias: é recente demais para virar legado.')).toBeInTheDocument();
    expect(screen.getByTestId('saneamento-legados')).toHaveTextContent('2 avisos marcados como legado em CD 1.');
    await userEvent.click(screen.getByRole('button', { name: 'Reabrir (voltam à fila)' }));
    await userEvent.click(screen.getByRole('button', { name: 'Reabrir 2' }));
    await waitFor(() => expect(chamadas.filter((c) => c.url === SANEAR)).toHaveLength(1));
    expect(enviado()).toEqual({ acao: 'reabrir', local: '3' });
  });

  it('a recusa do servidor aparece no bloco', async () => {
    respostas[SANEAR] = { status: 400, corpo: { error: 'O prazo do saneamento vai de 1 a 30 dias.' } };
    abrir(<Demandas dados={{ ...base, saneamento }} />, '/demandas/');
    await userEvent.click(screen.getByRole('button', { name: 'Dar responsável e prazo aos 4' }));
    expect(await screen.findByRole('alert')).toHaveTextContent('O prazo do saneamento vai de 1 a 30 dias.');
  });

  it('sem nada para sanear, ou para quem não faz o saneamento, o bloco não aparece', () => {
    const { unmount } = abrir(<Demandas dados={{ ...base, saneamento: { ...saneamento, total: 0, antigos: 0, legados: 0 } }} />);
    expect(screen.queryByTestId('saneamento')).toBeNull();
    unmount();
    abrir(<Demandas dados={{ ...base, saneamento: null }} />);
    expect(screen.queryByTestId('saneamento')).toBeNull();
  });
});
