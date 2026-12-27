import { render, screen } from '@testing-library/react';
import { MemoryRouter } from 'react-router';
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import type { Eu } from '../api';
import { CascaCampo, passagemDoLocal } from './CascaCampo';

const EU = { primeiro_nome: 'Ana', nome: 'Ana Lima', perfil: 'Encarregado', csrf: 'x',
  links: { inicio: '/', avisos: '/avisos', trocar_senha: '/senha', seguranca: '/seguranca', sair: '/sair' } } as Eu;
const LINKS = { ler_qr: '/novo/app/ler-qr', site: '/novo/', instalar: '/app/instalar',
  passagem: '/novo/passagem-de-turno/turno', chamados: null };

beforeEach(() => {
  vi.spyOn(globalThis, 'fetch').mockImplementation(async () => new Response('{"pedido": null}', {
    status: 200, headers: { 'Content-Type': 'application/json' } }));
});
afterEach(() => vi.restoreAllMocks());

function abrir(endereco: string) {
  render(<MemoryRouter initialEntries={[endereco]}><CascaCampo eu={EU} links={LINKS}>conteúdo</CascaCampo></MemoryRouter>);
  return screen.getByText('Passagem').closest('a')!;
}

describe('a passagem a partir do aplicativo leva o local aberto (teste 360-3)', () => {
  it('o local do endereço do app vira o contrato da passagem', () => {
    expect(passagemDoLocal('/novo/passagem-de-turno/turno', '?local=5')).toBe('/novo/passagem-de-turno/turno?client_id=5');
    expect(passagemDoLocal('/novo/passagem-de-turno/turno?x=1', '?ponto=abc&local=12'))
      .toBe('/novo/passagem-de-turno/turno?x=1&client_id=12');
  });

  it('sem local (ou com um local que não é número) o endereço fica como veio', () => {
    expect(passagemDoLocal('/novo/passagem-de-turno/turno', '')).toBe('/novo/passagem-de-turno/turno');
    expect(passagemDoLocal('/novo/passagem-de-turno/turno', '?local=abc')).toBe('/novo/passagem-de-turno/turno');
    expect(passagemDoLocal('/novo/passagem-de-turno/turno?client_id=3', '?local=5'))
      .toBe('/novo/passagem-de-turno/turno?client_id=3');
  });

  it('a barra de baixo aponta a passagem do local em que a pessoa está', () => {
    expect(abrir('/app/turno?local=5')).toHaveAttribute('href', '/novo/passagem-de-turno/turno?client_id=5');
  });

  it('no início do app, sem local escolhido, o servidor decide (a chegada de hoje)', () => {
    expect(abrir('/app')).toHaveAttribute('href', '/novo/passagem-de-turno/turno');
  });
});
