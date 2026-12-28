"""Endurecimento do núcleo: login, cookies, cabeçalhos, links e telas.

* o login responde IGUAL (mensagem, status e trabalho de hash) para e-mail
  inexistente, senha errada e conta bloqueada;
* o limite de login é por IP + e-mail: um IP insistindo (o proxy, o 4G, o
  Wi-Fi do posto) não trava o login de todo mundo;
* o cookie "Manter conectado" tem as travas do cookie de sessão;
* HSTS e Permissions-Policy;
* link de aviso só leva a caminho interno; o wrapper do fetch não manda o
  token CSRF para outro site;
* o nome da pessoa chega à tela de Pessoas como dado (JSON), nunca como
  marcação nem JavaScript;
* o base.html (a moldura das páginas que ficaram no servidor) liga os
  tooltips e mostra o recado "fc-aviso"; o menu mostra a cada um só os
  módulos que ele abre — o mesmo na casca das telas (``/api/v1/eu``).
"""
import json
import os
import re
import shutil
import subprocess

import pytest

from tests import fabrica
from tests.conftest import ADMIN_EMAIL, TEST_ADMIN_PASSWORD
from tests.test_nucleo import _entrar, _pessoa

RAIZ = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


def _recado(r):
    """O texto do alerta da tela de login."""
    m = re.search(r'<div class="alert[^"]*"[^>]*>\s*(.*?)\s*</div>', r.get_data(as_text=True), re.S)
    return m.group(1) if m else None


# ── Login: a mesma resposta para todos os casos ───────────────────────────

def test_conta_bloqueada_responde_igual_a_email_inexistente(app_module):
    with app_module.app.app_context():
        _pessoa(app_module, 'igual.bloqueio@trino.com')
    for _ in range(5):
        _entrar(app_module, 'igual.bloqueio@trino.com', 'errada')
    _, bloqueada_senha_certa = _entrar(app_module, 'igual.bloqueio@trino.com')
    _, bloqueada_senha_errada = _entrar(app_module, 'igual.bloqueio@trino.com', 'errada')
    _, inexistente = _entrar(app_module, 'ninguem.aqui@trino.com', 'qualquer')
    assert (bloqueada_senha_certa.status_code == bloqueada_senha_errada.status_code
            == inexistente.status_code == 401)
    assert (_recado(bloqueada_senha_certa) == _recado(bloqueada_senha_errada)
            == _recado(inexistente))
    assert 'bloqueada' not in _recado(inexistente)


def test_email_inexistente_tambem_confere_um_hash(app_module, monkeypatch):
    """Sem hash para e-mail inexistente a resposta saía ~50x mais rápida, e o
    tempo dizia quais e-mails existem."""
    from facilities.core import auth
    conferidos = []
    original = auth.check_password_hash

    def espiao(hash_, senha):
        conferidos.append(hash_)
        return original(hash_, senha)
    monkeypatch.setattr(auth, 'check_password_hash', espiao)
    _, r = _entrar(app_module, 'nao.existe.mesmo@trino.com', 'qualquer')
    assert r.status_code == 401
    assert len(conferidos) == 1
    with app_module.app.app_context():
        from app import User
        real = User.query.filter_by(email=ADMIN_EMAIL).one().password_hash
    # O hash de mentira é do MESMO algoritmo (e custo) das senhas reais.
    assert conferidos[0].split('$')[0] == real.split('$')[0]


def test_conta_bloqueada_tambem_confere_o_hash(app_module, monkeypatch):
    from facilities.core import auth
    with app_module.app.app_context():
        _pessoa(app_module, 'bloq.hash@trino.com')
    for _ in range(5):
        _entrar(app_module, 'bloq.hash@trino.com', 'errada')
    conferidos = []
    original = auth.check_password_hash
    monkeypatch.setattr(auth, 'check_password_hash',
                        lambda h, s: conferidos.append(h) or original(h, s))
    _entrar(app_module, 'bloq.hash@trino.com')
    assert len(conferidos) == 1


# ── Limite de login por IP + e-mail ───────────────────────────────────────

def test_chave_do_limite_e_ip_mais_email(app_module):
    from facilities.core.auth import _chave_do_login
    ctx = dict(method='POST', environ_base={'REMOTE_ADDR': '10.0.0.1'})
    with app_module.app.test_request_context('/login', data={'email': ' Ana@Trino.com '}, **ctx):
        ana = _chave_do_login()
    with app_module.app.test_request_context('/login', data={'email': 'bia@trino.com'}, **ctx):
        bia = _chave_do_login()
    assert ana == '10.0.0.1|ana@trino.com'
    assert ana != bia


def test_um_ip_insistindo_nao_trava_o_login_dos_outros(app_module, tmp_path, monkeypatch):
    """Todos atrás do mesmo proxy (mesmo REMOTE_ADDR): quem insiste com um
    e-mail recebe 429; quem chega com o seu e-mail e a senha certa entra."""
    from facilities import create_app
    from facilities.extensions import db, limiter
    monkeypatch.setenv('RATELIMIT_ENABLED', '1')
    monkeypatch.setenv('DATABASE_URL', f'sqlite:///{tmp_path / "limite.db"}')
    app = create_app({'WTF_CSRF_ENABLED': False, 'TESTING': True})
    try:
        with app.app_context():
            from facilities.core.models import User
            db.create_all()
            u = User(name='Encarregada', email='turno.certo@trino.com', role='encarregado')
            u.set_password('senha-certa-123')
            db.session.add(u)
            db.session.commit()
        c = app.test_client()
        proxy = {'REMOTE_ADDR': '10.0.0.1'}
        respostas = [c.post('/login', data={'email': 'chuta@trino.com', 'password': 'x'},
                            environ_base=proxy).status_code for _ in range(21)]
        assert respostas[:20] == [401] * 20 and respostas[20] == 429
        travado = c.post('/login', data={'email': 'chuta@trino.com', 'password': 'x'},
                         environ_base=proxy)
        assert travado.status_code == 429 and 'Espere um minuto' in travado.get_json()['error']
        certo = c.post('/login', data={'email': 'turno.certo@trino.com',
                                       'password': 'senha-certa-123'}, environ_base=proxy)
        assert certo.status_code == 302
        with app.app_context():
            db.engine.dispose()
    finally:
        # Devolve o limitador (singleton) desligado ao app da suíte.
        limiter.init_app(app_module.app)


# ── Cookies e cabeçalhos ──────────────────────────────────────────────────

def test_cookie_manter_conectado_tem_as_travas_do_cookie_de_sessao(app_module):
    cfg = app_module.app.config
    assert cfg['REMEMBER_COOKIE_SECURE'] == cfg['SESSION_COOKIE_SECURE']
    assert cfg['REMEMBER_COOKIE_SAMESITE'] == 'Lax'
    c = app_module.app.test_client()
    r = c.post('/login', data={'email': ADMIN_EMAIL, 'password': TEST_ADMIN_PASSWORD,
                               'lembrar': '1'})
    lembrar = [h for h in r.headers.getlist('Set-Cookie') if h.startswith('remember_token=')]
    assert lembrar and 'SameSite=Lax' in lembrar[0] and 'HttpOnly' in lembrar[0]


def test_permissions_policy_em_toda_resposta(client):
    r = client.get('/healthz')
    # 27/10/2026: a localização passa a valer para o próprio sistema (GPS na
    # leitura do QR); de fora (iframe de outro site), continua negada.
    assert r.headers['Permissions-Policy'] == 'camera=(self), microphone=(), geolocation=(self)'


def test_hsts_em_https_e_nao_em_http_de_desenvolvimento(client):
    assert 'Strict-Transport-Security' not in client.get('/healthz').headers
    r = client.get('/healthz', base_url='https://localhost')
    assert r.headers['Strict-Transport-Security'].startswith('max-age=')


def test_hsts_quando_o_cookie_e_secure_atras_do_proxy(app_module, client):
    """https terminado no proxy: o pedido chega em http, mas o cookie é Secure."""
    app_module.app.config['SESSION_COOKIE_SECURE'] = True
    try:
        assert 'Strict-Transport-Security' in client.get('/healthz').headers
    finally:
        app_module.app.config['SESSION_COOKIE_SECURE'] = False


# ── Links de aviso ────────────────────────────────────────────────────────

@pytest.mark.parametrize('link, destino', [
    ('//evil.com', '/novo/avisos'),
    ('/\\evil.com', '/novo/avisos'),
    ('/\t/evil.com', '/novo/avisos'),
    ('https://evil.com/x', '/novo/avisos'),
    ('chamados/1', '/novo/avisos'),
    ('/chamados/1', '/novo/chamados/1'),
    ('/passagem-de-turno/?client_id=3', '/novo/passagem-de-turno/?client_id=3'),
])
def test_aviso_so_leva_a_caminho_interno(app_module, auth_client, link, destino):
    with app_module.app.app_context():
        from app import User, db
        from facilities.core.models import Notification
        uid = User.query.filter_by(email=ADMIN_EMAIL).one().id
        n = Notification(user_id=uid, title='Teste', message='m', link=link, status='unread')
        db.session.add(n)
        db.session.commit()
        nid = n.id
    # A tela vai para o ``destino`` da resposta: sempre um caminho do sistema.
    assert fabrica.enviar(auth_client, f'/api/v1/avisos/{nid}/abrir') == {
        'recados': [], 'destino': destino}


# ── O nome da pessoa na tela de Pessoas ───────────────────────────────────

def test_nome_da_pessoa_chega_a_tela_como_dado(app_module, auth_client):
    """O nome com aspas e JavaScript é só texto. A tela de Pessoas (React) o
    recebe como dado, em JSON, igual ao que foi digitado, e monta ela mesma
    a pergunta do "Gerar senha temporária" (texto puro); o servidor não
    escreve mais o nome em HTML nem em atributo nenhum dessa tela."""
    nome = "x'+alert(document.cookie)+'"
    corpo = fabrica.enviar(auth_client, '/api/v1/admin/usuarios', {
        'name': nome, 'email': 'xss.nome@trino.com', 'role': 'encarregado'})
    assert corpo['senha']['texto'].startswith(f'Cadastro de {nome} criado.')
    r = auth_client.get('/api/v1/admin/usuarios')
    assert r.status_code == 200 and r.mimetype == 'application/json'
    assert r.headers['X-Content-Type-Options'] == 'nosniff'
    assert [p['nome'] for p in r.get_json()['pessoas']
            if p['email'] == 'xss.nome@trino.com'] == [nome]


# ── base.html ─────────────────────────────────────────────────────────────

def _pagina_do_servidor(c):
    """Uma página que ficou no servidor, com a moldura do ``base.html`` e o
    menu (``_menu.html``): a de erro. As telas do sistema são as de React."""
    r = c.get('/pagina-que-nao-existe', headers={'Accept': 'text/html'})
    assert r.status_code == 404 and r.mimetype == 'text/html'
    return r.get_data(as_text=True)


def _scripts_do_base(auth_client):
    # Fase 9A: o script do base.html foi para static/js/base.js (CSP).
    html = _pagina_do_servidor(auth_client)
    assert "js/base.js" in html and 'id="fc-aviso-js"' in html
    with open(os.path.join(RAIZ, 'facilities', 'static', 'js', 'base.js'),
              encoding='utf-8') as f:
        return html + f.read()


def test_base_liga_os_tooltips(auth_client):
    assert "bootstrap.Tooltip.getOrCreateInstance" in _scripts_do_base(auth_client)


def test_base_mostra_o_recado_fc_aviso_e_apaga(auth_client):
    html = _scripts_do_base(auth_client)
    assert 'id="fc-aviso-js"' in html
    assert "sessionStorage.getItem('fc-aviso')" in html
    assert "sessionStorage.removeItem('fc-aviso')" in html
    assert 'caixa.textContent = texto' in html          # texto puro, nunca HTML


def _wrapper_do_fetch(html):
    m = re.search(r'/\* CSRF: injeta X-CSRFToken.*?\n\}\)\(\);\n', html, re.S)
    assert m, 'o wrapper do fetch sumiu do base.js'
    return m.group(0)


@pytest.mark.skipif(not shutil.which('node'), reason='sem node para rodar o JS')
def test_wrapper_do_fetch_nao_manda_o_token_para_outro_site(auth_client):
    codigo = _wrapper_do_fetch(_scripts_do_base(auth_client))
    harness = '''
const enviados = [];
globalThis.location = new URL('https://app.com/passagem-de-turno/');
globalThis.document = {querySelector: () => ({content: 'TOKEN'})};
globalThis.window = globalThis;
globalThis.fetch = (input, init) => { enviados.push(init && init.headers
  ? new Headers(init.headers).get('X-CSRFToken') : null); return Promise.resolve(); };
''' + codigo + '''
for (const u of ['/api/x', 'https://app.com/api/x', '//evil.com/x',
                 'https://app.com.evil.io/x', 'https://evil.com/x']) {
  window.fetch(u, {method: 'POST'});
}
console.log(JSON.stringify(enviados));
'''
    saida = subprocess.run(['node', '-e', harness], capture_output=True, text=True, timeout=30)
    assert saida.returncode == 0, saida.stderr
    assert json.loads(saida.stdout) == ['TOKEN', 'TOKEN', None, None, None]


def _nav_do_servidor(c):
    """O menu lateral das páginas que ficaram no servidor (``_menu.html``)."""
    return re.search(r'<nav class="fc-lat-nav".*?</nav>', _pagina_do_servidor(c), re.S).group(0)


def test_menu_lateral_agrupa_os_modulos_e_marca_o_aberto(app_module, auth_client):
    """O menu lateral (padrão do Trino Intelligence): grupos Hoje, Dia a dia,
    Recursos, Cadastros (pedido do dono, 19/10/2026) e Configuração; o módulo
    aberto marcado (e o grupo dele aberto). A casca das telas o recebe pelo
    ``/api/v1/eu``: os grupos, os itens e a regra que acende cada um."""
    from facilities.core.menu import montar
    from facilities.core.models import User
    eu = fabrica.ler(auth_client, '/api/v1/eu')
    menu = eu['menu']
    titulos = [g['titulo'] for g in menu]
    for grupo in ('Hoje', 'Dia a dia', 'Recursos', 'Cadastros', 'Configuração'):
        assert grupo in titulos, grupo
    itens = {i['rotulo']: i for g in menu for i in g['itens']}
    for modulo in ('Início', 'Painel', 'Demandas', 'Chamados', 'Passagem de turno',
                   'Rotina das operações', 'Materiais e estoque', 'Estrutura e QR das operações',
                   'Operações', 'Pessoas e acessos'):
        assert modulo in itens, modulo
    # O módulo aberto: a casca sabe de que tela é o endereço (``telas``) e
    # acende o item pela regra dele (``acende_em``), a de ``core/menu.py``.
    tela = next(t for expressao, t in eu['telas'] if re.search(expressao, '/chamados/'))
    assert tela == 'chamados.index'
    chamados = itens['Chamados']
    assert chamados['url'] == '/novo/chamados/' and chamados['icone'] == 'bi-tools'
    assert chamados['acende_em'] == ['chamados.']
    with app_module.app.test_request_context('/'):
        na_tela = montar(User.query.filter_by(email=ADMIN_EMAIL).one(), tela)
    assert [i['rotulo'] for g in na_tela for i in g['itens'] if i['ativo']] == ['Chamados']
    operacao = next(g for g in na_tela if g['titulo'] == 'Dia a dia')
    assert operacao['aberto'] and not operacao['fixo']
    assert [g['titulo'] for g in na_tela] == titulos
    # As páginas que ficaram no servidor desenham o mesmo menu (``_menu.html``).
    nav = _nav_do_servidor(auth_client)
    for grupo in ('Hoje', 'Dia a dia', 'Recursos', 'Cadastros', 'Configuração'):
        assert f'>{grupo}<' in nav
    assert re.findall(r'<span>([^<]+)</span>', nav) == [i['rotulo'] for g in menu
                                                        for i in g['itens']]
    assert re.search(r'<details class="fc-lat-grupo" open>\s*<summary[^>]*>Dia a dia', nav)


def test_menu_do_encarregado_so_mostra_o_que_ele_abre(app_module):
    with app_module.app.app_context():
        fabrica.pessoa(app_module, 'menu.enc@trino.com', 'encarregado', locais=['Shopping Centro'])
    c = fabrica.entrar(app_module, 'menu.enc@trino.com')
    rotulos = [i['rotulo'] for g in fabrica.ler(c, '/api/v1/eu')['menu'] for i in g['itens']]
    assert 'Chamados' in rotulos and 'Passagem de turno' in rotulos
    for escondido in ('Painel', 'Rotina das operações', 'Materiais e estoque',
                      'Estrutura e QR das operações', 'Pessoas e acessos'):
        assert escondido not in rotulos, escondido
    # O menu das páginas que ficaram no servidor: os mesmos itens.
    nav = _nav_do_servidor(c)
    assert re.findall(r'<span>([^<]+)</span>', nav) == rotulos


def _css():
    with open(os.path.join(RAIZ, 'facilities', 'static', 'css', 'app.css'), encoding='utf-8') as f:
        return f.read()


def _bloco_720(css):
    """As regras dos blocos @media (max-width: 720px), juntas."""
    blocos = re.findall(r'@media \(max-width: 720px\) \{(.*?)\n\}', css, re.S)
    return '\n'.join(blocos)


def test_css_menu_do_celular_vira_gaveta():
    """Abaixo de 992px o menu sai da tela e entra pela gaveta (botão "Menu")."""
    blocos = '\n'.join(re.findall(r'@media \(max-width: 991\.98px\) \{(.*?)\n\}', _css(), re.S))
    assert re.search(r'\.fc-lateral \{[^}]*transform: translateX\(-100%\)', blocos)
    assert '.fc-menu-aberto .fc-lateral { transform: none; }' in blocos
    assert re.search(r'\.fc-barra-menu, \.fc-barra-marca \{ display: inline-flex; \}', blocos)


def test_css_abas_dos_chamados_quebram_linha_no_celular():
    regra = re.search(r'\.ch-abas \{([^}]*)\}', _bloco_720(_css())).group(1)
    assert 'flex-wrap: wrap' in regra and 'overflow: visible' in regra
