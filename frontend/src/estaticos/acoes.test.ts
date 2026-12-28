// ``facilities/static/js/acoes.js``: o <form data-confirmar> pergunta na própria
// página (a caixa do navegador não aparece no aplicativo instalado).
import { within } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { afterAll, beforeAll, beforeEach, describe, expect, it, vi } from 'vitest';
import codigo from '../../../facilities/static/js/acoes.js?raw';

// Envio de verdade: o "submit" que chegou ao fim sem ninguém segurar.
let envios: (string | null)[] = [];
const contar = (ev: Event) => {
  if (ev.defaultPrevented) return;
  envios.push((ev as SubmitEvent).submitter?.getAttribute('value') ?? null);
  ev.preventDefault();
};

beforeAll(() => {
  new Function(codigo)();
  window.addEventListener('submit', contar);
});
afterAll(() => window.removeEventListener('submit', contar));

const tela = () => within(document.body);
const excluir = () => tela().getByRole('button', { name: 'Excluir' });

beforeEach(() => {
  envios = [];
  document.body.innerHTML = '<form data-confirmar="Excluir {nome}?" data-nome="Porta 2">'
    + '<input aria-label="Motivo" name="motivo" required value="quebrou">'
    + '<button type="submit" name="acao" value="excluir">Excluir</button></form>';
});

describe('data-confirmar', () => {
  it('pergunta na página e não envia antes da resposta', async () => {
    const caixa = vi.spyOn(window, 'confirm');
    await userEvent.click(excluir());
    const pergunta = tela().getByRole('alertdialog', { name: 'Confirmação' });
    expect(pergunta).toHaveTextContent('Excluir Porta 2?');
    expect(envios).toEqual([]);
    // Tocar de novo no botão do formulário não vale como "sim".
    await userEvent.click(excluir());
    expect(tela().getAllByRole('alertdialog')).toHaveLength(1);
    expect(envios).toEqual([]);
    expect(caixa).not.toHaveBeenCalled();
  });

  it('cancelar não envia', async () => {
    await userEvent.click(excluir());
    await userEvent.click(tela().getByRole('button', { name: 'Cancelar' }));
    expect(tela().queryByRole('alertdialog')).toBeNull();
    expect(envios).toEqual([]);
  });

  it('confirmar envia uma vez, com o mesmo botão; o próximo envio pergunta de novo', async () => {
    await userEvent.click(excluir());
    await userEvent.click(tela().getByRole('button', { name: 'Confirmar' }));
    expect(envios).toEqual(['excluir']);
    expect(tela().queryByRole('alertdialog')).toBeNull();
    await userEvent.click(excluir());
    expect(tela().getByRole('alertdialog')).toBeInTheDocument();
    expect(envios).toEqual(['excluir']);
  });

  it('campo que ficou inválido depois da pergunta: diz o motivo e não envia', async () => {
    await userEvent.click(excluir());
    await userEvent.clear(tela().getByLabelText('Motivo'));
    await userEvent.click(tela().getByRole('button', { name: 'Confirmar' }));
    expect(tela().getByRole('alert')).toHaveTextContent('Não foi enviado: confira os campos obrigatórios');
    expect(envios).toEqual([]);
  });
});
