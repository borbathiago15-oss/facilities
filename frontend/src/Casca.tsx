// A moldura de toda tela nova: o menu lateral (moldura preta, faixa de quatro
// cores) e a barra do topo — o mesmo desenho e as mesmas classes do site
// (facilities/templates/_menu.html). Quem vê cada item vem do servidor
// (facilities/core/menu.py), a mesma regra das telas antigas.
import { type AnchorHTMLAttributes, type ReactNode, useEffect, useMemo, useRef, useState } from 'react';
import { Link, useLocation } from 'react-router';
import type { Eu, ItemDoMenu } from './api';

const BASE = '/novo';

// Um link da casca (o menu, a marca, o sino, a conta). Tela nova: navega sem
// recarregar. Tela do servidor (antiga, arquivo, sair): abre normalmente.
function Elo({ url, children, ...resto }:
  { url: string; children: ReactNode } & Omit<AnchorHTMLAttributes<HTMLAnchorElement>, 'href'>) {
  if (url.startsWith(`${BASE}/`)) {
    return <Link to={url.slice(BASE.length)} {...resto}>{children}</Link>;
  }
  return <a href={url} {...resto}>{children}</a>;
}

function Item({ item, ativo }: { item: ItemDoMenu; ativo: boolean }) {
  return (
    <Elo className={`fc-lat-item${ativo ? ' ativo' : ''}`} url={item.url} aria-current={ativo ? 'page' : undefined}>
      <i className={`bi ${item.icone}`} aria-hidden="true"></i>
      <span>{item.rotulo}</span>
    </Elo>
  );
}

// A regra do servidor (core/menu.py, ``_aceso``): ``x.`` as telas que começam
// assim, ``=x`` só a tela ``x``, ``-x`` nunca na tela ``x``.
export function aceso(prefixos: string[], tela: string): boolean {
  if (prefixos.some((p) => p.startsWith('-') && tela === p.slice(1))) return false;
  return prefixos.some((p) => !p.startsWith('-')
    && (p.startsWith('=') ? tela === p.slice(1) : tela.startsWith(p)));
}

export function Casca({ eu, children }: { eu: Eu; children: ReactNode }) {
  const [aberto, setAberto] = useState(false);
  const local = useLocation();
  const botao = useRef<HTMLButtonElement>(null);
  const lateral = useRef<HTMLElement>(null);
  const aqui = BASE + (local.pathname === '/' ? '/' : local.pathname);
  // Em que tela estamos (o endpoint da tela antiga de mesmo endereço): com
  // ela, o menu acende o item e abre o grupo como nas telas antigas — também
  // dentro de um chamado, de um local, de um turno. Sem ela (endereço só das
  // telas novas), acende o item deste endereço exato.
  const expressoes = useMemo(
    () => (eu.telas ?? []).map(([e, tela]) => [new RegExp(e), tela] as const), [eu.telas]);
  const tela = useMemo(
    () => expressoes.find(([e]) => e.test(local.pathname))?.[1] ?? '', [expressoes, local.pathname]);

  // A gaveta do celular: a classe no <body> é a mesma do site (app.css).
  useEffect(() => {
    document.body.classList.toggle('fc-menu-aberto', aberto);
    if (aberto) {
      lateral.current?.querySelector<HTMLElement>('.fc-lat-item.ativo, .fc-lat-item')?.focus();
    }
  }, [aberto]);

  useEffect(() => {
    if (!aberto) return;
    const tecla = (ev: KeyboardEvent) => {
      if (ev.key === 'Escape') {
        setAberto(false);
        botao.current?.focus();
      }
    };
    document.addEventListener('keydown', tecla);
    return () => document.removeEventListener('keydown', tecla);
  }, [aberto]);

  useEffect(() => setAberto(false), [local.pathname]);

  const marca = eu.cliente ? 'Portal do cliente' : 'Grupo Trino';
  const avisos = eu.avisos_nao_lidos;

  return (
    <>
      <a className="fc-pular" href="#conteudo">Pular para o conteúdo</a>
      <aside className="fc-lateral" id="fc-lateral" aria-label="Menu do sistema" ref={lateral}
        onClick={(ev) => {
          if ((ev.target as HTMLElement).closest('.fc-lat-item')) setAberto(false);
        }}>
        <Elo className="fc-lat-marca" url={eu.links.inicio}>
          <img src="/static/pwa/icone-192.png" alt="" width={36} height={36} />
          <span><b>Trino</b> Facilities<small>{marca}</small></span>
        </Elo>
        <nav className="fc-lat-nav" aria-label="Módulos">
          {eu.menu.map((g, n) => {
            const itens = g.itens.map((i) => (
              <Item key={i.endpoint} item={i}
                ativo={tela ? aceso(i.acende_em ?? [`=${i.endpoint}`], tela) : i.url === aqui} />
            ));
            if (g.fixo) {
              return (
                <div className="fc-lat-grupo-fixo" key={n}>
                  {g.titulo && <span className="fc-lat-titulo">{g.titulo}</span>}
                  {itens}
                </div>
              );
            }
            return (
              <details className="fc-lat-grupo" key={n} open={grupoAberto(g, tela)}>
                <summary className="fc-lat-titulo">{g.titulo}</summary>
                {itens}
              </details>
            );
          })}
        </nav>
        <div className="fc-lat-rodape">O posto em ordem, todo dia.</div>
      </aside>
      <div className="fc-lat-fundo" hidden={!aberto} onClick={() => setAberto(false)}></div>

      <header className="fc-barra">
        <button className="fc-barra-menu" type="button" ref={botao} aria-controls="fc-lateral" aria-label="Menu"
          aria-expanded={aberto} onClick={() => setAberto(!aberto)}>
          <i className="bi bi-list" aria-hidden="true"></i><span>Menu</span>
        </button>
        <Elo className="fc-barra-marca" url={eu.links.inicio}>
          <img src="/static/pwa/icone-192.png" alt="" width={28} height={28} />
          <span>Trino Facilities</span>
        </Elo>
        <div className="fc-direita">
          <Elo className="fc-sino" url={eu.links.avisos}
            aria-label={avisos ? `Avisos: ${avisos} não lido(s)` : 'Avisos'}>
            <i className="bi bi-bell" aria-hidden="true"></i>
            {avisos > 0 && <span className="n">{avisos < 100 ? avisos : '99+'}</span>}
          </Elo>
          <Usuario eu={eu} />
        </div>
      </header>

      <main className="fc-conteudo" id="conteudo">{children}</main>
    </>
  );
}

// O grupo aberto ou fechado nesta tela: a regra do servidor (core/menu.py).
function grupoAberto(g: Eu['menu'][number], tela: string): boolean {
  if (!tela || g.sempre_aberto === undefined) return g.aberto;
  if (g.sempre_aberto) return true;
  return g.aberto_fora_de ? !aceso(g.aberto_fora_de, tela) : aceso(g.aberto_em ?? [], tela);
}

function Usuario({ eu }: { eu: Eu }) {
  const [aberto, setAberto] = useState(false);
  return (
    <div className="dropdown fc-usuario">
      <button className="dropdown-toggle" type="button" aria-expanded={aberto}
        onClick={() => setAberto(!aberto)}>
        <span className="fc-avatar" aria-hidden="true">{eu.nome.slice(0, 1).toUpperCase()}</span>
        <span className="d-none d-sm-inline">{eu.primeiro_nome}</span>
      </button>
      {/* ``data-bs-popper``: sem o JavaScript do Bootstrap (que nas telas
          antigas alinha o menu), é este atributo que faz o ``dropdown-menu-end``
          valer — o menu abre para dentro da tela, não cortado na borda. */}
      <ul className={`dropdown-menu dropdown-menu-end${aberto ? ' show' : ''}`} data-bs-popper="static"
        onClick={(ev) => {
          // Trocar de tela sem recarregar: o menu da pessoa fecha.
          if ((ev.target as HTMLElement).closest('a')) setAberto(false);
        }}>
        <li><span className="dropdown-item-text small text-muted">{eu.nome}<br />{eu.perfil}</span></li>
        <li><hr className="dropdown-divider" /></li>
        {/* No "Ver como" a senha e a segunda etapa são da pessoa: não aparecem
            nem mudam por aqui (o servidor recusa; core/ver_como.py). */}
        {!eu.ver_como && <>
          <li><Elo className="dropdown-item" url={eu.links.trocar_senha}><i className="bi bi-key"></i> Trocar senha</Elo></li>
          <li><Elo className="dropdown-item" url={eu.links.seguranca}><i className="bi bi-shield-lock"></i> Segurança da conta</Elo></li>
          <li><hr className="dropdown-divider" /></li>
        </>}
        <li>
          <form method="post" action={eu.links.sair} className="m-0">
            <input type="hidden" name="csrf_token" value={eu.csrf} />
            <button className="dropdown-item" type="submit"><i className="bi bi-box-arrow-right"></i> Sair</button>
          </form>
        </li>
      </ul>
    </div>
  );
}
