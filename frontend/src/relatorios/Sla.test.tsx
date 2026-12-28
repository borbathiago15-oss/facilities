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

const NADA_A_MEDIR = 'nada a medir: nenhum aviso com prazo teve resultado no período';

/** Uma conta como o servidor manda: sem resultado, a porcentagem e o tempo
 *  médio vêm "Sem dados" (não 0%, não traço) e a base diz que não há o que medir. */
const conta = (p: Partial<ContaDoSla> = {}): ContaDoSla => ({
  recebidos: 0, resolvidos: 0, no_prazo: 0, fora_do_prazo: 0, estourados: 0, em_aberto_no_prazo: 0,
  sem_prazo: 0, medidos: 0, legado: 0, sem_prazo_em_aberto: 0, fora_do_cumprimento: 0,
  medidos_texto: NADA_A_MEDIR, pct: 'Sem dados', faixa: null, tempo_medio: 'Sem dados', ...p,
});

const DADOS: DadosDoSla = {
  de: '2026-12-01', ate: '2026-12-27', de_br: '01/12/2026', ate_br: '27/12/2026',
  total: conta({ recebidos: 6, resolvidos: 5, no_prazo: 4, fora_do_prazo: 1, estourados: 1, medidos: 6, medidos_texto: '4 de 6 no prazo', pct: '66,7%', faixa: 'critica', tempo_medio: '42 min' }),
  clientes: [
    {
      cliente_id: 1, cliente: 'Grupo Alfa',
      total: conta({ recebidos: 5, resolvidos: 4, no_prazo: 3, fora_do_prazo: 1, estourados: 1, medidos: 5, pct: '60,0%', faixa: 'critica', tempo_medio: '45 min' }),
      categorias: [
        { ...conta({ recebidos: 4, resolvidos: 3, no_prazo: 2, fora_do_prazo: 1, estourados: 1, medidos: 4, pct: '50,0%', faixa: 'critica', tempo_medio: '40 min' }), tipo: 'sujo', rotulo: 'Local sujo', sla: '30 min', origem: 'padrão do sistema' },
        { ...conta({ recebidos: 1, resolvidos: 1, no_prazo: 1, medidos: 1, pct: '100,0%', faixa: 'boa', tempo_medio: '60 min' }), tipo: 'quebrado', rotulo: 'Algo quebrado', sla: '2 h', origem: 'definido para este cliente' },
      ],
      sla: [{ tipo: 'sujo', rotulo: 'Local sujo', prazo: '30 min', origem: 'padrão do sistema', sem_prazo: false, motivo: null, acao: null },
        // A categoria sem SLA: o motivo e o que fazer (não "sem prazo (sem prazo (…))").
        { tipo: 'outro', rotulo: 'Outro problema', prazo: 'Sem prazo', origem: 'decisão do cliente', sem_prazo: true,
          motivo: 'o cliente decidiu não ter prazo para esta categoria', acao: 'Para cobrar prazo, defina o SLA em Cadastros › Clientes.' }],
    },
    { cliente_id: 2, cliente: 'Grupo Beta', total: conta(), categorias: [], sla: [] },
  ],
  de_teste_fora: 0,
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
    expect(within(alfa).getByRole('heading', { level: 2 })).toHaveTextContent('Grupo Alfa Cumprimento: 60,0%');
    const sujo = within(alfa).getByRole('row', { name: /Local sujo/ });
    // Categoria · SLA (e de onde vem) · recebidos · no prazo · fora · estourados · em aberto ·
    // sem prazo · legado · % · tempo. No celular cada célula leva o rótulo dela.
    expect([...sujo.querySelectorAll('td')].map((td) => [td.dataset.rot, td.textContent])).toEqual([
      ['Categoria', 'Local sujo'], ['SLA', '30 minpadrão do sistema'], ['Recebidos', '4'], ['No prazo', '2'], ['Fora do prazo', '1'],
      ['Estourados em aberto', '1'], ['Em aberto no prazo', '0'], ['Não serão realizados', '0'], ['Sem prazo', '0'], ['Legado', '0'], ['Cumprimento', '50,0%'], ['Tempo médio', '40 min']]);
    expect(sujo.closest('table')).toHaveClass('tab-cartao');
    expect(within(alfa).getByRole('row', { name: /Algo quebrado/ })).toHaveTextContent('2 hdefinido para este cliente');
    expect(within(alfa).getByRole('row', { name: /Total do cliente/ })).toHaveTextContent('5311000060,0%45 min');
    // Sem prazo: escrito uma vez, com o motivo e o que fazer.
    expect(within(alfa).getByTestId('sla-sem-prazo-da-categoria')).toHaveTextContent(
      'Sem prazo — o cliente decidiu não ter prazo para esta categoria. Para cobrar prazo, defina o SLA em Cadastros › Clientes.');
    expect(within(alfa).getByText('Local sujo:', { exact: false })).toHaveTextContent('Local sujo: 30 min (padrão do sistema)');

    // Cliente sem aviso no período: diz isso, sem tabela vazia — e o
    // cumprimento é "Sem dados", não 0%.
    const beta = screen.getByRole('region', { name: /Grupo Beta/ });
    expect(within(beta).getByRole('heading', { level: 2 })).toHaveTextContent('Grupo Beta Cumprimento: Sem dados');
    expect(within(beta).getByText('Nenhum aviso pelo QR no período: nada a medir para este cliente.')).toBeInTheDocument();
    expect(within(beta).queryByRole('table')).toBeNull();
    expect(screen.queryByTestId('de-teste-fora')).toBeNull();

    expect(screen.getByRole('link', { name: /Baixar em Excel/ })).toHaveAttribute('href', DADOS.links.xlsx);
    // Link de tela nova: navega dentro da casca (sem o /novo).
    expect(screen.getByRole('link', { name: /Definir o SLA de cada cliente/ })).toHaveAttribute('href', '/cadastros/clientes');
  });

  it('a conta dos avisos antigos fecha: o legado e o sem prazo têm coluna, e a tela escreve a soma (teste de estresse 3)', () => {
    const fechamento = '7 recebidos = 1 resolvido no prazo + 1 resolvido fora do prazo + 1 estourado em aberto + 1 em aberto no prazo + 1 sem prazo + 2 legados';
    const total = conta({ recebidos: 7, resolvidos: 2, no_prazo: 1, fora_do_prazo: 1, estourados: 1, em_aberto_no_prazo: 1, sem_prazo: 1,
      sem_prazo_em_aberto: 1, legado: 2, medidos: 3, medidos_texto: '1 de 3 no prazo', fora_do_cumprimento: 4, fechamento, pct: '33,3%', faixa: 'critica', tempo_medio: '50 min' });
    abrir({ ...DADOS, total,
      clientes: [{ cliente_id: 1, cliente: 'Grupo Alfa', total, sla: [],
        categorias: [{ ...total, tipo: 'sujo', rotulo: 'Local sujo', sla: '30 min', origem: 'padrão do sistema' }] }],
      links: { ...DADOS.links, sanear: '/novo/demandas/?tipo=publico' } });
    const alfa = screen.getByRole('region', { name: /Grupo Alfa/ });
    expect(within(alfa).getByRole('columnheader', { name: 'Sem prazo' })).toBeInTheDocument();
    expect(within(alfa).getByRole('columnheader', { name: 'Legado' })).toBeInTheDocument();
    // Recebidos 7 = 1 + 1 + 1 + 1 + 1 + 2, coluna a coluna.
    expect(within(alfa).getByRole('row', { name: /Local sujo/ })).toHaveTextContent('Local sujo30 minpadrão do sistema7111101233,3%50 min');
    expect(screen.getByTestId('sla-fechamento')).toHaveTextContent(`A conta fecha: ${fechamento}`);
    expect(screen.getByTestId('sla-resumo')).toHaveTextContent('Fora do cumprimento41 em aberto no prazo, 1 sem prazo, 2 legados');
    // O que ainda espera prazo e responsável leva ao saneamento, em Demandas.
    const semPrazo = screen.getByTestId('sla-sem-prazo');
    expect(semPrazo).toHaveTextContent('1 aviso do período continua em aberto sem prazo: ninguém é cobrado por ele.');
    expect(within(semPrazo).getByRole('link', { name: /Dar prazo e responsável em Demandas/ })).toHaveAttribute('href', '/demandas/?tipo=publico');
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

  it('sem operação na carteira: diz por quê; sem resultado, o cumprimento é "Sem dados" (não 0%)', () => {
    abrir({ ...DADOS, clientes: [], total: conta() });
    expect(screen.getByTestId('sla-vazio')).toHaveTextContent('Nenhuma operação na sua carteira, por isso não há aviso para medir. Peça a um administrador para ligar você às operações em Pessoas e acessos.');
    const resumo = screen.getByTestId('sla-resumo');
    expect(resumo).toHaveTextContent('Cumprimento do SLASem dados');
    expect(screen.getByTestId('sla-medidos')).toHaveTextContent(NADA_A_MEDIR);
    expect(resumo).toHaveTextContent('Tempo médio de soluçãoSem dados');
    expect(resumo.textContent).not.toMatch(/0 de 0|0,0%|—/);
  });

  it('a conta de antes das frases prontas: a tela escreve a base e o "Sem dados" do mesmo jeito', () => {
    const antiga = (p: Partial<ContaDoSla> = {}): ContaDoSla => ({
      recebidos: 0, resolvidos: 0, no_prazo: 0, fora_do_prazo: 0, estourados: 0, em_aberto_no_prazo: 0, sem_prazo: 0, medidos: 0,
      pct: '—', faixa: null, tempo_medio: '—', ...p });
    abrir({ ...DADOS, total: antiga({ recebidos: 3, em_aberto_no_prazo: 3 }),
      clientes: [{ cliente_id: 1, cliente: 'Grupo Alfa', total: antiga({ recebidos: 3, em_aberto_no_prazo: 3 }), sla: [],
        categorias: [{ ...antiga({ recebidos: 3, em_aberto_no_prazo: 3 }), tipo: 'sujo', rotulo: 'Local sujo', sla: '30 min', origem: 'padrão do sistema' }] }] });
    expect(screen.getByTestId('sla-resumo')).toHaveTextContent('Cumprimento do SLASem dadosnada a medir: nenhum aviso com prazo teve resultado no período');
    const sujo = screen.getByRole('row', { name: /Local sujo/ });
    expect(sujo.querySelector('[data-rot="Cumprimento"]')).toHaveTextContent(/^Sem dados$/);
    expect(sujo.querySelector('[data-rot="Tempo médio"]')).toHaveTextContent(/^Sem dados$/);
    expect(sujo.querySelector('[data-rot="Legado"]')).toHaveTextContent(/^0$/);
    expect(screen.getByTestId('sla-resumo')).toHaveTextContent('Fora do cumprimento33 em aberto no prazo, 0 sem prazo, 0 legados');
  });

  it('operação de teste fica fora da conta, e a tela diz quantas', () => {
    const { unmount } = abrir({ ...DADOS, de_teste_fora: 2 });
    expect(screen.getByTestId('de-teste-fora')).toHaveTextContent('2 operações de teste ficaram fora desta conta: teste e estresse não entram no cumprimento.');
    unmount();
    abrir({ ...DADOS, de_teste_fora: 1, clientes: [], total: conta() });
    expect(screen.getByTestId('de-teste-fora')).toHaveTextContent('1 operação de teste ficou fora desta conta');
    expect(screen.getByTestId('sla-vazio')).toHaveTextContent('Nenhuma operação na sua carteira além das de teste, por isso não há aviso para medir.');
  });

  it('muitos clientes: a busca acha pelo nome do cliente ou da categoria', async () => {
    const clientes = Array.from({ length: 9 }, (_, i) => ({
      cliente_id: i + 1, cliente: `Cliente ${i + 1}`, total: conta(), sla: [],
      categorias: i === 4 ? [{ ...conta({ recebidos: 1, em_aberto_no_prazo: 1 }), tipo: 'vazamento', rotulo: 'Vazamento ou entupimento', sla: '1 h', origem: 'padrão do sistema' }] : [] }));
    abrir({ ...DADOS, clientes });
    expect(screen.getByTestId('busca-sla-achados')).toHaveTextContent('9 clientes');
    await userEvent.type(screen.getByLabelText('Buscar cliente'), 'vazamento');
    expect(screen.getByTestId('busca-sla-achados')).toHaveTextContent('1 de 9 clientes');
    expect(screen.getByRole('region', { name: /Cliente 5/ })).toBeInTheDocument();
    expect(screen.queryByRole('region', { name: /Cliente 1 / })).toBeNull();
    await userEvent.clear(screen.getByLabelText('Buscar cliente'));
    await userEvent.type(screen.getByLabelText('Buscar cliente'), 'xpto');
    expect(screen.getByTestId('busca-sem-resultado')).toHaveTextContent('Nada encontrado com “xpto”.');
  });
});
