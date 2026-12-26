import { render, screen, waitFor } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import { FaixaVerComo, type ModoVerComo } from './VerComo';

const MODO: ModoVerComo = {
  pessoa: 'Sílvia Supervisora', perfil: 'Supervisor', admin: 'Administrador', agir: false,
  desde: '26/12/2026 às 15:10', sair: '/api/v1/ver-como/sair',
};

let chamadas: { url: string; init?: RequestInit }[] = [];
let resposta: { status: number; corpo: unknown } | null = null;
let ir: ReturnType<typeof vi.fn>;
beforeEach(() => {
  chamadas = [];
  resposta = { status: 200, corpo: { destino: '/novo/admin/usuarios', recados: [] } };
  ir = vi.fn();
  vi.spyOn(window, 'location', 'get').mockReturnValue({ ...window.location, assign: ir } as Location);
  vi.spyOn(globalThis, 'fetch').mockImplementation(async (url, init) => {
    chamadas.push({ url: String(url), init });
    if (!resposta) throw new TypeError('sem rede');
    return new Response(JSON.stringify(resposta.corpo), { status: resposta.status });
  });
});
afterEach(() => vi.restoreAllMocks());

describe('a faixa do "Ver como"', () => {
  it('diz quem está vendo, como quem, desde quando, e que os envios estão bloqueados', () => {
    const { unmount } = render(<FaixaVerComo modo={MODO} />);
    const faixa = screen.getByRole('region', { name: 'Modo Ver como' });
    expect(faixa).toHaveTextContent('Modo Ver como · você (Administrador) está vendo o sistema como Sílvia Supervisora (Supervisor), desde 26/12/2026 às 15:10. Só para ver: os envios ficam bloqueados.');
    // A tela inteira sabe do modo (o topo e o menu descem a altura da faixa).
    expect(document.body).toHaveClass('fc-em-ver-como');
    unmount();
    expect(document.body).not.toHaveClass('fc-em-ver-como');
  });

  it('no "ver e testar envios", avisa em nome de quem o envio fica', () => {
    render(<FaixaVerComo modo={{ ...MODO, agir: true }} />);
    expect(screen.getByRole('region', { name: 'Modo Ver como' })).toHaveTextContent(
      'Os envios valem: o que você enviar fica gravado em nome de Sílvia Supervisora.');
  });

  it('"Voltar ao Administrador" sai do modo e recarrega no destino do servidor', async () => {
    render(<FaixaVerComo modo={MODO} />);
    await userEvent.click(screen.getByRole('button', { name: 'Voltar ao Administrador' }));
    await waitFor(() => expect(ir).toHaveBeenCalledWith('/novo/admin/usuarios'));
    expect(chamadas).toHaveLength(1);
    expect(chamadas[0].url).toBe('/api/v1/ver-como/sair');
    expect(chamadas[0].init!.method).toBe('POST');
  });

  it('se a saída falha, diz o porquê e deixa tentar de novo', async () => {
    resposta = null;
    render(<FaixaVerComo modo={MODO} />);
    const botao = screen.getByRole('button', { name: 'Voltar ao Administrador' });
    await userEvent.click(botao);
    expect(await screen.findByRole('alert')).toHaveTextContent('Sem conexão com o servidor.');
    expect(ir).not.toHaveBeenCalled();
    expect(botao).toBeEnabled();
    resposta = { status: 500, corpo: { error: 'Erro no servidor.' } };
    await userEvent.click(botao);
    expect(await screen.findByText(/Erro no servidor\./)).toBeInTheDocument();
    expect(ir).not.toHaveBeenCalled();
  });
});
