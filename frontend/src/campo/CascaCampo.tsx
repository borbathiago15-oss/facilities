// A moldura do aplicativo de campo: topo curto, o selo "Sem sinal", a pessoa,
// a faixa do pedido de presença e a navegação embaixo, ao alcance do polegar.
// As mesmas classes da tela antiga (campo/base_app.html).
import { type ComponentProps, type ReactNode, useEffect, useState } from 'react';
import { Link, useLocation } from 'react-router';
import { chamar, type Eu } from '../api';
import { copiaDeOutroDia, quandoDaCopia, useCopiaEmUso } from '../copia';
import { useComSinal } from '../sinal';
import { sincronizarOperador, useOperador } from './operador';
import { Presenca } from './Presenca';

type Links = { ler_qr: string; site: string; instalar: string; passagem: string | null; chamados: string | null };

/** Um endereço do servidor: o das telas novas (``/novo/...``) abre sem
 * recarregar a página; o das telas de sempre, como link comum. */
export function Destino({ href, ...resto }: { href: string } & Omit<ComponentProps<'a'>, 'href'>) {
  if (href.startsWith('/novo/')) return <Link to={href.slice('/novo'.length)} {...resto} />;
  return <a href={href} {...resto} />;
}

/** O endereço da Passagem a partir do aplicativo: leva a OPERAÇÃO que está
 * aberta no app (``/app/turno?local=5``) como a operação da passagem. Sem
 * isto a passagem abria na primeira da lista, e não na que a pessoa estava
 * usando (teste 360-3). Sem ela no endereço, o servidor escolhe a operação
 * da chegada de hoje. */
export function passagemDoLocal(href: string, busca: string): string {
  const local = new URLSearchParams(busca).get('local') || '';
  if (!/^\d+$/.test(local) || /[?&]client_id=/.test(href)) return href;
  return href + (href.includes('?') ? '&' : '?') + 'client_id=' + local;
}

export function CascaCampo({ eu, links, children }: { eu: Eu; links: Links | null; children: ReactNode }) {
  const comSinal = useComSinal();
  const copia = useCopiaEmUso();
  const [menu, setMenu] = useState(false);
  const local = useLocation();

  // O corpo com a cara de app (a tela antiga usa a mesma classe).
  useEffect(() => {
    document.body.classList.remove('fc-com-menu');
    document.body.classList.add('fc-app');
    return () => {
      document.body.classList.remove('fc-app');
      document.body.classList.add('fc-com-menu');
    };
  }, []);

  // Celular compartilhado: a troca feita sem sinal é registrada assim que ele
  // volta, e a lista de nomes fica guardada no aparelho para trocar sem sinal.
  const conta = eu.id;
  const operador = useOperador(conta);
  useEffect(() => {
    if (!comSinal || !conta) return;
    void sincronizarOperador(conta);
    chamar('/campo/operadores').catch(() => {});
  }, [comSinal, conta]);

  const noOperador = /^\/app\/operador\/?$/.test(local.pathname);
  const noInicio = local.pathname === '/app' || local.pathname === '/app/';
  const noLeitor = /^\/app\/ler-qr\/?$/.test(local.pathname);

  return (
    <>
      {/* ``flex-wrap``: no celular estreito (360 px) a marca, o "Sem sinal" e
          o nome da pessoa quebram de linha em vez de sair da tela. */}
      <header className="fc-app-topo flex-wrap">
        <Link className="fc-marca" to="/app">
          <img src="/static/pwa/icone-192.png" alt="" />
          <span>Facilities <small>Campo</small></span>
        </Link>
        {!comSinal && (
          <span className="fc-app-rede" role="status"><i className="bi bi-wifi-off" aria-hidden="true"></i> Sem sinal</span>
        )}
        <div className="dropdown ms-auto mw-100">
          <button className="fc-app-pessoa dropdown-toggle mw-100 text-truncate" type="button" aria-expanded={menu}
            onClick={() => setMenu(!menu)}>
            <i className="bi bi-person-circle" aria-hidden="true"></i> {eu.primeiro_nome}
          </button>
          {/* Sem o JS do Bootstrap (Popper), ``data-bs-popper`` faz o CSS dele
              alinhar o menu à direita do botão — sem ele, no celular, o menu
              saía da tela pela direita e o "Sair" ficava fora de alcance. */}
          <ul className={`dropdown-menu dropdown-menu-end${menu ? ' show' : ''}`} data-bs-popper="static">
            <li><span className="dropdown-item-text small text-muted">{eu.nome}<br />{eu.perfil}</span></li>
            <li><hr className="dropdown-divider" /></li>
            {links && <li><a className="dropdown-item" href={links.site}><i className="bi bi-display"></i> Abrir o site</a></li>}
            {links && <li><a className="dropdown-item" href={links.instalar}><i className="bi bi-phone"></i> Instalar no celular</a></li>}
            {/* No "Ver como" a senha é da pessoa: não aparece nem muda por aqui. */}
            {!eu.ver_como && <li><a className="dropdown-item" href={eu.links.trocar_senha}><i className="bi bi-key"></i> Trocar senha</a></li>}
            <li><hr className="dropdown-divider" /></li>
            <li>
              <form method="post" action={eu.links.sair} className="m-0">
                <input type="hidden" name="csrf_token" value={eu.csrf} />
                <button className="dropdown-item" type="submit"><i className="bi bi-arrow-left-right"></i> Sair / trocar de pessoa</button>
              </form>
            </li>
          </ul>
        </div>
      </header>

      <main className="fc-conteudo" id="conteudo">
        {copia !== null && (
          <div className="alert alert-warning py-2 small" role="status" data-testid="aviso-de-copia">
            Sem sinal: esta é a cópia guardada neste aparelho {quandoDaCopia(copia)}.
            {/* A cópia de outro dia NÃO é a de hoje: a tela diz, para ninguém
                fazer a rota de ontem achando que é a de hoje. */}
            {copiaDeOutroDia(copia) && <b data-testid="copia-de-outro-dia"> Estes dados não são de hoje: com sinal, a tela se atualiza.</b>}
            {' '}O que você fizer fica guardado no aparelho e sobe sozinho quando o sinal voltar.
          </div>
        )}
        {/* Sempre à vista: quem está operando o aparelho e como trocar. */}
        {!noOperador && (
          <div className="d-flex align-items-center gap-2 border rounded bg-white px-2 py-1 mb-2 small" data-testid="quem-opera">
            <i className="bi bi-person-badge" aria-hidden="true"></i>
            <span className="text-break flex-grow-1">
              Operando: <b>{operador ? operador.nome : eu.nome}</b>
              {operador?.rota ? `, na rota ${operador.rota}` : ''}
              {operador ? '' : ' (a conta deste aparelho)'}
            </span>
            <Link className="btn btn-outline-primary btn-sm fw-semibold" to="/app/operador">Trocar</Link>
          </div>
        )}
        {children}
      </main>

      <Presenca conta={conta} />
      <nav className="fc-app-nav" aria-label="Aplicativo de campo">
        <Link to="/app" className={noInicio ? 'ativo' : undefined} aria-current={noInicio ? 'page' : undefined}>
          <i className="bi bi-house" aria-hidden="true"></i><span>Início</span>
        </Link>
        {links && (
          <Destino href={links.ler_qr} className={noLeitor ? 'ativo' : undefined} aria-current={noLeitor ? 'page' : undefined}>
            <i className="bi bi-qr-code-scan" aria-hidden="true"></i><span>Ler QR</span>
          </Destino>
        )}
        {links?.passagem && <a href={passagemDoLocal(links.passagem, local.search)}><i className="bi bi-journal-check" aria-hidden="true"></i><span>Passagem</span></a>}
        {links?.chamados && <a href={links.chamados}><i className="bi bi-tools" aria-hidden="true"></i><span>Chamados</span></a>}
      </nav>
    </>
  );
}
