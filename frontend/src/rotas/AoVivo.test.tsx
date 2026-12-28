// Rotas ao vivo (27/12/2026): o painel das rotas de hoje, por cliente, local
// e turno — o que a tela mostra, os filtros e a atualização sozinha.
import { QueryClient, QueryClientProvider } from '@tanstack/react-query';
import { act, render, screen, waitFor, within } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { MemoryRouter, Route, Routes, useLocation } from 'react-router';
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import { App } from '../App';
import { AoVivo, enderecoAoVivo, INTERVALO_AO_VIVO } from './AoVivo';
import type { DadosAoVivo, LocalAoVivo, RotaAoVivo, TurnoAoVivo } from './tipos';

let chamadas: string[] = [];
let respostas: Record<string, { status: number; corpo: unknown }> = {};
beforeEach(() => {
  chamadas = [];
  respostas = {};
  vi.spyOn(window, 'scrollTo').mockImplementation(() => {});
  vi.spyOn(globalThis, 'fetch').mockImplementation(async (url) => {
    chamadas.push(String(url));
    const r = respostas[String(url)] || { status: 404, corpo: { error: 'Não encontrado.' } };
    return new Response(JSON.stringify(r.corpo), { status: r.status });
  });
});
afterEach(() => { vi.restoreAllMocks(); vi.useRealTimers(); });

function Onde() {
  const l = useLocation();
  return <span data-testid="onde">{l.pathname + l.search}</span>;
}

function abrir(no: React.ReactNode, url = '/rotas/ao-vivo') {
  return render(
    <MemoryRouter initialEntries={[url]}>
      <Routes><Route path="*" element={<>{no}<Onde /></>} /></Routes>
    </MemoryRouter>);
}

const ZERO = { total: 0, feitas: 0, pendentes: 0, atrasadas: 0, nao_feitas: 0, desvios: 0, pct: null };

function rota(extra: Partial<RotaAoVivo> = {}): RotaAoVivo {
  return {
    ...ZERO, total: 4, feitas: 2, pendentes: 2, desvios: 1, pct: 50,
    id: 7, nome: 'Manhã', horario: 'das 06:00 às 14:00', auxiliar: 'Ana Auxiliar', tambem: [],
    estado: 'em_rota', estado_rotulo: 'Em rota',
    ultima: { onde: 'Banheiro · Porta', hora: '09:10' },
    proxima: { onde: 'Copa · Pia', hora: '11:00', atrasada: false },
    terminou: null, atrasadas_lista: [], atrasadas_mais: 0,
    desvios_lista: [{ tipo: 'nao_conforme', onde: 'Banheiro · Porta', hora: '09:10',
      texto: 'Item do checklist com problema: Limpo?',
      chamado: { numero: 'OS-00012', situacao: 'Aberto', url: '/novo/chamados/12' } }],
    ...extra,
  };
}

function turno(extra: Partial<TurnoAoVivo> = {}): TurnoAoVivo {
  return {
    ...ZERO, total: 4, feitas: 2, pendentes: 2, desvios: 1, pct: 50,
    nome: '1º Turno', horario: 'das 06:00 às 14:00', de_ontem: false,
    estado: 'em_andamento', estado_rotulo: 'Em andamento', tempo_pct: 50, em_rota: 1, rotas_concluidas: 0,
    rotas: [rota()],
    ...extra,
  };
}

function local(extra: Partial<LocalAoVivo> = {}): LocalAoVivo {
  return { ...ZERO, total: 4, feitas: 2, pendentes: 2, desvios: 1, pct: 50,
    id: 3, nome: 'GL Armazém 1', url_dia: '/novo/rotas/locais/3/dia', turnos: [turno()], ...extra };
}

function dados(extra: Partial<DadosAoVivo> = {}): DadosAoVivo {
  return {
    agora: '10:00', data_br: '27/12/2026', atualiza_a_cada_s: 60,
    clientes: [{ id: 1, nome: 'Grupo GL' }, { id: 2, nome: 'Frio Bom' }], cliente: null,
    locais: [{ id: 3, nome: 'GL Armazém 1' }, { id: 4, nome: 'GL Armazém 2' }, { id: 9, nome: 'Frio Loja 1' }], local: null,
    turnos: ['1º Turno', '2º Turno'], turno: '',
    resumo: { ...ZERO, total: 4, feitas: 2, pendentes: 2, desvios: 1, pct: 50, em_rota: 1, rotas: 1, rotas_concluidas: 0 },
    grupos: [{ cliente: { id: 1, nome: 'Grupo GL' }, locais: [local()], sem_rota: [] }],
    ...extra,
  };
}

describe('Rotas ao vivo: o que a tela responde', () => {
  it('quem está em rota, as paradas, o desvio e o percentual do turno', () => {
    abrir(<AoVivo dados={dados()} />);
    expect(screen.getByRole('heading', { level: 1, name: 'Rotas ao vivo' })).toBeInTheDocument();
    expect(screen.getByTestId('atualizado')).toHaveTextContent('Atualizado às 10:00 · atualiza sozinha a cada 1 min');
    // O resumo, cada número com o nome do que conta.
    expect(screen.getByTestId('n-em-rota')).toHaveTextContent('1 auxiliar em rota agora');
    expect(screen.getByTestId('n-feitas')).toHaveTextContent('2 de 4 paradas feitas (50%)');
    expect(screen.getByTestId('n-pendentes')).toHaveTextContent('2 pendentes, ainda no horário');
    expect(screen.getByTestId('n-atrasadas')).toHaveTextContent('0 atrasadas');
    expect(screen.getByTestId('n-atrasadas')).not.toHaveClass('alerta');
    expect(screen.getByTestId('n-desvios')).toHaveTextContent('1 desvio em aberto');
    expect(screen.getByTestId('n-desvios')).toHaveClass('alerta');
    expect(screen.getByTestId('n-terminadas')).toHaveTextContent('0 de 1 rotas terminadas');
    // Cliente › local › turno › rota.
    const cliente = screen.getByTestId('cliente-1');
    expect(within(cliente).getByRole('heading', { level: 2 })).toHaveTextContent('Cliente Grupo GL');
    const loc = within(cliente).getByTestId('local-3');
    expect(within(loc).getByRole('heading', { level: 3, name: 'GL Armazém 1' })).toBeInTheDocument();
    expect(within(loc).getByRole('link', { name: /Ver o dia desta operação, parada por parada/ })).toHaveAttribute('href', '/rotas/locais/3/dia');
    const t = within(loc).getByTestId('turno-3-1º Turno');
    expect(within(t).getByRole('heading', { level: 4 })).toHaveTextContent('1º Turno das 06:00 às 14:00 Em andamento');
    expect(screen.getByTestId('pct-3-1º Turno')).toHaveTextContent(
      '50% das paradas do turno feitas (2 de 4) · 50% do horário do turno já passou · 0 de 1 rota terminada');
    expect(within(t).getByRole('img', { name: '50% das paradas do turno feitas' })).toBeInTheDocument();
    // A rota: o auxiliar, o estado, a conta e onde ele está.
    const r = within(t).getByTestId('rota-7');
    expect(r).toHaveTextContent('Ana Auxiliar');
    expect(screen.getByTestId('estado-rota-7')).toHaveTextContent('Em rota');
    expect(screen.getByTestId('estado-rota-7')).toHaveClass('text-bg-info');
    expect(r).toHaveTextContent('Rota Manhã · das 06:00 às 14:00');
    expect(screen.getByTestId('conta-rota-7')).toHaveTextContent('2 de 4 feitas; 2 pendentes; 0 atrasadas; 0 não feitas; 1 desvio em aberto');
    expect(screen.getByTestId('onde-rota-7')).toHaveTextContent(
      'Última parada feita: Banheiro · Porta, às 09:10. Próxima parada: Copa · Pia, às 11:00.');
    // O desvio em aberto, com o chamado dele.
    const desvios = screen.getByTestId('desvios-rota-7');
    expect(desvios).toHaveTextContent('Banheiro · Porta, às 09:10: Item do checklist com problema: Limpo? — chamado OS-00012 (aberto).');
    expect(within(desvios).getByRole('link', { name: 'OS-00012' })).toHaveAttribute('href', '/chamados/12');
    // Um turno só no local: a conta do local não se repete.
    expect(screen.queryByTestId('conta-local-3')).toBeNull();
    expect(screen.queryByTestId('sem-rota-hoje')).toBeNull();
  });

  it('a rota atrasada sem ninguém, a parada não realizada e o que já terminou', () => {
    const atrasada = rota({ id: 8, nome: 'Ronda', auxiliar: null, estado: 'nao_comecou', estado_rotulo: 'Não começou',
      total: 2, feitas: 0, pendentes: 1, atrasadas: 1, desvios: 0, pct: 0, ultima: null,
      proxima: { onde: 'Hall · Porta', hora: '08:00', atrasada: true },
      atrasadas_lista: [{ onde: 'Hall · Porta', hora: '08:00' }], atrasadas_mais: 2, desvios_lista: [] });
    const terminada = rota({ id: 9, nome: 'Recepção', auxiliar: null, tambem: ['Bia Auxiliar'], estado: 'concluida', estado_rotulo: 'Terminou',
      total: 2, feitas: 2, pendentes: 0, desvios: 0, pct: 100, proxima: null, terminou: '10:05', desvios_lista: [] });
    const encerrada = rota({ id: 10, nome: 'Madrugada', estado: 'encerrada', estado_rotulo: 'Encerrada com parada não feita',
      total: 4, feitas: 1, pendentes: 0, nao_feitas: 3, desvios: 1, pct: 25, proxima: null, terminou: '06:00',
      desvios_lista: [{ tipo: 'nao_realizada', onde: 'Doca · Portão', hora: '03:10', texto: 'Parada não realizada: Falta de material', chamado: null }] });
    const naLoja = rota({ id: 11, nome: 'Comercial', auxiliar: 'Bruno Auxiliar', ultima: null, desvios: 0, desvios_lista: [],
      proxima: { onde: 'Loja · Caixa', hora: '12:00', atrasada: false } });
    // A hora da parada chegou (ainda na tolerância) e ninguém passou: aviso, não alarme.
    const naHora = rota({ id: 12, nome: 'Rota do administrativo', estado: 'nao_comecou', estado_rotulo: 'Não começou',
      total: 1, feitas: 0, pendentes: 1, desvios: 0, pct: 0, ultima: null, desvios_lista: [],
      proxima: { onde: 'Sala · Mesa', hora: '10:00', atrasada: false } });
    abrir(<AoVivo dados={dados({
      resumo: { ...ZERO, total: 12, feitas: 5, pendentes: 3, atrasadas: 1, nao_feitas: 3, desvios: 1, pct: 42, em_rota: 1, rotas: 4, rotas_concluidas: 2 },
      grupos: [{ cliente: { id: 1, nome: 'Grupo GL' }, sem_rota: [{ id: 5, nome: 'GL Escritório' }, { id: 6, nome: 'GL Pátio' }], locais: [local({
        total: 12, feitas: 5, pendentes: 3, atrasadas: 1, nao_feitas: 3, pct: 42,
        turnos: [
          turno({ rotas: [atrasada, terminada, naLoja, naHora], rotas_concluidas: 1, total: 8, feitas: 4, pendentes: 3, atrasadas: 1, desvios: 0 }),
          turno({ nome: 'Noturno', horario: 'das 22:00 às 06:00', de_ontem: true, estado: 'encerrado', estado_rotulo: 'Encerrado',
            tempo_pct: 100, total: 4, feitas: 1, pendentes: 0, nao_feitas: 3, pct: 25, em_rota: 0, rotas_concluidas: 1, rotas: [encerrada] })] })] }] })} />);
    expect(screen.getByTestId('n-atrasadas')).toHaveClass('alerta');
    expect(screen.getByTestId('n-atrasadas')).toHaveTextContent('1 atrasada');
    expect(screen.getByTestId('n-terminadas')).toHaveTextContent('2 de 4 rotas terminadas');
    // Sem ninguém escalado e devendo parada.
    expect(screen.getByTestId('rota-8')).toHaveTextContent('Ninguém escalado');
    // Vermelho só com parada atrasada; devendo só a que acabou de dar a hora, amarelo.
    expect(screen.getByTestId('estado-rota-8')).toHaveClass('text-bg-danger');
    expect(screen.getByTestId('onde-rota-8')).toHaveTextContent('Nenhuma parada feita até agora. Está devendo: Hall · Porta, que era às 08:00.');
    expect(screen.getByTestId('atrasadas-rota-8')).toHaveTextContent('Atrasadas: Hall · Porta (08:00) e mais 2.');
    expect(screen.queryByTestId('desvios-rota-8')).toBeNull();
    expect(screen.getByTestId('estado-rota-12')).toHaveClass('text-bg-warning');
    expect(screen.getByTestId('onde-rota-12')).toHaveTextContent('Nenhuma parada feita até agora. Próxima parada: Sala · Mesa, às 10:00.');
    // "Rota Ronda"; a que já se chama "Rota do administrativo" não vira "Rota Rota…".
    expect(screen.getByTestId('rota-8')).toHaveTextContent('Rota Ronda · das 06:00 às 14:00');
    expect(screen.getByTestId('rota-12')).toHaveTextContent('Rota do administrativo · das 06:00 às 14:00');
    expect(screen.getByTestId('rota-12')).not.toHaveTextContent('Rota Rota');
    // Terminou: tudo feito, por quem não era o escalado.
    expect(screen.getByTestId('rota-9')).toHaveTextContent('(também fez parada: Bia Auxiliar)');
    expect(screen.getByTestId('estado-rota-9')).toHaveClass('text-bg-success');
    expect(screen.getByTestId('onde-rota-9')).toHaveTextContent('Terminou às 10:05: as 2 paradas foram feitas.');
    // Passou no ponto e ainda não fez parada.
    expect(screen.getByTestId('onde-rota-11')).toHaveTextContent('Passou no ponto, mas ainda não fez nenhuma parada. Próxima parada: Loja · Caixa, às 12:00.');
    // O turno que começou ontem e já encerrou: sem "horário que passou", com o que ficou.
    const noturno = screen.getByTestId('turno-3-Noturno');
    expect(within(noturno).getByRole('heading', { level: 4 })).toHaveTextContent('Noturno das 22:00 às 06:00 (começou ontem) Encerrado');
    expect(screen.getByTestId('pct-3-Noturno')).toHaveTextContent('25% das paradas do turno feitas (1 de 4) · 1 de 1 rota terminada');
    expect(screen.getByTestId('pct-3-Noturno')).not.toHaveTextContent('do horário');
    expect(screen.getByTestId('onde-rota-10')).toHaveTextContent('Encerrada às 06:00: 1 de 4 paradas feita, 3 não feitas.');
    expect(screen.getByTestId('desvios-rota-10')).toHaveTextContent('Doca · Portão, às 03:10: Parada não realizada: Falta de material — sem chamado aberto.');
    // Dois turnos no local: a conta do local aparece; e os locais sem rota ficam citados.
    expect(screen.getByTestId('conta-local-3')).toHaveTextContent('5 de 12 feitas; 3 pendentes; 1 atrasada; 3 não feitas; 1 desvio em aberto');
    expect(screen.getByTestId('sem-rota-1')).toHaveTextContent('Sem rota hoje: GL Escritório, GL Pátio.');
  });

  it('teste de estresse 4: a parada da madrugada e o turno que vira a noite saem com a data completa', () => {
    // 02:47 de 28/12: o turno das 22:00 de ontem ainda corre. Cada hora dele
    // vem com o dia — a de antes e a de depois da meia-noite.
    const noturna = rota({ id: 21, nome: 'Vigília', horario: 'das 22:00 às 06:00',
      periodo: 'das 22:00 de 27/12/2026 às 06:00 de 28/12/2026',
      total: 6, feitas: 2, pendentes: 1, atrasadas: 3, desvios: 1, pct: 33,
      ultima: { onde: 'Doca 3 · Porta lateral', hora: '23:40', data: '27/12/2026' },
      proxima: { onde: 'Banheiro · Porta', hora: '00:30', data: '28/12/2026', atrasada: true },
      atrasadas_lista: [{ onde: 'Banheiro · Porta', hora: '00:30', data: '28/12/2026' },
        { onde: 'Copa · Pia', hora: '02:15', data: '28/12/2026' }], atrasadas_mais: 1,
      desvios_lista: [{ tipo: 'nao_realizada', onde: 'Vestiário · Entrada', hora: '23:10', data: '27/12/2026',
        texto: 'Parada não realizada: Falta de material', chamado: null }] });
    const terminada = rota({ id: 22, nome: 'Ronda', estado: 'concluida', estado_rotulo: 'Terminou', proxima: null,
      total: 2, feitas: 2, pendentes: 0, desvios: 0, pct: 100, terminou: '03:10', terminou_data: '28/12/2026', desvios_lista: [] });
    // A rota do dia, na mesma tela: só a hora (nada de data).
    const doDia = rota({ id: 23, nome: 'Manhã' });
    abrir(<AoVivo dados={dados({ agora: '02:47', data_br: '28/12/2026',
      grupos: [{ cliente: { id: 1, nome: 'Grupo GL' }, sem_rota: [], locais: [local({ turnos: [
        turno({ nome: 'Noturno', horario: 'das 22:00 às 06:00', periodo: 'das 22:00 de 27/12/2026 às 06:00 de 28/12/2026',
          de_ontem: true, rotas: [noturna, terminada] }),
        turno({ rotas: [doDia] })] })] }] })} />);
    const noturno = screen.getByTestId('turno-3-Noturno');
    expect(within(noturno).getByRole('heading', { level: 4 })).toHaveTextContent(
      'Noturno das 22:00 de 27/12/2026 às 06:00 de 28/12/2026 (começou ontem) Em andamento');
    expect(screen.getByTestId('rota-21')).toHaveTextContent('Rota Vigília · das 22:00 de 27/12/2026 às 06:00 de 28/12/2026');
    expect(screen.getByTestId('onde-rota-21')).toHaveTextContent(
      'Última parada feita: Doca 3 · Porta lateral, em 27/12/2026 às 23:40. Está devendo: Banheiro · Porta, que era em 28/12/2026 às 00:30.');
    expect(screen.getByTestId('atrasadas-rota-21')).toHaveTextContent(
      'Atrasadas: Banheiro · Porta (28/12/2026 00:30); Copa · Pia (28/12/2026 02:15) e mais 1.');
    expect(screen.getByTestId('desvios-rota-21')).toHaveTextContent(
      'Vestiário · Entrada, em 27/12/2026 às 23:10: Parada não realizada: Falta de material — sem chamado aberto.');
    expect(screen.getByTestId('onde-rota-22')).toHaveTextContent('Terminou em 28/12/2026 às 03:10: as 2 paradas foram feitas.');
    // De dia, como sempre: a hora sozinha.
    expect(screen.getByTestId('onde-rota-23')).toHaveTextContent(
      'Última parada feita: Banheiro · Porta, às 09:10. Próxima parada: Copa · Pia, às 11:00.');
    expect(screen.getByTestId('onde-rota-23')).not.toHaveTextContent('/2026');
    expect(screen.getByText(/aparecem com a data completa \(dia\/mês\/ano\) junto da hora/)).toBeInTheDocument();
  });

  it('teste de estresse 4: o texto da tela não sai colado (número e rótulo, uma conta e a outra, um fato e o outro)', () => {
    abrir(<AoVivo dados={dados()} />);
    // Os sete números do alto: "2 de 4 paradas feitas", não "2 de 4paradas feitas".
    expect(screen.getByTestId('resumo').textContent).toBe(
      '1 auxiliar em rota agora2 de 4 paradas feitas (50%)2 pendentes, ainda no horário0 atrasadas0 não feitas1 desvio em aberto0 de 1 rotas terminadas');
    for (const caixa of screen.getByTestId('resumo').children) expect(caixa.textContent).toMatch(/^\d+( de \d+)? \D/);
    // A conta da rota: um separador entre um número e o seguinte.
    expect(screen.getByTestId('conta-rota-7').textContent).toBe('2 de 4 feitas; 2 pendentes; 0 atrasadas; 0 não feitas; 1 desvio em aberto');
    // Cada fato da rota no seu parágrafo (a última parada e a próxima não dividem a linha).
    const fatos = screen.getByTestId('onde-rota-7').querySelectorAll('p');
    expect([...fatos].map((x) => x.textContent?.trim())).toEqual([
      'Última parada feita: Banheiro · Porta, às 09:10.', 'Próxima parada: Copa · Pia, às 11:00.']);
    // O estado e o percentual da rota não grudam no nome de quem faz.
    expect(screen.getByTestId('rota-7').textContent).toContain('Ana Auxiliar Em rota 50% das paradas');
  });

  it('sem rota hoje, a tela diz — com e sem turno escolhido', () => {
    const vazio = { resumo: { ...ZERO, em_rota: 0, rotas: 0, rotas_concluidas: 0 },
      grupos: [{ cliente: { id: 1, nome: 'Grupo GL' }, locais: [], sem_rota: [{ id: 3, nome: 'GL Armazém 1' }] }] };
    const { unmount } = abrir(<AoVivo dados={dados(vazio)} />);
    expect(screen.getByTestId('sem-rota-hoje')).toHaveTextContent('Nenhuma rota com parada hoje nestas operações.');
    expect(screen.getByTestId('n-feitas')).toHaveTextContent('0 de 0 paradas feitas (—)');
    expect(screen.getByTestId('sem-rota-1')).toHaveTextContent('Sem rota hoje: GL Armazém 1.');
    unmount();
    abrir(<AoVivo dados={dados({ ...vazio, turno: '2º Turno' })} />);
    expect(screen.getByTestId('sem-rota-hoje')).toHaveTextContent('Nenhuma rota do turno "2º Turno" hoje nestas operações.');
    expect(screen.getByTestId('sem-rota-1')).toHaveTextContent('Sem rota do turno "2º Turno" hoje: GL Armazém 1.');
  });

  it('atrasado agora: a conta única em cada local — com rota e sem rota hoje (teste de estresse 3)', () => {
    abrir(<AoVivo dados={dados({ grupos: [{ cliente: { id: 1, nome: 'Grupo GL' },
      locais: [local({ atraso: { paradas: 1, demandas: 2, total: 3, texto: '1 parada da rota e 2 chamados',
        url_demandas: '/novo/demandas/?local=3&situacao=atrasada' } })],
      sem_rota: [{ id: 4, nome: 'GL Armazém 2', atraso: { paradas: 0, demandas: 1, total: 1, texto: '1 cobrança do cliente',
        url_demandas: '/novo/demandas/?local=4&situacao=atrasada' } },
      { id: 5, nome: 'GL Armazém 3', atraso: null }] }] })} />);
    const com = screen.getByTestId('atrasado-agora-local-3');
    expect(com).toHaveTextContent('Atrasado agora 1 parada da rota e 2 chamados');
    expect(within(com).getByRole('link', { name: 'ver as demandas atrasadas' })).toHaveAttribute('href', '/demandas/?local=3&situacao=atrasada');
    // O local sem rota hoje também diz o que está atrasado nele, com o nome.
    expect(screen.getByTestId('atrasado-agora-local-4')).toHaveTextContent('Atrasado agora GL Armazém 2: 1 cobrança do cliente');
    expect(screen.queryByTestId('atrasado-agora-local-5')).toBeNull();
    expect(screen.getByText(/O turno que começou ontem e virou a noite fica aqui até o fim do dia/)).toBeInTheDocument();
  });

  it('dois clientes: cada um no seu bloco, com os locais dele', () => {
    abrir(<AoVivo dados={dados({ grupos: [
      { cliente: { id: 1, nome: 'Grupo GL' }, locais: [local()], sem_rota: [] },
      { cliente: { id: 2, nome: 'Frio Bom' }, sem_rota: [],
        locais: [local({ id: 9, nome: 'Frio Loja 1', url_dia: '/novo/rotas/locais/9/dia', turnos: [turno({ rotas: [rota({ id: 30, auxiliar: 'Bruno Auxiliar' })] })] })] }] })} />);
    const gl = screen.getByTestId('cliente-1');
    const frio = screen.getByTestId('cliente-2');
    expect(within(gl).getByTestId('local-3')).toBeInTheDocument();
    expect(within(gl).queryByTestId('local-9')).toBeNull();
    expect(within(frio).getByTestId('local-9')).toHaveTextContent('Bruno Auxiliar');
    expect(within(frio).queryByTestId('local-3')).toBeNull();
    expect(within(frio).queryByText('Ana Auxiliar')).toBeNull();
  });
});

describe('Rotas ao vivo: os filtros', () => {
  it('o endereço leva o cliente, o local e o turno — só o que foi escolhido', () => {
    expect(enderecoAoVivo({})).toBe('/rotas/ao-vivo');
    expect(enderecoAoVivo({ cliente: null, local: null, turno: '' })).toBe('/rotas/ao-vivo');
    expect(enderecoAoVivo({ cliente: 0 })).toBe('/rotas/ao-vivo?cliente=0');       // "sem cliente ligado"
    expect(enderecoAoVivo({ cliente: 1, local: 3, turno: '1º Turno' })).toBe('/rotas/ao-vivo?cliente=1&local=3&turno=1%C2%BA+Turno');
  });

  it('escolher o local e o turno mantém o resto; trocar o cliente tira o local', async () => {
    abrir(<AoVivo dados={dados({ cliente: 1, local: 3, turno: '1º Turno' })} />, '/rotas/ao-vivo?cliente=1&local=3');
    expect(screen.getByLabelText('Cliente')).toHaveValue('1');
    expect(screen.getByLabelText('Operação')).toHaveValue('3');
    expect(screen.getByLabelText('Turno')).toHaveValue('1º Turno');
    expect(within(screen.getByLabelText('Operação')).getByRole('option', { name: 'Todas as operações deste cliente' })).toBeInTheDocument();
    await userEvent.selectOptions(screen.getByLabelText('Turno'), '2º Turno');
    expect(screen.getByTestId('onde')).toHaveTextContent('/rotas/ao-vivo?cliente=1&local=3&turno=2%C2%BA+Turno');
    await userEvent.selectOptions(screen.getByLabelText('Operação'), '4');
    expect(screen.getByTestId('onde')).toHaveTextContent('/rotas/ao-vivo?cliente=1&local=4&turno=1%C2%BA+Turno');
    await userEvent.selectOptions(screen.getByLabelText('Operação'), '');
    expect(screen.getByTestId('onde')).toHaveTextContent('/rotas/ao-vivo?cliente=1&turno=1%C2%BA+Turno');
    // O local é de um cliente só: trocar o cliente não leva o local do outro.
    await userEvent.selectOptions(screen.getByLabelText('Cliente'), '2');
    expect(screen.getByTestId('onde')).toHaveTextContent('/rotas/ao-vivo?cliente=2&turno=1%C2%BA+Turno');
    await userEvent.selectOptions(screen.getByLabelText('Cliente'), '');
    expect(screen.getByTestId('onde')).toHaveTextContent('/rotas/ao-vivo?turno=1%C2%BA+Turno');
  });

  it('sem cliente escolhido, o filtro diz "Todas as operações"', () => {
    abrir(<AoVivo dados={dados()} />);
    expect(screen.getByLabelText('Cliente')).toHaveValue('');
    expect(within(screen.getByLabelText('Operação')).getByRole('option', { name: 'Todas as operações' })).toBeInTheDocument();
    expect(within(screen.getByLabelText('Turno')).getByRole('option', { name: 'Todos os turnos de hoje' })).toBeInTheDocument();
  });
});

describe('Rotas ao vivo: a tela se atualiza sozinha', () => {
  const EU = { status: 200, corpo: {
    id: 1, nome: 'Gustavo Gerente', primeiro_nome: 'Gustavo', perfil: 'Gerente', papel: 'gerente', cliente: false,
    avisos_nao_lidos: 0, menu: [], csrf: 'x', versao: '1',
    links: { inicio: '/', avisos: '/avisos', trocar_senha: '/t', seguranca: '/s', sair: '/sair' } } };
  const API = '/api/v1/rotas/ao-vivo?cliente=1';

  function naCasca(url: string) {
    return render(
      <QueryClientProvider client={new QueryClient()}>
        <MemoryRouter initialEntries={[url]}><App /></MemoryRouter>
      </QueryClientProvider>);
  }

  it('abre pelo pedaço das rotas, busca de novo a cada minuto (só lendo) e no "Atualizar agora"', async () => {
    vi.useFakeTimers({ shouldAdvanceTime: true });
    respostas['/api/v1/eu'] = EU;
    respostas[API] = { status: 200, corpo: dados({ cliente: 1 }) };
    respostas[`${API}&atualizando=1`] = { status: 200, corpo: dados({ cliente: 1, agora: '10:01',
      resumo: { ...ZERO, total: 4, feitas: 3, pendentes: 1, desvios: 1, pct: 75, em_rota: 1, rotas: 1, rotas_concluidas: 0 } }) };
    naCasca('/rotas/ao-vivo?cliente=1');
    expect(await screen.findByRole('heading', { level: 1, name: 'Rotas ao vivo' })).toBeInTheDocument();
    expect(screen.getByTestId('atualizado')).toHaveTextContent('Atualizado às 10:00');
    expect(chamadas.filter((u) => u.startsWith('/api/v1/rotas/ao-vivo'))).toEqual([API]);
    // Um minuto depois: a segunda busca só lê, e a tela mostra o número novo.
    await act(async () => { await vi.advanceTimersByTimeAsync(INTERVALO_AO_VIVO + 50); });
    await waitFor(() => expect(screen.getByTestId('atualizado')).toHaveTextContent('Atualizado às 10:01'));
    expect(screen.getByTestId('n-feitas')).toHaveTextContent('3 de 4 paradas feitas (75%)');
    expect(chamadas.filter((u) => u.startsWith('/api/v1/rotas/ao-vivo'))).toEqual([API, `${API}&atualizando=1`]);
    // O botão busca na hora, sem esperar o minuto.
    await userEvent.setup({ advanceTimers: vi.advanceTimersByTime }).click(screen.getByRole('button', { name: /Atualizar agora/ }));
    await waitFor(() => expect(chamadas.filter((u) => u === `${API}&atualizando=1`)).toHaveLength(2));
  });

  it('se a atualização falha, a tela fica com o que tinha e avisa', async () => {
    vi.useFakeTimers({ shouldAdvanceTime: true });
    respostas['/api/v1/eu'] = EU;
    respostas[API] = { status: 200, corpo: dados({ cliente: 1 }) };
    respostas[`${API}&atualizando=1`] = { status: 500, corpo: { error: 'Falhou.' } };
    naCasca('/rotas/ao-vivo?cliente=1');
    expect(await screen.findByRole('heading', { level: 1, name: 'Rotas ao vivo' })).toBeInTheDocument();
    await act(async () => { await vi.advanceTimersByTimeAsync(INTERVALO_AO_VIVO + 50); });
    expect(await screen.findByText(/Não deu para atualizar agora/)).toBeInTheDocument();
    // Os números de antes continuam na tela.
    expect(screen.getByTestId('n-feitas')).toHaveTextContent('2 de 4 paradas feitas (50%)');
    expect(screen.getByTestId('rota-7')).toHaveTextContent('Ana Auxiliar');
  });

  it('sem acesso, mostra a recusa do servidor com "Tentar de novo"', async () => {
    respostas['/api/v1/eu'] = EU;
    respostas['/api/v1/rotas/ao-vivo'] = { status: 403, corpo: { error: 'As rotas são acompanhadas pela gestão.' } };
    naCasca('/rotas/ao-vivo');
    expect(await screen.findByText('As rotas são acompanhadas pela gestão.')).toBeInTheDocument();
    expect(screen.getByRole('button', { name: 'Tentar de novo' })).toBeInTheDocument();
    expect(screen.queryByRole('heading', { name: 'Rotas ao vivo' })).toBeNull();
  });
});
