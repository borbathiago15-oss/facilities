import { QueryClient, QueryClientProvider, useQuery } from '@tanstack/react-query';
import { render, screen, waitFor } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { useState } from 'react';
import { Link, MemoryRouter } from 'react-router';
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import { ErroDaApi, type Eu } from './api';
import { useEuEmDia, useTelaSemAcesso } from './App';
import { FaixaVerComo } from './VerComo';

const EU: Eu = {
  id: 1, nome: 'Ana Souza', primeiro_nome: 'Ana', perfil: 'Supervisor', papel: 'supervisor',
  cliente: false, avisos_nao_lidos: 1, csrf: 'tok', versao: 'v1',
  links: { inicio: '/novo/', avisos: '/novo/avisos', trocar_senha: '/novo/trocar-senha',
    seguranca: '/novo/conta/seguranca', sair: '/logout' },
  menu: [],
};
const HA_DOIS_MINUTOS = () => Date.now() - 120_000;

let buscas = 0;
let resposta: () => Promise<Response>;
beforeEach(() => {
  buscas = 0;
  resposta = async () => new Response(JSON.stringify({ ...EU, avisos_nao_lidos: 4 }),
    { status: 200, headers: { 'Content-Type': 'application/json' } });
  vi.spyOn(globalThis, 'fetch').mockImplementation(async (url) => {
    if (String(url) !== '/api/v1/eu') throw new Error(`pedido inesperado: ${String(url)}`);
    buscas += 1;
    return resposta();
  });
});
afterEach(() => vi.restoreAllMocks());

function Tela() {
  useEuEmDia();
  return <Link to="/chamados/">Chamados</Link>;
}

function montar(sabidoEm: number) {
  const cliente = new QueryClient();
  cliente.setQueryData(['eu'], EU, { updatedAt: sabidoEm });
  render(
    <QueryClientProvider client={cliente}>
      <MemoryRouter initialEntries={['/']}><Tela /></MemoryRouter>
    </QueryClientProvider>,
  );
  return cliente;
}
const avisos = (cliente: QueryClient) => cliente.getQueryData<Eu>(['eu'])?.avisos_nao_lidos;

describe('o sino em dia ao trocar de tela', () => {
  it('o que a casca sabe há mais de um minuto é buscado de novo na troca de tela', async () => {
    const cliente = montar(Date.now());
    expect(buscas).toBe(0);
    cliente.setQueryData(['eu'], EU, { updatedAt: HA_DOIS_MINUTOS() });
    await userEvent.setup().click(screen.getByRole('link', { name: 'Chamados' }));
    await waitFor(() => expect(avisos(cliente)).toBe(4));
    expect(buscas).toBe(1);
  });

  it('o que acabou de chegar não é buscado de novo', async () => {
    const cliente = montar(Date.now());
    await userEvent.setup().click(screen.getByRole('link', { name: 'Chamados' }));
    expect(buscas).toBe(0);
    expect(avisos(cliente)).toBe(1);
  });

  it('sem sinal, fica com o que tem — sem erro na tela', async () => {
    resposta = async () => { throw new TypeError('Failed to fetch'); };
    const cliente = montar(HA_DOIS_MINUTOS());
    await waitFor(() => expect(buscas).toBe(1));
    await Promise.resolve();
    expect(avisos(cliente)).toBe(1);
    expect(cliente.getQueryState(['eu'])?.status).toBe('success');
  });
});

// "Ver como" (27/12/2026): na tela a que a pessoa vista não tem acesso, a
// faixa do modo não some nem fica muda — diz de quem é a falta de acesso e o
// que fazer.
describe('a faixa do "Ver como" na tela sem acesso', () => {
  const MODO = { pessoa: 'Sílvia Supervisora', perfil: 'Supervisor', admin: 'Administrador', agir: false,
    desde: '27/12/2026 às 09:10', sair: '/api/v1/ver-como/sair' };

  function TelaQueLe({ status }: { status: number }) {
    const q = useQuery({
      queryKey: ['tela', status], retry: false, gcTime: 0,
      queryFn: async (): Promise<string> => {
        if (status === 200) return 'Equipe do dia';
        throw new ErroDaApi(status, status === 403 ? 'Esta operação não está entre as suas operações.' : 'Algo deu errado. Tente de novo.');
      },
    });
    if (q.isPending) return <p>Carregando…</p>;
    return <p data-testid="tela">{q.isError ? q.error.message : q.data}</p>;
  }

  function Sistema() {
    const [status, setStatus] = useState(403);
    const semAcesso = useTelaSemAcesso();
    return (
      <>
        <FaixaVerComo modo={MODO} semAcesso={semAcesso} inicio="/novo/" />
        <button type="button" onClick={() => setStatus(200)}>Abrir a equipe</button>
        <button type="button" onClick={() => setStatus(500)}>Abrir a tela com defeito</button>
        <TelaQueLe key={status} status={status} />
      </>
    );
  }

  function abrir() {
    render(<QueryClientProvider client={new QueryClient()}><Sistema /></QueryClientProvider>);
  }

  it('continua na tela, diz que a pessoa vista não tem acesso e traz a ação', async () => {
    abrir();
    await waitFor(() => expect(screen.getByTestId('tela')).toHaveTextContent('Esta operação não está entre as suas operações.'));
    const faixa = screen.getByRole('region', { name: 'Modo Ver como' });
    expect(faixa).toHaveTextContent('está vendo o sistema como Sílvia Supervisora (Supervisor)');
    await waitFor(() => expect(screen.getByTestId('ver-como-sem-acesso')).toHaveTextContent(
      'Sílvia Supervisora não tem acesso a esta tela. Volte ao início ou saia do Ver como (botão “Voltar ao Administrador”).'));
    expect(screen.getByRole('link', { name: 'Voltar ao início' })).toHaveAttribute('href', '/novo/');
    expect(screen.getByRole('button', { name: 'Voltar ao Administrador' })).toBeEnabled();
  });

  it('ao abrir uma tela a que a pessoa tem acesso, o aviso sai e a faixa fica', async () => {
    abrir();
    await waitFor(() => expect(screen.getByTestId('ver-como-sem-acesso')).toBeInTheDocument());
    await userEvent.setup().click(screen.getByRole('button', { name: 'Abrir a equipe' }));
    await waitFor(() => expect(screen.getByTestId('tela')).toHaveTextContent('Equipe do dia'));
    await waitFor(() => expect(screen.queryByTestId('ver-como-sem-acesso')).toBeNull());
    expect(screen.getByRole('region', { name: 'Modo Ver como' })).toBeInTheDocument();
    expect(screen.queryByRole('link', { name: 'Voltar ao início' })).toBeNull();
  });

  it('erro que não é de acesso não acusa falta de acesso', async () => {
    abrir();
    await userEvent.setup().click(screen.getByRole('button', { name: 'Abrir a tela com defeito' }));
    await waitFor(() => expect(screen.getByTestId('tela')).toHaveTextContent('Algo deu errado. Tente de novo.'));
    await waitFor(() => expect(screen.queryByTestId('ver-como-sem-acesso')).toBeNull());
  });
});
