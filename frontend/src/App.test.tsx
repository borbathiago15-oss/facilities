import { QueryClient, QueryClientProvider } from '@tanstack/react-query';
import { render, screen, waitFor } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { Link, MemoryRouter } from 'react-router';
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import type { Eu } from './api';
import { useEuEmDia } from './App';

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
