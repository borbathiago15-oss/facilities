// ``facilities/static/js/fila-offline.js``: descartar, "enviar mesmo assim" e o
// "Sair" com envio guardado perguntam na própria tela. Nada é apagado nem
// enviado sem o segundo toque.
import { within } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { afterAll, beforeAll, beforeEach, describe, expect, it, vi } from 'vitest';
import codigo from '../../../facilities/static/js/fila-offline.js?raw';

type Item = Record<string, unknown> & { id: string };

// Um IndexedDB do tamanho do que a fila usa (o jsdom não tem).
const guardados = new Map<string, Item>();
let apagados: string[] = [];
let aparelhoCheio = false;
const banco = {
  transaction() {
    let falhou = false;
    const t = {
      error: null as Error | null,
      oncomplete: null as (() => void) | null,
      onerror: null as (() => void) | null,
      objectStore: () => ({
        getAll: () => ({ result: [...guardados.values()].map((i) => structuredClone(i)) }),
        put: (i: Item) => {
          if (aparelhoCheio) falhou = true; else guardados.set(i.id, structuredClone(i));
          return { result: i.id };
        },
        delete: (id: string) => {
          if (aparelhoCheio) falhou = true; else { guardados.delete(id); apagados.push(id); }
          return { result: undefined };
        },
      }),
    };
    setTimeout(() => {
      if (!falhou) { t.oncomplete?.(); return; }
      t.error = new Error('cheio');
      t.onerror?.();
    }, 0);
    return t;
  },
};

// O servidor: sem resposta (sem sinal), a não ser que o teste ligue.
let comSinal = false;
let pedidos: string[] = [];
const servidor = async (url: string, opcoes?: RequestInit) => {
  if (!comSinal) throw new TypeError('sem rede');
  const json = (corpo: unknown) => new Response(JSON.stringify(corpo), { headers: { 'Content-Type': 'application/json' } });
  if (url === '/app/sessao') return json({ autenticado: true, user_id: 7, csrf: 'c' });
  pedidos.push(`${opcoes?.method} ${url}`);
  return json({ versao: 2 });
};

beforeAll(() => {
  document.head.innerHTML = '<meta name="usuario-id" content="7">';
  vi.stubGlobal('indexedDB', {
    open: () => {
      const pedido = { result: banco, onsuccess: null as (() => void) | null };
      setTimeout(() => pedido.onsuccess?.(), 0);
      return pedido;
    },
  });
  vi.stubGlobal('fetch', vi.fn(servidor));
  new Function(codigo)();
});
afterAll(() => vi.unstubAllGlobals());

let caixaDoNavegador: ReturnType<typeof vi.spyOn>;
let sairDeVerdade: ReturnType<typeof vi.spyOn>;
beforeEach(() => {
  vi.restoreAllMocks();
  guardados.clear();
  apagados = [];
  pedidos = [];
  aparelhoCheio = false;
  comSinal = false;
  document.querySelectorAll('.fila-painel-fundo, form').forEach((el) => el.remove());
  caixaDoNavegador = vi.spyOn(window, 'confirm');
  sairDeVerdade = vi.spyOn(HTMLFormElement.prototype, 'submit').mockImplementation(() => {});
});

function guardar(extra: Partial<Item> = {}) {
  guardados.set('a', { id: 'a', user_id: 7, tipo: 'auditoria', audit_id: 3, estado: 'conflito',
    rotulo: 'Auditoria do CD', criado_em: 1, corpo: {}, ...extra });
}

const painel = () => document.querySelector<HTMLElement>('.fila-painel');

async function abrirPainel() {
  const selo = await vi.waitFor(() => {
    const s = document.querySelector<HTMLElement>('.fila-selo');
    expect(s).not.toBeNull();
    return s!;
  });
  selo.click();
  return within(await vi.waitFor(() => { expect(painel()).not.toBeNull(); return painel()!; }));
}

describe('descartar o que está guardado', () => {
  it('pergunta no próprio item; cancelar devolve os botões e nada é apagado', async () => {
    guardar();
    const p = await abrirPainel();
    await userEvent.click(p.getByRole('button', { name: 'Descartar' }));
    const pergunta = p.getByRole('alertdialog', { name: 'Confirmação' });
    expect(pergunta).toHaveTextContent('Não dá para desfazer.');
    // O foco fica no "Cancelar": um Enter sem querer não apaga.
    expect(p.getByRole('button', { name: 'Cancelar' })).toHaveFocus();
    expect(p.queryByRole('button', { name: 'Descartar' })).toBeNull();
    expect(apagados).toEqual([]);
    await userEvent.click(p.getByRole('button', { name: 'Cancelar' }));
    expect(p.queryByRole('alertdialog')).toBeNull();
    expect(p.getByRole('button', { name: 'Descartar' })).toBeVisible();
    expect(apagados).toEqual([]);
    expect(caixaDoNavegador).not.toHaveBeenCalled();
  });

  it('"Sim, descartar" apaga uma vez', async () => {
    guardar();
    const p = await abrirPainel();
    await userEvent.click(p.getByRole('button', { name: 'Descartar' }));
    await userEvent.click(p.getByRole('button', { name: 'Sim, descartar' }));
    await vi.waitFor(() => expect(painel()).toBeNull());
    expect(apagados).toEqual(['a']);
  });

  it('se o aparelho não deixa apagar, o item diz o motivo e continua guardado', async () => {
    guardar();
    const p = await abrirPainel();
    await userEvent.click(p.getByRole('button', { name: 'Descartar' }));
    aparelhoCheio = true;
    await userEvent.click(p.getByRole('button', { name: 'Sim, descartar' }));
    await vi.waitFor(() => expect(p.getByRole('alert')).toHaveTextContent('Não foi possível descartar'));
    expect(guardados.has('a')).toBe(true);
    expect(p.getByRole('button', { name: 'Descartar' })).toBeVisible();
  });

  it('o aviso já enviado se dispensa com a mesma pergunta na tela', async () => {
    guardar({ estado: 'aviso' });
    const p = await abrirPainel();
    await userEvent.click(p.getByRole('button', { name: 'Dispensar' }));
    expect(p.getByRole('alertdialog')).toHaveTextContent('Dispensar este aviso?');
    expect(apagados).toEqual([]);
    await userEvent.click(p.getByRole('button', { name: 'Sim, dispensar' }));
    await vi.waitFor(() => expect(apagados).toEqual(['a']));
  });
});

describe('"Enviar mesmo assim"', () => {
  it('não muda nem envia nada antes do "Sim", nem ao cancelar', async () => {
    guardar();
    const p = await abrirPainel();
    comSinal = true;
    await userEvent.click(p.getByRole('button', { name: 'Enviar mesmo assim' }));
    expect(p.getByRole('alertdialog')).toHaveTextContent('POR CIMA');
    await userEvent.click(p.getByRole('button', { name: 'Cancelar' }));
    expect(guardados.get('a')).toMatchObject({ estado: 'conflito' });
    expect(guardados.get('a')!.forcar).toBeUndefined();
    expect(pedidos).toEqual([]);
  });

  it('confirmado, envia uma vez e sai da fila', async () => {
    guardar();
    const p = await abrirPainel();
    comSinal = true;
    await userEvent.click(p.getByRole('button', { name: 'Enviar mesmo assim' }));
    await userEvent.click(p.getByRole('button', { name: 'Sim, enviar mesmo assim' }));
    await vi.waitFor(() => expect(guardados.size).toBe(0));
    expect(pedidos).toEqual(['PUT /audits/3']);
  });

  it('a falha de guardar o pedido aparece no item', async () => {
    guardar();
    const p = await abrirPainel();
    await userEvent.click(p.getByRole('button', { name: 'Enviar mesmo assim' }));
    aparelhoCheio = true;
    await userEvent.click(p.getByRole('button', { name: 'Sim, enviar mesmo assim' }));
    await vi.waitFor(() => expect(p.getByRole('alert')).toHaveTextContent('Não foi possível preparar o envio'));
    expect(guardados.get('a')).toMatchObject({ estado: 'conflito' });
    // "Tentar de novo" também não fica sem resposta.
    await userEvent.click(p.getByRole('button', { name: 'Tentar de novo' }));
    await vi.waitFor(() => expect(p.getByRole('alert')).toHaveTextContent('Não foi possível preparar o envio'));
  });
});

describe('"Sair" com envio guardado', () => {
  function formularioDeSair() {
    document.body.insertAdjacentHTML('beforeend',
      '<form method="post" action="/logout"><button type="submit">Sair</button></form>');
    return within(document.body).getByRole('button', { name: 'Sair' });
  }
  const pergunta = () => vi.waitFor(() => within(document.body).getByRole('alertdialog', { name: 'Confirmação' }));

  it('pergunta na tela; "Cancelar" fica no sistema', async () => {
    guardar({ estado: 'pendente' });
    await userEvent.click(formularioDeSair());
    const quadro = await pergunta();
    expect(quadro).toHaveTextContent('Há 1 envio guardado neste aparelho, ainda sem subir.');
    expect(sairDeVerdade).not.toHaveBeenCalled();
    await userEvent.click(within(quadro).getByRole('button', { name: 'Cancelar' }));
    expect(painel()).toBeNull();
    expect(sairDeVerdade).not.toHaveBeenCalled();
    expect(guardados.size).toBe(1);
    expect(caixaDoNavegador).not.toHaveBeenCalled();
  });

  it('"Sair mesmo assim" sai uma vez e mantém o envio guardado', async () => {
    guardar({ estado: 'pendente' });
    const sair = formularioDeSair();
    await userEvent.click(sair);
    const primeira = await pergunta();
    // Tocar de novo em "Sair" não empilha perguntas nem sai duas vezes.
    sair.click();
    await vi.waitFor(() => expect(primeira.isConnected).toBe(false));
    expect(document.querySelectorAll('.fila-pergunta')).toHaveLength(1);
    expect(sairDeVerdade).not.toHaveBeenCalled();
    await userEvent.click(within(await pergunta()).getByRole('button', { name: 'Sair mesmo assim' }));
    await vi.waitFor(() => expect(sairDeVerdade).toHaveBeenCalledTimes(1));
    expect(guardados.size).toBe(1);
  });

  it('sem nada guardado, sai sem perguntar', async () => {
    await userEvent.click(formularioDeSair());
    await vi.waitFor(() => expect(sairDeVerdade).toHaveBeenCalledTimes(1));
    expect(within(document.body).queryByRole('alertdialog')).toBeNull();
  });
});
