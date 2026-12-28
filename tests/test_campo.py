"""Fase 3 — o aplicativo de campo (``/novo/app``; o endereço antigo, ``/app/``,
só leva a ele).

* depois do login, o pessoal do posto cai no aplicativo e a gestão no site
  (o ``next`` pedido continua valendo para todos);
* o início do posto mostra só o que é da carteira da pessoa;
* o aplicativo tem manifesto próprio e abre sem internet (service worker);
  o leitor só aceita QR do próprio sistema (regra da tela, em React:
  ``frontend/src/campo/qr.ts``, conferida em
  ``frontend/src/campo/turno/regras.test.ts``).
"""
import json
import os
import re

from facilities import tempo
from tests import fabrica

RAIZ = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


def _login(app_module, email, proximo=None):
    c = app_module.app.test_client()
    url = '/login' + (f'?next={proximo}' if proximo else '')
    r = c.post(url, data={'email': email, 'password': fabrica.SENHA})
    return c, r


def test_cada_perfil_cai_na_sua_porta(app_module):
    casos = {'encarregado': '/novo/app', 'tecnico': '/novo/app', 'supervisor': '/novo/app',
             'pleno': '/novo/', 'gerente': '/novo/', 'visualizador': '/novo/'}
    for papel, destino in casos.items():
        email = f'porta.{papel}@trino.com'
        with app_module.app.app_context():
            fabrica.pessoa(app_module, email, papel, locais=['Shopping Centro'])
        c, r = _login(app_module, email)
        assert r.status_code == 302
        assert r.headers['Location'] == destino, papel
        assert c.get(destino).status_code == 200, papel
    # O ``next`` pedido: o endereço de sempre (que leva à tela nova) e o da tela.
    c, r = _login(app_module, 'porta.encarregado@trino.com', proximo='/chamados/')
    assert r.headers['Location'] == '/chamados/'
    r = c.get('/chamados/')
    assert r.status_code == 302 and r.headers['Location'] == '/novo/chamados/'
    _, r = _login(app_module, 'porta.encarregado@trino.com', proximo='/novo/chamados/')
    assert r.headers['Location'] == '/novo/chamados/'


def test_inicio_do_posto_so_mostra_a_carteira(app_module, auth_client):
    from app import db
    from facilities.passagem.models import DiarioPendencia
    with app_module.app.app_context():
        admin = app_module.User.query.filter_by(email='admin@grupotrino.com.br').one()
        for nome in ('Shopping Centro', 'Hospital Norte'):
            db.session.add(DiarioPendencia(client_id=fabrica.local(nome).id,
                                           titulo=f'Pendência do {nome}', created_by=admin.id))
        db.session.commit()
        fabrica.pessoa(app_module, 'posto.app@trino.com', 'encarregado',
                       locais=['Shopping Centro'])
    c = fabrica.entrar(app_module, 'posto.app@trino.com')
    r = c.get('/api/v1/campo/inicio')
    assert r.status_code == 200
    d = r.get_json()
    assert [p['titulo'] for p in d['pendencias']] == ['Pendência do Shopping Centro']
    assert 'Hospital Norte' not in r.get_data(as_text=True)
    assert [t['local'] for t in d['turno']] == ['Shopping Centro']
    # O "Ler o QR do local" e a data de hoje (a de Brasília).
    assert d['links']['ler_qr'] == '/novo/app/ler-qr'
    assert d['hoje'] == tempo.fmt(tempo.agora(), '%d/%m/%Y')


def test_aplicativo_exige_login_mas_manifesto_e_guia_sao_publicos(app_module):
    c = app_module.app.test_client()
    # O endereço antigo só leva à tela nova; quem pede o login é ela (e a API).
    for antigo, novo in (('/app/', '/novo/app'), ('/app/ler-qr', '/novo/app/ler-qr')):
        r = c.get(antigo)
        assert r.status_code == 302 and r.headers['Location'] == novo, antigo
        r = c.get(novo)
        assert r.status_code == 302 and r.headers['Location'].startswith('/login'), novo
    assert c.get('/api/v1/campo/inicio').status_code == 401
    r = c.get('/app/manifest.webmanifest')
    assert r.status_code == 200 and r.mimetype == 'application/manifest+json'
    m = json.loads(r.get_data(as_text=True))
    # O aplicativo é o mesmo de antes (o ``id``); abre na tela nova.
    assert m['id'] == '/app/' and m['start_url'] == '/novo/app?origem=app'
    assert m['display'] == 'standalone'
    # O do site: outro aplicativo, que abre no Início novo.
    r = c.get('/manifest.webmanifest')
    assert r.status_code == 200 and r.mimetype == 'application/manifest+json'
    m = json.loads(r.get_data(as_text=True))
    assert m['id'] == '/' and m['start_url'] == '/novo/?origem=app'
    assert 'Adicionar à Tela de Início' in c.get('/app/instalar').get_data(as_text=True)


def _fonte(*partes):
    """Um arquivo das telas novas (React), de onde elas são compiladas."""
    with open(os.path.join(RAIZ, 'frontend', 'src', *partes), encoding='utf-8') as f:
        return f.read()


def test_telas_do_aplicativo_usam_o_manifesto_do_campo(app_module):
    """As telas do aplicativo (a casca em ``/novo/app…``) e a página que ficou
    no servidor com a moldura dele ("Instalar no celular") ligam o manifesto
    do campo; o site, o manifesto dele. As telas do aplicativo têm a mesma
    barra e o leitor usa o jsQR de sempre."""
    with app_module.app.app_context():
        fabrica.pessoa(app_module, 'manif.app@trino.com', 'encarregado',
                       locais=['Shopping Centro'])
    c = fabrica.entrar(app_module, 'manif.app@trino.com')
    html = c.get('/app/instalar').get_data(as_text=True)
    assert 'href="/app/manifest.webmanifest"' in html
    assert 'class="fc-app-nav"' in html
    barra = html.split('class="fc-app-nav"')[1].split('</nav>')[0]
    assert re.findall(r'href="([^"]+)"', barra) == [
        '/novo/app', '/novo/app/ler-qr', '/novo/passagem-de-turno/turno', '/novo/chamados/']
    # O manifesto abre no início do aplicativo, que esta pessoa alcança — e
    # cada tela do aplicativo liga o manifesto do campo (quem instala a partir
    # dela instala o "Facilities Campo", não o site).
    assert c.get('/novo/app?origem=app').status_code == 200
    for url in ('/novo/app', '/novo/app?origem=app', '/novo/app/ler-qr', '/novo/app/turno',
                '/novo/app/materiais'):
        casca = c.get(url)
        assert casca.status_code == 200, url
        assert re.findall(r'<link rel="manifest" href="([^"]+)"',
                          casca.get_data(as_text=True)) == ['/app/manifest.webmanifest'], url
    # A barra do aplicativo nas telas novas, e o leitor com o jsQR do servidor.
    assert '<nav className="fc-app-nav" aria-label="Aplicativo de campo">' in _fonte(
        'campo', 'CascaCampo.tsx')
    assert "s.src = '/static/vendor/jsqr/jsQR.js';" in _fonte('campo', 'LerQr.tsx')
    assert c.get('/static/vendor/jsqr/jsQR.js').status_code == 200
    # O site continua com o manifesto dele (inclusive a passagem de turno, que
    # é do site, e um endereço que só começa parecido com o do aplicativo).
    for url in ('/novo/chamados/', '/novo/', '/novo/passagem-de-turno/turno', '/novo/apple'):
        assert re.findall(r'<link rel="manifest" href="([^"]+)"',
                          c.get(url).get_data(as_text=True)) == ['/manifest.webmanifest'], url


def _lista_do_sw(sw, nome):
    """As expressões de uma lista do ``sw.js`` (``const NOME = [ /^…$/, … ];``)."""
    bloco = re.search(r'const %s = \[(.*?)\];' % nome, sw, re.S).group(1)
    return re.findall(r'^\s*(/\^\S+\$/),', bloco, re.M)


def test_service_worker_guarda_as_telas_do_aplicativo():
    with open(os.path.join(RAIZ, 'facilities', 'static', 'pwa', 'sw.js'), encoding='utf-8') as f:
        sw = f.read()
    assert "const VERSAO = 'facilities-app-v12';" in sw
    # Só as telas novas têm cópia no aparelho.
    assert _lista_do_sw(sw, 'TELAS_SEM_INTERNET') == [
        r'/^\/novo\/app\/?$/', r'/^\/novo\/app\/ler-qr\/?$/', r'/^\/novo\/app\/turno\/?$/',
        r'/^\/novo\/app\/operador\/?$/', r'/^\/novo\/passagem-de-turno\/turno\/?$/']
    # Os endereços antigos delas: rede primeiro (o servidor leva à nova) e, sem
    # internet, a cópia da tela nova — nunca uma cópia própria.
    assert _lista_do_sw(sw, 'ENDERECOS_ANTIGOS') == [
        r'/^\/app\/?$/', r'/^\/app\/ler-qr\/?$/', r'/^\/app\/turno\/?$/',
        r'/^\/passagem-de-turno\/turno\/?$/']
    antigo = re.search(r'async function enderecoAntigo\(pedido\) \{.*?\n\}', sw, re.S).group(0)
    assert antigo.index('fetch(pedido)') < antigo.index('paraACopiaDaNova(')
    assert 'cache.put' not in antigo
    assert "const nova = '/novo' + url.pathname.replace(/\\/$/, '');" in sw
    # Os dados das telas do campo — e nada da gestão.
    assert r'/^\/api\/v1\/campo\/(inicio|turno|links|operadores)$/' in sw
    assert '/novo/admin' not in sw and 'api\\/v1\\/admin' not in sw


def test_jsqr_tem_a_licenca_conferida():
    pasta = os.path.join(RAIZ, 'facilities', 'static', 'vendor', 'jsqr')
    with open(os.path.join(pasta, 'LICENSE'), encoding='utf-8') as f:
        assert 'Apache License' in f.read()
    import hashlib
    with open(os.path.join(pasta, 'jsQR.js'), 'rb') as f:
        assert hashlib.sha256(f.read()).hexdigest() == \
            'bc40c8a15196236b2314db0856f72ca0b49980cd5413b8c852a7349f5fee0859'


def test_aviso_do_publico_diz_o_local(app_module):
    """Dois locais com um ambiente de mesmo nome: sem o local, as duas linhas
    de "Avisos do público" ficavam idênticas (visto na gravação de 22/10/2026)."""
    from app import db
    from facilities.cadastros import servico
    from facilities.rotas import ocorrencias
    from facilities.cadastros.models import PontoInspecao
    with app_module.app.app_context():
        admin = app_module.User.query.filter_by(email='admin@grupotrino.com.br').one()
        pontos = []
        for nome in ('Shopping Centro', 'Hospital Norte'):
            loc = fabrica.local(nome)
            setor = servico.salvar_setor(loc, None, {'nome': 'Operação'}, admin.id)
            amb = servico.salvar_ambiente(loc, None, {'nome': 'Banheiro da operação 1',
                                                      'setor_id': setor.id}, admin.id)
            pontos.append(servico.salvar_ponto(loc, None, {'nome': 'Entrada',
                                                           'ambiente_id': amb.id}, admin.id).id)
        db.session.commit()
        for pid in pontos:
            ocorrencias.abrir(db.session.get(PontoInspecao, pid), 'vazamento', '')
        db.session.commit()
        fabrica.pessoa(app_module, 'dois.locais@trino.com', 'encarregado',
                       locais=['Shopping Centro', 'Hospital Norte'])
    c = fabrica.entrar(app_module, 'dois.locais@trino.com')
    avisos = fabrica.ler(c, '/api/v1/campo/inicio')['ocorrencias']
    assert sorted((o['local'], o['ambiente'], o['titulo']) for o in avisos) == [
        ('Hospital Norte', 'Banheiro da operação 1', 'Vazamento ou entupimento'),
        ('Shopping Centro', 'Banheiro da operação 1', 'Vazamento ou entupimento')]
