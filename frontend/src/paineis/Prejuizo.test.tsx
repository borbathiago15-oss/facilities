import { render, screen, within } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { MemoryRouter, Route, Routes, useLocation } from 'react-router';
import { describe, expect, it } from 'vitest';
import { Prejuizo } from './Prejuizo';
import type { DadosDoPrejuizo, OperacaoDoPrejuizo, RegistroDoPrejuizo, ResumoDoPrejuizo } from './tipos';

function Onde() {
  const l = useLocation();
  return <span data-testid="onde">{l.pathname + l.search}</span>;
}

function abrir(no: React.ReactNode) {
  return render(
    <MemoryRouter initialEntries={['/painel/prejuizo']}>
      <Routes><Route path="*" element={<>{no}<Onde /></>} /></Routes>
    </MemoryRouter>);
}

const resumo = (extra: Partial<ResumoDoPrejuizo> = {}): ResumoDoPrejuizo => ({
  total_texto: 'R$ 280,00', estado: 'valor', valor: 280, informado: 'R$ 100,00', estimado: 'R$ 180,00',
  n_informado: 1, n_estimado: 1, sem_valor: 1, faltas: 4, cobertas: 3, sem_cobertura: 1, atrasos: 2,
  presencas: 10, dias_lancados: 5, ...extra,
});

const SEM_NADA = resumo({
  total_texto: 'Sem dados', estado: 'sem_dados', valor: null, informado: 'R$ 0,00', estimado: 'R$ 0,00',
  n_informado: 0, n_estimado: 0, sem_valor: 0, faltas: 0, cobertas: 0, sem_cobertura: 0, atrasos: 0, presencas: 0, dias_lancados: 0,
});

const operacao = (extra: Partial<OperacaoDoPrejuizo>): OperacaoDoPrejuizo => ({
  ...resumo(), id: 1, operacao: 'Armazém 1', referencia: 'R$ 180,00', url_referencia: '/novo/centros/1',
  url_mes: '/novo/equipes/locais/1/mes?m=2026-11', ...extra,
});

const registro = (extra: Partial<RegistroDoPrejuizo>): RegistroDoPrejuizo => ({
  id: 10, data: '03/11/2026', local_id: 1, operacao: 'Armazém 1', posto: 'Portaria', faltou: 'Ana', cobriu: 'Bia',
  causa: 'atestado', causa_rotulo: 'Atestado', motivo: 'atestado entregue', observacao: null, valor_texto: 'R$ 100,00',
  origem: 'informado', origem_rotulo: 'Informado no lançamento', registrado_por: 'Sueli', registrado_em: '03/11/2026 08:00',
  url: '/novo/equipes/locais/1/mes?m=2026-11', ...extra,
});

function dados(extra: Partial<DadosDoPrejuizo> = {}): DadosDoPrejuizo {
  return {
    de: '2026-10-07', ate: '2026-11-05', de_br: '07/10/2026', ate_br: '05/11/2026', contrato: null, local: null,
    opcoes: {
      contratos: [{ id: 1, nome: 'Grupo GL' }, { id: 2, nome: 'Outro' }],
      operacoes: [{ id: 1, nome: 'Grupo GL · Armazém 1', contrato_id: 1 }, { id: 2, nome: 'Outro · Swap', contrato_id: 2 }],
    },
    de_teste_fora: 1, operacoes_no_filtro: 2, destaque: resumo(),
    incompleto: ['1 cobertura sem valor'],
    comparacao: { sentido: 'sobe', texto: 'R$ 80,00 a mais que no período anterior.', periodo: '07/09/2026 a 06/10/2026', anterior: resumo() },
    passo: 'por semana', serie: [{ ...resumo(), rotulo: '07/10 a 13/10' }, { ...SEM_NADA, rotulo: '14/10 a 20/10' }],
    causas: [
      { codigo: 'atestado', rotulo: 'Atestado', coberturas: 2, total_texto: 'R$ 280,00', valor: 280, informado: 'R$ 100,00', estimado: 'R$ 180,00', sem_valor: 0, parte: 100 },
      { codigo: 'nao_informada', rotulo: 'Causa não informada', coberturas: 1, total_texto: 'Sem valor informado', valor: null, informado: 'R$ 0,00', estimado: 'R$ 0,00', sem_valor: 1, parte: null },
    ],
    grupos: [
      { grupo: 'Grupo GL', resumo: resumo(), linhas: [operacao({})] },
      { grupo: 'Outro', resumo: SEM_NADA, linhas: [operacao({ ...SEM_NADA, id: 2, operacao: 'Swap', referencia: null, url_referencia: '/novo/centros/2' })] },
    ],
    registros: [
      registro({}),
      registro({ id: 11, faltou: 'Caio', causa: 'nao_informada', causa_rotulo: 'Causa não informada', valor_texto: null, origem: 'sem_valor', origem_rotulo: 'Sem valor' }),
    ],
    total_de_registros: 2,
    material: { total_texto: 'Nenhuma saída registrada', saidas: 0, sem_preco: 0, linhas: [] },
    lacunas: [{ chave: 'sem_valor', texto: '1 cobertura sem valor: ficou fora da soma.', fazer: 'Informe o valor de referência.' }],
    planilha: '/painel/prejuizo/arquivo.xlsx?de=2026-10-07&ate=2026-11-05', ...extra,
  };
}

describe('Prejuízo e causa', () => {
  it('diz o total, se está incompleto, o que mais pesou e onde falta dado', () => {
    abrir(<Prejuizo dados={dados()} />);
    const total = screen.getByTestId('custo-total');
    expect(total).toHaveTextContent('R$ 280,00');
    expect(total).toHaveTextContent('Informado: R$ 100,00 · Estimado: R$ 180,00');
    expect(screen.getByTestId('incompleto')).toHaveTextContent('Total incompleto: 1 cobertura sem valor.');
    expect(screen.getByTestId('em-um-minuto')).toHaveTextContent('Causa que mais pesou: Atestado (R$ 280,00, 100% do custo).');
    expect(screen.getByTestId('lacuna-sem_valor')).toHaveTextContent('O que fazer: Informe o valor de referência.');
    expect(screen.getByTestId('de-teste-fora')).toHaveTextContent('1 operação de teste ficou fora deste painel');
    expect(screen.getByRole('link', { name: /Planilha/ })).toHaveAttribute('href', '/painel/prejuizo/arquivo.xlsx?de=2026-10-07&ate=2026-11-05');
  });

  it('o que não se sabe não vira zero nem barra', () => {
    abrir(<Prejuizo dados={dados()} />);
    const semDados = screen.getByTestId('operacao-2');
    expect(semDados.querySelector('[data-rot="Custo"]')).toHaveTextContent('Sem dados');
    expect(semDados.querySelector('[data-rot="Faltas"]')).toHaveTextContent('Sem dados');
    expect(semDados.querySelector('[data-rot="Referência"]')).toHaveTextContent('Sem referência');
    const semValor = screen.getByTestId('causa-nao_informada');
    expect(within(semValor).queryByTestId('barra-prejuizo')).toBeNull();
    expect(within(screen.getByTestId('causa-atestado')).getByTestId('barra-prejuizo')).toBeInTheDocument();
    const [, semanaSemNada] = screen.getAllByTestId('ponto-da-serie');
    expect(semanaSemNada).toHaveTextContent('Sem dados');
    expect(within(semanaSemNada).queryByTestId('barra-prejuizo')).toBeNull();
  });

  it('da causa chega aos lançamentos que somam o número', async () => {
    abrir(<Prejuizo dados={dados()} />);
    expect(screen.getByTestId('lancamento-10')).toHaveTextContent('Informado no lançamento');
    expect(screen.getByTestId('lancamento-11')).toHaveTextContent('Sem valor');
    await userEvent.click(screen.getByRole('button', { name: /ver lançamentos\s*de Atestado/ }));
    expect(screen.getByTestId('recorte')).toHaveTextContent('Mostrando só a causa Atestado.');
    expect(screen.queryByTestId('lancamento-11')).toBeNull();
    await userEvent.click(screen.getByRole('button', { name: 'Ver tudo' }));
    expect(screen.getByTestId('lancamento-11')).toBeInTheDocument();
  });

  it('o filtro leva o contrato e oferece só as operações dele', async () => {
    abrir(<Prejuizo dados={dados()} />);
    await userEvent.selectOptions(screen.getByLabelText('Contrato'), '2');
    const opcoes = [...screen.getByLabelText('Operação').querySelectorAll('option')].map((o) => o.textContent);
    expect(opcoes).toEqual(['Todas as operações', 'Outro · Swap']);
    await userEvent.click(screen.getByRole('button', { name: 'Ver' }));
    expect(screen.getByTestId('onde')).toHaveTextContent('/painel/prejuizo?de=2026-10-07&ate=2026-11-05&contrato=2');
  });

  it('sem operação na carteira, diz o que fazer', () => {
    abrir(<Prejuizo dados={dados({ operacoes_no_filtro: 0, opcoes: { contratos: [], operacoes: [] } })} />);
    expect(screen.getByTestId('prejuizo-vazio')).toHaveTextContent('peça a um administrador');
  });
});
