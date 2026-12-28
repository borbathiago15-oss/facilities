import { QueryClient, QueryClientProvider } from '@tanstack/react-query';
import { fireEvent, render, screen, waitFor, within } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { Link, MemoryRouter, Route, Routes } from 'react-router';
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import { Locais, achaPessoa, semAcento } from './Administracao';
import { PaginaPessoas } from './paginas';
import type { DadosDasPessoas, DadosDosLocais } from './tipos';

const SENHA = 'Qx7mPa9KwZ2e';
let chamadas: { url: string; init?: RequestInit }[] = [];
let respostas: Record<string, { status: number; corpo: unknown }> = {};
let leituras = 0;
beforeEach(() => {
  chamadas = [];
  respostas = {};
  leituras = 0;
  vi.spyOn(window, 'scrollTo').mockImplementation(() => {});
  vi.spyOn(globalThis, 'fetch').mockImplementation(async (url, init) => {
    chamadas.push({ url: String(url), init });
    if (String(url) === '/api/v1/admin/usuarios' && (!init || !init.method || init.method === 'GET')) {
      leituras += 1;
      return new Response(JSON.stringify(pessoas()), { status: 200 });
    }
    const r = respostas[String(url)] || { status: 200, corpo: { recados: [], destino: '/novo/admin/usuarios' } };
    return new Response(JSON.stringify(r.corpo), { status: r.status });
  });
});
afterEach(() => vi.restoreAllMocks());

let comCliente = false;
function pessoas(): DadosDasPessoas {
  return {
    pessoas: [
      // A conta de cliente pode ser vista, mas só para ver (teste 360-2).
      ...(comCliente ? [{ id: 6, nome: 'Carla Cliente', email: 'carla@gl.com', perfil: 'cliente', perfil_rotulo: 'Cliente',
        ativo: true, todos_os_locais: false, superior_id: null, cliente_id: 9, locais: [], locais_nomes: [], permissoes: [],
        segunda_etapa: false, propria: false, alcance: 'os locais do cliente', cadeia: [], pode_ver_como: true,
        ver_como_so_ver: true }] : []),
      { id: 1, nome: 'Administrador', email: 'admin@x.com', perfil: 'master', perfil_rotulo: 'Administrador',
        ativo: true, todos_os_locais: false, superior_id: null, cliente_id: null, locais: [], locais_nomes: [], permissoes: [],
        segunda_etapa: true, propria: false, alcance: 'todos os locais', cadeia: [], pode_ver_como: false },
      { id: 2, nome: 'Ana', email: 'ana@x.com', perfil: 'encarregado', perfil_rotulo: 'Encarregado',
        ativo: false, todos_os_locais: false, superior_id: 3, cliente_id: null, locais: [7], locais_nomes: ['CD 1'], permissoes: [],
        segunda_etapa: false, propria: false, alcance: '1 local(is) direto(s)',
        cadeia: [{ nome: 'Gustavo', perfil: 'Gerente' }, { nome: 'Sueli', perfil: 'Supervisor' }],
        pode_ver_como: false },
      // Da equipe e ativo: o administrador pode "Ver como" (teste 360).
      { id: 5, nome: 'Bruno', email: 'bruno@x.com', perfil: 'supervisor', perfil_rotulo: 'Supervisor',
        ativo: true, todos_os_locais: false, superior_id: null, cliente_id: null, locais: [8], locais_nomes: ['CD 2'], permissoes: [],
        segunda_etapa: false, propria: false, alcance: '1 local direto', cadeia: [], pode_ver_como: true }],
    locais: [{ id: 7, nome: 'CD 1', ativo: true }, { id: 8, nome: 'CD 2', ativo: false }],
    perfis: [['master', 'Administrador'], ['encarregado', 'Encarregado'], ['asg', 'ASG']],
    permissoes: [['diario_config', 'Configurar o modelo de passagem de turno']],
    superiores: [{ id: 3, nome: 'Sueli', perfil: 'Supervisor', papel: 'supervisor' },
      { id: 4, nome: 'Elias', perfil: 'Encarregado', papel: 'encarregado' }],
    clientes: [{ id: 9, nome: 'Grupo GL' }],
    ver_como: [],
  };
}

function abrirPessoas() {
  return render(
    <QueryClientProvider client={new QueryClient()}>
      <MemoryRouter initialEntries={['/admin/usuarios']}>
        <Routes>
          <Route path="/admin/usuarios" element={<><PaginaPessoas /><Link to="/outra">Sair daqui</Link></>} />
          <Route path="/outra" element={<Link to="/admin/usuarios">Voltar</Link>} />
        </Routes>
      </MemoryRouter>
    </QueryClientProvider>);
}

describe('as pessoas', () => {
  it('mostra a lista como a antiga, sem senha nenhuma', async () => {
    abrirPessoas();
    expect(await screen.findByText('Ana')).toBeInTheDocument();
    expect(screen.getByText('Cadeia: Gustavo (Gerente) › Sueli (Supervisor) › Ana')).toBeInTheDocument();
    expect(screen.getByText('inativo')).toBeInTheDocument();
    expect(screen.getByText('1 local(is) direto(s)')).toBeInTheDocument();
    // Em quais locais a pessoa está, sem abrir o formulário (teste 360).
    expect(screen.getByText('Operações vinculadas: CD 1')).toBeInTheDocument();
    expect(screen.getByText('Operações vinculadas: nenhuma marcada')).toBeInTheDocument();
    expect(screen.getAllByText(/2 etapas/)).toHaveLength(1);
    expect(screen.getAllByRole('button', { name: /Desligar a segunda etapa/ })).toHaveLength(1);
    expect(screen.getAllByText('(inativo)', { exact: false }).length).toBeGreaterThan(0);
    expect(document.querySelector('[data-tela-pronta="pessoas"]')).not.toBeNull();
  });

  it('a busca acha por nome, e-mail, perfil ou local, sem ligar para acento e maiúscula (teste de estresse 3)', async () => {
    abrirPessoas();
    await screen.findByText('Ana');
    const busca = screen.getByLabelText('Buscar pessoa');
    const visiveis = () => [1, 2, 5].filter((id) => !screen.getByTestId(`pessoa-${id}`).hasAttribute('hidden'));
    expect(visiveis()).toEqual([1, 2, 5]);
    expect(screen.getByTestId('pessoas-achadas')).toHaveTextContent('3 pessoa(s)');
    await userEvent.type(busca, 'BRUNO');
    expect(visiveis()).toEqual([5]);
    expect(screen.getByTestId('pessoas-achadas')).toHaveTextContent('1 de 3 pessoa(s)');
    // Pelo local ("CD 2" é o local do Bruno) e pelo perfil.
    await userEvent.clear(busca);
    await userEvent.type(busca, 'cd 2');
    expect(visiveis()).toEqual([5]);
    await userEvent.clear(busca);
    await userEvent.type(busca, 'supervisor');
    expect(visiveis()).toEqual([5]);
    // Duas palavras: as duas têm de aparecer na mesma pessoa. E o e-mail.
    await userEvent.clear(busca);
    await userEvent.type(busca, 'ana inativo');
    expect(visiveis()).toEqual([2]);
    await userEvent.clear(busca);
    await userEvent.type(busca, 'admin@x');
    expect(visiveis()).toEqual([1]);
    // Nada encontrado: a tela diz, e o formulário aberto de ninguém se perde.
    await userEvent.clear(busca);
    await userEvent.type(busca, 'zzz');
    expect(visiveis()).toEqual([]);
    expect(screen.getByTestId('pessoas-sem-resultado')).toHaveTextContent('Nenhuma pessoa com “zzz”.');
    await userEvent.clear(busca);
    expect(visiveis()).toEqual([1, 2, 5]);
    expect(screen.queryByTestId('pessoas-sem-resultado')).toBeNull();
  });

  it('a busca é da tela: sem acento, por todas as palavras, e acha o convite pendente', () => {
    const ana = { ...pessoas().pessoas[1], nome: 'João Conceição', convite_pendente: true };
    expect(semAcento('João CONCEIÇÃO')).toBe('joao conceicao');
    expect(achaPessoa(ana, 'joao conceicao')).toBe(true);
    expect(achaPessoa(ana, 'conceição cd')).toBe(true);
    expect(achaPessoa(ana, 'convite pendente')).toBe(true);
    expect(achaPessoa(ana, 'joao beta')).toBe(false);
    expect(achaPessoa(ana, '   ')).toBe(true);
  });

  it('o superior com convite pendente vem marcado (teste de estresse 3)', async () => {
    vi.spyOn(globalThis, 'fetch').mockImplementation(async () => new Response(JSON.stringify({
      ...pessoas(), superiores: [{ id: 4, nome: 'Elias', perfil: 'Encarregado', papel: 'encarregado', pendente: true },
        { id: 3, nome: 'Sueli', perfil: 'Supervisor', papel: 'supervisor', pendente: false }] }), { status: 200 }));
    abrirPessoas();
    await screen.findByText('Ana');
    // Quem aceitou vem sem marca; o convidado que ainda não aceitou, com ela.
    expect(screen.getAllByRole('option', { name: 'Sueli — Supervisor', hidden: true }).length).toBeGreaterThan(0);
    expect(screen.queryByRole('option', { name: /Sueli.*convite pendente/, hidden: true })).toBeNull();
    expect(document.body.innerHTML).not.toContain('Elias — Encarregado<');
    // O encarregado só entra na lista de quem é ASG: troca o perfil da Ana.
    const ana = screen.getByTestId('pessoa-2');
    await userEvent.click(within(ana).getByText('Ana'));
    await userEvent.selectOptions(within(ana).getByLabelText('Perfil'), 'asg');
    expect(within(ana).getByRole('option', { name: 'Elias — Encarregado (convite pendente)' })).toBeInTheDocument();
  });

  it('ASG é um perfil à parte, e só para ele o encarregado aparece como superior (teste de estresse)', async () => {
    abrirPessoas();
    await screen.findByText('Ana');
    const perfil = document.querySelector<HTMLSelectElement>('#perfilnovo')!;
    const superior = document.querySelector<HTMLSelectElement>('#supnovo')!;
    expect(within(perfil).getByRole('option', { name: 'ASG', hidden: true })).toBeInTheDocument();
    expect(within(superior).getByRole('option', { name: 'Sueli — Supervisor', hidden: true })).toBeInTheDocument();
    expect(within(superior).queryByRole('option', { name: 'Elias — Encarregado', hidden: true })).toBeNull();
    fireEvent.change(perfil, { target: { value: 'asg' } });
    expect(within(superior).getByRole('option', { name: 'Elias — Encarregado', hidden: true })).toBeInTheDocument();
    fireEvent.change(perfil, { target: { value: 'encarregado' } });
    expect(within(superior).queryByRole('option', { name: 'Elias — Encarregado', hidden: true })).toBeNull();
  });

  it('a senha temporária aparece uma vez, só na memória da tela, e some ao sair', async () => {
    respostas['/api/v1/admin/usuarios'] = { status: 200, corpo: {
      recados: [], destino: '/novo/admin/usuarios', senha: { senha: SENHA,
        texto: `Cadastro de Zé criado. Senha temporária: ${SENHA} — entregue pessoalmente; no primeiro acesso o sistema pede uma senha nova.` } } };
    const espiaGuardar = vi.spyOn(Storage.prototype, 'setItem');
    const espiaHistorico = vi.spyOn(window.history, 'pushState');
    const espiaLog = vi.spyOn(console, 'log');
    abrirPessoas();
    await screen.findByText('Ana');
    await userEvent.click(screen.getByText('Cadastrar pessoa', { selector: 'summary' }));
    await userEvent.type(screen.getByLabelText('Nome', { selector: '#nomenovo' }), 'Zé');
    await userEvent.type(screen.getByLabelText('E-mail (login)', { selector: '#emailnovo' }), 'ze@x.com');
    await userEvent.click(screen.getByRole('button', { name: 'Cadastrar' }));
    expect(await screen.findByText(SENHA)).toBeInTheDocument();
    expect(screen.getByText(/Cadastro de Zé criado. Senha temporária:/)).toBeInTheDocument();
    const envio = chamadas.find((c) => c.init?.method === 'POST')!;
    expect((envio.init!.body as FormData).get('role')).toBe('encarregado');
    await waitFor(() => expect(leituras).toBe(2));
    for (const espia of [espiaGuardar, espiaHistorico, espiaLog]) {
      expect(JSON.stringify(espia.mock.calls)).not.toContain(SENHA);
    }
    expect(JSON.stringify(window.history.state)).not.toContain(SENHA);
    await userEvent.click(screen.getByRole('link', { name: 'Sair daqui' }));
    await userEvent.click(await screen.findByRole('link', { name: 'Voltar' }));
    await screen.findByText('Ana');
    expect(screen.queryByText(SENHA)).toBeNull();
  });

  it('"Gerar senha temporária" pergunta na própria tela: cancelar não gera, confirmar gera uma vez', async () => {
    respostas['/api/v1/admin/usuarios/2/nova-senha'] = { status: 200, corpo: {
      recados: [], destino: '/novo/admin/usuarios', senha: { senha: SENHA, texto: `Senha temporária de Ana: ${SENHA}` } } };
    const caixaDoNavegador = vi.spyOn(window, 'confirm');
    abrirPessoas();
    await screen.findByText('Ana');
    const botao = screen.getAllByRole('button', { name: /Gerar senha temporária/ })[1];
    const campo = screen.getByLabelText('Sua senha atual', { selector: '#senhaNova2' });
    const geradas = () => chamadas.filter((c) => c.url.endsWith('/nova-senha'));
    await userEvent.type(campo, 'senha-do-admin');
    await userEvent.click(botao);
    const pergunta = screen.getByRole('alertdialog', { name: 'Confirmação' });
    expect(pergunta).toHaveTextContent('Gerar uma senha temporária nova para Ana? A atual deixa de valer.');
    expect(geradas()).toHaveLength(0);
    await userEvent.click(within(pergunta).getByRole('button', { name: 'Cancelar' }));
    expect(screen.queryByRole('alertdialog')).toBeNull();
    expect(geradas()).toHaveLength(0);
    expect(campo).toHaveValue('senha-do-admin');
    await userEvent.click(botao);
    await userEvent.click(screen.getByRole('button', { name: 'Sim, gerar a senha' }));
    expect(await screen.findByText(SENHA)).toBeInTheDocument();
    expect(geradas()).toHaveLength(1);
    expect(screen.queryByRole('alertdialog')).toBeNull();
    // A senha do próprio administrador vai junto, no campo que a ação confere.
    expect((geradas()[0].init!.body as FormData).get('senha_atual')).toBe('senha-do-admin');
    expect(caixaDoNavegador).not.toHaveBeenCalled();
  });

  it('a recusa ao gerar a senha aparece na tela e a pergunta fecha', async () => {
    respostas['/api/v1/admin/usuarios/2/nova-senha'] = { status: 400, corpo: {
      error: 'A sua senha não confere. Nada foi alterado.' } };
    abrirPessoas();
    await screen.findByText('Ana');
    await userEvent.type(screen.getByLabelText('Sua senha atual', { selector: '#senhaNova2' }), 'errada');
    await userEvent.click(screen.getAllByRole('button', { name: /Gerar senha temporária/ })[1]);
    await userEvent.click(screen.getByRole('button', { name: 'Sim, gerar a senha' }));
    const recado = await screen.findByText('A sua senha não confere. Nada foi alterado.');
    expect(recado.closest('[role="alert"]')).not.toBeNull();
    expect(screen.queryByRole('alertdialog')).toBeNull();
    expect(chamadas.filter((c) => c.url.endsWith('/nova-senha'))).toHaveLength(1);
  });

  it('as duas ações sensíveis pedem a senha do administrador; errada a ponto de bloquear, leva ao login', async () => {
    respostas['/api/v1/admin/usuarios/1/desligar-codigo'] = { status: 400, corpo: {
      destino: '/login', error: 'E-mail ou senha incorretos.' } };
    const ir = vi.fn();
    vi.spyOn(window, 'location', 'get').mockReturnValue({ ...window.location, assign: ir } as Location);
    abrirPessoas();
    await screen.findByText('Ana');
    for (const id of ['#senhaNova1', '#senhaNova2', '#senhaCodigo1']) {
      const campo = screen.getByLabelText('Sua senha atual', { selector: id });
      expect(campo).toBeRequired();
      expect(campo).toHaveAttribute('type', 'password');
      expect(campo).toHaveAttribute('name', 'senha_atual');
    }
    await userEvent.type(screen.getByLabelText('Sua senha atual', { selector: '#senhaCodigo1' }), 'errada');
    await userEvent.click(screen.getByRole('button', { name: /Desligar a segunda etapa/ }));
    await waitFor(() => expect(ir).toHaveBeenCalledWith('/login'));
    const envio = chamadas.find((c) => c.url.endsWith('/1/desligar-codigo'))!;
    expect((envio.init!.body as FormData).get('senha_atual')).toBe('errada');
  });

  it('na própria conta, nada de senha temporária: o caminho é "Trocar senha"', async () => {
    const base = pessoas();
    base.pessoas[0].propria = true;
    vi.mocked(globalThis.fetch).mockImplementation(async (url) => {
      chamadas.push({ url: String(url) });
      return new Response(JSON.stringify(base), { status: 200 });
    });
    abrirPessoas();
    await screen.findByText('Ana');
    expect(screen.getAllByRole('button', { name: /Gerar senha temporária/ })).toHaveLength(2);
    expect(document.querySelector('#senhaNova1')).toBeNull();
    expect(screen.getByRole('link', { name: 'Trocar senha' })).toHaveAttribute('href', '/trocar-senha');
  });

  it('salvar vai ao mesmo caminho da antiga, com as caixas marcadas', async () => {
    respostas['/api/v1/admin/usuarios/2'] = { status: 200, corpo: {
      recados: [{ tipo: 'success', texto: 'Cadastro de Ana atualizado.' }], destino: '/novo/admin/usuarios' } };
    abrirPessoas();
    await screen.findByText('Ana');
    const form = screen.getByDisplayValue('ana@x.com').closest('form')!;
    await userEvent.click(within(form).getByRole('button', { name: 'Salvar' }));
    expect(await screen.findByText('Cadastro de Ana atualizado.')).toBeInTheDocument();
    const corpo = chamadas.find((c) => c.url === '/api/v1/admin/usuarios/2')!.init!.body as FormData;
    expect(corpo.getAll('clients')).toEqual(['7']);
    expect(corpo.get('superior_id')).toBe('3');
    expect(corpo.get('is_active')).toBeNull();
  });
});

describe('o "Ver como"', () => {
  function comLocation() {
    const ir = vi.fn();
    vi.spyOn(window, 'location', 'get').mockReturnValue({ ...window.location, assign: ir } as Location);
    return ir;
  }
  afterEach(() => { comCliente = false; });

  it('a conta de cliente só tem o "só ver": abre o portal dela, sem "testar envios"', async () => {
    comCliente = true;
    respostas['/api/v1/admin/usuarios/6/ver-como'] = { status: 200, corpo: { destino: '/novo/cliente/', recados: [] } };
    const ir = comLocation();
    abrirPessoas();
    await screen.findByText('Carla Cliente');
    expect(screen.queryByRole('button', { name: 'Ver como Carla Cliente e testar envios' })).toBeNull();
    expect(screen.getByText(/Abre o portal do cliente como Carla Cliente vê/)).toHaveTextContent('somente para ver');
    await userEvent.click(screen.getByRole('button', { name: 'Ver como Carla Cliente, só para ver' }));
    await waitFor(() => expect(ir).toHaveBeenCalledWith('/novo/cliente/'));
    const envio = chamadas.find((c) => c.url === '/api/v1/admin/usuarios/6/ver-como')!;
    expect(JSON.parse(String(envio.init!.body))).toEqual({});
  });

  it('só quem pode ser visto tem os botões; "só ver" entra e recarrega já como a pessoa', async () => {
    respostas['/api/v1/admin/usuarios/5/ver-como'] = { status: 200, corpo: { destino: '/novo/app', recados: [] } };
    const ir = comLocation();
    abrirPessoas();
    await screen.findByText('Bruno');
    // O administrador, a própria conta e quem está inativo não têm o botão.
    expect(screen.getAllByRole('button', { name: /^Ver como/ })).toHaveLength(2);
    expect(screen.getByText(/Abre o sistema como Bruno vê, sem senha temporária/)).toBeInTheDocument();
    await userEvent.click(screen.getByRole('button', { name: 'Ver como Bruno, só para ver' }));
    await waitFor(() => expect(ir).toHaveBeenCalledWith('/novo/app'));
    // Só ver não pergunta nada e não pede "agir".
    expect(screen.queryByRole('alertdialog')).toBeNull();
    const envio = chamadas.find((c) => c.url === '/api/v1/admin/usuarios/5/ver-como')!;
    expect(envio.init!.method).toBe('POST');
    expect(JSON.parse(String(envio.init!.body))).toEqual({});
  });

  it('"ver e testar envios" avisa antes que o envio fica em nome da pessoa, e só entra no "Sim"', async () => {
    respostas['/api/v1/admin/usuarios/5/ver-como'] = { status: 200, corpo: { destino: '/novo/app', recados: [] } };
    const ir = comLocation();
    const caixaDoNavegador = vi.spyOn(window, 'confirm');
    abrirPessoas();
    await screen.findByText('Bruno');
    const botao = screen.getByRole('button', { name: 'Ver como Bruno e testar envios' });
    const envios = () => chamadas.filter((c) => c.url.endsWith('/ver-como'));
    await userEvent.click(botao);
    const pergunta = screen.getByRole('alertdialog', { name: 'Confirmação' });
    expect(pergunta).toHaveTextContent('fica gravado em nome de Bruno');
    expect(envios()).toHaveLength(0);
    // Um segundo toque no mesmo botão não vale como resposta.
    expect(botao).toBeDisabled();
    await userEvent.click(within(pergunta).getByRole('button', { name: 'Cancelar' }));
    expect(screen.queryByRole('alertdialog')).toBeNull();
    expect(envios()).toHaveLength(0);
    await userEvent.click(botao);
    await userEvent.click(screen.getByRole('button', { name: 'Sim, ver e testar envios' }));
    await waitFor(() => expect(ir).toHaveBeenCalledWith('/novo/app'));
    expect(envios()).toHaveLength(1);
    expect(JSON.parse(String(envios()[0].init!.body))).toEqual({ agir: '1' });
    expect(caixaDoNavegador).not.toHaveBeenCalled();
  });

  it('a recusa do "testar envios" aparece na tela e o botão volta a valer', async () => {
    respostas['/api/v1/admin/usuarios/5/ver-como'] = { status: 400, corpo: {
      error: 'Bruno está desativada. Ative a pessoa antes de ver como ela.' } };
    const ir = comLocation();
    abrirPessoas();
    await screen.findByText('Bruno');
    await userEvent.click(screen.getByRole('button', { name: 'Ver como Bruno e testar envios' }));
    await userEvent.click(screen.getByRole('button', { name: 'Sim, ver e testar envios' }));
    const recado = await screen.findByText('Bruno está desativada. Ative a pessoa antes de ver como ela.');
    expect(recado.closest('[role="alert"]')).not.toBeNull();
    expect(ir).not.toHaveBeenCalled();
    expect(screen.queryByRole('alertdialog')).toBeNull();
    expect(screen.getByRole('button', { name: 'Ver como Bruno e testar envios' })).toBeEnabled();
  });

  it('a recusa do servidor aparece na tela, sem sair dela', async () => {
    respostas['/api/v1/admin/usuarios/5/ver-como'] = { status: 400, corpo: {
      error: 'Bruno está desativada. Ative a pessoa antes de ver como ela.' } };
    const ir = comLocation();
    abrirPessoas();
    await screen.findByText('Bruno');
    await userEvent.click(screen.getByRole('button', { name: 'Ver como Bruno, só para ver' }));
    expect(await screen.findByText('Bruno está desativada. Ative a pessoa antes de ver como ela.')).toBeInTheDocument();
    expect(ir).not.toHaveBeenCalled();
    expect(screen.getByRole('button', { name: 'Ver como Bruno, só para ver' })).toBeEnabled();
  });

  it('o registro diz quem viu como quem, de quando a quando e se podia enviar', async () => {
    const base = pessoas();
    base.ver_como = [
      { id: 2, admin: 'Administrador', pessoa: 'Bruno', perfil: 'Supervisor', inicio: '26/12/2026 às 15:10',
        fim: null, como_terminou: null, agir: true, envios: 1 },
      { id: 1, admin: 'Administrador', pessoa: 'Ana', perfil: 'Encarregado', inicio: '26/12/2026 às 14:00',
        fim: '26/12/2026 às 14:20', como_terminou: 'Voltou ao Administrador', agir: false, envios: 0 }];
    vi.mocked(globalThis.fetch).mockImplementation(async () => new Response(JSON.stringify(base), { status: 200 }));
    abrirPessoas();
    const registro = (await screen.findByRole('heading', { name: 'Registro do "Ver como"' })).closest('section')!;
    const linhas = within(registro).getAllByRole('row').slice(1).map((l) => l.textContent);
    expect(linhas).toEqual([
      '26/12/2026 às 15:10AdministradorBruno (Supervisor)Ver e testar envios · 1 envioEm andamento, ou a sessão acabou sem a saída',
      '26/12/2026 às 14:00AdministradorAna (Encarregado)Só ver26/12/2026 às 14:20 · Voltou ao Administrador']);
  });

  it('sem uso, o registro diz que ninguém usou', async () => {
    abrirPessoas();
    expect(await screen.findByText('Ninguém usou o "Ver como" ainda.')).toBeInTheDocument();
  });
});

describe('os locais', () => {
  const dados: DadosDosLocais = {
    locais: [{ id: 5, nome: 'GL Armazém 1', centro_de_custo: '123', endereco: '', responsavel_id: null,
      responsavel: null, cliente_id: 9, cliente: 'Grupo GL', estado_id: 1, estado: 'BA', ativo: false,
      links: { estrutura: '/novo/cadastros/locais/5', passagem: '/passagem-de-turno/configuracao?client_id=5' } }],
    gestores: [{ id: 2, nome: 'Gustavo' }],
    clientes: [{ id: 9, nome: 'Grupo GL', ativo: false }, { id: 10, nome: 'Outro', ativo: true }],
    estados: [{ id: 1, nome: 'Bahia', ativo: true }, { id: 2, nome: 'Acre', ativo: false }],
    links: { empresas: '/novo/cadastros/empresas', clientes: '/novo/cadastros/clientes', estados: '/novo/cadastros/estados' },
  };

  it('mostra a lista como a antiga', () => {
    render(<MemoryRouter><Locais dados={dados} /></MemoryRouter>);
    expect(screen.getByText('CC 123')).toBeInTheDocument();
    expect(screen.getByText('sem gestor responsável')).toBeInTheDocument();
    expect(screen.getByText('inativo')).toBeInTheDocument();
    expect(screen.getByRole('link', { name: /Estrutura/ })).toHaveAttribute('href', '/cadastros/locais/5');
    expect(screen.getByRole('link', { name: /Configurar a passagem/ })).toHaveAttribute('href', '/passagem-de-turno/configuracao?client_id=5');
    // O cliente inativo só aparece no local que já está ligado a ele.
    const novo = screen.getByLabelText('Cliente', { selector: '#lclinovo' });
    expect(within(novo).queryByText('Grupo GL')).toBeNull();
    expect(within(screen.getByLabelText('Cliente', { selector: '#lcli5' })).getByText('Grupo GL')).toBeInTheDocument();
    // Os 27 estados valem no cadastro do local (teste de estresse): o que ainda
    // não está "em uso" também aparece na lista.
    expect(within(screen.getByLabelText('Estado', { selector: '#lestnovo' })).getByText('Acre')).toBeInTheDocument();
  });

  it('sem cliente, o aviso da antiga; sem local, o cadastro aberto', () => {
    render(<MemoryRouter><Locais dados={{ ...dados, locais: [], clientes: [] }} /></MemoryRouter>);
    expect(screen.getByText(/Para ligar as operações a um cliente/)).toBeInTheDocument();
    expect(screen.getByText('Cadastrar operação', { selector: 'summary' }).closest('details')).toHaveAttribute('open');
    expect(screen.getByText('Nenhuma operação ainda.')).toBeInTheDocument();
  });
});
