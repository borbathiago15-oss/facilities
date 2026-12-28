import { render, screen, waitFor, within } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { MemoryRouter } from 'react-router';
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import { Configuracao } from './Configuracao';
import type { DadosDaConfiguracao, Modelo } from './tipos';

const MODELO: Modelo = {
  id: 7, client_id: 1, nome: 'Expedição — rotina', area_id: 10, descricao: 'Do turno',
  turnos: [{ nome: '1º Turno' }], campos: [], atividades: [],
  perguntas: [{ nome: 'Doca limpa', codigo: 'doca', tipo: 'sim_nao', obrigatorio: true },
    { nome: 'Situação', codigo: 'sit', tipo: 'escolha', obrigatorio: false, opcoes: ['Normal', 'Crítico'] }],
  tipos_ocorrencia: [{ nome: 'Avaria' }], ativo: true,
};

function dados(extra: Partial<DadosDaConfiguracao> = {}): DadosDaConfiguracao {
  return {
    clients: [{ id: 1, nome: 'GL Armazém 1' }], client_id: 1, configs: [MODELO],
    areas: [{ id: 10, nome: 'Expedição', ativo: true, modelos: 1 }, { id: 11, nome: 'Velha', ativo: false, modelos: 0 }],
    usos: { 7: 3 }, editar: null,
    modelos_prontos: [{ chave: 'limpeza', area: 'Limpeza e conservação', turnos: ['Diurno', 'Noturno'] }],
    recados: [],
    links: { painel: '/novo/passagem-de-turno/?client_id=1', aqui: '/novo/passagem-de-turno/configuracao',
      modelos_prontos: '/passagem-de-turno/modelos-prontos' },
    ...extra,
  };
}

let chamadas: { url: string; init?: RequestInit }[] = [];
let ir: ReturnType<typeof vi.fn>;
let recarregar: ReturnType<typeof vi.fn>;
let caixas: ReturnType<typeof vi.spyOn>[] = [];
beforeEach(() => {
  chamadas = [];
  ir = vi.fn();
  recarregar = vi.fn();
  // Nenhuma tela daqui usa caixa do navegador: no aplicativo instalado ela
  // não aparece, e o botão parecia morto.
  caixas = [vi.spyOn(window, 'alert'), vi.spyOn(window, 'confirm'), vi.spyOn(window, 'prompt')];
  vi.spyOn(window, 'location', 'get').mockReturnValue({ ...window.location, assign: ir, reload: recarregar } as Location);
  vi.spyOn(globalThis, 'fetch').mockImplementation(async (url, init) => {
    chamadas.push({ url: String(url), init });
    return new Response('{"id": 7, "nome": "Expedição — rotina"}', { status: 200 });
  });
});
afterEach(() => {
  caixas.forEach((c) => expect(c).not.toHaveBeenCalled());
  vi.restoreAllMocks();
  sessionStorage.clear();
});

const recusa = (error: string) => vi.mocked(globalThis.fetch).mockImplementationOnce(async (url, init) => {
  chamadas.push({ url: String(url), init });
  return new Response(JSON.stringify({ error }), { status: 409 });
});
const semRede = () => vi.mocked(globalThis.fetch).mockRejectedValueOnce(new TypeError('sem rede'));

function abrir(d = dados()) {
  return render(<MemoryRouter><Configuracao dados={d} /></MemoryRouter>);
}

describe('configuração dos modelos', () => {
  it('abre o primeiro modelo, com o aviso de uso, e só as áreas ativas', () => {
    abrir();
    expect(screen.getByLabelText('Nome do modelo')).toHaveValue('Expedição — rotina');
    expect(document.getElementById('cfg-aviso-uso')!.textContent).toMatch(/já foi usado em 3 turnos/);
    expect(document.querySelector('.cf-item.ativo-sel')).toHaveAttribute('data-usos', '3');
    expect(screen.getByLabelText('Área')).toHaveValue('10');
    expect(screen.queryByRole('option', { name: 'Velha' })).toBeNull();
    expect(screen.getByText('reativar')).toBeInTheDocument();
    // As opções da escolha só na pergunta de escolha.
    const caixas = document.querySelectorAll<HTMLElement>('.cfg-p-opcoes-caixa');
    expect([...caixas].map((c) => c.hidden)).toEqual([true, false]);
    expect(document.getElementById('cfg-prontos')).not.toHaveAttribute('open');
  });

  it('salvar sem mexer devolve o modelo igual e volta com o recado', async () => {
    abrir();
    await userEvent.click(screen.getByRole('button', { name: 'Salvar modelo' }));
    await waitFor(() => expect(ir).toHaveBeenCalledWith('/novo/passagem-de-turno/configuracao?client_id=1&editar=7'));
    expect(chamadas[0].url).toBe('/passagem-de-turno/api/configuracoes/7');
    expect(chamadas[0].init!.method).toBe('PUT');
    expect(JSON.parse(String(chamadas[0].init!.body))).toEqual({
      client_id: 1, nome: 'Expedição — rotina', area_id: 10, descricao: 'Do turno', ativo: true,
      turnos: [{ nome: '1º Turno' }],
      perguntas: [{ nome: 'Doca limpa', codigo: 'doca', tipo: 'sim_nao', obrigatorio: true },
        { nome: 'Situação', codigo: 'sit', tipo: 'escolha', obrigatorio: false, opcoes: ['Normal', 'Crítico'] }],
      tipos_ocorrencia: [{ nome: 'Avaria' }],
    });
    expect(JSON.parse(sessionStorage.getItem('fc-aviso')!).texto).toMatch(/^Modelo "Expedição — rotina" salvo\./);
  });

  it('novo modelo: turno, pergunta movida e POST', async () => {
    abrir();
    await userEvent.click(screen.getByRole('button', { name: /Novo$/ }));
    expect(document.getElementById('cfg-editando')!.textContent).toBe('Novo modelo — ainda não salvo.');
    await userEvent.type(screen.getByLabelText('Nome do modelo'), 'Portaria');
    await userEvent.click(screen.getByRole('button', { name: 'Adicionar turno' }));
    await userEvent.type(document.querySelector('.cfg-shift') as HTMLElement, 'Diurno');
    await userEvent.click(screen.getByRole('button', { name: 'Adicionar pergunta' }));
    await userEvent.click(screen.getByRole('button', { name: 'Adicionar pergunta' }));
    const nomes = document.querySelectorAll<HTMLInputElement>('.cfg-p-nome');
    await userEvent.type(nomes[0], 'Portão fechado?');
    await userEvent.type(nomes[1], 'Rondas feitas');
    await userEvent.click(screen.getAllByRole('button', { name: 'Subir' })[1]);
    await userEvent.click(screen.getByRole('button', { name: 'Salvar modelo' }));
    await waitFor(() => expect(chamadas).toHaveLength(1));
    expect(chamadas[0].url).toBe('/passagem-de-turno/api/configuracoes');
    expect(chamadas[0].init!.method).toBe('POST');
    const corpo = JSON.parse(String(chamadas[0].init!.body));
    expect(corpo.area_id).toBe(10);
    expect(corpo.turnos).toEqual([{ nome: 'Diurno' }]);
    expect(corpo.perguntas.map((p: { codigo: string }) => p.codigo)).toEqual(['rondas_feitas', 'portao_fechado']);
  });

  it('escolha sem opção não salva', async () => {
    abrir();
    await userEvent.clear(document.querySelectorAll<HTMLTextAreaElement>('.cfg-p-opcoes')[1]);
    await userEvent.click(screen.getByRole('button', { name: 'Salvar modelo' }));
    expect(screen.getByRole('alert')).toHaveTextContent(/"Situação" é de escolha, mas está sem opções/);
    expect(chamadas).toHaveLength(0);
  });

  it('o modelo que não salvou diz o motivo junto do botão e guarda o que foi escrito', async () => {
    abrir();
    await userEvent.clear(screen.getByLabelText('Nome do modelo'));
    await userEvent.click(screen.getByRole('button', { name: 'Salvar modelo' }));
    expect(screen.getByRole('alert')).toHaveTextContent('Informe o nome do modelo.');
    expect(chamadas).toHaveLength(0);
    await userEvent.type(screen.getByLabelText('Nome do modelo'), 'Portaria');
    recusa('Já existe um modelo com esse nome.');
    await userEvent.click(screen.getByRole('button', { name: 'Salvar modelo' }));
    await waitFor(() => expect(screen.getByRole('alert')).toHaveTextContent('Já existe um modelo com esse nome.'));
    expect(screen.getByLabelText('Nome do modelo')).toHaveValue('Portaria');
    semRede();
    await userEvent.click(screen.getByRole('button', { name: 'Salvar modelo' }));
    await waitFor(() => expect(screen.getByRole('alert')).toHaveTextContent('Sem conexão: o modelo não foi salvo.'));
    expect(screen.getByRole('button', { name: 'Salvar modelo' })).toBeEnabled();
    expect(ir).not.toHaveBeenCalled();
  });

  it('contrato sem modelo abre os prontos; o recado do servidor aparece', () => {
    abrir(dados({ configs: [], recados: [{ tipo: 'info', texto: 'Esses modelos já existiam neste contrato — nada foi duplicado.' }] }));
    expect(document.getElementById('cfg-prontos')).toHaveAttribute('open');
    expect(screen.getByRole('alert')).toHaveTextContent('nada foi duplicado');
    expect(screen.getByText('Nenhum modelo cadastrado.', { exact: false })).toBeInTheDocument();
  });

  it('criar modelos prontos usa o formulário de sempre', async () => {
    abrir();
    await userEvent.click(screen.getByLabelText(/Limpeza e conservação/));
    await userEvent.click(screen.getByRole('button', { name: 'Criar modelos' }));
    await waitFor(() => expect(chamadas).toHaveLength(1));
    expect(chamadas[0].url).toBe('/passagem-de-turno/modelos-prontos');
    const corpo = chamadas[0].init!.body as FormData;
    expect(corpo.get('client_id')).toBe('1');
    expect(corpo.getAll('servico')).toEqual(['limpeza']);
  });
});

describe('as áreas do contrato, com as perguntas na própria tela', () => {
  const NOVA = 'Nome da área (ex.: Limpeza, Portaria, Manutenção predial):';
  const NOVO_NOME = 'Novo nome da área:';
  const quadro = () => within(screen.getByTestId('pergunta'));
  const linha = (nome: string) => within(screen.getByText(nome, { selector: '.ar-nome' }).closest<HTMLElement>('.ar-item')!);
  const corpo = () => JSON.parse(String(chamadas[0].init!.body));

  it('nova área: cancelar não cria, enviar cria uma vez', async () => {
    abrir();
    await userEvent.click(screen.getByRole('button', { name: /Nova área/ }));
    expect(screen.getByRole('textbox', { name: NOVA })).toHaveFocus();
    expect(chamadas).toHaveLength(0);
    await userEvent.click(quadro().getByRole('button', { name: 'Cancelar' }));
    expect(screen.queryByTestId('pergunta')).toBeNull();
    expect(chamadas).toHaveLength(0);
    await userEvent.click(screen.getByRole('button', { name: /Nova área/ }));
    await userEvent.click(quadro().getByRole('button', { name: 'Enviar' }));
    expect(quadro().getByRole('alert')).toHaveTextContent('Escreva o nome da área.');
    expect(chamadas).toHaveLength(0);
    await userEvent.type(screen.getByRole('textbox', { name: NOVA }), 'Portaria{Enter}');
    await waitFor(() => expect(recarregar).toHaveBeenCalled());
    expect(chamadas).toHaveLength(1);
    expect(chamadas[0].url).toBe('/passagem-de-turno/api/areas');
    expect(chamadas[0].init!.method).toBe('POST');
    expect(corpo()).toEqual({ client_id: 1, nome: 'Portaria' });
  });

  it('nova área recusada ou sem rede: o motivo fica no campo, com o nome digitado', async () => {
    abrir();
    await userEvent.click(screen.getByRole('button', { name: /Nova área/ }));
    recusa('Já existe uma área com esse nome.');
    await userEvent.type(screen.getByRole('textbox', { name: NOVA }), 'Expedição{Enter}');
    expect(await quadro().findByRole('alert')).toHaveTextContent('Já existe uma área com esse nome.');
    expect(screen.getByRole('textbox', { name: NOVA })).toHaveValue('Expedição');
    semRede();
    await userEvent.click(quadro().getByRole('button', { name: 'Enviar' }));
    await waitFor(() => expect(quadro().getByRole('alert')).toHaveTextContent('a área não foi salva'));
    expect(recarregar).not.toHaveBeenCalled();
  });

  it('renomear: abre com o nome atual; o mesmo nome e o cancelar não enviam', async () => {
    abrir();
    await userEvent.click(linha('Expedição').getByRole('button', { name: 'renomear' }));
    const campo = screen.getByRole('textbox', { name: NOVO_NOME });
    expect(campo).toHaveValue('Expedição');
    await userEvent.click(quadro().getByRole('button', { name: 'Enviar' }));
    expect(quadro().getByRole('alert')).toHaveTextContent('Este já é o nome da área.');
    expect(chamadas).toHaveLength(0);
    await userEvent.click(quadro().getByRole('button', { name: 'Cancelar' }));
    expect(chamadas).toHaveLength(0);
    await userEvent.click(linha('Expedição').getByRole('button', { name: 'renomear' }));
    await userEvent.clear(screen.getByRole('textbox', { name: NOVO_NOME }));
    recusa('Já existe uma área com esse nome.');
    await userEvent.type(screen.getByRole('textbox', { name: NOVO_NOME }), 'Doca{Enter}');
    expect(await quadro().findByRole('alert')).toHaveTextContent('Já existe uma área com esse nome.');
    expect(screen.getByRole('textbox', { name: NOVO_NOME })).toHaveValue('Doca');
    chamadas = [];
    await userEvent.click(quadro().getByRole('button', { name: 'Enviar' }));
    await waitFor(() => expect(recarregar).toHaveBeenCalled());
    expect(chamadas).toHaveLength(1);
    expect(chamadas[0].url).toBe('/passagem-de-turno/api/areas/10');
    expect(chamadas[0].init!.method).toBe('PUT');
    expect(corpo()).toEqual({ nome: 'Doca' });
  });

  it('desativar uma área com modelo só vale no "Sim"', async () => {
    abrir();
    const desativar = linha('Expedição').getByRole('button', { name: 'desativar' });
    await userEvent.click(desativar);
    const pergunta = screen.getByRole('alertdialog', { name: 'Confirmação' });
    expect(pergunta).toHaveTextContent('A área "Expedição" ampara 1 modelo');
    expect(desativar).toBeDisabled();
    expect(chamadas).toHaveLength(0);
    await userEvent.click(within(pergunta).getByRole('button', { name: 'Cancelar' }));
    expect(screen.queryByRole('alertdialog')).toBeNull();
    expect(chamadas).toHaveLength(0);
    await userEvent.click(desativar);
    await userEvent.click(screen.getByRole('button', { name: 'Sim, desativar' }));
    await waitFor(() => expect(recarregar).toHaveBeenCalled());
    expect(chamadas).toHaveLength(1);
    expect(chamadas[0].url).toBe('/passagem-de-turno/api/areas/10');
    expect(corpo()).toEqual({ ativo: false });
  });

  it('a falha ao desativar ou reativar aparece embaixo da área', async () => {
    abrir();
    await userEvent.click(linha('Expedição').getByRole('button', { name: 'desativar' }));
    recusa('Você não pode mudar esta área.');
    await userEvent.click(screen.getByRole('button', { name: 'Sim, desativar' }));
    expect(await screen.findByRole('alert')).toHaveTextContent('Você não pode mudar esta área.');
    expect(screen.queryByRole('alertdialog')).toBeNull();
    // Reativar não perguntava e continua não perguntando.
    semRede();
    await userEvent.click(linha('Velha').getByRole('button', { name: 'reativar' }));
    await waitFor(() => expect(screen.getByRole('alert')).toHaveTextContent('a área não foi salva'));
    expect(screen.queryByRole('alertdialog')).toBeNull();
    expect(recarregar).not.toHaveBeenCalled();
  });

  it('os modelos prontos que não foram criados avisam ali, com a caixa ainda marcada', async () => {
    abrir();
    await userEvent.click(screen.getByLabelText(/Limpeza e conservação/));
    recusa('Escolha ao menos um serviço.');
    await userEvent.click(screen.getByRole('button', { name: 'Criar modelos' }));
    expect(await screen.findByRole('alert')).toHaveTextContent('Escolha ao menos um serviço.');
    expect(screen.getByLabelText(/Limpeza e conservação/)).toBeChecked();
    semRede();
    await userEvent.click(screen.getByRole('button', { name: 'Criar modelos' }));
    await waitFor(() => expect(screen.getByRole('alert')).toHaveTextContent('os modelos não foram criados'));
    expect(screen.getByRole('button', { name: 'Criar modelos' })).toBeEnabled();
  });
});
