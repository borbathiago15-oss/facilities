import { render, screen, waitFor, within } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { MemoryRouter, Route, Routes, useLocation } from 'react-router';
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import { Equipe, fraseDosAvisos, tituloDaEquipe } from './Equipe';
import { Materiais } from './Materiais';
import type { DadosDaEquipe, DadosDaVisita, DadosDasVisitas, DadosDosMateriais, ItemDaVisita } from './tipos';
import { ListaDeVisitas, Visita, aceitavel, ateQuando } from './Visitas';

let chamadas: { url: string; init?: RequestInit }[] = [];
let respostas: Record<string, { status: number; corpo: unknown }> = {};
const PADRAO = { status: 200, corpo: { recados: [{ tipo: 'success', texto: 'Feito.' }], destino: '/novo/app/materiais' } };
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
afterEach(() => { vi.restoreAllMocks(); vi.useRealTimers(); });

/** O relógio de quem lê (só o relógio: os temporizadores seguem de verdade). */
function hojeE(instante: string) {
  vi.useFakeTimers({ toFake: ['Date'] });
  vi.setSystemTime(new Date(instante));
}

function Onde() {
  const l = useLocation();
  return <span data-testid="onde">{l.pathname + l.search + l.hash}</span>;
}

function abrir(no: React.ReactNode, url = '/app') {
  return render(
    <MemoryRouter initialEntries={[url]}>
      <Routes><Route path="*" element={<>{no}<Onde /></>} /></Routes>
    </MemoryRouter>);
}

const LINKS = { ler_qr: '/novo/app/ler-qr', site: '/', instalar: '/app/instalar', passagem: null, chamados: null };

function corpo(url: string) {
  return chamadas.find((c) => c.url === url)!.init!.body as FormData;
}

// ── Equipe ────────────────────────────────────────────────────────────────

function equipe(extra: Partial<DadosDaEquipe> = {}): DadosDaEquipe {
  return {
    dia: '04/11/2026', data: '2026-11-04', ontem: '/novo/app/equipe?data=2026-11-03',
    amanha: '/novo/app/equipe?data=2026-11-05',
    situacoes: [['veio', 'Veio'], ['faltou', 'Faltou'], ['atrasou', 'Atrasou']],
    locais: [{ id: 1, nome: 'GL Armazém 1', cobridores: [{ id: 10, nome: 'Ana Souza' }, { id: 11, nome: 'Mariana Lima' }],
      linhas: [
        { escala_id: 5, funcionario_id: 10, funcionario: 'Ana Souza', detalhe: 'Limpeza · 07:00 às 15:00 · ASG',
          presenca: { id: 7, situacao: 'faltou', rotulo: 'Faltou', cobertura: null } },
        { escala_id: 6, funcionario_id: 11, funcionario: 'Mariana Lima', detalhe: 'Portaria · 06:00 às 18:00',
          presenca: { id: 8, situacao: 'faltou', rotulo: 'Faltou', cobertura: { funcionario: 'Ana Souza', motivo: 'folga trocada' } } },
      ] }],
    links: LINKS, ...extra };
}

describe('a equipe do dia', () => {
  it('o título só diz "hoje" quando o dia aberto é hoje, em Brasília', () => {
    const d = { data: '2026-11-04', dia: '04/11/2026' };
    expect(tituloDaEquipe(d, new Date('2026-11-04T15:00:00Z'))).toBe('Equipe de hoje (04/11/2026)');
    expect(tituloDaEquipe(d, new Date('2026-11-05T15:00:00Z'))).toBe('Equipe de ontem (04/11/2026)');
    expect(tituloDaEquipe(d, new Date('2026-11-09T15:00:00Z'))).toBe('Equipe de 04/11/2026');
    // 01:30 UTC do dia 5 ainda é dia 4 em Brasília.
    expect(tituloDaEquipe(d, new Date('2026-11-05T01:30:00Z'))).toBe('Equipe de hoje (04/11/2026)');
  });

  it('mostra o dia, a situação marcada e a cobertura como a antiga', () => {
    hojeE('2026-11-04T15:00:00Z');
    abrir(<Equipe dados={equipe()} />);
    expect(screen.getByRole('heading', { name: 'Equipe de hoje (04/11/2026)' })).toBeInTheDocument();
    // A falta sem cobertura é dita com todas as letras; a coberta diz por quem.
    expect(screen.getAllByTestId('falta-sem-cobertura')).toHaveLength(1);
    expect(screen.getByTestId('falta-sem-cobertura')).toHaveTextContent('Falta SEM cobertura: ninguém está cobrindo este turno.');
    expect(screen.getByText('Limpeza · 07:00 às 15:00 · ASG')).toBeInTheDocument();
    expect(screen.getAllByRole('button', { name: 'Faltou' })[0]).toHaveAttribute('aria-pressed', 'true');
    expect(screen.getAllByRole('button', { name: 'Veio' })[0]).not.toHaveAttribute('aria-pressed');
    expect(screen.getByText('Ana Souza', { selector: 'b' })).toBeInTheDocument();
    expect(screen.getByText(/folga trocada/)).toBeInTheDocument();
    expect(screen.getByRole('link', { name: /Dia anterior/ })).toHaveAttribute('href', '/app/equipe?data=2026-11-03');
    // Quem faltou não aparece entre quem pode cobrir.
    const opcoes = [...document.getElementById('cq7')!.querySelectorAll('option')].map((o) => o.textContent);
    expect(opcoes).toEqual(['Mariana Lima']);
  });

  it('falta sem ninguém para cobrir: a ação fica bloqueada, com o motivo e o que fazer', () => {
    const base = equipe();
    // Só a própria pessoa que faltou está na operação: não há quem escolher.
    abrir(<Equipe dados={equipe({ locais: [{ ...base.locais[0], cobridores: [{ id: 10, nome: 'Ana Souza' }],
      linhas: [base.locais[0].linhas[0]] }] })} />);
    expect(screen.getByTestId('falta-sem-cobertura')).toBeInTheDocument();
    expect(screen.getByTestId('sem-quem-cubra')).toHaveTextContent(
      'Não dá para registrar a cobertura agora: não há outra pessoa ativa nesta operação para escolher. ' +
      'Cadastre quem vai cobrir (no site, em Pessoas e acessos, com esta operação liberada) e volte aqui.');
    expect(screen.queryByText('Registrar quem cobriu esta falta')).toBeNull();
    expect(screen.queryByRole('button', { name: 'Registrar cobertura' })).toBeNull();
  });

  it('hoje não tem "Dia seguinte"; sem escala, diz onde se lança', () => {
    abrir(<Equipe dados={equipe({ amanha: null, locais: [] })} />);
    expect(screen.queryByText(/Dia seguinte/)).toBeNull();
    expect(screen.getByText(/A escala é lançada no site/)).toBeInTheDocument();
  });

  it('marcar envia a escala, o dia e a situação e volta à pessoa', async () => {
    respostas['/api/v1/campo/equipe/presenca'] = { status: 200, corpo: {
      recados: [{ tipo: 'success', texto: 'Ana Souza: veio.' }], destino: '/novo/app/equipe?data=2026-11-04#escala-5' } };
    abrir(<Equipe dados={equipe()} />);
    await userEvent.click(screen.getAllByRole('button', { name: 'Veio' })[0]);
    await waitFor(() => expect(screen.getByTestId('onde')).toHaveTextContent('/app/equipe?data=2026-11-04#escala-5'));
    const fd = corpo('/api/v1/campo/equipe/presenca');
    expect([fd.get('escala_id'), fd.get('data'), fd.get('situacao')]).toEqual(['5', '2026-11-04', 'veio']);
  });

  it('causa e valor da cobertura são opcionais e vão no envio', async () => {
    respostas['/api/v1/campo/equipe/presencas/7/cobertura'] = { status: 200, corpo: {
      recados: [], destino: '/novo/app/equipe?data=2026-11-04' } };
    abrir(<Equipe dados={equipe({ causas: [['atestado', 'Atestado'], ['outro', 'Outro']] })} />);
    await userEvent.click(screen.getByText('Registrar quem cobriu esta falta'));
    expect(screen.getByLabelText('Causa (opcional)')).not.toBeRequired();
    expect(screen.getByLabelText('Valor em R$ (opcional)')).not.toBeRequired();
    await userEvent.type(screen.getByLabelText('Motivo'), 'atestado');
    await userEvent.selectOptions(screen.getByLabelText('Causa (opcional)'), 'atestado');
    await userEvent.type(screen.getByLabelText('Valor em R$ (opcional)'), '150,00');
    await userEvent.click(screen.getByRole('button', { name: 'Registrar cobertura' }));
    await waitFor(() => expect(chamadas.length).toBe(1));
    const fd = corpo('/api/v1/campo/equipe/presencas/7/cobertura');
    expect([fd.get('causa'), fd.get('custo')]).toEqual(['atestado', '150,00']);
  });

  it('a cobertura vai ao caminho da presença; a recusa aparece na tela', async () => {
    respostas['/api/v1/campo/equipe/presencas/7/cobertura'] = { status: 400, corpo: {
      error: 'Diga o motivo da cobertura (ex.: atestado, folga trocada).' } };
    abrir(<Equipe dados={equipe()} />);
    await userEvent.click(screen.getByText('Registrar quem cobriu esta falta'));
    await userEvent.type(screen.getByLabelText('Motivo'), 'atestado');
    await userEvent.click(screen.getByRole('button', { name: 'Registrar cobertura' }));
    expect(await screen.findByText('Diga o motivo da cobertura (ex.: atestado, folga trocada).')).toBeInTheDocument();
    const fd = corpo('/api/v1/campo/equipe/presencas/7/cobertura');
    expect([fd.get('funcionario_id'), fd.get('motivo')]).toEqual(['11', 'atestado']);
  });
});

describe('a tela única do supervisor, por cliente (teste de estresse)', () => {
  function porCliente(): DadosDaEquipe {
    const base = equipe();
    const a1 = { id: 1, nome: 'Alfa Armazém 1', cobridores: [{ id: 10, nome: 'Ana da Rota' }, { id: 'u44', nome: 'Carla Reserva' }],
      url_rotas: '/novo/rotas/locais/1/dia?data=2026-11-04', avisos: { abertos: 2, atrasados: 1 },
      rotas: [{ id: 3, nome: 'Manhã', horario: '06:00 às 14:00', quem: 'Ana da Rota', total: 8, feitas: 5, atrasadas: 1, nao_feitas: 0 }],
      linhas: [{ escala_id: null, funcionario_id: 10, funcionario: 'Ana da Rota', detalhe: 'Rota Manhã · 06:00 às 14:00 · Encarregado',
        presenca: { id: 9, situacao: 'faltou', rotulo: 'Faltou', cobertura: null }, da_rota: { rota_id: 3, user_id: 40 } }] };
    const b1 = { id: 2, nome: 'Beta Loja 1', cobridores: [], rotas: [], avisos: null, url_rotas: null,
      linhas: [{ escala_id: null, funcionario_id: null, funcionario: 'Bruno da Rota', detalhe: 'Rota Tarde · 14:00 às 22:00 · Encarregado',
        presenca: null, da_rota: { rota_id: 4, user_id: 41 } }] };
    return { ...base, e_hoje: true, cliente: null, url_avisos: '/novo/app/',
      filtro: [{ id: null, nome: 'Todos os clientes', url: '/novo/app/equipe?data=2026-11-04' },
        { id: 7, nome: 'Alfa', url: '/novo/app/equipe?data=2026-11-04&cliente=7' },
        { id: 8, nome: 'Beta', url: '/novo/app/equipe?data=2026-11-04&cliente=8' }],
      clientes: [{ id: 7, nome: 'Alfa', locais: [a1], sem_nada: ['Alfa Armazém 2'] }, { id: 8, nome: 'Beta', locais: [b1], sem_nada: [] }],
      locais: [a1, b1] };
  }

  it('agrupa por cliente, com o filtro, as rotas do dia e os avisos em aberto de cada local', () => {
    abrir(<Equipe dados={porCliente()} />);
    expect(screen.getByRole('heading', { name: 'Alfa' })).toBeInTheDocument();
    expect(screen.getByRole('heading', { name: 'Beta' })).toBeInTheDocument();
    expect(screen.getByText('Sem escala nem rota neste dia: Alfa Armazém 2.')).toBeInTheDocument();
    const filtro = screen.getByRole('navigation', { name: 'Escolher o cliente' });
    expect(filtro.querySelector('[aria-current="page"]')).toHaveTextContent('Todos os clientes');
    expect(screen.getByRole('link', { name: 'Beta' })).toHaveAttribute('href', '/app/equipe?data=2026-11-04&cliente=8');
    // Quem saiu da rota vem marcado; o resumo da rota e os avisos, no cartão do local.
    expect(screen.getAllByText('Pela rota')).toHaveLength(2);
    const rotas = screen.getByTestId('rotas-1');
    // Teste de estresse 2: o horário e o nome vêm com rótulo.
    expect(rotas).toHaveTextContent('Manhã · das 06:00 às 14:00 · quem faz: Ana da Rota');
    expect(rotas).toHaveTextContent('5 de 8 tarefas feitas');
    expect(rotas).toHaveTextContent('1 atrasada');
    expect(screen.getByRole('link', { name: 'Ver as tarefas do dia no site' })).toHaveAttribute('href', '/novo/rotas/locais/1/dia?data=2026-11-04');
    // Teste de estresse 4: uma frase só, com o nome da conta única — os fora
    // do prazo ficam DENTRO dos em aberto (resposta antiga, sem a frase pronta).
    const avisos = screen.getByTestId('avisos-1');
    expect(avisos).toHaveTextContent('Avisos pelo QR 2 avisos pelo QR em aberto: 1 fora do prazo e 1 no prazo ou sem prazo.');
    expect(avisos).not.toHaveTextContent('aviso do público');
    expect(avisos.querySelectorAll('.badge')).toHaveLength(1);
    expect(screen.queryByTestId('rotas-2')).toBeNull();
    expect(screen.queryByTestId('avisos-2')).toBeNull();
  });

  it('o atrasado agora do local e o turno que começou ontem (teste de estresse 3)', () => {
    const d = porCliente();
    const a1 = d.clientes![0].locais[0];
    a1.atraso = { paradas: 2, demandas: 1, total: 3, texto: '2 paradas da rota e 1 aviso pelo QR' };
    a1.rotas = [
      { id: 9, nome: 'Vigília', horario: '22:00 às 06:00', quem: 'Bia da Noite', total: 2, feitas: 0, atrasadas: 2, nao_feitas: 0, de_ontem: true },
      { id: 9, nome: 'Vigília', horario: '22:00 às 06:00', quem: 'Bia da Noite', total: 2, feitas: 0, atrasadas: 0, nao_feitas: 0, de_ontem: false }];
    // O dia aberto (04/11) é hoje: o turno que vem da véspera "começou ontem".
    hojeE('2026-11-04T15:00:00Z');
    const { unmount } = abrir(<Equipe dados={d} />);
    expect(screen.getByTestId('atrasado-agora-1')).toHaveTextContent('Atrasado agora 2 paradas da rota e 1 aviso pelo QR');
    expect(screen.queryByTestId('atrasado-agora-2')).toBeNull();
    // A mesma rota duas vezes: o turno em curso (de ontem) e o de hoje à noite.
    expect(screen.getByTestId('rota-do-dia-9-ontem')).toHaveTextContent('Vigília · das 22:00 às 06:00 (começou ontem) · quem faz: Bia da Noite');
    expect(screen.getByTestId('rota-do-dia-9-ontem')).toHaveTextContent('2 atrasadas');
    expect(screen.getByTestId('rota-do-dia-9')).not.toHaveTextContent('começou');
    unmount();
    // O mesmo dia aberto dias depois: "ontem" seria mentira — "no dia anterior".
    hojeE('2026-11-09T15:00:00Z');
    abrir(<Equipe dados={d} />);
    expect(screen.getByTestId('rota-do-dia-9-ontem')).toHaveTextContent('Vigília · das 22:00 às 06:00 (começou no dia anterior) · quem faz: Bia da Noite');
    expect(screen.getByTestId('rota-do-dia-9-ontem')).not.toHaveTextContent('ontem');
  });

  it('teste de estresse 4: a mesma pessoa em dois turnos do dia aparece uma vez, com a presença de cada turno', () => {
    const d = porCliente();
    const a1 = d.clientes![0].locais[0];
    a1.pessoas = 2;
    a1.linhas = [
      { escala_id: null, funcionario_id: null, funcionario: 'Ana da Rota', detalhe: 'Rota Manhã · das 06:00 às 14:00 · ASG', presenca: null,
        da_rota: { rota_id: 4, user_id: 41 }, pessoa: 'u41', continua: false },
      { escala_id: null, funcionario_id: null, funcionario: 'Ana da Rota', detalhe: 'Rota Tarde · das 14:00 às 18:00 · ASG', presenca: null,
        da_rota: { rota_id: 5, user_id: 41 }, pessoa: 'u41', continua: true },
      { escala_id: 30, funcionario_id: 7, funcionario: 'Bia do Posto', detalhe: 'Portaria · das 06:00 às 14:00 · também na rota Manhã', presenca: null,
        pessoa: 'f7', continua: false }];
    abrir(<Equipe dados={d} />);
    expect(screen.getByTestId('pessoas-1')).toHaveTextContent('Equipe do dia: 2 pessoas');
    // O nome em destaque, uma vez; o segundo turno vem marcado como turno, não como outra pessoa.
    const local = document.querySelector('[data-local="1"]')!;
    expect(local.querySelectorAll('.fc-app-item:not(.fc-app-continua)')).toHaveLength(2);
    expect(screen.getAllByTestId('outro-turno')).toHaveLength(1);
    expect(screen.getByTestId('outro-turno')).toHaveTextContent('Ana da Rota: outro turno no mesmo dia');
    expect(document.getElementById('rota-5-41')).toHaveClass('fc-app-continua');
    // Cada turno continua com a presença dele.
    expect(within(document.getElementById('rota-4-41')!).getByRole('button', { name: 'Veio' })).toBeInTheDocument();
    expect(within(document.getElementById('rota-5-41')!).getByRole('button', { name: 'Veio' })).toBeInTheDocument();
    expect(document.getElementById('escala-30')).toHaveTextContent('também na rota Manhã');
  });

  it('teste de estresse 4: o aviso pelo QR atrasado não parece contado duas vezes (a frase vem pronta e diz que é o mesmo)', () => {
    const d = porCliente();
    const a1 = d.clientes![0].locais[0];
    a1.atraso = { paradas: 0, demandas: 1, total: 1, texto: '1 aviso pelo QR' };
    a1.avisos = { abertos: 3, atrasados: 1, no_prazo: 2,
      texto: '3 avisos pelo QR em aberto: 1 fora do prazo e 2 no prazo ou sem prazo. O que está fora do prazo é o mesmo aviso de "Atrasado agora", acima: não é outro.' };
    abrir(<Equipe dados={d} />);
    expect(screen.getByTestId('atrasado-agora-1')).toHaveTextContent('Atrasado agora 1 aviso pelo QR');
    const avisos = screen.getByTestId('avisos-1');
    expect(avisos).toHaveTextContent('Avisos pelo QR 3 avisos pelo QR em aberto: 1 fora do prazo e 2 no prazo ou sem prazo. O que está fora do prazo é o mesmo aviso de "Atrasado agora", acima: não é outro.');
    // Um selo só (o que leva aos avisos), nenhum selo vermelho repetindo o atraso.
    expect(avisos.querySelectorAll('.badge')).toHaveLength(1);
    expect(avisos.querySelector('.text-bg-danger')).toBeNull();
    expect(within(avisos).getByRole('link', { name: /Avisos pelo QR/ })).toHaveAttribute('href', '/app/');
    // A frase de reserva (API de antes): o total e as duas partes que o somam.
    expect(fraseDosAvisos(1, 0)).toBe('1 aviso pelo QR em aberto, que não está fora do prazo.');
    expect(fraseDosAvisos(2, 0)).toBe('2 avisos pelo QR em aberto, nenhum fora do prazo.');
    expect(fraseDosAvisos(1, 1)).toBe('1 aviso pelo QR em aberto, fora do prazo.');
    expect(fraseDosAvisos(3, 3)).toBe('3 avisos pelo QR em aberto, todos fora do prazo.');
    expect(fraseDosAvisos(5, 2)).toBe('5 avisos pelo QR em aberto: 2 fora do prazo e 3 no prazo ou sem prazo.');
  });

  it('a presença de quem saiu da rota vai pela rota e pelo login; a cobertura aceita quem ainda não tem cadastro', async () => {
    respostas['/api/v1/campo/equipe/presenca'] = { status: 200, corpo: {
      recados: [{ tipo: 'success', texto: 'Bruno da Rota: veio.' }], destino: '/novo/app/equipe?data=2026-11-04&cliente=8#rota-4-41' } };
    respostas['/api/v1/campo/equipe/presencas/9/cobertura'] = { status: 200, corpo: {
      recados: [{ tipo: 'success', texto: 'Cobertura registrada: Carla Reserva.' }], destino: '/novo/app/equipe?data=2026-11-04&cliente=8' } };
    abrir(<Equipe dados={{ ...porCliente(), cliente: 8 }} />);
    expect(document.getElementById('rota-4-41')).not.toBeNull();
    await userEvent.click(screen.getAllByRole('button', { name: 'Veio' })[1]);
    await waitFor(() => expect(screen.getByTestId('onde')).toHaveTextContent('#rota-4-41'));
    const fd = corpo('/api/v1/campo/equipe/presenca');
    expect([fd.get('rota_id'), fd.get('user_id'), fd.get('escala_id'), fd.get('situacao'), fd.get('cliente')])
      .toEqual(['4', '41', null, 'veio', '8']);
    // Quem cobre: a própria pessoa fica de fora; "u44" vira o login no envio.
    const opcoes = [...document.getElementById('cq9')!.querySelectorAll('option')].map((o) => o.textContent);
    expect(opcoes).toEqual(['Carla Reserva']);
    await userEvent.click(screen.getByText('Registrar quem cobriu esta falta'));
    await userEvent.type(screen.getByLabelText('Motivo'), 'atestado');
    await userEvent.click(screen.getByRole('button', { name: 'Registrar cobertura' }));
    await waitFor(() => expect(chamadas.some((c) => c.url === '/api/v1/campo/equipe/presencas/9/cobertura')).toBe(true));
    const cob = corpo('/api/v1/campo/equipe/presencas/9/cobertura');
    expect([cob.get('funcionario_id'), cob.get('user_id'), cob.get('motivo'), cob.get('cliente')])
      .toEqual([null, '44', 'atestado', '8']);
  });

  it('operação com rota mas sem ninguém escalado diz o que fazer', () => {
    const d = porCliente();
    d.clientes![1].locais[0].linhas = [];
    abrir(<Equipe dados={d} />);
    expect(screen.getByText('Ninguém escalado nesta operação neste dia. Escale alguém na rota ("Quem faz") ou lance a escala de posto, no site.')).toBeInTheDocument();
  });
});

// ── Materiais ─────────────────────────────────────────────────────────────

function materiais(extra: Partial<DadosDosMateriais> = {}): DadosDosMateriais {
  return {
    locais: [{ id: 1, nome: 'GL Armazém 1' }], materiais: [{ id: 3, nome: 'Detergente neutro', unidade: 'L' }],
    chamados: [{ id: 9, rotulo: 'OS-0009 · Vazamento' }], rotas: [{ id: 4, rotulo: 'GL Armazém 1 · Rota A' }],
    meus: [{ id: 2, resumo: 'Pano de chão · 5', detalhe: 'GL Armazém 1 · 04/11 10:00 · Aberto' }],
    links: LINKS, ...extra };
}

describe('o material', () => {
  it('os mesmos campos da antiga, sem preço', () => {
    abrir(<Materiais dados={materiais()} />);
    expect(screen.getAllByRole('option', { name: 'Detergente neutro (L)' })).toHaveLength(2);
    expect(screen.getByRole('option', { name: 'OS-0009 · Vazamento' })).toBeInTheDocument();
    expect(screen.getByText('GL Armazém 1 · 04/11 10:00 · Aberto')).toBeInTheDocument();
    expect(document.body.textContent).not.toMatch(/R\$/);
  });

  it('sem operação liberada e com o catálogo vazio, diz o que fazer', () => {
    const { unmount } = abrir(<Materiais dados={materiais({ locais: [] })} />);
    expect(screen.getByText('Você ainda não tem operação liberada. Peça ao seu supervisor ou à gestão.')).toBeInTheDocument();
    unmount();
    abrir(<Materiais dados={materiais({ materiais: [] })} />);
    expect(screen.getByText(/catálogo de materiais ainda está vazio/)).toBeInTheDocument();
  });

  it('celular compartilhado: o envio leva quem está operando e a tela diz', async () => {
    localStorage.setItem('trino-operador-7', JSON.stringify({ id: 31, local_id: 1, local: 'GL Armazém 1',
      chave: 'f4', nome: 'Joana Prado', rota_id: 4, em: new Date().toISOString() }));
    abrir(<Materiais dados={materiais()} conta={7} />);
    expect(screen.getAllByTestId('em-nome-de')[0]).toHaveTextContent('Sai no nome de Joana Prado.');
    expect(screen.getByRole('heading', { name: 'Últimos pedidos deste celular' })).toBeInTheDocument();
    await userEvent.type(screen.getByLabelText('O que precisa'), 'saco de lixo');
    await userEvent.click(screen.getByRole('button', { name: /Avisar a gestão/ }));
    await waitFor(() => expect(chamadas.length).toBeGreaterThan(0));
    const corpo = chamadas.at(-1)!.init!.body as FormData;
    expect(corpo.get('assumido_id')).toBe('31');
    localStorage.clear();
  });

  it('o campo do registro "clients" chama-se "Operação" (não "Local")', () => {
    abrir(<Materiais dados={materiais()} />);
    const campos = screen.getAllByLabelText('Operação');
    expect(campos.map((c) => c.getAttribute('name'))).toEqual(['client_id', 'client_id']);
    expect(screen.queryByLabelText('Local')).toBeNull();
  });

  it('o consumo e o pedido com foto vão ao caminho do campo', async () => {
    abrir(<Materiais dados={materiais()} />, '/app/materiais');
    await userEvent.type(screen.getByLabelText('Quantidade'), '1,5');
    await userEvent.click(screen.getByRole('button', { name: /Registrar consumo/ }));
    await waitFor(() => expect(chamadas.some((c) => c.url === '/api/v1/campo/materiais/consumo')).toBe(true));
    const fd = corpo('/api/v1/campo/materiais/consumo');
    expect([fd.get('client_id'), fd.get('material_id'), fd.get('quantidade'), fd.get('chamado_id')]).toEqual(['1', '3', '1,5', '']);
    const foto = new File(['x'], 'f.jpg', { type: 'image/jpeg' });
    await userEvent.upload(screen.getByLabelText('Foto (opcional)'), foto);
    await userEvent.type(screen.getByLabelText('O que precisa'), 'saco de lixo');
    await userEvent.click(screen.getByRole('button', { name: /Avisar a gestão/ }));
    await waitFor(() => expect(chamadas.some((c) => c.url === '/api/v1/campo/materiais/pedido')).toBe(true));
    const p = corpo('/api/v1/campo/materiais/pedido');
    expect(p.get('texto')).toBe('saco de lixo');
    // (o jsdom não põe no FormData o arquivo do ``upload``: basta o campo ir)
    expect(p.has('foto')).toBe(true);
  });
});

// ── Visitas ───────────────────────────────────────────────────────────────

describe('as visitas', () => {
  it('a lista com os selos e o link da visita nova', () => {
    const d: DadosDasVisitas = { links: LINKS, visitas: [
      { id: 1, nome: 'Visita semanal', local: 'GL 1', ate: '04/11', selo: 'hoje', url: '/novo/app/visitas/1' },
      { id: 2, nome: 'Visita mensal', local: 'GL 2', ate: '01/11', selo: 'atrasada', url: '/novo/app/visitas/2' }] };
    abrir(<ListaDeVisitas dados={d} />);
    expect(screen.getByText('Hoje')).toHaveClass('fc-sit-no_horario');
    expect(screen.getByText('Atrasada')).toHaveClass('fc-sit-atrasada');
    expect(screen.getByText('Visita semanal').closest('a')).toHaveAttribute('href', '/app/visitas/1');
    // A resposta de antes desta versão (sem o dia do vencimento): a data.
    expect(screen.getByText('GL 1 · até 04/11')).toBeInTheDocument();
  });

  it('o prazo da visita diz "hoje" e "ontem" só pelo dia que o servidor manda', () => {
    hojeE('2026-11-04T15:00:00Z');
    expect(ateQuando({ ate: '04/11', ate_dia: '2026-11-04' })).toBe('até hoje');
    expect(ateQuando({ ate: '03/11', ate_dia: '2026-11-03' })).toBe('até ontem');
    expect(ateQuando({ ate: '05/11', ate_dia: '2026-11-05' })).toBe('até amanhã');
    expect(ateQuando({ ate: '20/11', ate_dia: '2026-11-20' })).toBe('até 20/11/2026');
    expect(ateQuando({ ate: '04/11' })).toBe('até 04/11');
    // A cópia de ontem, aberta hoje: o que vencia "hoje" agora venceu ontem.
    hojeE('2026-11-05T15:00:00Z');
    expect(ateQuando({ ate: '04/11', ate_dia: '2026-11-04' })).toBe('até ontem');
    const d: DadosDasVisitas = { links: LINKS, visitas: [
      { id: 1, nome: 'Visita semanal', local: 'GL 1', ate: '04/11', ate_dia: '2026-11-04', selo: 'atrasada', url: '/novo/app/visitas/1' }] };
    // O selo "Hoje" que o servidor mandou ontem também não vale mais: venceu.
    d.visitas[0].selo = 'hoje';
    abrir(<ListaDeVisitas dados={d} />);
    expect(screen.getByText('GL 1 · até ontem')).toBeInTheDocument();
    expect(screen.getByText('Atrasada')).toHaveClass('fc-sit-atrasada');
    expect(screen.queryByText('Hoje')).toBeNull();
  });

  it('sem visita, a frase da antiga', () => {
    abrir(<ListaDeVisitas dados={{ links: LINKS, visitas: [] }} />);
    expect(screen.getByText('Nenhuma visita esperando você.')).toBeInTheDocument();
  });

  const item = (x: Partial<ItemDaVisita>): ItemDaVisita => ({
    codigo: 'q', texto: 'Pergunta', tipo: 'texto', obrigatorio: false, mostrar_se: null,
    minimo: null, maximo: null, opcoes: [], exige_foto: false, ...x });

  function aberta(extra: Partial<DadosDaVisita> = {}): DadosDaVisita {
    return {
      visita: { id: 31, nome: 'Visita semanal', local: 'GL 1', status: 'prevista', situacao_rotulo: 'A fazer',
        ate: '04/11/2026', quem_fez: null, feita_em: null, n_nao_conformes: 0, chamado: null, observacao: '', supervisor: 'Sueli' },
      fotos: [], respostas: [], pode_fazer: true, exige_foto_antes: true, exige_foto_depois: false, links: LINKS,
      itens: [
        item({ codigo: 'uniforme', texto: 'Uniforme completo?', tipo: 'sim_nao', obrigatorio: true }),
        item({ codigo: 'peca', texto: 'Qual peça?', exige_foto: true,
          mostrar_se: { codigo: 'uniforme', valor: 'nao', texto: 'Uniforme completo?' } }),
        item({ codigo: 'temp', texto: 'Temperatura', tipo: 'numero', minimo: '0', maximo: '8' }),
        item({ codigo: 'piso', texto: 'Piso', tipo: 'escolha', opcoes: ['Limpo', 'Sujo'] }),
      ], ...extra };
  }

  it('o checklist com os campos da antiga, a condição e as fotos reduzidas', () => {
    abrir(<Visita dados={aberta()} />);
    expect(screen.getByText('GL 1 · A fazer · até 04/11/2026')).toBeInTheDocument();
    expect(screen.getByText('Responda só se "Uniforme completo?" for "nao".')).toBeInTheDocument();
    expect(screen.getByText('Aceitável: de 0 até 8')).toBeInTheDocument();
    const nomes = [...document.querySelectorAll('form [name]')].map((e) => e.getAttribute('name'));
    expect(new Set(nomes)).toEqual(new Set(['f_antes', 'r_uniforme', 'r_peca', 'f_item:peca', 'r_temp', 'r_piso', 'f_livre', 'observacao']));
    // A foto do item condicional não é obrigatória; a de antes, sim. Todas são reduzidas no aparelho.
    expect(document.getElementById('f_item:peca')).not.toBeRequired();
    expect(document.getElementById('f_antes')).toBeRequired();
    expect(document.getElementById('f_livre')).toHaveAttribute('multiple');
    expect(document.querySelectorAll('input[type=file][data-foto-leve]')).toHaveLength(3);
    expect(screen.getByText('O que estiver não conforme abre um chamado para a gestão da operação. Esta tela precisa de sinal.')).toBeInTheDocument();
  });

  it('o registro envia o formulário inteiro com as fotos', async () => {
    respostas['/api/v1/campo/visitas/31'] = { status: 200, corpo: {
      recados: [{ tipo: 'success', texto: 'Visita registrada. Tudo conforme.' }], destino: '/novo/app/visitas/31' } };
    abrir(<Visita dados={aberta({ exige_foto_antes: false })} />, '/app/visitas/31');
    await userEvent.click(screen.getByText('Sim'));
    await userEvent.upload(document.getElementById('f_livre') as HTMLInputElement,
      [new File(['a'], 'a.jpg', { type: 'image/jpeg' }), new File(['b'], 'b.jpg', { type: 'image/jpeg' })]);
    await userEvent.click(screen.getByRole('button', { name: /Registrar a visita/ }));
    await waitFor(() => expect(chamadas.some((c) => c.url === '/api/v1/campo/visitas/31')).toBe(true));
    const fd = corpo('/api/v1/campo/visitas/31');
    expect(fd.get('r_uniforme')).toBe('sim');
    expect((document.getElementById('f_livre') as HTMLInputElement).files).toHaveLength(2);
    expect(fd.has('f_livre') && fd.has('observacao')).toBe(true);
  });

  it('a recusa do servidor aparece e o preenchido fica na tela', async () => {
    respostas['/api/v1/campo/visitas/31'] = { status: 400, corpo: { error: 'Responda: "Uniforme completo?".' } };
    abrir(<Visita dados={aberta({ exige_foto_antes: false })} />, '/app/visitas/31');
    await userEvent.type(document.getElementById('obs')!, 'tudo certo');
    await userEvent.click(screen.getByRole('button', { name: /Registrar a visita/ }));
    expect(await screen.findByText('Responda: "Uniforme completo?".')).toBeInTheDocument();
    expect(document.getElementById('obs')).toHaveValue('tudo certo');
    expect(screen.getByTestId('onde')).toHaveTextContent('/app/visitas/31');
  });

  it('a visita de outra pessoa e a visita feita', () => {
    const { unmount } = abrir(<Visita dados={aberta({ pode_fazer: false, itens: [] })} />);
    expect(screen.getByText('Esta visita é de Sueli.')).toBeInTheDocument();
    unmount();
    const semNome = abrir(<Visita dados={aberta({ pode_fazer: false, itens: [],
      visita: { ...aberta().visita, supervisor: null } })} />);
    expect(screen.getByText('Esta visita é de outro supervisor desta operação.')).toBeInTheDocument();
    semNome.unmount();
    abrir(<Visita dados={aberta({
      pode_fazer: false, itens: [],
      visita: { ...aberta().visita, status: 'feita', situacao_rotulo: 'Feita', ate: null, quem_fez: 'Sueli',
        feita_em: '04/11/2026 10:00', n_nao_conformes: 1, observacao: 'Bota rasgada',
        chamado: { numero: 'OS-0012', status_rotulo: 'Aberto', url: '/novo/chamados/12' } },
      fotos: [{ id: 3, url: '/app/visitas/fotos/3', alt: 'Foto livre', legenda: 'Livre' }],
      respostas: [
        { codigo: 'uniforme', texto: 'Uniforme completo?', valor: 'nao', valor_rotulo: 'Não' },
        { codigo: 'temp', texto: 'Temperatura', valor: '—', valor_rotulo: 'Sem resposta' },
        // A resposta de antes desta versão, sem o texto pronto: o valor gravado.
        { codigo: 'piso', texto: 'Piso', valor: 'Limpo' }] })} />);
    expect(screen.getByText('GL 1 · Feita')).toBeInTheDocument();
    expect(screen.getByText('Sueli · 04/11/2026 10:00')).toBeInTheDocument();
    // A contagem no número certo ("1 item", não "1 item(ns)").
    expect(screen.getByText('OS-0012').closest('p')).toHaveTextContent('Não conforme: 1 item. Chamado OS-0012 (Aberto).');
    // A resposta em palavras, não o código gravado; sem resposta, diz isso.
    expect(screen.getByText('Uniforme completo?').nextElementSibling).toHaveTextContent(/^Não$/);
    expect(screen.getByText('Temperatura').nextElementSibling).toHaveTextContent('Sem resposta');
    expect(screen.getByText('Piso').nextElementSibling).toHaveTextContent('Limpo');
    expect(screen.getByText('OS-0012').closest('a')).toHaveAttribute('href', '/chamados/12');
    expect(screen.getByAltText('Foto livre')).toHaveAttribute('src', '/app/visitas/fotos/3');
    expect(screen.getByText('Bota rasgada')).toBeInTheDocument();
    expect(screen.queryByRole('button', { name: /Registrar a visita/ })).toBeNull();
  });

  it('o "Aceitável" só com o que o item tem', () => {
    expect(aceitavel(item({ minimo: '0', maximo: '8' }))).toBe('Aceitável: de 0 até 8');
    expect(aceitavel(item({ minimo: '1,5', maximo: '3' }))).toBe('Aceitável: de 1,5 até 3');
    expect(aceitavel(item({ minimo: '2' }))).toBe('Aceitável: a partir de 2');
    expect(aceitavel(item({ maximo: '9' }))).toBe('Aceitável: até 9');
    expect(aceitavel(item({}))).toBeNull();
  });
});

describe('o encarregado vê a equipe de hoje (teste de estresse 2)', () => {
  it('quem só vê não tem os botões de presença; o encarregado sem rota e o contato do cliente aparecem no local', () => {
    const base = equipe();
    const loc = { ...base.locais[0], tambem: [
      { nome: 'Enzo Encarregado', papel: 'Encarregado', tipo: 'encarregado' as const, detalhe: 'sem rota nem posto neste dia' },
      { nome: 'Glória Gestora', papel: 'Contato do cliente', tipo: 'contato' as const, detalhe: 'entra pelo portal do cliente' }] };
    abrir(<Equipe dados={{ ...base, locais: [loc], pode_lancar: false }} />);
    // A escala aparece, com a presença que a supervisão lançou — sem os botões.
    expect(screen.getByText('Ana Souza', { selector: 'b' })).toBeInTheDocument();
    expect(screen.queryByRole('button', { name: 'Veio' })).toBeNull();
    expect(screen.queryByRole('button', { name: 'Faltou' })).toBeNull();
    expect(screen.queryByText('Registrar quem cobriu esta falta')).toBeNull();
    // Quem só vê lê a falta sem cobertura e a quem avisar.
    expect(screen.getByTestId('falta-sem-cobertura')).toHaveTextContent(
      'Falta SEM cobertura: ninguém está cobrindo este turno. Avise o supervisor ou a gestão: são eles que registram quem cobre.');
    const tambem = screen.getByTestId('tambem-1');
    expect(tambem).toHaveTextContent('Também nesta operação');
    expect(tambem).toHaveTextContent('Enzo Encarregado');
    expect(tambem).toHaveTextContent('sem rota nem posto neste dia');
    expect(tambem).toHaveTextContent('Glória Gestora');
    expect(tambem).toHaveTextContent('Contato do cliente');
  });

  it('quem lança (supervisor) continua com os botões, e também vê quem é do local', () => {
    const base = equipe();
    const loc = { ...base.locais[0], tambem: [
      { nome: 'Enzo Encarregado', papel: 'Encarregado', tipo: 'encarregado' as const, detalhe: 'sem rota nem posto neste dia' }] };
    abrir(<Equipe dados={{ ...base, locais: [loc], pode_lancar: true }} />);
    expect(screen.getAllByRole('button', { name: 'Veio' }).length).toBeGreaterThan(0);
    expect(screen.getByTestId('tambem-1')).toHaveTextContent('Enzo Encarregado');
  });
});
