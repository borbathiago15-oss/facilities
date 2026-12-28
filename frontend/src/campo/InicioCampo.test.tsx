import { render, screen, waitFor, within } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { MemoryRouter } from 'react-router';
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import { saudar, type Eu } from '../api';
import { InicioCampo } from './InicioCampo';
import { Presenca } from './Presenca';
import type { InicioDoCampo, MeuDia } from './tipos';

const EU = { primeiro_nome: 'Ana', perfil: 'Encarregado' } as Eu;

// Os dados saíram do servidor no dia 31/10/2026 (em Brasília) — e é esse o
// dia de hoje no relógio do teste (meio-dia em Brasília). Só o relógio é de
// mentira: os temporizadores seguem de verdade, para o toque funcionar.
const HOJE = new Date('2026-10-31T15:00:00Z');

const BASE: InicioDoCampo = {
  hoje: '31/10/2026', data: '2026-10-31', tem_locais: true, turno: [], material: null, equipe: null, visitas: null,
  ocorrencias: [], tarefas: [], pendencias: [], chamados: [], passagem: null,
  links: { ler_qr: '/app/ler-qr', site: '/', instalar: '/app/instalar', passagem: null, chamados: null },
};

const TURNO: InicioDoCampo['turno'] = [
  { local_id: 1, local: 'GL 1', situacao: 'sem_chegada', entrada: 'Portaria', chegou_as: null, tarefas: 3, abertas: 3, url: '/app/ler-qr' },
  { local_id: 2, local: 'GL 2', situacao: 'chegou', entrada: 'Portaria', chegou_as: '07:02', chegou_dia: '2026-10-31',
    tarefas: 4, abertas: 1, url: '/app/turno?local=2' },
  { local_id: 3, local: 'GL 3', situacao: 'sem_entrada', entrada: null, chegou_as: null, tarefas: 0, abertas: 0, url: '/app/turno?local=3' },
];

function montar(d: Partial<InicioDoCampo>) {
  return render(<MemoryRouter><InicioCampo eu={EU} dados={{ ...BASE, ...d }} /></MemoryRouter>);
}

function relogio(instante: Date) {
  vi.useFakeTimers({ toFake: ['Date'] });
  vi.setSystemTime(instante);
}

beforeEach(() => relogio(HOJE));
afterEach(() => {
  vi.restoreAllMocks();
  vi.useRealTimers();
  Reflect.deleteProperty(navigator, 'geolocation');
});

describe('Início do campo', () => {
  it('um cartão por operação, conforme a chegada', () => {
    montar({ turno: TURNO });
    expect(screen.getByRole('heading', { name: 'Meu turno de hoje' })).toBeInTheDocument();
    expect(screen.getByText('3 tarefas hoje · Ao chegar, leia o QR da entrada (Portaria)')).toBeInTheDocument();
    // "Você está em: X" só na operação em que o servidor registrou a chegada.
    expect(screen.getByText('Você está em: GL 2')).toBeInTheDocument();
    expect(screen.queryByText(/Você está em: GL [13]/)).toBeNull();
    expect(screen.getByText('Chegada às 07:02 · 1 de 4 tarefas por fazer')).toBeInTheDocument();
    expect(screen.getByText('Nenhuma tarefa da rota hoje')).toBeInTheDocument();
    expect(screen.getByText('Você está em: GL 2').closest('a')).toHaveAttribute('href', '/app/turno?local=2');
    expect(screen.queryByTestId('dados-de-outro-dia')).toBeNull();
  });

  it('"hoje" só para o dia de hoje: a cópia de ontem diz de quando é', () => {
    // A mesma resposta, aberta sem sinal no dia seguinte.
    relogio(new Date('2026-11-01T15:00:00Z'));
    montar({ turno: TURNO, tarefas: [
      { id: 1, titulo: 'Conferir a câmara fria', turno: '2º Turno', data: '31/10', dia: '2026-10-31', url: '/p/1' }] });
    expect(screen.getByTestId('dados-de-outro-dia')).toHaveTextContent(
      'Estes dados são de ontem (31/10/2026), não de hoje. Com sinal, a tela se atualiza sozinha.');
    expect(screen.getByRole('heading', { name: 'Meu turno de ontem' })).toBeInTheDocument();
    expect(screen.getByText('3 tarefas ontem · Ao chegar, leia o QR da entrada (Portaria)')).toBeInTheDocument();
    expect(screen.getByText('Chegada ontem às 07:02 · 1 de 4 tarefas por fazer')).toBeInTheDocument();
    expect(screen.getByText('Nenhuma tarefa da rota ontem')).toBeInTheDocument();
    expect(screen.getByText('turno 2º Turno · ontem')).toBeInTheDocument();
    expect(screen.queryByText('Para hoje')).toBeNull();
    expect(screen.getByText('Para fazer (de hoje e de ontem)')).toBeInTheDocument();
    // Nenhum cartão do turno diz "hoje" de um dado que é de ontem.
    expect(screen.getByRole('heading', { name: 'Meu turno de ontem' }).closest('section')).not.toHaveTextContent(/hoje/i);
  });

  it('a cópia de dias atrás diz a data; a chegada do turno da noite é "ontem"', () => {
    relogio(new Date('2026-11-05T15:00:00Z'));
    const { unmount } = montar({ turno: TURNO });
    expect(screen.getByTestId('dados-de-outro-dia')).toHaveTextContent('Estes dados são de 31/10/2026, não de hoje.');
    expect(screen.getByRole('heading', { name: 'Meu turno em 31/10/2026' })).toBeInTheDocument();
    expect(screen.getByText('3 tarefas em 31/10/2026 · Ao chegar, leia o QR da entrada (Portaria)')).toBeInTheDocument();
    unmount();
    // Hoje, à 1h: a chegada lida às 22:05 de ontem (o turno que vira a noite).
    relogio(HOJE);
    montar({ turno: [{ ...TURNO[1], chegou_as: '22:05', chegou_dia: '2026-10-30' }] });
    expect(screen.getByText('Chegada ontem às 22:05 · 1 de 4 tarefas por fazer')).toBeInTheDocument();
  });

  it('sem operação liberada: diz o que fazer', () => {
    montar({ tem_locais: false });
    expect(screen.getByText('Você ainda não tem operação liberada. Peça ao seu supervisor ou à gestão.')).toBeInTheDocument();
    expect(screen.queryByText('Para hoje')).toBeNull();
  });

  it('listas vazias convidam, chamados só para quem vê chamados', () => {
    montar({ chamados: null });
    expect(screen.getByText('Para hoje')).toBeInTheDocument();
    expect(screen.getByText('Nenhuma tarefa da gestão esperando você.')).toBeInTheDocument();
    expect(screen.getByText('Nada pendente nas suas operações.')).toBeInTheDocument();
    expect(screen.queryByText('Chamados abertos')).toBeNull();
  });

  it('aviso do público mostra a operação primeiro, sem repetir nome', () => {
    montar({ ocorrencias: [
      { id: 9, local: 'GL 1', ambiente: 'Banheiro 1', titulo: 'Sem papel', ponto: 'Porta',
        hora: '10:15', texto: 'acabou', sua: true, url: '/app/turno?ponto=X' },
      // No cadastro simplificado a área e o ponto têm o mesmo nome: uma vez só.
      { id: 10, local: 'GL 1', ambiente: 'Copa', titulo: 'Local sujo', ponto: 'Copa',
        onde: 'GL 1 · Copa', hora: '08:00', texto: '', sua: false, url: '/app/turno?ponto=Y' }] });
    expect(screen.getByText('Avisos do público (2)')).toBeInTheDocument();
    expect(screen.getByText('GL 1 · Banheiro 1 · Porta · Sem papel')).toBeInTheDocument();
    expect(screen.getByText('GL 1 · Copa · Local sujo')).toBeInTheDocument();
    expect(screen.getByText('Sua')).toBeInTheDocument();
  });

  it('o chamado diz quem resolve, a previsão e o próximo passo — nenhum em branco', () => {
    montar({ chamados: [{
      id: 7, numero: 'OS-00007', titulo: 'Vazamento na copa', prazo: null, url: '/chamados/7',
      acompanhamento: {
        responsavel: { id: null, nome: null, papel: null, regra: null, rotulo: 'Não atribuído', atribuido: false,
          motivo: 'ninguém está na rota desta operação hoje e ela não tem encarregado',
          acao: 'A gestão foi avisada para atribuir.' },
        previsao: { quando: null, texto: 'Sem previsão', tem: false, vencida: false, motivo: 'o chamado não tem prazo', acao: 'Peça o prazo à gestão.' },
        proximo_passo: 'A gestão atribui o chamado a alguém.' } }] });
    const linhaDoChamado = within(screen.getByTestId('acompanhamento-do-chamado'));
    expect(screen.getByText('OS-00007 · Vazamento na copa')).toBeInTheDocument();
    expect(linhaDoChamado.getByTestId('responsavel-nao-atribuido')).toHaveTextContent('Não atribuído');
    expect(linhaDoChamado.getByText('Motivo: ninguém está na rota desta operação hoje e ela não tem encarregado.')).toBeInTheDocument();
    expect(linhaDoChamado.getByText(/Sem previsão/)).toBeInTheDocument();
    expect(linhaDoChamado.getByText('A gestão atribui o chamado a alguém.')).toBeInTheDocument();
  });
});

// ── "Meu dia": o horário de hoje, o endereço da operação e o supervisor ───

function meuDia(extra: Partial<MeuDia> = {}): MeuDia {
  return {
    data: '2026-10-31', tem_escala_hoje: true, aviso: null, proximo: null, outras_operacoes: 0,
    operacoes: [{
      local_id: 2, local: 'GL 2',
      horarios: [{ local_id: 2, rotulo: 'Limpeza 2º andar', turno: '1º Turno', inicio: '07:00', fim: '15:00',
        dia: '2026-10-31', de_ontem: false, vira_o_dia: false, texto: 'das 07:00 às 15:00' }],
      endereco: { tem: true, texto: 'Av. Brasil, 100 — Centro', acao: null },
      supervisor: { tem: true, nomes: ['Sérgio Supervisor'], texto: 'Sérgio Supervisor', motivo: null, acao: null },
    }],
    ...extra };
}

describe('Meu dia (a tela inicial de quem está no posto)', () => {
  it('diz o horário de hoje, o endereço da operação e quem é o supervisor', () => {
    montar({ meu_dia: meuDia() });
    const cartao = within(screen.getByTestId('meu-dia'));
    expect(cartao.getByRole('heading', { name: 'Meu dia' })).toBeInTheDocument();
    expect(cartao.getByText('GL 2')).toBeInTheDocument();
    expect(cartao.getByTestId('horario-de-hoje')).toHaveTextContent('Horário de hoje: 1º Turno · Limpeza 2º andar · das 07:00 às 15:00');
    expect(cartao.getByTestId('endereco')).toHaveTextContent('Endereço: Av. Brasil, 100 — Centro');
    expect(cartao.getByTestId('supervisor')).toHaveTextContent('Supervisor: Sérgio Supervisor');
    expect(cartao.queryByTestId('sem-escala-hoje')).toBeNull();
    expect(cartao.queryByTestId('sem-endereco')).toBeNull();
    expect(cartao.queryByTestId('sem-supervisor')).toBeNull();
  });

  it('sem endereço e sem supervisor: nada fica em branco — diz o que falta e o que fazer', () => {
    const base = meuDia();
    montar({ meu_dia: meuDia({ operacoes: [{
      ...base.operacoes[0],
      endereco: { tem: false, texto: 'Endereço não cadastrado', acao: 'peça à gestão' },
      supervisor: { tem: false, nomes: [], texto: 'Sem supervisor nesta operação',
        motivo: 'não há supervisor ativo ligado a esta operação',
        acao: 'Avise a gestão para ligar um supervisor a esta operação (Pessoas e acessos).' } }] }) });
    expect(screen.getByTestId('sem-endereco')).toHaveTextContent('Endereço não cadastrado — peça à gestão');
    const semSupervisor = screen.getByTestId('sem-supervisor');
    expect(semSupervisor).toHaveTextContent('Sem supervisor nesta operação');
    expect(semSupervisor).toHaveTextContent(
      'Motivo: não há supervisor ativo ligado a esta operação. Avise a gestão para ligar um supervisor a esta operação (Pessoas e acessos).');
  });

  it('dois supervisores no plural; o turno que vira a noite diz os dois dias', () => {
    const base = meuDia();
    montar({ meu_dia: meuDia({ operacoes: [{
      ...base.operacoes[0],
      horarios: [{ ...base.operacoes[0].horarios[0], rotulo: 'Vigília', turno: 'Noite', inicio: '22:00', fim: '06:00',
        dia: '2026-10-30', de_ontem: true, vira_o_dia: true, texto: 'das 22:00 de ontem às 06:00 de hoje' }],
      supervisor: { tem: true, nomes: ['Sérgio', 'Sueli'], texto: 'Sérgio e Sueli', motivo: null, acao: null } }] }) });
    expect(screen.getByTestId('horario-de-hoje')).toHaveTextContent('Horário de hoje: Noite · Vigília · das 22:00 de ontem às 06:00 de hoje');
    expect(screen.getByTestId('supervisor')).toHaveTextContent('Supervisores: Sérgio e Sueli');
  });

  it('sem escala hoje: diz isso e qual é o próximo dia de trabalho, com o endereço e o supervisor de lá', () => {
    const base = meuDia();
    montar({ meu_dia: meuDia({
      tem_escala_hoje: false,
      aviso: 'Você não está na escala de hoje. Seu próximo dia de trabalho: 02/11/2026 (segunda-feira), das 07:00 às 15:00.',
      proximo: { dia: '2026-11-02', quando: '02/11/2026', texto: '02/11/2026 (segunda-feira), das 07:00 às 15:00',
        horarios: [{ ...base.operacoes[0].horarios[0], dia: '2026-11-02' }] },
      operacoes: [{ ...base.operacoes[0], horarios: [] }] }) });
    expect(screen.getByTestId('sem-escala-hoje')).toHaveTextContent(
      'Você não está na escala de hoje. Seu próximo dia de trabalho: 02/11/2026 (segunda-feira), das 07:00 às 15:00.');
    expect(screen.queryByTestId('horario-de-hoje')).toBeNull();
    expect(screen.getByTestId('endereco')).toHaveTextContent('Endereço: Av. Brasil, 100 — Centro');
    expect(screen.getByTestId('supervisor')).toHaveTextContent('Supervisor: Sérgio Supervisor');
  });

  it('sem escala nenhuma: o aviso do servidor, e quantas operações ficaram de fora', () => {
    montar({ meu_dia: meuDia({
      tem_escala_hoje: false, proximo: null, outras_operacoes: 2,
      aviso: 'Você não está em nenhuma escala nos próximos 14 dias. Fale com o supervisor para saber o seu horário.',
      operacoes: [{ ...meuDia().operacoes[0], horarios: [] }] }) });
    expect(screen.getByTestId('sem-escala-hoje')).toHaveTextContent(
      'Você não está em nenhuma escala nos próximos 14 dias. Fale com o supervisor para saber o seu horário.');
    expect(screen.getByText('E mais 2 operações suas: veja em “Meu turno”.')).toBeInTheDocument();
  });

  it('a cópia de ontem não chama de "hoje" o horário de ontem', () => {
    relogio(new Date('2026-11-01T15:00:00Z'));
    const base = meuDia();
    const { unmount } = montar({ meu_dia: base });
    expect(screen.getByTestId('horario-de-hoje')).toHaveTextContent('Horário de ontem: 1º Turno · Limpeza 2º andar · das 07:00 às 15:00');
    expect(screen.getByTestId('meu-dia')).not.toHaveTextContent('hoje');
    unmount();
    // Sem escala no dia da cópia: "não estava na escala de ontem", e o próximo
    // dia de trabalho (que era "amanhã") agora é dito pelo relógio de quem lê.
    montar({ meu_dia: meuDia({
      tem_escala_hoje: false, aviso: 'Você não está na escala de hoje. Seu próximo dia de trabalho: amanhã (01/11, domingo), das 07:00 às 15:00.',
      proximo: { dia: '2026-11-01', quando: 'amanhã', texto: 'amanhã (01/11, domingo), das 07:00 às 15:00',
        horarios: [{ ...base.operacoes[0].horarios[0], dia: '2026-11-01' }] },
      operacoes: [{ ...base.operacoes[0], horarios: [] }] }) });
    expect(screen.getByTestId('sem-escala-hoje')).toHaveTextContent(
      'Você não estava na escala de ontem. Seu próximo dia de trabalho: hoje (01/11, domingo), das 07:00 às 15:00.');
  });

  it('a gestão e o supervisor não têm o cartão (o servidor manda null)', () => {
    montar({ meu_dia: null });
    expect(screen.queryByTestId('meu-dia')).toBeNull();
  });
});

describe('Início do campo (teste de estresse 2)', () => {
  it('saúda pela hora e pelo primeiro nome; sem nome, sem vírgula solta', () => {
    const { unmount } = render(<MemoryRouter><InicioCampo eu={{ ...EU, saudacao: 'Boa noite' } as Eu} dados={BASE} /></MemoryRouter>);
    expect(screen.getByRole('heading', { level: 1, name: 'Boa noite, Ana' })).toBeInTheDocument();
    unmount();
    render(<MemoryRouter><InicioCampo eu={{ ...EU, saudacao: 'Bom dia', primeiro_nome: '' } as Eu} dados={BASE} /></MemoryRouter>);
    expect(screen.getByRole('heading', { level: 1, name: 'Bom dia' })).toBeInTheDocument();
    expect(saudar(undefined, 'Ana')).toBe('Olá, Ana');            // servidor antigo: o "Olá" de sempre
    expect(saudar('Boa tarde', '  ')).toBe('Boa tarde');
  });

  it('o encarregado lê "Equipe de hoje nas minhas operações"; quem lança lê o botão de sempre', () => {
    const { unmount } = montar({ equipe: '/novo/app/equipe', equipe_so_ver: true });
    expect(screen.getByRole('link', { name: 'Equipe de hoje nas minhas operações (quem está escalado, rotas e avisos)' }))
      .toHaveAttribute('href', '/app/equipe');
    unmount();
    montar({ equipe: '/novo/app/equipe', equipe_so_ver: false });
    expect(screen.getByRole('link', { name: /Equipe de hoje, por cliente \(presença, rotas e avisos\)/ })).toBeInTheDocument();
  });

  it('o horário do aviso e o da tarefa dizem o que são', () => {
    montar({
      ocorrencias: [{ id: 9, local: 'GL 1', ambiente: 'Banheiro 1', titulo: 'Sem papel', ponto: 'Porta',
        hora: '10:15', aberto: 'aberto em 20/12 às 10:15', texto: 'acabou', sua: false, url: '/app/turno?ponto=X' },
      { id: 10, local: 'GL 1', ambiente: 'Copa', titulo: 'Local sujo', ponto: 'Pia',
        hora: '08:00', texto: '', sua: false, url: '/app/turno?ponto=Y' }],
      tarefas: [
        // A tarefa com o dia dela: "hoje" e "ontem" pela regra única.
        { id: 1, titulo: 'Conferir a câmara fria', turno: '2º Turno', data: '31/10', dia: '2026-10-31', url: '/p/1' },
        { id: 2, titulo: 'Trocar o filtro', turno: '1º Turno', data: '30/10', dia: '2026-10-30', url: '/p/2' },
        // A resposta de antes desta versão, sem o dia: a data, sem "hoje".
        { id: 3, titulo: 'Lavar o pátio', turno: '3º Turno', data: '27/12', url: '/p/3' }] });
    expect(screen.getByText('aberto em 20/12 às 10:15 · "acabou"')).toBeInTheDocument();
    expect(screen.getByText('aberto às 08:00')).toBeInTheDocument();              // resposta sem o texto pronto
    expect(screen.getByText('turno 2º Turno · hoje')).toBeInTheDocument();
    expect(screen.getByText('turno 1º Turno · ontem')).toBeInTheDocument();
    expect(screen.getByText('turno 3º Turno · dia 27/12')).toBeInTheDocument();
    // Com tarefa de ontem na lista, o título não promete "Para hoje".
    expect(screen.getByText('Para fazer (de hoje e de ontem)')).toBeInTheDocument();
  });
});

// ── O pedido de presença ──────────────────────────────────────────────────
// Abrir a tela não confirma nada. Só o toque em "Confirmar presença"
// confirma — com a localização válida do celular, e só quando o SERVIDOR
// responde que confirmou. Sem localização, ou recusada, a tela diz o motivo e
// o que fazer e nunca escreve "Presença confirmada".

const POSICAO = { latitude: -23.5505, longitude: -46.6333, accuracy: 12 };

/** O GPS do celular de mentira: ``null`` = o celular negou. */
function gpsDoCelular(...respostas: (typeof POSICAO | null)[]) {
  const pedir = vi.fn((ok: PositionCallback, erro?: PositionErrorCallback | null) => {
    const r = respostas.length > 1 ? respostas.shift()! : respostas[0];
    if (r) ok({ coords: r } as GeolocationPosition);
    else erro?.({ code: 1 } as GeolocationPositionError);
  });
  Object.defineProperty(navigator, 'geolocation', { configurable: true, value: { getCurrentPosition: pedir } });
  return pedir;
}

/** O servidor de mentira: o pedido das 10:30 e o que o POST responde. */
function servidor(confirmacao: { status: number; corpo: unknown }) {
  return vi.spyOn(globalThis, 'fetch').mockImplementation((url) => Promise.resolve(
    String(url).endsWith('/app/api/presenca')
      ? new Response(JSON.stringify({ pedido: { id: 5, rota: 'Limpeza', ate: '10:30' } }), { status: 200 })
      : new Response(JSON.stringify(confirmacao.corpo), { status: confirmacao.status })));
}

const envios = (f: ReturnType<typeof servidor>) => f.mock.calls.filter(([, envio]) => envio?.method === 'POST');

describe('Pedido de presença', () => {
  it('pergunta, confirma com a localização e mostra o recado do servidor', async () => {
    const gps = gpsDoCelular(POSICAO);
    const f = servidor({ status: 200, corpo: { ok: true, status: 'confirmada', mensagem: 'Presença confirmada.' } });
    render(<Presenca />);
    const botao = await screen.findByRole('button', { name: 'Confirmar presença' });
    expect(screen.getByText('Confirme que você está no posto (até 10:30). O aplicativo confere a localização do celular neste momento.')).toBeInTheDocument();
    // Abrir a tela não confirmou nada, nem leu a posição.
    expect(envios(f)).toHaveLength(0);
    expect(gps).not.toHaveBeenCalled();
    expect(screen.queryByText(/Presença confirmada/)).toBeNull();
    await userEvent.setup().click(botao);
    await waitFor(() => expect(screen.getByText('Presença confirmada.')).toBeInTheDocument());
    const [[url, envio]] = envios(f);
    expect(url).toBe('/app/api/presenca/5');
    expect(JSON.parse(String(envio!.body))).toEqual({ gps: { lat: POSICAO.latitude, lng: POSICAO.longitude, precisao: 12 } });
  });

  it('sem localização: nada é enviado; a tela diz o motivo e o que fazer', async () => {
    gpsDoCelular(null, POSICAO);
    const f = servidor({ status: 200, corpo: { ok: true, status: 'confirmada', mensagem: 'Presença confirmada.' } });
    render(<Presenca />);
    const u = userEvent.setup();
    await u.click(await screen.findByRole('button', { name: 'Confirmar presença' }));
    const recusa = await screen.findByTestId('presenca-sem-localizacao');
    expect(recusa).toHaveTextContent('Presença NÃO confirmada: sem localização.');
    expect(recusa).toHaveTextContent('O celular não deixou o aplicativo ver a localização (a permissão está negada).');
    expect(recusa).toHaveTextContent('permita a localização para este site e toque em “Tentar de novo”.');
    expect(recusa).toHaveTextContent('Se não der até 10:30, avise o supervisor: ele lança a sua presença na Equipe de hoje.');
    expect(envios(f)).toHaveLength(0);
    expect(screen.queryByText('Presença confirmada.')).toBeNull();
    // Liberou a localização: o mesmo botão, agora "Tentar de novo", confirma.
    await u.click(screen.getByRole('button', { name: 'Tentar de novo' }));
    await waitFor(() => expect(screen.getByText('Presença confirmada.')).toBeInTheDocument());
    expect(envios(f)).toHaveLength(1);
    expect(screen.queryByTestId('presenca-sem-localizacao')).toBeNull();
  });

  it('o servidor recusou a posição: mostra o motivo e a ação dele, e não diz "confirmada"', async () => {
    gpsDoCelular(POSICAO);
    const texto = 'A presença não foi confirmada: o celular está a 2,1 km de GL 2, fora do raio de 300 m. Tente de novo de dentro da operação.';
    const f = servidor({ status: 409, corpo: { error: texto, motivo: 'sem_localizacao', extra: { gps: 'fora' } } });
    render(<Presenca />);
    await userEvent.setup().click(await screen.findByRole('button', { name: 'Confirmar presença' }));
    const recusa = await screen.findByTestId('presenca-recusada');
    expect(recusa).toHaveTextContent('Presença NÃO confirmada.');
    expect(recusa).toHaveTextContent(texto);
    expect(envios(f)).toHaveLength(1);
    expect(screen.queryByText('Presença confirmada.')).toBeNull();
    // O pedido continua na tela, para tentar de novo.
    expect(screen.getByRole('button', { name: 'Tentar de novo' })).toBeEnabled();
  });

  it('sem sinal: diz que NÃO confirmou e o que fazer', async () => {
    gpsDoCelular(POSICAO);
    const f = vi.spyOn(globalThis, 'fetch').mockImplementation((url, envio) => (envio?.method === 'POST'
      ? Promise.reject(new TypeError('Failed to fetch'))
      : Promise.resolve(new Response(JSON.stringify(
        String(url).endsWith('/app/api/presenca') ? { pedido: { id: 5, rota: 'Limpeza', ate: '10:30' } } : {}), { status: 200 }))));
    render(<Presenca />);
    await userEvent.setup().click(await screen.findByRole('button', { name: 'Confirmar presença' }));
    const recusa = await screen.findByTestId('presenca-sem-sinal');
    expect(recusa).toHaveTextContent('Presença NÃO confirmada: sem sinal.');
    expect(recusa).toHaveTextContent('A confirmação precisa de internet.');
    expect(screen.queryByText('Presença confirmada.')).toBeNull();
    expect(f).toHaveBeenCalled();
  });
});
