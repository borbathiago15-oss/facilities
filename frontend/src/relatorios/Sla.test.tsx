// O cumprimento do SLA dos avisos pelo QR (teste de estresse): por cliente e
// categoria, com o SLA de cada uma e de onde ele vem.
import { render, screen, within } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { MemoryRouter, Route, Routes, useLocation } from 'react-router';
import { describe, expect, it } from 'vitest';
import { CumprimentoDoSla } from './Sla';
import type { ContaDoSla, DadosDoSla } from './tipos';

function Onde() {
  const l = useLocation();
  return <span data-testid="onde">{l.pathname + l.search}</span>;
}

function abrir(dados: DadosDoSla) {
  return render(
    <MemoryRouter initialEntries={['/relatorios/sla']}>
      <Routes><Route path="*" element={<><CumprimentoDoSla dados={dados} /><Onde /></>} /></Routes>
    </MemoryRouter>);
}

const conta = (p: Partial<ContaDoSla> = {}): ContaDoSla => ({
  recebidos: 0, resolvidos: 0, no_prazo: 0, fora_do_prazo: 0, estourados: 0, em_aberto_no_prazo: 0,
  sem_prazo: 0, medidos: 0, pct: '—', faixa: null, tempo_medio: '—', ...p,
});

const DADOS: DadosDoSla = {
  de: '2026-12-01', ate: '2026-12-27', de_br: '01/12/2026', ate_br: '27/12/2026',
  total: conta({ recebidos: 6, resolvidos: 5, no_prazo: 4, fora_do_prazo: 1, estourados: 1, medidos: 6, pct: '66,7%', faixa: 'critica', tempo_medio: '42 min' }),
  clientes: [
    {
      cliente_id: 1, cliente: 'Grupo Alfa',
      total: conta({ recebidos: 5, resolvidos: 4, no_prazo: 3, fora_do_prazo: 1, estourados: 1, medidos: 5, pct: '60,0%', faixa: 'critica', tempo_medio: '45 min' }),
      categorias: [
        { ...conta({ recebidos: 4, resolvidos: 3, no_prazo: 2, fora_do_prazo: 1, estourados: 1, medidos: 4, pct: '50,0%', faixa: 'critica', tempo_medio: '40 min' }), tipo: 'sujo', rotulo: 'Local sujo', sla: '30 min', origem: 'padrão do sistema' },
        { ...conta({ recebidos: 1, resolvidos: 1, no_prazo: 1, medidos: 1, pct: '100,0%', faixa: 'boa', tempo_medio: '60 min' }), tipo: 'quebrado', rotulo: 'Algo quebrado', sla: '2 h', origem: 'definido para este cliente' },
      ],
      sla: [{ tipo: 'sujo', rotulo: 'Local sujo', prazo: '30 min', origem: 'padrão do sistema' },
        { tipo: 'outro', rotulo: 'Outro', prazo: 'sem prazo', origem: 'sem prazo (decisão do cliente)' }],
    },
    { cliente_id: 2, cliente: 'Grupo Beta', total: conta(), categorias: [], sla: [] },
  ],
  links: { xlsx: '/relatorios/sla/arquivo.xlsx?de=2026-12-01&ate=2026-12-27', relatorios: '/novo/relatorios/', painel: '/novo/painel', clientes: '/novo/cadastros/clientes' },
};

describe('o cumprimento do SLA dos avisos pelo QR', () => {
  it('mostra o resumo, cada cliente com as suas categorias e o SLA de cada uma', () => {
    abrir(DADOS);
    expect(screen.getByRole('heading', { level: 1, name: 'SLA dos avisos pelo QR' })).toBeInTheDocument();
    const resumo = screen.getByTestId('sla-resumo');
    expect(resumo).toHaveTextContent('Avisos recebidos6');
    expect(resumo).toHaveTextContent('Cumprimento do SLA66,7%4 de 6 no prazo');
    expect(resumo).toHaveTextContent('Estourados em aberto1');
    expect(resumo).toHaveTextContent('Tempo médio de solução42 min');

    const alfa = screen.getByRole('region', { name: /Grupo Alfa/ });
    expect(within(alfa).getByRole('heading', { level: 2 })).toHaveTextContent('Grupo Alfa · cumprimento 60,0%');
    const sujo = within(alfa).getByRole('row', { name: /Local sujo/ });
    // Categoria · SLA (e de onde vem) · recebidos · no prazo · fora · estourados · em aberto · % · tempo.
    expect(sujo).toHaveTextContent('Local sujo30 minpadrão do sistema4211050,0%40 min');
    expect(within(alfa).getByRole('row', { name: /Algo quebrado/ })).toHaveTextContent('2 hdefinido para este cliente');
    expect(within(alfa).getByRole('row', { name: /Total do cliente/ })).toHaveTextContent('5311060,0%45 min');
    expect(within(alfa).getByText('Outro:', { exact: false })).toHaveTextContent('Outro: sem prazo (sem prazo (decisão do cliente))');

    // Cliente sem aviso no período: diz isso, sem tabela vazia.
    const beta = screen.getByRole('region', { name: /Grupo Beta/ });
    expect(within(beta).getByText('Nenhum aviso pelo QR no período.')).toBeInTheDocument();
    expect(within(beta).queryByRole('table')).toBeNull();

    expect(screen.getByRole('link', { name: /Baixar em Excel/ })).toHaveAttribute('href', DADOS.links.xlsx);
    // Link de tela nova: navega dentro da casca (sem o /novo).
    expect(screen.getByRole('link', { name: /Definir o SLA de cada cliente/ })).toHaveAttribute('href', '/cadastros/clientes');
  });

  it('o período muda a busca da própria página; sem acesso aos cadastros, sem o link', async () => {
    abrir({ ...DADOS, links: { ...DADOS.links, clientes: null } });
    expect(screen.queryByRole('link', { name: /Definir o SLA de cada cliente/ })).toBeNull();
    const de = screen.getByLabelText('De');
    await userEvent.clear(de);
    await userEvent.type(de, '2026-12-10');
    await userEvent.click(screen.getByRole('button', { name: 'Ver' }));
    expect(screen.getByTestId('onde')).toHaveTextContent('/relatorios/sla?de=2026-12-10&ate=2026-12-27');
  });

  it('sem local na carteira', () => {
    abrir({ ...DADOS, clientes: [], total: conta() });
    expect(screen.getByText('Nenhum local na sua carteira.')).toBeInTheDocument();
  });
});
