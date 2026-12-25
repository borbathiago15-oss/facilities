"""Fábricas para os testes das fases novas: pessoas, estrutura e login."""
from tests.conftest import CONTRATOS_SEMEADOS

SENHA = 'senha12345'

# Quem foi criado por aqui: o conftest desliga ao fim de cada teste (pessoa
# ativa vinculada a um local passa a ser "gestor do contrato" para os outros
# testes e recebe os avisos deles).
CRIADAS = set()


def desligar_criadas():
    from app import User, db
    if not CRIADAS:
        return
    for u in User.query.filter(User.email.in_(CRIADAS)):
        u.is_active = False
        u.clients = []
    db.session.commit()
    CRIADAS.clear()


def pessoa(app_module, email, papel='encarregado', locais=(), **extra):
    """Cria (ou reaproveita) uma pessoa ativa; devolve o id."""
    from app import Client, User, db
    u = User.query.filter_by(email=email).first()
    if u is None:
        u = User(name=extra.pop('nome', email.split('@')[0].title()), email=email)
        db.session.add(u)
    u.role = papel
    u.is_active = True
    u.is_deleted = False
    u.must_change_password = False
    u.failed_login_count = 0
    u.lockout_until = None
    u.all_clients = False
    # A pessoa é reaproveitada pelo e-mail: a permissão concedida num teste
    # (R10) não passa para o próximo.
    u.permissions_json = '[]'
    for k, v in extra.items():
        setattr(u, k, v)
    u.set_password(SENHA)
    CRIADAS.add(email)
    u.clients = [local(nome) if isinstance(nome, str) else db.session.get(Client, nome)
                 for nome in locais]
    db.session.commit()
    return u.id


def local(nome=CONTRATOS_SEMEADOS[0]):
    from app import Client
    return Client.query.filter_by(name=nome).one()


def entrar(app_module, email, senha=SENHA):
    c = app_module.app.test_client()
    r = c.post('/login', data={'email': email, 'password': senha})
    assert r.status_code == 302, r.get_data(as_text=True)[:300]
    return c


def estrutura(app_module, nome_local=CONTRATOS_SEMEADOS[0], autor=None):
    """Empresa → cliente → local (BA) → setor → ambiente → equipamento → ponto.

    Devolve um dicionário com os ids.
    """
    from app import db
    from facilities.cadastros import servico
    from facilities.cadastros.models import Estado
    loc = local(nome_local)
    emp = servico.salvar_empresa(None, {'nome': 'Trino Serviços'}, autor)
    cli = servico.salvar_contratante(None, {'nome': 'Grupo GL', 'empresa_id': emp.id,
                                            'centro_custo': 'GL'}, autor)
    ba = Estado.query.filter_by(sigla='BA').one()
    ba.is_active = True
    servico.vincular_local(loc, {'contratante_id': cli.id, 'estado_id': ba.id}, autor)
    setor = servico.salvar_setor(loc, None, {'nome': 'Administrativo'}, autor)
    amb = servico.salvar_ambiente(loc, None, {'nome': 'Banheiro masculino 2º andar',
                                              'setor_id': setor.id}, autor)
    eq = servico.salvar_equipamento(loc, None, {'nome': 'Secador de mãos',
                                                'ambiente_id': amb.id}, autor)
    ponto = servico.salvar_ponto(loc, None, {'nome': 'Porta do banheiro',
                                             'ambiente_id': amb.id}, autor)
    db.session.commit()
    return {'local': loc.id, 'empresa': emp.id, 'cliente': cli.id, 'estado': ba.id,
            'setor': setor.id, 'ambiente': amb.id, 'equipamento': eq.id,
            'ponto': ponto.id, 'qr': ponto.codigo_qr}


SEGREDO_CLIENTE = 'JBSWY3DPEHPK3PXP'


def cliente(app_module, email, contratante_id, segunda_etapa=True):
    """Conta de cliente (Fase 9B) do contratante, já com a segunda etapa."""
    from app import User, db
    uid = pessoa(app_module, email, 'cliente', cliente_id=contratante_id)
    u = db.session.get(User, uid)
    u.totp_ativo = segunda_etapa
    u.totp_segredo = SEGREDO_CLIENTE if segunda_etapa else None
    u.totp_ultimo_passo = None
    db.session.commit()
    return uid


def entrar_com_codigo(app_module, email, segredo=SEGREDO_CLIENTE):
    """Login em duas etapas: senha e o código do aplicativo."""
    from facilities.core import totp
    c = app_module.app.test_client()
    r = c.post('/login', data={'email': email, 'password': SENHA})
    assert r.status_code == 302 and '/login/codigo' in r.headers['Location'], \
        r.get_data(as_text=True)[:300]
    r = c.post('/login/codigo', data={'codigo': totp.codigo(segredo)})
    assert r.status_code == 302, r.get_data(as_text=True)[:300]
    return c


# ── A API das telas (``/api/v1``) ─────────────────────────────────────────
# As telas do sistema são as de React: leem e gravam pela API. Os testes das
# regras passam por ela, como a tela.

def ler(c, url, status=200, **kw):
    """GET na API das telas: confere o status e devolve o JSON."""
    r = c.get(url, **kw)
    assert r.status_code == status, (url, r.status_code, r.get_data(as_text=True)[:300])
    assert r.is_json, (url, r.mimetype)
    return r.get_json()


def enviar(c, url, dados=None, status=200, **kw):
    """POST na API das telas: confere o status e devolve o JSON.

    O que deu certo responde 200 com ``recados`` (as frases que a tela mostra)
    e ``destino`` (para onde a tela vai, já em ``/novo``); o que a regra
    recusou responde 400 com a frase em ``error`` (e nos ``recados``); sem
    permissão, 403; o que não existe ou é de outro local, 404."""
    r = c.post(url, data=dados or {}, **kw)
    assert r.status_code == status, (url, r.status_code, r.get_data(as_text=True)[:300])
    assert r.is_json, (url, r.mimetype)
    return r.get_json()


def frases(corpo):
    """As frases dos recados de uma resposta da API, na ordem."""
    return [r['texto'] for r in (corpo or {}).get('recados', [])]
