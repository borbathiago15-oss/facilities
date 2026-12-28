"""A conta, os avisos, o Início e a administração (pessoas e locais): as
telas do sistema (``/novo``) e a API que elas leem e gravam (``/api/v1``).

* sem login, 401 em JSON; as páginas pedem login;
* a porta (a administração: só o administrador; as travas da sessão levam à
  tela da troca de senha ou da segurança; a conta de cliente abre a conta e
  os avisos);
* os dados que a tela mostra (as funções ``contexto_*``), conferidos com o
  que está no banco;
* os envios: a ação (``acao_*``) — o estado no banco, o recado, a recusa
  (400, com a frase) e o endereço de volta, já em ``/novo``;
* o segredo da segunda etapa e a senha temporária: a leitura nunca os traz;
  só a resposta do envio que os cria, sem cópia (``no-store``) e sem recado;
* a senha atual errada conta num contador só (o do login, no banco: o
  bloqueio da conta), e a sessão gira.

Até a Fase 6b.2 este arquivo comparava a tela antiga com a nova. As antigas
saíram (o endereço delas só leva à nova, ``telas/estreia.py``, e os envios
dos formulários não existem mais): cada regra é conferida aqui contra o
valor esperado — a frase da regra, o estado no banco, o destino.
"""
import html as html_mod
import re
from datetime import datetime, timedelta

import pytest

from tests import fabrica
from tests.conftest import ADMIN_EMAIL, TEST_ADMIN_PASSWORD

MODULOS = ('facilities.telas.conta', 'facilities.telas.administracao')
SENHA = fabrica.SENHA
ADM = {'senha_atual': TEST_ADMIN_PASSWORD}
SO_O_ADMINISTRADOR = {'error': 'Acesso restrito ao administrador.'}
SEGURANCA = '/novo/conta/seguranca'
PESSOAS = '/novo/admin/usuarios'
LOCAIS = '/novo/admin/contratos'


def _texto(html):
    return html_mod.unescape(re.sub(r'\s+', ' ', html))


def _flashes(c):
    with c.session_transaction() as s:
        return [{'tipo': 'danger' if t == 'error' else t, 'texto': x}
                for t, x in s.pop('_flashes', [])]


def _cookie_da_sessao(c):
    """O que o cookie da sessão leva, decodificado como qualquer um que o
    copie consegue ler: o Flask ASSINA o cookie, não o cifra (a carga é
    JSON em base64, comprimida quando começa com ponto)."""
    import base64
    import zlib
    ck = c.get_cookie('session')
    if ck is None:
        return ''
    valor = ck.value
    carga = valor.lstrip('.').split('.')[0]
    bruto = base64.urlsafe_b64decode(carga + '=' * (-len(carga) % 4))
    if valor.startswith('.'):
        bruto = zlib.decompress(bruto)
    return bruto.decode()


def _envio(c, url, **kw):
    """O envio da tela (``data=`` como o formulário, ``json=`` como o corpo
    em JSON): a resposta e o JSON dela."""
    r = c.post(url, **kw)
    assert r.is_json, (url, r.status_code, r.get_data(as_text=True)[:300])
    return r, r.get_json()


def _sucesso(frase, destino):
    return {'recados': [{'tipo': 'success', 'texto': frase}], 'destino': destino}


def _recusado(c, url, dados, frase, destino):
    """O envio que a regra recusa: 400, com a frase em ``error`` e no recado
    — e mais nada na resposta (nem senha, nem segredo)."""
    r, j = _envio(c, url, data=dados)
    assert r.status_code == 400, (url, r.status_code, j)
    assert j == {'recados': [{'tipo': 'danger', 'texto': frase}], 'destino': destino,
                 'error': frase}, (url, j)


def _pessoa(app_module, email, papel='encarregado', **extra):
    with app_module.app.app_context():
        return fabrica.pessoa(app_module, email, papel, **extra)


def _usuario(app_module, uid):
    from app import User, db
    with app_module.app.app_context():
        u = db.session.get(User, uid)
        db.session.expunge(u)
        return u


def _admin_id(app_module):
    from app import User
    with app_module.app.app_context():
        return User.query.filter_by(email=ADMIN_EMAIL).one().id


# ── Login e porta ─────────────────────────────────────────────────────────

def _rotas_novas(app_module):
    for regra in app_module.app.url_map.iter_rules():
        modulo = getattr(app_module.app.view_functions[regra.endpoint], '__module__', '')
        if modulo not in MODULOS:
            continue
        caminho = regra.rule
        for arg in regra.arguments:
            caminho = caminho.replace(f'<int:{arg}>', '1')
        for m in sorted(regra.methods - {'HEAD', 'OPTIONS'}):
            yield m, caminho


def test_pede_login(app_module, client):
    rotas = list(_rotas_novas(app_module))
    assert len(rotas) >= 24
    for m, caminho in rotas:
        r = getattr(client, m.lower())(caminho)
        if caminho.startswith('/api/v1/') or m != 'GET':
            assert r.status_code == 401 and r.is_json, (m, caminho, r.status_code)
        else:
            assert r.status_code == 302 and '/login' in r.headers['Location'], caminho


def test_as_paginas_entregam_a_casca(app_module, auth_client, monkeypatch):
    from facilities import telas
    monkeypatch.setattr(telas, '_manifesto', lambda: {telas.ENTRADA: {'file': 'x.js'}})
    for caminho in ('/novo/', '/novo/avisos', '/novo/conta/seguranca', '/novo/trocar-senha',
                    '/novo/admin/usuarios', '/novo/admin/contratos'):
        r = auth_client.get(caminho)
        assert r.status_code == 200 and '/static/app/x.js' in r.get_data(as_text=True), caminho


@pytest.mark.parametrize('papel', ['visualizador', 'gerente', 'pleno', 'supervisor',
                                   'encarregado', 'tecnico'])
def test_a_administracao_e_so_do_administrador(app_module, papel):
    _pessoa(app_module, f'adm.{papel}@trino.com', papel)
    c = fabrica.entrar(app_module, f'adm.{papel}@trino.com')
    for antiga, nova, api in (('/admin/usuarios', PESSOAS, '/api/v1/admin/usuarios'),
                              ('/admin/contratos', LOCAIS, '/api/v1/admin/contratos')):
        # O endereço antigo só leva ao novo; quem barra é a porta da tela.
        r = c.get(antiga)
        assert r.status_code == 302 and r.headers['Location'] == nova
        # A tela volta ao Início, que mostra o aviso uma vez.
        r = c.get(nova)
        assert r.status_code == 302 and r.headers['Location'] == '/novo/'
        assert fabrica.ler(c, '/api/v1/inicio')['recados'] == [
            {'tipo': 'danger', 'texto': 'Acesso restrito ao administrador.'}]
        assert fabrica.ler(c, '/api/v1/inicio')['recados'] == []
        assert fabrica.ler(c, api, 403) == SO_O_ADMINISTRADOR
    uid = _admin_id(app_module)
    for url in ('/api/v1/admin/usuarios', f'/api/v1/admin/usuarios/{uid}',
                f'/api/v1/admin/usuarios/{uid}/nova-senha',
                f'/api/v1/admin/usuarios/{uid}/desligar-codigo', '/api/v1/admin/contratos',
                '/api/v1/admin/contratos/1'):
        r = c.post(url, data={'name': 'x', 'email': 'x@x.com', 'role': 'master'})
        assert r.status_code == 403 and r.get_json() == SO_O_ADMINISTRADOR, url
    u = _usuario(app_module, uid)
    assert u.role == 'master' and u.check_password(__import__('os').environ['ADMIN_PASSWORD'])
    with app_module.app.app_context():
        assert app_module.User.por_email('x@x.com') is None


def test_as_travas_da_sessao_levam_as_telas_novas(app_module):
    """Com a senha a trocar ou a segunda etapa obrigatória ainda não ativada,
    as travas levam à tela disso (a nova: a casca dela lê o ``/api/v1/eu``,
    que as travas deixam abrir); o resto da API responde 403 em JSON, com o
    ``destino``."""
    from app import User, db
    from facilities import MSG_SEGUNDA_ETAPA_DA_EQUIPE, MSG_TROCAR_A_SENHA
    _pessoa(app_module, 'trava.senha@trino.com', 'pleno')
    c = fabrica.entrar(app_module, 'trava.senha@trino.com')
    with app_module.app.app_context():
        u = User.query.filter_by(email='trava.senha@trino.com').one()
        u.must_change_password = True
        db.session.commit()
        uid = u.id
    assert c.get('/novo/trocar-senha').status_code == 200          # a tela da troca abre
    for pagina in ('/novo/conta/seguranca', '/novo/', '/novo/avisos', '/', '/conta/seguranca',
                   '/trocar-senha'):
        r = c.get(pagina)
        assert r.status_code == 302 and r.headers['Location'] == '/novo/trocar-senha', pagina
    # O que a tela da troca lê abre; o resto da API, não.
    assert fabrica.ler(c, '/api/v1/trocar-senha') == {'primeiro_acesso': True, 'minimo': 8}
    assert fabrica.ler(c, '/api/v1/eu')['links']['trocar_senha'] == '/novo/trocar-senha'
    assert MSG_TROCAR_A_SENHA == 'Troque a sua senha antes de continuar.'
    recusa = {'error': MSG_TROCAR_A_SENHA, 'destino': '/novo/trocar-senha'}
    for api in ('/api/v1/conta/seguranca', '/api/v1/inicio', '/api/v1/avisos'):
        assert fabrica.ler(c, api, 403) == recusa, api
    r = c.post('/api/v1/conta/seguranca/codigo-novo')
    assert r.status_code == 403 and r.get_json() == recusa
    assert _usuario(app_module, uid).totp_segredo is None          # nenhum segredo sorteado
    # A troca, pela tela nova, solta a trava.
    assert fabrica.enviar(c, '/api/v1/trocar-senha', {
        'atual': SENHA, 'nova': 'Outra-senha-9x', 'confirma': 'Outra-senha-9x'}) == \
        _sucesso('Senha trocada.', '/novo/')
    u = _usuario(app_module, uid)
    assert u.must_change_password is False and u.check_password('Outra-senha-9x')
    assert c.get('/novo/').status_code == 200
    assert fabrica.ler(c, '/api/v1/conta/seguranca') == {'ativo': False}
    # A segunda etapa obrigatória (gestão), antes de ativar.
    uid = _pessoa(app_module, 'trava.mfa@trino.com', 'gerente')
    c = fabrica.entrar(app_module, 'trava.mfa@trino.com')
    app_module.app.config['MFA_OBRIGATORIO_GESTAO'] = True
    for pagina in ('/novo/conta/seguranca', '/novo/trocar-senha'):
        assert c.get(pagina).status_code == 200, pagina
    for pagina in ('/novo/', '/novo/avisos', '/', '/avisos', '/conta/seguranca'):
        r = c.get(pagina)
        assert r.status_code == 302 and r.headers['Location'] == SEGURANCA, pagina
    # A tela de segurança diz o porquê (no lugar do recado, que a casca não lê).
    assert fabrica.ler(c, '/api/v1/conta/seguranca') == {
        'ativo': False, 'aviso': MSG_SEGUNDA_ETAPA_DA_EQUIPE}
    recusa = {'error': MSG_SEGUNDA_ETAPA_DA_EQUIPE, 'destino': SEGURANCA}
    assert fabrica.ler(c, '/api/v1/inicio', 403) == recusa
    r = c.post('/api/v1/conta/seguranca/desativar', data={'senha': SENHA})
    assert r.status_code == 403 and r.get_json() == recusa
    # O envio que prepara o código abre: é por ele que a pessoa sai da trava.
    novo = fabrica.enviar(c, '/api/v1/conta/seguranca/codigo-novo')['novo']
    assert novo['segredo'] and novo['segredo'] == _usuario(app_module, uid).totp_segredo


def test_a_conta_de_cliente_abre_a_conta_e_os_avisos(app_module):
    from facilities import MSG_SO_DA_EQUIPE
    from facilities.cadastros import servico as cad
    app_module.app.config['CLIENTE_EXTERNO_LIBERADO'] = True
    with app_module.app.app_context():
        emp = cad.salvar_empresa(None, {'nome': 'Empresa do teste'}, None)
        k = cad.salvar_contratante(None, {'nome': 'Cliente do teste', 'empresa_id': emp.id}, None)
        app_module.db.session.commit()
        uid = fabrica.cliente(app_module, 'cliente.conta@x.com', k.id)
    c = fabrica.entrar_com_codigo(app_module, 'cliente.conta@x.com')
    # O Início (o endereço novo e o antigo) leva ao portal.
    for inicio in ('/novo/', '/'):
        r = c.get(inicio)
        assert r.status_code == 302 and r.headers['Location'] == '/novo/cliente/', inicio
    for pagina in ('/novo/avisos', '/novo/conta/seguranca', '/novo/trocar-senha'):
        assert c.get(pagina).status_code == 200, pagina
    # Sem alerta fixo (teste 360-2): o de "ninguém é avisado" é da gestão.
    assert fabrica.ler(c, '/api/v1/avisos') == {'avisos': [], 'nao_lidos': 0, 'fixos': [],
                                                'quem_pode_cuidar': []}
    assert fabrica.ler(c, '/api/v1/conta/seguranca') == {'ativo': True}
    assert fabrica.ler(c, '/api/v1/trocar-senha') == {'primeiro_acesso': False, 'minimo': 8}
    assert fabrica.enviar(c, '/api/v1/avisos/ler-todos') == {'recados': [],
                                                             'destino': '/novo/avisos'}
    # No perfil do cliente, desligar a etapa nem chega à regra.
    so_da_equipe = {'error': MSG_SO_DA_EQUIPE}
    r = c.post('/api/v1/conta/seguranca/desativar', data={'senha': SENHA})
    assert r.status_code == 403 and r.get_json() == so_da_equipe
    assert _usuario(app_module, uid).totp_ativo
    assert fabrica.ler(c, '/api/v1/inicio', 403) == so_da_equipe
    assert fabrica.ler(c, '/api/v1/admin/usuarios', 403) == so_da_equipe
    assert c.get('/novo/admin/usuarios').status_code == 403


# ── O Início ──────────────────────────────────────────────────────────────

def test_o_inicio_traz_os_numeros_o_que_resolver_e_os_atalhos(app_module, auth_client):
    from app import User, db
    from facilities import tempo
    from facilities.chamados import servico as chs
    antes = {x['rotulo']: x['n'] for x in fabrica.ler(auth_client, '/api/v1/inicio')['numeros']}
    with app_module.app.app_context():
        admin = User.query.filter_by(email=ADMIN_EMAIL).one()
        # Operação sem ninguém na rota nem encarregado: quem abre escolhe a fila.
        ch = chs.abrir(admin, fabrica.local().id, 'Torneira pingando', prioridade='alta',
                       fila='manutencao')
        db.session.commit()
        chamado, numero, prazo = ch.id, ch.numero, ch.prazo
    hoje = tempo.agora().strftime('%d/%m/%Y')
    r = auth_client.get('/api/v1/inicio')
    assert r.status_code == 200 and r.headers['Cache-Control'] == 'no-store'
    d = r.get_json()
    assert d['recados'] == []
    assert d['primeiro_nome'] == 'Administrador' and d['perfil'] == 'Administrador'
    assert d['data'] in (hoje, tempo.agora().strftime('%d/%m/%Y'))
    assert d['locais_na_carteira'] is None                    # o administrador vê todos
    assert d['abrir_chamado'] == '/novo/chamados/novo' and d['fila'] == '/novo/demandas/'
    # Os números levam à fila já filtrada.
    assert [(x['rotulo'], x['url']) for x in d['numeros']] == [
        ('Atrasadas', '/novo/demandas/?situacao=atrasada'),
        ('Vencem hoje', '/novo/demandas/?situacao=hoje'),
        ('Cobranças do cliente', '/novo/demandas/?tipo=cobranca'),
        ('Chamados em aberto', '/novo/chamados/'),
        ('Visitas a fazer', '/novo/demandas/?tipo=visita'),
        ('Pedidos de insumo', '/novo/demandas/?tipo=insumo')]
    # O que resolver primeiro: o chamado aberto, com o prazo na hora de Brasília.
    p = d['primeiro'][0]
    assert p['situacao'] in ('hoje', 'no_prazo')              # conforme a hora em que roda
    assert p == {
        'situacao': p['situacao'],
        'situacao_rotulo': {'hoje': 'Vence hoje', 'no_prazo': 'No prazo'}[p['situacao']],
        'tipo_rotulo': 'Chamado', 'numero': numero, 'titulo': 'Torneira pingando',
        'local': 'Shopping Centro',
        'prazo': (prazo - timedelta(hours=3)).strftime('%d/%m %H:%M'),
        'link': f'/novo/chamados/{chamado}'}
    assert numero and re.fullmatch(r'\d\d/\d\d \d\d:\d\d', p['prazo'])
    # O chamado entrou na conta dele (e na de hoje, se o prazo cai hoje); nas outras, não.
    assert {x['rotulo']: x['n'] for x in d['numeros']} == {
        **antes, 'Chamados em aberto': antes['Chamados em aberto'] + 1,
        'Vencem hoje': antes['Vencem hoje'] + (1 if p['situacao'] == 'hoje' else 0)}
    assert [(x['nome'], x['url']) for x in d['atalhos']] == [
        ('Painel', '/novo/painel'), ('Chamados', '/novo/chamados/'),
        ('Passagem de turno', '/novo/passagem-de-turno/'),
        ('Rotina das operações', '/novo/rotas/'), ('Materiais e estoque', '/novo/materiais/')]
    assert all(x['icone'].startswith('bi-') and x['texto'] for x in d['atalhos'])
    # Os primeiros passos do administrador.
    assert d['administrador'] == {
        'empresas': '/novo/cadastros/empresas', 'clientes': '/novo/cadastros/clientes',
        'estados': '/novo/cadastros/estados', 'locais': LOCAIS, 'pessoas': PESSOAS}
    # Todo endereço que o Início entrega abre uma tela.
    for url in ([d['abrir_chamado'], d['fila'], p['link']] + list(d['administrador'].values())
                + [x['url'] for x in d['numeros'] + d['atalhos']]):
        assert auth_client.get(url).status_code == 200, url


def test_o_inicio_de_quem_tem_carteira(app_module):
    _pessoa(app_module, 'inicio.sup@trino.com', 'supervisor', locais=['Shopping Centro'],
            nome='Sara Supervisora')
    c = fabrica.entrar(app_module, 'inicio.sup@trino.com')
    d = fabrica.ler(c, '/api/v1/inicio')
    assert d['primeiro_nome'] == 'Sara' and d['perfil'] == 'Supervisor'
    assert d['locais_na_carteira'] == 1          # a tela escreve "1 local(is) na sua carteira"
    assert d['administrador'] is None            # sem os primeiros passos do administrador
    assert d['abrir_chamado'] == '/novo/chamados/novo'
    assert [x['nome'] for x in d['atalhos']] == [
        'Painel', 'Chamados', 'Passagem de turno', 'Rotina das operações', 'Materiais e estoque']
    assert [x['rotulo'] for x in d['numeros']] == [
        'Atrasadas', 'Vencem hoje', 'Cobranças do cliente', 'Chamados em aberto',
        'Visitas a fazer', 'Pedidos de insumo']
    assert d['recados'] == []


# ── Os avisos ─────────────────────────────────────────────────────────────

def _aviso(app_module, uid, titulo, link='/chamados/', status='unread', quando=None):
    from app import db
    from facilities.core.models import Notification
    with app_module.app.app_context():
        n = Notification(user_id=uid, title=titulo, message='m ' + titulo, link=link,
                         status=status)
        if quando is not None:
            n.created_at = quando
        db.session.add(n)
        db.session.commit()
        return n.id


def _situacao_dos_avisos(app_module, *ids):
    from app import db
    from facilities.core.models import Notification
    with app_module.app.app_context():
        return [db.session.get(Notification, x).status for x in ids]


def test_os_avisos_sao_os_da_pessoa_do_mais_novo_ao_mais_velho(app_module, auth_client):
    uid = _admin_id(app_module)
    quando = datetime(2026, 11, 3, 15, 30)             # em UTC; em Brasília, 12:30
    lido = _aviso(app_module, uid, 'Lido', status='read', quando=quando)
    novo = _aviso(app_module, uid, 'Novo', quando=quando + timedelta(minutes=5))
    outro = _pessoa(app_module, 'aviso.outro@trino.com')
    _aviso(app_module, outro, 'De outra pessoa')
    r = auth_client.get('/api/v1/avisos')
    assert r.status_code == 200 and r.headers['Cache-Control'] == 'no-store'
    assert r.get_json() == {
        'avisos': [{'id': novo, 'titulo': 'Novo', 'mensagem': 'm Novo', 'nao_lido': True,
                    'em': '03/11/2026 12:35'},
                   {'id': lido, 'titulo': 'Lido', 'mensagem': 'm Lido', 'nao_lido': False,
                    'em': '03/11/2026 12:30'}],
        'nao_lidos': 1,                                # o "Marcar todos como lidos" aparece
        # Os alertas fixos (teste 360-2): nenhum chamado ou demanda sem aviso.
        'fixos': [], 'quem_pode_cuidar': []}
    # O sino da casca conta os mesmos.
    assert fabrica.ler(auth_client, '/api/v1/eu')['avisos_nao_lidos'] == 1


def test_abrir_o_aviso_e_marcar_todos_como_lidos(app_module, auth_client):
    uid = _admin_id(app_module)
    a1 = _aviso(app_module, uid, 'Um', link='/passagem-de-turno/')
    a2 = _aviso(app_module, uid, 'Dois', link='/chamados/5')
    a3 = _aviso(app_module, uid, 'Três', link='//outro.site/x')
    # Abrir marca como lido e leva ao link do aviso, já na tela nova; o link
    # de fora vira a lista dos avisos.
    for aviso, destino in ((a1, '/novo/passagem-de-turno/'), (a2, '/novo/chamados/5'),
                           (a3, '/novo/avisos')):
        assert fabrica.enviar(auth_client, f'/api/v1/avisos/{aviso}/abrir') == {
            'recados': [], 'destino': destino}
    assert _situacao_dos_avisos(app_module, a1, a2, a3) == ['read'] * 3
    # O aviso de outra pessoa: 404, e ele continua não lido.
    outro = _aviso(app_module, _pessoa(app_module, 'aviso.b@trino.com'), 'Alheio')
    r = auth_client.post(f'/api/v1/avisos/{outro}/abrir')
    assert r.status_code == 404 and r.is_json
    a4 = _aviso(app_module, uid, 'Quatro')
    a5 = _aviso(app_module, uid, 'Cinco')
    assert fabrica.ler(auth_client, '/api/v1/avisos')['nao_lidos'] == 2
    assert fabrica.enviar(auth_client, '/api/v1/avisos/ler-todos') == {
        'recados': [], 'destino': '/novo/avisos'}
    assert _situacao_dos_avisos(app_module, a4, a5, outro) == ['read', 'read', 'unread']
    assert fabrica.ler(auth_client, '/api/v1/avisos')['nao_lidos'] == 0


# ── A segunda etapa ───────────────────────────────────────────────────────

CODIGO_NOVO = '/api/v1/conta/seguranca/codigo-novo'
ATIVAR = '/api/v1/conta/seguranca/ativar'
DESATIVAR = '/api/v1/conta/seguranca/desativar'
ATIVADA = ('Segunda etapa ativada. A partir de agora, o login pede a senha e o código do '
           'aplicativo.')


def test_a_leitura_nunca_traz_o_segredo(app_module):
    uid = _pessoa(app_module, 'mfa.leitura@trino.com', 'pleno')
    c = fabrica.entrar(app_module, 'mfa.leitura@trino.com')
    r = c.get('/api/v1/conta/seguranca')
    assert r.get_json() == {'ativo': False} and r.headers['Cache-Control'] == 'no-store'
    assert _usuario(app_module, uid).totp_segredo is None      # ler não sorteia nada
    # Só o envio que prepara traz o segredo (o pendente desta sessão), sem cópia.
    r = c.post(CODIGO_NOVO)
    assert r.status_code == 200 and r.headers['Cache-Control'] == 'no-store'
    novo = r.get_json()['novo']
    segredo = novo['segredo']
    assert re.fullmatch(r'[A-Z2-7]{16,}', segredo)
    assert segredo == _usuario(app_module, uid).totp_segredo
    assert novo['qr'].startswith('<svg') and '<script' not in novo['qr']
    # Pedir de novo, na mesma sessão, traz o MESMO (o que o celular já leu).
    assert fabrica.enviar(c, CODIGO_NOVO)['novo']['segredo'] == segredo
    assert _flashes(c) == []
    for url in ('/api/v1/conta/seguranca', '/api/v1/eu', '/novo/conta/seguranca',
                '/api/v1/trocar-senha'):
        assert segredo not in c.get(url).get_data(as_text=True), url
    assert fabrica.ler(c, '/api/v1/conta/seguranca') == {'ativo': False}


def test_ativar_a_segunda_etapa_gira_a_sessao(app_module):
    from facilities.core import totp
    uid = _pessoa(app_module, 'mfa.ativar@trino.com', 'pleno')
    c = fabrica.entrar(app_module, 'mfa.ativar@trino.com')
    outro = fabrica.entrar(app_module, 'mfa.ativar@trino.com')
    # Sem segredo preparado: volta à tela, sem recado, e nada muda.
    assert fabrica.enviar(c, ATIVAR, {'codigo': '123456', 'senha': SENHA}) == {
        'recados': [], 'destino': SEGURANCA}
    assert not _usuario(app_module, uid).totp_ativo
    segredo = fabrica.enviar(c, CODIGO_NOVO)['novo']['segredo']
    # Código errado: a recusa, com a frase; segue desligada.
    _recusado(c, ATIVAR, {'codigo': '000000', 'senha': SENHA},
              'O código não confere. Confira se o aplicativo leu o QR desta tela e digite '
              'o código que aparece agora.', SEGURANCA)
    assert not _usuario(app_module, uid).totp_ativo
    epoca = _usuario(app_module, uid).session_epoch or 0
    r, j = _envio(c, ATIVAR, json={'codigo': totp.codigo(segredo), 'senha': SENHA})
    assert r.status_code == 200 and j == _sucesso(ATIVADA, SEGURANCA)
    u = _usuario(app_module, uid)
    assert u.totp_ativo and u.totp_segredo == segredo and u.session_epoch == epoca + 1
    # Este aparelho segue logado (a sessão girou); o outro caiu.
    assert c.get('/api/v1/conta/seguranca').get_json() == {'ativo': True}
    assert outro.get('/api/v1/eu').status_code == 401
    # Ativada: nenhum segredo novo, e a marca dele saiu da sessão.
    assert c.post(CODIGO_NOVO).get_json() == {'novo': None}
    with c.session_transaction() as s:
        assert '_totp_novo' not in s


def test_ativar_pede_a_senha_atual(app_module):
    """Ativar a segunda etapa pede a senha atual (auditoria da Fase 6a): só
    com a sessão (um cookie copiado, um computador aberto), ninguém cadastra
    o próprio autenticador e tranca o dono fora. Sem a senha, ou com ela
    errada, nada muda, mesmo com o código certo; o erro conta no MESMO
    contador do login, e o 5º bloqueia e derruba a sessão."""
    from facilities.core import totp
    from facilities.core.auth import MSG_LOGIN_RECUSADO
    uid = _pessoa(app_module, 'mfa.senha@trino.com', 'pleno')
    c = fabrica.entrar(app_module, 'mfa.senha@trino.com')
    outro = fabrica.entrar(app_module, 'mfa.senha@trino.com')
    segredo = fabrica.enviar(c, CODIGO_NOVO)['novo']['segredo']
    sem_senha = {'codigo': totp.codigo(segredo)}
    errada = {'codigo': totp.codigo(segredo), 'senha': 'errada'}
    for erros, dados in enumerate((sem_senha, errada, sem_senha, errada), start=1):
        _recusado(c, ATIVAR, dados, 'A senha atual não confere.', SEGURANCA)
        u = _usuario(app_module, uid)
        assert not u.totp_ativo and u.failed_login_count == erros
    assert outro.get('/api/v1/eu').status_code == 200        # ninguém caiu
    r, j = _envio(c, ATIVAR, data=errada)                    # o 5º: bloqueia
    assert r.status_code == 400 and j == {'destino': '/login', 'error': MSG_LOGIN_RECUSADO}
    u = _usuario(app_module, uid)
    assert not u.totp_ativo and u.lockout_until is not None
    assert c.get('/api/v1/eu').status_code == 401
    assert outro.get('/api/v1/eu').status_code == 401        # as outras sessões também
    # O recado ficou para a tela de login.
    assert MSG_LOGIN_RECUSADO in _texto(c.get('/login').get_data(as_text=True))


def test_o_segredo_pendente_nunca_vai_no_cookie(app_module):
    """O cookie da sessão é assinado, não cifrado: o segredo mostrado para
    cadastrar não vai nele, nem antes nem depois de ativar. Ele fica pendente
    na linha da pessoa (``totp_segredo`` com ``totp_ativo`` falso), que o
    login ignora; na sessão, só a marca."""
    from app import User, db
    from facilities.core import totp
    from tests.test_cifra_campos import _bruto
    uid = _pessoa(app_module, 'mfa.cookie@trino.com', 'pleno')
    c = fabrica.entrar(app_module, 'mfa.cookie@trino.com')
    segredo = fabrica.enviar(c, CODIGO_NOVO)['novo']['segredo']
    assert segredo and segredo not in _cookie_da_sessao(c)
    assert '_totp_novo' in _cookie_da_sessao(c)                # a marca, não o segredo
    assert fabrica.enviar(c, CODIGO_NOVO)['novo']['segredo'] == segredo
    assert segredo not in _cookie_da_sessao(c)
    # Pendente na linha da pessoa, cifrado no banco; o login segue só com a senha.
    u = _usuario(app_module, uid)
    assert u.totp_segredo == segredo and not u.totp_ativo
    with app_module.app.app_context():
        assert segredo not in (_bruto('users', 'totp_segredo', uid) or '')
    outro = app_module.app.test_client()
    r = outro.post('/login', data={'email': 'mfa.cookie@trino.com', 'password': SENHA})
    assert r.status_code == 302 and '/login/codigo' not in r.headers['Location']
    # A outra sessão pediu o código: sorteia o dela, e o desta deixa de valer
    # (quem viu um segredo noutra sessão não sabe o que o dono ativa).
    s2 = fabrica.enviar(outro, CODIGO_NOVO)['novo']['segredo']
    assert s2 and s2 != segredo
    assert fabrica.enviar(c, ATIVAR, {'codigo': totp.codigo(segredo), 'senha': SENHA}) == {
        'recados': [], 'destino': SEGURANCA}
    assert not _usuario(app_module, uid).totp_ativo
    segredo = fabrica.enviar(c, CODIGO_NOVO)['novo']['segredo']
    assert segredo != s2 and _usuario(app_module, uid).totp_segredo == segredo
    assert fabrica.enviar(c, ATIVAR, {'codigo': totp.codigo(segredo), 'senha': SENHA}) == \
        _sucesso(ATIVADA, SEGURANCA)
    u = _usuario(app_module, uid)
    assert u.totp_ativo and u.totp_segredo == segredo
    assert segredo not in _cookie_da_sessao(c) and '_totp_novo' not in _cookie_da_sessao(c)
    # Ativada: pedir o código de novo não mexe no segredo ativo.
    assert fabrica.enviar(c, CODIGO_NOVO) == {'novo': None}
    with app_module.app.app_context():
        assert db.session.get(User, uid).totp_segredo == segredo


def test_desativar_a_segunda_etapa(app_module):
    from facilities.core import totp
    uid = _pessoa(app_module, 'mfa.desativar@trino.com', 'encarregado')

    def ligar():
        from app import User, db
        with app_module.app.app_context():
            u = db.session.get(User, uid)
            u.totp_ativo, u.totp_segredo, u.totp_ultimo_passo = True, totp.novo_segredo(), None
            u.failed_login_count = 0
            db.session.commit()
    c = fabrica.entrar(app_module, 'mfa.desativar@trino.com')
    ligar()
    # A senha errada: a recusa, e o erro conta no contador do login.
    _recusado(c, DESATIVAR, {'senha': 'errada'}, 'A senha não confere.', SEGURANCA)
    u = _usuario(app_module, uid)
    assert u.totp_ativo and u.failed_login_count == 1
    assert fabrica.enviar(c, DESATIVAR, {'senha': SENHA}) == \
        _sucesso('Segunda etapa desativada.', SEGURANCA)
    u = _usuario(app_module, uid)
    assert not u.totp_ativo and u.totp_segredo is None
    ligar()
    r, j = _envio(c, DESATIVAR, json={'senha': SENHA})         # o corpo em JSON, igual
    assert r.status_code == 200 and j == _sucesso('Segunda etapa desativada.', SEGURANCA)
    u = _usuario(app_module, uid)
    assert not u.totp_ativo and u.totp_segredo is None
    # Obrigatória no perfil: o aviso, e nada muda.
    ligar()
    app_module.app.config['MFA_OBRIGATORIO_GESTAO'] = True
    with app_module.app.app_context():
        from app import User, db
        db.session.get(User, uid).role = 'pleno'
        db.session.commit()
    assert fabrica.enviar(c, DESATIVAR, {'senha': SENHA}) == {
        'recados': [{'tipo': 'warning', 'texto':
                     'No seu perfil a segunda etapa é obrigatória e não pode ser desligada. '
                     'Trocou de celular? Peça ao administrador para zerar o código e '
                     'cadastre de novo.'}],
        'destino': SEGURANCA}
    u = _usuario(app_module, uid)
    assert u.totp_ativo and u.totp_segredo


# ── Trocar a senha ────────────────────────────────────────────────────────

def test_trocar_a_senha_recusa_com_a_frase(app_module):
    uid = _pessoa(app_module, 'senha.recusa@trino.com', 'supervisor')
    c = fabrica.entrar(app_module, 'senha.recusa@trino.com')
    casos = [
        ({'atual': SENHA, 'nova': 'curta', 'confirma': 'curta'},
         'A senha nova precisa ter pelo menos 8 caracteres.'),
        ({'atual': SENHA, 'nova': 'Uma-senha-boa-9', 'confirma': 'Outra-senha-boa-9'},
         'A confirmação não é igual à senha nova.'),
        ({'atual': SENHA, 'nova': SENHA, 'confirma': SENHA},
         'A senha nova precisa ser diferente da atual.'),
        ({'atual': SENHA, 'nova': '12345678', 'confirma': '12345678'},
         'Essa senha é das primeiras que alguém tenta. Escolha outra.'),
        ({'atual': 'errada', 'nova': 'Uma-senha-boa-9', 'confirma': 'Uma-senha-boa-9'},
         'A senha atual não confere.'),
    ]
    for dados, frase in casos:
        # Fica na tela da troca: sem endereço de volta.
        _recusado(c, '/api/v1/trocar-senha', dados, frase, None)
    u = _usuario(app_module, uid)
    assert u.check_password(SENHA)
    assert u.failed_login_count == 1             # só a senha atual errada conta


def test_trocar_a_senha_gira_a_sessao(app_module):
    uid = _pessoa(app_module, 'senha.troca@trino.com', 'supervisor')
    c = fabrica.entrar(app_module, 'senha.troca@trino.com')
    outro = fabrica.entrar(app_module, 'senha.troca@trino.com')
    epoca = _usuario(app_module, uid).session_epoch or 0
    r, j = _envio(c, '/api/v1/trocar-senha', json={'atual': SENHA, 'nova': 'Nova-senha-do-teste-7',
                                                   'confirma': 'Nova-senha-do-teste-7'})
    assert r.status_code == 200 and j == _sucesso('Senha trocada.', '/novo/')
    u = _usuario(app_module, uid)
    assert u.check_password('Nova-senha-do-teste-7') and u.session_epoch == epoca + 1
    assert not u.must_change_password
    assert c.get('/api/v1/trocar-senha').status_code == 200        # este aparelho segue
    assert outro.get('/api/v1/eu').status_code == 401              # o outro caiu
    # De novo, com o corpo de formulário: gira outra vez e este aparelho segue.
    assert fabrica.enviar(c, '/api/v1/trocar-senha', {
        'atual': 'Nova-senha-do-teste-7', 'nova': 'Mais-uma-senha-8',
        'confirma': 'Mais-uma-senha-8'}) == _sucesso('Senha trocada.', '/novo/')
    u = _usuario(app_module, uid)
    assert u.check_password('Mais-uma-senha-8') and u.session_epoch == epoca + 2
    assert c.get('/api/v1/trocar-senha').status_code == 200


def test_a_senha_errada_conta_num_contador_so(app_module):
    """A senha atual errada (trocar a senha, desligar o código) conta num
    contador só — o do banco, o mesmo do login: 5 erros, somando os envios,
    bloqueiam a conta e derrubam a sessão. Com um contador por envio, quem
    roubou a sessão teria mais tentativas."""
    from facilities.core.auth import MSG_LOGIN_RECUSADO
    uid = _pessoa(app_module, 'senha.bloqueio@trino.com', 'encarregado')
    c = fabrica.entrar(app_module, 'senha.bloqueio@trino.com')
    errada = {'atual': 'errada', 'nova': 'Uma-senha-boa-9', 'confirma': 'Uma-senha-boa-9'}
    for _ in range(2):
        _recusado(c, '/api/v1/trocar-senha', errada, 'A senha atual não confere.', None)
    for _ in range(2):
        _recusado(c, DESATIVAR, {'senha': 'errada'}, 'A senha não confere.', SEGURANCA)
    assert _usuario(app_module, uid).failed_login_count == 4
    r, j = _envio(c, '/api/v1/trocar-senha', data=errada)      # o 5º: bloqueia
    assert r.status_code == 400 and j == {'destino': '/login', 'error': MSG_LOGIN_RECUSADO}
    u = _usuario(app_module, uid)
    assert u.lockout_until is not None and u.failed_login_count == 0
    assert u.check_password(SENHA)
    assert c.get('/api/v1/eu').status_code == 401
    # O recado ficou para a tela de login.
    assert MSG_LOGIN_RECUSADO in _texto(c.get('/login').get_data(as_text=True))


def test_nenhuma_das_rotas_tem_limite_proprio(app_module):
    """A proteção da senha é o bloqueio da conta (acima), que vale somando
    todos os envios: nenhuma rota da conta ou da administração tem limite
    próprio do Flask-Limiter, que contaria por rota."""
    from facilities.extensions import limiter
    marcadas = {k.rsplit('.', 1)[-1] for k in limiter.limit_manager._decorated_limits}
    novas = {f.rsplit('.', 1)[-1] for f in app_module.app.view_functions
             if f.startswith('api_v1.') and getattr(app_module.app.view_functions[f], '__module__', '')
             in MODULOS}
    assert len(novas) >= 18
    assert not novas & marcadas


# ── Pessoas ──────────────────────────────────────────────────────────────

def test_a_lista_das_pessoas_traz_o_cadastro_o_alcance_e_a_cadeia(app_module, auth_client):
    from app import User, db
    sup = _pessoa(app_module, 'lista.sup@trino.com', 'supervisor', nome='Sueli Supervisora')
    enc = _pessoa(app_module, 'lista.enc@trino.com', 'encarregado', locais=['Shopping Centro'],
                  nome='Eva Encarregada')
    with app_module.app.app_context():
        u = db.session.get(User, enc)
        u.superior_id = sup
        u.totp_ativo = True
        db.session.commit()
        local = fabrica.local().id
        # A ordem é a do banco (ORDER BY name, que segue a collation do
        # Postgres: en_US ignora espaço e caixa; o sorted() do Python não).
        no_banco = [(p.name, bool(p.is_active)) for p in
                    User.query.filter(User.is_deleted.is_(False))
                    .order_by(User.is_active.desc(), User.name)]
        superiores = [p.name for p in
                      User.query.filter(User.is_deleted.is_(False), User.is_active.is_(True),
                                        User.role.in_(('gerente', 'pleno', 'supervisor')))
                      .order_by(User.name)]
    admin = _admin_id(app_module)
    r = auth_client.get('/api/v1/admin/usuarios')
    assert r.status_code == 200 and r.headers['Cache-Control'] == 'no-store'
    d = r.get_json()
    assert [(p['nome'], p['ativo']) for p in d['pessoas']] == no_banco
    por_id = {p['id']: p for p in d['pessoas']}
    assert por_id[enc] == {
        'id': enc, 'nome': 'Eva Encarregada', 'email': 'lista.enc@trino.com',
        'perfil': 'encarregado', 'perfil_rotulo': 'Encarregado', 'ativo': True,
        # Teste 360-3: a conta de convite ainda não aceito vem marcada.
        'convite_pendente': False,
        'todos_os_locais': False, 'superior_id': sup, 'cliente_id': None, 'locais': [local],
        # Teste 360 (26/12/2026): os nomes dos locais na lista e o "Ver como".
        'locais_nomes': ['Shopping Centro'], 'pode_ver_como': True,
        # Teste 360-2: só a conta de cliente é vista "só para ver".
        'ver_como_so_ver': False,
        'permissoes': [], 'segunda_etapa': True, 'propria': False,
        'alcance': '1 local(is) direto(s)',
        'cadeia': [{'nome': 'Sueli Supervisora', 'perfil': 'Supervisor'}]}
    assert por_id[sup]['alcance'] == '0 local(is) direto(s)' and por_id[sup]['cadeia'] == []
    assert not por_id[sup]['segunda_etapa']
    eu = por_id[admin]
    assert (eu['perfil'], eu['alcance'], eu['propria']) == ('master', 'todos os locais', True)
    # A própria conta não entra no "Ver como"; sem uso, o registro vem vazio.
    assert eu['pode_ver_como'] is False and d['ver_como'] == []
    # Quem pode ser superior: gerente, coordenador e supervisor ativos — e o
    # encarregado, que só vale para o ASG (a tela o mostra só nesse caso).
    assert [s['nome'] for s in d['superiores'] if s['papel'] != 'encarregado'] == superiores
    assert {'id': sup, 'nome': 'Sueli Supervisora', 'perfil': 'Supervisor',
            'papel': 'supervisor', 'pendente': False} in d['superiores']
    assert all(s['perfil'] == 'Encarregado' for s in d['superiores']
               if s['papel'] == 'encarregado')
    assert [s['papel'] for s in d['superiores'] if s['id'] == enc] == ['encarregado']
    assert d['perfis'] == [
        ['master', 'Administrador'], ['visualizador', 'Diretoria (só leitura)'],
        ['gerente', 'Gerente'], ['pleno', 'Coordenador'], ['supervisor', 'Supervisor'],
        ['encarregado', 'Encarregado'], ['asg', 'ASG'],
        ['tecnico', 'Técnico de manutenção'], ['cliente', 'Cliente (portal do cliente)']]
    assert [k for k, _ in d['permissoes']] == ['diario_config']
    assert {'id': local, 'nome': 'Shopping Centro', 'ativo': True} in d['locais']
    assert d['clientes'] == []
    # Nem a senha nem o hash dela, de ninguém.
    corpo = r.get_data(as_text=True)
    assert 'password' not in corpo and 'pbkdf2' not in corpo and 'scrypt' not in corpo


def test_cadastrar_a_senha_so_na_resposta_do_envio(app_module, auth_client):
    """A senha temporária vai só na resposta do envio que a cria (no-store),
    sem recado: o recado passaria pelo cookie da sessão."""
    from app import User
    fabrica.CRIADAS.add('nova.pessoa@trino.com')
    r, j = _envio(auth_client, '/api/v1/admin/usuarios', data={
        'name': 'Pessoa Nova', 'email': 'NOVA.pessoa@trino.com', 'role': 'supervisor',
        'clients': [str(fabrica_local_id(app_module))]})
    assert r.status_code == 200 and r.headers['Cache-Control'] == 'no-store'
    assert set(j) == {'recados', 'destino', 'senha'}
    assert j['recados'] == [] and j['destino'] == PESSOAS
    senha = j['senha']['senha']
    assert j['senha']['texto'] == (f'Cadastro de Pessoa Nova criado. Senha temporária: {senha} — '
                                   'entregue pessoalmente; no primeiro acesso o sistema pede uma '
                                   'senha nova.')
    assert re.fullmatch(r'[a-km-zA-HJ-NP-Z2-9]{12}', senha)
    # Nada no cookie da sessão: nem a senha, nem recado.
    assert senha not in _cookie_da_sessao(auth_client)
    assert 'Senha tempor' not in _cookie_da_sessao(auth_client)
    assert _flashes(auth_client) == []
    with app_module.app.app_context():
        u = User.query.filter_by(email='nova.pessoa@trino.com').one()
        assert u.role == 'supervisor' and u.must_change_password and len(u.clients) == 1
        assert u.check_password(senha)
    # As leituras seguintes não a trazem.
    for url in ('/api/v1/admin/usuarios', '/novo/admin/usuarios', '/api/v1/inicio', '/api/v1/eu'):
        assert senha not in auth_client.get(url).get_data(as_text=True), url
    # No primeiro acesso, o sistema pede uma senha nova.
    novo = app_module.app.test_client()
    r = novo.post('/login', data={'email': 'nova.pessoa@trino.com', 'password': senha})
    assert r.status_code == 302 and r.headers['Location'] == '/novo/trocar-senha'


def test_a_senha_temporaria_nunca_passa_pelo_cookie(app_module, auth_client):
    """O cookie da sessão é assinado, não cifrado: quem o copia lê o que vai
    nele. A senha temporária (cadastrar e gerar) não vai."""
    uid = _pessoa(app_module, 'cookie.alvo@trino.com', 'encarregado', nome='Cora')
    fabrica.CRIADAS.add('cookie.um@trino.com')
    vistas = []
    for url, dados in (('/api/v1/admin/usuarios', {'name': 'Um', 'email': 'cookie.um@trino.com'}),
                       (f'/api/v1/admin/usuarios/{uid}/nova-senha', ADM)):
        vistas.append(fabrica.enviar(auth_client, url, dados)['senha']['senha'])
        # Nem a senha nem o recado dela no cookie (antes ia no recado).
        assert 'Senha tempor' not in _cookie_da_sessao(auth_client), url
    assert all(vistas) and len(set(vistas)) == 2
    bruto = _cookie_da_sessao(auth_client)
    assert '_user_id' in bruto                  # o cookie foi lido mesmo
    for senha in vistas:
        assert senha not in bruto
    # A leitura seguinte (a lista, e o Início, que mostra os recados
    # guardados) também não a traz.
    for url in ('/api/v1/admin/usuarios', '/api/v1/inicio'):
        corpo = auth_client.get(url).get_data(as_text=True)
        assert not any(s in corpo for s in vistas), url


def test_a_senha_temporaria_nao_vale_para_a_propria_conta(app_module, auth_client):
    """Gerar a senha temporária da PRÓPRIA conta derrubava a sessão e mostrava
    a senha nova na tela de login. Recusa, com o caminho ("Trocar senha");
    nada muda e a sessão segue."""
    from facilities.core.admin import MSG_SENHA_PROPRIA
    admin = _admin_id(app_module)
    antes = _usuario(app_module, admin)
    assert MSG_SENHA_PROPRIA == ('A senha temporária é só para outras pessoas. Para mudar a '
                                 'sua, use "Trocar senha", no menu da sua conta.')
    _recusado(auth_client, f'/api/v1/admin/usuarios/{admin}/nova-senha', ADM,
              MSG_SENHA_PROPRIA, PESSOAS)
    depois = _usuario(app_module, admin)
    assert depois.password_hash == antes.password_hash and not depois.must_change_password
    assert depois.session_epoch == antes.session_epoch and depois.failed_login_count == 0
    # A tela sabe qual é a própria linha (mostra o caminho em vez do botão) e
    # para onde o "Trocar senha" leva.
    eu = fabrica.ler(auth_client, '/api/v1/eu')
    assert eu['id'] == admin and eu['links']['trocar_senha'] == '/novo/trocar-senha'
    pessoas = fabrica.ler(auth_client, '/api/v1/admin/usuarios')['pessoas']
    assert [p['propria'] for p in pessoas if p['id'] == admin] == [True]
    assert not any(p['propria'] for p in pessoas if p['id'] != admin)


def fabrica_local_id(app_module):
    with app_module.app.app_context():
        return fabrica.local().id


def test_cadastrar_e_editar_pessoas(app_module, auth_client):
    from app import User
    _pessoa(app_module, 'existe@trino.com', 'encarregado')
    for dados, frase in (
            ({'name': '', 'email': 'a@b.com'}, 'Informe o nome.'),
            ({'name': 'X', 'email': 'sem-arroba'}, 'Informe um e-mail válido.'),
            ({'name': 'X', 'email': 'existe@trino.com'}, 'Já existe uma pessoa com este e-mail.'),
            ({'name': 'X', 'email': 'cli.sem@trino.com', 'role': 'cliente'},
             'Escolha de qual cliente é esta pessoa.')):
        _recusado(auth_client, '/api/v1/admin/usuarios', dados, frase, PESSOAS)
    with app_module.app.app_context():
        assert User.por_email('a@b.com') is None and User.por_email('cli.sem@trino.com') is None
        assert User.query.filter_by(email='existe@trino.com').count() == 1
    admin = _admin_id(app_module)
    # Tirar o próprio acesso de administrador: recusa.
    _recusado(auth_client, f'/api/v1/admin/usuarios/{admin}',
              {'name': 'Administrador', 'email': ADMIN_EMAIL, 'role': 'pleno', 'is_active': '1'},
              'Você não pode tirar o seu próprio acesso de administrador.', PESSOAS)
    assert _usuario(app_module, admin).role == 'master'
    uid = _pessoa(app_module, 'editar@trino.com', 'encarregado', nome='Edu')
    outro = fabrica.entrar(app_module, 'editar@trino.com')
    assert fabrica.enviar(auth_client, f'/api/v1/admin/usuarios/{uid}', {
        'name': 'Edu Editado', 'email': 'editar@trino.com', 'role': 'tecnico', 'is_active': '1',
        'permissoes': ['diario_config', 'inventada']}) == \
        _sucesso('Cadastro de Edu Editado atualizado.', PESSOAS)
    u = _usuario(app_module, uid)
    assert u.name == 'Edu Editado' and u.role == 'tecnico' and u.permissions == ['diario_config']
    assert outro.get('/api/v1/eu').status_code == 200
    # Desativar (o corpo em JSON, sem o "ativo") derruba as sessões abertas.
    r, j = _envio(auth_client, f'/api/v1/admin/usuarios/{uid}', json={
        'name': 'Edu Editado', 'email': 'editar@trino.com', 'role': 'tecnico'})
    assert r.status_code == 200 and j == _sucesso('Cadastro de Edu Editado atualizado.', PESSOAS)
    assert not _usuario(app_module, uid).is_active
    assert outro.get('/api/v1/eu').status_code == 401
    r = auth_client.post('/api/v1/admin/usuarios/999999')
    assert r.status_code == 404 and r.is_json


def test_gerar_a_senha_temporaria_e_desligar_o_codigo(app_module, auth_client):
    from app import User, db
    uid = _pessoa(app_module, 'perdeu@trino.com', 'encarregado', nome='Pedro')
    sessao = fabrica.entrar(app_module, 'perdeu@trino.com')
    r, j = _envio(auth_client, f'/api/v1/admin/usuarios/{uid}/nova-senha', data=ADM)
    assert r.status_code == 200 and r.headers['Cache-Control'] == 'no-store'
    assert j['recados'] == [] and j['destino'] == PESSOAS
    senha = j['senha']['senha']
    assert j['senha']['texto'] == f'Senha temporária de Pedro: {senha}'
    assert _flashes(auth_client) == []
    u = _usuario(app_module, uid)
    assert u.check_password(senha) and u.must_change_password
    assert sessao.get('/api/v1/eu').status_code == 401         # as sessões abertas caem
    # Gerar de novo: outra senha, e a anterior deixa de valer.
    outra = fabrica.enviar(auth_client, f'/api/v1/admin/usuarios/{uid}/nova-senha',
                           ADM)['senha']['senha']
    u = _usuario(app_module, uid)
    assert outra != senha and u.check_password(outra) and not u.check_password(senha)
    with app_module.app.app_context():
        u = db.session.get(User, uid)
        u.totp_ativo, u.totp_segredo = True, 'JBSWY3DPEHPK3PXP'
        db.session.commit()
        epoca = u.session_epoch
    assert fabrica.enviar(auth_client, f'/api/v1/admin/usuarios/{uid}/desligar-codigo', ADM) == \
        _sucesso('Segunda etapa de Pedro desligada. No próximo login ela entra só com a senha '
                 'e pode ativar de novo em "Segurança da conta".', PESSOAS)
    u = _usuario(app_module, uid)
    assert not u.totp_ativo and u.totp_segredo is None
    assert u.session_epoch == epoca + 1          # quem achou o celular não continua dentro
    r = auth_client.post('/api/v1/admin/usuarios/999999/nova-senha', data=ADM)
    assert r.status_code == 404 and r.is_json


def test_as_acoes_sensiveis_pedem_a_senha_do_administrador(app_module):
    """"Gerar senha temporária" e "Desligar a segunda etapa" entregam a conta
    de outra pessoa (inclusive a de outro administrador): pedem a senha do
    PRÓPRIO administrador. Sem ela, ou errada, nada muda; o erro conta no
    bloqueio da conta DELE (o mesmo contador do login), e o 5º bloqueia e
    derruba a sessão."""
    from app import User, db
    from facilities.core.auth import MSG_LOGIN_RECUSADO
    from facilities.core.admin import MSG_SENHA_DO_ADMIN
    adm_id = _pessoa(app_module, 'adm.dois@trino.com', 'master', nome='Outro Admin')
    alvo = _pessoa(app_module, 'alvo.adm@trino.com', 'master', nome='Alvo Admin')
    with app_module.app.app_context():
        u = db.session.get(User, alvo)
        u.totp_ativo, u.totp_segredo = True, 'JBSWY3DPEHPK3PXP'
        db.session.commit()
    hash_antes = _usuario(app_module, alvo).password_hash
    nova_senha = f'/api/v1/admin/usuarios/{alvo}/nova-senha'
    desligar = f'/api/v1/admin/usuarios/{alvo}/desligar-codigo'

    def intacto():
        u = _usuario(app_module, alvo)
        return u.password_hash == hash_antes and not u.must_change_password and u.totp_ativo

    def reabrir(erros):
        """A conta do administrador desbloqueada e logada de novo, com
        ``erros`` de senha já contados (entrar zera o contador)."""
        def contar(n):
            with app_module.app.app_context():
                a = db.session.get(User, adm_id)
                a.lockout_until, a.failed_login_count = None, n
                db.session.commit()
        contar(0)
        c = fabrica.entrar(app_module, 'adm.dois@trino.com')
        contar(erros)
        return c

    c = fabrica.entrar(app_module, 'adm.dois@trino.com')
    assert MSG_SENHA_DO_ADMIN == 'A sua senha não confere. Nada foi alterado.'
    erros = 0
    for url in (nova_senha, desligar):
        for dados in ({}, {'senha_atual': 'errada'}):
            _recusado(c, url, dados, MSG_SENHA_DO_ADMIN, PESSOAS)
            erros += 1
            assert _usuario(app_module, adm_id).failed_login_count == erros and intacto()
    # O 5º erro (no desligar o código): a conta do administrador bloqueia e a
    # sessão dele cai; o recado fica para o login.
    r, j = _envio(c, desligar, data={'senha_atual': 'x'})
    assert r.status_code == 400 and j == {'destino': '/login', 'error': MSG_LOGIN_RECUSADO}
    assert _usuario(app_module, adm_id).lockout_until is not None and intacto()
    assert c.get('/api/v1/eu').status_code == 401
    assert MSG_LOGIN_RECUSADO in _texto(c.get('/login').get_data(as_text=True))
    # No "gerar senha", do mesmo jeito: o 5º erro leva ao login, sem senha na resposta.
    c = reabrir(erros=4)
    r, j = _envio(c, nova_senha, data={'senha_atual': 'errada'})
    assert r.status_code == 400 and j == {'destino': '/login', 'error': MSG_LOGIN_RECUSADO}
    assert _usuario(app_module, adm_id).lockout_until is not None and intacto()
    assert c.get('/api/v1/eu').status_code == 401
    # Com a senha certa, as duas ações valem para outro administrador também.
    c = reabrir(erros=0)
    certa = {'senha_atual': SENHA}
    r, j = _envio(c, desligar, data=certa)
    assert r.status_code == 200 and not _usuario(app_module, alvo).totp_ativo
    r, j = _envio(c, nova_senha, data=certa)
    assert r.status_code == 200 and _usuario(app_module, alvo).check_password(j['senha']['senha'])
    assert _usuario(app_module, adm_id).failed_login_count == 0


# ── Locais ───────────────────────────────────────────────────────────────

@pytest.fixture()
def apagar_locais(app_module):
    nomes = []
    yield nomes
    from app import Client, db
    with app_module.app.app_context():
        for c in Client.query.filter(Client.name.in_(nomes)):
            c.is_active, c.is_deleted = False, True
        db.session.commit()


def test_a_lista_dos_locais_traz_o_cadastro_e_os_links(app_module, auth_client):
    from app import Client, User
    from facilities.core.models import PERFIS_DE_GESTAO
    admin = _admin_id(app_module)
    ger = _pessoa(app_module, 'local.gestor@trino.com', 'gerente', nome='Gil Gestor')
    enc = _pessoa(app_module, 'local.enc@trino.com', 'encarregado', nome='Enzo Encarregado')
    with app_module.app.app_context():
        # A ordem é a do banco (os ativos antes; depois o nome, na collation dele).
        locais = Client.query.filter(Client.is_deleted.is_(False)).order_by(
            Client.is_active.desc(), Client.name).all()
        no_banco = [(c.name, bool(c.is_active)) for c in locais]
        cadastro = {c.id: (c.cost_center or '', c.endereco or '', c.responsible_user_id,
                           c.contratante_id, c.estado_id) for c in locais}
        gestores = [u.name for u in
                    User.query.filter(User.is_deleted.is_(False), User.is_active.is_(True),
                                      User.role.in_(PERFIS_DE_GESTAO)).order_by(User.name)]
        shopping = fabrica.local().id
    r = auth_client.get('/api/v1/admin/contratos')
    assert r.status_code == 200 and r.headers['Cache-Control'] == 'no-store'
    d = r.get_json()
    assert [(x['nome'], x['ativo']) for x in d['locais']] == no_banco
    assert {x['id']: (x['centro_de_custo'], x['endereco'], x['responsavel_id'], x['cliente_id'],
                      x['estado_id']) for x in d['locais']} == cadastro
    assert {'Shopping Centro', 'Hospital Norte', 'Condomínio Sul'} <= {x['nome'] for x in d['locais']}
    for x in d['locais']:
        # A estrutura e a configuração da passagem de cada local, nas telas novas.
        assert x['links'] == {
            'estrutura': f'/novo/cadastros/locais/{x["id"]}',
            'passagem': f'/novo/passagem-de-turno/configuracao?client_id={x["id"]}'}
        assert (x['cliente'], x['estado']) == (None, None)     # nenhum local vinculado
    um = next(x for x in d['locais'] if x['id'] == shopping)
    assert um['nome'] == 'Shopping Centro'
    for url in um['links'].values():
        assert auth_client.get(url).status_code == 200, url
    # O responsável se escolhe entre gestores e administradores ativos.
    assert [g['nome'] for g in d['gestores']] == gestores
    assert {'id': ger, 'nome': 'Gil Gestor'} in d['gestores']
    assert {'id': admin, 'nome': 'Administrador'} in d['gestores']
    assert enc not in [g['id'] for g in d['gestores']]
    assert len(d['estados']) == 27 and not any(e['ativo'] for e in d['estados'])
    assert {'Bahia', 'São Paulo'} <= {e['nome'] for e in d['estados']}
    assert d['clientes'] == []
    assert d['links'] == {'empresas': '/novo/cadastros/empresas',
                          'clientes': '/novo/cadastros/clientes',
                          'estados': '/novo/cadastros/estados'}


def test_cadastrar_e_editar_locais(app_module, auth_client, apagar_locais):
    from app import Client, db
    apagar_locais.extend(['Local da tela nova', 'Local renomeado'])
    enc = _pessoa(app_module, 'enc.local@trino.com', 'encarregado')
    _recusado(auth_client, '/api/v1/admin/contratos', {'name': ''},
              'Informe o nome da operação.', LOCAIS)
    # O responsável montado à mão (um encarregado): recusa, e o local não nasce.
    _recusado(auth_client, '/api/v1/admin/contratos',
              {'name': 'Pirata', 'responsible_user_id': str(enc)},
              'O responsável precisa ser um gestor ou administrador ativo.', LOCAIS)
    assert fabrica.enviar(auth_client, '/api/v1/admin/contratos', {
        'name': 'Local da tela nova', 'cost_center': 'CC-1'}) == _sucesso(
        'Operação Local da tela nova cadastrada. Agora cadastre a estrutura dela (setores, '
        'ambientes e pontos) e configure a passagem de turno.', LOCAIS)
    with app_module.app.app_context():
        assert Client.query.filter_by(name='Pirata').first() is None
        nova = Client.query.filter_by(name='Local da tela nova').one()
        assert nova.is_active and nova.cost_center == 'CC-1'
        cid = nova.id
    # Editar pelo JSON (o estado inativo vai junto com o vínculo do formulário).
    r, j = _envio(auth_client, f'/api/v1/admin/contratos/{cid}', json={
        'name': 'Local renomeado', 'cost_center': '', 'endereco': 'Rua 1'})
    assert r.status_code == 200 and j == _sucesso('Operação Local renomeado atualizada.', LOCAIS)
    with app_module.app.app_context():
        c = db.session.get(Client, cid)
        assert c.name == 'Local renomeado' and not c.is_active and c.endereco == 'Rua 1'
        assert c.cost_center is None
    # O estado que não existe: recusa, e nada muda (nem o "ativo" do envio).
    _recusado(auth_client, f'/api/v1/admin/contratos/{cid}',
              {'name': 'Local renomeado', 'is_active': '1', 'estado_id': '999'},
              'Escolha o estado da operação.', LOCAIS)
    with app_module.app.app_context():
        c = db.session.get(Client, cid)
        assert not c.is_active and c.estado_id is None
    r = auth_client.post('/api/v1/admin/contratos/999999', data={'name': 'x'})
    assert r.status_code == 404 and r.is_json


# ── Os endereços antigos ─────────────────────────────────────────────────

def test_os_enderecos_migrados_levam_as_telas_novas(app_module):
    from facilities.telas.cadastros import nova
    with app_module.app.app_context():
        assert nova('/') == '/novo/'
        assert nova('/?x=1') == '/novo/?x=1'
        for url in ('/avisos', '/conta/seguranca', '/trocar-senha', '/admin/usuarios',
                    '/admin/contratos', '/passagem-de-turno/'):
            assert nova(url) == '/novo' + url
        assert nova('/app/') == '/novo/app'
        # O resto da administração e o que é do servidor continuam onde estão.
        for url in ('/admin/armazenamento', '/login', '/logout', '/login/codigo', '/convite/x'):
            assert nova(url) == url


def test_os_envios_das_telas_antigas_sairam(app_module, auth_client):
    """Os endereços antigos só levam à tela nova (``GET``); os formulários
    deles não têm mais para onde enviar — quem grava é a ``/api/v1``."""
    from app import User
    uid = _pessoa(app_module, 'envio.antigo@trino.com', 'encarregado', nome='Elo')
    for pagina in ('/', '/avisos', '/conta/seguranca', '/trocar-senha', '/admin/usuarios',
                   '/admin/contratos'):
        r = auth_client.get(pagina)
        assert r.status_code == 302 and r.headers['Location'] == '/novo' + pagina, pagina
        assert r.headers['Cache-Control'] == 'no-store'
    # Onde só sobrou a página, o envio é "método não permitido"...
    for url, dados in (('/trocar-senha', {'atual': TEST_ADMIN_PASSWORD, 'nova': 'Outra-senha-9x',
                                          'confirma': 'Outra-senha-9x'}),
                       ('/admin/usuarios', {'name': 'Pelo Antigo', 'email': 'pelo.antigo@trino.com'}),
                       ('/admin/contratos', {'name': 'Local pelo antigo'})):
        assert auth_client.post(url, data=dados).status_code == 405, url
    # ...e os endereços que eram só de envio não existem mais.
    for url, dados in ((f'/admin/usuarios/{uid}', {'name': 'Outro nome', 'email': 'x@x.com'}),
                       (f'/admin/usuarios/{uid}/nova-senha', ADM),
                       (f'/admin/usuarios/{uid}/desligar-codigo', ADM),
                       ('/admin/contratos/1', {'name': 'Outro nome'}),
                       ('/conta/seguranca/ativar', {'codigo': '123456', 'senha': TEST_ADMIN_PASSWORD}),
                       ('/conta/seguranca/desativar', {'senha': TEST_ADMIN_PASSWORD}),
                       ('/avisos/1/abrir', {}), ('/avisos/ler-todos', {})):
        assert auth_client.post(url, data=dados).status_code == 404, url
    # Nada foi gravado por eles.
    u = _usuario(app_module, uid)
    assert u.name == 'Elo' and u.check_password(SENHA) and not u.must_change_password
    assert _usuario(app_module, _admin_id(app_module)).check_password(TEST_ADMIN_PASSWORD)
    with app_module.app.app_context():
        assert User.por_email('pelo.antigo@trino.com') is None
        assert app_module.Client.query.filter_by(name='Local pelo antigo').first() is None
