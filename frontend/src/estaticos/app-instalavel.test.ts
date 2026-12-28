// ``facilities/static/js/app-instalavel.js``: com algo digitado, o "Atualizar"
// da faixa de versão nova pergunta na própria faixa.
import { within } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { afterAll, beforeAll, beforeEach, describe, expect, it, vi } from 'vitest';
import codigo from '../../../facilities/static/js/app-instalavel.js?raw';

const recarregar = vi.fn();

beforeAll(() => {
  document.head.innerHTML = '<meta name="app-versao" content="1">';
  vi.stubGlobal('fetch', vi.fn(async () => new Response('{"versao": "2"}')));
  new Function('location', codigo)({ pathname: '/novo/', reload: recarregar });
});
afterAll(() => vi.unstubAllGlobals());

const tela = () => within(document.body);

async function faixa({ digitou }: { digitou: boolean }) {
  // Um envio zera o "há algo digitado" que sobrou do teste anterior.
  document.body.innerHTML = '<form></form><input aria-label="Observação">';
  document.querySelector('form')!.dispatchEvent(new Event('submit', { bubbles: true, cancelable: true }));
  if (digitou) await userEvent.type(tela().getByLabelText('Observação'), 'x');
  window.dispatchEvent(new Event('online'));
  return await vi.waitFor(() => tela().getByTestId('aviso-de-nova-versao'));
}

beforeEach(() => {
  recarregar.mockClear();
  vi.restoreAllMocks();
  vi.spyOn(document, 'hidden', 'get').mockReturnValue(false);
});

describe('versão nova do sistema', () => {
  it('nada digitado: atualiza direto, como antes', async () => {
    await faixa({ digitou: false });
    await userEvent.click(tela().getByRole('button', { name: 'Atualizar' }));
    await vi.waitFor(() => expect(recarregar).toHaveBeenCalledTimes(1));
  });

  it('com algo digitado, pergunta na faixa; cancelar não recarrega', async () => {
    const caixa = vi.spyOn(window, 'confirm');
    const quadro = await faixa({ digitou: true });
    await userEvent.click(tela().getByRole('button', { name: 'Atualizar' }));
    expect(tela().getByRole('alertdialog')).toHaveTextContent('ainda não foi salvo');
    expect(recarregar).not.toHaveBeenCalled();
    await userEvent.click(tela().getByRole('button', { name: 'Cancelar' }));
    expect(tela().queryByRole('alertdialog')).toBeNull();
    expect(quadro).toHaveTextContent('Nova versão do sistema disponível.');
    expect(recarregar).not.toHaveBeenCalled();
    expect(caixa).not.toHaveBeenCalled();
  });

  it('"Atualizar mesmo assim" recarrega uma vez', async () => {
    await faixa({ digitou: true });
    await userEvent.click(tela().getByRole('button', { name: 'Atualizar' }));
    await userEvent.click(tela().getByRole('button', { name: 'Atualizar mesmo assim' }));
    await vi.waitFor(() => expect(recarregar).toHaveBeenCalledTimes(1));
  });

  it('sem conexão, o botão diz por quê e nada é recarregado', async () => {
    await faixa({ digitou: true });
    await userEvent.click(tela().getByRole('button', { name: 'Atualizar' }));
    vi.spyOn(navigator, 'onLine', 'get').mockReturnValue(false);
    await userEvent.click(tela().getByRole('button', { name: 'Atualizar mesmo assim' }));
    expect(tela().getByRole('button', { name: 'Sem conexão agora' })).toBeInTheDocument();
    expect(recarregar).not.toHaveBeenCalled();
  });
});
