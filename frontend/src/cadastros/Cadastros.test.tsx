import { render, screen, waitFor, within } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { MemoryRouter, Route, Routes, useLocation } from 'react-router';
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import { Estados, Trilha } from './Cadastros';
import { Centro, Rota as RotaSimples } from './Centros';
import { DesenhoDoQr, Etiquetas } from './Etiquetas';
import { Local } from './Local';
import { Convites, Equipe, NovoContrato } from './NovoContrato';
import type { DadosDaEquipe, DadosDaRota, DadosDasEtiquetas, DadosDoCentro, DadosDoLocal, DadosDoNovoContrato } from './tipos';

let chamadas: { url: string; init?: RequestInit }[] = [];
let resposta: { status: number; corpo: unknown };
beforeEach(() => {
  chamadas = [];
  resposta = { status: 200, corpo: { recados: [{ tipo: 'success', texto: 'Bahia desativado.' }], destino: '/novo/cadastros/estados' } };
  vi.spyOn(window, 'scrollTo').mockImplementation(() => {});
  vi.spyOn(globalThis, 'fetch').mockImplementation(async (url, init) => {
    chamadas.push({ url: String(url), init });
    return new Response(JSON.stringify(resposta.corpo), { status: resposta.status });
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

describe('o envio dos formulários', () => {
  it('leva o formulário de sempre ao mesmo caminho da API e volta com o recado', async () => {
    abrir(<Estados dados={{ estados: [{ id: 5, nome: 'Bahia', sigla: 'BA', ativo: true }] }} />, '/cadastros/estados');
    await userEvent.click(screen.getByRole('button', { name: 'Desativar' }));
    await waitFor(() => expect(chamadas).toHaveLength(1));
    expect(chamadas[0].url).toBe('/api/v1/cadastros/estados/5/ativo');
    const corpo = chamadas[0].init!.body as FormData;
    expect(corpo.get('ativo')).toBe('0');
    expect(screen.getByTestId('onde')).toHaveTextContent('/cadastros/estados');
  });

  it('sem sinal, diz o que houve na própria tela', async () => {
    vi.mocked(globalThis.fetch).mockRejectedValueOnce(new TypeError('offline'));
    abrir(<Estados dados={{ estados: [{ id: 5, nome: 'Bahia', sigla: 'BA', ativo: false }] }} />);
    await userEvent.click(screen.getByRole('button', { name: 'Ativar' }));
    expect(await screen.findByRole('alert')).toHaveTextContent('Sem conexão com o servidor');
  });
});

function local(extra: Partial<DadosDoLocal> = {}): DadosDoLocal {
  return {
    local: { id: 1, nome: 'CD 1', cliente: 'Grupo GL', estado: 'Bahia', subcentro: 'GL-01' },
    setores: [{ id: 2, nome: 'Administrativo', ativo: true, ambientes: [{
      id: 3, nome: 'Copa', descricao: '', ativo: true,
      pontos: [{ id: 4, nome: 'Pia', descricao: '', ativo: true, equipamento_id: null, equipamento: null,
        codigo: 'abc123def456', link_publico: 'https://facilities.exemplo/q/abc123def456',
        etiqueta: '/cadastros/locais/1/etiquetas.pdf?ponto=4',
        etiqueta_previa: '/novo/cadastros/locais/1/etiquetas?ponto=4' },
      { id: 5, nome: 'Velho', descricao: '', ativo: false, equipamento_id: null, equipamento: null,
        codigo: 'zzz999', link_publico: 'https://facilities.exemplo/q/zzz999',
        etiqueta: '/cadastros/locais/1/etiquetas.pdf?ponto=5',
        etiqueta_previa: '/novo/cadastros/locais/1/etiquetas?ponto=5' }],
      equipamentos: [],
    }] }],
    todos_setores: [{ id: 2, nome: 'Administrativo', ambientes: [{ id: 3, nome: 'Copa' }] }],
    com_inativos: false, pode_alterar: true,
    links: { etiquetas: '/cadastros/locais/1/etiquetas.pdf',
      etiquetas_previa: '/novo/cadastros/locais/1/etiquetas' },
    ...extra,
  };
}

describe('as etiquetas de QR do local (teste 360-2)', () => {
  function etiquetas(extra: Partial<DadosDasEtiquetas> = {}): DadosDasEtiquetas {
    return {
      local: { id: 1, nome: 'CD 1' }, cliente: 'Grupo GL', contrato: 'Armazenagem', so_alguns: false,
      textos: { linhas: [{ rotulo: 'Cliente:', valor: 'Grupo GL' }, { rotulo: 'Contrato:', valor: 'Armazenagem' },
        { rotulo: 'Operação:', valor: 'CD 1' }],
      faixa_da_entrada: 'ENTRADA DO LOCAL — leia ao chegar',
      rodape: 'Viu um problema aqui? Aponte a câmera do celular para o QR.' },
      etiquetas: [{ id: 4, nome: 'Pia', ambiente: 'Copa', setor: 'Administrativo', onde: 'Administrativo · Copa',
        codigo: 'abc123def456', numero: 7, entrada: false, link_publico: 'https://facilities.exemplo/q/abc123def456', qr: ['101', '010', '111'] }],
      links: { abrir: '/cadastros/locais/1/etiquetas.pdf', baixar: '/cadastros/locais/1/etiquetas.pdf?baixar=1',
        todas: '/novo/cadastros/locais/1/etiquetas', local: '/novo/cadastros/locais/1' },
      ...extra,
    };
  }

  it('mostra a prévia de cada etiqueta e os dois caminhos do PDF', () => {
    abrir(<Etiquetas dados={etiquetas()} />);
    const previa = screen.getByRole('article', { name: 'Etiqueta de Pia' });
    expect(previa).toHaveTextContent('QR 007');
    expect(previa).toHaveTextContent('Administrativo · Copa');
    // De quem é e onde fica, por extenso — como no PDF (teste de estresse).
    expect(previa).toHaveTextContent('Cliente: Grupo GL');
    expect(previa).toHaveTextContent('Contrato: Armazenagem');
    expect(previa).toHaveTextContent('Operação: CD 1');
    expect(previa).toHaveTextContent('Viu um problema aqui? Aponte a câmera do celular para o QR.');
    expect(previa).not.toHaveTextContent('ENTRADA DO LOCAL');
    expect(previa).toHaveTextContent('abc123def456');
    expect(screen.getByRole('img', { name: 'QR de Pia' })).toBeInTheDocument();
    // Baixar (o caminho que funciona em todo aparelho) e abrir em outra aba.
    expect(screen.getByTestId('baixar-pdf')).toHaveAttribute('href', '/cadastros/locais/1/etiquetas.pdf?baixar=1');
    const abrirPdf = screen.getByTestId('abrir-pdf');
    expect(abrirPdf).toHaveAttribute('href', '/cadastros/locais/1/etiquetas.pdf');
    expect(abrirPdf).toHaveAttribute('target', '_blank');
    expect(screen.getByText(/O arquivo para imprimir \(1 etiqueta\)/)).toBeInTheDocument();
    // O link público do ponto, à vista e com o "Abrir link".
    expect(screen.getByTestId('url-publica-qr')).toHaveTextContent('https://facilities.exemplo/q/abc123def456');
    expect(screen.queryByRole('link', { name: 'Ver todas as etiquetas da operação' })).toBeNull();
  });

  it('de um ponto só, oferece a folha inteira; sem ponto ativo, diz o que fazer', () => {
    const { unmount } = abrir(<Etiquetas dados={etiquetas({ so_alguns: true })} />);
    expect(screen.getByRole('link', { name: 'Ver todas as etiquetas da operação' })).toHaveAttribute('href', '/cadastros/locais/1/etiquetas');
    unmount();
    abrir(<Etiquetas dados={etiquetas({ etiquetas: [] })} />);
    expect(screen.getByRole('alert')).toHaveTextContent('Não há ponto ativo para imprimir.');
    expect(screen.queryByTestId('baixar-pdf')).toBeNull();
  });

  it('o QR da tela tem as mesmas casas do PDF: uma faixa por sequência de casas escuras', () => {
    const { container } = render(<DesenhoDoQr casas={['1101', '0000', '0110']} nome="Pia" />);
    const faixas = [...container.querySelectorAll('rect[fill="#000"]')].map((r) =>
      [r.getAttribute('x'), r.getAttribute('y'), r.getAttribute('width')].join(','));
    // Margem branca de 4 casas: "11" em (4,4), "1" em (7,4), "11" em (5,6).
    expect(faixas).toEqual(['4,4,2', '7,4,1', '5,6,2']);
    expect(container.querySelector('svg')).toHaveAttribute('viewBox', '0 0 11 11');
  });
});

describe('a estrutura do local', () => {
  it('o cabeçalho diz o cliente e o contrato; o contrato com o nome do cliente não se repete', () => {
    const base = local().local;
    const { unmount } = abrir(<Local dados={local({ local: { ...base, contrato: 'Armazenagem' } })} />);
    expect(screen.getByText('Cliente Grupo GL · Contrato Armazenagem · Bahia · subcentro GL-01')).toBeInTheDocument();
    unmount();
    abrir(<Local dados={local({ local: { ...base, contrato: 'grupo gl' } })} />);
    expect(screen.getByText('Cliente Grupo GL · Bahia · subcentro GL-01')).toBeInTheDocument();
  });

  it('esconde os desativados como a antiga, e a diretoria não vê as ações', () => {
    const { unmount } = abrir(<Local dados={local()} />);
    expect(screen.getByText('Pia')).toBeInTheDocument();
    expect(screen.queryByText('Velho')).toBeNull();
    // A etiqueta abre a prévia na tela (de lá se abre ou se baixa o PDF).
    expect(screen.getByRole('link', { name: 'Etiqueta de Pia' })).toHaveAttribute('href', '/cadastros/locais/1/etiquetas?ponto=4');
    expect(screen.getByRole('link', { name: /Imprimir as etiquetas de QR/ })).toHaveAttribute('href', '/cadastros/locais/1/etiquetas');
    unmount();
    abrir(<Local dados={local({ com_inativos: true, pode_alterar: false })} />);
    expect(screen.getByText('Velho')).toBeInTheDocument();
    expect(screen.queryByText('Cadastrar setor')).toBeNull();
    expect(screen.queryByRole('button', { name: 'Desativar' })).toBeNull();
  });

  it('mostra o código da etiqueta e copia o link público do QR, com a confirmação à vista', async () => {
    const usuario = userEvent.setup();
    const copiar = vi.spyOn(navigator.clipboard, 'writeText').mockResolvedValue(undefined);
    abrir(<Local dados={local()} />);
    // O código impresso embaixo do QR: o que a pessoa digita quando a câmera não abre.
    expect(screen.getByText('abc123def456')).toBeInTheDocument();
    // "Abrir link" (a página pública, em outra aba) e o endereço escrito na tela.
    const abrirLink = screen.getByRole('link', { name: 'Abrir o link público do QR de Pia em outra aba' });
    expect(abrirLink).toHaveTextContent('Abrir link');
    // Com ``?publico=1``: quem está logado também vê a página do visitante.
    expect(abrirLink).toHaveAttribute('href', 'https://facilities.exemplo/q/abc123def456?publico=1');
    expect(abrirLink).toHaveAttribute('target', '_blank');
    expect(screen.getByTestId('url-publica-qr')).toHaveTextContent('https://facilities.exemplo/q/abc123def456');
    const botao = screen.getByRole('button', { name: 'Copiar o link público do QR de Pia' });
    expect(botao).toHaveTextContent('Copiar link');
    await usuario.click(botao);
    expect(copiar).toHaveBeenCalledWith('https://facilities.exemplo/q/abc123def456');
    await waitFor(() => expect(botao).toHaveTextContent('Link copiado'));
    expect(screen.getByRole('status')).toHaveTextContent('Link do QR de Pia copiado.');
  });

  it('se o navegador não deixa copiar, mostra o link para copiar à mão', async () => {
    const usuario = userEvent.setup();
    vi.spyOn(navigator.clipboard, 'writeText').mockRejectedValue(new Error('negado'));
    document.execCommand = vi.fn(() => false);
    abrir(<Local dados={local()} />);
    await usuario.click(screen.getByRole('button', { name: 'Copiar o link público do QR de Pia' }));
    expect(await screen.findByDisplayValue('https://facilities.exemplo/q/abc123def456')).toBeInTheDocument();
    expect(screen.getByText(/não deixou copiar/)).toBeInTheDocument();
  });

  it('com os desativados à mostra, o envio leva a volta (inativos=1)', async () => {
    resposta.corpo = { recados: [], destino: '/novo/cadastros/locais/1?inativos=1' };
    abrir(<Local dados={local({ com_inativos: true })} />);
    await userEvent.type(document.getElementById('snovo')!, 'Armazém');
    await userEvent.click(screen.getByRole('button', { name: 'Cadastrar' }));
    await waitFor(() => expect(chamadas).toHaveLength(1));
    expect(chamadas[0].url).toBe('/api/v1/cadastros/locais/1/setor');
    const corpo = chamadas[0].init!.body as FormData;
    expect(corpo.get('nome')).toBe('Armazém');
    expect(corpo.get('inativos')).toBe('1');
    // A navegação vem depois da resposta: esperar por ela, não supor que já veio.
    await waitFor(() => expect(screen.getByTestId('onde')).toHaveTextContent('/cadastros/locais/1?inativos=1'));
  });
});

function equipe(): DadosDaEquipe {
  return {
    local: { id: 9, nome: 'CD 9', cliente_id: 5 },
    perfis: [['pleno', 'Coordenador'], ['encarregado', 'Encarregado'], ['cliente', 'Cliente (portal do cliente)']],
    eu: { nome: 'Gerente', e_admin: false },
    superiores: [], locais: [{ id: 9, nome: 'CD 9' }, { id: 10, nome: 'CD 10' }],
    clientes: [{ id: 5, nome: 'GL' }], convites: [], equipe: [],
    passos: { atual: 4, local: { id: 9, nome: 'CD 9' }, cliente: { id: 5, nome: 'GL' } },
    links: { concluir: '/rotas/locais/9' },
  };
}

describe('a busca das listas longas', () => {
  it('na equipe do passo 4, a partir de oito pessoas', async () => {
    const d = equipe();
    d.equipe = Array.from({ length: 9 }, (_, n) => ({
      id: n + 1, nome: n === 4 ? 'Ana Lúcia' : `Pessoa ${n + 1}`, perfil: 'ASG', locais: [9], locais_nomes: ['CD 9'],
      todos_os_locais: false, pode_alterar: false }));
    abrir(<Equipe dados={d} />);
    await userEvent.type(screen.getByLabelText('Buscar pessoa'), 'ana lucia');
    expect(screen.getByTestId('busca-equipe-achados')).toHaveTextContent('1 de 9 pessoas');
    expect(screen.getByText('Ana Lúcia')).toBeInTheDocument();
    expect(screen.queryByText('Pessoa 1')).not.toBeInTheDocument();
    await userEvent.clear(screen.getByLabelText('Buscar pessoa'));
    await userEvent.type(screen.getByLabelText('Buscar pessoa'), 'zzz');
    expect(screen.getByTestId('busca-sem-resultado')).toBeInTheDocument();
  });

  it('no histórico: por quem fez ou pelo que mudou', async () => {
    abrir(<Trilha dados={{ local: null, entidade: null, entidades: [],
      eventos: Array.from({ length: 8 }, (_, n) => ({
        id: n + 1, entidade: 'Ponto', acao: 'alterou', entidade_id: n + 1, quando: '27/12 10:00',
        autor: n === 2 ? 'Sueli' : 'Gerente', com_antes: true,
        mudancas: [['Nome', 'Pia', n === 5 ? 'Bebedouro' : 'Copa']] as [string, string, string][] })) }} />);
    const campo = screen.getByLabelText('Buscar no histórico');
    await userEvent.type(campo, 'sueli');
    expect(screen.getByTestId('busca-trilha-achados')).toHaveTextContent('1 de 8 alterações');
    await userEvent.clear(campo);
    await userEvent.type(campo, 'bebedouro');
    expect(screen.getByTestId('busca-trilha-achados')).toHaveTextContent('1 de 8 alterações');
    expect(screen.queryByText(/200 alterações mais recentes/)).not.toBeInTheDocument();
  });
});

describe('o convite', () => {
  it('cada função mostra os seus campos; o local do passo já vem marcado', async () => {
    abrir(<Equipe dados={equipe()} />);
    expect(screen.getByLabelText('Função')).toHaveValue('encarregado');
    expect(screen.getByLabelText('Responde a').closest('[data-so-equipe]')).not.toHaveAttribute('hidden');
    expect(screen.getByLabelText('De qual cliente').closest('[data-so-cliente]')).toHaveAttribute('hidden');
    expect(screen.getByLabelText('CD 9')).toBeChecked();
    expect(screen.getByLabelText('CD 10')).not.toBeChecked();
    expect(screen.getByRole('option', { name: 'Você (Gerente)' })).toBeInTheDocument();
    await userEvent.selectOptions(screen.getByLabelText('Função'), 'cliente');
    expect(screen.getByLabelText('De qual cliente').closest('[data-so-cliente]')).not.toHaveAttribute('hidden');
    expect(screen.getByLabelText('Responde a').closest('[data-so-equipe]')).toHaveAttribute('hidden');
  });

  it('ASG é uma função à parte do encarregado, e só o ASG pode responder a um encarregado (teste de estresse)', async () => {
    const d = equipe();
    d.perfis = [['supervisor', 'Supervisor'], ['encarregado', 'Encarregado'], ['asg', 'ASG'], ['tecnico', 'Técnico de manutenção']];
    d.superiores = [
      { id: 3, nome: 'Sueli', perfil: 'Supervisor', papel: 'supervisor' },
      { id: 4, nome: 'Elias', perfil: 'Encarregado', papel: 'encarregado' }];
    abrir(<Equipe dados={d} />);
    const funcao = screen.getByLabelText('Função');
    expect(within(funcao).getByRole('option', { name: 'Encarregado' })).toBeInTheDocument();
    expect(within(funcao).getByRole('option', { name: 'ASG' })).toBeInTheDocument();
    expect(within(funcao).queryByRole('option', { name: 'Encarregado / ASG' })).toBeNull();
    // Encarregado (a função que vem escolhida): o superior é da supervisão para cima.
    const responde = screen.getByLabelText('Responde a');
    expect(within(responde).getByRole('option', { name: 'Sueli — Supervisor' })).toBeInTheDocument();
    expect(within(responde).queryByRole('option', { name: 'Elias — Encarregado' })).toBeNull();
    // ASG: só o nome; com acesso próprio marcado, o encarregado entra na lista.
    await userEvent.selectOptions(funcao, 'asg');
    await userEvent.click(screen.getByLabelText(/Criar acesso próprio/));
    expect(within(responde).getByRole('option', { name: 'Elias — Encarregado' })).toBeInTheDocument();
    await userEvent.selectOptions(funcao, 'tecnico');
    expect(within(responde).queryByRole('option', { name: 'Elias — Encarregado' })).toBeNull();
  });

  it('o encarregado do local já vem escolhido para o ASG, mesmo com o convite pendente (teste de estresse 3)', async () => {
    const d = equipe();
    d.perfis = [['supervisor', 'Supervisor'], ['encarregado', 'Encarregado'], ['asg', 'ASG']];
    d.superiores = [
      { id: 3, nome: 'Sueli', perfil: 'Supervisor', papel: 'supervisor', pendente: false },
      { id: 4, nome: 'Elias', perfil: 'Encarregado', papel: 'encarregado', pendente: true }];
    d.encarregado_do_local = 4;
    abrir(<Equipe dados={d} />);
    const funcao = screen.getByLabelText('Função');
    // ASG com acesso próprio (sem marcar, o cadastro é só o nome).
    await userEvent.selectOptions(funcao, 'asg');
    await userEvent.click(screen.getByLabelText(/Criar acesso próprio/));
    const responde = screen.getByLabelText('Responde a');
    // Outra função: a primeira opção (quem convida), sem a dica.
    await userEvent.selectOptions(funcao, 'encarregado');
    expect(responde).toHaveValue('');
    expect(screen.queryByTestId('responde-ao-encarregado')).toBeNull();
    // ASG: o encarregado do local, com a marca do convite pendente — e dá para trocar.
    await userEvent.selectOptions(funcao, 'asg');
    expect(responde).toHaveValue('4');
    expect(within(responde).getByRole('option', { name: 'Elias — Encarregado (convite pendente)' })).toBeInTheDocument();
    expect(screen.getByTestId('responde-ao-encarregado')).toHaveTextContent('que já veio escolhido (mesmo com o convite dele ainda pendente)');
    await userEvent.selectOptions(responde, '3');
    expect(responde).toHaveValue('3');
    // Voltar para outra função desfaz a escolha automática.
    await userEvent.selectOptions(funcao, 'supervisor');
    expect(responde).toHaveValue('');
  });

  it('sem um encarregado único no local, o ASG não ganha superior escolhido; o aceito vem sem a marca', async () => {
    const d = equipe();
    d.perfis = [['encarregado', 'Encarregado'], ['asg', 'ASG']];
    d.superiores = [{ id: 4, nome: 'Elias', perfil: 'Encarregado', papel: 'encarregado', pendente: false }];
    d.encarregado_do_local = null;
    const { unmount } = abrir(<Equipe dados={d} />);
    await userEvent.selectOptions(screen.getByLabelText('Função'), 'asg');
    await userEvent.click(screen.getByLabelText(/Criar acesso próprio/));
    expect(screen.getByLabelText('Responde a')).toHaveValue('');
    expect(screen.queryByTestId('responde-ao-encarregado')).toBeNull();
    unmount();
    abrir(<Equipe dados={{ ...d, encarregado_do_local: 4 }} />);
    await userEvent.selectOptions(screen.getByLabelText('Função'), 'asg');
    await userEvent.click(screen.getByLabelText(/Criar acesso próprio/));
    expect(screen.getByLabelText('Responde a')).toHaveValue('4');
    expect(screen.getByTestId('responde-ao-encarregado')).not.toHaveTextContent('pendente');
  });

  it('o ASG entra na equipe só com o nome: sem e-mail, sem senha e sem convite', async () => {
    const d = equipe();
    d.perfis = [['encarregado', 'Encarregado'], ['asg', 'ASG']];
    abrir(<Equipe dados={d} />);
    await userEvent.selectOptions(screen.getByLabelText('Função'), 'asg');
    expect(screen.queryByLabelText(/E-mail \(é com ele/)).toBeNull();
    expect(screen.getByLabelText('Responde a')).not.toBeVisible();
    await userEvent.type(screen.getByLabelText('Nome'), 'Joana Prado');
    await userEvent.click(screen.getByRole('button', { name: /Cadastrar na equipe/ }));
    await waitFor(() => expect(screen.getByTestId('onde')).toHaveTextContent('/novo-contrato/9/equipe'));
    const pedido = chamadas.at(-1)!;
    expect(pedido.url).toBe('/api/v1/equipes/locais/9/funcionarios');
    const corpo = pedido.init!.body as FormData;
    expect([corpo.get('nome'), corpo.get('funcao'), corpo.get('email')]).toEqual(['Joana Prado', 'ASG', null]);
  });

  it('a conta de pessoas: o total e, dele, quantas com convite pendente — cada pessoa uma vez (teste de estresse 3)', () => {
    const d = equipe();
    d.equipe = [
      { id: 1, nome: 'Ana', perfil: 'Encarregado', locais: [9], locais_nomes: ['CD 9'], todos_os_locais: false, pendente: false, pode_alterar: false },
      { id: 2, nome: 'Bia', perfil: 'ASG', locais: [9], locais_nomes: ['CD 9'], todos_os_locais: false, pendente: true, pode_alterar: false }];
    d.andamento = { pontos: 3, entrada: true, rotas: 1, equipe: 2, contatos: 0, convites: 1, pessoas: 2 };
    const { unmount } = abrir(<Equipe dados={d} />);
    expect(screen.getByTestId('conta-da-equipe')).toHaveTextContent('Quem já trabalha aqui (2, 1 com convite pendente)');
    unmount();
    // Sem convite pendente, só o total.
    abrir(<Equipe dados={{ ...d, andamento: { ...d.andamento, convites: 0 } }} />);
    expect(screen.getByTestId('conta-da-equipe')).toHaveTextContent('Quem já trabalha aqui (2)');
  });

  it('quem já trabalha aqui: mostra os locais da pessoa e deixa a gestão mudar', async () => {
    resposta.corpo = { recados: [{ tipo: 'success', texto: 'Operações de Rui atualizadas: CD 10, CD 9.' }], destino: '/novo/novo-contrato/9/equipe' };
    const d = equipe();
    d.equipe = [
      { id: 7, nome: 'Rui', perfil: 'Encarregado', locais: [9], locais_nomes: ['CD 9'], todos_os_locais: false, pode_alterar: true },
      { id: 8, nome: 'Gil', perfil: 'Gerente', locais: [9, 10], locais_nomes: ['CD 10', 'CD 9'], todos_os_locais: false, pode_alterar: false }];
    abrir(<Equipe dados={d} />);
    expect(screen.getByText('Operações: CD 9')).toBeInTheDocument();
    expect(screen.getByText('Operações: CD 10, CD 9')).toBeInTheDocument();
    // Só de quem a gestão pode alterar.
    expect(screen.getByText('Alterar as operações de Rui')).toBeInTheDocument();
    expect(screen.queryByText('Alterar as operações de Gil')).toBeNull();
    await userEvent.click(document.getElementById('eq7loc10')!);
    await userEvent.click(screen.getByRole('button', { name: 'Salvar as operações' }));
    await waitFor(() => expect(chamadas).toHaveLength(1));
    expect(chamadas[0].url).toBe('/api/v1/cadastros/novo-contrato/9/equipe/7/locais');
    expect((chamadas[0].init!.body as FormData).getAll('locais')).toEqual(['9', '10']);
  });

  it('o gestor do portal do cliente aparece na equipe, marcado, sem locais para alterar (teste de estresse)', () => {
    const d = equipe();
    d.equipe = [
      { id: 7, nome: 'Rui', perfil: 'Encarregado', locais: [9], locais_nomes: ['CD 9'], todos_os_locais: false, pode_alterar: true },
      { id: 12, nome: 'Paula do Cliente', perfil: 'Cliente (portal do cliente)', locais: [], locais_nomes: [], todos_os_locais: false, pode_alterar: false, portal: 'Grupo GL' }];
    abrir(<Equipe dados={d} />);
    expect(screen.getByText('Paula do Cliente')).toBeInTheDocument();
    // Teste de estresse 2: é o contato do cliente; sem local marcado, de todos.
    expect(screen.getByTestId('conta-do-portal')).toHaveTextContent('Contato do cliente Grupo GL: entra só no portal do cliente. É o contato de todas as operações do cliente.');
    // Não é "Locais: nenhum", nem ganha o "Alterar os locais".
    expect(screen.queryByText('Locais: nenhum')).toBeNull();
    expect(screen.queryByText('Alterar as operações de Paula do Cliente')).toBeNull();
    expect(screen.getByText('Operações: CD 9')).toBeInTheDocument();
  });

  it('lista só os locais do cliente do local; os de outros clientes ficam à parte, por cliente (teste de estresse)', async () => {
    resposta.corpo = { recados: [{ tipo: 'success', texto: 'Locais de Rui atualizados.' }], destino: '/novo/novo-contrato/9/equipe' };
    const d = equipe();
    d.local.cliente = 'GL';
    d.outros_locais = [{ cliente: 'Novo Atacarejo', locais: [{ id: 30, nome: 'NA Loja 1' }, { id: 31, nome: 'NA Loja 2' }] }];
    d.equipe = [
      { id: 7, nome: 'Rui', perfil: 'Supervisor', locais: [9, 31], locais_nomes: ['CD 9', 'NA Loja 2'], todos_os_locais: false, pode_alterar: true }];
    abrir(<Equipe dados={d} />);
    expect(screen.getByText(/As listas daqui mostram só as pessoas e as operações deste cliente/)).toBeInTheDocument();
    expect(screen.getByText('Operações do cliente GL que a pessoa vai ver (marque uma ou várias)')).toBeInTheDocument();
    // No convite: os locais do cliente à vista; os do outro cliente recolhidos, com o nome do cliente.
    const doConvite = screen.getByTestId('locoutros');
    expect(doConvite).not.toHaveAttribute('open');
    expect(doConvite).toHaveTextContent('Novo Atacarejo');
    expect(document.getElementById('loc9')).toBeChecked();
    expect(document.getElementById('loc30')).not.toBeChecked();
    expect(document.getElementById('loc9')!.closest('details')).toBeNull();
    expect(document.getElementById('loc30')!.closest('details')).toBe(doConvite);
    // Em "alterar os locais": quem tem local de outro cliente já vê a parte aberta,
    // e o envio leva esse local junto (salvar não o tira sem ninguém ver).
    expect(screen.getByTestId('eq7locoutros')).toHaveAttribute('open');
    expect(document.getElementById('eq7loc31')).toBeChecked();
    await userEvent.click(document.getElementById('eq7loc10')!);
    await userEvent.click(screen.getByRole('button', { name: 'Salvar as operações' }));
    await waitFor(() => expect(chamadas).toHaveLength(1));
    expect((chamadas[0].init!.body as FormData).getAll('locais')).toEqual(['9', '10', '31']);
  });

  it('sem local de outro cliente na carteira, não há a parte dos outros clientes', () => {
    abrir(<Equipe dados={equipe()} />);
    expect(screen.queryByText(/também atende outro cliente/)).toBeNull();
  });

  it('inclui no local quem já tem acesso, pelo e-mail', async () => {
    abrir(<Equipe dados={equipe()} />);
    await userEvent.type(screen.getByLabelText('E-mail com que a pessoa entra'), 'rui@x.com');
    await userEvent.click(screen.getByRole('button', { name: 'Incluir nesta operação' }));
    await waitFor(() => expect(chamadas).toHaveLength(1));
    expect(chamadas[0].url).toBe('/api/v1/cadastros/novo-contrato/9/equipe/incluir');
    expect((chamadas[0].init!.body as FormData).get('email')).toBe('rui@x.com');
  });

  it('recusado, o recado aparece e o formulário fica como estava; aceito, a página do link', async () => {
    resposta = { status: 400, corpo: { error: 'Informe o nome da pessoa.' } };
    abrir(<Equipe dados={equipe()} />);
    await userEvent.type(screen.getByLabelText('Nome'), 'Joana');
    await userEvent.type(screen.getByLabelText('E-mail (é com ele que a pessoa entra)'), 'a@b.com');
    await userEvent.click(screen.getByRole('button', { name: 'Criar convite' }));
    expect(await screen.findByRole('alert')).toHaveTextContent('Informe o nome da pessoa.');
    expect(screen.getByLabelText('E-mail (é com ele que a pessoa entra)')).toHaveValue('a@b.com');
    expect(screen.getByLabelText('Nome')).toHaveValue('Joana');
    resposta = { status: 200, corpo: {
      convite: { nome: 'Joana', email: 'a@b.com' }, perfil: 'Encarregado', locais: ['CD 9'], enviado: false,
      link: 'http://x/convite/abc', whatsapp: 'https://wa.me/55?text=x', email: 'mailto:a@b.com',
      local: { id: 9, nome: 'CD 9' }, passos: equipe().passos,
    } };
    await userEvent.click(screen.getByRole('button', { name: 'Criar convite' }));
    expect(await screen.findByRole('heading', { name: 'Convite pronto' })).toBeInTheDocument();
    expect(screen.getByLabelText('Ou copie o link')).toHaveValue('http://x/convite/abc');
    expect(screen.getByText(/O e-mail não saiu agora/)).toBeInTheDocument();
    expect(screen.getByRole('link', { name: /Convidar outra pessoa/ })).toHaveAttribute('href', '/novo-contrato/9/equipe');
  });
});

describe('quem configura a passagem (R10)', () => {
  it('a gestão autoriza e retira, pessoa a pessoa, pelo mesmo caminho da tela antiga', async () => {
    resposta = { status: 200, corpo: { recados: [{ tipo: 'success', texto: 'Eva agora pode configurar a passagem de turno das operações em que trabalha.' }], destino: '/novo/convites' } };
    abrir(<Convites dados={{ convites: [], encarregados: [
      { id: 7, nome: 'Eva', locais: 'CD 9', autorizado: false },
      { id: 8, nome: 'Rui', locais: 'CD 9, CD 10', autorizado: true },
    ] }} />, '/convites');
    expect(screen.getByText('não configura')).toBeInTheDocument();
    expect(screen.getByText('pode configurar')).toBeInTheDocument();
    await userEvent.click(screen.getByRole('button', { name: 'Autorizar a configurar' }));
    await waitFor(() => expect(chamadas).toHaveLength(1));
    expect(chamadas[0].url).toBe('/api/v1/cadastros/convites/pessoas/7/autorizar-passagem');
    await waitFor(() => expect(screen.getByTestId('onde')).toHaveTextContent('/convites'));
  });

  it('sem encarregado nos locais, diz isso', () => {
    abrir(<Convites dados={{ convites: [], encarregados: [] }} />);
    expect(screen.getByText('Nenhum encarregado nas suas operações ainda.')).toBeInTheDocument();
    expect(screen.queryByRole('button', { name: 'Retirar a autorização' })).not.toBeInTheDocument();
  });
});

// ── Teste de estresse 2 ───────────────────────────────────────────────────

function centro(extra: Partial<DadosDoCentro> = {}): DadosDoCentro {
  const area = (id: number, nome: string, com: Partial<DadosDoCentro['areas'][number]> = {}) => ({
    id, nome, numero: id, entrada: false, checklist_id: 31, codigo: `qr${id}`, link_publico: `/q/qr${id}`,
    etiqueta: `/e/${id}`, etiqueta_previa: `/novo/e/${id}`, checklist: 'Recepção e escritório', ...com });
  return {
    local: { id: 9, nome: 'CD 9', centro_custo: 'CC-9', cliente: { id: 5, nome: 'GL' }, marcada: true, marcada_em: null },
    aba: 'areas',
    areas: [
      area(1, 'Recepção', { sugerido: 'Recepção e escritório', sugerido_por: 'pelo nome da área', alerta: null }),
      area(2, 'Banheiro 01', { sugerido: 'Limpeza de banheiro', sugerido_por: 'pelo nome da área', trocar_para: 77,
        alerta: { tipo: 'incompativel', texto: 'O nome pede "Limpeza de banheiro", mas a área está com "Recepção e escritório".' } }),
      area(3, 'Sala 3', { sugerido: null, trocar_para: null,
        alerta: { tipo: 'sem_palavra', texto: 'O nome não diz o tipo da área: ficou com "Recepção e escritório". Confira.' } })],
    checklists: [{ id: 31, nome: 'Recepção e escritório' }],
    biblioteca: [{ id: 77, nome: 'Limpeza de banheiro' }, { id: 78, nome: 'Limpeza de copa e cozinha' }],
    raio: 150,
    rotas: [{ id: 4, nome: 'Banheiros — manhã', turno: '1º Turno', inicio: '06:00', fim: '14:00', ativa: true, areas: 2, tolerancia_min: 0 }],
    tolerancia_padrao: 15,
    sla: [{ tipo: 'sujo', rotulo: 'Local sujo', prazo: '30 minutos', origem: 'padrão' },
      { tipo: 'quebrado', rotulo: 'Algo quebrado', prazo: '4 horas', origem: 'padrão' }],
    sla_onde: null,
    links: { etiquetas: '/e', etiquetas_previa: '/novo/e' }, ...extra };
}

describe('o checklist da área (teste de estresse 2)', () => {
  it('a lista traz os checklists do centro e os modelos da biblioteca; o alerta troca com um toque', async () => {
    resposta = { status: 200, corpo: { recados: [], destino: '/novo/centros/9' } };
    abrir(<Centro dados={centro()} />, '/centros/9');
    // Os dois grupos da lista de cada área: o que o centro já tem e a biblioteca.
    const lista = screen.getByLabelText('Checklist de Banheiro 01');
    expect([...lista.querySelectorAll('optgroup')].map((g) => g.label)).toEqual([
      'Deste centro de custo', 'Biblioteca da Trino (copia para este centro)']);
    expect(within(lista).getByRole('option', { name: 'Limpeza de copa e cozinha' })).toHaveValue('78');
    // Área que combina não tem alerta; a incompatível avisa e oferece o sugerido;
    // a sem palavra-chave avisa sem botão (não há o que sugerir).
    expect(screen.queryByTestId('alerta-checklist-1')).toBeNull();
    const alerta = screen.getByTestId('alerta-checklist-2');
    expect(alerta).toHaveAttribute('data-alerta', 'incompativel');
    expect(alerta).toHaveTextContent('O nome pede "Limpeza de banheiro"');
    expect(screen.getByTestId('alerta-checklist-3')).toHaveAttribute('data-alerta', 'sem_palavra');
    expect(within(screen.getByTestId('alerta-checklist-3')).queryByRole('button')).toBeNull();
    expect(screen.getByTestId('como-sai-o-checklist')).toHaveTextContent('a do ambiente e a do setor');
    await userEvent.click(within(alerta).getByRole('button', { name: 'Usar o checklist sugerido em Banheiro 01: Limpeza de banheiro' }));
    await waitFor(() => expect(chamadas).toHaveLength(1));
    expect(chamadas[0].url).toBe('/api/v1/cadastros/centros/9/areas/2/checklist');
    expect(JSON.parse(String(chamadas[0].init!.body))).toEqual({ checklist_id: '77' });
  });

  it('escolher um modelo da biblioteca na lista manda o id dele', async () => {
    resposta = { status: 200, corpo: { recados: [], destino: '/novo/centros/9' } };
    abrir(<Centro dados={centro()} />, '/centros/9');
    await userEvent.selectOptions(screen.getByLabelText('Checklist de Sala 3'), '78');
    const linha = screen.getByLabelText('Checklist de Sala 3').closest('form')!;
    await userEvent.click(within(linha).getByRole('button', { name: 'Trocar' }));
    await waitFor(() => expect(chamadas).toHaveLength(1));
    expect(chamadas[0].url).toBe('/api/v1/cadastros/centros/9/areas/3/checklist');
    expect((chamadas[0].init!.body as FormData).get('checklist_id')).toBe('78');
  });
});

describe('a criação simples da rota (teste de estresse 2)', () => {
  afterEach(() => window.history.replaceState({}, '', '/'));

  it('tem a tolerância (com a padrão), o SLA dos avisos e a tolerância de cada rota', async () => {
    resposta = { status: 200, corpo: { recados: [], destino: '/novo/centros/9/rotas/4' } };
    abrir(<Centro dados={centro({ aba: 'rotas' })} />, '/centros/9?aba=rotas');
    expect(screen.getByText('1º Turno · das 06:00 às 14:00 · tolerância de 0 min')).toBeInTheDocument();
    const tolerancia = screen.getByLabelText('Tolerância (minutos)');
    expect(tolerancia).toHaveValue(15);
    expect(screen.getByTestId('sla-dos-avisos')).toHaveTextContent('Local sujo: 30 minutos · Algo quebrado: 4 horas.');
    expect(screen.getByTestId('sla-dos-avisos')).toHaveTextContent('quem muda é o administrador, em Cadastros › Clientes');
    await userEvent.type(screen.getByLabelText('Nome da rota'), 'Copa — tarde');
    await userEvent.clear(tolerancia);
    await userEvent.type(tolerancia, '0');
    await userEvent.click(screen.getByRole('button', { name: 'Criar e digitar os horários' }));
    await waitFor(() => expect(chamadas).toHaveLength(1));
    const corpo = chamadas[0].init!.body as FormData;
    expect([corpo.get('nome'), corpo.get('tolerancia_min')]).toEqual(['Copa — tarde', '0']);
  });

  it('a recusa que volta à mesma tela NÃO apaga o que foi digitado', async () => {
    // O navegador está na tela do centro; a recusa devolve o endereço dela.
    window.history.replaceState({}, '', '/novo/centros/9?aba=rotas');
    resposta = { status: 400, corpo: {
      error: 'Já existe uma rota com este nome neste local.', destino: '/novo/centros/9?aba=rotas',
      recados: [{ tipo: 'danger', texto: 'Já existe uma rota com este nome neste local.' }] } };
    abrir(<Centro dados={centro({ aba: 'rotas' })} />, '/centros/9?aba=rotas');
    await userEvent.type(screen.getByLabelText('Nome da rota'), 'Banheiros — manhã');
    await userEvent.clear(screen.getByLabelText('Tolerância (minutos)'));
    await userEvent.type(screen.getByLabelText('Tolerância (minutos)'), '25');
    await userEvent.click(screen.getByRole('button', { name: 'Criar e digitar os horários' }));
    expect(await screen.findByRole('alert')).toHaveTextContent('Já existe uma rota com este nome neste local.');
    // O formulário é o mesmo (não foi remontado): o digitado continua lá.
    expect(screen.getByLabelText('Nome da rota')).toHaveValue('Banheiros — manhã');
    expect(screen.getByLabelText('Tolerância (minutos)')).toHaveValue(25);
    expect(screen.getByRole('button', { name: 'Criar e digitar os horários' })).toBeEnabled();
  });

  it('a recusa que manda a OUTRA tela continua levando lá, com o recado', async () => {
    window.history.replaceState({}, '', '/novo/centros/9?aba=rotas');
    resposta = { status: 400, corpo: { error: 'Este centro foi desativado.', destino: '/novo/clientes/5',
      recados: [{ tipo: 'danger', texto: 'Este centro foi desativado.' }] } };
    abrir(<Centro dados={centro({ aba: 'rotas' })} />, '/centros/9?aba=rotas');
    await userEvent.type(screen.getByLabelText('Nome da rota'), 'Copa');
    await userEvent.click(screen.getByRole('button', { name: 'Criar e digitar os horários' }));
    await waitFor(() => expect(screen.getByTestId('onde')).toHaveTextContent('/clientes/5'));
  });
});

describe('o contato do cliente na equipe (teste de estresse 2)', () => {
  it('com locais marcados, diz de quais é o contato', () => {
    const d = equipe();
    d.equipe = [{ id: 12, nome: 'Paula do Cliente', perfil: 'Contato do cliente', locais: [9], locais_nomes: ['CD 9'],
      todos_os_locais: false, pode_alterar: false, portal: 'Grupo GL' }];
    abrir(<Equipe dados={d} />);
    expect(screen.getByTestId('conta-do-portal')).toHaveTextContent('Contato do cliente Grupo GL: entra só no portal do cliente. É o contato de CD 9.');
    expect(screen.getByText('Contato do cliente', { selector: 'span' })).toBeInTheDocument();
  });
});

describe('a lista do Novo contrato (teste de estresse 3)', () => {
  it('a linha do local conta cada pessoa uma vez: o total e, dele, as com convite pendente', () => {
    const dados: DadosDoNovoContrato = {
      clientes: [{ id: 5, nome: 'GL', centro_custo: 'GL', logo: null, locais: [
        { id: 9, nome: 'CD 9', andamento: { pontos: 3, entrada: true, rotas: 1, equipe: 2, contatos: 1, convites: 1, pessoas: 2 } },
        { id: 10, nome: 'CD 10', andamento: { pontos: 0, entrada: false, rotas: 0, equipe: 1, contatos: 0, convites: 0, pessoas: 1 } }] }],
      pode_criar: true, empresas: [], passos: { atual: 1, local: null, cliente: null },
    };
    abrir(<NovoContrato dados={dados} />);
    // Antes: "2 pessoa(s) · 1 convite(s) aberto(s)" — a convidada contada duas vezes.
    expect(screen.getByTestId('conta-do-local-9')).toHaveTextContent('3 QR · 2 pessoa(s) (1 contato(s) do cliente), 1 com convite pendente');
    expect(screen.getByTestId('conta-do-local-10')).toHaveTextContent('0 QR · 1 pessoa(s)');
    expect(screen.getByTestId('conta-do-local-10')).not.toHaveTextContent('convite');
  });
});

describe('a rota simples do turno noturno (teste de estresse 3)', () => {
  it('os horários saem na ordem do turno, e a madrugada vem marcada como do dia seguinte', () => {
    const dados: DadosDaRota = {
      local: { id: 9, nome: 'CD 9' },
      rota: { id: 4, nome: 'Vigília', turno: 'Noturno', inicio: '22:00', fim: '06:00', dias: ['seg', 'ter'], tolerancia_min: 20 },
      linhas: [
        { hora: '22:30', item_id: 1, area: 'Doca 1', checklist: 'Docas', dia_seguinte: false },
        { hora: '01:00', item_id: 1, area: 'Doca 1', checklist: 'Docas', dia_seguinte: true }],
      areas: [{ id: 1, nome: 'Doca 1' }], pessoas: [], escalados: [], hoje: '2026-12-27', vazias: 2,
      links: { avancado: '/novo/rotas/4' },
    };
    abrir(<RotaSimples dados={dados} />);
    const linhas = Array.from(document.querySelectorAll('[data-linha]'));
    expect(linhas.map((l) => l.getAttribute('data-linha'))).toEqual(['22:30', '01:00']);
    expect(linhas[0]).not.toHaveTextContent('dia seguinte');
    expect(linhas[1]).toHaveTextContent('01:00dia seguinte');
  });
});
