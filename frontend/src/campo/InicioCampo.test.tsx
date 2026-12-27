import { render, screen, waitFor } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { MemoryRouter } from 'react-router';
import { afterEach, describe, expect, it, vi } from 'vitest';
import { saudar, type Eu } from '../api';
import { InicioCampo } from './InicioCampo';
import { Presenca } from './Presenca';
import type { InicioDoCampo } from './tipos';

const EU = { primeiro_nome: 'Ana', perfil: 'Encarregado' } as Eu;

const BASE: InicioDoCampo = {
  hoje: '31/10/2026', tem_locais: true, turno: [], material: null, equipe: null, visitas: null,
  ocorrencias: [], tarefas: [], pendencias: [], chamados: [], passagem: null,
  links: { ler_qr: '/app/ler-qr', site: '/', instalar: '/app/instalar', passagem: null, chamados: null },
};

function montar(d: Partial<InicioDoCampo>) {
  return render(<MemoryRouter><InicioCampo eu={EU} dados={{ ...BASE, ...d }} /></MemoryRouter>);
}

afterEach(() => vi.restoreAllMocks());

describe('Início do campo', () => {
  it('um cartão por local, conforme a chegada', () => {
    montar({ turno: [
      { local_id: 1, local: 'GL 1', situacao: 'sem_chegada', entrada: 'Portaria', chegou_as: null, tarefas: 3, abertas: 3, url: '/app/ler-qr' },
      { local_id: 2, local: 'GL 2', situacao: 'chegou', entrada: 'Portaria', chegou_as: '07:02', tarefas: 4, abertas: 1, url: '/app/turno?local=2' },
      { local_id: 3, local: 'GL 3', situacao: 'sem_entrada', entrada: null, chegou_as: null, tarefas: 0, abertas: 0, url: '/app/turno?local=3' },
    ] });
    expect(screen.getByText('3 tarefas hoje · Ao chegar, leia o QR da entrada (Portaria)')).toBeInTheDocument();
    expect(screen.getByText('Você está no GL 2')).toBeInTheDocument();
    expect(screen.getByText('Chegou às 07:02 · 1 de 4 tarefas por fazer')).toBeInTheDocument();
    expect(screen.getByText('Nenhuma tarefa da rota hoje')).toBeInTheDocument();
    expect(screen.getByText('Você está no GL 2').closest('a')).toHaveAttribute('href', '/app/turno?local=2');
  });

  it('sem local liberado: diz o que fazer', () => {
    montar({ tem_locais: false });
    expect(screen.getByText(/ainda não tem local liberado/)).toBeInTheDocument();
    expect(screen.queryByText('Para hoje')).toBeNull();
  });

  it('listas vazias convidam, chamados só para quem vê chamados', () => {
    montar({ chamados: null });
    expect(screen.getByText('Nenhuma tarefa da gestão esperando você.')).toBeInTheDocument();
    expect(screen.queryByText('Chamados abertos')).toBeNull();
  });

  it('aviso do público mostra o local primeiro', () => {
    montar({ ocorrencias: [{ id: 9, local: 'GL 1', ambiente: 'Banheiro 1', titulo: 'Sem papel', ponto: 'Porta',
      hora: '10:15', texto: 'acabou', sua: true, url: '/app/turno?ponto=X' }] });
    expect(screen.getByText('Avisos do público (1)')).toBeInTheDocument();
    expect(screen.getByText('GL 1 · Banheiro 1 · Sem papel')).toBeInTheDocument();
    expect(screen.getByText('Sua')).toBeInTheDocument();
  });
});

describe('Início do campo (teste de estresse 2)', () => {
  it('saúda pela hora e pelo primeiro nome; sem nome, sem vírgula solta', () => {
    const { unmount } = render(<MemoryRouter><InicioCampo eu={{ ...EU, saudacao: 'Boa noite' } as Eu} dados={BASE} /></MemoryRouter>);
    expect(screen.getByRole('heading', { level: 1, name: 'Boa noite, Ana' })).toBeInTheDocument();
    unmount();
    render(<MemoryRouter><InicioCampo eu={{ ...EU, saudacao: 'Bom dia', primeiro_nome: '' } as Eu} dados={BASE} /></MemoryRouter>);
    expect(screen.getByRole('heading', { level: 1, name: 'Bom dia' })).toBeInTheDocument();
    expect(saudar(undefined, 'Ana')).toBe('Olá, Ana');            // servidor antigo: o "Olá" de sempre
    expect(saudar('Boa tarde', '  ')).toBe('Boa tarde');
  });

  it('o encarregado lê "Equipe de hoje nos meus locais"; quem lança lê o botão de sempre', () => {
    const { unmount } = montar({ equipe: '/novo/app/equipe', equipe_so_ver: true });
    expect(screen.getByRole('link', { name: /Equipe de hoje nos meus locais/ })).toHaveAttribute('href', '/app/equipe');
    unmount();
    montar({ equipe: '/novo/app/equipe', equipe_so_ver: false });
    expect(screen.getByRole('link', { name: /Equipe de hoje, por cliente \(presença, rotas e avisos\)/ })).toBeInTheDocument();
  });

  it('o horário do aviso e o da tarefa dizem o que são', () => {
    montar({
      ocorrencias: [{ id: 9, local: 'GL 1', ambiente: 'Banheiro 1', titulo: 'Sem papel', ponto: 'Porta',
        hora: '10:15', aberto: 'aberto em 20/12 às 10:15', texto: 'acabou', sua: false, url: '/app/turno?ponto=X' },
      { id: 10, local: 'GL 1', ambiente: 'Copa', titulo: 'Local sujo', ponto: 'Pia',
        hora: '08:00', texto: '', sua: false, url: '/app/turno?ponto=Y' }],
      tarefas: [{ id: 1, titulo: 'Conferir a câmara fria', turno: '2º Turno', data: '27/12', url: '/p/1' }] });
    expect(screen.getByText('Porta · aberto em 20/12 às 10:15 · "acabou"')).toBeInTheDocument();
    expect(screen.getByText('Pia · aberto às 08:00')).toBeInTheDocument();        // resposta sem o texto pronto
    expect(screen.getByText('turno 2º Turno · dia 27/12')).toBeInTheDocument();
  });
});

describe('Pedido de presença', () => {
  it('pergunta, confirma e mostra o recado do servidor', async () => {
    const f = vi.spyOn(globalThis, 'fetch').mockImplementation((url) => {
      const corpo = String(url).endsWith('/app/api/presenca')
        ? { pedido: { id: 5, rota: 'Limpeza', ate: '10:30' } }
        : { mensagem: 'Presença confirmada às 10:12.' };
      return Promise.resolve(new Response(JSON.stringify(corpo), { status: 200 }));
    });
    render(<Presenca />);
    const botao = await screen.findByRole('button', { name: 'Estou no posto' });
    expect(screen.getByText('Confirme que você está no posto (até 10:30).')).toBeInTheDocument();
    await userEvent.setup().click(botao);
    await waitFor(() => expect(screen.getByText('Presença confirmada às 10:12.')).toBeInTheDocument());
    const [url, envio] = f.mock.calls[1];
    expect(url).toBe('/app/api/presenca/5');
    expect(envio?.method).toBe('POST');
  });
});
