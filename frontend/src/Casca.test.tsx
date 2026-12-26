import { render, screen } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { Link, MemoryRouter, Route, Routes } from 'react-router';
import { describe, expect, it } from 'vitest';
import type { Eu } from './api';
import { aceso, Casca } from './Casca';

const EU: Eu = {
  id: 1, nome: 'Ana Souza', primeiro_nome: 'Ana', perfil: 'Supervisor', papel: 'supervisor',
  cliente: false, avisos_nao_lidos: 3, csrf: 'tok', versao: 'v1',
  links: { inicio: '/', avisos: '/avisos', trocar_senha: '/trocar-senha', seguranca: '/seguranca', sair: '/logout' },
  menu: [
    { titulo: 'Hoje', fixo: true, aberto: true, itens: [
      { endpoint: 'core.inicio', rotulo: 'Início', icone: 'bi-house-door', url: '/' }] },
    { titulo: 'Operação', fixo: false, aberto: true, itens: [
      { endpoint: 'chamados.index', rotulo: 'Chamados', icone: 'bi-tools', url: '/chamados/' }] },
  ],
};

function montar() {
  return render(
    <MemoryRouter><Casca eu={EU}><h1>Olá, {EU.primeiro_nome}</h1></Casca></MemoryRouter>,
  );
}

describe('Casca', () => {
  it('mostra o menu do servidor, o sino e a pessoa', () => {
    montar();
    expect(screen.getByRole('navigation', { name: 'Módulos' })).toHaveTextContent('Chamados');
    expect(screen.getByRole('link', { name: 'Avisos: 3 não lido(s)' })).toHaveAttribute('href', '/avisos');
    expect(screen.getByRole('heading', { name: 'Olá, Ana' })).toBeInTheDocument();
  });

  it('a gaveta do celular abre e fecha (botão e Esc)', async () => {
    const u = userEvent.setup();
    montar();
    const botao = screen.getByRole('button', { name: 'Menu' });
    await u.click(botao);
    expect(document.body).toHaveClass('fc-menu-aberto');
    expect(botao).toHaveAttribute('aria-expanded', 'true');
    await u.keyboard('{Escape}');
    expect(document.body).not.toHaveClass('fc-menu-aberto');
    expect(botao).toHaveFocus();
  });

  it('o menu, a marca, o sino e a conta trocam de tela sem recarregar', async () => {
    const eu: Eu = { ...EU,
      links: { inicio: '/novo/', avisos: '/novo/avisos', trocar_senha: '/novo/trocar-senha',
        seguranca: '/novo/conta/seguranca', sair: '/logout' },
      menu: [{ titulo: 'Operação', fixo: false, aberto: true, itens: [
        { endpoint: 'chamados.index', rotulo: 'Chamados', icone: 'bi-tools', url: '/novo/chamados/' },
        { endpoint: 'cadastros.qr', rotulo: 'Só no servidor', icone: 'bi-qr-code', url: '/q/abc' }] }] };
    const u = userEvent.setup();
    render(
      <MemoryRouter initialEntries={['/']}>
        <Casca eu={eu}>
          <Routes>
            <Route path="/" element={<h1>Início</h1>} />
            <Route path="/avisos" element={<h1>Os avisos</h1>} />
            <Route path="/chamados/" element={<h1>Os chamados</h1>} />
            <Route path="/trocar-senha" element={<h1>A senha</h1>} />
          </Routes>
        </Casca>
      </MemoryRouter>);
    await u.click(screen.getByRole('link', { name: 'Avisos: 3 não lido(s)' }));
    expect(screen.getByRole('heading', { name: 'Os avisos' })).toBeInTheDocument();
    await u.click(screen.getByRole('link', { name: 'Chamados' }));
    expect(screen.getByRole('heading', { name: 'Os chamados' })).toBeInTheDocument();
    await u.click(screen.getByRole('button', { name: /Ana/ }));
    expect(document.querySelector('.fc-usuario .dropdown-menu')).toHaveClass('show');
    await u.click(screen.getByRole('link', { name: /Trocar senha/ }));
    expect(screen.getByRole('heading', { name: 'A senha' })).toBeInTheDocument();
    expect(document.querySelector('.fc-usuario .dropdown-menu')).not.toHaveClass('show');
    await u.click(document.querySelector<HTMLElement>('.fc-barra-marca')!);
    expect(screen.getByRole('heading', { name: 'Início' })).toBeInTheDocument();
    // O que é do servidor continua um link comum (o navegador abre a página).
    expect(screen.getByRole('link', { name: 'Só no servidor' })).toHaveAttribute('href', '/q/abc');
  });

  it('acende o item e abre o grupo com a regra do servidor, também dentro de uma tela', async () => {
    const eu: Eu = { ...EU,
      telas: [['^/chamados/novo/?$', 'chamados.novo'], ['^/chamados/\\d+/?$', 'chamados.ver'],
        ['^/materiais/locais/\\d+/?$', 'materiais.local'], ['^/novo\\-contrato/?$', 'montagem.inicio'],
        ['^/chamados/?$', 'chamados.index'], ['^/?$', 'core.inicio']],
      menu: [
        { titulo: 'Hoje', fixo: true, aberto: true, sempre_aberto: true, aberto_em: [], aberto_fora_de: null, itens: [
          { endpoint: 'core.inicio', rotulo: 'Início', icone: 'bi-house-door', url: '/novo/', acende_em: ['=core.inicio'] }] },
        { titulo: 'Operação', fixo: false, aberto: true, sempre_aberto: false, aberto_em: [],
          aberto_fora_de: ['cadastros.', 'montagem.'], itens: [
            { endpoint: 'chamados.index', rotulo: 'Chamados', icone: 'bi-tools', url: '/novo/chamados/', acende_em: ['chamados.'] }] },
        { titulo: 'Recursos', fixo: false, aberto: false, sempre_aberto: false, aberto_em: ['materiais.'],
          aberto_fora_de: null, itens: [
            { endpoint: 'materiais.catalogo', rotulo: 'Materiais e estoque', icone: 'bi-box-seam', url: '/novo/materiais/', acende_em: ['materiais.'] }] },
        { titulo: 'Administração', fixo: false, aberto: true, sempre_aberto: true, aberto_em: [], aberto_fora_de: null, itens: [
          { endpoint: 'telas.armazenamento', rotulo: 'Armazenamento', icone: 'bi-hdd-stack', url: '/novo/admin/armazenamento', acende_em: ['=telas.armazenamento'] }] },
      ] };
    const u = userEvent.setup();
    render(
      <MemoryRouter initialEntries={['/chamados/7']}>
        <Casca eu={eu}>
          <Link to="/materiais/locais/3">ir aos materiais</Link>
          <Link to="/novo-contrato">ir ao contrato</Link>
          <Link to="/admin/armazenamento">ir ao armazenamento</Link>
        </Casca>
      </MemoryRouter>);
    const acesos = () => [...document.querySelectorAll('.fc-lat-item.ativo')].map((e) => e.textContent);
    const grupo = (titulo: string) => screen.getByText(titulo).closest('details')!;
    // Dentro do chamado 7: "Chamados" aceso, a Operação aberta, os Recursos fechados.
    expect(acesos()).toEqual(['Chamados']);
    expect(screen.getByRole('link', { name: 'Chamados' })).toHaveAttribute('aria-current', 'page');
    expect(grupo('Operação').open).toBe(true);
    expect(grupo('Recursos').open).toBe(false);
    await u.click(screen.getByRole('link', { name: 'ir aos materiais' }));
    expect(acesos()).toEqual(['Materiais e estoque']);
    expect(grupo('Recursos').open).toBe(true);
    await u.click(screen.getByRole('link', { name: 'ir ao contrato' }));
    expect(acesos()).toEqual([]);
    expect(grupo('Operação').open).toBe(false);
    expect(grupo('Recursos').open).toBe(false);
    // Endereço só das telas novas (sem tela antiga): o item do endereço exato.
    await u.click(screen.getByRole('link', { name: 'ir ao armazenamento' }));
    expect(acesos()).toEqual(['Armazenamento']);
  });

  it('a regra de acender é a do servidor', () => {
    expect(aceso(['chamados.'], 'chamados.ver')).toBe(true);
    expect(aceso(['=cadastros.inicio', '=cadastros.local'], 'cadastros.local')).toBe(true);
    expect(aceso(['=cadastros.inicio'], 'cadastros.empresas')).toBe(false);
    expect(aceso(['montagem.', '-montagem.convites'], 'montagem.estrutura')).toBe(true);
    expect(aceso(['montagem.', '-montagem.convites'], 'montagem.convites')).toBe(false);
    expect(aceso([], 'chamados.ver')).toBe(false);
  });

  it('sair é um envio com o CSRF (nunca um link)', () => {
    montar();
    const form = screen.getByRole('button', { name: /Sair/ }).closest('form')!;
    expect(form).toHaveAttribute('method', 'post');
    expect(form.querySelector('input[name="csrf_token"]')).toHaveValue('tok');
  });
  it('no "Ver como", a senha e a segurança da pessoa saem do menu da conta; o sair fica', async () => {
    const u = userEvent.setup();
    render(
      <MemoryRouter>
        <Casca eu={{ ...EU, ver_como: { pessoa: 'Ana Souza', perfil: 'Supervisor', admin: 'Administrador',
          agir: false, desde: '26/12/2026 às 15:10', sair: '/api/v1/ver-como/sair' } }}><h1>Início</h1></Casca>
      </MemoryRouter>);
    await u.click(screen.getByRole('button', { name: /Ana/ }));
    expect(screen.queryByRole('link', { name: /Trocar senha/ })).toBeNull();
    expect(screen.queryByRole('link', { name: /Segurança da conta/ })).toBeNull();
    expect(screen.getByRole('button', { name: /Sair/ })).toBeInTheDocument();
  });
});
