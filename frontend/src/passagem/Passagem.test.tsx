import { render, screen, waitFor, within } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { MemoryRouter } from 'react-router';
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import { Passagem } from './Passagem';
import type { DadosDaPassagem, Modelo } from './tipos';

function modelo(id: number, area_id: number, nome: string, turnos: string[], perguntas: Modelo['perguntas']): Modelo {
  return { id, client_id: 1, nome, area_id, descricao: '', turnos: turnos.map((n) => ({ nome: n })), campos: [],
    atividades: [], perguntas, tipos_ocorrencia: [{ nome: 'Avaria' }], ativo: true };
}

function dados(extra: Partial<DadosDaPassagem> = {}): DadosDaPassagem {
  return {
    usuario: { nome: 'Ana Souza', perfil: 'Encarregado' },
    clients: [{ id: 1, nome: 'GL Armazém 1' }], client_id: 1, centro_custo: 'GL-01',
    configs: [
      modelo(7, 10, 'Expedição — rotina', ['1º Turno', '2º Turno'], [
        { nome: 'Doca limpa', codigo: 'doca', tipo: 'sim_nao', obrigatorio: true },
        { nome: 'Situação', codigo: 'sit', tipo: 'escolha', opcoes: ['NORMAL', 'CRÍTICO'] },
      ]),
      modelo(8, 20, 'Almoxarifado — rotina', ['Diurno'], [{ nome: 'Estoque contado', codigo: 'est', tipo: 'numero' }]),
    ],
    areas: [{ id: 10, nome: 'Expedição' }, { id: 20, nome: 'Almoxarifado' }],
    hoje: '2026-11-01',
    encerrados: { 7: { '2026-11-01': ['1º Turno'] } },
    anterior_inicial: 'area-10',
    anteriores: [
      { chave: 'area-10', turno: { turno: '1º Turno', data: '01/11', observacao: 'Doca travada' }, area: 'Expedição',
        autor: 'Mariana', tem_o_que_ler: true, ocorrencias: [], anexos: [] },
      { chave: 'area-20', turno: null },
    ],
    pendencias: [
      { id: 31, titulo: 'Devolução da NF 123', referencia: 'NF 123', descricao: '', origem_turno: '1º Turno',
        origem_data: '30/10', horas: 50, dias: 2, vencida: true, alta: true, passagens: 3, ultima_tentativa: null },
    ],
    links: { painel: '/novo/passagem-de-turno/?client_id=1', trocar_contrato: '/novo/passagem-de-turno/turno?client_id=',
      ver_turno: '/novo/passagem-de-turno/turno/' },
    ...extra,
  };
}

function abrir(d = dados()) {
  return render(<MemoryRouter><Passagem dados={d} /></MemoryRouter>);
}

let chamadas: { url: string; init?: RequestInit }[] = [];
beforeEach(() => {
  chamadas = [];
  vi.spyOn(window, 'scrollTo').mockImplementation(() => {});
  vi.spyOn(globalThis, 'fetch').mockImplementation(async (url, init) => {
    chamadas.push({ url: String(url), init });
    if (String(url).includes('/api/tarefas-turno?')) return new Response('{"tarefas": []}', { status: 200 });
    if (String(url).endsWith('/api/turnos')) return new Response('{"id": 99, "pendencias_deixadas": 1}', { status: 201 });
    return new Response('{}', { status: 200 });
  });
});
afterEach(() => { vi.restoreAllMocks(); sessionStorage.clear(); });

describe('nova passagem', () => {
  it('abre nas pendências, com o turno anterior da área e o turno ainda em aberto', () => {
    abrir();
    const aba = screen.getByRole('tab', { name: /Pendências/ });
    expect(aba).toHaveClass('ativa');
    expect(within(aba).getByText('1')).toHaveClass('dt-aba-n', 'ruim');
    expect(screen.getByText('aberta há 2 dias')).toBeVisible();
    expect(screen.getByText('passou por 3 turnos')).toBeVisible();
    expect(document.querySelector('[data-area="area-10"]')).not.toHaveAttribute('hidden');
    expect(document.querySelector('[data-area="area-20"]')).toHaveAttribute('hidden');
    // O 1º Turno já fechou hoje: abre no 2º, e o 1º diz que está encerrado.
    const turno = document.getElementById('diario-shift') as HTMLSelectElement;
    expect(turno.value).toBe('2º Turno');
    expect(screen.getByRole('option', { name: '1º Turno — já encerrado' })).toBeInTheDocument();
  });

  it('a área troca as perguntas e o bloco do turno anterior', async () => {
    abrir();
    await userEvent.click(screen.getByRole('tab', { name: /Passagem de turno/ }));
    expect(screen.getByText('Doca limpa')).toBeVisible();
    await userEvent.selectOptions(screen.getByLabelText('Área'), '20');
    expect(screen.queryByText('Doca limpa')).toBeNull();
    expect(screen.getByText('Estoque contado')).toBeVisible();
    expect(document.querySelector('[data-area="area-20"]')).not.toHaveAttribute('hidden');
    expect((document.getElementById('diario-shift') as HTMLSelectElement).value).toBe('Diurno');
  });

  it('linhas de pendência entram e saem; o semáforo escolhe com um toque', async () => {
    abrir(dados({ pendencias: [] }));
    expect(screen.getByText('Nenhuma pendência aberta neste contrato.')).toBeInTheDocument();
    await userEvent.click(screen.getByRole('button', { name: /Nova pendência/ }));
    expect(document.querySelectorAll('.pending-row').length).toBe(1);
    await userEvent.click(document.querySelector('.pending-row button[data-remover]') as HTMLElement);
    expect(document.querySelectorAll('.pending-row').length).toBe(0);
    await userEvent.click(screen.getByRole('button', { name: 'CRÍTICO' }));
    expect(screen.getByRole('button', { name: 'CRÍTICO' })).toHaveClass('sel');
  });

  it('encerra com o corpo da tela antiga e leva ao painel com o recado', async () => {
    const ir = vi.fn();
    vi.spyOn(window, 'location', 'get').mockReturnValue({ ...window.location, assign: ir } as Location);
    abrir(dados({ pendencias: [] }));
    await userEvent.click(screen.getByLabelText('Concluído'));
    await userEvent.type(document.getElementById('diario-observacao')!, 'Tudo certo');
    await userEvent.click(screen.getByRole('button', { name: /Nova ocorrência/ }));
    await userEvent.type(document.querySelector('.o-desc') as HTMLElement, 'Pallet caído');
    await userEvent.click(screen.getByRole('button', { name: 'Encerrar turno' }));
    await waitFor(() => expect(ir).toHaveBeenCalledWith('/novo/passagem-de-turno/?client_id=1'));
    const envio = chamadas.find((c) => c.url === '/passagem-de-turno/api/turnos')!;
    const corpo = JSON.parse(String(envio.init!.body));
    expect(corpo).toMatchObject({
      client_id: 1, configuracao_id: 7, data_turno: '2026-11-01', turno: '2º Turno', finalizar: true,
      observacao: 'Tudo certo', pendencias: [],
      dados: { sit: '', 'atividade:doca': { concluido: true, observacao: '' } },
      ocorrencias: [{ tipo: 'Avaria', referencia: '', descricao: 'Pallet caído', gravidade: 'normal' }],
    });
    expect(corpo.envio_id).toBeTruthy();
    expect(corpo.encerrado_no_aparelho).toBeTruthy();
    expect(JSON.parse(sessionStorage.getItem('fc-aviso')!).texto)
      .toBe('Passagem do 2º Turno de 01/11 encerrada. 1 pendência ficou para o próximo turno.');
  });

  it('sem sinal, guarda na fila do aparelho e diz que ainda não foi enviado', async () => {
    const guardar = vi.fn().mockResolvedValue({ id: 'f1' });
    window.TrinoFila = { novoId: () => 'id1', guardar, enviarAgora: () => {}, ehFalhaDeConexao: () => true };
    vi.spyOn(navigator, 'onLine', 'get').mockReturnValue(false);
    try {
      abrir(dados({ pendencias: [] }));
      await userEvent.click(screen.getByRole('button', { name: 'Salvar rascunho' }));
      await screen.findByText(/Guardado neste aparelho\./);
      expect(guardar.mock.calls[0][0]).toMatchObject({ tipo: 'turno', turno_id: null,
        rotulo: 'Rascunho — Expedição — rotina, 2º Turno de 01/11' });
      expect(chamadas.find((c) => c.url === '/passagem-de-turno/api/turnos')).toBeUndefined();
      // A fila subiu o item: a caixa diz "Enviado" e leva à passagem (tela nova).
      window.dispatchEvent(new CustomEvent('trino-fila:enviado', { detail: { id: 'f1', turno_id: 42 } }));
      await screen.findByText(/Enviado\./);
      expect(screen.getByRole('link', { name: 'Ver a passagem' })).toHaveAttribute('href',
        '/passagem-de-turno/turno/42');
    } finally {
      delete window.TrinoFila;
    }
  });

  // As perguntas são campos da própria tela: a caixa do navegador (prompt,
  // alert) não aparece no aplicativo instalado, e o botão parecia morto.
  const RESOLVER = 'O que foi feito para resolver?';
  const TENTOU = 'O que você tentou? (fica para o próximo turno)';
  const naPendencia = () => chamadas.filter((c) => c.url.includes('/api/pendencias/31/'));
  const quadro = () => within(screen.getByTestId('pergunta'));
  const recusa = (error: string) => vi.mocked(globalThis.fetch).mockImplementationOnce(async (url, init) => {
    chamadas.push({ url: String(url), init });
    return new Response(JSON.stringify({ error }), { status: 409 });
  });

  it('resolver a última pendência leva à aba da passagem', async () => {
    const caixas = [vi.spyOn(window, 'prompt'), vi.spyOn(window, 'alert'), vi.spyOn(window, 'confirm')];
    abrir();
    await userEvent.click(screen.getByRole('button', { name: 'Resolver' }));
    expect(screen.getByRole('textbox', { name: RESOLVER })).toHaveFocus();
    expect(naPendencia()).toHaveLength(0);
    await userEvent.click(quadro().getByRole('button', { name: 'Cancelar' }));
    expect(screen.queryByTestId('pergunta')).toBeNull();
    expect(naPendencia()).toHaveLength(0);
    await userEvent.click(screen.getByRole('button', { name: 'Resolver' }));
    await userEvent.click(quadro().getByRole('button', { name: 'Enviar' }));
    expect(quadro().getByRole('alert')).toHaveTextContent('Diga em uma linha o que foi feito.');
    expect(naPendencia()).toHaveLength(0);
    await userEvent.type(screen.getByRole('textbox', { name: RESOLVER }), 'Liguei e resolvi');
    await userEvent.click(quadro().getByRole('button', { name: 'Enviar' }));
    await waitFor(() => expect(screen.getByRole('tab', { name: /Passagem de turno/ })).toHaveClass('ativa'));
    expect(naPendencia()).toHaveLength(1);
    expect(naPendencia()[0].url).toBe('/passagem-de-turno/api/pendencias/31/resolver');
    expect(JSON.parse(String(naPendencia()[0].init!.body))).toEqual({ resolucao: 'Liguei e resolvi',
      data_turno: '2026-11-01', turno: '2º Turno', configuracao_id: 7 });
    expect(screen.getByText('Todas as pendências recebidas foram baixadas.')).toBeInTheDocument();
    caixas.forEach((c) => expect(c).not.toHaveBeenCalled());
  });

  it('"Continua" mostra na hora o que se tentou, com o nome de quem tentou', async () => {
    abrir();
    await userEvent.click(screen.getByRole('button', { name: 'Continua' }));
    expect(naPendencia()).toHaveLength(0);
    await userEvent.keyboard('{Escape}');
    expect(screen.queryByTestId('pergunta')).toBeNull();
    expect(naPendencia()).toHaveLength(0);
    await userEvent.click(screen.getByRole('button', { name: 'Continua' }));
    await userEvent.type(screen.getByRole('textbox', { name: TENTOU }), 'Liguei para o CD{Enter}');
    await screen.findByText('Liguei para o CD');
    expect(screen.getByText('— Ana Souza, agora')).toBeInTheDocument();
    expect(screen.queryByTestId('pergunta')).toBeNull();
    expect(naPendencia()).toHaveLength(1);
    expect(naPendencia()[0].url).toBe('/passagem-de-turno/api/pendencias/31/nota');
  });

  it('a recusa e a falta de rede na pendência aparecem no cartão, sem apagar o texto', async () => {
    abrir();
    await userEvent.click(screen.getByRole('button', { name: 'Resolver' }));
    await userEvent.type(screen.getByRole('textbox', { name: RESOLVER }), 'Feito');
    recusa('Essa pendência já foi resolvida.');
    await userEvent.click(quadro().getByRole('button', { name: 'Enviar' }));
    expect(await quadro().findByRole('alert')).toHaveTextContent('Essa pendência já foi resolvida.');
    expect(screen.getByRole('textbox', { name: RESOLVER })).toHaveValue('Feito');
    expect(document.getElementById('pendencia-31')).not.toBeNull();
    vi.mocked(globalThis.fetch).mockRejectedValueOnce(new TypeError('sem rede'));
    await userEvent.click(quadro().getByRole('button', { name: 'Enviar' }));
    await waitFor(() => expect(quadro().getByRole('alert')).toHaveTextContent('Falha de rede.'));
    expect(screen.getByRole('textbox', { name: RESOLVER })).toHaveValue('Feito');
    // "Continua" abre a outra pergunta, limpa.
    await userEvent.click(screen.getByRole('button', { name: 'Continua' }));
    expect(screen.getByRole('textbox', { name: TENTOU })).toHaveValue('');
    expect(quadro().queryByRole('alert')).toBeNull();
    recusa('Essa pendência já foi resolvida.');
    await userEvent.type(screen.getByRole('textbox', { name: TENTOU }), 'Liguei{Enter}');
    expect(await quadro().findByRole('alert')).toHaveTextContent('Essa pendência já foi resolvida.');
  });

  function comTarefa(aoResponder: () => Response = () => new Response('{}', { status: 200 })) {
    vi.mocked(globalThis.fetch).mockImplementation(async (url, init) => {
      chamadas.push({ url: String(url), init });
      if (String(url).endsWith('/responder')) return aoResponder();
      return new Response(JSON.stringify({ tarefas: [{ id: 5, titulo: 'Conferir a câmara', forma_resposta: 'numero',
        status: 'pendente', descricao: '' }] }), { status: 200 });
    });
    abrir(dados({ pendencias: [] }));
    return screen.findByText('Conferir a câmara');
  }
  const respostas = () => chamadas.filter((c) => c.url.endsWith('/tarefas-turno/5/responder'));
  const PORQUE = 'Por que não foi possível fazer?';

  it('"Fiz" sem resposta avisa no cartão e não envia; com resposta envia uma vez', async () => {
    const caixa = vi.spyOn(window, 'alert');
    await comTarefa();
    await userEvent.click(screen.getByRole('button', { name: 'Fiz' }));
    expect(screen.getByRole('alert')).toHaveTextContent('Responda antes de marcar como feita.');
    expect(respostas()).toHaveLength(0);
    await userEvent.type(screen.getByPlaceholderText('responda com o número'), '4');
    await userEvent.click(screen.getByRole('button', { name: 'Fiz' }));
    await waitFor(() => expect(respostas()).toHaveLength(1));
    expect(JSON.parse(String(respostas()[0].init!.body))).toEqual({ resposta: '4', virou_pendencia: false });
    expect(caixa).not.toHaveBeenCalled();
  });

  it('"Não deu" pede o motivo na tela: cancelar não envia, enviar vai uma vez', async () => {
    const caixa = vi.spyOn(window, 'prompt');
    await comTarefa();
    const naoDeu = screen.getByRole('button', { name: /Não deu/ });
    await userEvent.click(naoDeu);
    expect(screen.getByRole('textbox', { name: PORQUE })).toHaveFocus();
    expect(respostas()).toHaveLength(0);
    await userEvent.click(quadro().getByRole('button', { name: 'Cancelar' }));
    expect(screen.queryByTestId('pergunta')).toBeNull();
    expect(respostas()).toHaveLength(0);
    await userEvent.click(naoDeu);
    await userEvent.click(quadro().getByRole('button', { name: 'Enviar' }));
    expect(quadro().getByRole('alert')).toHaveTextContent('Diga em uma linha por que não foi possível fazer.');
    expect(respostas()).toHaveLength(0);
    await userEvent.type(screen.getByRole('textbox', { name: PORQUE }), 'Câmara trancada');
    await userEvent.click(quadro().getByRole('button', { name: 'Enviar' }));
    await waitFor(() => expect(respostas()).toHaveLength(1));
    expect(JSON.parse(String(respostas()[0].init!.body))).toEqual({ resposta: 'Câmara trancada', virou_pendencia: true });
    expect(caixa).not.toHaveBeenCalled();
  });

  it('a recusa e a falta de rede na tarefa aparecem no cartão', async () => {
    let semRede = false;
    await comTarefa(() => {
      if (semRede) throw new TypeError('sem rede');
      return new Response('{"error": "Essa tarefa já foi respondida."}', { status: 409 });
    });
    await userEvent.type(screen.getByPlaceholderText('responda com o número'), '4');
    await userEvent.click(screen.getByRole('button', { name: 'Fiz' }));
    expect(await screen.findByRole('alert')).toHaveTextContent('Essa tarefa já foi respondida.');
    expect(screen.getByPlaceholderText('responda com o número')).toHaveValue('4');
    expect(screen.getByRole('button', { name: 'Fiz' })).toBeEnabled();
    await userEvent.click(screen.getByRole('button', { name: /Não deu/ }));
    semRede = true;
    await userEvent.type(screen.getByRole('textbox', { name: PORQUE }), 'Trancada{Enter}');
    await waitFor(() => expect(quadro().getByRole('alert')).toHaveTextContent('Falha de rede.'));
    expect(screen.getByRole('textbox', { name: PORQUE })).toHaveValue('Trancada');
  });

  it('a tarefa da gestão aparece antes das perguntas e pede confirmação ao encerrar', async () => {
    vi.mocked(globalThis.fetch).mockImplementation(async (url, init) => {
      chamadas.push({ url: String(url), init });
      return new Response(JSON.stringify({ tarefas: [{ id: 5, titulo: 'Conferir a câmara', forma_resposta: 'numero',
        status: 'pendente', descricao: '' }] }), { status: 200 });
    });
    // A pergunta é um quadro da própria tela (teste 360-2): a caixa do
    // navegador não aparece em todo aparelho.
    const caixaDoNavegador = vi.spyOn(window, 'confirm');
    abrir(dados({ pendencias: [] }));
    await screen.findByText('Conferir a câmara');
    expect(chamadas[0].url).toBe('/passagem-de-turno/api/tarefas-turno?client_id=1&configuracao_id=7' +
      '&data_turno=2026-11-01&turno=2%C2%BA%20Turno');
    await userEvent.click(screen.getByRole('button', { name: 'Encerrar turno' }));
    const pergunta = screen.getByRole('alertdialog', { name: 'Confirmação' });
    expect(pergunta).toHaveTextContent(/^Há 1 tarefa da gestão sem resposta/);
    await userEvent.click(within(pergunta).getByRole('button', { name: 'Cancelar' }));
    expect(screen.queryByRole('alertdialog')).toBeNull();
    expect(chamadas.some((c) => c.url === '/passagem-de-turno/api/turnos')).toBe(false);
    await userEvent.click(screen.getByRole('button', { name: 'Encerrar turno' }));
    await userEvent.click(screen.getByRole('button', { name: 'Sim, encerrar assim' }));
    await waitFor(() => expect(chamadas.some((c) => c.url === '/passagem-de-turno/api/turnos')).toBe(true));
    expect(caixaDoNavegador).not.toHaveBeenCalled();
  });

  it('sem turno no modelo: os botões ficam bloqueados e a tela diz por quê', () => {
    abrir(dados({ pendencias: [], configs: [modelo(7, 10, 'Expedição — rotina', [], [])],
      areas: [{ id: 10, nome: 'Expedição' }], encerrados: {} }));
    const bloqueio = screen.getByTestId('passagem-bloqueio');
    expect(bloqueio).toHaveTextContent('Não dá para salvar nem encerrar ainda.');
    expect(bloqueio).toHaveTextContent('Falta o turno.');
    expect(screen.getByRole('button', { name: 'Salvar rascunho' })).toBeDisabled();
    expect(screen.getByRole('button', { name: 'Encerrar turno' })).toBeDisabled();
  });

  it('local sem modelo: quem pode configurar cria o modelo padrão com um toque (teste de estresse)', async () => {
    const semModelo = { pendencias: [], configs: [], areas: [], encerrados: {}, anteriores: [], anterior_inicial: '' };
    // Quem não configura continua com o recado de sempre, sem botão.
    const { unmount } = abrir(dados(semModelo));
    expect(screen.getByTestId('passagem-bloqueio')).toHaveTextContent('peça ao gestor da operação ou ao administrador');
    expect(screen.queryByTestId('criar-modelo-padrao')).toBeNull();
    unmount();
    // Quem configura: o botão direto e o link de Configurar, na própria tela.
    const recarregar = vi.fn();
    vi.stubGlobal('location', { ...window.location, reload: recarregar });
    abrir(dados({ ...semModelo, pode_configurar: true, links: { ...dados().links,
      configurar: '/novo/passagem-de-turno/configuracao?client_id=1' } }));
    const bloqueio = screen.getByTestId('passagem-bloqueio');
    expect(bloqueio).toHaveTextContent('Esta operação ainda não tem um modelo de passagem. Crie agora o modelo padrão');
    expect(within(bloqueio).getByRole('link', { name: /Configurar a passagem/ }))
      .toHaveAttribute('href', '/novo/passagem-de-turno/configuracao?client_id=1');
    await userEvent.click(screen.getByTestId('criar-modelo-padrao'));
    await waitFor(() => expect(recarregar).toHaveBeenCalled());
    const envio = chamadas.find((c) => c.url === '/passagem-de-turno/api/modelo-padrao')!;
    expect(envio.init!.method).toBe('POST');
    expect(JSON.parse(String(envio.init!.body))).toEqual({ client_id: 1 });
    vi.unstubAllGlobals();
  });

  it('o modelo padrão recusado (existe e está desativado): o recado aparece junto do botão', async () => {
    vi.spyOn(globalThis, 'fetch').mockImplementation(async () => new Response(
      JSON.stringify({ error: 'O modelo padrão já existe nesta operação, mas está desativado.' }), { status: 409 }));
    abrir(dados({ pendencias: [], configs: [], areas: [], encerrados: {}, anteriores: [], anterior_inicial: '',
      pode_configurar: true }));
    await userEvent.click(screen.getByTestId('criar-modelo-padrao'));
    expect(await screen.findByTestId('erro-modelo-padrao')).toHaveTextContent('está desativado');
    expect(screen.getByTestId('criar-modelo-padrao')).toBeEnabled();
  });

  it('o rascunho salvo volta para a tela, com o aviso', async () => {
    abrir(dados({ pendencias: [], rascunhos: [{ id: 90, configuracao_id: 7, data_turno: '2026-11-01',
      turno: '2º Turno', dados: { sit: 'CRÍTICO' }, observacao: 'Doca 3 parada', salvo_em: '01/11 às 14:10',
      pendencias: 1, ocorrencias: 0 }] }));
    const aviso = await screen.findByTestId('rascunho-recuperado');
    expect(aviso).toHaveTextContent('Rascunho recuperado.');
    expect(aviso).toHaveTextContent('em 01/11 às 14:10');
    expect(aviso).toHaveTextContent('1 pendência(s) e 0 ocorrência(s)');
    expect(document.getElementById('diario-observacao')).toHaveValue('Doca 3 parada');
  });
});
