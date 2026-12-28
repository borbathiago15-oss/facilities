import { render, screen, waitFor, within } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { MemoryRouter, Route, Routes } from 'react-router';
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import type { DadosDoTurno, Tarefa } from './tipos';
import { Turno } from './Turno';

const MIN = 60000;

function tarefa(id: number, minutos: number, extra: Partial<Tarefa> = {}): Tarefa {
  const agora = Date.now();
  return {
    id, ponto: 'QRCOPA', ponto_nome: 'Copa', ambiente: 'Cozinha', local: 'GL 2', local_id: 2,
    rota: 'Limpeza', hora: '10:00', previsto: new Date(agora + minutos * MIN).toISOString(), tolerancia: 10,
    fim_turno: new Date(agora + 8 * 60 * MIN).toISOString(), versao: 5, minha: true, escalado: 'Ana',
    status: 'prevista', situacao: '', tempo_previsto_min: 1, ...extra,
  };
}

function dados(extra: Partial<DadosDoTurno> = {}): DadosDoTurno {
  return {
    usuario: 7, agora: '',
    tarefas: [tarefa(1, 0), tarefa(2, 120, { ponto: 'QRREF', ponto_nome: 'Refeitório', ambiente: 'Refeitório' })],
    versoes: { 5: { id: 5, modelo: 'Limpeza da copa', numero: 1, procedimento: '', materiais: '', epi: '',
      documentos: [], foto_antes: true, foto_depois: true, itens: [
        { codigo: 'pia', texto: 'Pia limpa?', tipo: 'sim_nao', como_fazer: 'Esponja macia.' },
        { codigo: 'lixo', texto: 'Lixo retirado?', tipo: 'sim_nao', exige_foto: true },
      ] } },
    pontos: {
      QRCOPA: { id: 1, nome: 'Copa', ambiente: 'Cozinha', descricao: '', local: 'GL 2', local_id: 2, entrada: false, extras: [], escopo: [5] },
      QRREF: { id: 2, nome: 'Refeitório', ambiente: 'Refeitório', descricao: '', local: 'GL 2', local_id: 2, entrada: false, extras: [], escopo: [5] },
      QRENT: { id: 3, nome: 'Portaria', ambiente: 'Entrada', descricao: '', local: 'GL 2', local_id: 2, entrada: true, extras: [], escopo: [] },
      QR9: { id: 4, nome: 'Guarita', ambiente: 'Entrada', descricao: '', local: 'GL 9', local_id: 9, entrada: true, extras: [], escopo: [] },
    },
    preventivas: [], motivos: { acesso: 'Sem acesso' }, motivos_atraso: {},
    motivos_nao_feito: { faltou_material: 'Faltou material', outro: 'Outro' },
    motivos_nao_feito_ordem: ['faltou_material', 'outro'],
    motivos_troca: { pedido_cliente: 'Pedido do cliente', outro: 'Outro' },
    tolerancia_atraso_min: 10,
    locais: [{ id: 2, nome: 'GL 2', entrada: 'QRENT', entrada_nome: 'Portaria', chegada: { id: 1, hora: '07:00' } },
             { id: 9, nome: 'GL 9', entrada: 'QR9', entrada_nome: 'Guarita', chegada: null }],
    situacoes: {}, ocorrencias: [], ...extra,
  };
}

function abrir(url: string, d = dados()) {
  return render(
    <MemoryRouter initialEntries={['/app/turno' + url]}>
      <Routes>
        <Route path="/app/turno" element={<Turno dados={d} />} />
        <Route path="/app/ler-qr" element={<p>leitor</p>} />
      </Routes>
    </MemoryRouter>,
  );
}

// Meio-dia em Brasília: as tarefas da cena (agora e daqui a 2 h) são de hoje
// a qualquer hora em que o teste rode. Só o relógio é de mentira: os
// temporizadores seguem de verdade, para o toque e a espera funcionarem.
const AGORA = new Date('2026-11-04T15:00:00Z');

beforeEach(() => {
  vi.useFakeTimers({ toFake: ['Date'] });
  vi.setSystemTime(AGORA);
  vi.spyOn(window, 'scrollTo').mockImplementation(() => {});
  vi.spyOn(globalThis, 'fetch').mockImplementation(async () => new Response('{}', { status: 200 }));
});
afterEach(() => {
  vi.restoreAllMocks();
  vi.useRealTimers();
  localStorage.clear();
  sessionStorage.clear();
  delete window.TrinoFila;
  Reflect.deleteProperty(navigator, 'geolocation');
});

describe('Meu turno', () => {
  it('um cartão por operação: a que já chegou leva ao turno; a outra pede o QR da entrada', async () => {
    abrir('');
    expect(await screen.findByText('Você está em: GL 2')).toBeInTheDocument();
    expect(screen.getByText('Chegada às 07:00 · 2 de 2 tarefas por fazer')).toBeInTheDocument();
    const outro = screen.getByText('GL 9').closest('a')!;
    expect(outro).toHaveAttribute('data-situacao', 'sem_chegada');
    expect(outro).toHaveAttribute('href', '/app/ler-qr');
    expect(outro).toHaveTextContent('Ao chegar, leia o QR da entrada (Guarita)');
    await userEvent.setup().click(screen.getByText('Você está em: GL 2'));
    expect(await screen.findByText('Tarefas de hoje', { exact: false })).toBeInTheDocument();
    expect(document.querySelectorAll('.fc-roteiro-n')).toHaveLength(2);
    expect(document.querySelector('.fc-proxima')).toHaveTextContent('Copa');
  });

  it('operação com entrada e sem chegada: só "Confirme a chegada"', async () => {
    abrir('?local=9');
    expect(await screen.findByRole('heading', { name: 'Confirme a chegada' })).toBeInTheDocument();
    expect(screen.getByText('Leia o QR da entrada: GL 9 · Guarita.')).toBeInTheDocument();
    expect(document.querySelectorAll('#turno-ponto button')).toHaveLength(0);
  });

  it('o QR abre direto no checklist da hora; o "Pronto" espera tudo', async () => {
    const u = userEvent.setup();
    abrir('?ponto=QRCOPA');
    expect(await screen.findByRole('heading', { name: 'Copa' })).toBeInTheDocument();
    expect(document.querySelector('.fc-exec-sub')).toHaveTextContent('Limpeza da copa das 10:00 · Previsto: 1 min');
    expect(screen.getByText('Aberto sem ler o QR com a câmera: fica com a hora do celular.')).toBeInTheDocument();
    const pronto = screen.getByRole('button', { name: 'Pronto' });
    expect(pronto).toBeDisabled();
    expect(document.querySelector('.fc-faltam')).toHaveTextContent('Faltam a foto do antes, 2 itens e a foto do depois');
    await u.upload(document.querySelector('[data-foto="antes"]') as HTMLInputElement, new File(['a'], 'a.jpg', { type: 'image/jpeg' }));
    await u.click(screen.getByRole('button', { name: 'Feito: Pia limpa?' }));
    expect(screen.getByText('Pia limpa?').closest('.fc-item')).toHaveClass('fc-item-feito');
    // O "como fazer" fica atrás do (i).
    expect(screen.getByText('Esponja macia.').closest('.fc-item-ajuda')).not.toBeVisible();
    await u.click(screen.getByRole('button', { name: 'Como fazer: Pia limpa?' }));
    expect(screen.getByText('Esponja macia.').closest('.fc-item-ajuda')).toBeVisible();
    // Foto exigida: o check só fica verde com a foto.
    await u.click(screen.getByRole('button', { name: 'Feito: Lixo retirado?' }));
    expect(screen.getByText('Lixo retirado?').closest('.fc-item')).not.toHaveClass('fc-item-feito');
    await u.upload(document.querySelector('[data-foto="item:lixo"]') as HTMLInputElement, new File(['l'], 'l.jpg', { type: 'image/jpeg' }));
    expect(screen.getByText('Lixo retirado?').closest('.fc-item')).toHaveClass('fc-item-feito');
    expect(document.querySelector('.fc-faltam')).toHaveTextContent('Falta a foto do depois');
    await u.upload(document.querySelector('[data-foto="depois"]') as HTMLInputElement, new File(['d'], 'd.jpg', { type: 'image/jpeg' }));
    expect(pronto).toBeEnabled();
  });

  it('"Não deu" com "Outro" pede o texto e marca o item', async () => {
    const u = userEvent.setup();
    abrir('?ponto=QRCOPA');
    const linha = (await screen.findByText('Pia limpa?')).closest('.fc-item') as HTMLElement;
    await u.click(within(linha).getByRole('button', { name: 'Não deu' }));
    const folha = screen.getByRole('dialog');
    expect(document.body).toHaveClass('fc-folha-aberta');
    await u.click(within(folha).getByRole('button', { name: 'Outro' }));
    await u.click(within(folha).getByRole('button', { name: 'Confirmar' }));
    expect(within(folha).getByText('Escreva o que aconteceu.')).toBeVisible();
    await u.type(within(folha).getByLabelText('O que aconteceu'), 'Pia quebrada');
    await u.click(within(folha).getByRole('button', { name: 'Confirmar' }));
    expect(screen.queryByRole('dialog')).toBeNull();
    expect(document.body).not.toHaveClass('fc-folha-aberta');
    expect(linha).toHaveClass('fc-item-naodeu');
    expect(linha).toHaveTextContent('Não deu: Outro — Pia quebrada');
  });

  it('"Ir para outra área" guarda o motivo (a mesma chave da tela antiga) e vai ao leitor', async () => {
    const u = userEvent.setup();
    abrir('?local=2');
    await u.click(await screen.findByRole('button', { name: 'Ir para outra área' }));
    await u.click(within(screen.getByRole('dialog')).getByRole('button', { name: 'Pedido do cliente' }));
    expect(await screen.findByText('leitor')).toBeInTheDocument();
    const troca = JSON.parse(sessionStorage.getItem('trino-turno-troca-7')!);
    expect(troca).toMatchObject({ motivo: 'pedido_cliente', rotulo: 'Pedido do cliente' });
  });

  it('o QR da área com o motivo pendente adianta a tarefa da rota', async () => {
    sessionStorage.setItem('trino-turno-troca-7', JSON.stringify({ motivo: 'pedido_cliente', rotulo: 'Pedido do cliente', em: Date.now() }));
    abrir('?ponto=QRREF');
    await waitFor(() => expect(document.querySelector('.fc-exec-sub'))
      .toHaveTextContent('Limpeza da copa das 10:00 · adiantada: Pedido do cliente'));
  });

  it('QR que não é das operações da pessoa: o aviso e o caminho de volta', async () => {
    abrir('?ponto=OUTRO');
    expect(await screen.findByText(/Este QR não é de um ponto das suas operações/)).toBeInTheDocument();
    expect(screen.getByRole('button', { name: 'Voltar ao meu turno' })).toBeInTheDocument();
  });

  it('a fila subiu: só aquela tarefa vira "Enviada"', async () => {
    localStorage.setItem('trino-turno-feitas-7', JSON.stringify({ 1: 'Guardada no aparelho', 2: 'Guardada no aparelho' }));
    abrir('');
    await screen.findByText('Você está em: GL 2');
    window.dispatchEvent(new CustomEvent('trino-fila:enviado', { detail: { tipo: 'execucao', tarefa_id: 1 } }));
    expect(JSON.parse(localStorage.getItem('trino-turno-feitas-7')!))
      .toEqual({ 1: 'Enviada', 2: 'Guardada no aparelho' });
  });

  it('a chegada guardada e recusada ao subir sai do cartão, com o motivo', async () => {
    abrir('');
    await screen.findByText('Você está em: GL 2');
    localStorage.setItem('trino-turno-chegada-7',
      JSON.stringify({ 9: { hora: '07:02', data: '2026-12-27', em: Date.now(), guardada: true } }));
    window.dispatchEvent(new CustomEvent('trino-fila:recusado', {
      detail: { tipo: 'chegada', ponto: 'QR9', mensagem: 'A chegada não foi confirmada: fora do raio.' },
    }));
    expect(await screen.findByText(
      /A chegada guardada NÃO foi registrada\. A chegada não foi confirmada: fora do raio\./)).toBeInTheDocument();
    expect(JSON.parse(localStorage.getItem('trino-turno-chegada-7')!)).toEqual({});
  });
});

// ── A chegada (27/12/2026) ────────────────────────────────────────────────
// Ler o QR da entrada não registra nada. Só o toque em "Confirmar chegada"
// registra — com a localização válida do celular, e só quando o SERVIDOR
// responde que registrou. Sem localização, ou recusada pelo servidor, a tela
// diz o motivo e o que fazer, e nunca escreve "Chegada registrada".

const POSICAO = { latitude: -23.5505, longitude: -46.6333, accuracy: 12 };
const RECUSA_DE_FORA = 'A chegada não foi confirmada: o celular está a 2,1 km de GL 9, fora do raio de 300 m. ' +
  'Tente de novo de dentro da operação. Se não der, peça ao seu supervisor para liberar a sua chegada: ' +
  'ela fica registrada como "sem localização".';

/** O GPS do celular de mentira: cada pedido leva a próxima resposta da fila
 *  (a última vale para os seguintes). ``null`` = o celular negou. */
function gpsDoCelular(...respostas: (typeof POSICAO | null)[]) {
  const pedir = vi.fn((ok: PositionCallback, erro?: PositionErrorCallback | null) => {
    const r = respostas.length > 1 ? respostas.shift()! : respostas[0];
    if (r) ok({ coords: r } as GeolocationPosition);
    else erro?.({ code: 1 } as GeolocationPositionError);
  });
  Object.defineProperty(navigator, 'geolocation', { configurable: true, value: { getCurrentPosition: pedir } });
  return pedir;
}

/** O servidor de mentira: ``chegada`` é o que ``/app/api/chegada`` responde. */
function servidor(chegada: { status: number; corpo: unknown }) {
  const enviadas: { url: string; corpo: Record<string, unknown> | null }[] = [];
  vi.mocked(globalThis.fetch).mockImplementation(async (url, init) => {
    enviadas.push({ url: String(url), corpo: init?.body ? JSON.parse(String(init.body)) : null });
    return String(url) === '/app/api/chegada'
      ? new Response(JSON.stringify(chegada.corpo), { status: chegada.status })
      : new Response('{}', { status: 200 });
  });
  return { chegadas: () => enviadas.filter((e) => e.url === '/app/api/chegada') };
}

const REGISTROU = { status: 201, corpo: { ok: true, nova: true, chegada: { id: 5, local: 9, data: '2026-11-04', hora: '12:00', com_camera: false } } };

describe('a chegada pelo QR da entrada', () => {
  it('ler o QR não registra: só "Confirmar chegada", com a localização, e o servidor é quem diz que registrou', async () => {
    const u = userEvent.setup();
    const gps = gpsDoCelular(POSICAO);
    const s = servidor(REGISTROU);
    abrir('?ponto=QR9');
    expect(await screen.findByRole('heading', { name: 'Confirmar chegada' })).toBeInTheDocument();
    expect(screen.getByText(/Ler o QR ainda não registra a chegada/)).toBeInTheDocument();
    // Abrir a tela não mandou chegada nenhuma.
    expect(s.chegadas()).toHaveLength(0);
    expect(screen.queryByText(/Chegada registrada/)).toBeNull();
    await u.click(screen.getByRole('button', { name: 'Confirmar chegada' }));
    expect(await screen.findByText('Chegada registrada: GL 9, às 12:00.')).toBeInTheDocument();
    expect(screen.getByRole('heading', { name: 'Você está em: GL 9' })).toBeInTheDocument();
    expect(gps).toHaveBeenCalled();
    // Foi a posição do celular; nada de "sem localização" pelo aplicativo.
    expect(s.chegadas()).toHaveLength(1);
    expect(s.chegadas()[0].corpo).toEqual({ ponto: 'QR9', selo_leitura: null, com_camera: false,
      gps: { lat: POSICAO.latitude, lng: POSICAO.longitude, precisao: 12 } });
  });

  it('sem localização: nada vai ao servidor; a tela diz o motivo, o que fazer e a quem pedir', async () => {
    const u = userEvent.setup();
    // O celular negou na leitura do QR e de novo no toque; depois a pessoa liberou.
    const gps = gpsDoCelular(null, null, POSICAO);
    const s = servidor(REGISTROU);
    abrir('?ponto=QR9');
    await u.click(await screen.findByRole('button', { name: 'Confirmar chegada' }));
    expect(await screen.findByRole('heading', { name: 'Chegada NÃO registrada: sem localização' })).toBeInTheDocument();
    expect(screen.getByText('O celular não deixou o aplicativo ver a localização (a permissão está negada).')).toBeInTheDocument();
    expect(screen.getByText(/permita a localização para este site e toque em “Tentar de novo”/)).toBeInTheDocument();
    expect(screen.getByText('Se não der, peça ao seu supervisor para liberar a sua chegada: ela fica registrada como “sem localização”.')).toBeInTheDocument();
    // O toque perguntou a posição de novo (a da leitura do QR não servia).
    expect(gps).toHaveBeenCalledTimes(2);
    expect(s.chegadas()).toHaveLength(0);
    expect(screen.queryByText(/Chegada registrada/)).toBeNull();
    // Não existe chegada "sem localização" pelo aplicativo: só o supervisor libera.
    expect(screen.queryByRole('button', { name: /sem localização/i })).toBeNull();
    expect(localStorage.getItem('trino-turno-chegada-7')).toBeNull();
    // Liberou a localização e tentou de novo: agora registra.
    await u.click(screen.getByRole('button', { name: 'Tentar de novo' }));
    expect(await screen.findByText('Chegada registrada: GL 9, às 12:00.')).toBeInTheDocument();
    expect(s.chegadas()).toHaveLength(1);
  });

  it('o servidor recusou a posição: mostra o motivo e a ação dele, e não diz "registrada"', async () => {
    const u = userEvent.setup();
    const gps = gpsDoCelular(POSICAO);
    const s = servidor({ status: 409, corpo: { error: RECUSA_DE_FORA, motivo: 'sem_localizacao', extra: { gps: 'fora' } } });
    abrir('?ponto=QR9');
    await u.click(await screen.findByRole('button', { name: 'Confirmar chegada' }));
    expect(await screen.findByRole('heading', { name: 'Chegada NÃO registrada' })).toBeInTheDocument();
    expect(screen.getByTestId('recusa-da-chegada')).toHaveTextContent(RECUSA_DE_FORA);
    expect(screen.queryByText(/Chegada registrada/)).toBeNull();
    expect(screen.queryByText(/Você está em: GL 9/)).toBeNull();
    expect(localStorage.getItem('trino-turno-chegada-7')).toBeNull();
    // "Tentar de novo" pergunta a posição ao celular outra vez (não reenvia a recusada).
    const pedidos = gps.mock.calls.length;
    await u.click(screen.getByRole('button', { name: 'Tentar de novo' }));
    await waitFor(() => expect(s.chegadas()).toHaveLength(2));
    expect(gps.mock.calls.length).toBe(pedidos + 1);
    expect(await screen.findByRole('heading', { name: 'Chegada NÃO registrada' })).toBeInTheDocument();
  });

  it('outra recusa do servidor (o QR não é o da entrada): o aviso, e volta a "Confirmar chegada"', async () => {
    const u = userEvent.setup();
    gpsDoCelular(POSICAO);
    servidor({ status: 409, corpo: { error: 'Este QR não é o da entrada.', motivo: 'nao_e_entrada', extra: {} } });
    abrir('?ponto=QR9');
    await u.click(await screen.findByRole('button', { name: 'Confirmar chegada' }));
    expect(await screen.findByText('Este QR não é o da entrada.')).toBeInTheDocument();
    expect(screen.getByRole('heading', { name: 'Confirmar chegada' })).toBeInTheDocument();
    expect(screen.queryByText(/Chegada registrada/)).toBeNull();
  });

  it('sem sinal: a chegada fica guardada no aparelho e a tela diz que AINDA NÃO foi confirmada', async () => {
    const u = userEvent.setup();
    gpsDoCelular(POSICAO);
    const s = servidor(REGISTROU);
    vi.spyOn(navigator, 'onLine', 'get').mockReturnValue(false);
    const guardar = vi.fn(async (item: Record<string, unknown>) => item);
    window.TrinoFila = { guardar, ehFalhaDeConexao: () => false, novoId: () => 'fila-1' } as unknown as Window['TrinoFila'];
    abrir('?ponto=QR9');
    await u.click(await screen.findByRole('button', { name: 'Confirmar chegada' }));
    const aviso = await screen.findByTestId('chegada-nao-confirmada');
    expect(aviso).toHaveTextContent('Sem sinal: a chegada em GL 9, às 12:00, ficou guardada no aparelho e AINDA NÃO foi confirmada.');
    expect(aviso).toHaveTextContent('o sistema confere a localização nessa hora');
    expect(aviso).toHaveClass('alert-warning');
    // Nada de "registrada" nem de "Você está em": o servidor ainda não disse que sim.
    expect(screen.queryByText(/Chegada registrada/)).toBeNull();
    expect(screen.getByRole('heading', { name: 'GL 9' })).toBeInTheDocument();
    expect(screen.getByText(/Chegada às 12:00 guardada no aparelho \(ainda não confirmada\)/)).toBeInTheDocument();
    expect(s.chegadas()).toHaveLength(0);
    // O que sobe depois leva a posição do celular, para o servidor conferir.
    expect(guardar).toHaveBeenCalledTimes(1);
    expect(guardar.mock.calls[0][0]).toMatchObject({ tipo: 'chegada',
      corpo: { ponto: 'QR9', com_camera: false, gps: { lat: POSICAO.latitude, lng: POSICAO.longitude, precisao: 12 } } });
    expect(guardar.mock.calls[0][0].corpo).not.toHaveProperty('sem_localizacao');
  });

  it('sem sinal e sem localização: nada é guardado', async () => {
    const u = userEvent.setup();
    gpsDoCelular(null);
    vi.spyOn(navigator, 'onLine', 'get').mockReturnValue(false);
    const guardar = vi.fn(async (item: Record<string, unknown>) => item);
    window.TrinoFila = { guardar, ehFalhaDeConexao: () => false, novoId: () => 'fila-1' } as unknown as Window['TrinoFila'];
    abrir('?ponto=QR9');
    await u.click(await screen.findByRole('button', { name: 'Confirmar chegada' }));
    expect(await screen.findByRole('heading', { name: 'Chegada NÃO registrada: sem localização' })).toBeInTheDocument();
    expect(guardar).not.toHaveBeenCalled();
    expect(localStorage.getItem('trino-turno-chegada-7')).toBeNull();
  });

  it('responder a quem pediu: sem motivo nada sai; "não será realizado" envia o recado e tira o aviso', async () => {
    const u = userEvent.setup();
    const d = dados({ tarefas: [], ocorrencias: [{ id: 31, ponto: 'QRCOPA', ponto_nome: 'Copa', ambiente: 'Cozinha', tipo: 'Pedido de limpeza',
      minha: true, responsavel: 'Ana', texto: '', hora: '11:00', status: 'aberta', prazo: '', atrasada: false }] });
    const busca = vi.spyOn(globalThis, 'fetch').mockImplementation(async (url) => new Response(
      JSON.stringify(String(url).includes('/decidir') ? { ok: true, status: 'nao_realizada' } : {}), { status: 200 }));
    abrir('?ponto=QRCOPA', d);
    await u.click(await screen.findByRole('button', { name: 'Responder a quem pediu' }));
    await u.click(screen.getByRole('button', { name: 'Não será realizado neste momento' }));
    expect(screen.getByRole('alert')).toHaveTextContent('Escreva em poucas palavras o motivo');
    expect(busca.mock.calls.filter(([url]) => String(url).includes('/decidir'))).toHaveLength(0);
    await u.type(screen.getByLabelText('Recado para quem pediu'), 'Área interditada hoje');
    await u.click(screen.getByRole('button', { name: 'Não será realizado neste momento' }));
    await waitFor(() => expect(screen.queryByTestId('decisao-31')).toBeNull());
    const [url, opcoes] = busca.mock.calls.find(([x]) => String(x).includes('/decidir'))!;
    expect(String(url)).toBe('/app/api/ocorrencias/31/decidir');
    expect(JSON.parse(String((opcoes as RequestInit).body))).toEqual({ decisao: 'nao_agora', recado: 'Área interditada hoje' });
    expect(screen.queryByText('Avisos do público aqui')).toBeNull();
  });
});

describe('celular compartilhado', () => {
  it('a chegada guardada sem sinal leva quem estava operando naquele momento', async () => {
    localStorage.setItem('trino-operador-7', JSON.stringify({ id: null, local_id: 9, local: 'GL 9', chave: 'f4',
      nome: 'Joana Prado', user_id: null, funcionario_id: 4, rota_id: 11, rota: 'Limpeza', turno: '', em: AGORA.toISOString() }));
    const guardar = vi.fn(async () => {});
    window.TrinoFila = { guardar, ehFalhaDeConexao: () => true, novoId: () => 'fila-1' } as unknown as Window['TrinoFila'];
    Object.defineProperty(navigator, 'geolocation', { configurable: true, value: {
      getCurrentPosition: (ok: PositionCallback) => ok({ coords: { latitude: -12.9, longitude: -38.5, accuracy: 10 } } as GeolocationPosition),
    } });
    vi.spyOn(globalThis, 'fetch').mockImplementation(async () => new Response('', { status: 503 }));
    abrir('?ponto=QR9');
    await userEvent.setup().click(await screen.findByRole('button', { name: /Confirmar chegada/ }));
    await waitFor(() => expect(guardar).toHaveBeenCalled());
    const [item] = guardar.mock.calls[0] as unknown as [{ corpo: Record<string, unknown> }];
    expect(item.corpo.operador).toEqual({ local: 9, chave: 'f4', rota_id: 11, anterior: null, em: AGORA.toISOString() });
  });
});
