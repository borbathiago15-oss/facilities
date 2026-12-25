"""Fase 2 — a segunda etapa do login (código do aplicativo autenticador).

* certo entra; errado e reutilizado são recusados;
* entre a senha e o código a pessoa NÃO está logada;
* 5 códigos errados mandam de volta à senha;
* ativar exige um código válido; desativar exige a senha;
* o administrador desliga para quem perdeu o celular, e as sessões caem.

A segunda etapa do LOGIN (``/login/codigo``) é do servidor; ativar e desligar
ficam na tela de segurança (React), pela ``/api/v1``.
"""
from facilities.core import totp
from tests import fabrica
from tests.conftest import TEST_ADMIN_PASSWORD


def _com_codigo(app_module, email, papel='pleno'):
    from app import User, db
    with app_module.app.app_context():
        uid = fabrica.pessoa(app_module, email, papel, locais=['Shopping Centro'])
        u = db.session.get(User, uid)
        u.totp_segredo = totp.novo_segredo()
        u.totp_ativo = True
        db.session.commit()
        return uid, u.totp_segredo


def _senha(app_module, email):
    c = app_module.app.test_client()
    r = c.post('/login', data={'email': email, 'password': fabrica.SENHA})
    return c, r


def _entrou(c):
    """A sessão abre o sistema? (a tela nova e a API dela)"""
    r = c.get('/novo/')
    if r.status_code == 200:
        assert c.get('/api/v1/eu').status_code == 200
        return True
    assert r.status_code == 302 and r.headers['Location'].startswith('/login'), r.status_code
    assert c.get('/api/v1/eu').status_code == 401
    return False


def test_codigo_certo_entra_e_errado_nao(app_module):
    _, segredo = _com_codigo(app_module, 'totp1@trino.com')
    c, r = _senha(app_module, 'totp1@trino.com')
    assert r.status_code == 302 and r.headers['Location'].endswith('/login/codigo')
    assert not _entrou(c)                                      # ainda não entrou
    assert c.post('/login/codigo', data={'codigo': '000000'}).status_code == 401
    assert not _entrou(c)
    r = c.post('/login/codigo', data={'codigo': totp.codigo(segredo)})
    assert r.status_code == 302
    assert _entrou(c)


def test_codigo_reutilizado_e_recusado(app_module):
    _, segredo = _com_codigo(app_module, 'totp2@trino.com')
    cod = totp.codigo(segredo)
    c, _ = _senha(app_module, 'totp2@trino.com')
    assert c.post('/login/codigo', data={'codigo': cod}).status_code == 302
    outro, _ = _senha(app_module, 'totp2@trino.com')
    assert outro.post('/login/codigo', data={'codigo': cod}).status_code == 401


def test_cinco_erros_voltam_para_a_senha(app_module):
    _com_codigo(app_module, 'totp3@trino.com')
    c, _ = _senha(app_module, 'totp3@trino.com')
    for _ in range(4):
        assert c.post('/login/codigo', data={'codigo': '000000'}).status_code == 401
    r = c.post('/login/codigo', data={'codigo': '000000'})
    assert r.status_code == 302 and '/login' in r.headers['Location']
    assert c.get('/login/codigo').status_code == 302


def test_codigo_sem_ter_passado_pela_senha_nao_abre(app_module):
    _, segredo = _com_codigo(app_module, 'totp4@trino.com')
    c = app_module.app.test_client()
    r = c.post('/login/codigo', data={'codigo': totp.codigo(segredo)})
    assert r.status_code == 302 and '/login' in r.headers['Location']
    assert not _entrou(c)


def test_ativar_e_desativar_pela_propria_pessoa(app_module):
    from app import User, db
    with app_module.app.app_context():
        uid = fabrica.pessoa(app_module, 'totp5@trino.com', 'encarregado',
                             locais=['Shopping Centro'])
    c = fabrica.entrar(app_module, 'totp5@trino.com')
    # O segredo e o QR vêm só na resposta do envio que os prepara.
    novo = fabrica.enviar(c, '/api/v1/conta/seguranca/codigo-novo')['novo']
    segredo = novo['segredo']
    assert len(segredo) >= 16 and set(segredo) <= set('ABCDEFGHIJKLMNOPQRSTUVWXYZ234567')
    assert novo['qr'].startswith('<svg')
    corpo = fabrica.enviar(c, '/api/v1/conta/seguranca/ativar',
                           {'codigo': '123456', 'senha': fabrica.SENHA}, status=400)
    assert corpo['error'].startswith('O código não confere.')
    with app_module.app.app_context():
        assert db.session.get(User, uid).totp_ativo is False
    corpo = fabrica.enviar(c, '/api/v1/conta/seguranca/ativar',
                           {'codigo': totp.codigo(segredo), 'senha': fabrica.SENHA})
    assert fabrica.frases(corpo)[0].startswith('Segunda etapa ativada.')
    with app_module.app.app_context():
        assert db.session.get(User, uid).totp_ativo is True
    assert fabrica.ler(c, '/api/v1/conta/seguranca') == {'ativo': True}
    corpo = fabrica.enviar(c, '/api/v1/conta/seguranca/desativar', {'senha': 'errada'},
                           status=400)
    assert corpo['error'] == 'A senha não confere.'
    with app_module.app.app_context():
        assert db.session.get(User, uid).totp_ativo is True
    corpo = fabrica.enviar(c, '/api/v1/conta/seguranca/desativar', {'senha': fabrica.SENHA})
    assert fabrica.frases(corpo) == ['Segunda etapa desativada.']
    with app_module.app.app_context():
        u = db.session.get(User, uid)
        assert u.totp_ativo is False and u.totp_segredo is None
    assert fabrica.ler(c, '/api/v1/conta/seguranca') == {'ativo': False}


def test_administrador_desliga_para_quem_perdeu_o_celular(app_module, auth_client):
    from app import User, db
    uid, segredo = _com_codigo(app_module, 'totp6@trino.com')
    c, _ = _senha(app_module, 'totp6@trino.com')
    c.post('/login/codigo', data={'codigo': totp.codigo(segredo)})
    assert _entrou(c)
    corpo = fabrica.enviar(auth_client, f'/api/v1/admin/usuarios/{uid}/desligar-codigo',
                           {'senha_atual': TEST_ADMIN_PASSWORD})
    assert corpo['destino'] == '/novo/admin/usuarios'
    assert fabrica.frases(corpo)[0].startswith('Segunda etapa de ')
    with app_module.app.app_context():
        assert db.session.get(User, uid).totp_ativo is False
    assert not _entrou(c)                                      # a sessão aberta caiu
    assert _entrou(fabrica.entrar(app_module, 'totp6@trino.com'))   # só a senha basta


def test_verificar_tolera_um_passo_e_recusa_lixo():
    s = totp.novo_segredo()
    agora = 1_800_000_000
    assert totp.verificar(s, totp.codigo(s, agora - 30), instante=agora) is not None
    assert totp.verificar(s, totp.codigo(s, agora - 90), instante=agora) is None
    for lixo in ('', 'abcdef', '12345', '1234567', None):
        assert totp.verificar(s, lixo, instante=agora) is None
