import { QueryClient, QueryClientProvider } from '@tanstack/react-query';
import { fireEvent, render, screen, waitFor, within } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { MemoryRouter, Route, Routes, useLocation } from 'react-router';
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import { App } from '../App';
import { Dia } from './Acompanhamento';
import { Inicio, Local } from './Inicio';
import { nomesDosDias } from './comum';
import { Modelo } from './Modelo';
import { ImportarPlano } from './Plano';
import { Aplicar, RotaPronta } from './Prontas';
import { Rota } from './Rota';
import type { DadosDaRota, DadosDoDia, DadosDoLocal, DadosDoModelo } from './tipos';

const DIAS: [string, string][] = [['1', 'seg'], ['2', 'ter'], ['3', 'qua'], ['4', 'qui'], ['5', 'sex'], ['6', 'sáb'], ['7', 'dom']];

let chamadas: { url: string; init?: RequestInit }[] = [];
let respostas: Record<string, { status: number; corpo: unknown }> = {};
const PADRAO = { status: 200, corpo: { recados: [{ tipo: 'success', texto: 'Feito.' }], destino: '/novo/rotas/7' } };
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

function rota(extra: Partial<DadosDaRota> = {}): DadosDaRota {
  return {
    rota: { id: 7, nome: 'Limpeza T1', turno: '1º Turno', inicio: '06:00', fim: '14:00', intervalo_inicio: '10:00',
      intervalo_fim: '10:30', tolerancia_min: 15, dias_semana: '135', ativa: true, observacoes: '',
      presencas_por_turno: 0, presenca_prazo_min: 10, funciona_em_feriado: true, local: { id: 3, nome: 'CD 1' } },
    itens: [{ id: 9, ativo: true, ponto_id: 4, ponto: 'Copa · Pia', modelo_id: 5, modelo: 'Copa', ordem: 0,
      horarios: '07:00, 09:00', frequencia_min: null, tempo_previsto_min: 20, dias_semana: '1',
      horarios_por_dia: [['sex', '08:00']], hoje: ['07:00', '09:00'] }],
    pontos: [{ id: 4, setor: 'Geral', ambiente: 'Copa', nome: 'Pia' }, { id: 6, setor: 'Geral', ambiente: 'Hall', nome: 'Porta' }],
    modelos: [{ id: 5, nome: 'Copa' }],
    pessoas: [{ id: 11, nome: 'Ana', perfil: 'Encarregado' }],
    escalas: [{ id: 12, nome: 'Ana', dias_semana: '13', desde: '01/11/2026', ate: null }],
    pode_montar: true, dias: DIAS, hoje: '2026-11-01', links: { estrutura: '/novo/cadastros/locais/3' },
    ...extra,
  };
}

describe('a rota', () => {
  it('mostra o turno e as atividades como a tela antiga escreve', () => {
    abrir(<Rota dados={rota()} />);
    expect(screen.getByText(/1º Turno · 06:00 às 14:00 · intervalo 10:00 às 10:30 · tolerância de 15 min · seg, qua, sex/)).toBeInTheDocument();
    expect(screen.getByText('Horários: 07:00, 09:00 · 20 min previstos · só seg · sex: 08:00 · hoje: 07:00, 09:00')).toBeInTheDocument();
    expect(screen.getByText('seg, qua · desde 01/11/2026')).toBeInTheDocument();
  });

  it('diz as tarefas de hoje ou, sem nenhuma, por quê e quando é a primeira (teste 360-3)', () => {
    const { unmount } = abrir(<Rota dados={rota({ agenda: { texto: 'Hoje: 1 tarefa na agenda para Ana — 07:00.', tem_hoje: true } })} />);
    expect(screen.getByText(/Hoje: 1 tarefa na agenda para Ana — 07:00\./)).toHaveClass('alert-info');
    unmount();
    abrir(<Rota dados={rota({ agenda: { texto: 'Hoje não há tarefa desta rota: o turno de hoje (06:00 às 14:00) já terminou. A primeira é amanhã, 02/11, às 07:00.', tem_hoje: false } })} />);
    expect(screen.getByText(/o turno de hoje \(06:00 às 14:00\) já terminou\. A primeira é amanhã, 02\/11, às 07:00\./)).toHaveClass('alert-warning');
  });

  it('a linha só diz "hoje" quando a agenda gera tarefa hoje; fora disso, por que não roda e a próxima', () => {
    const base = rota().itens[0];
    abrir(<Rota dados={rota({ itens: [
      { ...base, roda_hoje: true, hoje_texto: 'hoje: 07:00, 09:00', area_ativa: true },
      { ...base, id: 10, hoje: [], roda_hoje: false, area_ativa: true,
        hoje_texto: 'não roda hoje (domingo não é dia desta rota) · próxima: amanhã (02/11) às 07:00' },
      { ...base, id: 11, hoje: [], roda_hoje: false, area_ativa: false, hoje_texto: 'não roda hoje (a área foi desativada)' },
      // Resposta antiga, sem a frase: sem hora hoje, nunca "hoje: nenhum".
      { ...base, id: 12, hoje: [] }] })} />);
    const linha = (id: number) => document.querySelector(`[data-atividade="${id}"]`) as HTMLElement;
    expect(linha(9)).toHaveTextContent('sex: 08:00 · hoje: 07:00, 09:00');
    expect(linha(10)).toHaveTextContent('sex: 08:00 · não roda hoje (domingo não é dia desta rota) · próxima: amanhã (02/11) às 07:00');
    expect(linha(10)).not.toHaveTextContent('hoje: 07:00');
    expect(linha(11)).toHaveTextContent('não roda hoje (a área foi desativada)');
    expect(screen.getByTestId('area-excluida-11')).toHaveTextContent('área excluída: não gera tarefa');
    expect(screen.queryByTestId('area-excluida-9')).toBeNull();
    expect(linha(12)).toHaveTextContent('sex: 08:00 · não roda hoje');
    expect(document.body).not.toHaveTextContent('hoje: nenhum');
  });

  it('sem ninguém para escalar, diz por quê e o que fazer no lugar do seletor vazio', () => {
    const frase = 'Não há ninguém disponível para escalar nesta operação: nenhum encarregado, ASG, técnico ou supervisor ativo está ligado a ela. Ligue a pessoa à operação em Pessoas e acessos e volte para escalar.';
    const { unmount } = abrir(<Rota dados={rota({ pessoas: [], escalas: [], sem_quem_escalar: frase })} />);
    expect(screen.getByTestId('sem-quem-escalar')).toHaveTextContent(frase);
    expect(screen.queryByText('+ Escalar pessoa')).toBeNull();
    expect(screen.getByText('Ninguém escalado: as tarefas aparecem para todo o pessoal da operação.')).toBeInTheDocument();
    unmount();
    // Com gente para escalar, o formulário de sempre.
    abrir(<Rota dados={rota({ sem_quem_escalar: null })} />);
    expect(screen.getByText('+ Escalar pessoa')).toBeInTheDocument();
    expect(screen.queryByTestId('sem-quem-escalar')).toBeNull();
  });

  it('inclui vários pontos com o mesmo formulário da tela antiga', async () => {
    abrir(<Rota dados={rota()} />, '/rotas/7');
    await userEvent.click(screen.getByText('+ Incluir pontos na rota'));
    await userEvent.click(screen.getByRole('checkbox', { name: /Copa · Pia/ }));
    await userEvent.click(screen.getByRole('checkbox', { name: /Hall · Porta/ }));
    await userEvent.click(screen.getByRole('button', { name: 'Incluir' }));
    await waitFor(() => expect(chamadas).toHaveLength(1));
    expect(chamadas[0].url).toBe('/api/v1/rotas/7/itens');
    const corpo = chamadas[0].init!.body as FormData;
    expect(corpo.getAll('ponto_id')).toEqual(['4', '6']);
    // O padrão é o checklist de cada ponto (teste de estresse 3).
    expect(corpo.get('modelo_id')).toBe('auto');
    expect(screen.getByTestId('onde')).toHaveTextContent('/rotas/7');
  });

  it('cada ponto marcado mostra o checklist que vai receber; o escolhido à mão que não combina alerta (teste de estresse 3)', async () => {
    abrir(<Rota dados={rota({
      checklist_automatico: 'auto',
      pontos: [
        { id: 4, setor: 'Geral', ambiente: 'Banheiro', nome: 'Porta', checklist: null, pede: 'Limpeza de banheiro', pede_origem: 'pelo ambiente' },
        { id: 6, setor: 'Geral', ambiente: 'Doca 3', nome: 'Portão', checklist: { id: 8, nome: 'Docas — padrão Trino' }, pede: 'Piso operacional, docas e armazém', pede_origem: 'pelo ambiente' }],
      modelos: [{ id: 5, nome: 'Banheiro — padrão Trino', origem: 'Limpeza de banheiro' }, { id: 8, nome: 'Docas — padrão Trino', origem: 'Piso operacional, docas e armazém' }],
    })} />, '/rotas/7');
    await userEvent.click(screen.getByText('+ Incluir pontos na rota'));
    const checklist = screen.getByLabelText('Checklist', { selector: '#imnovo' });
    expect(checklist).toHaveValue('auto');
    expect(within(checklist).getByRole('option', { name: 'Automático: o checklist de cada ponto' })).toBeInTheDocument();
    // Nada marcado, nada listado.
    expect(screen.queryByTestId('checklist-dos-pontos')).toBeNull();
    await userEvent.click(screen.getByRole('checkbox', { name: /Banheiro · Porta/ }));
    await userEvent.click(screen.getByRole('checkbox', { name: /Doca 3 · Portão/ }));
    // Automático: o que o ponto já tem, ou o que o ambiente pede.
    expect(screen.getByTestId('checklist-do-ponto-4')).toHaveTextContent('Banheiro · Porta: Limpeza de banheiro (pelo ambiente; copiado da biblioteca)');
    expect(screen.getByTestId('checklist-do-ponto-6')).toHaveTextContent('Doca 3 · Portão: Docas — padrão Trino');
    expect(screen.queryByTestId('alerta-de-checklist')).toBeNull();
    // À mão, o de banheiro para os dois: a doca alerta — e dá para incluir assim mesmo.
    await userEvent.selectOptions(checklist, '5');
    expect(screen.getByTestId('checklist-do-ponto-4')).not.toHaveTextContent('Confira');
    expect(screen.getByTestId('checklist-do-ponto-6')).toHaveTextContent('Confira pelo ambiente, este ponto pede o checklist de "Piso operacional, docas e armazém".');
    expect(screen.getByTestId('alerta-de-checklist')).toHaveTextContent('O checklist escolhido não combina com 1 ponto marcado.');
    await userEvent.click(screen.getByRole('button', { name: 'Incluir' }));
    await waitFor(() => expect(chamadas).toHaveLength(1));
    expect((chamadas[0].init!.body as FormData).get('modelo_id')).toBe('5');
  });

  it('sem ponto com QR, leva à estrutura do local (já na tela nova)', () => {
    abrir(<Rota dados={rota({ pontos: [] })} />);
    expect(screen.getByRole('link', { name: 'pontos com QR' })).toHaveAttribute('href', '/cadastros/locais/3');
  });

  it('quem só lê não recebe os formulários', () => {
    abrir(<Rota dados={rota({ pode_montar: false })} />);
    expect(screen.queryByText('+ Escalar pessoa')).toBeNull();
    expect(screen.queryByRole('button', { name: 'Encerrar escala' })).toBeNull();
  });
});

function modelo(extra: Partial<DadosDoModelo> = {}): DadosDoModelo {
  return {
    modelo: { id: 5, nome: 'Copa', descricao: 'Limpe a pia', local: { id: 3, nome: 'CD 1' }, exige_foto_antes: false, exige_foto_depois: true },
    versao: { numero: 2, publicada_em: '01/11/2026 08:00', materiais: 'Pano', epi: 'Luva' },
    itens: [{ codigo: 'pia', texto: 'Pia limpa?', tipo: 'sim_nao', obrigatorio: true, exige_foto: false, opcoes: '',
      minimo: '', maximo: '', problema_se: 'nao', mostrar_se: '', como_fazer: 'Esfregue', referencia: '/rotas/referencias/1/pia', foto_ref: 'refs/1.jpg' }],
    linhas_em_branco: 4, tipos: [['sim_nao', 'Sim / não'], ['texto', 'Texto']], pode_montar: true,
    documentos: [], limite_docs: 10, ...extra,
  };
}

describe('o checklist', () => {
  it('publica o formulário de sempre, com a chave da foto guardada', async () => {
    const { container } = abrir(<Modelo dados={modelo()} />);
    expect(container.querySelectorAll('input[name=texto]')).toHaveLength(5);
    await userEvent.click(screen.getByRole('button', { name: 'Publicar nova versão' }));
    await waitFor(() => expect(chamadas).toHaveLength(1));
    expect(chamadas[0].url).toBe('/api/v1/rotas/modelos/5');
    const corpo = chamadas[0].init!.body as FormData;
    expect(corpo.getAll('foto_ref')[0]).toBe('refs/1.jpg');
    expect(corpo.getAll('codigo')).toEqual(['pia', '', '', '', '']);
    expect(corpo.getAll('ordem')).toEqual(['1', '', '', '', '']);
    expect(corpo.getAll('obrigatorio')).toEqual(['0']);
    expect(corpo.get('exige_foto_depois')).toBe('1');
  });

  it('quem só lê vê as perguntas, sem formulário', () => {
    const { container } = abrir(<Modelo dados={modelo({ pode_montar: false })} />);
    expect(container.querySelector('form')).toBeNull();
    expect(screen.getByText('(Sim / não, obrigatória)')).toBeInTheDocument();
    expect(screen.getByRole('img', { name: 'Como deve ficar: Pia limpa?' })).toHaveAttribute('src', '/rotas/referencias/1/pia');
  });
});

describe('o dia', () => {
  const dia: DadosDoDia = {
    local: { id: 3, nome: 'CD 1' }, data: '2026-11-01', data_br: '01/11/2026', data_curta: '01/11',
    aderencia: { no_prazo: 1, base: 2, pct: 50 },
    tarefas: [{ id: 1, hora: '07:00', ambiente: 'Copa', ponto: 'Pia', modelo: 'Copa', rota: 'T1', situacao: 'feita',
      situacao_rotulo: 'Feita', pessoa: 'Ana', nao_realizada: null,
      execucao: { id: 8, pessoa: 'Ana', inicio: '07:02', fim: '07:10', sem_sinal: true, nao_conformes: 1,
        gps: { situacao: 'fora', texto: 'Fora do local (1,1 km)', precisao: 25 }, adiantada: false, motivo_troca: '', motivo_troca_texto: '' } }],
    ocorrencias: [{ id: 4, hora: '08:00', ambiente: 'Copa', ponto: 'Pia', titulo: 'Sujo', responsavel: null, texto: '',
      foto: null, status: 'aberta', situacao: 'Aberta', atrasada: false, prazo: null, resolvida: null }],
    elogios: [], chegadas: [], extras: [],
    presencas: [{ id: 2, hora: '09:00', pessoa: 'Ana', rota: 'T1', status: 'sem_resposta', respondida: '09:20' }],
    pode_atender: true,
  };

  it('mostra a tarefa feita, o GPS e a presença como a tela antiga', () => {
    abrir(<Dia dados={dia} />);
    expect(screen.getByRole('link', { name: 'Ana · 07:02–07:10 · hora do celular · 1 não conforme' })).toHaveAttribute('href', '/rotas/execucoes/8');
    expect(screen.getByText('Fora do local (1,1 km)')).toHaveAttribute('title', 'Precisão do celular: 25 m');
    expect(screen.getByText('Sem resposta (respondeu às 09:20)')).toHaveClass('text-bg-danger');
    // Com vírgula, como a tela antiga, o portal e o PDF ('%.1f' + vírgula).
    expect(screen.getByText('50,0%')).toBeInTheDocument();
  });

  it('a aderência com casa decimal usa vírgula; sem base, "—"', () => {
    const { unmount } = abrir(<Dia dados={{ ...dia, aderencia: { no_prazo: 9, base: 11, pct: 81.8 } }} />);
    expect(screen.getByText('81,8%')).toBeInTheDocument();
    expect(screen.queryByText('81.8%')).toBeNull();
    unmount();
    abrir(<Dia dados={{ ...dia, aderencia: { no_prazo: 0, base: 0, pct: null } }} />);
    expect(screen.getByText('Aderência à rota').nextSibling).toHaveTextContent('—');
  });

  it('resolve a ocorrência do público pelo mesmo caminho', async () => {
    respostas['/api/v1/rotas/ocorrencias/4/resolver'] = { status: 200, corpo: { recados: [{ tipo: 'success', texto: 'Ocorrência resolvida.' }], destino: '/novo/rotas/locais/3/dia' } };
    abrir(<Dia dados={dia} />, '/rotas/locais/3/dia?data=2026-10-30');
    await userEvent.type(screen.getByLabelText('O que foi feito (quem pediu lê)'), 'Limpei');
    await userEvent.click(screen.getByRole('button', { name: 'Resolvida' }));
    await waitFor(() => expect(screen.getByTestId('onde')).toHaveTextContent('/rotas/locais/3/dia'));
    const corpo = chamadas[0].init!.body as FormData;
    expect(corpo.get('resolucao')).toBe('Limpei');
    // O dia que a tela mostra vai junto: resolvida a partir de um dia passado,
    // a pessoa volta a ele (e não a hoje).
    expect(corpo.get('data')).toBe('2026-11-01');
  });

  it('não realizar pede o motivo antes de mandar; com ele, vai a decisão com o recado e o dia', async () => {
    respostas['/api/v1/rotas/ocorrencias/4/decidir'] = { status: 200, corpo: { recados: [{ tipo: 'success', texto: 'Registrado.' }], destino: '/novo/rotas/locais/3/dia?data=2026-11-01' } };
    abrir(<Dia dados={dia} />, '/rotas/locais/3/dia');
    const decisao = within(screen.getByTestId('decisao-4'));
    await userEvent.click(decisao.getByRole('button', { name: 'Não será realizado neste momento' }));
    expect(decisao.getByRole('alert')).toHaveTextContent('Escreva em poucas palavras o motivo');
    expect(chamadas).toHaveLength(0);
    await userEvent.type(decisao.getByLabelText('Recado para quem pediu'), 'Área em obra até sexta.');
    await userEvent.click(decisao.getByRole('button', { name: 'Não será realizado neste momento' }));
    await waitFor(() => expect(screen.getByTestId('onde')).toHaveTextContent('/rotas/locais/3/dia?data=2026-11-01'));
    expect(chamadas).toHaveLength(1);
    expect(JSON.parse(String(chamadas[0].init!.body))).toEqual(
      { decisao: 'nao_agora', recado: 'Área em obra até sexta.', data: '2026-11-01' });
  });

  it('voltar para limpar vai sem recado; a recusa do servidor aparece na tela', async () => {
    respostas['/api/v1/rotas/ocorrencias/4/decidir'] = { status: 409, corpo: { error: 'Esta ocorrência já foi resolvida.' } };
    abrir(<Dia dados={dia} />);
    await userEvent.click(screen.getByRole('button', { name: 'Voltar para limpar' }));
    expect(await screen.findByText('Esta ocorrência já foi resolvida.')).toBeInTheDocument();
    expect(JSON.parse(String(chamadas[0].init!.body))).toEqual({ decisao: 'voltar', recado: '', data: '2026-11-01' });
    expect(screen.getByRole('button', { name: 'Voltar para limpar' })).toBeEnabled();
  });

  it('o aviso que não será realizado sai do prazo e não tem mais botão; quem só lê não decide', () => {
    const [aviso] = dia.ocorrencias;
    const { unmount } = abrir(<Dia dados={{ ...dia, ocorrencias: [{ ...aviso, status: 'nao_realizada', situacao: 'Não será realizado neste momento', prazo: '02/11 às 08:00' }] }} />);
    expect(screen.getByText('respondido: não será realizado')).toBeInTheDocument();
    expect(screen.queryByText(/prazo até/)).toBeNull();
    expect(screen.queryByRole('button', { name: 'Resolvida' })).toBeNull();
    expect(screen.queryByTestId('decisao-4')).toBeNull();
    unmount();
    abrir(<Dia dados={{ ...dia, pode_atender: false }} />);
    expect(screen.queryByTestId('decisao-4')).toBeNull();
  });

  it('"Ver o dia" muda o endereço, como o formulário GET da antiga', async () => {
    abrir(<Dia dados={dia} />, '/rotas/locais/3/dia');
    await userEvent.click(screen.getByRole('button', { name: 'Ver o dia' }));
    expect(screen.getByTestId('onde')).toHaveTextContent('/rotas/locais/3/dia?data=2026-11-01');
  });
});

describe('as listas longas têm busca', () => {
  const nove = Array.from({ length: 9 }, (_, i) => i + 1);
  const links = { preventiva: '/p', equipe: '/e', visitas: '/v', estrutura: '/s' };

  it('as operações: acha sem acento; sem resultado, a tela diz e deixa limpar', async () => {
    abrir(<Inicio dados={{ locais: nove.map((n) => ({ id: n, nome: n === 7 ? 'Armazém Sete' : `Loja ${n}`, cliente: 'GL', links })), pode_montar: false }} />);
    expect(screen.getAllByRole('heading', { level: 2 })).toHaveLength(9);
    await userEvent.type(screen.getByLabelText('Buscar operação'), 'armazem');
    expect(screen.getAllByRole('heading', { level: 2 })).toHaveLength(1);
    expect(screen.getByTestId('busca-operacao-achados')).toHaveTextContent('1 de 9 operações');
    await userEvent.type(screen.getByLabelText('Buscar operação'), ' zzz');
    expect(screen.getByTestId('busca-sem-resultado')).toBeInTheDocument();
    await userEvent.click(screen.getByRole('button', { name: 'Limpar a busca' }));
    expect(screen.getAllByRole('heading', { level: 2 })).toHaveLength(9);
  });

  it('os pontos da rota: o marcado continua à vista fora da busca, e Enter não envia', async () => {
    const pontos = nove.map((n) => ({ id: n, setor: 'Geral', ambiente: `Sala ${n}`, nome: 'Porta' }));
    abrir(<Rota dados={rota({ pontos })} />);
    const caixa = (n: number) => screen.getByText(`Sala ${n} · Porta`, { selector: 'span' }).closest('label')!;
    await userEvent.click(within(caixa(2)).getByRole('checkbox'));
    await userEvent.type(screen.getByLabelText('Buscar ponto'), 'sala 5{Enter}');
    // (O bloco "+ Incluir" está fechado: a conferência é pelo atributo.)
    expect(caixa(5)).not.toHaveAttribute('hidden');
    expect(caixa(2)).not.toHaveAttribute('hidden');
    expect(caixa(3)).toHaveAttribute('hidden');
    expect(chamadas).toHaveLength(0);
  });

  it('a lista curta não ganha campo de busca', () => {
    abrir(<Rota dados={rota()} />);
    expect(screen.queryByLabelText('Buscar ponto')).toBeNull();
    expect(screen.queryByLabelText('Buscar atividade')).toBeNull();
  });
});

describe('aplicar rota pronta e a planilha', () => {
  it('"Ver a prévia" leva ao endereço com o modelo escolhido', async () => {
    abrir(<Aplicar dados={{ local: { id: 3, nome: 'CD 1' }, opcoes: [{ id: 2, segmento: 'Loja', nome: 'Padrão' }], modelo: null, linhas: [], dias: DIAS }} />);
    await userEvent.selectOptions(screen.getByLabelText('Rota pronta'), '2');
    await userEvent.click(screen.getByRole('button', { name: 'Ver a prévia' }));
    expect(screen.getByTestId('onde')).toHaveTextContent('/rotas/locais/3/rota-pronta?modelo=2');
  });

  it('criar a rota manda o tempo previsto de cada linha (sem ele, o servidor volta ao padrão)', async () => {
    respostas['/api/v1/rotas/locais/3/rota-pronta/2'] = { status: 200, corpo: { recados: [], destino: '/novo/rotas/7' } };
    abrir(<Aplicar dados={{
      local: { id: 3, nome: 'CD 1' }, opcoes: [{ id: 2, segmento: 'Loja', nome: 'Padrão' }],
      modelo: { id: 2, nome: 'Padrão', segmento: 'Loja', descricao: '', turno: '1º Turno', inicio: '06:00', fim: '14:00',
        tolerancia_min: 15, dias_semana: '12345', ativa: true },
      linhas: [
        { setor: 'Geral', ambiente: 'Copa', checklist_id: 5, checklist: 'Copa', horarios: '07:00', tempo_previsto_min: 45 },
        { setor: 'Geral', ambiente: 'Hall', checklist_id: 6, checklist: 'Piso', horarios: '08:00', tempo_previsto_min: 20 }],
      dias: DIAS,
    }} />, '/rotas/locais/3/rota-pronta?modelo=2');
    await userEvent.click(screen.getByRole('button', { name: /Criar a rota nesta operação/ }));
    await waitFor(() => expect(chamadas.map((c) => c.url)).toContain('/api/v1/rotas/locais/3/rota-pronta/2'));
    const corpo = chamadas[0].init!.body as FormData;
    expect(corpo.getAll('tempo_previsto_min')).toEqual(['45', '20']);
    expect(corpo.getAll('checklist_id')).toEqual(['5', '6']);
    expect(corpo.getAll('incluir')).toEqual(['0', '1']);
  });

  it('salvar a rota pronta da biblioteca também manda o tempo previsto de cada linha', async () => {
    respostas['/api/v1/rotas/biblioteca/rotas/2'] = { status: 200, corpo: { recados: [], destino: '/novo/rotas/biblioteca/rotas/2' } };
    abrir(<RotaPronta dados={{
      modelo: { id: 2, nome: 'Padrão', segmento: 'Loja', descricao: '', turno: '1º Turno', inicio: '06:00', fim: '14:00',
        tolerancia_min: 15, dias_semana: '12345', ativa: true },
      linhas: [{ setor: 'Geral', ambiente: 'Copa', checklist_id: 5, horarios: '07:00', quantidade: 1, tempo_previsto_min: 45 }],
      checklists: [{ id: 5, nome: 'Copa' }], dias: DIAS, pode_montar: true,
    }} />, '/rotas/biblioteca/rotas/2');
    await userEvent.click(screen.getByRole('button', { name: 'Salvar rota pronta' }));
    await waitFor(() => expect(chamadas.map((c) => c.url)).toContain('/api/v1/rotas/biblioteca/rotas/2'));
    expect((chamadas[0].init!.body as FormData).getAll('tempo_previsto_min')[0]).toBe('45');
  });

  it('a planilha volta como prévia e o "Criar" leva a chave', async () => {
    respostas['/api/v1/rotas/locais/3/importar-plano'] = { status: 200, corpo: {
      chave: 'planos/3/abc.xlsx', ja_existem: ['Rota 1'], recados: [],
      previa: { avisos: ['Linha 3 ignorada'], blocos: [{ setor: 'Galpão', nome: 'Doca', atividades: 2, existe: false }],
        checklists: [{ nome: 'Varrer', itens: ['Varrido'], materiais: '', epi: '', existe: false }],
        rotas: [{ nome: 'Rota 1', existe: true, turno: 'Diurno', hora_inicio: '06:00', hora_fim: '14:00', intervalo_inicio: '',
          intervalo_fim: '', dias_semana: '12345', tolerancia_min: 30, responsavel: 'ROSA', observacoes: '',
          itens: [{ ordem: 1, horario: '06:00', tempo_previsto_min: 30, bloco: 'Galpão — Doca', checklist: 'Varrer', dias_semana: '', horarios_por_dia: [['6', '07:00']] }] }] } } };
    respostas['/api/v1/rotas/locais/3/importar-plano/criar'] = { status: 200, corpo: { recados: [], destino: '/novo/rotas/locais/3' } };
    abrir(<ImportarPlano dados={{ local: { id: 3, nome: 'CD 1' }, dias: DIAS }} />, '/rotas/locais/3/importar-plano');
    await userEvent.upload(screen.getByLabelText('Planilha do plano (.xlsx, até 5 MB)'), new File(['x'], 'plano.xlsx'));
    // (o jsdom não conta o arquivo do ``upload`` no ``required``: envia direto)
    fireEvent.submit(screen.getByRole('button', { name: 'Ver a prévia' }).closest('form')!);
    await waitFor(() => expect(chamadas.map((c) => c.url)).toContain('/api/v1/rotas/locais/3/importar-plano'));
    expect(await screen.findByText('Linha 3 ignorada')).toBeInTheDocument();
    expect(screen.getByText('todos · sáb às 07:00')).toBeInTheDocument();
    expect(screen.getByText('Responsável: ROSA')).toBeInTheDocument();
    await userEvent.click(screen.getByLabelText('Substituir as rotas que já existem'));
    await userEvent.click(screen.getByRole('button', { name: /Criar blocos, checklists e rotas/ }));
    await waitFor(() => expect(screen.getByTestId('onde')).toHaveTextContent('/rotas/locais/3'));
    const corpo = chamadas[1].init!.body as FormData;
    expect(corpo.get('chave')).toBe('planos/3/abc.xlsx');
    expect(corpo.get('substituir')).toBe('1');
  });
});

describe('as regras pequenas', () => {
  it('os dias na ordem do código', () => {
    expect(nomesDosDias('7135', DIAS)).toBe('dom, seg, qua, sex');
    expect(nomesDosDias('', DIAS)).toBe('');
  });
});

describe('a tela abre pelo seu pedaço do build', () => {
  it('a rotina dos locais carrega sob demanda, dentro da casca', async () => {
    respostas['/api/v1/eu'] = { status: 200, corpo: {
      id: 1, nome: 'Admin', primeiro_nome: 'Admin', perfil: 'Administrador', papel: 'master', cliente: false,
      avisos_nao_lidos: 0, menu: [], csrf: 'x', versao: '1',
      links: { inicio: '/', avisos: '/avisos', trocar_senha: '/t', seguranca: '/s', sair: '/sair' } } };
    respostas['/api/v1/rotas/inicio'] = { status: 200, corpo: { pode_montar: true, locais: [
      { id: 3, nome: 'CD 1', cliente: 'Grupo GL', links: { preventiva: '/novo/preventiva/locais/3', equipe: '/novo/equipes/locais/3', visitas: '/novo/visitas/locais/3', estrutura: '/novo/cadastros/locais/3' } }] } };
    render(
      <QueryClientProvider client={new QueryClient()}>
        <MemoryRouter initialEntries={['/rotas/']}><App /></MemoryRouter>
      </QueryClientProvider>);
    expect(await screen.findByRole('heading', { name: 'Rotina das operações' })).toBeInTheDocument();
    expect(screen.getByRole('link', { name: 'Hoje' })).toHaveAttribute('href', '/rotas/locais/3/dia');
    // O atalho do painel das rotas de hoje, de todos os locais.
    expect(screen.getByRole('link', { name: /Rotas ao vivo/ })).toHaveAttribute('href', '/rotas/ao-vivo');
    expect(screen.getByRole('link', { name: 'Preventivas' })).toHaveAttribute('href', '/preventiva/locais/3');
    // Fase 4b: a equipe e as visitas do local também ficam nas telas novas.
    expect(screen.getByRole('link', { name: 'Equipe' })).toHaveAttribute('href', '/equipes/locais/3');
    expect(screen.getByRole('link', { name: 'Visitas' })).toHaveAttribute('href', '/visitas/locais/3');
  });
});

// Pedido do dono (28/12/2026): a rota é MODELO; cada turno tem o seu
// responsável, horário e registros.
describe('rota modelo e turnos', () => {
  const links = { preventiva: '/p', equipe: '/e', visitas: '/v', estrutura: '/s' };
  const turno = (id: number, nome: string, inicio: string, fim: string, quem: string[] = []) => ({
    id, nome: `Limpeza - ${nome}`, turno: nome, inicio, fim, atividades: 3, ativa: true, roteiro_id: 1, dias_semana: '12345',
    responsaveis: quem.map((n) => ({ nome: n, dias_semana: '', desde: null })) });
  const operacao = (extra: Partial<DadosDoLocal> = {}): DadosDoLocal => ({
    local: { id: 3, nome: 'CD 1' }, modelos: [], biblioteca: [], pode_montar: true, ve_estrutura: true, dias: DIAS, links,
    rotas: [turno(7, 'Manhã', '06:00', '14:00', ['Ana']), turno(8, 'Tarde', '14:00', '22:00', ['Bia']), turno(9, 'Noite', '22:00', '06:00')],
    roteiros: [{ id: 1, nome: 'Limpeza', areas: 4, copiada_de: null }],
    destinos: [{ id: 5, nome: 'CD 2', cliente: 'GL' }], ...extra });
  const corpo = (n: number) => Object.fromEntries((chamadas[n].init!.body as FormData).entries());

  it('a lista agrupa os turnos na rota, cada um com horário e responsável', () => {
    abrir(<Local dados={operacao()} />);
    const grupo = screen.getByRole('article', { name: 'Rota Limpeza' });
    expect(grupo).toHaveTextContent('3 turnos');
    expect(grupo).toHaveTextContent('Modelo: 4 áreas, para todos os turnos.');
    expect(screen.getByTestId('responsavel-7')).toHaveTextContent('Responsável: Ana');
    expect(screen.getByTestId('responsavel-8')).toHaveTextContent('Responsável: Bia');
    expect(screen.getByTestId('responsavel-9')).toHaveTextContent('Sem responsável');
    expect(screen.getByTestId('responsavel-9')).toHaveTextContent('Escale alguém em “Quem executa”');
    expect(within(grupo).getByRole('link', { name: 'Escalar responsável: Noite de Limpeza' })).toHaveAttribute('href', '/rotas/9'); // o basename /novo é do roteador
  });

  it('"Incluir turno" sugere o horário seguinte e manda o turno novo', async () => {
    abrir(<Local dados={operacao()} />);
    const grupo = screen.getByRole('article', { name: 'Rota Limpeza' });
    await userEvent.click(within(grupo).getByText('Incluir turno', { selector: 'summary' }));
    await userEvent.type(within(grupo).getByLabelText('Turno'), 'Madrugada');
    fireEvent.submit(within(grupo).getByRole('button', { name: 'Incluir turno' }).closest('form')!);
    await waitFor(() => expect(chamadas).toHaveLength(1));
    expect(chamadas[0].url).toBe('/api/v1/rotas/7/turnos');
    expect(corpo(0)).toMatchObject({ turno: 'Madrugada', turno_base_id: '7' });
  });

  it('copiar para outra operação manda o destino; quem não monta não vê os botões', async () => {
    const { unmount } = abrir(<Local dados={operacao()} />);
    await userEvent.selectOptions(screen.getByLabelText('Operação de destino'), '5');
    fireEvent.submit(screen.getByLabelText('Operação de destino').closest('form')!);
    await waitFor(() => expect(chamadas).toHaveLength(1));
    expect(chamadas[0].url).toBe('/api/v1/rotas/7/copiar');
    expect(corpo(0)).toEqual({ destino_id: '5' });
    unmount();
    abrir(<Local dados={operacao({ pode_montar: false, destinos: [] })} />);
    expect(screen.queryByText('Incluir turno', { selector: 'summary' })).toBeNull();
    expect(screen.queryByText('Copiar para outra operação')).toBeNull();
  });

  it('a lista longa busca por rota, turno ou responsável', async () => {
    const nove = Array.from({ length: 9 }, (_, i) => i + 1);
    abrir(<Local dados={operacao({
      rotas: nove.map((n) => ({ ...turno(n, 'Manhã', '06:00', '14:00', n === 4 ? ['Zuleica'] : []), roteiro_id: n })),
      roteiros: nove.map((n) => ({ id: n, nome: `Rota ${n}`, areas: 1, copiada_de: null })) })} />);
    await userEvent.type(screen.getByLabelText('Buscar rota'), 'zuleica');
    expect(screen.getAllByRole('article')).toHaveLength(1);
    expect(screen.getByRole('article', { name: 'Rota Rota 4' })).toBeInTheDocument();
  });

  it('na rota, os turnos aparecem e o que é de todos fica dito', () => {
    abrir(<Rota dados={rota({ roteiro: { id: 1, nome: 'Limpeza', turnos: [
      { id: 7, turno: '1º Turno', nome: 'Limpeza T1', inicio: '06:00', fim: '14:00', ativa: true, responsaveis: [{ nome: 'Ana', dias_semana: '', desde: null }] },
      { id: 8, turno: 'Tarde', nome: 'Limpeza - Tarde', inicio: '14:00', fim: '22:00', ativa: true, responsaveis: [] }] } })} />);
    expect(screen.getByTestId('turno-da-rota-7')).toHaveTextContent('você está neste');
    expect(screen.getByTestId('turno-da-rota-8')).toHaveTextContent('Sem responsável');
    expect(screen.getByRole('button', { name: 'Tirar de todos os turnos' })).toBeInTheDocument();
    expect(screen.getByRole('button', { name: 'Desativar só este turno' })).toBeInTheDocument();
    expect(screen.getByTestId('como-entra-nos-turnos')).toHaveTextContent('A área entra nos 2 turnos desta rota.');
    expect(screen.getByText(/Os outros turnos não mudam\./)).toBeInTheDocument();
  });
});
