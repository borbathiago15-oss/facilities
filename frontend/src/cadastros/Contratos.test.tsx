// Cliente › Contrato › Operação nas telas: contratos do cliente (criar, mover),
// o campo "Contrato" da operação, a marca de teste e a implantação travada.
import { render, screen, waitFor, within } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { MemoryRouter } from 'react-router';
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import { Clientes } from './Cadastros';
import { Equipe, NovoLocal } from './NovoContrato';
import type { DadosDaEquipe, DadosDosClientes } from './tipos';

let chamadas: { url: string; corpo: FormData }[] = [];
beforeEach(() => {
  chamadas = [];
  vi.spyOn(window, 'scrollTo').mockImplementation(() => {});
  vi.spyOn(globalThis, 'fetch').mockImplementation(async (url, init) => {
    chamadas.push({ url: String(url), corpo: init!.body as FormData });
    return new Response(JSON.stringify({ recados: [], destino: '/novo/cadastros/clientes' }), { status: 200 });
  });
});
afterEach(() => vi.restoreAllMocks());

const abrir = (no: React.ReactNode) => render(<MemoryRouter>{no}</MemoryRouter>);

const operacao = { id: 7, nome: 'Armazém 1', estado: 'BA', contrato: 'GL', contrato_id: 1 };
const clientes: DadosDosClientes = {
  clientes: [{
    id: 5, nome: 'GL', centro_custo: '', empresa_id: 1, gerente_id: null, gerente: null, ativo: true,
    prazo_pedido_insumo_horas: null, mostrar_nome_executor: false, regua: {}, prazos: {}, locais: [operacao],
    contratos: [
      { id: 1, nome: 'GL', ativo: true, unico: true, operacoes: [operacao] },
      { id: 2, nome: 'Frio', ativo: true, unico: false, operacoes: [] },
    ],
  }],
  empresas: [{ id: 1, nome: 'Trino', ativo: true }], gerentes: [], tipos_ocorrencia: [], prioridades: [],
  regua_padrao: {}, pode_mostrar_nome: true,
};

describe('os contratos do cliente', () => {
  it('cria um contrato e passa a operação para outro do mesmo cliente', async () => {
    abrir(<Clientes dados={clientes} />);
    await userEvent.type(screen.getByLabelText('Novo contrato de GL'), 'Swap');
    await userEvent.click(screen.getByRole('button', { name: 'Criar contrato' }));
    await waitFor(() => expect(chamadas).toHaveLength(1));
    expect(chamadas[0].url).toBe('/api/v1/cadastros/clientes/5/contratos');
    expect(chamadas[0].corpo.get('nome')).toBe('Swap');
    const linha = within(screen.getByTestId('contrato-1'));
    await userEvent.selectOptions(linha.getByLabelText('Passar Armazém 1 para o contrato'), '2');
    await userEvent.click(linha.getByRole('button', { name: 'Mover' }));
    await waitFor(() => expect(chamadas).toHaveLength(2));
    expect(chamadas[1].url).toBe('/api/v1/cadastros/operacoes/7/contrato');
    expect(chamadas[1].corpo.get('contrato_id')).toBe('2');
  });
});

describe('a operação nova', () => {
  it('leva o contrato novo e a marca de teste', async () => {
    abrir(<NovoLocal dados={{ cliente: { id: 5, nome: 'GL', logo: null }, estados: [{ id: 3, nome: 'Bahia' }], pode_logo: false,
      contratos: [{ id: 1, nome: 'GL' }], contrato_padrao_id: 1, passos: { atual: 2, local: null, cliente: { id: 5, nome: 'GL' } } }} />);
    await userEvent.type(screen.getByLabelText('Nome da operação'), 'Armazém 2');
    await userEvent.selectOptions(screen.getByLabelText('Estado'), '3');
    await userEvent.selectOptions(screen.getByLabelText('Contrato'), 'novo');
    await userEvent.type(screen.getByLabelText('Nome do contrato novo'), 'Swap');
    await userEvent.click(screen.getByLabelText('Operação de teste'));
    await userEvent.click(screen.getByRole('button', { name: 'Cadastrar e seguir para a estrutura' }));
    await waitFor(() => expect(chamadas).toHaveLength(1));
    expect(chamadas[0].corpo.get('contrato_novo')).toBe('Swap');
    expect(chamadas[0].corpo.get('contrato_id')).toBeNull();
    expect(chamadas[0].corpo.get('de_teste')).toBe('1');
  });
});

describe('a implantação', () => {
  const equipe: DadosDaEquipe = {
    local: { id: 9, nome: 'CD 9', cliente_id: 5 }, perfis: [['encarregado', 'Encarregado']], eu: { nome: 'Ana', e_admin: true },
    superiores: [], locais: [], clientes: [], convites: [], equipe: [], passos: { atual: 4, local: { id: 9, nome: 'CD 9' }, cliente: null },
    links: { concluir: '/novo/rotas/locais/9' },
  };

  it('incompleta fica travada, com o que falta, o que fazer e onde', () => {
    abrir(<Equipe dados={{ ...equipe, pendencias: [{ chave: 'escala', falta: 'Ninguém está escalado.', acao: 'Crie a rota.',
      link: '/novo/cadastros/centros/9?aba=rotas', rotulo_do_link: 'Abrir as rotas desta operação' }] }} />);
    const caixa = within(screen.getByTestId('implantacao'));
    expect(screen.getByTestId('implantacao')).toHaveTextContent('falta 1 item');
    expect(screen.getByTestId('implantacao')).toHaveTextContent('Ninguém está escalado. Crie a rota.');
    expect(caixa.getByRole('link', { name: 'Abrir as rotas desta operação' })).toBeInTheDocument();
    expect(caixa.getByRole('button', { name: 'Concluir a implantação' })).toBeDisabled();
  });

  it('completa conclui pelo servidor', async () => {
    abrir(<Equipe dados={{ ...equipe, pendencias: [] }} />);
    await userEvent.click(screen.getByRole('button', { name: 'Concluir a implantação' }));
    await waitFor(() => expect(chamadas).toHaveLength(1));
    expect(chamadas[0].url).toBe('/api/v1/cadastros/novo-contrato/9/concluir');
  });
});
