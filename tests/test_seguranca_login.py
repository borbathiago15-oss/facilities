"""Login forte (auditoria de segurança, bloco A, 19/10/2026).

* SEC-001: gestão, diretoria e supervisor (R2, 05/11/2026) só usam o sistema
  com a segunda etapa.
* SEC-002: o erro de senha é contado no banco (rajada em paralelo não escapa).
* SEC-003: os erros de código ficam no servidor (repetir o cookie não zera).
* SEC-007: conta bloqueada avisa o administrador.
* SEC-011: errar a senha atual em "trocar a senha" conta como erro de login.

As telas são as de React (``/novo``, pela ``/api/v1``); o login, a segunda
etapa do login e o sair continuam no servidor.
"""
import threading

import pytest

from facilities.core import totp
from tests import fabrica


def _pessoa(app_module, email, papel='pleno'):
    with app_module.app.app_context():
        return fabrica.pessoa(app_module, email, papel, locais=['Shopping Centro'])


def _com_codigo(app_module, email, papel='pleno'):
    from app import User, db
    uid = _pessoa(app_module, email, papel)
    with app_module.app.app_context():
        u = db.session.get(User, uid)
        u.totp_segredo = totp.novo_segredo()
        u.totp_ativo = True
        u.totp_ultimo_passo = None
        db.session.commit()
        return uid, u.totp_segredo


def _usuario(app_module, uid):
    from app import User, db
    with app_module.app.app_context():
        u = db.session.get(User, uid)
        db.session.refresh(u)
        return u


@pytest.fixture()
def mfa_ligado(app_module):
    app_module.app.config['MFA_OBRIGATORIO_GESTAO'] = True
    yield
    app_module.app.config['MFA_OBRIGATORIO_GESTAO'] = False


# ── SEC-001: segunda etapa obrigatória para a gestão ──────────────────────

@pytest.mark.parametrize('papel', ['master', 'gerente', 'pleno', 'visualizador', 'supervisor'])
def test_gestao_sem_codigo_so_abre_a_tela_de_seguranca(app_module, mfa_ligado, papel):
    _pessoa(app_module, f'mfa.{papel}@trino.com', papel)
    from facilities import MSG_SEGUNDA_ETAPA_DA_EQUIPE
    c = fabrica.entrar(app_module, f'mfa.{papel}@trino.com')
    for pagina in ('/novo/', '/'):
        r = c.get(pagina)
        assert r.status_code == 302 and r.headers['Location'] == '/novo/conta/seguranca', pagina
    assert c.get('/novo/conta/seguranca').status_code == 200
    assert c.get('/novo/trocar-senha').status_code == 200
    # O que as duas telas leem abre (e a de segurança diz por que a pessoa
    # está ali); os endereços antigos delas levam a elas.
    assert fabrica.ler(c, '/api/v1/conta/seguranca') == {
        'ativo': False, 'aviso': MSG_SEGUNDA_ETAPA_DA_EQUIPE}
    assert fabrica.ler(c, '/api/v1/trocar-senha') == {'primeiro_acesso': False, 'minimo': 8}
    assert c.get('/conta/seguranca').headers['Location'] == '/novo/conta/seguranca'
    assert c.get('/trocar-senha').headers['Location'] == '/novo/trocar-senha'
    # Pela API (JSON) também não passa.
    assert fabrica.ler(c, '/api/v1/inicio', status=403) == {
        'error': MSG_SEGUNDA_ETAPA_DA_EQUIPE, 'destino': '/novo/conta/seguranca'}
    assert c.post('/app/api/leitura', json={}).status_code == 403


# R2 (05/11/2026): o supervisor passou para o lado de quem é obrigado
# (acima, em ``test_gestao_sem_codigo_so_abre_a_tela_de_seguranca``).
@pytest.mark.parametrize('papel', ['encarregado', 'tecnico'])
def test_pessoal_de_campo_segue_sem_codigo(app_module, mfa_ligado, papel):
    _pessoa(app_module, f'campo.{papel}@trino.com', papel)
    c = fabrica.entrar(app_module, f'campo.{papel}@trino.com')
    r = c.get('/')
    assert '/conta/seguranca' not in (r.headers.get('Location') or '')
    assert c.get('/novo/').status_code == 200
    assert 'aviso' not in fabrica.ler(c, '/api/v1/conta/seguranca')


def test_ativar_o_codigo_libera_e_derruba_as_outras_sessoes(app_module, mfa_ligado):
    _pessoa(app_module, 'mfa.ativa@trino.com')
    outra = fabrica.entrar(app_module, 'mfa.ativa@trino.com')
    c = fabrica.entrar(app_module, 'mfa.ativa@trino.com')
    assert c.get('/novo/').headers['Location'] == '/novo/conta/seguranca'
    # O segredo vem na resposta do envio que o prepara (na sessão fica só a
    # marca dele, não ele).
    segredo = fabrica.enviar(c, '/api/v1/conta/seguranca/codigo-novo')['novo']['segredo']
    corpo = fabrica.enviar(c, '/api/v1/conta/seguranca/ativar',
                           {'codigo': totp.codigo(segredo), 'senha': fabrica.SENHA})
    assert corpo['destino'] == '/novo/conta/seguranca'
    assert fabrica.frases(corpo)[0].startswith('Segunda etapa ativada.')
    assert c.get('/novo/').status_code == 200
    assert '/conta/seguranca' not in (c.get('/').headers.get('Location') or '')
    fabrica.ler(c, '/api/v1/inicio')
    # A sessão aberta só com a senha caiu.
    r = outra.get('/novo/conta/seguranca')
    assert r.status_code == 302 and '/login' in r.headers['Location']
    assert outra.get('/api/v1/conta/seguranca').status_code == 401


def test_gestao_nao_desliga_o_codigo_obrigatorio(app_module, mfa_ligado):
    uid, segredo = _com_codigo(app_module, 'mfa.desliga@trino.com')
    c = app_module.app.test_client()
    c.post('/login', data={'email': 'mfa.desliga@trino.com', 'password': fabrica.SENHA})
    c.post('/login/codigo', data={'codigo': totp.codigo(segredo)})
    # A regra recusa com um aviso (não é erro de quem enviou): nada muda.
    corpo = fabrica.enviar(c, '/api/v1/conta/seguranca/desativar', {'senha': fabrica.SENHA})
    assert [r['tipo'] for r in corpo['recados']] == ['warning']
    assert fabrica.frases(corpo)[0].startswith(
        'No seu perfil a segunda etapa é obrigatória e não pode ser desligada.')
    u = _usuario(app_module, uid)
    assert u.totp_ativo is True and u.totp_segredo == segredo


# ── SEC-002: contagem atômica dos erros de senha ──────────────────────────

def test_rajada_em_paralelo_nao_escapa_do_bloqueio(app_module):
    uid = _pessoa(app_module, 'rajada@trino.com')
    barreira = threading.Barrier(12)

    def tentar(i):
        c = app_module.app.test_client()
        barreira.wait()
        c.post('/login', data={'email': 'rajada@trino.com', 'password': f'errada{i}xx'})

    linhas = [threading.Thread(target=tentar, args=(i,)) for i in range(12)]
    for t in linhas:
        t.start()
    for t in linhas:
        t.join()
    assert _usuario(app_module, uid).lockout_until is not None
    # Bloqueada: nem a senha certa entra.
    r = app_module.app.test_client().post('/login', data={'email': 'rajada@trino.com',
                                                           'password': fabrica.SENHA})
    assert r.status_code == 401


def test_conta_com_objeto_velho_na_sessao_ainda_conta_certo(app_module):
    """O contador soma no banco, não no valor que o Python leu antes."""
    from app import User, db
    from facilities.core.auth import _contar_erro_de_senha
    from datetime import datetime
    uid = _pessoa(app_module, 'velho@trino.com')
    with app_module.app.app_context():
        u = db.session.get(User, uid)
        _ = u.failed_login_count                      # lido: 0
        db.session.execute(db.update(User).where(User.id == uid)
                           .values(failed_login_count=3))
        db.session.commit()
        assert _contar_erro_de_senha(u, datetime.utcnow()) is False
        assert u.failed_login_count == 4


# ── SEC-003: erros de código no servidor ──────────────────────────────────

def test_repetir_o_cookie_nao_zera_os_erros_de_codigo(app_module):
    uid, segredo = _com_codigo(app_module, 'cookie@trino.com')
    c = app_module.app.test_client()
    r = c.post('/login', data={'email': 'cookie@trino.com', 'password': fabrica.SENHA})
    assert '/login/codigo' in r.headers['Location']
    guardado = c.get_cookie('session').value
    for _ in range(5):
        c.set_cookie('session', guardado)
        c.post('/login/codigo', data={'codigo': '000000'})
    assert _usuario(app_module, uid).totp_bloqueio_ate is not None
    # Travado: nem o código certo entra, nem logando de novo com a senha.
    c2 = app_module.app.test_client()
    c2.post('/login', data={'email': 'cookie@trino.com', 'password': fabrica.SENHA})
    r = c2.post('/login/codigo', data={'codigo': totp.codigo(segredo)})
    assert r.status_code == 302 and '/login' in r.headers['Location']
    r = c2.get('/novo/')
    assert r.status_code == 302 and '/login' in r.headers['Location']
    assert c2.get('/api/v1/eu').status_code == 401


def test_senha_certa_nao_zera_os_erros_de_codigo(app_module):
    uid, _segredo = _com_codigo(app_module, 'zera@trino.com')
    for _ in range(2):
        c = app_module.app.test_client()
        c.post('/login', data={'email': 'zera@trino.com', 'password': fabrica.SENHA})
        for _ in range(2):
            c.post('/login/codigo', data={'codigo': '000000'})
    # 4 erros em duas entradas com a senha certa: a conta continua somando.
    assert _usuario(app_module, uid).totp_falhas == 4


def test_codigo_certo_zera_e_nao_vale_duas_vezes(app_module):
    uid, segredo = _com_codigo(app_module, 'certo@trino.com')
    c = app_module.app.test_client()
    c.post('/login', data={'email': 'certo@trino.com', 'password': fabrica.SENHA})
    c.post('/login/codigo', data={'codigo': '000000'})
    codigo = totp.codigo(segredo)
    assert c.post('/login/codigo', data={'codigo': codigo}).status_code == 302
    assert _usuario(app_module, uid).totp_falhas == 0
    # O mesmo código, em outro aparelho, não entra de novo.
    c2 = app_module.app.test_client()
    c2.post('/login', data={'email': 'certo@trino.com', 'password': fabrica.SENHA})
    assert c2.post('/login/codigo', data={'codigo': codigo}).status_code == 401


# ── SEC-007: o administrador fica sabendo do bloqueio ─────────────────────

def test_bloqueio_avisa_o_administrador(app_module):
    from app import db
    from facilities.core.models import Notification
    _pessoa(app_module, 'alvo@trino.com')
    admin = _pessoa(app_module, 'adm.aviso@trino.com', 'master')
    c = app_module.app.test_client()
    for i in range(5):
        c.post('/login', data={'email': 'alvo@trino.com', 'password': f'errada{i}xx'})
    with app_module.app.app_context():
        avisos = Notification.query.filter_by(user_id=admin).all()
        assert any('alvo@trino.com' in a.title for a in avisos)
        db.session.rollback()


# ── SEC-011: a senha atual também tem limite ──────────────────────────────

def test_errar_a_senha_atual_bloqueia_e_derruba_a_sessao(app_module):
    uid = _pessoa(app_module, 'troca@trino.com')
    from facilities.core.auth import MSG_LOGIN_RECUSADO
    c = fabrica.entrar(app_module, 'troca@trino.com')
    for i in range(5):
        corpo = fabrica.enviar(c, '/api/v1/trocar-senha', {
            'atual': f'errada{i}xx', 'nova': 'novasenha123', 'confirma': 'novasenha123'},
            status=400)
        if i < 4:
            assert corpo['error'] == 'A senha atual não confere.' and corpo['destino'] is None
    # O 5º erro: a conta bloqueia, a sessão cai e a tela vai ao login.
    assert corpo == {'destino': '/login', 'error': MSG_LOGIN_RECUSADO}
    u = _usuario(app_module, uid)
    assert u.lockout_until is not None and u.check_password(fabrica.SENHA)
    r = c.get('/novo/')
    assert r.status_code == 302 and '/login' in r.headers['Location']
    assert c.get('/api/v1/eu').status_code == 401


# ── Auditoria de 22/10/2026: push sem dado pessoal; push some no logout ──

def test_push_do_bloqueio_nao_leva_o_email(app_module, monkeypatch):
    from facilities.core import push
    mandados = []
    monkeypatch.setattr(push, 'avisar_ao_gravar',
                        lambda ids, titulo, texto, **k: mandados.append((titulo, texto)))
    _pessoa(app_module, 'alvo2@trino.com')
    _pessoa(app_module, 'adm.aviso2@trino.com', 'master')
    c = app_module.app.test_client()
    for i in range(5):
        c.post('/login', data={'email': 'alvo2@trino.com', 'password': f'errada{i}xx'})
    assert mandados, 'o administrador recebe o push'
    assert all('alvo2@trino.com' not in t and 'alvo2@trino.com' not in x for t, x in mandados)


def test_sair_apaga_as_inscricoes_de_push_da_pessoa(app_module):
    from app import db
    from facilities.core.models import PushInscricao
    uid = _pessoa(app_module, 'push.sai@trino.com')
    with app_module.app.app_context():
        db.session.add(PushInscricao(user_id=uid, endpoint='https://fcm.googleapis.com/x/1',
                                     p256dh='a', auth='b'))
        db.session.commit()
    c = app_module.app.test_client()
    c.post('/login', data={'email': 'push.sai@trino.com', 'password': fabrica.SENHA})
    # O "Sair" da casca: um formulário para o endereço e com o token do ``/eu``.
    eu = fabrica.ler(c, '/api/v1/eu')
    assert eu['links']['sair'] == '/logout' and eu['csrf']
    assert c.post(eu['links']['sair'], data={'csrf_token': eu['csrf']}).status_code == 302
    assert c.get('/api/v1/eu').status_code == 401
    with app_module.app.app_context():
        assert PushInscricao.query.filter_by(user_id=uid).count() == 0
