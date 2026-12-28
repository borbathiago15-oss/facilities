"""As telas novas (React, ``frontend/``) e a API delas (``/api/v1``).

* ``/novo/`` pede login como o resto do site e entrega a casca compilada,
  sem script inline (a CSP não muda);
* sem a compilação no servidor, um aviso claro (503), nunca uma página quebrada;
* ``/api/v1`` responde JSON — inclusive nas travas (senha a trocar,
  sessão vencida), que no site redirecionam;
* o menu da API é o mesmo das páginas que ficaram no servidor
  (``core/menu.py``, desenhado pelo ``_menu.html``) e não leva e-mail nem
  dado de mais ninguém.
"""
import re

import pytest

from facilities import telas
from tests import fabrica

MANIFESTO = {'src/main.tsx': {'file': 'assets/main-abc123.js', 'css': ['assets/main-abc123.css'],
                              'isEntry': True}}


@pytest.fixture()
def compilado(monkeypatch):
    monkeypatch.setattr(telas, '_manifesto', lambda: MANIFESTO)


def test_casca_pede_login(client, compilado):
    r = client.get('/novo/')
    assert r.status_code == 302 and '/login' in r.headers['Location']


def test_casca_entrega_o_react_sem_script_inline(auth_client, compilado):
    for caminho in ('/novo/', '/novo/qualquer/tela/123'):
        r = auth_client.get(caminho)
        html = r.get_data(as_text=True)
        assert r.status_code == 200
        assert '<script type="module" src="/static/app/assets/main-abc123.js"></script>' in html
        assert '/static/app/assets/main-abc123.css' in html
        assert '/static/css/app.css' in html            # a mesma marca do site
        assert "script-src 'self'" in r.headers['Content-Security-Policy']
        # Só scripts do próprio site, nenhum embutido: a entrada e os de
        # sempre do aplicativo (a fila sem internet e a redução das fotos).
        scripts = re.findall(r'<script\b[^>]*>', html)
        assert scripts == ['<script src="/static/js/fila-offline.js" defer>',
                           '<script src="/static/js/foto-leve.js" defer>',
                           '<script type="module" src="/static/app/assets/main-abc123.js">']
        assert re.findall(r'<script\b[^>]*>([^<]+)</script>', html) == []
        assert '<meta name="usuario-id"' in html          # o dono dos envios guardados
        assert r.headers['Cache-Control'] == 'no-store'


def test_sem_compilacao_avisa_em_portugues(auth_client, monkeypatch):
    monkeypatch.setattr(telas, '_manifesto', lambda: None)
    r = auth_client.get('/novo/')
    assert r.status_code == 503
    assert 'não foram compiladas' in r.get_data(as_text=True)


def test_eu_sem_login_e_401_em_json(client):
    r = client.get('/api/v1/eu')
    assert r.status_code == 401 and r.is_json


def test_eu_traz_pessoa_menu_e_csrf(app_module):
    with app_module.app.app_context():
        fabrica.pessoa(app_module, 'telas.sup@trino.com', papel='supervisor',
                       nome='Bruna Lima', locais=[fabrica.CONTRATOS_SEMEADOS[0]])
    c = fabrica.entrar(app_module, 'telas.sup@trino.com')
    r = c.get('/api/v1/eu')
    d = r.get_json()
    assert r.status_code == 200 and r.headers['Cache-Control'] == 'no-store'
    assert d['nome'] == 'Bruna Lima' and d['primeiro_nome'] == 'Bruna'
    assert d['papel'] == 'supervisor' and d['cliente'] is False and d['csrf']
    rotulos = [i['rotulo'] for g in d['menu'] for i in g['itens']]
    assert 'Rotina das operações' in rotulos and 'Pessoas e acessos' not in rotulos
    assert '@' not in r.get_data(as_text=True)           # nenhum e-mail sai daqui
    # O menu, item por item (o que este perfil vê, na ordem da tela) — e cada
    # um leva à tela nova.
    itens = [(i['url'], i['rotulo']) for g in d['menu'] for i in g['itens']]
    assert itens == [
        ('/novo/', 'Início'), ('/novo/painel', 'Painel'), ('/novo/relatorios/', 'Relatórios'),
        ('/novo/demandas/', 'Demandas'), ('/novo/cobrancas/', 'Cobranças do cliente'),
        ('/novo/chamados/', 'Chamados'), ('/novo/passagem-de-turno/', 'Passagem de turno'),
        ('/novo/rotas/', 'Rotina das operações'), ('/novo/materiais/', 'Materiais e estoque'),
        ('/novo/app', 'Aplicativo de campo')]
    # O mesmo menu das páginas que ficaram no servidor (a tela antiga do
    # Início agora só redireciona; a de erro ainda desenha o ``_menu.html``).
    assert c.get('/').status_code == 302
    r = c.get('/pagina-que-nao-existe', headers={'Accept': 'text/html'})
    assert r.status_code == 404 and r.mimetype == 'text/html'
    desenhados = re.findall(r'<a class="fc-lat-item[^"]*" href="([^"]*)"[^>]*>\s*'
                            r'<i[^>]*></i><span>([^<]*)</span>', r.get_data(as_text=True))
    assert desenhados == itens


def test_api_com_senha_a_trocar_responde_json(app_module):
    """A trava da senha a trocar, na API, é JSON (403 com o destino) — no site
    é redirecionamento. O ``/api/v1/eu`` abre: a tela nova de trocar a senha
    precisa dele para se desenhar (a antiga era montada pelo servidor). Ele só
    traz o que é da própria pessoa.
    """
    with app_module.app.app_context():
        fabrica.pessoa(app_module, 'telas.troca@trino.com', must_change_password=True,
                       nome='Caio Reis')
    c = fabrica.entrar(app_module, 'telas.troca@trino.com')
    r = c.get('/api/v1/eu')
    assert r.status_code == 200 and r.is_json
    d = r.get_json()
    assert d['nome'] == 'Caio Reis' and d['links']['trocar_senha'] == '/novo/trocar-senha'
    assert '@' not in r.get_data(as_text=True)
    # O resto da API continua fechado, em JSON, dizendo para onde ir.
    for api in ('/api/v1/inicio', '/api/v1/avisos', '/api/v1/chamados/'):
        r = c.get(api)
        assert r.status_code == 403 and r.is_json, api
        assert r.get_json() == {'error': 'Troque a sua senha antes de continuar.',
                                'destino': '/novo/trocar-senha'}, api
    r = c.post('/api/v1/avisos/ler-todos', json={})
    assert r.status_code == 403 and r.is_json and 'Troque a sua senha' in r.get_json()['error']
    # E as páginas levam à tela da troca.
    r = c.get('/novo/')
    assert r.status_code == 302 and r.headers['Location'] == '/novo/trocar-senha'


def test_rota_inexistente_da_api_e_404_em_json(auth_client):
    r = auth_client.get('/api/v1/nao-existe')
    assert r.status_code == 404 and r.is_json


def test_envio_sem_csrf_e_recusado(app_module, auth_client):
    app_module.app.config['WTF_CSRF_ENABLED'] = True
    try:
        r = auth_client.post('/api/v1/qualquer', json={})
        assert r.status_code == 400 and r.is_json and 'Recarregue' in r.get_json()['error']
    finally:
        app_module.app.config['WTF_CSRF_ENABLED'] = False


# ── "Ver como": a faixa não some na tela sem acesso (27/12/2026) ───────────

PAGINA = {'Accept': 'text/html'}


def test_faixa_do_ver_como_fica_na_pagina_de_erro_e_diz_quem_nao_tem_acesso(app_module,
                                                                           auth_client, compilado):
    """A página de erro é do servidor (Jinja), e a faixa do modo só existia no
    React: na tela a que a pessoa vista não tem acesso, a faixa sumia. Agora
    ela fica, diz que a PESSOA não tem acesso e traz a saída."""
    with app_module.app.app_context():
        sup = fabrica.pessoa(app_module, 'vc.faixa.sup@trino.com', 'supervisor',
                             nome='Sílvia Supervisora', locais=['Shopping Centro'])
        outra = fabrica.local('Hospital Norte').id
    # A equipe de uma operação que não é dela: a tela recusa com a página 403.
    tela_do_admin = f'/novo/equipes/locais/{outra}'
    # Fora do modo, a página de erro não tem faixa — nem para a própria
    # supervisora, quando abre uma tela que não é dela.
    dela = fabrica.entrar(app_module, 'vc.faixa.sup@trino.com')
    r = dela.get(tela_do_admin, headers=PAGINA)
    html = r.get_data(as_text=True)
    assert r.status_code == 403 and 'data-faixa-ver-como' not in html
    assert 'fc-em-ver-como' not in html and 'js/ver-como.js' not in html
    r = auth_client.get('/pagina-que-nao-existe', headers=PAGINA)
    assert r.status_code == 404 and 'data-faixa-ver-como' not in r.get_data(as_text=True)

    fabrica.enviar(auth_client, f'/api/v1/admin/usuarios/{sup}/ver-como')
    try:
        r = auth_client.get(tela_do_admin, headers=PAGINA)
        html = r.get_data(as_text=True)
        assert r.status_code == 403
        # A faixa, com o mesmo desenho da das telas novas (a mesma classe).
        assert '<div class="fc-ver-como" role="region" aria-label="Modo Ver como"' in html
        assert 'fc-em-ver-como' in html
        faixa = re.search(r'<div class="fc-ver-como".*?</div>', html, re.S).group(0)
        texto = re.sub(r'\s+', ' ', re.sub(r'<[^>]+>', ' ', faixa)).strip()
        assert ('você (Administrador) está vendo o sistema como Sílvia Supervisora (Supervisor)'
                in texto)
        assert 'Só para ver: os envios ficam bloqueados.' in texto
        # O motivo e a ação, dentro da faixa.
        assert 'Sílvia Supervisora não tem acesso a esta tela.' in texto
        assert 'Volte ao início ou saia do Ver como' in texto
        assert 'Voltar ao início' in texto and 'Voltar ao Administrador' in texto
        assert 'data-sair-do-ver-como="/api/v1/ver-como/sair"' in faixa
        # O botão funciona sem script embutido (a CSP não muda): um arquivo do site.
        assert '<script src="/static/js/ver-como.js"></script>' in html
        assert re.findall(r'<script\b[^>]*>([^<]+)</script>', html) == []
        assert "script-src 'self'" in r.headers['Content-Security-Policy']
        # Erro que não é falta de acesso: a faixa fica, sem o aviso de acesso.
        r = auth_client.get('/pagina-que-nao-existe', headers=PAGINA)
        html = r.get_data(as_text=True)
        assert r.status_code == 404 and 'data-faixa-ver-como' in html
        assert 'não tem acesso a esta tela' not in html
        assert 'Voltar ao Administrador' in html
    finally:
        saida = fabrica.enviar(auth_client, '/api/v1/ver-como/sair')
    assert saida['destino'] == '/novo/admin/usuarios'
    # De volta ao administrador, a página de erro volta a não ter faixa.
    r = auth_client.get('/pagina-que-nao-existe', headers=PAGINA)
    assert r.status_code == 404 and 'data-faixa-ver-como' not in r.get_data(as_text=True)


def test_faixa_do_ver_como_diz_quando_os_envios_valem(app_module, auth_client, compilado):
    with app_module.app.app_context():
        asg = fabrica.pessoa(app_module, 'vc.faixa.asg@trino.com', 'encarregado',
                             nome='Ana ASG', locais=['Shopping Centro'])
        outra = fabrica.local('Hospital Norte').id
    fabrica.enviar(auth_client, f'/api/v1/admin/usuarios/{asg}/ver-como', {'agir': '1'})
    try:
        r = auth_client.get(f'/novo/equipes/locais/{outra}', headers=PAGINA)
        html = r.get_data(as_text=True)
        assert r.status_code == 403
        assert 'Os envios valem: o que você enviar fica gravado em nome de Ana ASG.' in html
        assert 'Ana ASG não tem acesso a esta tela.' in html
    finally:
        fabrica.enviar(auth_client, '/api/v1/ver-como/sair')
