import { render, screen, waitFor } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { MemoryRouter, Route, Routes, useLocation } from 'react-router';
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import { Estados } from './Cadastros';
import { Local } from './Local';
import { Convites, Equipe } from './NovoContrato';
import type { DadosDaEquipe, DadosDoLocal } from './tipos';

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
        etiqueta: '/cadastros/locais/1/etiquetas.pdf?ponto=4' },
      { id: 5, nome: 'Velho', descricao: '', ativo: false, equipamento_id: null, equipamento: null,
        codigo: 'zzz999', link_publico: 'https://facilities.exemplo/q/zzz999',
        etiqueta: '/cadastros/locais/1/etiquetas.pdf?ponto=5' }],
      equipamentos: [],
    }] }],
    todos_setores: [{ id: 2, nome: 'Administrativo', ambientes: [{ id: 3, nome: 'Copa' }] }],
    com_inativos: false, pode_alterar: true,
    links: { etiquetas: '/cadastros/locais/1/etiquetas.pdf' },
    ...extra,
  };
}

describe('a estrutura do local', () => {
  it('esconde os desativados como a antiga, e a diretoria não vê as ações', () => {
    const { unmount } = abrir(<Local dados={local()} />);
    expect(screen.getByText('Pia')).toBeInTheDocument();
    expect(screen.queryByText('Velho')).toBeNull();
    expect(screen.getByRole('link', { name: 'Etiqueta' })).toHaveAttribute('href', '/cadastros/locais/1/etiquetas.pdf?ponto=4');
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
    perfis: [['pleno', 'Coordenador'], ['encarregado', 'Encarregado / ASG'], ['cliente', 'Cliente (portal do cliente)']],
    eu: { nome: 'Gerente', e_admin: false },
    superiores: [], locais: [{ id: 9, nome: 'CD 9' }, { id: 10, nome: 'CD 10' }],
    clientes: [{ id: 5, nome: 'GL' }], convites: [], equipe: [],
    passos: { atual: 4, local: { id: 9, nome: 'CD 9' }, cliente: { id: 5, nome: 'GL' } },
    links: { concluir: '/rotas/locais/9' },
  };
}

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

  it('quem já trabalha aqui: mostra os locais da pessoa e deixa a gestão mudar', async () => {
    resposta.corpo = { recados: [{ tipo: 'success', texto: 'Locais de Rui atualizados: CD 10, CD 9.' }], destino: '/novo/novo-contrato/9/equipe' };
    const d = equipe();
    d.equipe = [
      { id: 7, nome: 'Rui', perfil: 'Encarregado / ASG', locais: [9], locais_nomes: ['CD 9'], todos_os_locais: false, pode_alterar: true },
      { id: 8, nome: 'Gil', perfil: 'Gerente', locais: [9, 10], locais_nomes: ['CD 10', 'CD 9'], todos_os_locais: false, pode_alterar: false }];
    abrir(<Equipe dados={d} />);
    expect(screen.getByText('Locais: CD 9')).toBeInTheDocument();
    expect(screen.getByText('Locais: CD 10, CD 9')).toBeInTheDocument();
    // Só de quem a gestão pode alterar.
    expect(screen.getByText('Alterar os locais de Rui')).toBeInTheDocument();
    expect(screen.queryByText('Alterar os locais de Gil')).toBeNull();
    await userEvent.click(document.getElementById('eq7loc10')!);
    await userEvent.click(screen.getByRole('button', { name: 'Salvar os locais' }));
    await waitFor(() => expect(chamadas).toHaveLength(1));
    expect(chamadas[0].url).toBe('/api/v1/cadastros/novo-contrato/9/equipe/7/locais');
    expect((chamadas[0].init!.body as FormData).getAll('locais')).toEqual(['9', '10']);
  });

  it('inclui no local quem já tem acesso, pelo e-mail', async () => {
    abrir(<Equipe dados={equipe()} />);
    await userEvent.type(screen.getByLabelText('E-mail com que a pessoa entra'), 'rui@x.com');
    await userEvent.click(screen.getByRole('button', { name: 'Incluir neste local' }));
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
      convite: { nome: 'Joana', email: 'a@b.com' }, perfil: 'Encarregado / ASG', locais: ['CD 9'], enviado: false,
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
    resposta = { status: 200, corpo: { recados: [{ tipo: 'success', texto: 'Eva agora pode configurar a passagem de turno dos locais dele.' }], destino: '/novo/convites' } };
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
    expect(screen.getByText('Nenhum encarregado nos seus locais ainda.')).toBeInTheDocument();
    expect(screen.queryByRole('button', { name: 'Retirar a autorização' })).not.toBeInTheDocument();
  });
});
