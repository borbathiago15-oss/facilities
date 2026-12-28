// Celular compartilhado do armazém: a troca de quem opera, o que cada registro
// leva ao servidor (também o guardado sem sinal) e o que a tela mostra.
import { QueryClient, QueryClientProvider } from '@tanstack/react-query';
import { render, screen } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { MemoryRouter, Route, Routes } from 'react-router';
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import type { Eu } from '../api';
import { PaginaOperador } from './Operador';
import { envioDoOperador, gravarOperador, lerOperador, type Operador, VALIDADE_DO_OPERADOR_MS } from './operador';
import { chegadaDe, comOperador, donoDaChegada } from './turno/regras';
import type { DadosDoTurno } from './turno/tipos';

const EU = { id: 7, primeiro_nome: 'Ana', nome: 'Ana Lima', perfil: 'Encarregado', csrf: 'x',
  links: { inicio: '/', avisos: '/avisos', trocar_senha: '/senha', seguranca: '/seguranca', sair: '/sair' } } as Eu;

const JOANA: Operador = { id: 31, local_id: 2, local: 'GL 2', chave: 'f4', nome: 'Joana Prado', user_id: null,
  funcionario_id: 4, rota_id: 11, rota: 'Limpeza', turno: '2º Turno', em: new Date().toISOString() };

const LISTA = { usuario: 7, locais: [{ id: 2, nome: 'GL 2',
  pessoas: [
    { chave: 'f4', nome: 'Joana Prado', funcao: 'ASG', user_id: null, funcionario_id: 4 },
    { chave: 'f5', nome: 'Bruno Lima', funcao: 'ASG', user_id: null, funcionario_id: 5 },
  ],
  rotas: [{ id: 11, nome: 'Limpeza', turno: '2º Turno', inicio: '14:00', fim: '22:00' }] }] };

let envios: { url: string; corpo: Record<string, unknown> }[] = [];
let semSinal = false;

beforeEach(() => {
  envios = [];
  semSinal = false;
  vi.spyOn(globalThis, 'fetch').mockImplementation(async (url, init) => {
    const endereco = String(url);
    if (init?.method === 'POST') {
      if (semSinal) throw new TypeError('sem rede');
      const corpo = JSON.parse(String(init.body));
      envios.push({ url: endereco, corpo });
      return new Response(JSON.stringify({ operador: { ...JOANA, chave: corpo.chave, nome: 'Bruno Lima' } }),
        { status: 201 });
    }
    if (endereco.endsWith('/campo/operadores')) return new Response(JSON.stringify(LISTA));
    if (endereco.endsWith('/campo/links')) {
      return new Response(JSON.stringify({ ler_qr: '/novo/app/ler-qr', site: '/novo/', instalar: '/app/instalar',
        passagem: null, chamados: null }));
    }
    return new Response('{"pedido": null}');
  });
});
afterEach(() => {
  vi.restoreAllMocks();
  localStorage.clear();
});

function abrir() {
  return render(
    <QueryClientProvider client={new QueryClient({ defaultOptions: { queries: { retry: false } } })}>
      <MemoryRouter initialEntries={['/app/operador']}>
        <Routes>
          <Route path="/app/operador" element={<PaginaOperador eu={EU} />} />
          <Route path="/app/turno" element={<p>o turno</p>} />
        </Routes>
      </MemoryRouter>
    </QueryClientProvider>,
  );
}

async function escolherBruno() {
  const u = userEvent.setup();
  await u.click(await screen.findByRole('radio', { name: /Bruno Lima/ }));
  await u.click(screen.getByRole('button', { name: 'Assumir o celular: Bruno Lima' }));
  expect(await screen.findByText('o turno')).toBeInTheDocument();
}

describe('quem está operando', () => {
  it('escolhe o nome e a rota sem sair do aplicativo; a troca vai ao servidor com a anterior', async () => {
    gravarOperador(7, JOANA);
    abrir();
    expect(await screen.findByTestId('operador-atual')).toHaveTextContent('Agora: Joana Prado, na rota Limpeza');
    await escolherBruno();
    expect(envios[0].url).toBe('/api/v1/campo/operador');
    expect(envios[0].corpo).toMatchObject({ local: 2, chave: 'f5', rota_id: 11, anterior: 31 });
    expect(lerOperador(7)?.nome).toBe('Bruno Lima');
  });

  it('sem sinal a troca fica no aparelho e vai junto de cada registro', async () => {
    semSinal = true;
    abrir();
    await escolherBruno();
    const op = lerOperador(7)!;
    expect([op.id, op.nome]).toEqual([null, 'Bruno Lima']);
    expect(envioDoOperador(op, 2)).toEqual({ operador: { local: 2, chave: 'f5', rota_id: 11, anterior: null, em: op.em } });
  });

  it('o registro leva quem estava operando; o de outra operação é da conta', () => {
    expect(envioDoOperador(JOANA, 2)).toEqual({ assumido_id: 31 });
    expect(envioDoOperador(JOANA, 9)).toEqual({});
    expect(envioDoOperador(null, 2)).toEqual({});
  });

  it('a escolha de ontem não vale hoje, nem vale para outra conta', () => {
    gravarOperador(7, JOANA);
    expect(lerOperador(8)).toBeNull();
    expect(lerOperador(7, Date.parse(JOANA.em) + VALIDADE_DO_OPERADOR_MS + 1)).toBeNull();
  });

  it('"Sua" é a tarefa da rota assumida e a chegada é a da pessoa, não a da conta', () => {
    const d = { usuario: 7, ocorrencias: [], pontos: {},
      tarefas: [{ id: 1, local_id: 2, rota_id: 11, minha: false }, { id: 2, local_id: 2, rota_id: 12, minha: true }],
      locais: [{ id: 2, nome: 'GL 2', entrada: 'QR', entrada_nome: 'Portaria', chegada: { hora: '06:00' },
                 chegadas_operadores: {} }] } as unknown as DadosDoTurno;
    const visto = comOperador(d, JOANA);
    expect(visto.tarefas.map((t) => t.minha)).toEqual([true, false]);
    expect(visto.locais[0].chegada).toBeNull();
    expect(donoDaChegada(7, JOANA, 2)).toBe('7-f4');
    expect(donoDaChegada(7, JOANA, 9)).toBe(7);
    expect(chegadaDe(donoDaChegada(7, JOANA, 2), visto.locais[0])).toBeNull();
    // Os dados do servidor (o turno anterior) não mudam.
    expect(d.tarefas[1].minha).toBe(true);
  });
});
