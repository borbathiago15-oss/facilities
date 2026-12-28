import { QueryClient, QueryClientProvider } from '@tanstack/react-query';
import { render, screen, waitFor } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { Link, MemoryRouter, Route, Routes } from 'react-router';
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import { App } from '../App';
import { Integracao } from './Integracao';
import { PaginaIntegracao } from './paginas';
import type { DadosDaIntegracao } from './tipos';

const SEGREDO = 'fac_1a2b3c4d_SEGREDO-que-so-aparece-uma-vez';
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
    if (String(url) === '/api/v1/admin/integracao/' && (!init || !init.method || init.method === 'GET')) {
      leituras += 1;
      return new Response(JSON.stringify(dados()), { status: 200 });
    }
    const r = respostas[String(url)] || { status: 200, corpo: { recados: [], destino: '/novo/admin/integracao/' } };
    return new Response(JSON.stringify(r.corpo), { status: r.status });
  });
});
afterEach(() => vi.restoreAllMocks());

function dados(extra: Partial<DadosDaIntegracao> = {}): DadosDaIntegracao {
  return {
    chaves: [
      { id: 1, nome: 'Produção', prefixo: 'fac_1a2b3c4d_…', locais: 'todas as operações', criada_em: '01/10/2026', ultimo_uso_em: '02/11/2026 08:00', ativa: true },
      { id: 2, nome: 'Teste', prefixo: 'fac_9f9f9f9f_…', locais: 'CD 1, CD 2', criada_em: '02/09/2026', ultimo_uso_em: null, ativa: false }],
    acessos: [{ id: 7, em: '02/11/2026 08:00', chave: 'chave inválida', rota: 'locais', parametros: '', status: 401, itens: '' }],
    locais: [{ id: 3, nome: 'CD 1', ativa: true }, { id: 4, nome: 'CD 2', ativa: true }], ...extra };
}

function abrirPagina() {
  return render(
    <QueryClientProvider client={new QueryClient()}>
      <MemoryRouter initialEntries={['/admin/integracao/']}>
        <Routes>
          <Route path="/admin/integracao" element={<><PaginaIntegracao /><Link to="/outra">Sair daqui</Link></>} />
          <Route path="/outra" element={<Link to="/admin/integracao/">Voltar</Link>} />
        </Routes>
      </MemoryRouter>
    </QueryClientProvider>);
}

describe('as chaves da integração', () => {
  it('mostra a lista como a antiga, sem o texto de chave nenhuma', () => {
    render(<MemoryRouter><Integracao dados={dados()} nova={null} aoCriar={() => {}} /></MemoryRouter>);
    expect(screen.getByText('fac_1a2b3c4d_…')).toBeInTheDocument();
    // Cada informação no seu pedaço, com o rótulo dela (sem " · " solto).
    expect(screen.getByText('Lê: todas as operações')).toBeInTheDocument();
    expect(screen.getByText('Criada em 01/10/2026')).toBeInTheDocument();
    expect(screen.getByText('Último uso: 02/11/2026 08:00')).toBeInTheDocument();
    expect(screen.getByText('Lê: CD 1, CD 2')).toBeInTheDocument();
    expect(screen.getByText('Criada em 02/09/2026')).toBeInTheDocument();
    // A chave que nunca foi usada diz isso (não fica sem a informação).
    expect(screen.getByText('Ainda não foi usada')).toBeInTheDocument();
    expect(screen.getByText('revogada')).toBeInTheDocument();
    expect(screen.getAllByRole('button', { name: 'Revogar' })).toHaveLength(1);
    // O acesso recusado: sem parâmetro, e sem itens para contar — "Sem
    // dados", que não é zero. No celular cada dado leva o rótulo dele.
    const acesso = screen.getByText('chave inválida').closest('tr')!;
    expect([...acesso.querySelectorAll('td')].map((td) => [td.dataset.rot, td.textContent])).toEqual([
      ['Quando', '02/11/2026 08:00'], ['Chave', 'chave inválida'], ['Rota', 'locais'],
      ['Parâmetros', 'nenhum'], ['Resposta', '401'], ['Itens', 'Sem dados']]);
    expect(acesso.closest('table')).toHaveClass('tab-cartao');
    expect(screen.queryByText(/Copie agora/)).toBeNull();
    // Lista curta: sem campo de busca.
    expect(screen.queryByRole('search')).toBeNull();
  });

  it('a leitura que voltou vazia mostra zero; a operação desativada é marcada', () => {
    render(<MemoryRouter><Integracao nova={null} aoCriar={() => {}} dados={dados({
      acessos: [{ id: 8, em: '02/11/2026 09:00', chave: 'Produção', rota: 'chamados', parametros: 'desde=2026-11-01', status: 200, itens: 0 }],
      locais: [{ id: 3, nome: 'CD 1', ativa: true }, { id: 4, nome: 'CD 2', ativa: false }] })} /></MemoryRouter>);
    const acesso = screen.getByText('chamados').closest('tr')!;
    expect(acesso.querySelector('[data-rot="Itens"]')).toHaveTextContent(/^0$/);
    expect(acesso.querySelector('[data-rot="Parâmetros"]')).toHaveTextContent('desde=2026-11-01');
    expect(screen.getByLabelText(/CD 2/).closest('label')).toHaveTextContent('CD 2(desativada)');
    expect(screen.getByLabelText(/CD 1/).closest('label')).toHaveTextContent(/^CD 1$/);
  });

  it('vazia: diz por quê e o que fazer', () => {
    render(<MemoryRouter><Integracao dados={dados({ chaves: [], acessos: [], locais: [] })} nova={null} aoCriar={() => {}} /></MemoryRouter>);
    expect(screen.getByText('Nenhuma chave criada ainda. Sem chave, nenhum sistema externo lê os dados. Use "Criar chave" abaixo para liberar a leitura ao Trino Intelligence.')).toBeInTheDocument();
    expect(screen.getByText('Nenhum acesso ainda: nenhum sistema usou uma chave. Os acessos aparecem aqui assim que o Trino Intelligence fizer a primeira leitura.')).toBeInTheDocument();
    expect(screen.getByText('Nenhuma operação cadastrada ainda. Cadastre em Cadastros antes de criar uma chave por operação.')).toBeInTheDocument();
  });

  it('lista longa tem busca: nos acessos e nas operações da chave', async () => {
    const acessos = Array.from({ length: 9 }, (_, i) => ({
      id: i + 1, em: `0${i + 1}/11/2026 08:00`, chave: i === 4 ? 'Homologação' : 'Produção',
      rota: i === 4 ? 'rotas' : 'chamados', parametros: '', status: 200, itens: i }));
    const locais = Array.from({ length: 9 }, (_, i) => ({ id: i + 1, nome: i === 2 ? 'Armazém Sul' : `CD ${i + 1}`, ativa: true }));
    render(<MemoryRouter><Integracao dados={dados({ acessos, locais })} nova={null} aoCriar={() => {}} /></MemoryRouter>);
    expect(screen.getByTestId('busca-acesso-achados')).toHaveTextContent('9 acessos');
    await userEvent.type(screen.getByLabelText('Buscar acesso'), 'homologacao');
    expect(screen.getByTestId('busca-acesso-achados')).toHaveTextContent('1 de 9 acessos');
    expect(screen.getAllByRole('row')).toHaveLength(2);          // o cabeçalho e o achado
    expect(screen.getByText('Homologação')).toBeInTheDocument();
    await userEvent.clear(screen.getByLabelText('Buscar acesso'));
    await userEvent.type(screen.getByLabelText('Buscar acesso'), 'xpto');
    expect(screen.getByTestId('busca-sem-resultado')).toHaveTextContent('Nada encontrado com “xpto”. Confira a grafia ou busque por outro dado: chave, rota, parâmetro ou resposta.');
    // As operações: a que a busca esconde continua no formulário, marcada.
    await userEvent.click(screen.getByText('Criar chave', { selector: 'summary' }));
    await userEvent.click(screen.getByLabelText(/CD 1/));
    await userEvent.type(screen.getByLabelText('Buscar operação'), 'armazem');
    expect(screen.getByTestId('busca-operacao-achados')).toHaveTextContent('1 de 9 operações');
    expect(screen.getByLabelText(/Armazém Sul/).closest('label')).not.toHaveClass('d-none');
    const escondida = document.querySelector<HTMLInputElement>('input[name="client_id"][value="1"]')!;
    expect(escondida.closest('label')).toHaveClass('d-none');
    expect(escondida.checked).toBe(true);
  });

  it('a chave nova aparece uma vez, só na memória da tela, e some ao sair', async () => {
    respostas['/api/v1/admin/integracao/'] = { status: 200, corpo: {
      recados: [], destino: '/novo/admin/integracao/', chave: { nome: 'Nova', texto: SEGREDO } } };
    const espiaGuardar = vi.spyOn(Storage.prototype, 'setItem');
    const espiaHistorico = vi.spyOn(window.history, 'pushState');
    const espiaLog = vi.spyOn(console, 'log');
    abrirPagina();
    await screen.findByText('Produção');
    await userEvent.click(screen.getByText('Criar chave', { selector: 'summary' }));
    await userEvent.type(screen.getByLabelText('Nome'), 'Nova');
    await userEvent.click(screen.getByLabelText(/Todas as operações/));
    await userEvent.click(screen.getByRole('button', { name: 'Criar chave' }));
    expect(await screen.findByText(SEGREDO)).toBeInTheDocument();
    expect(screen.getByText('Chave "Nova" criada. Copie agora: ela não aparece de novo.')).toBeInTheDocument();
    const envio = chamadas.find((c) => c.init?.method === 'POST')!;
    expect(envio.url).toBe('/api/v1/admin/integracao/');
    expect((envio.init!.body as FormData).get('todos')).toBe('1');
    // A lista é lida de novo (a chave nova entra nela, só com o prefixo).
    await waitFor(() => expect(leituras).toBe(2));
    expect(screen.getByText(SEGREDO)).toBeInTheDocument();
    // Nada guardado no aparelho, no histórico nem no console.
    for (const espia of [espiaGuardar, espiaHistorico, espiaLog]) {
      expect(JSON.stringify(espia.mock.calls)).not.toContain(SEGREDO);
    }
    expect(JSON.stringify(window.history.state)).not.toContain(SEGREDO);
    // Saiu e voltou: a chave não aparece de novo.
    await userEvent.click(screen.getByRole('link', { name: 'Sair daqui' }));
    await userEvent.click(await screen.findByRole('link', { name: 'Voltar' }));
    await screen.findByText('Produção');
    expect(screen.queryByText(SEGREDO)).toBeNull();
    expect(screen.queryByText(/Copie agora/)).toBeNull();
  });

  it('a recusa volta à tela com o recado, sem chave', async () => {
    respostas['/api/v1/admin/integracao/'] = { status: 400, corpo: {
      error: 'Dê um nome à chave (ex.: Trino Intelligence — produção).',
      recados: [{ tipo: 'danger', texto: 'Dê um nome à chave (ex.: Trino Intelligence — produção).' }],
      destino: '/novo/admin/integracao/' } };
    abrirPagina();
    await screen.findByText('Produção');
    await userEvent.click(screen.getByText('Criar chave', { selector: 'summary' }));
    await userEvent.type(screen.getByLabelText('Nome'), ' ');
    await userEvent.click(screen.getByRole('button', { name: 'Criar chave' }));
    expect(await screen.findByText('Dê um nome à chave (ex.: Trino Intelligence — produção).')).toBeInTheDocument();
    expect(screen.queryByText(/Copie agora/)).toBeNull();
  });

  it('revogar vai ao mesmo caminho da antiga e esquece a chave mostrada', async () => {
    respostas['/api/v1/admin/integracao/'] = { status: 200, corpo: {
      recados: [], destino: '/novo/admin/integracao/', chave: { nome: 'Nova', texto: SEGREDO } } };
    respostas['/api/v1/admin/integracao/1/revogar'] = { status: 200, corpo: {
      recados: [{ tipo: 'success', texto: 'Chave "Produção" revogada: deixa de funcionar agora.' }], destino: '/novo/admin/integracao/' } };
    abrirPagina();
    await screen.findByText('Produção');
    await userEvent.click(screen.getByText('Criar chave', { selector: 'summary' }));
    await userEvent.type(screen.getByLabelText('Nome'), 'Nova');
    await userEvent.click(screen.getByRole('button', { name: 'Criar chave' }));
    await screen.findByText(SEGREDO);
    await userEvent.click(screen.getByRole('button', { name: 'Revogar' }));
    expect(await screen.findByText('Chave "Produção" revogada: deixa de funcionar agora.')).toBeInTheDocument();
    expect(chamadas.some((c) => c.url === '/api/v1/admin/integracao/1/revogar' && c.init?.method === 'POST')).toBe(true);
    expect(screen.queryByText(SEGREDO)).toBeNull();
  });

  it('abre pelo seu pedaço do build, dentro da casca', async () => {
    respostas['/api/v1/eu'] = { status: 200, corpo: {
      id: 1, nome: 'Admin', primeiro_nome: 'Admin', perfil: 'Administrador', papel: 'master', cliente: false,
      avisos_nao_lidos: 0, menu: [], csrf: 'x', versao: '1',
      links: { inicio: '/', avisos: '/avisos', trocar_senha: '/t', seguranca: '/s', sair: '/sair' } } };
    render(
      <QueryClientProvider client={new QueryClient()}>
        <MemoryRouter initialEntries={['/admin/integracao/']}><App /></MemoryRouter>
      </QueryClientProvider>);
    expect(await screen.findByRole('heading', { name: 'Integração com o Trino Intelligence' })).toBeInTheDocument();
    expect(document.querySelector('[data-tela-pronta="integracao"]')).not.toBeNull();
  });
});
