"""Fase 2 — sair encerra a sessão de verdade.

Antes o "Sair" só apagava o cookie deste navegador: uma cópia dele (ou o
"Manter conectado" de 14 dias) continuava abrindo o sistema.

"Abrir o sistema", desde a Fase 6b.2, é abrir a tela nova (``/novo/``) e a
API que ela lê (``/api/v1/eu``): a página antiga ``/`` só redireciona.
"""
from tests import fabrica


def _abre(c):
    """A sessão abre o sistema? Sem sessão, a tela leva ao login e a API
    responde 401."""
    r = c.get('/novo/')
    if r.status_code == 200:
        assert fabrica.ler(c, '/api/v1/eu')['perfil']
        return True
    assert r.status_code == 302 and r.headers['Location'].startswith('/login'), r.status_code
    assert c.get('/api/v1/eu').status_code == 401
    return False


def test_cookie_antigo_nao_abre_nada_depois_de_sair(app_module):
    with app_module.app.app_context():
        fabrica.pessoa(app_module, 'sair@trino.com', 'pleno', locais=['Shopping Centro'])
    c = fabrica.entrar(app_module, 'sair@trino.com')
    assert _abre(c)
    copia = c.get_cookie('session').value
    lembrar = app_module.app.test_client()
    lembrar.post('/login', data={'email': 'sair@trino.com', 'password': fabrica.SENHA,
                                 'lembrar': '1'})
    assert _abre(lembrar)
    assert c.post('/logout').status_code == 302
    assert not _abre(c)                                 # este navegador saiu
    ladrao = app_module.app.test_client()
    ladrao.set_cookie('session', copia)
    assert not _abre(ladrao)                            # volta para o login
    assert not _abre(lembrar)                           # o outro aparelho também caiu


def test_entrar_de_novo_depois_de_sair_funciona(app_module):
    with app_module.app.app_context():
        fabrica.pessoa(app_module, 'sair2@trino.com', 'encarregado', locais=['Shopping Centro'])
    c = fabrica.entrar(app_module, 'sair2@trino.com')
    c.post('/logout')
    assert not _abre(c)
    c = fabrica.entrar(app_module, 'sair2@trino.com')
    assert _abre(c)
