import { QueryClient, QueryClientProvider } from '@tanstack/react-query';
import { render, screen, waitFor } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { MemoryRouter } from 'react-router';
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import { ListaDasCobrancas } from '../cobrancas/Cobrancas';
import type { DadosDaLista } from '../cobrancas/tipos';
import { PaginaCobrancas } from './paginas';
import { CobrancaDoPortal } from './Portal';
import { AVISO_DA_PREVIA, Previa } from './previa';
import type { DadosDaCobranca, DadosDasCobrancas } from './tipos';

const ABAS = { cobrancas: '/novo/cliente/cobrancas', qr: '/novo/cliente/cobrancas?aba=qr' };
const COBRANCAS: DadosDasCobrancas = {
  aba: 'cobrancas', locais: [{ id: 3, nome: 'CD 1' }], cobrancas: [], minimo: '2026-11-04', minimo_br: '04/11/2026',
  local_escolhido: 3, abrir_aberto: true, abas: ABAS,
};
const MODO = { pessoa: 'Clara Cliente', perfil: 'Cliente', admin: 'Administrador', agir: false, desde: '28/12/2026 às 10:00', sair: '/api/v1/ver-como/sair' };

let chamadas: { url: string; metodo: string }[] = [];
let ir: ReturnType<typeof vi.fn>;
beforeEach(() => {
  chamadas = [];
  ir = vi.fn();
  vi.spyOn(window, 'location', 'get').mockReturnValue({ ...window.location, assign: ir } as Location);
  vi.spyOn(globalThis, 'fetch').mockImplementation(async (url, init) => {
    chamadas.push({ url: String(url), metodo: init?.method || 'GET' });
    const corpo = String(url).endsWith('/ver-como') ? { destino: '/novo/cliente/', recados: [] } : COBRANCAS;
    return new Response(JSON.stringify(corpo), { status: 200 });
  });
});
afterEach(() => vi.restoreAllMocks());

/** A tela do portal como o aplicativo a monta: com o "quem sou eu" em cache. */
function abrirPortal(verComo: typeof MODO | null) {
  const cliente = new QueryClient();
  cliente.setQueryData(['eu'], { cliente: true, ver_como: verComo });
  return render(
    <QueryClientProvider client={cliente}>
      <MemoryRouter initialEntries={['/cliente/cobrancas']}><PaginaCobrancas /></MemoryRouter>
    </QueryClientProvider>);
}

describe('a prévia do portal (o administrador no "Ver como" de um cliente)', () => {
  it('a tela diz que é prévia e o envio fica desligado, com o porquê', async () => {
    abrirPortal(MODO);
    const enviar = await screen.findByRole('button', { name: 'Enviar à coordenação' });
    expect(screen.getByTestId('previa-do-portal')).toHaveTextContent(AVISO_DA_PREVIA);
    expect(AVISO_DA_PREVIA).toBe('Prévia do portal — o cliente não foi avisado e nada foi cobrado');
    expect(enviar).toBeDisabled();
    expect(screen.getByText('Na prévia nada é enviado.')).toBeInTheDocument();
    // A leitura é a mesma do cliente: o mesmo endereço, e nenhum envio.
    expect(chamadas).toEqual([{ url: '/api/v1/cliente/cobrancas', metodo: 'GET' }]);
  });

  it('o cliente de verdade não vê faixa nenhuma e envia', async () => {
    abrirPortal(null);
    expect(await screen.findByRole('button', { name: 'Enviar à coordenação' })).toBeEnabled();
    expect(screen.queryByTestId('previa-do-portal')).toBeNull();
    expect(screen.queryByText('Na prévia nada é enviado.')).toBeNull();
  });

  it('na cobrança respondida, confirmar e reabrir ficam desligados', () => {
    const cobranca: DadosDaCobranca = {
      id: 9, numero: 'CB-00009', titulo: 'Vidros', local: 'CD 1', situacao: { classe: 'text-bg-primary', texto: 'Respondida' },
      prazo: '05/11/2026', respondida: true, aberta: false, minimo: '2026-11-04', minimo_br: '04/11/2026', eventos: [],
      links: { cobrancas: '/novo/cliente/cobrancas' },
    };
    render(<MemoryRouter><Previa.Provider value><CobrancaDoPortal dados={cobranca} /></Previa.Provider></MemoryRouter>);
    expect(screen.getByRole('button', { name: 'Confirmar e encerrar' })).toBeDisabled();
    expect(screen.getByRole('button', { name: 'Reabrir' })).toBeDisabled();
  });
});

describe('o atalho do administrador nas cobranças', () => {
  const lista = (previa?: DadosDaLista['previa_do_portal']): DadosDaLista => ({
    aba: 'cobrancas', status: '', filtros: [], itens: [], abas: { cobrancas: '/novo/cobrancas/', qr: '/novo/cobrancas/?aba=qr' },
    previa_do_portal: previa,
  });
  const abrir = (dados: DadosDaLista) => render(<MemoryRouter><ListaDasCobrancas dados={dados} /></MemoryRouter>);

  it('abre o portal como a conta escolhida, pelo "Ver como"', async () => {
    abrir(lista([{ id: 12, nome: 'Clara Cliente', cliente: 'Grupo GL', url: '/api/v1/admin/usuarios/12/ver-como' }]));
    expect(screen.getByText(/nada é enviado, nada é cobrado e o cliente não é avisado/)).toBeInTheDocument();
    await userEvent.click(screen.getByText(/Ver o portal como o cliente vê/));
    await userEvent.click(screen.getByRole('button', { name: /Grupo GL.*Clara Cliente/ }));
    await waitFor(() => expect(ir).toHaveBeenCalledWith('/novo/cliente/'));
    expect(chamadas).toEqual([{ url: '/api/v1/admin/usuarios/12/ver-como', metodo: 'POST' }]);
  });

  it('sem conta de cliente, diz o que fazer; para quem não é administrador, nem aparece', () => {
    const { unmount } = abrir(lista([]));
    expect(screen.getByTestId('ver-portal-como-cliente')).toHaveTextContent('Crie o acesso em Pessoas e acessos, com o perfil Cliente');
    unmount();
    abrir(lista(undefined));
    expect(screen.queryByTestId('ver-portal-como-cliente')).toBeNull();
  });
});
