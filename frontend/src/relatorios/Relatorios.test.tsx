import { QueryClient, QueryClientProvider } from '@tanstack/react-query';
import { render, screen, waitFor, within } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { MemoryRouter, Route, Routes, useLocation } from 'react-router';
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import { App } from '../App';
import { Painel } from '../paineis/Painel';
import type { DadosDoPainel, LinhaDoPainel } from '../paineis/tipos';
import { InicioDosRelatorios, PreviaDoRelatorio, RelatorioDoCliente } from './Relatorios';
import type { CorpoDoRelatorio, DadosDaPrevia, DadosDoInicio, DadosDoRelatorio } from './tipos';

let chamadas: { url: string; init?: RequestInit }[] = [];
let respostas: Record<string, { status: number; corpo: unknown }> = {};
const PADRAO = { status: 200, corpo: { recados: [{ tipo: 'success', texto: 'Recado salvo.' }], destino: '/novo/relatorios/cliente/3/2026-09' } };
beforeEach(() => {
  chamadas = [];
  respostas = {};
  vi.spyOn(window, 'scrollTo').mockImplementation(() => {});
  vi.spyOn(globalThis, 'fetch').mockImplementation(async (url, init) => {
    chamadas.push({ url: String(url), init });
    const r = respostas[String(url)] || PADRAO;
    return new Response(JSON.stringify(r.corpo), { status: r.status });
  });
});
afterEach(() => vi.restoreAllMocks());

function Onde() {
  const l = useLocation();
  return <span data-testid="onde">{l.pathname + l.search}</span>;
}

function abrir(no: React.ReactNode, url = '/') {
  return render(
    <MemoryRouter initialEntries={[url]}>
      <Routes><Route path="*" element={<>{no}<Onde /></>} /></Routes>
    </MemoryRouter>);
}

const EU = {
  id: 1, nome: 'Admin', primeiro_nome: 'Admin', perfil: 'Administrador', papel: 'master', cliente: false,
  avisos_nao_lidos: 0, menu: [], csrf: 'x', versao: '1',
  links: { inicio: '/', avisos: '/avisos', trocar_senha: '/t', seguranca: '/s', sair: '/sair' } };

function inicio(extra: Partial<DadosDoInicio> = {}): DadosDoInicio {
  return {
    mes: '2026-09', nome_do_mes: 'Setembro de 2026',
    locais: [
      { id: 3, nome: 'CD 1', cliente: 'Grupo GL', liberado: true, liberado_em: '02/10 09:15', url: '/novo/relatorios/cliente/3/2026-09' },
      { id: 4, nome: 'CD 2', cliente: 'Sem cliente', liberado: false, liberado_em: null, url: '/novo/relatorios/cliente/4/2026-09' }],
    links: { anterior: '/novo/relatorios/?mes=2026-08', seguinte: '/novo/relatorios/?mes=2026-10' }, ...extra };
}

function corpo(extra: Partial<CorpoDoRelatorio> = {}): CorpoDoRelatorio {
  return {
    nota: { texto: '85,3 · Boa', faixa: 'boa' }, variacao: '+2,5 ponto(s) sobre o mês anterior',
    indicadores: [
      { chave: 'aderencia', rotulo: 'Aderência à rota', pct: '50,0%', base: '1 de 2' },
      { chave: 'visitas', rotulo: 'Visitas conformes', pct: '—', base: 'sem movimento' }],
    rotinas: [{ ambiente: 'Banheiro', previstas: 2, no_prazo: 1, com_atraso: 0, nao_feitas: 1, pct: '50,0%' }],
    chamados: { abertos: 1, resolvidos: 1, pct_no_prazo: '100,0%', tempo_medio: '24,0 h', pendentes_no_fim: 0,
      lista: [{ numero: 'CH-1', titulo: 'Lâmpada', categoria: 'Elétrica', aberto_em: '10/09 05:00', resolvido_em: '—', situacao: 'Aberto' }],
      lista_cortada: true },
    ncs: { total: 1, corrigidas: 0, itens: [['Piso limpo?', 1]] },
    ocorrencias: { total: 2, resolvidas: 1, pct_no_prazo: '—', tempo_medio: '35 min' },
    visitas: { programadas: 4, feitas: 3, conformes: 2 },
    cobrancas: { abertas: 1, respondidas: 1, no_prazo: 1, encerradas: 0 },
    elogios: { total: 2, media: '4,5', comentarios: [{ texto: 'Muito limpo', nota: 5, estrelas: 'estrelas', onde: 'Hall · Porta', quando: '12/09' }] },
    fotos: [{ ref: 'chamado:9', legenda: 'CH-1 · Lâmpada · depois', url: '/chamados/anexos/9' }],
    ...extra };
}

function relatorio(extra: Partial<DadosDoRelatorio> = {}): DadosDoRelatorio {
  return {
    local: { id: 3, nome: 'CD 1' }, cliente: 'Grupo GL', mes: '2026-09', nome_do_mes: 'Setembro de 2026',
    liberado_em: null, recado: '', pode_gerir: true, mes_fechado: true, mudou: [], corpo: corpo(),
    escolha: { todas: [
      { ref: 'chamado:9', legenda: 'CH-1 · Lâmpada · depois', url: '/chamados/anexos/9', escolhida: true },
      { ref: 'execucao:5', legenda: 'Banheiro · Pia', url: '/rotas/fotos/5', escolhida: false }], automatica: true, fotos_max: 12 },
    links: { inicio: '/novo/relatorios/?mes=2026-09', previa: '/novo/relatorios/cliente/3/2026-09/previa',
      pdf: '/relatorios/cliente/3/2026-09/arquivo.pdf', xlsx: '/relatorios/cliente/3/2026-09/arquivo.xlsx' },
    ...extra };
}

function previa(extra: Partial<DadosDaPrevia['previa']> = {}, recado = ''): DadosDaPrevia {
  return {
    local: { id: 3, nome: 'CD 1' }, cliente: 'Grupo GL', mes: '2026-09', nome_do_mes: 'Setembro de 2026',
    recado, corpo: corpo(),
    previa: { versao: 'atual', liberado: false, liberado_em: null, mes_fechado: true, pode_gerir: true, ...extra },
    links: { relatorio: '/novo/relatorios/cliente/3/2026-09',
      atual: '/novo/relatorios/cliente/3/2026-09/previa?versao=atual',
      liberada: '/novo/relatorios/cliente/3/2026-09/previa?versao=liberada',
      pdf: '/relatorios/cliente/3/2026-09/arquivo.pdf', xlsx: '/relatorios/cliente/3/2026-09/arquivo.xlsx' } };
}

describe('o início dos relatórios', () => {
  it('mostra um por local, liberado ou não, e navega pelos meses', async () => {
    abrir(<InicioDosRelatorios dados={inicio()} />);
    expect(screen.getByText('Setembro de 2026')).toBeInTheDocument();
    expect(screen.getByText('Liberado')).toHaveClass('text-bg-success');
    expect(screen.getByText('Não liberado')).toHaveClass('text-bg-light');
    expect(screen.getByText('em 02/10 09:15')).toBeInTheDocument();
    expect(screen.getByRole('link', { name: /CD 2/ })).toHaveAttribute('href', '/relatorios/cliente/4/2026-09');
    await userEvent.click(screen.getByRole('link', { name: 'Mês anterior' }));
    expect(screen.getByTestId('onde')).toHaveTextContent('/relatorios/?mes=2026-08');
  });

  it('o mês em andamento diz que ainda não libera e leva ao mês que fechou (teste 360-3)', async () => {
    abrir(<InicioDosRelatorios dados={inicio()} />);
    // O mês fechado (o de sempre) não mostra o recado.
    expect(screen.queryByTestId('mes-em-andamento')).toBeNull();
    abrir(<InicioDosRelatorios dados={inicio({ mes: '2026-10', nome_do_mes: 'Outubro de 2026', em_andamento: true,
      nome_do_anterior: 'setembro de 2026',
      links: { anterior: '/novo/relatorios/?mes=2026-09', seguinte: '/novo/relatorios/?mes=2026-11' } })} />);
    const recado = screen.getByTestId('mes-em-andamento');
    expect(recado.textContent).toContain('Este mês ainda não fechou');
    expect(recado.textContent).toContain('a liberação para o cliente abre no dia 1º do mês seguinte');
    const atalho = screen.getByRole('link', { name: 'Ver setembro de 2026, que já fechou' });
    expect(atalho).toHaveAttribute('href', '/relatorios/?mes=2026-09');
  });

  it('sem local na carteira', () => {
    abrir(<InicioDosRelatorios dados={inicio({ locais: [] })} />);
    expect(screen.getByText('Nenhum local na sua carteira.')).toBeInTheDocument();
  });
});

describe('o relatório do mês', () => {
  it('mostra o corpo como a antiga, com o PDF e o Excel do servidor', () => {
    abrir(<RelatorioDoCliente dados={relatorio()} />);
    expect(screen.getByText('85,3 · Boa')).toHaveClass('fc-nota-boa');
    expect(screen.getByText('+2,5 ponto(s) sobre o mês anterior')).toBeInTheDocument();
    expect(screen.getByText('1 de 2')).toBeInTheDocument();
    expect(screen.getByText('sem movimento')).toBeInTheDocument();
    expect(screen.getByText('A lista mostra os primeiros chamados; o Excel traz os mesmos números.')).toBeInTheDocument();
    expect(screen.getByText(/Avisos pelo QR: 2 recebido\(s\), 1 resolvido\(s\), — no prazo, tempo médio 35 min\./)).toBeInTheDocument();
    expect(screen.getByText('(5 estrelas · Hall · Porta · 12/09)')).toBeInTheDocument();
    expect(screen.getByRole('link', { name: /PDF/ })).toHaveAttribute('href', '/relatorios/cliente/3/2026-09/arquivo.pdf');
    expect(screen.getByRole('link', { name: /Excel/ })).toHaveAttribute('href', '/relatorios/cliente/3/2026-09/arquivo.xlsx');
    expect(screen.getByRole('link', { name: 'Relatórios' })).toHaveAttribute('href', '/relatorios/?mes=2026-09');
    expect(screen.getByText('ainda não liberado ao cliente', { exact: false })).toBeInTheDocument();
    expect(screen.getByRole('button', { name: /Liberar para o cliente/ })).toBeInTheDocument();
    expect(screen.queryByText('Recado da coordenação')).toBeNull();
    // A escolha: a amostra automática, sem o "Voltar para a amostra".
    expect([...document.querySelectorAll('input[name=foto]:checked')].map((i) => i.getAttribute('value'))).toEqual(['chamado:9']);
    expect(screen.queryByRole('button', { name: 'Voltar para a amostra automática' })).toBeNull();
  });

  it('liberado e com números novos: o aviso, liberar de novo e recolher', () => {
    abrir(<RelatorioDoCliente dados={relatorio({ liberado_em: '02/10/2026 09:15', recado: 'Reforço no 2º andar',
      mudou: [['Nota do mês', '85.3', '80.1'], ['Visitas feitas', '—', '3']],
      escolha: { ...relatorio().escolha!, automatica: false } })} />);
    expect(screen.getByText('liberado ao cliente em 02/10/2026 09:15')).toHaveClass('text-success');
    expect(screen.getByText('Os números mudaram depois da liberação.')).toBeInTheDocument();
    expect(screen.getByText('Nota do mês: 85.3 → 80.1')).toBeInTheDocument();
    expect(screen.getByText('Visitas feitas: — → 3')).toBeInTheDocument();
    expect(screen.getByRole('button', { name: /Liberar a versão atual/ })).toBeInTheDocument();
    expect(screen.getByRole('button', { name: 'Recolher do portal' })).toBeInTheDocument();
    expect(screen.getByText('Recado da coordenação')).toBeInTheDocument();
    expect(screen.getByLabelText('Recado ao cliente (opcional)')).toHaveValue('Reforço no 2º andar');
    expect(screen.getByRole('button', { name: 'Voltar para a amostra automática' })).toBeInTheDocument();
  });

  it('liberado sem mudança: só o recolher; mês aberto: o aviso do dia 1º', () => {
    const { unmount } = abrir(<RelatorioDoCliente dados={relatorio({ liberado_em: '02/10/2026 09:15' })} />);
    expect(screen.queryByRole('button', { name: /Liberar/ })).toBeNull();
    expect(screen.getByRole('button', { name: 'Recolher do portal' })).toBeInTheDocument();
    unmount();
    abrir(<RelatorioDoCliente dados={relatorio({ mes_fechado: false })} />);
    expect(screen.getByText(/O mês ainda não acabou: a liberação abre no dia 1º do mês seguinte\./)).toBeInTheDocument();
    expect(screen.queryByRole('button', { name: /Liberar/ })).toBeNull();
    // Mesmo com o mês aberto, a prévia está à mão (ela não libera nada).
    expect(screen.getByRole('link', { name: /Ver como o cliente vê \(prévia\)/ })).toHaveAttribute('href', '/relatorios/cliente/3/2026-09/previa');
  });

  it('a liberação real pede confirmação com o cliente, o mês e o local; sem confirmar, não libera', async () => {
    const confirma = vi.spyOn(window, 'confirm').mockReturnValue(false);
    abrir(<RelatorioDoCliente dados={relatorio()} />, '/relatorios/cliente/3/2026-09');
    expect(screen.getByRole('heading', { name: /Liberação real/ })).toBeInTheDocument();
    expect(screen.getByText(/Liberar é de verdade/)).toBeInTheDocument();
    await userEvent.click(screen.getByRole('button', { name: /Liberar para o cliente/ }));
    const pergunta = confirma.mock.calls[0][0] as string;
    expect(pergunta).toContain('LIBERAÇÃO REAL — não é prévia nem teste.');
    expect(pergunta).toContain('Grupo GL passa a ver no portal o relatório de Setembro de 2026 de CD 1');
    expect(chamadas).toHaveLength(0);
    confirma.mockReturnValue(true);
    await userEvent.click(screen.getByRole('button', { name: /Liberar para o cliente/ }));
    await waitFor(() => expect(chamadas.map((c) => c.url)).toEqual(['/api/v1/relatorios/cliente/3/2026-09/liberar']));
  });

  it('liberar de novo (a versão atual) também pede a confirmação', async () => {
    const confirma = vi.spyOn(window, 'confirm').mockReturnValue(false);
    abrir(<RelatorioDoCliente dados={relatorio({ liberado_em: '02/10/2026 09:15', mudou: [['Nota do mês', '85.3', '80.1']] })} />);
    await userEvent.click(screen.getByRole('button', { name: /Liberar a versão atual/ }));
    expect(confirma).toHaveBeenCalledTimes(1);
    expect(chamadas).toHaveLength(0);
  });

  it('quem só lê também tem a prévia', () => {
    abrir(<RelatorioDoCliente dados={relatorio({ pode_gerir: false, escolha: null })} />);
    expect(screen.getByRole('link', { name: /Ver como o cliente vê \(prévia\)/ })).toBeInTheDocument();
    expect(screen.queryByRole('heading', { name: /Liberação real/ })).toBeNull();
  });

  it('quem só lê não recebe a gestão nem a escolha das fotos', () => {
    abrir(<RelatorioDoCliente dados={relatorio({ pode_gerir: false, escolha: null })} />);
    expect(screen.queryByText('Antes de liberar')).toBeNull();
    expect(screen.queryByText(/Escolher as fotos/)).toBeNull();
    expect(screen.getByText('Fotos do mês')).toBeInTheDocument();
  });

  it('sem nada no mês', () => {
    abrir(<RelatorioDoCliente dados={relatorio({ corpo: corpo({ nota: null, rotinas: [], fotos: [], elogios: { total: 0, media: '—', comentarios: [] },
      chamados: { ...corpo().chamados, lista: [], lista_cortada: false }, ncs: { total: 0, corrigidas: 0, itens: [] } }), escolha: { todas: [], automatica: true, fotos_max: 12 } })} />);
    expect(screen.getByText('sem movimento no mês')).toBeInTheDocument();
    expect(screen.getByText('Sem rotinas programadas no mês.')).toBeInTheDocument();
    expect(screen.getByText('Nenhuma avaliação pelo QR no mês.')).toBeInTheDocument();
    expect(screen.getByText('Sem fotos no mês.')).toBeInTheDocument();
    expect(screen.queryByText(/Escolher as fotos/)).toBeNull();
  });

  it('mês em andamento: as tarefas vencidas e as que vão vencer em colunas separadas, e a projeção (teste de estresse)', () => {
    const frases = [
      'Mês em andamento: os números vão até 10/03 e faltam 21 dias para o mês fechar. Eles ainda mudam.',
      'Tarefas da rota até agora: 8 já venceram ou foram encerradas (6 no prazo; 1 vencida(s) e ainda em aberto). Ainda vão vencer: 1 de hoje e 60 programada(s) até o fim do mês, pela programação atual das rotas.',
      'Projeção do fechamento: aderência à rota de 75,0% se o ritmo de hoje se mantiver, e de até 97,1% se todas as tarefas que faltam forem feitas no prazo.'];
    abrir(<RelatorioDoCliente dados={relatorio({ mes_fechado: false, corpo: corpo({
      rotinas: [{ ambiente: 'Banheiro', previstas: 9, no_prazo: 6, com_atraso: 0, nao_feitas: 1, vencidas: 1, a_vencer: 1, pct: '75,0%' }],
      rotinas_em_aberto: true, rotinas_nota: 'Vencidas em aberto: já contam contra a aderência. A vencer: não entram na conta.',
      andamento: {
        apurado_ate: '10/03', dias_restantes: 21,
        tarefas: { apuradas: 8, no_prazo: 6, vencidas: 1, a_vencer: 1, programadas: 60, faltam: 61 },
        aderencia: { no_ritmo: '75,0%', melhor: '97,1%' }, nota: { no_ritmo: '75,0', melhor: '97,1' }, frases } }) })} />);
    // As duas colunas novas, com o número de cada uma na linha do ambiente.
    expect(screen.getByRole('columnheader', { name: 'Vencidas em aberto' })).toBeInTheDocument();
    expect(screen.getByRole('columnheader', { name: 'A vencer' })).toBeInTheDocument();
    const linha = screen.getByRole('rowheader', { name: 'Banheiro' }).closest('tr')!;
    expect(Array.from(linha.querySelectorAll('td')).map((td) => td.textContent)).toEqual(['9', '6', '0', '1', '1', '1', '75,0%']);
    expect(screen.getByTestId('rotinas-nota')).toHaveTextContent('já contam contra a aderência');
    // O mês em andamento: parcial, com as mesmas frases do PDF.
    const andamento = screen.getByTestId('mes-em-andamento');
    expect(andamento).toHaveTextContent('parcial até 10/03');
    frases.forEach((frase) => expect(andamento).toHaveTextContent(frase));
  });

  it('mês em andamento: "Previstas no mês" separado de "Já na agenda", com a frase que explica (teste de estresse 3)', () => {
    const nota = 'Previstas no mês: as tarefas que já estão na agenda mais as que a programação atual das rotas ainda vai gerar até o último dia do mês.';
    abrir(<RelatorioDoCliente dados={relatorio({ mes_fechado: false, corpo: corpo({
      rotinas: [{ ambiente: 'Banheiro', previstas: 12, previstas_no_mes: 69, no_prazo: 6, com_atraso: 0, nao_feitas: 1, vencidas: 1, a_vencer: 4, pct: '75,0%' },
        { ambiente: 'Refeitório', previstas: 0, previstas_no_mes: 19, no_prazo: 0, com_atraso: 0, nao_feitas: 0, vencidas: 0, a_vencer: 0, pct: '—' }],
      rotinas_em_aberto: true, rotinas_nota: 'A vencer: não entram na conta.',
      rotinas_colunas: { agenda: 'Já na agenda', do_mes: true, nota } }) })} />);
    expect(screen.getByRole('columnheader', { name: 'Previstas no mês' })).toBeInTheDocument();
    expect(screen.getByRole('columnheader', { name: 'Já na agenda' })).toBeInTheDocument();
    expect(screen.queryByRole('columnheader', { name: 'Previstas' })).toBeNull();
    const celulas = (ambiente: string) => Array.from(screen.getByRole('rowheader', { name: ambiente }).closest('tr')!.querySelectorAll('td')).map((td) => td.textContent);
    expect(celulas('Banheiro')).toEqual(['69', '12', '6', '0', '1', '1', '4', '75,0%']);
    expect(celulas('Refeitório').slice(0, 2)).toEqual(['19', '0']);
    expect(screen.getByTestId('rotinas-do-mes')).toHaveTextContent(nota);
  });

  it('relatório congelado antes da projeção por ambiente: a agenda já vem com o nome certo, sem a coluna do mês', () => {
    abrir(<RelatorioDoCliente dados={relatorio({ mes_fechado: false, corpo: corpo({
      rotinas_colunas: { agenda: 'Já na agenda', do_mes: false, nota: 'Já na agenda: as tarefas que o sistema já tinha gerado.' } }) })} />);
    expect(screen.getByRole('columnheader', { name: 'Já na agenda' })).toBeInTheDocument();
    expect(screen.queryByRole('columnheader', { name: 'Previstas no mês' })).toBeNull();
    expect(screen.getByTestId('rotinas-do-mes')).toHaveTextContent('Já na agenda: as tarefas que o sistema já tinha gerado.');
  });

  it('mês fechado: sem as colunas das tarefas em aberto e sem a projeção', () => {
    abrir(<RelatorioDoCliente dados={relatorio({ corpo: corpo({ rotinas_em_aberto: false, andamento: null }) })} />);
    expect(screen.queryByRole('columnheader', { name: 'Vencidas em aberto' })).toBeNull();
    expect(screen.queryByTestId('mes-em-andamento')).toBeNull();
    expect(screen.queryByTestId('rotinas-nota')).toBeNull();
    // A coluna segue "Previstas" (tudo o que estava previsto já foi gerado).
    expect(screen.getByRole('columnheader', { name: 'Previstas' })).toBeInTheDocument();
    expect(screen.queryByTestId('rotinas-do-mes')).toBeNull();
  });

  it('sem nota, mas com movimento: "sem nota ainda" e o que há no mês — não "sem movimento" (teste de estresse)', () => {
    const detalhe = 'Há movimento no mês: 3 tarefas da rota a vencer e 1 chamado em aberto. A nota só conta o que já venceu ou foi encerrado.';
    abrir(<RelatorioDoCliente dados={relatorio({ mes_fechado: false, corpo: corpo({
      nota: null, sem_nota: { situacao: 'em_andamento', texto: 'sem nota ainda', detalhe },
      indicadores: [{ chave: 'aderencia', rotulo: 'Aderência à rota', pct: '—', base: '3 tarefas a vencer' }] }) })} />);
    expect(screen.getByTestId('sem-nota')).toHaveTextContent('sem nota ainda');
    expect(screen.getByTestId('sem-nota-detalhe')).toHaveTextContent(detalhe);
    expect(screen.getByText('3 tarefas a vencer')).toBeInTheDocument();
    expect(screen.queryByText('sem movimento no mês')).toBeNull();
  });

  it('as ações vão ao mesmo caminho da antiga, com o formulário', async () => {
    vi.spyOn(window, 'confirm').mockReturnValue(true);
    abrir(<RelatorioDoCliente dados={relatorio()} />, '/relatorios/cliente/3/2026-09');
    await userEvent.type(screen.getByLabelText('Recado ao cliente (opcional)'), 'Oi');
    await userEvent.click(screen.getByRole('button', { name: 'Salvar recado' }));
    await waitFor(() => expect(chamadas).toHaveLength(1));
    expect(chamadas[0].url).toBe('/api/v1/relatorios/cliente/3/2026-09/recado');
    expect((chamadas[0].init!.body as FormData).get('recado')).toBe('Oi');
    await userEvent.click(document.querySelector('input[value="execucao:5"]')!);
    await userEvent.click(screen.getByRole('button', { name: 'Salvar as fotos' }));
    await waitFor(() => expect(chamadas).toHaveLength(2));
    expect(chamadas[1].url).toBe('/api/v1/relatorios/cliente/3/2026-09/fotos');
    expect((chamadas[1].init!.body as FormData).getAll('foto')).toEqual(['chamado:9', 'execucao:5']);
    await userEvent.click(screen.getByRole('button', { name: /Liberar para o cliente/ }));
    await waitFor(() => expect(chamadas).toHaveLength(3));
    expect(chamadas[2].url).toBe('/api/v1/relatorios/cliente/3/2026-09/liberar');
  });
});

function linha(extra: Partial<LinhaDoPainel> = {}): LinhaDoPainel {
  return {
    local_id: 3, local: 'CD 1', nota: '85,3 · Boa', faixa: 'boa',
    indicadores: [{ pct: '50,0%', base: '1 de 2' }, null],
    elogios: { media: '4,5', total: 2 }, atrasadas: 2, atrasadas_url: '/novo/demandas/?local=3&situacao=atrasada', ...extra };
}

function painel(extra: Partial<DadosDoPainel> = {}): DadosDoPainel {
  return {
    de: '2026-10-04', ate: '2026-11-02', de_br: '04/10/2026', ate_br: '02/11/2026', faixa_critica: 70, faixa_boa: 85,
    indicadores: ['Aderência à rota', 'Visitas conformes'],
    resumo: { media: '85,3', faixas: [['Crítica', 0], ['Atenção', 0], ['Boa', 1]], sem_dado: 1 },
    linhas: [linha(), linha({ local_id: 4, local: 'CD 2', nota: null, faixa: null, elogios: null, atrasadas: 0, indicadores: [null, null] })],
    grupos: null, ...extra };
}

describe('o painel', () => {
  it('mostra as notas, os indicadores, os elogios e o atrasado como a antiga', async () => {
    abrir(<Painel dados={painel()} />, '/painel');
    expect(screen.getByText(/Abaixo de 70: crítica; de 70 a 84: atenção; 85 ou mais: boa\./)).toBeInTheDocument();
    expect(screen.getByText('85,3 · Boa')).toHaveClass('fc-nota-boa');
    expect(screen.getByText('sem dado')).toBeInTheDocument();
    expect(screen.getByText('Sem movimento')).toBeInTheDocument();
    expect(screen.getByText('2 avaliação(ões)')).toBeInTheDocument();
    expect(screen.getByRole('link', { name: '2' })).toHaveAttribute('href', '/demandas/?local=3&situacao=atrasada');
    expect(screen.getByText('O período vai de 04/10/2026 a 02/11/2026.', { exact: false })).toBeInTheDocument();
    expect(document.getElementById('pde')).toHaveValue('2026-10-04');
    await userEvent.click(screen.getByRole('button', { name: 'Ver' }));
    expect(screen.getByTestId('onde')).toHaveTextContent('/painel?de=2026-10-04&ate=2026-11-02');
  });

  it('atrasado agora: o número da conta única, com as partes e os dois caminhos (teste de estresse 3)', () => {
    abrir(<Painel dados={painel({ linhas: [
      linha({ atrasadas: 4, atraso: { paradas: 1, demandas: 3, total: 4, texto: '1 parada da rota, 2 chamados e 1 aviso pelo QR',
        url_demandas: '/novo/demandas/?local=3&situacao=atrasada', url_paradas: '/novo/rotas/ao-vivo?local=3' } }),
      // Só paradas: o número leva ao Rotas ao vivo.
      linha({ local_id: 4, local: 'CD 2', atrasadas: 2, atraso: { paradas: 2, demandas: 0, total: 2, texto: '2 paradas da rota',
        url_demandas: null, url_paradas: '/novo/rotas/ao-vivo?local=4' } }),
      linha({ local_id: 5, local: 'CD 3', atrasadas: 0, atraso: null })] })} />, '/painel');
    const cd1 = screen.getByTestId('atrasado-3');
    expect(cd1).toHaveTextContent('41 parada da rota, 2 chamados e 1 aviso pelo QR');
    expect(within(cd1).getByRole('link', { name: '4' })).toHaveAttribute('href', '/demandas/?local=3&situacao=atrasada');
    expect(within(cd1).getByRole('link', { name: 'ver as rotas ao vivo' })).toHaveAttribute('href', '/rotas/ao-vivo?local=3');
    const cd2 = screen.getByTestId('atrasado-4');
    expect(within(cd2).getByRole('link', { name: '2' })).toHaveAttribute('href', '/rotas/ao-vivo?local=4');
    expect(within(cd2).queryByRole('link', { name: 'ver as rotas ao vivo' })).toBeNull();
    expect(screen.getByTestId('atrasado-5')).toHaveTextContent('0');
  });

  it('agrupado por cliente; sem local', () => {
    const { unmount } = abrir(<Painel dados={painel({ grupos: [{ cliente: 'Grupo GL', media: '85,3', linhas: [linha()] }] })} />);
    expect(screen.getByRole('heading', { name: /Grupo GL/ })).toHaveAttribute('id', 'tit-g1');
    expect(screen.getByText('· nota média 85,3')).toBeInTheDocument();
    expect(screen.queryByText('CD 2')).toBeNull();
    unmount();
    abrir(<Painel dados={painel({ linhas: [], resumo: { media: '—', faixas: [['Crítica', 0]], sem_dado: 0 } })} />);
    expect(screen.getByText('Nenhum local na sua carteira.')).toBeInTheDocument();
    expect(screen.queryByText('Sem movimento')).toBeNull();
  });

  it('sem nota: separa o local em andamento do local sem movimento (teste de estresse)', () => {
    const detalhe = 'Há movimento no período: 3 tarefas da rota a vencer. A nota só conta o que já venceu ou foi encerrado.';
    abrir(<Painel dados={painel({
      resumo: { media: '—', faixas: [['Crítica', 0], ['Atenção', 0], ['Boa', 0]], sem_dado: 2, em_andamento: 1 },
      linhas: [
        linha({ local_id: 5, local: 'CD novo', nota: null, faixa: null, elogios: null, atrasadas: 0, indicadores: [null, null],
          sem_nota: { situacao: 'em_andamento', texto: 'sem nota ainda', detalhe } }),
        linha({ local_id: 6, local: 'CD parado', nota: null, faixa: null, elogios: null, atrasadas: 0, indicadores: [null, null],
          sem_nota: { situacao: 'sem_movimento', texto: 'sem movimento no período', detalhe: '' } })] })} />);
    const novo = screen.getByRole('rowheader', { name: 'CD novo' }).closest('tr')!;
    expect(novo).toHaveTextContent('em andamento');
    expect(novo.querySelector('[title]')).toHaveAttribute('title', detalhe);
    expect(screen.getByRole('rowheader', { name: 'CD parado' }).closest('tr')).toHaveTextContent('sem movimento');
    // Os cartões do resumo: um em andamento, um sem movimento — e não "2 sem dado".
    expect(screen.getByText('Em andamento, sem nota ainda').nextElementSibling).toHaveTextContent('1');
    expect(screen.getByText('Sem movimento').nextElementSibling).toHaveTextContent('1');
    expect(screen.getByText(/só entra o que venceu ou foi encerrado/)).toBeInTheDocument();
  });

  it('base pequena: o local não ganha nota nem faixa, e o painel diz o porquê (teste de estresse 2)', () => {
    const detalhe = 'Só 1 item apurado no período (aderência à rota: 0 de 1). A nota aparece com pelo menos 5 itens apurados ou quando o período fechar: com tão pouco, um item só decidiria a nota.';
    abrir(<Painel dados={painel({
      base_minima: 5,
      resumo: { media: '—', faixas: [['Crítica', 0], ['Atenção', 0], ['Boa', 0]], sem_dado: 1, em_andamento: 0, base_insuficiente: 1 },
      linhas: [linha({ local_id: 5, local: 'CD novo', nota: null, faixa: null, elogios: null, atrasadas: 1,
        indicadores: [{ pct: '0,0%', base: '0 de 1' }, null],
        sem_nota: { situacao: 'base_insuficiente', texto: 'sem nota ainda: base pequena', detalhe } })] })} />);
    const novo = screen.getByRole('rowheader', { name: 'CD novo' }).closest('tr')!;
    // Nada de "0,0 · Crítica": o selo diz que a base é pequena, com a conta no título.
    expect(novo).not.toHaveTextContent('Crítica');
    expect(within(novo).getByTestId('base-pequena')).toHaveTextContent('sem nota aindabase pequena');
    expect(within(novo).getByTestId('base-pequena')).toHaveAttribute('title', detalhe);
    // O indicador continua à mostra (0 de 1): o dado não some, só não vira nota.
    expect(novo).toHaveTextContent('0 de 1');
    expect(screen.getByTestId('cartao-base-pequena')).toHaveTextContent('Base pequena, sem nota ainda1');
    expect(screen.queryByText('Sem movimento')).toBeNull();
    expect(screen.getByText('Crítica', { selector: '.small' }).nextElementSibling).toHaveTextContent('0');
  });
});

describe('as telas abrem pelo seu pedaço do build', () => {
  it('o relatório e o painel carregam sob demanda, dentro da casca', async () => {
    respostas['/api/v1/eu'] = { status: 200, corpo: EU };
    respostas['/api/v1/relatorios/cliente/3/2026-09'] = { status: 200, corpo: relatorio() };
    respostas['/api/v1/painel'] = { status: 200, corpo: painel() };
    const { unmount } = render(
      <QueryClientProvider client={new QueryClient()}>
        <MemoryRouter initialEntries={['/relatorios/cliente/3/2026-09']}><App /></MemoryRouter>
      </QueryClientProvider>);
    expect(await screen.findByRole('heading', { name: 'CD 1' })).toBeInTheDocument();
    expect(document.querySelector('[data-tela-pronta="relatorio-cliente"]')).not.toBeNull();
    unmount();
    render(
      <QueryClientProvider client={new QueryClient()}>
        <MemoryRouter initialEntries={['/painel']}><App /></MemoryRouter>
      </QueryClientProvider>);
    expect(await screen.findByRole('heading', { name: 'Painel' })).toBeInTheDocument();
    expect(document.querySelector('[data-tela-pronta="painel"]')).not.toBeNull();
  });
});

describe('a prévia como o cliente vê', () => {
  it('não liberado: diz que é prévia, que nada foi liberado, e mostra o que o portal mostra', () => {
    abrir(<PreviaDoRelatorio dados={previa({}, 'Reforço no 2º andar')} />);
    const faixa = screen.getByRole('note');
    expect(faixa).toHaveTextContent('PRÉVIA · como o cliente vê');
    expect(faixa).toHaveTextContent('Ele ainda não foi liberado: o cliente não vê nada deste mês.');
    expect(faixa).toHaveTextContent('Abrir esta prévia não libera nem muda nada');
    // O corpo e o recado do portal, dentro da moldura.
    const moldura = screen.getByLabelText('O que o cliente vê');
    expect(moldura).toHaveTextContent('CD 1');
    expect(moldura).toHaveTextContent('Setembro de 2026');
    expect(moldura).toHaveTextContent('Recado da coordenação');
    expect(moldura).toHaveTextContent('85,3 · Boa');
    // Só leitura: nenhum formulário, nenhum botão de envio.
    expect(document.querySelector('form')).toBeNull();
    expect(screen.queryByRole('button')).toBeNull();
    expect(screen.getByRole('link', { name: /Voltar ao relatório/ })).toHaveAttribute('href', '/relatorios/cliente/3/2026-09');
    // Sem liberação, não há outra versão para comparar.
    expect(screen.queryByRole('link', { name: /Ver a versão que o cliente tem hoje/ })).toBeNull();
  });

  it('mês em andamento: avisa que os números mudam e que a liberação só abre no dia 1º', () => {
    abrir(<PreviaDoRelatorio dados={previa({ mes_fechado: false })} />);
    expect(screen.getByRole('note')).toHaveTextContent('O mês ainda está em andamento');
    expect(screen.getByRole('note')).toHaveTextContent('a liberação real só abre no dia 1º do mês seguinte');
  });

  it('liberado: mostra a versão do cliente e deixa comparar com a de agora', () => {
    const { unmount } = abrir(<PreviaDoRelatorio dados={previa({ versao: 'liberada', liberado: true, liberado_em: '02/10/2026 09:15' })} />);
    expect(screen.getByRole('note')).toHaveTextContent('o cliente tem hoje no portal, liberada em 02/10/2026 09:15');
    expect(screen.getByRole('link', { name: 'Ver como ficaria com os números de agora' })).toHaveAttribute('href', '/relatorios/cliente/3/2026-09/previa?versao=atual');
    unmount();
    abrir(<PreviaDoRelatorio dados={previa({ versao: 'atual', liberado: true, liberado_em: '02/10/2026 09:15' })} />);
    expect(screen.getByRole('note')).toHaveTextContent('ficaria se fosse liberado de novo agora');
    expect(screen.getByRole('note')).toHaveTextContent('O cliente continua vendo a versão liberada em 02/10/2026 09:15.');
    expect(screen.getByRole('link', { name: 'Ver a versão que o cliente tem hoje' })).toHaveAttribute('href', '/relatorios/cliente/3/2026-09/previa?versao=liberada');
  });
});
