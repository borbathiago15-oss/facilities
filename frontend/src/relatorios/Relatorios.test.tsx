import { QueryClient, QueryClientProvider } from '@tanstack/react-query';
import { render, screen, waitFor, within } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { MemoryRouter, Route, Routes, useLocation } from 'react-router';
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import { App } from '../App';
import { Painel } from '../paineis/Painel';
import type { DadosDoPainel, ItemDaTendencia, LinhaDoPainel } from '../paineis/tipos';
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

const FECHADO = { situacao: 'fechado' as const, rotulo: 'Mês fechado', texto: 'Mês fechado: de 01/09 a 30/09/2026.' };
const EM_ABERTO = { situacao: 'em_aberto' as const, rotulo: 'Mês em aberto — parcial até hoje (10/10)',
  texto: 'Mês em aberto: os números são parciais, vão até hoje (10/10) e ainda mudam. O mês fecha em 31/10/2026.' };

function inicio(extra: Partial<DadosDoInicio> = {}): DadosDoInicio {
  return {
    mes: '2026-09', nome_do_mes: 'Setembro de 2026', em_andamento: false, nome_do_anterior: 'agosto de 2026', periodo: FECHADO,
    locais: [
      { id: 3, nome: 'CD 1', cliente: 'Grupo GL', contrato: 'Logística 2026', de_teste: null, liberado: true, liberado_em: '02/10 09:15', url: '/novo/relatorios/cliente/3/2026-09' },
      { id: 4, nome: 'CD 2', cliente: 'Sem cliente ligado', contrato: null, de_teste: null, liberado: false, liberado_em: null, url: '/novo/relatorios/cliente/4/2026-09' }],
    links: { anterior: '/novo/relatorios/?mes=2026-08', seguinte: '/novo/relatorios/?mes=2026-10' }, ...extra };
}

const NOTA_DO_PRAZO = 'No prazo: dos chamados resolvidos no mês que tinham prazo, quantos foram resolvidos dentro dele. Chamado sem prazo não entra na conta.';
const NOTA_DA_LISTA = 'A lista mostra os primeiros 1 de 40 chamados do mês; os números acima contam todos.';

/** O corpo como o servidor manda hoje: o que não tem base vem "Sem dados",
 *  as frases já prontas (sem "(s)"), o cabeçalho e a situação do mês. */
function corpo(extra: Partial<CorpoDoRelatorio> = {}): CorpoDoRelatorio {
  return {
    nota: { texto: '85,3 · Boa', faixa: 'boa' }, variacao: '+2,5 pontos sobre o mês anterior', variacao_sentido: 'sobe',
    cabecalho: [['Cliente:', 'Grupo GL'], ['Contrato:', 'Logística 2026'], ['Operação:', 'CD 1']],
    periodo: FECHADO, de_teste: null,
    indicadores: [
      { chave: 'aderencia', rotulo: 'Aderência à rota', pct: '50,0%', base: '1 de 2' },
      { chave: 'visitas', rotulo: 'Visitas conformes', pct: 'Sem dados', base: 'nada a medir' }],
    rotinas: [{ ambiente: 'Banheiro', previstas: 2, no_prazo: 1, com_atraso: 0, nao_feitas: 1, pct: '50,0%' }],
    chamados: { abertos: 1, resolvidos: 1, pct_no_prazo: '100,0%', tempo_medio: '24,0 h', pendentes_no_fim: 0,
      resumo: '1 aberto no mês · 1 resolvido · 100,0% no prazo (1 de 1 com prazo) · tempo médio de solução 24,0 h · 0 em aberto no fim do mês.',
      notas: [NOTA_DO_PRAZO, NOTA_DA_LISTA],
      lista: [{ numero: 'CH-1', titulo: 'Lâmpada', categoria: 'Elétrica', aberto_em: '10/09 05:00', resolvido_em: 'Em aberto', situacao: 'Aberto', de_antes: false }],
      lista_cortada: true },
    ncs: { total: 1, corrigidas: 0, resumo: '1 item não conforme nos checklists; nenhum corrigido por chamado ainda.', itens: [['Piso limpo?', 1]] },
    ocorrencias: { total: 2, resolvidas: 1, pct_no_prazo: 'Sem dados', tempo_medio: '35 min' },
    visitas: { programadas: 4, feitas: 3, conformes: 2 },
    cobrancas: { abertas: 1, respondidas: 1, no_prazo: 1, encerradas: 0 },
    linhas_do_mes: [
      ['Avisos pelo QR', '2 recebidos, 1 resolvido, no prazo: Sem dados (nenhum aviso com prazo teve resultado), tempo médio até resolver 35 min'],
      ['Visitas de supervisão', '3 feitas de 4 previstas; 2 sem nenhum item não conforme'],
      ['Cobranças do cliente', '1 aberta, 1 respondida (1 no prazo), 0 encerradas']],
    elogios: { total: 2, media: '4,5', resumo: 'Média 4,5 de 5 estrelas em 2 avaliações pelo QR dos pontos.', pedidos_limpeza_resumo: null,
      comentarios: [{ texto: 'Muito limpo', nota: 5, estrelas: 'estrelas', onde: 'Hall · Porta', quando: '12/09' }],
      pedidos_limpeza: { total: 0, concluidos: 0, abertos: 0, tempo_medio: 'Sem dados' } },
    fotos: [{ ref: 'chamado:9', legenda: 'CH-1 · Lâmpada · depois', url: '/chamados/anexos/9' }], fotos_total: 1,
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
    // Cliente › Contrato na linha de cima, a operação embaixo.
    expect(screen.getByRole('link', { name: /CD 1/ })).toHaveTextContent('Grupo GL · Logística 2026CD 1');
    expect(screen.getByRole('link', { name: /CD 2/ })).toHaveTextContent('Sem cliente ligadoCD 2');
    // "Mês fechado" só no mês que fechou.
    expect(screen.getByTestId('periodo-do-mes')).toHaveTextContent('Mês fechado');
    expect(screen.getByTestId('periodo-do-mes')).toHaveClass('text-bg-secondary');
    expect(screen.getByRole('link', { name: 'Mês seguinte' })).toHaveAttribute('href', '/relatorios/?mes=2026-10');
    await userEvent.click(screen.getByRole('link', { name: 'Mês anterior' }));
    expect(screen.getByTestId('onde')).toHaveTextContent('/relatorios/?mes=2026-08');
  });

  it('o mês em aberto não se diz fechado; depois dele não há mês seguinte', () => {
    abrir(<InicioDosRelatorios dados={inicio({ mes: '2026-10', nome_do_mes: 'Outubro de 2026', em_andamento: true,
      nome_do_anterior: 'setembro de 2026', periodo: EM_ABERTO,
      links: { anterior: '/novo/relatorios/?mes=2026-09', seguinte: null } })} />);
    const selo = screen.getByTestId('periodo-do-mes');
    expect(selo).toHaveTextContent('Mês em aberto — parcial até hoje (10/10)');
    expect(selo).toHaveClass('text-bg-warning');
    expect(selo).toHaveAttribute('title', EM_ABERTO.texto);
    expect(screen.queryByText('Mês fechado')).toBeNull();
    expect(screen.queryByRole('link', { name: 'Mês seguinte' })).toBeNull();
    expect(screen.getByRole('button', { name: 'Mês seguinte (ainda não começou)' })).toBeDisabled();
  });

  it('o mês que ainda não começou não mostra lista com cara de resultado', () => {
    const texto = 'Março de 2027 ainda não começou: o relatório aparece a partir de 01/03/2027.';
    abrir(<InicioDosRelatorios dados={inicio({ mes: '2027-03', nome_do_mes: 'Março de 2027', em_andamento: true, locais: [],
      nome_do_anterior: 'fevereiro de 2027', periodo: { situacao: 'futuro', rotulo: 'Mês que ainda não começou', texto },
      links: { anterior: '/novo/relatorios/?mes=2027-02', seguinte: null } })} />);
    expect(screen.getByTestId('mes-futuro')).toHaveTextContent(texto);
    expect(screen.getByRole('link', { name: 'Ver fevereiro de 2027' })).toHaveAttribute('href', '/relatorios/?mes=2027-02');
    expect(screen.queryByTestId('relatorios-vazio')).toBeNull();
    expect(screen.queryByTestId('mes-em-andamento')).toBeNull();
  });

  it('a operação de teste leva o selo; carteira longa tem busca', async () => {
    const locais = Array.from({ length: 9 }, (_, i) => ({
      id: i + 1, nome: i === 2 ? 'Armazém Sul' : `CD ${i + 1}`, cliente: i === 2 ? 'Grupo Alfa' : 'Grupo GL', contrato: i === 2 ? 'Frios' : null,
      de_teste: i === 0 ? 'Teste — fora dos indicadores' : null, liberado: false, liberado_em: null, url: `/novo/relatorios/cliente/${i + 1}/2026-09` }));
    abrir(<InicioDosRelatorios dados={inicio({ locais })} />);
    expect(screen.getByTestId('de-teste')).toHaveTextContent('Teste — fora dos indicadores');
    expect(screen.getByTestId('de-teste').closest('a')).toHaveAttribute('href', '/relatorios/cliente/1/2026-09');
    expect(screen.getByTestId('busca-relatorio-achados')).toHaveTextContent('9 operações');
    await userEvent.type(screen.getByLabelText('Buscar operação'), 'frios');       // pelo contrato
    expect(screen.getByTestId('busca-relatorio-achados')).toHaveTextContent('1 de 9 operações');
    expect(screen.getByRole('link', { name: /Armazém Sul/ })).toBeInTheDocument();
    expect(screen.queryByRole('link', { name: /CD 2/ })).toBeNull();
    await userEvent.clear(screen.getByLabelText('Buscar operação'));
    await userEvent.type(screen.getByLabelText('Buscar operação'), 'xpto');
    expect(screen.getByTestId('busca-sem-resultado')).toHaveTextContent('Nada encontrado com “xpto”.');
  });

  it('o mês em andamento diz que ainda não libera e leva ao mês que fechou (teste 360-3)', async () => {
    abrir(<InicioDosRelatorios dados={inicio()} />);
    // O mês fechado (o de sempre) não mostra o recado.
    expect(screen.queryByTestId('mes-em-andamento')).toBeNull();
    abrir(<InicioDosRelatorios dados={inicio({ mes: '2026-10', nome_do_mes: 'Outubro de 2026', em_andamento: true,
      nome_do_anterior: 'setembro de 2026', periodo: EM_ABERTO,
      links: { anterior: '/novo/relatorios/?mes=2026-09', seguinte: null } })} />);
    const recado = screen.getByTestId('mes-em-andamento');
    expect(recado.textContent).toContain('Este mês ainda não fechou');
    expect(recado.textContent).toContain('a liberação para o cliente abre no dia 1º do mês seguinte');
    const atalho = screen.getByRole('link', { name: 'Ver setembro de 2026, que já fechou' });
    expect(atalho).toHaveAttribute('href', '/relatorios/?mes=2026-09');
  });

  it('sem operação na carteira: diz por quê e o que fazer', () => {
    abrir(<InicioDosRelatorios dados={inicio({ locais: [] })} />);
    expect(screen.getByTestId('relatorios-vazio')).toHaveTextContent('Nenhuma operação na sua carteira, por isso não há relatório para mostrar. Peça a um administrador para ligar você às operações em Pessoas e acessos.');
  });
});

describe('o relatório do mês', () => {
  it('mostra o corpo como a antiga, com o PDF e o Excel do servidor', () => {
    abrir(<RelatorioDoCliente dados={relatorio()} />);
    expect(screen.getByText('85,3 · Boa')).toHaveClass('fc-nota-boa');
    // A variação com a seta (os dois meses têm nota).
    expect(screen.getByTestId('variacao')).toHaveTextContent('▲ +2,5 pontos sobre o mês anterior');
    expect(within(screen.getByTestId('variacao')).getByLabelText('subiu')).toBeInTheDocument();
    // O topo: Cliente › Contrato › Operação, e "Mês fechado" (o mês fechou).
    const topo = screen.getByTestId('cabecalho-do-relatorio');
    expect([...topo.querySelectorAll('dt')].map((dt) => `${dt.textContent} ${dt.nextElementSibling!.textContent}`)).toEqual([
      'Cliente: Grupo GL', 'Contrato: Logística 2026', 'Operação: CD 1']);
    expect(within(topo).getByTestId('periodo-do-mes')).toHaveTextContent('Mês fechado');
    expect(topo).toHaveTextContent('Mês fechado: de 01/09 a 30/09/2026.');
    expect(screen.queryByTestId('de-teste')).toBeNull();
    expect(screen.getByText('1 de 2')).toBeInTheDocument();
    // O indicador sem base: "Sem dados" (não 0%), com o porquê.
    const visitas = screen.getByText('Visitas conformes').parentElement!;
    expect(visitas).toHaveTextContent('Visitas conformesSem dadosnada a medir');
    // Os chamados: os números, a frase com a base de cada um e o que medem.
    expect(screen.getByTestId('numeros-dos-chamados')).toHaveTextContent('1 aberto no mês1 resolvido100,0% no prazo24,0 h tempo médio de solução0 em aberto no fim do mês');
    expect(screen.getByTestId('resumo-dos-chamados')).toHaveTextContent('100,0% no prazo (1 de 1 com prazo)');
    expect([...screen.getByTestId('notas-dos-chamados').querySelectorAll('li')].map((li) => li.textContent)).toEqual([NOTA_DO_PRAZO, NOTA_DA_LISTA]);
    expect(screen.getByTestId('resumo-das-ncs')).toHaveTextContent('1 item não conforme nos checklists; nenhum corrigido por chamado ainda.');
    // As frases do servidor (as mesmas do PDF e do Excel): sem "(s)", sem "—".
    expect([...screen.getByTestId('linhas-do-mes').querySelectorAll('li')].map((li) => li.textContent)).toEqual([
      'Avisos pelo QR: 2 recebidos, 1 resolvido, no prazo: Sem dados (nenhum aviso com prazo teve resultado), tempo médio até resolver 35 min',
      'Visitas de supervisão: 3 feitas de 4 previstas; 2 sem nenhum item não conforme',
      'Cobranças do cliente: 1 aberta, 1 respondida (1 no prazo), 0 encerradas']);
    expect(document.body.textContent).not.toMatch(/\(s\)|\(ões\)/);
    expect(screen.getByTestId('linhas-do-mes').textContent).not.toContain('—');
    expect(screen.getByTestId('resumo-dos-elogios')).toHaveTextContent('4,5 de 5 em 2 avaliações pelo QR dos pontos no mês.');
    expect(screen.getByText('(5 estrelas · Hall · Porta · 12/09)')).toBeInTheDocument();
    expect(screen.getByTestId('pedidos-limpeza')).toHaveTextContent('Pedidos de limpeza pelo QR: nenhum no mês.');
    // O número ao lado de "Fotos do mês" é a contagem das fotos da tela.
    expect(screen.getByTestId('fotos-total')).toHaveTextContent('(1 foto)');
    expect(screen.getAllByRole('img', { name: 'CH-1 · Lâmpada · depois' })).toHaveLength(1);
    // No celular cada linha vira um cartão: a tabela e o rótulo de cada célula.
    const chamado = screen.getByText('Lâmpada').closest('tr')!;
    expect(chamado.closest('table')).toHaveClass('tab-cartao');
    expect([...chamado.querySelectorAll('td')].map((td) => [td.dataset.rot, td.textContent])).toEqual([
      ['Nº', 'CH-1'], ['Assunto', 'Lâmpada'], ['Tipo', 'Elétrica'], ['Aberto', '10/09 05:00'], ['Resolvido', 'Em aberto'], ['Situação', 'Aberto']]);
    expect(screen.getByRole('link', { name: /PDF/ })).toHaveAttribute('href', '/relatorios/cliente/3/2026-09/arquivo.pdf');
    expect(screen.getByRole('link', { name: /Excel/ })).toHaveAttribute('href', '/relatorios/cliente/3/2026-09/arquivo.xlsx');
    expect(screen.getByRole('link', { name: 'Relatórios' })).toHaveAttribute('href', '/relatorios/?mes=2026-09');
    expect(screen.getByText('Ainda não liberado ao cliente')).toHaveClass('text-bg-light');
    expect(screen.getByRole('button', { name: /Liberar para o cliente/ })).toBeInTheDocument();
    expect(screen.queryByText('Recado da coordenação')).toBeNull();
    // A escolha: a amostra automática, sem o "Voltar para a amostra".
    expect([...document.querySelectorAll('input[name=foto]:checked')].map((i) => i.getAttribute('value'))).toEqual(['chamado:9']);
    expect(screen.queryByRole('button', { name: 'Voltar para a amostra automática' })).toBeNull();
  });

  it('liberado e com números novos: o aviso, liberar de novo e recolher', () => {
    abrir(<RelatorioDoCliente dados={relatorio({ liberado_em: '02/10/2026 09:15', recado: 'Reforço no 2º andar',
      // Vírgula decimal, e "Sem dados" onde não havia número (não "—").
      mudou: [['Nota do mês', '85,3', '80,1'], ['Elogios do público', 'Sem dados', '3']],
      escolha: { ...relatorio().escolha!, automatica: false } })} />);
    expect(screen.getByText('Liberado ao cliente em 02/10/2026 09:15')).toHaveClass('text-bg-success');
    expect(screen.getByText('Os números mudaram depois da liberação.')).toBeInTheDocument();
    expect(screen.getByText('Nota do mês: 85,3 → 80,1')).toBeInTheDocument();
    expect(screen.getByText('Elogios do público: Sem dados → 3')).toBeInTheDocument();
    expect(screen.getByRole('button', { name: /Liberar a versão atual/ })).toBeInTheDocument();
    expect(screen.getByRole('button', { name: 'Retirar do cliente' })).toBeInTheDocument();
    expect(screen.getByText('Recado da coordenação')).toBeInTheDocument();
    expect(screen.getByLabelText('Recado ao cliente (opcional)')).toHaveValue('Reforço no 2º andar');
    expect(screen.getByRole('button', { name: 'Voltar para a amostra automática' })).toBeInTheDocument();
  });

  it('liberado sem mudança: só o recolher; mês aberto: o aviso do dia 1º', () => {
    const { unmount } = abrir(<RelatorioDoCliente dados={relatorio({ liberado_em: '02/10/2026 09:15' })} />);
    expect(screen.queryByRole('button', { name: /Liberar/ })).toBeNull();
    expect(screen.getByRole('button', { name: 'Retirar do cliente' })).toBeInTheDocument();
    unmount();
    abrir(<RelatorioDoCliente dados={relatorio({ mes_fechado: false })} />);
    expect(screen.getByText(/O mês ainda não acabou: a liberação abre no dia 1º do mês seguinte\./)).toBeInTheDocument();
    expect(screen.queryByRole('button', { name: /Liberar/ })).toBeNull();
    // Mesmo com o mês aberto, a prévia está à mão (ela não libera nada).
    expect(screen.getByRole('link', { name: /Ver como o cliente vê \(prévia\)/ })).toHaveAttribute('href', '/relatorios/cliente/3/2026-09/previa');
  });

  it('a liberação real pede confirmação na própria tela; só o "Sim" libera, sem a janela do navegador', async () => {
    // A janela do navegador pode ser suprimida (aplicativo instalado): o
    // clique não podia depender dela — era o botão que "não fazia nada".
    const janela = vi.spyOn(window, 'confirm').mockReturnValue(false);
    abrir(<RelatorioDoCliente dados={relatorio()} />, '/relatorios/cliente/3/2026-09');
    expect(screen.getByRole('heading', { name: /Liberação real/ })).toBeInTheDocument();
    expect(screen.getByText(/Liberar é de verdade/)).toBeInTheDocument();
    await userEvent.click(screen.getByRole('button', { name: /Liberar para o cliente/ }));
    const pergunta = screen.getByRole('alertdialog', { name: 'Confirmação' });
    expect(pergunta).toHaveTextContent('LIBERAÇÃO REAL — não é prévia nem teste.');
    expect(pergunta).toHaveTextContent('Grupo GL passa a ver no portal o relatório de Setembro de 2026 da operação CD 1');
    expect(chamadas).toHaveLength(0);
    await userEvent.click(within(pergunta).getByRole('button', { name: 'Cancelar' }));
    expect(screen.queryByRole('alertdialog')).toBeNull();
    expect(chamadas).toHaveLength(0);
    await userEvent.click(screen.getByRole('button', { name: /Liberar para o cliente/ }));
    await userEvent.click(screen.getByRole('button', { name: 'Sim, liberar para o cliente' }));
    await waitFor(() => expect(chamadas.map((c) => c.url)).toEqual(['/api/v1/relatorios/cliente/3/2026-09/liberar']));
    expect(chamadas[0].init!.method).toBe('POST');
    expect(janela).not.toHaveBeenCalled();
  });

  it('liberar de novo (a versão atual) e retirar do cliente também pedem a confirmação', async () => {
    abrir(<RelatorioDoCliente dados={relatorio({ liberado_em: '02/10/2026 09:15', mudou: [['Nota do mês', '85.3', '80.1']] })} />);
    await userEvent.click(screen.getByRole('button', { name: /Liberar a versão atual/ }));
    expect(screen.getByRole('alertdialog')).toHaveTextContent('LIBERAÇÃO REAL');
    await userEvent.click(screen.getByRole('button', { name: 'Cancelar' }));
    await userEvent.click(screen.getByRole('button', { name: 'Retirar do cliente' }));
    expect(screen.getByRole('alertdialog')).toHaveTextContent('Grupo GL deixa de ver no portal o relatório de Setembro de 2026 da operação CD 1. A versão que ele tinha é descartada');
    expect(chamadas).toHaveLength(0);
    await userEvent.click(screen.getByRole('button', { name: 'Sim, retirar do cliente' }));
    await waitFor(() => expect(chamadas.map((c) => c.url)).toEqual(['/api/v1/relatorios/cliente/3/2026-09/recolher']));
  });

  it('liberado: diz o mês, para quem, quando e por quem — e o que ainda impede o cliente de ver', () => {
    abrir(<RelatorioDoCliente dados={relatorio({ liberado_em: '02/10/2026 09:15', liberacao: {
      texto: 'Relatório de setembro de 2026 liberado para Grupo GL em 02/10/2026 às 09:15 por Admin.',
      impedimentos: ['Grupo GL ainda não tem acesso ao portal: ninguém de lá consegue abrir o relatório. Crie o acesso em Pessoas e acessos, com o perfil Cliente.'] } })} />);
    const estado = screen.getByTestId('liberacao');
    expect(estado).toHaveTextContent('Relatório de setembro de 2026 liberado para Grupo GL em 02/10/2026 às 09:15 por Admin.');
    expect(estado).toHaveTextContent('Crie o acesso em Pessoas e acessos, com o perfil Cliente.');
    // Liberado sem o cliente conseguir ver não é "tudo certo".
    expect(estado).toHaveTextContent('Liberado, mas o cliente ainda não consegue ver.');
  });

  it('a recusa da liberação aparece na tela, com o motivo, e nada muda', async () => {
    respostas['/api/v1/relatorios/cliente/3/2026-09/liberar'] = { status: 400, corpo: {
      error: 'O mês ainda não acabou: libere a partir do dia 1º do mês seguinte.',
      recados: [], destino: '/relatorios/cliente/3/2026-09' } };
    window.history.replaceState(null, '', '/relatorios/cliente/3/2026-09');
    abrir(<RelatorioDoCliente dados={relatorio()} />, '/relatorios/cliente/3/2026-09');
    await userEvent.click(screen.getByRole('button', { name: /Liberar para o cliente/ }));
    await userEvent.click(screen.getByRole('button', { name: 'Sim, liberar para o cliente' }));
    expect(await screen.findByText('O mês ainda não acabou: libere a partir do dia 1º do mês seguinte.')).toBeInTheDocument();
    expect(screen.getByText('Ainda não liberado ao cliente')).toBeInTheDocument();
    window.history.replaceState(null, '', '/');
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
    expect(screen.getByRole('heading', { name: 'Fotos do mês (1 foto)' })).toBeInTheDocument();
  });

  it('sem nada no mês: "Sem dados" com o porquê — nunca nota, média nem percentual zero', () => {
    const detalhe = 'Nada para medir no mês: nenhuma tarefa da rota, aviso pelo QR, visita ou chamado. A nota aparece quando houver o que medir.';
    abrir(<RelatorioDoCliente dados={relatorio({ corpo: corpo({
      nota: null, sem_nota: { situacao: 'sem_movimento', texto: 'Sem dados: sem movimento no mês', detalhe },
      variacao: 'Variação sobre o mês anterior: Sem dados (falta a nota de um dos dois meses para comparar).', variacao_sentido: null,
      indicadores: [{ chave: 'aderencia', rotulo: 'Aderência à rota', pct: 'Sem dados', base: 'nada a medir' }],
      rotinas: [], fotos: [], fotos_total: 0,
      elogios: { total: 0, media: 'Sem dados', comentarios: [], resumo: 'Média de estrelas: Sem dados — nenhuma avaliação pelo QR no mês.',
        pedidos_limpeza: { total: 0, concluidos: 0, abertos: 0, tempo_medio: 'Sem dados' }, pedidos_limpeza_resumo: null },
      chamados: { abertos: 0, resolvidos: 0, pct_no_prazo: 'Sem dados', tempo_medio: 'Sem dados', pendentes_no_fim: 0,
        resumo: '0 abertos no mês · 0 resolvidos · no prazo: Sem dados (nenhum resolvido no mês) · tempo médio de solução: Sem dados · 0 em aberto no fim do mês.',
        notas: [NOTA_DO_PRAZO], lista: [], lista_cortada: false },
      ncs: { total: 0, corrigidas: 0, resumo: 'Nenhum item não conforme nos checklists do mês.', itens: [] },
      linhas_do_mes: [['Avisos pelo QR', 'Nenhum aviso recebido no mês.'], ['Visitas de supervisão', 'Nenhuma visita prevista no mês.'],
        ['Cobranças do cliente', 'Nenhuma cobrança aberta no mês.']] }), escolha: { todas: [], automatica: true, fotos_max: 12 } })} />);
    expect(screen.getByTestId('sem-nota')).toHaveTextContent('Sem dados: sem movimento no mês');
    expect(screen.getByTestId('sem-nota-detalhe')).toHaveTextContent(detalhe);
    // Sem os dois meses não há seta.
    const variacao = screen.getByTestId('variacao');
    expect(variacao).toHaveTextContent('Variação sobre o mês anterior: Sem dados (falta a nota de um dos dois meses para comparar).');
    expect(variacao.querySelector('[aria-label]')).toBeNull();
    expect(screen.getByText('Nenhuma rotina programada no mês: nada a medir. As rotinas aparecem aqui quando a operação tiver rota com tarefas no mês.')).toBeInTheDocument();
    expect(screen.getByTestId('numeros-dos-chamados')).toHaveTextContent('0 abertos no mês0 resolvidosSem dados no prazoSem dados tempo médio de solução0 em aberto no fim do mês');
    expect(screen.getByText('Nenhum chamado aberto nem resolvido no mês.')).toBeInTheDocument();
    expect(screen.getByTestId('resumo-das-ncs')).toHaveTextContent('Nenhum item não conforme nos checklists do mês.');
    expect(screen.getByTestId('resumo-dos-elogios')).toHaveTextContent('Média de estrelas: Sem dados — nenhuma avaliação pelo QR no mês.');
    expect(screen.getByText('Nenhuma foto no relatório deste mês: nenhuma foi tirada nos checklists, chamados ou visitas, ou nenhuma foi escolhida.')).toBeInTheDocument();
    expect(screen.queryByTestId('fotos-total')).toBeNull();
    expect(screen.queryByText(/Escolher as fotos/)).toBeNull();
    // Em lugar nenhum a ausência virou zero.
    expect(document.body.textContent).not.toMatch(/0,0|0%/);
  });

  it('relatório congelado antes das frases prontas: a tela monta as mesmas, sem "(s)" e sem "—"', () => {
    const antigo = corpo({ variacao: 'sem comparação com o mês anterior', variacao_sentido: undefined, cabecalho: undefined, periodo: undefined,
      de_teste: undefined, linhas_do_mes: undefined, fotos_total: undefined,
      indicadores: [{ chave: 'visitas', rotulo: 'Visitas conformes', pct: '—', base: 'sem movimento' }],
      chamados: { abertos: 2, resolvidos: 1, pct_no_prazo: '—', tempo_medio: '—', pendentes_no_fim: 1,
        lista: [{ numero: 'CH-1', titulo: 'Lâmpada', categoria: 'Elétrica', aberto_em: '10/09 05:00', resolvido_em: '—', situacao: 'Aberto' }], lista_cortada: true },
      ncs: { total: 2, corrigidas: 1, itens: [['Piso limpo?', 2]] },
      ocorrencias: { total: 2, resolvidas: 1, pct_no_prazo: '—', tempo_medio: '35 min' },
      elogios: { total: 1, media: '4,0', comentarios: [] } });
    abrir(<RelatorioDoCliente dados={relatorio({ corpo: antigo })} />);
    expect(screen.queryByTestId('cabecalho-do-relatorio')).toBeNull();
    expect(screen.getByText('Visitas conformes').parentElement).toHaveTextContent('Visitas conformesSem dadossem movimento');
    expect(screen.getByTestId('numeros-dos-chamados')).toHaveTextContent('2 abertos no mês1 resolvidoSem dados no prazoSem dados tempo médio de solução1 em aberto no fim do mês');
    expect(screen.getByText('A lista mostra os primeiros chamados; o Excel traz os mesmos números.')).toBeInTheDocument();
    expect(screen.getByTestId('resumo-das-ncs')).toHaveTextContent('2 itens não conformes nos checklists; 1 já corrigido por chamado.');
    expect([...screen.getByTestId('linhas-do-mes').querySelectorAll('li')].map((li) => li.textContent)).toEqual([
      'Avisos pelo QR: 2 recebidos, 1 resolvido, Sem dados no prazo, tempo médio 35 min',
      'Visitas de supervisão: 3 feitas de 4 previstas; 2 sem item não conforme',
      'Cobranças do cliente: 1 aberta, 1 respondida (1 no prazo), 0 encerradas']);
    expect(screen.getByTestId('resumo-dos-elogios')).toHaveTextContent('4,0 de 5 em 1 avaliação pelo QR dos pontos no mês.');
    expect(screen.queryByTestId('pedidos-limpeza')).toBeNull();
    expect(screen.getByTestId('linhas-do-mes').textContent).not.toMatch(/\(s\)|—/);
  });

  it('o mês em aberto diz até que dia os números vão, e a operação de teste leva o selo', () => {
    abrir(<RelatorioDoCliente dados={relatorio({ mes_fechado: false, corpo: corpo({ periodo: EM_ABERTO, de_teste: 'Teste — fora dos indicadores',
      chamados: { ...corpo().chamados, pendentes_no_fim: 2 } }) })} />);
    const topo = screen.getByTestId('cabecalho-do-relatorio');
    expect(within(topo).getByTestId('periodo-do-mes')).toHaveTextContent('Mês em aberto — parcial até hoje (10/10)');
    expect(topo).toHaveTextContent(EM_ABERTO.texto);
    expect(within(topo).getByTestId('de-teste')).toHaveTextContent('Teste — fora dos indicadores');
    // Nada na tela chama de fechado o mês que não fechou.
    expect(document.body.textContent).not.toContain('Mês fechado');
    expect(screen.getByTestId('numeros-dos-chamados')).toHaveTextContent('2 em aberto até agora');
    expect(screen.getByTestId('numeros-dos-chamados')).not.toHaveTextContent('no fim do mês');
  });

  it('o chamado resolvido no mês e aberto antes dele diz isso', () => {
    abrir(<RelatorioDoCliente dados={relatorio({ corpo: corpo({ chamados: { ...corpo().chamados, lista: [
      { numero: 'CH-7', titulo: 'Vazamento', categoria: 'Hidráulica', aberto_em: '28/08 10:00', resolvido_em: '02/09 09:00', situacao: 'Fechado · no prazo', de_antes: true }] } }) })} />);
    expect(screen.getByText('Vazamento').closest('tr')!.querySelector('[data-rot="Aberto"]')).toHaveTextContent('28/08 10:00 (antes do mês)');
  });

  it('mês em andamento: as tarefas vencidas e as que vão vencer em colunas separadas, e a projeção (teste de estresse)', () => {
    const frases = [
      'Mês em andamento: os números vão até 10/03 e faltam 21 dias para o mês fechar. Eles ainda mudam.',
      'Tarefas da rota até agora: 8 já venceram ou foram encerradas (6 no prazo; 1 vencida e ainda em aberto). Ainda vão vencer: 1 de hoje e 60 programadas até o fim do mês, pela programação atual das rotas.',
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
    // (No celular a linha vira um cartão: cada célula leva o rótulo dela.)
    const linha = screen.getByText('Banheiro').closest('tr')!;
    expect(Array.from(linha.querySelectorAll('td')).map((td) => [td.dataset.rot, td.textContent])).toEqual([
      ['Ambiente', 'Banheiro'], ['Previstas', '9'], ['No prazo', '6'], ['Com atraso', '0'], ['Não feitas', '1'],
      ['Vencidas em aberto', '1'], ['A vencer', '1'], ['Aderência', '75,0%']]);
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
        { ambiente: 'Refeitório', previstas: 0, previstas_no_mes: 19, no_prazo: 0, com_atraso: 0, nao_feitas: 0, vencidas: 0, a_vencer: 0, pct: 'Sem dados' }],
      rotinas_em_aberto: true, rotinas_nota: 'A vencer: não entram na conta.',
      rotinas_colunas: { agenda: 'Já na agenda', do_mes: true, nota } }) })} />);
    expect(screen.getByRole('columnheader', { name: 'Previstas no mês' })).toBeInTheDocument();
    expect(screen.getByRole('columnheader', { name: 'Já na agenda' })).toBeInTheDocument();
    expect(screen.queryByRole('columnheader', { name: 'Previstas' })).toBeNull();
    const celulas = (ambiente: string) => Array.from(screen.getByText(ambiente).closest('tr')!.querySelectorAll('td')).map((td) => td.textContent);
    expect(celulas('Banheiro')).toEqual(['Banheiro', '69', '12', '6', '0', '1', '1', '4', '75,0%']);
    // Sem tarefa apurada a aderência é "Sem dados" (não 0%).
    expect(celulas('Refeitório')).toEqual(['Refeitório', '19', '0', '0', '0', '0', '0', '0', 'Sem dados']);
    expect(screen.getByText('Refeitório').closest('tr')!.querySelector('[data-rot="Já na agenda"]')).toHaveTextContent('0');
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
      indicadores: [{ chave: 'aderencia', rotulo: 'Aderência à rota', pct: 'Sem dados', base: '3 tarefas a vencer' }] }) })} />);
    expect(screen.getByTestId('sem-nota')).toHaveTextContent('sem nota ainda');
    expect(screen.getByTestId('sem-nota-detalhe')).toHaveTextContent(detalhe);
    expect(screen.getByText('3 tarefas a vencer')).toBeInTheDocument();
    expect(screen.queryByText(/sem movimento no mês/)).toBeNull();
  });

  it('as ações vão ao mesmo caminho da antiga, com o formulário', async () => {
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
    await userEvent.click(screen.getByRole('button', { name: 'Sim, liberar para o cliente' }));
    await waitFor(() => expect(chamadas).toHaveLength(3));
    expect(chamadas[2].url).toBe('/api/v1/relatorios/cliente/3/2026-09/liberar');
  });
});

function linha(extra: Partial<LinhaDoPainel> = {}): LinhaDoPainel {
  return {
    local_id: 3, local: 'CD 1', nota: '85,3 · Boa', faixa: 'boa', sem_nota: null,
    indicadores: [{ pct: '50,0%', base: '1 de 2' }, null],
    elogios: { media: '4,5', total: 2 }, atrasadas: 2, atrasadas_url: '/novo/demandas/?local=3&situacao=atrasada', ...extra };
}

const NADA_A_MEDIR = 'Nada para medir no período: nenhuma tarefa da rota, aviso pelo QR, visita ou chamado. A nota aparece quando houver o que medir.';
const PARADO = { situacao: 'sem_movimento' as const, texto: 'Sem dados: sem movimento no período', detalhe: NADA_A_MEDIR };
/** A operação sem nada no período: sem nota, sem indicador, sem elogio. */
const SEM_NADA = { nota: null, faixa: null, elogios: null, atrasadas: 0, indicadores: [null, null], sem_nota: PARADO };

function painel(extra: Partial<DadosDoPainel> = {}): DadosDoPainel {
  return {
    de: '2026-10-04', ate: '2026-11-02', de_br: '04/10/2026', ate_br: '02/11/2026', faixa_critica: 70, faixa_boa: 85,
    base_minima: 5, de_teste_fora: 0, tendencia: null,
    indicadores: ['Aderência à rota', 'Visitas conformes'],
    resumo: { media: '85,3', faixas: [['Crítica', 0], ['Atenção', 0], ['Boa', 1]], sem_dado: 1, em_andamento: 0, base_insuficiente: 0 },
    linhas: [linha(), linha({ local_id: 4, local: 'CD 2', ...SEM_NADA })],
    grupos: null, ...extra };
}

/** Um número da tendência, como o servidor manda (``telas.relatorios._tendencia``). */
function item(extra: Partial<ItemDaTendencia> = {}): ItemDaTendencia {
  return {
    chave: 'nota', rotulo: 'Nota média', atual: '85,3', anterior: '82,8', tem_atual: true, tem_anterior: true,
    variacao: '+2,5 pontos sobre o período anterior', sentido: 'sobe',
    serie: [
      { rotulo: '04/10 a 10/10', valor: 80, texto: '80,0' },
      { rotulo: '11/10 a 17/10', valor: null, texto: 'Sem dados' },
      { rotulo: '18/10 a 24/10', valor: 0, texto: '0,0' },
      { rotulo: '25/10 a 31/10', valor: 100, texto: '100,0' }], ...extra };
}

describe('o painel', () => {
  it('mostra as notas, os indicadores, os elogios e o atrasado como a antiga', async () => {
    abrir(<Painel dados={painel()} />, '/painel');
    // As faixas sem buraco entre elas (84,5 é atenção: "até menos de 85").
    expect(screen.getByText(/Abaixo de 70: crítica; de 70 até menos de 85: atenção; 85 ou mais: boa\./)).toBeInTheDocument();
    expect(screen.getByText(/a nota só aparece com pelo menos 5 itens apurados/)).toBeInTheDocument();
    expect(screen.getByText('85,3 · Boa')).toHaveClass('fc-nota-boa');
    expect(screen.getByTestId('nota-media')).toHaveTextContent('85,3');
    // A operação sem nada no período: "Sem dados" na nota, em cada indicador e
    // nos elogios — nunca 0,0, nunca um traço. No celular, cada célula leva o
    // rótulo dela.
    const parada = screen.getByText('CD 2').closest('tr')!;
    expect(parada.closest('table')).toHaveClass('tab-cartao');
    expect([...parada.querySelectorAll('td')].map((td) => [td.dataset.rot, td.textContent])).toEqual([
      ['Operação', 'CD 2'], ['Nota', 'Sem dadossem movimento no período'], ['Aderência à rota', 'Sem dados'],
      ['Visitas conformes', 'Sem dados'], ['Elogios do público', 'Sem dados'], ['Atrasado agora', '0']]);
    expect(parada.querySelector('[title]')).toHaveAttribute('title', NADA_A_MEDIR);
    expect(screen.getByText('Sem dados (sem movimento)').nextElementSibling).toHaveTextContent('1');
    expect(parada.textContent).not.toMatch(/0,0|—/);
    expect(parada.closest('table')!.textContent).not.toMatch(/—|\(s\)|\(ões\)/);
    expect(screen.getByText('2 avaliações')).toBeInTheDocument();
    expect(screen.getByRole('link', { name: '2' })).toHaveAttribute('href', '/demandas/?local=3&situacao=atrasada');
    // Sem operação de teste fora e sem tendência no envio: nada disso na tela.
    expect(screen.queryByTestId('de-teste-fora')).toBeNull();
    expect(screen.queryByRole('heading', { name: /Tendência/ })).toBeNull();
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

  it('agrupado por cliente; sem operação na carteira', () => {
    const { unmount } = abrir(<Painel dados={painel({ grupos: [
      { cliente: 'Grupo GL', media: '85,3', linhas: [linha()] },
      { cliente: 'Sem cliente ligado', media: 'Sem dados', linhas: [linha({ local_id: 4, local: 'CD 2', ...SEM_NADA })] }] })} />);
    expect(screen.getByRole('heading', { name: /Grupo GL/ })).toHaveAttribute('id', 'tit-g1');
    expect(screen.getByRole('heading', { name: 'Grupo GL Nota média: 85,3' })).toBeInTheDocument();
    // O grupo sem nota nenhuma: a média é "Sem dados" (não zero).
    expect(screen.getByRole('heading', { name: 'Sem cliente ligado Nota média: Sem dados' })).toBeInTheDocument();
    unmount();
    abrir(<Painel dados={painel({ linhas: [], tendencia: { passo: 'por semana', anterior: '04/09/2026 a 03/10/2026', itens: [item()] },
      resumo: { media: 'Sem dados', faixas: [['Crítica', 0]], sem_dado: 0, em_andamento: 0, base_insuficiente: 0 } })} />);
    expect(screen.getByTestId('painel-vazio')).toHaveTextContent('Nenhuma operação na sua carteira. O painel mostra as operações às quais você está ligado; peça a um administrador para ligar você às operações em Pessoas e acessos.');
    expect(screen.getByTestId('nota-media')).toHaveTextContent('Sem dados');
    expect(screen.queryByText('Sem dados (sem movimento)')).toBeNull();
    // Sem operação não há o que comparar: a tendência não aparece.
    expect(screen.queryByRole('heading', { name: /Tendência/ })).toBeNull();
  });

  it('a tendência: a evolução no período e a variação contra o período anterior (visão executiva)', () => {
    abrir(<Painel dados={painel({ tendencia: { passo: 'por semana', anterior: '04/09/2026 a 03/10/2026', itens: [
      item(),
      // Caiu: a seta para baixo e o valor.
      item({ chave: 'aderencia', rotulo: 'Aderência à rota', atual: '50,0%', anterior: '75,0%', variacao: '-25,0 pontos percentuais sobre o período anterior', sentido: 'desce',
        serie: [{ rotulo: '04/10 a 10/10', valor: 50, texto: '50,0%' }] }),
      // Igual: sem subir nem cair.
      item({ chave: 'chamados', rotulo: 'Chamados no prazo', atual: '100,0%', anterior: '100,0%', variacao: 'Igual ao período anterior.', sentido: 'igual',
        serie: [{ rotulo: '04/10 a 10/10', valor: 100, texto: '100,0%' }] }),
      // Só um período tem número: não há variação nem seta.
      item({ chave: 'visitas', rotulo: 'Visitas conformes', atual: '80,0%', anterior: 'Sem dados', tem_anterior: false,
        variacao: 'Sem dados para comparar: o período anterior não tem número.', sentido: null,
        serie: [{ rotulo: '04/10 a 10/10', valor: 80, texto: '80,0%' }] }),
      // Nenhum dos dois tem número.
      item({ chave: 'ocorrencias', rotulo: 'Avisos pelo QR no prazo', atual: 'Sem dados', anterior: 'Sem dados', tem_atual: false, tem_anterior: false,
        variacao: 'Sem dados para comparar: os dois períodos não têm número.', sentido: null,
        serie: [{ rotulo: '04/10 a 10/10', valor: null, texto: 'Sem dados' }] })] } })} />, '/painel');
    expect(screen.getByRole('heading', { name: /Tendência/ })).toBeInTheDocument();
    expect(screen.getByText('A evolução por semana dentro do período e a comparação com o período anterior, do mesmo tamanho (04/09/2026 a 03/10/2026). Onde não há o que medir aparece "Sem dados" — não é zero.')).toBeInTheDocument();
    // Com dados: o valor, a seta e a variação, e o período anterior.
    const nota = screen.getByTestId('tendencia-nota');
    expect(screen.getByTestId('tendencia-nota-atual')).toHaveTextContent('85,3');
    expect(screen.getByTestId('tendencia-nota-variacao')).toHaveTextContent('▲ +2,5 pontos sobre o período anterior');
    expect(within(nota).getByLabelText('subiu')).toBeInTheDocument();
    expect(nota).toHaveTextContent('Período anterior (04/09/2026 a 03/10/2026): 82,8');
    // A série: uma barra por pedaço COM dado. O pedaço sem dado diz "Sem
    // dados" e não tem barra; o zero medido tem barra (é dado, não ausência).
    const baldes = within(nota).getAllByTestId('balde');
    expect(baldes.map((b) => b.textContent)).toEqual(['80,004/10 a 10/10', 'Sem dados11/10 a 17/10', '0,018/10 a 24/10', '100,025/10 a 31/10']);
    expect(baldes.map((b) => within(b).queryAllByTestId('barra').length)).toEqual([1, 0, 1, 1]);
    expect(within(baldes[1]).getByTestId('balde-sem-dados')).toHaveTextContent('Sem dados');
    const alturas = within(nota).getAllByTestId('barra').map((b) => (b as HTMLElement).style.height);
    expect(alturas).toEqual(['45px', '2px', '56px']);
    expect(within(nota).getByRole('list', { name: 'Evolução de Nota média' })).toBeInTheDocument();
    // Caiu e igual: cada um com a seta dele.
    expect(screen.getByTestId('tendencia-aderencia-variacao')).toHaveTextContent('▼ -25,0 pontos percentuais sobre o período anterior');
    expect(within(screen.getByTestId('tendencia-aderencia')).getByLabelText('caiu')).toBeInTheDocument();
    expect(within(screen.getByTestId('tendencia-chamados')).getByLabelText('igual')).toBeInTheDocument();
    // Só um período: a frase diz qual falta, e não há seta nem número de variação.
    const visitas = screen.getByTestId('tendencia-visitas-variacao');
    expect(visitas).toHaveTextContent(/^Sem dados para comparar: o período anterior não tem número\.$/);
    expect(visitas.querySelector('[aria-label]')).toBeNull();
    expect(screen.getByTestId('tendencia-visitas')).toHaveTextContent('Período anterior (04/09/2026 a 03/10/2026): Sem dados');
    // Sem dados nos dois: "Sem dados" no valor, sem barra e sem seta.
    const avisos = screen.getByTestId('tendencia-ocorrencias');
    expect(screen.getByTestId('tendencia-ocorrencias-atual')).toHaveTextContent('Sem dados');
    expect(avisos).toHaveTextContent('Sem dados para comparar: os dois períodos não têm número.');
    expect(within(avisos).queryByTestId('barra')).toBeNull();
    expect(avisos.querySelector('[aria-label="subiu"], [aria-label="caiu"], [aria-label="igual"]')).toBeNull();
  });

  it('operação de teste fica fora do painel, e a tela diz quantas', () => {
    const { unmount } = abrir(<Painel dados={painel({ de_teste_fora: 1 })} />);
    expect(screen.getByTestId('de-teste-fora')).toHaveTextContent('1 operação de teste ficou fora deste painel: teste e estresse não entram em nota, média nem tendência.');
    unmount();
    abrir(<Painel dados={painel({ de_teste_fora: 3, linhas: [],
      resumo: { media: 'Sem dados', faixas: [['Crítica', 0]], sem_dado: 0, em_andamento: 0, base_insuficiente: 0 } })} />);
    expect(screen.getByTestId('de-teste-fora')).toHaveTextContent('3 operações de teste ficaram fora deste painel');
    // Só há operação de teste: o vazio diz isso.
    expect(screen.getByTestId('painel-vazio')).toHaveTextContent('Nenhuma operação na sua carteira além das de teste.');
  });

  it('o atrasado diz quem resolve, a previsão e o próximo passo — ou "Não atribuído", com o motivo e o que fazer', () => {
    const previsao = { quando: null, texto: 'Sem previsão', tem: false, vencida: false,
      motivo: 'estes itens já passaram do prazo de cada um', acao: 'Abra a lista para ver o prazo e o responsável de cada item.' };
    const acao = 'Escale alguém na rota (Rotina das operações) ou ligue um encarregado à operação (Pessoas e acessos).';
    const atraso = { paradas: 0, demandas: 1, total: 1, texto: '1 chamado', url_paradas: null };
    abrir(<Painel dados={painel({ linhas: [
      linha({ atrasadas: 1, atraso: { ...atraso, url_demandas: '/novo/demandas/?local=3&situacao=atrasada', acompanhamento: {
        responsavel: { id: 6, nome: 'Eva Encarregada', papel: 'encarregado', regra: 'encarregado da operação',
          rotulo: 'Eva Encarregada (encarregado da operação)', atribuido: true, motivo: null, acao: null, acompanha: null },
        previsao, proximo_passo: 'Abrir os itens atrasados e cobrar o andamento de cada um.' } } }),
      linha({ local_id: 4, local: 'CD 2', atrasadas: 1, atraso: { ...atraso, url_demandas: '/novo/demandas/?local=4&situacao=atrasada', acompanhamento: {
        responsavel: { id: null, nome: null, papel: null, regra: null, rotulo: 'Não atribuído', atribuido: false,
          motivo: 'não há ninguém escalado na rota desta operação hoje nem encarregado ativo ligado a ela', acao, acompanha: null },
        previsao, proximo_passo: `Atribuir um responsável: ${acao}` } } })] })} />, '/painel');
    const com = screen.getByTestId('acompanhamento-3');
    expect(within(com).getByTestId('responsavel')).toHaveTextContent('Eva Encarregada (encarregado da operação)');
    expect(within(com).getByTestId('sem-previsao')).toHaveTextContent('Sem previsãoMotivo: estes itens já passaram do prazo de cada um. Abra a lista para ver o prazo e o responsável de cada item.');
    expect(com).toHaveTextContent('Próximo passo: Abrir os itens atrasados e cobrar o andamento de cada um.');
    const sem = screen.getByTestId('acompanhamento-4');
    expect(within(sem).getByTestId('responsavel-nao-atribuido')).toHaveTextContent(
      `Não atribuídoMotivo: não há ninguém escalado na rota desta operação hoje nem encarregado ativo ligado a ela. ${acao}`);
    expect(sem).toHaveTextContent(`Próximo passo: Atribuir um responsável: ${acao}`);
    // Nenhum dos três fica em branco.
    for (const bloco of [com, sem]) {
      expect(bloco).toHaveTextContent('Responsável:');
      expect(bloco).toHaveTextContent('Previsão:');
    }
  });

  it('carteira longa tem busca, pelo nome da operação ou do cliente', async () => {
    const linhas = Array.from({ length: 9 }, (_, i) => linha({ local_id: i + 1, local: i === 2 ? 'Armazém Sul' : `CD ${i + 1}`, atrasadas: 0 }));
    abrir(<Painel dados={painel({ linhas, grupos: [
      { cliente: 'Grupo GL', media: '85,3', linhas: linhas.filter((x) => x.local_id !== 3) },
      { cliente: 'Grupo Alfa', media: '85,3', linhas: [linhas[2]] }] })} />, '/painel');
    expect(screen.getByTestId('busca-painel-achados')).toHaveTextContent('9 operações');
    await userEvent.type(screen.getByLabelText('Buscar operação'), 'alfa');
    expect(screen.getByText('Armazém Sul')).toBeInTheDocument();
    expect(screen.queryByText('CD 1')).toBeNull();
    expect(screen.queryByRole('heading', { name: /Grupo GL/ })).toBeNull();
    await userEvent.clear(screen.getByLabelText('Buscar operação'));
    await userEvent.type(screen.getByLabelText('Buscar operação'), 'xpto');
    expect(screen.getByTestId('busca-sem-resultado')).toHaveTextContent('Nada encontrado com “xpto”.');
  });

  it('sem nota: separa o local em andamento do local sem movimento (teste de estresse)', () => {
    const detalhe = 'Há movimento no período: 3 tarefas da rota a vencer. A nota só conta o que já venceu ou foi encerrado.';
    abrir(<Painel dados={painel({
      resumo: { media: 'Sem dados', faixas: [['Crítica', 0], ['Atenção', 0], ['Boa', 0]], sem_dado: 2, em_andamento: 1, base_insuficiente: 0 },
      linhas: [
        linha({ local_id: 5, local: 'CD novo', nota: null, faixa: null, elogios: null, atrasadas: 0, indicadores: [null, null],
          sem_nota: { situacao: 'em_andamento', texto: 'sem nota ainda', detalhe } }),
        linha({ local_id: 6, local: 'CD parado', ...SEM_NADA })] })} />);
    // O porquê fica escrito na célula (no celular não há dica ao passar o dedo).
    const novo = screen.getByText('CD novo').closest('tr')!;
    expect(novo.querySelector('[data-rot="Nota"]')).toHaveTextContent(`em andamento${detalhe}`);
    expect(screen.getByText('CD parado').closest('tr')!.querySelector('[data-rot="Nota"]')).toHaveTextContent('Sem dadossem movimento no período');
    // Os cartões do resumo: um em andamento, um sem movimento — e não "2 sem dado".
    expect(screen.getByText('Em andamento, sem nota ainda').nextElementSibling).toHaveTextContent('1');
    expect(screen.getByText('Sem dados (sem movimento)').nextElementSibling).toHaveTextContent('1');
    expect(screen.getByTestId('nota-media')).toHaveTextContent('Sem dados');
    expect(screen.getByText(/só entra o que venceu ou foi encerrado/)).toBeInTheDocument();
  });

  it('base pequena: o local não ganha nota nem faixa, e o painel diz o porquê (teste de estresse 2)', () => {
    const detalhe = 'Só 1 item apurado no período (aderência à rota: 0 de 1). A nota aparece com pelo menos 5 itens apurados ou quando o período fechar: com tão pouco, um item só decidiria a nota.';
    abrir(<Painel dados={painel({
      base_minima: 5,
      resumo: { media: 'Sem dados', faixas: [['Crítica', 0], ['Atenção', 0], ['Boa', 0]], sem_dado: 1, em_andamento: 0, base_insuficiente: 1 },
      linhas: [linha({ local_id: 5, local: 'CD novo', nota: null, faixa: null, elogios: null, atrasadas: 1,
        indicadores: [{ pct: '0,0%', base: '0 de 1' }, null],
        sem_nota: { situacao: 'base_insuficiente', texto: 'sem nota ainda: base pequena', detalhe } })] })} />);
    const novo = screen.getByText('CD novo').closest('tr')!;
    // Nada de "0,0 · Crítica": o selo diz que a base é pequena, com a conta escrita embaixo.
    expect(novo).not.toHaveTextContent('Crítica');
    expect(within(novo).getByTestId('base-pequena')).toHaveTextContent(`sem nota ainda: base pequena${detalhe}`);
    // O indicador continua à mostra (0 de 1): o dado não some, só não vira nota.
    expect(novo.querySelector('[data-rot="Aderência à rota"]')).toHaveTextContent('0,0%0 de 1');
    expect(screen.getByTestId('cartao-base-pequena')).toHaveTextContent('Base pequena, sem nota ainda1');
    expect(screen.queryByText('Sem dados (sem movimento)')).toBeNull();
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
    expect(faixa).toHaveTextContent('PRÉVIA: como o cliente vê');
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
