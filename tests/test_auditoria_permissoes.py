"""Auditoria da Fase 1 (permissões: perfil x rota), 05/11/2026.

Cada teste nasceu com ``xfail(strict=True)`` documentando um DEFEITO contra
a régua confirmada pelo dono (R1 a R10 e as regras gerais). A leva L3
(05/11/2026) corrigiu todos e tirou as marcas: agora cada um guarda a
regra. Os que nunca tiveram marca guardam o que a auditoria conferiu e já
estava CERTO (R7, R8 e a carteira entre locais). As regras novas da leva
(supervisor avisado e respondendo cobrança, concessão pela gestão, D3, D7)
estão em ``test_permissoes_l3.py``.

A cena: o local A (Shopping Centro) é do cliente "Grupo GL", cujo gerente
responde pelo cliente SEM vínculo direto ao local. Abaixo dele, na cadeia:
coordenador (vinculado a A) › supervisor (vinculado a A) › encarregado e
técnico (vinculados a A). Um segundo cliente do MESMO gerente, "Grupo HN",
tem o local Hospital Norte, fora da carteira do coordenador.
"""
import os
from datetime import datetime, timedelta

import pytest

from tests import fabrica
from tests.conftest import ADMIN_EMAIL, TEST_ADMIN_PASSWORD


@pytest.fixture()
def cena(app_module):
    from app import db
    from facilities.cadastros import servico as cad
    from facilities.cadastros.models import Contratante
    with app_module.app.app_context():
        ids = fabrica.estrutura(app_module)
        ger = fabrica.pessoa(app_module, 'aud.gerente@trino.com', 'gerente')
        gl = db.session.get(Contratante, ids['cliente'])
        gl.gerente_id = ger
        hn = cad.salvar_contratante(None, {'nome': 'Grupo HN', 'empresa_id': ids['empresa'],
                                           'gerente_id': str(ger)}, None)
        db.session.flush()
        fabrica.local('Hospital Norte').contratante_id = hn.id
        fabrica.local('Hospital Norte').estado_id = ids['estado']
        db.session.commit()
        ple = fabrica.pessoa(app_module, 'aud.pleno@trino.com', 'pleno',
                             locais=['Shopping Centro'], superior_id=ger)
        sup = fabrica.pessoa(app_module, 'aud.supervisor@trino.com', 'supervisor',
                             locais=['Shopping Centro'], superior_id=ple)
        enc = fabrica.pessoa(app_module, 'aud.encarregado@trino.com', 'encarregado',
                             locais=['Shopping Centro'], superior_id=sup)
        tec = fabrica.pessoa(app_module, 'aud.tecnico@trino.com', 'tecnico',
                             locais=['Shopping Centro'], superior_id=sup)
        ids.update(ger=ger, ple=ple, sup=sup, enc=enc, tec=tec, hn=hn.id,
                   local_b=fabrica.local('Hospital Norte').id)
    return ids


def _abrir_chamado(app_module, email, client_id, titulo='Lâmpada queimada no hall'):
    c = fabrica.entrar(app_module, email)
    r = c.post('/api/v1/chamados/', json={'client_id': client_id, 'titulo': titulo,
                                          'prioridade': 'media', 'categoria': 'eletrica'})
    assert r.status_code == 200, r.get_data(as_text=True)
    with app_module.app.app_context():
        from facilities.chamados.models import Chamado
        return Chamado.query.filter_by(titulo=titulo).one().id


def _avisos(app_module, uid):
    with app_module.app.app_context():
        from facilities.core.models import Notification
        return [n.title for n in Notification.query.filter_by(user_id=uid)]


# ── R4: o gerente que responde pelo cliente (sem vínculo direto ao local) ──

def test_r4_gerente_pelo_cliente_recebe_aviso_de_chamado_novo(app_module, cena):
    _abrir_chamado(app_module, 'aud.encarregado@trino.com', cena['local'])
    assert any('Novo chamado' in t for t in _avisos(app_module, cena['ger']))


def test_r4_gerente_pelo_cliente_esta_na_lista_de_quem_recebe_chamado(app_module, cena):
    with app_module.app.app_context():
        from facilities.chamados.servico import tecnicos_do_contrato
        assert cena['ger'] in {u.id for u in tecnicos_do_contrato(cena['local'])}


def test_r4_coordenador_pela_cadeia_recebe_aviso_de_chamado_novo(app_module, cena):
    with app_module.app.app_context():
        from app import User, db
        db.session.get(User, cena['ple']).clients = []
        db.session.commit()
    _abrir_chamado(app_module, 'aud.encarregado@trino.com', cena['local'])
    assert any('Novo chamado' in t for t in _avisos(app_module, cena['ple']))


def test_aviso_de_chamado_nao_promete_o_que_nao_fez(app_module, cena):
    with app_module.app.app_context():
        from app import User, db
        db.session.get(User, cena['ple']).clients = []
        db.session.commit()
    c = fabrica.entrar(app_module, 'aud.encarregado@trino.com')
    corpo = fabrica.enviar(c, '/api/v1/chamados/', {
        'client_id': cena['local'], 'titulo': 'Vazamento', 'prioridade': 'media',
        'categoria': 'hidraulica'})
    # O recado que a tela mostra vem na resposta (o da tela antiga ficava na sessão).
    recados = ' '.join(fabrica.frases(corpo))
    assert 'aberto' in recados, corpo
    ninguem = not any(_avisos(app_module, u) for u in (cena['ger'], cena['ple']))
    assert not (ninguem and 'foram avisados' in recados)


def test_r4_gerente_pelo_cliente_marca_pedido_de_insumo_como_visto(app_module, cena):
    from app import User, db
    from facilities.materiais import servico as mat
    with app_module.app.app_context():
        p = mat.pedir(db.session.get(User, cena['enc']), fabrica.local(),
                      {'texto': 'Faltou papel toalha'})
        db.session.commit()
        pid = p.id
    c = fabrica.entrar(app_module, 'aud.gerente@trino.com')
    assert c.get('/api/v1/materiais/pedidos').status_code == 200
    r = c.post(f'/api/v1/materiais/pedidos/{pid}/visto', json={})
    assert r.status_code == 200, r.get_data(as_text=True)


def test_r4_gerente_pelo_cliente_recebe_aviso_de_pedido_de_insumo(app_module, cena):
    from app import User, db
    from facilities.materiais import servico as mat
    with app_module.app.app_context():
        mat.pedir(db.session.get(User, cena['enc']), fabrica.local(),
                  {'texto': 'Faltou sabonete'})
        db.session.commit()
    assert _avisos(app_module, cena['ger'])


# ── R3: o supervisor distribui, muda prioridade, cancela e atende ────────

def _acao(app_module, email, chamado_id, **corpo):
    c = fabrica.entrar(app_module, email)
    return c.post(f'/api/v1/chamados/{chamado_id}/acao', json=corpo)


def test_r3_supervisor_atribui_o_tecnico(app_module, cena):
    cid = _abrir_chamado(app_module, 'aud.encarregado@trino.com', cena['local'])
    r = _acao(app_module, 'aud.supervisor@trino.com', cid, acao='atribuir',
              responsavel_id=cena['tec'])
    assert r.status_code == 200, r.get_data(as_text=True)


def test_r3_supervisor_muda_a_prioridade(app_module, cena):
    cid = _abrir_chamado(app_module, 'aud.encarregado@trino.com', cena['local'])
    r = _acao(app_module, 'aud.supervisor@trino.com', cid, acao='prioridade',
              prioridade='alta')
    assert r.status_code == 200, r.get_data(as_text=True)


def test_r3_supervisor_cancela(app_module, cena):
    cid = _abrir_chamado(app_module, 'aud.encarregado@trino.com', cena['local'])
    r = _acao(app_module, 'aud.supervisor@trino.com', cid, acao='cancelar',
              texto='Aberto em duplicidade')
    assert r.status_code == 200, r.get_data(as_text=True)


def test_r3_supervisor_pode_ser_o_responsavel(app_module, cena):
    with app_module.app.app_context():
        from facilities.chamados.servico import tecnicos_do_contrato
        assert cena['sup'] in {u.id for u in tecnicos_do_contrato(cena['local'])}


def test_r3_supervisor_assume_e_atende(app_module, cena):
    cid = _abrir_chamado(app_module, 'aud.encarregado@trino.com', cena['local'])
    r = _acao(app_module, 'aud.supervisor@trino.com', cid, acao='iniciar')
    assert r.status_code == 200, r.get_data(as_text=True)


# ── R1: "acesso a todos" de quem não é gestão nem diretoria ──────────────

@pytest.mark.parametrize('papel', ['supervisor', 'encarregado', 'tecnico'])
def test_r1_acesso_a_todos_fica_na_cadeia(app_module, cena, papel):
    cid = _abrir_chamado(app_module, 'aud.encarregado@trino.com', cena['local'])
    with app_module.app.app_context():
        fabrica.pessoa(app_module, f'aud.{papel}.todos@trino.com', papel, all_clients=True)
    c = fabrica.entrar(app_module, f'aud.{papel}.todos@trino.com')
    assert c.get(f'/api/v1/chamados/{cid}').status_code == 403
    # A passagem não abre A. Ela não responde 403 de propósito: o local fora
    # da carteira é ignorado e a tela abre a passagem dos locais da pessoa
    # (``test_hierarquia_acesso.test_o_de_baixo_nao_ve_o_de_cima``).
    r = c.get(f"/api/v1/passagem/turno?client_id={cena['local']}")
    assert r.status_code == 403 or (
        r.get_json()['client_id'] != cena['local']
        and cena['local'] not in {x['id'] for x in r.get_json()['clients']})
    r = c.post('/api/v1/chamados/', json={'client_id': cena['local'], 'titulo': 'Fora da cadeia',
                                          'prioridade': 'media'})
    assert r.status_code in (400, 403) and (
        r.get_json()['error'] == 'Esta operação não está entre as suas operações.')


def test_r1_tecnico_com_todos_fora_da_cadeia_nao_recebe_chamado(app_module, cena):
    with app_module.app.app_context():
        tt = fabrica.pessoa(app_module, 'aud.tecnico.volante@trino.com', 'tecnico',
                            all_clients=True)
        from facilities.chamados.servico import tecnicos_do_contrato
        assert tt not in {u.id for u in tecnicos_do_contrato(cena['local'])}


def test_r1_piso_com_todos_fora_da_cadeia_nao_recebe_aviso_do_local(app_module, cena):
    with app_module.app.app_context():
        et = fabrica.pessoa(app_module, 'aud.enc.volante@trino.com', 'encarregado',
                            all_clients=True)
        from facilities.passagem.rotas import _time_do_piso
        assert et not in _time_do_piso(cena['local'])


# ── R5: a diretoria vê todos os locais, venha de onde vier ───────────────

def test_r5_diretoria_criada_pelo_administrador_ve_todos_os_locais(app_module, cena):
    cid = _abrir_chamado(app_module, 'aud.encarregado@trino.com', cena['local'])
    adm = fabrica.entrar(app_module, ADMIN_EMAIL, TEST_ADMIN_PASSWORD)
    corpo = fabrica.enviar(adm, '/api/v1/admin/usuarios', {
        'name': 'Diretora', 'email': 'aud.dir@trino.com', 'role': 'visualizador'})
    assert corpo['senha']['senha']           # criada: a senha temporária, uma vez só
    with app_module.app.app_context():
        from app import User, db
        u = User.query.filter(User.email == 'aud.dir@trino.com').one()
        u.set_password(fabrica.SENHA)
        u.must_change_password = False
        db.session.commit()
        fabrica.CRIADAS.add('aud.dir@trino.com')
    c = fabrica.entrar(app_module, 'aud.dir@trino.com')
    assert c.get(f'/api/v1/chamados/{cid}').status_code == 200


def test_r5_diretoria_nunca_grava(app_module, cena):
    """Conferido: a diretoria (com todos os locais) lê e não age."""
    cid = _abrir_chamado(app_module, 'aud.encarregado@trino.com', cena['local'])
    with app_module.app.app_context():
        fabrica.pessoa(app_module, 'aud.dir2@trino.com', 'visualizador', all_clients=True,
                       permissions_json='["diario_config"]')
    c = fabrica.entrar(app_module, 'aud.dir2@trino.com')
    assert c.get(f'/api/v1/chamados/{cid}').status_code == 200
    assert c.post(f'/api/v1/chamados/{cid}/acao',
                  json={'acao': 'comentar', 'texto': 'x'}).status_code in (400, 403)
    r = c.post('/passagem-de-turno/api/configuracoes',
               json={'client_id': cena['local'], 'nome': 'Modelo'})
    assert r.status_code == 403


# ── R6: o coordenador monta locais só na carteira dele ───────────────────

def test_r6_coordenador_nao_monta_local_em_outro_cliente_do_gerente(app_module, cena):
    c = fabrica.entrar(app_module, 'aud.pleno@trino.com')
    r = c.post(f"/api/v1/cadastros/novo-contrato/cliente/{cena['hn']}/local",
               json={'name': 'Hospital Norte — anexo', 'estado_id': cena['estado']})
    assert r.status_code == 403, r.get_data(as_text=True)


# ── R9: o agendador pela internet fica desligado ─────────────────────────

def test_r9_agendador_pela_internet_nao_existe(app_module, cena, monkeypatch):
    monkeypatch.setitem(os.environ, 'AGENDADOR_TOKEN', 'token-da-auditoria')
    c = app_module.app.test_client()
    r = c.post('/rotas/agendador', headers={'Authorization': 'Bearer token-da-auditoria'})
    assert r.status_code == 404


# ── R10: o coordenador autoriza o encarregado a configurar a passagem ────

def test_r10_coordenador_autoriza_encarregado_a_configurar(app_module, cena):
    from facilities.core.models import User
    # Fora o cadastro de pessoas do administrador (as antigas
    # ``admin.criar_usuario`` e ``admin.editar_usuario`` saíram com as telas).
    rotas_que_concedem = [r for r in app_module.app.url_map.iter_rules()
                          if 'POST' in r.methods and r.endpoint not in (
                              'api_v1.api_admin_criar_usuario', 'api_v1.api_admin_editar_usuario')]
    c = fabrica.entrar(app_module, 'aud.pleno@trino.com')
    tentadas = []
    for regra in rotas_que_concedem:
        if 'permiss' in regra.rule or 'autoriz' in regra.rule:
            tentadas.append(regra.rule)
            c.post(regra.rule.replace('<int:uid>', str(cena['enc'])),
                   json={'permissao': 'diario_config', 'user_id': cena['enc']})
    # A concessão é o gêmeo da API (o envio antigo, ``/convites/pessoas/<id>/
    # autorizar-passagem``, saiu com a tela).
    assert tentadas == ['/api/v1/cadastros/convites/pessoas/<int:uid>/autorizar-passagem']
    with app_module.app.app_context():
        from app import db
        assert db.session.get(User, cena['enc']).pode('diario_config')


def test_r10_encarregado_sem_autorizacao_nao_configura(app_module, cena):
    """Conferido: não é automático para o encarregado."""
    c = fabrica.entrar(app_module, 'aud.encarregado@trino.com')
    r = c.post('/passagem-de-turno/api/configuracoes',
               json={'client_id': cena['local'], 'nome': 'Modelo'})
    assert r.status_code == 403


# ── Desativar quem é responsável ─────────────────────────────────────────

def _desativar(app_module, uid):
    adm = fabrica.entrar(app_module, ADMIN_EMAIL, TEST_ADMIN_PASSWORD)
    with app_module.app.app_context():
        from app import User, db
        u = db.session.get(User, uid)
        dados = {'name': u.name, 'email': u.email, 'role': u.role,
                 'clients': [str(c) for c in u.client_ids],
                 'superior_id': str(u.superior_id or '')}
    # Pelo gêmeo da API (a mesma ``acao_editar_usuario``; sem ``is_active``
    # no envio, a pessoa fica desativada — como a caixa desmarcada da tela).
    fabrica.enviar(adm, f'/api/v1/admin/usuarios/{uid}', dados)
    with app_module.app.app_context():
        from app import User, db
        assert not db.session.get(User, uid).is_active


def test_desativar_responsavel_do_plano_nao_deixa_a_ordem_sem_ninguem(app_module, cena):
    from app import User, db
    from facilities import tempo
    from facilities.preventiva import servico as prev
    from facilities.rotas import servico as s
    with app_module.app.app_context():
        m = s.criar_modelo(cena['local'], {'nome': 'Checklist do ar'}, None)
        s.publicar(m, s.normalizar_itens([{'texto': 'Filtro limpo?', 'tipo': 'sim_nao'}]), {},
                   None)
        prev.salvar_plano(fabrica.local(), None, {
            'nome': 'Filtro do ar', 'ponto_id': cena['ponto'], 'modelo_id': m.id,
            'intervalo_dias': '30', 'proxima_em': tempo.hoje().isoformat(),
            'responsavel_id': str(cena['tec'])}, db.session.get(User, cena['ple']))
        db.session.commit()
    _desativar(app_module, cena['tec'])
    with app_module.app.app_context():
        from facilities.core.models import Notification
        antes = Notification.query.count()
        assert prev.gerar_ordens(tempo.hoje()) == 1
        db.session.commit()
        assert Notification.query.count() > antes


def test_desativar_responsavel_do_chamado_nao_deixa_o_prazo_sem_aviso(app_module, cena):
    cid = _abrir_chamado(app_module, 'aud.encarregado@trino.com', cena['local'])
    assert _acao(app_module, 'aud.pleno@trino.com', cid, acao='atribuir',
                 responsavel_id=cena['tec']).status_code == 200
    _desativar(app_module, cena['tec'])
    with app_module.app.app_context():
        from app import db
        from facilities.chamados import servico as chs
        from facilities.chamados.models import Chamado
        from facilities.core.models import Notification
        ch = db.session.get(Chamado, cid)
        antes = Notification.query.count()
        chs.avisar_prazos(agora=ch.prazo - timedelta(minutes=10))
        db.session.commit()
        assert Notification.query.count() > antes


# ── O que está CERTO (conferido; sem marca) ──────────────────────────────

def test_r7_supervisor_e_diretoria_veem_custo_e_nao_mexem_no_catalogo(app_module, cena):
    with app_module.app.app_context():
        fabrica.pessoa(app_module, 'aud.dir3@trino.com', 'visualizador', all_clients=True)
    for email in ('aud.supervisor@trino.com', 'aud.dir3@trino.com'):
        c = fabrica.entrar(app_module, email)
        assert c.get('/api/v1/materiais/custo').status_code == 200
        assert c.post('/api/v1/materiais/', json={'nome': 'Cera', 'unidade': 'L',
                                                  'preco_unitario': '3'}).status_code == 403
    c = fabrica.entrar(app_module, 'aud.pleno@trino.com')
    assert c.post('/api/v1/materiais/', json={'nome': 'Cera', 'unidade': 'L',
                                              'preco_unitario': '3'}).status_code == 200


def test_r8_supervisor_desativado_nao_corta_a_carteira_do_chefe(app_module, cena):
    with app_module.app.app_context():
        from app import User, db
        db.session.get(User, cena['ple']).clients = []
        db.session.get(User, cena['sup']).clients = []
        db.session.commit()
    _desativar(app_module, cena['sup'])
    with app_module.app.app_context():
        from app import User, db
        from facilities.core.hierarquia import carteira
        assert cena['local'] in carteira(db.session.get(User, cena['ple']))


def test_aviso_de_outra_pessoa_nao_abre(app_module, cena):
    with app_module.app.app_context():
        from app import db
        from facilities.core.models import Notification
        n = Notification(user_id=cena['ple'], title='Só do coordenador', link='/chamados/')
        db.session.add(n)
        db.session.commit()
        nid = n.id
    c = fabrica.entrar(app_module, 'aud.encarregado@trino.com')
    r = c.post(f'/api/v1/avisos/{nid}/abrir')
    assert r.status_code == 404 and r.is_json and r.get_json()['error']
    with app_module.app.app_context():
        from app import db
        from facilities.core.models import Notification
        assert db.session.get(Notification, nid).status == 'unread'
    # Contraprova (o 404 não é o endereço errado): o dono do aviso abre, vai
    # para o link dele e o aviso fica lido.
    dono = fabrica.entrar(app_module, 'aud.pleno@trino.com')
    corpo = fabrica.enviar(dono, f'/api/v1/avisos/{nid}/abrir')
    assert corpo['destino'] == '/novo/chamados/'
    with app_module.app.app_context():
        from app import db
        from facilities.core.models import Notification
        assert db.session.get(Notification, nid).status == 'read'


# A tela de cada item do menu é a de React: a página (``/novo/...``) entrega
# a casca atrás da porta, e o que a tela mostra vem da leitura dela na API.
# "A tela abre" são as duas coisas — a tela antiga fazia as duas num pedido só.
LEITURA_DO_MENU = {
    'core.inicio': '/api/v1/inicio',
    'chamados.index': '/api/v1/chamados/',
    'demandas.painel': '/api/v1/demandas/',
    'cobrancas.lista': '/api/v1/cobrancas/',
    'diario_operacional.index': '/api/v1/passagem/painel',
    'campo.inicio': '/api/v1/campo/inicio',
    'rotas.inicio': '/api/v1/rotas/inicio',
    'rotas.biblioteca': '/api/v1/rotas/biblioteca',
    'materiais.catalogo': '/api/v1/materiais/',
    'paineis.painel': '/api/v1/painel',
    'relatorios.inicio': '/api/v1/relatorios/',
    'cadastros.inicio': '/api/v1/cadastros/inicio',
    'centros.clientes': '/api/v1/cadastros/centros/clientes',
    'montagem.inicio': '/api/v1/cadastros/novo-contrato',
    'montagem.convites': '/api/v1/cadastros/convites',
}


def test_menu_de_cada_perfil_so_leva_a_tela_que_abre(app_module, cena):
    with app_module.app.app_context():
        fabrica.pessoa(app_module, 'aud.dir4@trino.com', 'visualizador', all_clients=True)
    vistos = set()
    for email in ('aud.gerente@trino.com', 'aud.pleno@trino.com', 'aud.supervisor@trino.com',
                  'aud.encarregado@trino.com', 'aud.tecnico@trino.com', 'aud.dir4@trino.com'):
        c = fabrica.entrar(app_module, email)
        for g in c.get('/api/v1/eu').get_json()['menu']:
            for it in g['itens']:
                assert it['url'].startswith('/novo/'), (email, it['url'])
                assert c.get(it['url']).status_code == 200, (email, it['url'])
                assert it['endpoint'] in LEITURA_DO_MENU, \
                    f"item novo no menu ({it['endpoint']}): diga aqui qual leitura a tela faz"
                fabrica.ler(c, LEITURA_DO_MENU[it['endpoint']])
                vistos.add(it['endpoint'])
    # A tabela não guarda item que nenhum destes perfis vê mais.
    assert vistos == set(LEITURA_DO_MENU)


# ── R2: o supervisor usa a segunda etapa (obrigatória, como a gestão) ────

def test_r2_supervisor_sem_codigo_so_abre_a_tela_de_seguranca(app_module, cena):
    from facilities import MSG_SEGUNDA_ETAPA_DA_EQUIPE
    app_module.app.config['MFA_OBRIGATORIO_GESTAO'] = True   # o conftest desliga ao fim
    c = fabrica.entrar(app_module, 'aud.supervisor@trino.com')
    # Qualquer tela (o endereço antigo ou a tela nova) leva à de segurança...
    for pagina in ('/', '/novo/', '/chamados/', '/novo/chamados/', '/novo/app'):
        r = c.get(pagina)
        assert r.status_code == 302, pagina
        assert r.headers['Location'] == '/novo/conta/seguranca', pagina
    # ...que abre, com o aviso; o resto da API responde 403 dizendo para onde ir.
    assert c.get('/novo/conta/seguranca').status_code == 200
    assert fabrica.ler(c, '/api/v1/conta/seguranca') == {
        'ativo': False, 'aviso': MSG_SEGUNDA_ETAPA_DA_EQUIPE}
    for api in ('/api/v1/inicio', '/api/v1/chamados/', f"/api/v1/chamados/?client_id={cena['local']}"):
        assert fabrica.ler(c, api, status=403) == {
            'error': MSG_SEGUNDA_ETAPA_DA_EQUIPE, 'destino': '/novo/conta/seguranca'}, api
    r = c.post('/api/v1/chamados/', json={'client_id': cena['local'], 'titulo': 'Sem o código'})
    assert r.status_code == 403 and r.get_json()['destino'] == '/novo/conta/seguranca'
    with app_module.app.app_context():
        from facilities.chamados.models import Chamado
        assert Chamado.query.filter_by(titulo='Sem o código').count() == 0
