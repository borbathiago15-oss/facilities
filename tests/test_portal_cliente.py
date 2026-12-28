"""Fase 9B — portal do cliente e cobrança.

Decisões (F9-1 a F9-4): o cliente vê indicadores, chamados (situação, prazo,
solução, fotos) e as fotos dos checklists — nunca custo, comentário interno
nem a trilha do chamado. A cobrança tem a data escolhida pelo cliente (no
mínimo 24 h), a coordenação responde e só o cliente encerra ou reabre. O nome
de quem fez o checklist só aparece com o interruptor do cliente ligado. Tudo
atrás de ``CLIENTE_EXTERNO_LIBERADO`` (desligado por padrão), com a segunda
etapa obrigatória.
"""
import json
from datetime import datetime, time, timedelta

import pytest

from facilities import tempo
from tests import fabrica
from tests.test_rotas_servico import Arquivo, _png

COMENTARIO = 'COMENTARIO-INTERNO-DA-EQUIPE'
MATERIAL = 'Detergente-SO-DA-EQUIPE'


@pytest.fixture()
def liberado(app_module):
    app_module.app.config['CLIENTE_EXTERNO_LIBERADO'] = True
    yield
    app_module.app.config['CLIENTE_EXTERNO_LIBERADO'] = False


@pytest.fixture()
def cena(app_module):
    """Grupo GL com o Shopping Centro; um coordenador e o gerente do cliente;
    o cliente GL; um coordenador de outro local; um chamado resolvido com foto,
    PDF, comentário e material; um checklist com foto."""
    from app import User, db
    from facilities.chamados import servico as chs
    from facilities.chamados.models import ChamadoAnexo, ChamadoEvento
    from facilities.core.anexos import storage
    from facilities.rotas import servico as rs
    from facilities.materiais import servico as mat
    with app_module.app.app_context():
        ids = fabrica.estrutura(app_module)
        coord = fabrica.pessoa(app_module, 'coord.gl@trino.com', 'pleno',
                               locais=['Shopping Centro'], nome='Carla Coordenadora')
        ger = fabrica.pessoa(app_module, 'ger.gl@trino.com', 'gerente', nome='Gil Gerente')
        from facilities.cadastros.models import Contratante
        db.session.get(Contratante, ids['cliente']).gerente_id = ger
        outro = fabrica.pessoa(app_module, 'coord.hn@trino.com', 'pleno',
                               locais=['Hospital Norte'])
        sup = fabrica.pessoa(app_module, 'sup.gl@trino.com', 'supervisor',
                             locais=['Shopping Centro'])
        enc = fabrica.pessoa(app_module, 'enc.gl@trino.com', 'encarregado',
                             locais=['Shopping Centro'], nome='Eva Encarregada')
        cli = fabrica.cliente(app_module, 'cliente@gl.com', ids['cliente'])
        db.session.commit()
        u_coord = db.session.get(User, coord)
        ch = chs.abrir(u_coord, ids['local'], 'Lâmpada queimada no hall', local='Hall')
        db.session.flush()
        ch.status = 'resolvido'
        ch.solucao = 'Lâmpada trocada'
        ch.resolvido_em = datetime.utcnow()
        db.session.add(ChamadoEvento(chamado_id=ch.id, tipo='comentario', texto=COMENTARIO,
                                     created_by=coord))
        storage().save('teste/foto.png', _png(), 'image/png')
        storage().save('teste/orcamento.pdf', b'%PDF-1.4 orcamento', 'application/pdf')
        foto = ChamadoAnexo(chamado_id=ch.id, nome='foto.png', mime='image/png',
                            storage_key='teste/foto.png', momento='depois')
        pdf = ChamadoAnexo(chamado_id=ch.id, nome='orcamento.pdf', mime='application/pdf',
                           storage_key='teste/orcamento.pdf', momento='antes')
        db.session.add_all([foto, pdf])
        material = mat.salvar_material(None, {'nome': MATERIAL, 'unidade': 'L',
                                              'preco_unitario': '10'})
        loc = fabrica.local()
        mat.movimentar(u_coord, loc, {'material_id': str(material.id), 'quantidade': '5'},
                       'entrada')
        mat.consumir(u_coord, loc, {'material_id': str(material.id), 'quantidade': '1',
                                    'chamado_id': str(ch.id)})
        m = rs.criar_modelo(ids['local'], {'nome': 'Checklist do banheiro'}, None)
        rs.publicar(m, rs.normalizar_itens([{'texto': 'Piso limpo?', 'tipo': 'sim_nao',
                                             'problema_se': 'nao'}]), {}, None)
        db.session.commit()
        ex, _ = rs.registrar_execucao(db.session.get(User, enc), {
            'envio_id': 'portal-0000001', 'ponto': ids['qr'], 'modelo_id': m.id,
            'respostas': {rs.normalizar_itens([{'texto': 'Piso limpo?'}])[0]['codigo']: 'sim'},
            'sem_sinal': True,
            'lido_em': datetime.utcnow().isoformat()}, {'depois': [Arquivo()]})
        db.session.commit()
        ids.update(coord=coord, ger=ger, outro=outro, sup=sup, enc=enc, cli=cli,
                   chamado=ch.id, foto=foto.id, pdf=pdf.id, execucao=ex.id,
                   foto_checklist=ex.fotos[0].id)
    return ids


def _cliente(app_module):
    return fabrica.entrar_com_codigo(app_module, 'cliente@gl.com')


def _data(dias):
    return (tempo.hoje() + timedelta(days=dias)).isoformat()


def _corpo(r):
    """O texto de uma resposta, para procurar o que NÃO pode estar nela. O
    JSON da API vem com os acentos escapados (``\\u00e2``): aqui, por extenso."""
    if r.is_json:
        return json.dumps(r.get_json(), ensure_ascii=False)
    return r.get_data(as_text=True)


# ── A porta: desligado, segunda etapa e só o portal ───────────────────────

def test_desligado_o_cliente_nao_entra_nem_com_a_segunda_etapa(app_module, cena):
    c = app_module.app.test_client()
    r = c.post('/login', data={'email': 'cliente@gl.com', 'password': fabrica.SENHA})
    # A resposta é a de senha errada: "portal não liberado" depois da senha
    # certa confirmaria o par e-mail/senha a quem tenta (auditoria N-17).
    assert r.status_code == 401
    assert 'ainda não foi liberado' not in r.get_data(as_text=True)


def test_desligar_o_portal_derruba_a_sessao_aberta(app_module, cena, liberado):
    c = _cliente(app_module)
    assert c.get('/novo/cliente/').status_code == 200
    assert c.get('/api/v1/cliente/').status_code == 200
    app_module.app.config['CLIENTE_EXTERNO_LIBERADO'] = False
    r = c.get('/novo/cliente/')
    assert r.status_code == 302 and '/login' in r.headers['Location']
    app_module.app.config['CLIENTE_EXTERNO_LIBERADO'] = True
    r = c.get('/novo/cliente/')                       # precisa entrar de novo
    assert r.status_code == 302 and '/login' in r.headers['Location']
    r = c.get('/api/v1/cliente/')
    assert r.status_code == 401 and r.is_json


def test_cliente_sem_cliente_no_cadastro_nao_entra(app_module, cena, liberado):
    from app import User, db
    with app_module.app.app_context():
        db.session.get(User, cena['cli']).cliente_id = None
        db.session.commit()
    r = app_module.app.test_client().post('/login', data={'email': 'cliente@gl.com',
                                                          'password': fabrica.SENHA})
    assert r.status_code == 401


def test_sem_a_segunda_etapa_so_abre_a_tela_de_seguranca(app_module, cena, liberado):
    from app import User, db
    from facilities.core import totp
    from facilities.portal.models import Cobranca
    with app_module.app.app_context():
        fabrica.cliente(app_module, 'cliente@gl.com', cena['cliente'], segunda_etapa=False)
    c = fabrica.entrar(app_module, 'cliente@gl.com')
    # O portal, o Início e os avisos (a tela e o endereço antigo de cada um)
    # levam à tela de segurança.
    for url in ('/novo/cliente/', '/novo/cliente/cobrancas', '/novo/', '/novo/avisos',
                '/cliente/', '/cliente/cobrancas', '/', '/avisos'):
        r = c.get(url)
        assert r.status_code == 302 and r.headers['Location'] == '/novo/conta/seguranca', url
    r = c.get('/api/v1/cliente/')
    assert r.status_code == 403 and 'segunda etapa' in r.get_json()['error']
    r = c.post('/api/v1/cliente/cobrancas', data={
        'client_id': cena['local'], 'titulo': 'Sem a segunda etapa', 'texto': 'x',
        'prazo': _data(3)})
    assert r.status_code == 403 and 'segunda etapa' in r.get_json()['error']
    assert r.get_json()['destino'] == '/novo/conta/seguranca'
    with app_module.app.app_context():
        assert Cobranca.query.count() == 0
    assert c.get('/novo/conta/seguranca').status_code == 200
    d = fabrica.ler(c, '/api/v1/conta/seguranca')
    assert d['ativo'] is False and 'segunda etapa' in d['aviso']
    # O segredo vem só na resposta do envio que o prepara (na sessão fica só
    # a marca dele, não ele).
    segredo = fabrica.enviar(c, '/api/v1/conta/seguranca/codigo-novo')['novo']['segredo']
    j = fabrica.enviar(c, '/api/v1/conta/seguranca/ativar',
                       {'codigo': totp.codigo(segredo), 'senha': fabrica.SENHA})
    assert j['destino'] == '/novo/conta/seguranca'
    assert fabrica.frases(j) == ['Segunda etapa ativada. A partir de agora, o login pede a '
                                 'senha e o código do aplicativo.']
    with app_module.app.app_context():
        assert db.session.get(User, cena['cli']).totp_ativo
    assert c.get('/novo/cliente/').status_code == 200
    assert c.get('/api/v1/cliente/').status_code == 200
    # E não dá para desligar depois.
    r = c.post('/api/v1/conta/seguranca/desativar', data={'senha': fabrica.SENHA})
    assert r.status_code == 403 and r.is_json
    with app_module.app.app_context():
        assert db.session.get(User, cena['cli']).totp_ativo


def test_o_login_leva_ao_portal_e_ignora_destino_de_fora(app_module, cena, liberado):
    from facilities.core import totp
    c = app_module.app.test_client()
    r = c.post('/login?next=/chamados/', data={'email': 'cliente@gl.com',
                                               'password': fabrica.SENHA})
    r = c.post('/login/codigo', data={'codigo': totp.codigo(fabrica.SEGREDO_CLIENTE)})
    assert r.headers['Location'] == '/novo/cliente/'
    assert c.get('/').headers['Location'] == '/novo/cliente/'
    assert c.get('/novo/').headers['Location'] == '/novo/cliente/'


# (o endereço antigo, a tela, a API que dá os dados dela)
@pytest.mark.parametrize('url, tela, api', [
    ('/chamados/', '/novo/chamados/', '/api/v1/chamados/'),
    ('/painel', '/novo/painel', '/api/v1/painel'),
    ('/painel/prejuizo', '/novo/painel/prejuizo', '/api/v1/painel/prejuizo'),
    ('/demandas/', '/novo/demandas/', '/api/v1/demandas/'),
    ('/materiais/custo', '/novo/materiais/custo', '/api/v1/materiais/custo'),
    ('/app/', '/novo/app', '/api/v1/campo/inicio'),
    ('/cadastros/', '/novo/cadastros/', '/api/v1/cadastros/inicio'),
    ('/cobrancas/', '/novo/cobrancas/', '/api/v1/cobrancas/'),
    ('/admin/usuarios', '/novo/admin/usuarios', '/api/v1/admin/usuarios'),
    ('/passagem-de-turno/', '/novo/passagem-de-turno/', '/api/v1/passagem/painel'),
    ('/app/materiais', '/novo/app/materiais', '/api/v1/campo/materiais')])
def test_cliente_nao_abre_nada_da_equipe(app_module, cena, liberado, url, tela, api):
    c = _cliente(app_module)
    for endereco in (url, tela, api):
        r = c.get(endereco)
        assert r.status_code == 403, endereco
        assert COMENTARIO not in _corpo(r) and 'Lâmpada' not in _corpo(r), endereco
    assert c.get(api).is_json


def test_cliente_nao_lanca_nada_pela_equipe(app_module, cena, liberado):
    from app import User, db
    from facilities.chamados.models import Chamado
    from facilities.portal import servico as portal
    from facilities.portal.models import Cobranca
    with app_module.app.app_context():
        cob = portal.abrir(db.session.get(User, cena['cli']), {
            'client_id': str(cena['local']), 'titulo': 'Vidros', 'texto': 'Limpar',
            'prazo': _data(3)})
        db.session.commit()
        cob_id = cob.id
    c = _cliente(app_module)
    for envio, dados in (
            ('/chamados/', {'client_id': cena['local'], 'titulo': 'Do cliente',
                            'prioridade': 'media', 'categoria': 'outro'}),
            (f"/chamados/{cena['chamado']}/acao", {'acao': 'confirmar'}),
            (f'/cobrancas/{cob_id}/responder', {'texto': 'x'})):
        # O envio da tela (a API) e o endereço do formulário antigo, que saiu.
        for url in ('/api/v1' + envio, envio):
            r = c.post(url, data=dados)
            assert r.status_code == 403 and r.is_json, url
    with app_module.app.app_context():
        assert Chamado.query.filter_by(titulo='Do cliente').count() == 0
        assert db.session.get(Chamado, cena['chamado']).status == 'resolvido'
        cob = db.session.get(Cobranca, cob_id)
        assert cob.status == 'aberta' and [e.tipo for e in cob.eventos] == ['aberta']


def test_a_equipe_nao_abre_o_portal(app_module, cena):
    from facilities.portal.models import Cobranca
    c = fabrica.entrar(app_module, 'coord.gl@trino.com')
    assert c.get('/novo/cliente/').status_code == 403
    r = c.get('/api/v1/cliente/')
    assert r.status_code == 403 and r.is_json
    r = c.post('/api/v1/cliente/cobrancas', data={
        'client_id': cena['local'], 'titulo': 'Da equipe', 'texto': 'x', 'prazo': _data(3)})
    assert r.status_code == 403 and r.is_json
    with app_module.app.app_context():
        assert Cobranca.query.count() == 0


# ── O que o cliente vê ────────────────────────────────────────────────────

def test_o_local_mostra_indicadores_chamados_e_checklists(app_module, cena, liberado):
    c = _cliente(app_module)
    r = c.get('/api/v1/cliente/')
    assert [x['nome'] for x in r.get_json()['linhas']] == ['Shopping Centro']
    assert 'Hospital Norte' not in _corpo(r)
    r = c.get(f"/api/v1/cliente/locais/{cena['local']}")
    assert r.status_code == 200
    d, pag = r.get_json(), _corpo(r)
    assert [i['rotulo'] for i in d['indicadores']] == [
        'Aderência à rota', 'Avisos pelo QR no prazo', 'Visitas conformes', 'Chamados no prazo']
    assert [ch['titulo'] for ch in d['chamados']] == ['Lâmpada queimada no hall']
    [ex] = d['execucoes']
    assert ex['detalhe'].startswith('Checklist do banheiro · ')
    assert [f['url'] for f in ex['fotos']] == [
        f"/cliente/fotos/checklist/{cena['foto_checklist']}"]
    # R5: a função, não o nome.
    assert ex['detalhe'].endswith(' · Encarregado') and 'Eva Encarregada' not in pag
    for proibido in (MATERIAL, 'R$', COMENTARIO, 'Carla Coordenadora'):
        assert proibido not in pag, proibido


def test_o_chamado_mostra_situacao_solucao_e_so_as_fotos(app_module, cena, liberado):
    c = _cliente(app_module)
    r = c.get(f"/api/v1/cliente/chamados/{cena['chamado']}")
    assert r.status_code == 200
    d, pag = r.get_json(), _corpo(r)
    assert d['solucao'] == 'Lâmpada trocada' and d['situacao'].startswith('Resolvido')
    assert [f['url'] for f in d['fotos']] == [f"/cliente/fotos/chamado/{cena['foto']}"]
    assert f"/cliente/fotos/chamado/{cena['pdf']}" not in pag
    for proibido in (MATERIAL, 'R$', COMENTARIO, 'Carla Coordenadora', 'orcamento'):
        assert proibido not in pag, proibido
    assert c.get(f"/cliente/fotos/chamado/{cena['foto']}").mimetype == 'image/png'
    assert c.get(f"/cliente/fotos/chamado/{cena['pdf']}").status_code == 404
    assert c.get(f"/cliente/fotos/checklist/{cena['foto_checklist']}").status_code == 200


def test_o_nome_de_quem_fez_so_com_o_interruptor(app_module, cena, liberado):
    from app import db
    from facilities.cadastros.models import Contratante
    with app_module.app.app_context():
        db.session.get(Contratante, cena['cliente']).mostrar_nome_executor = True
        db.session.commit()
    d = fabrica.ler(_cliente(app_module), f"/api/v1/cliente/locais/{cena['local']}")
    [ex] = d['execucoes']
    assert ex['detalhe'].endswith(' · Eva Encarregada')


def test_so_o_administrador_liga_o_nome(app_module, cena, auth_client):
    from app import db
    from facilities.cadastros.models import Contratante
    dados = {'nome': 'Grupo GL', 'empresa_id': str(cena['empresa']),
             'mostrar_nome_executor': '1'}
    url = f"/api/v1/cadastros/clientes/{cena['cliente']}"
    c = fabrica.entrar(app_module, 'ger.gl@trino.com')
    r = c.post(url, data=dados)
    assert r.status_code == 403 and r.is_json
    with app_module.app.app_context():
        from app import User
        from facilities.cadastros import servico as cad
        cad.salvar_contratante(db.session.get(Contratante, cena['cliente']), dados,
                               db.session.get(User, cena['ger']))
        db.session.commit()
    with app_module.app.app_context():
        assert not db.session.get(Contratante, cena['cliente']).mostrar_nome_executor
    assert fabrica.frases(fabrica.enviar(auth_client, url, dados)) == ['Cliente atualizado.']
    with app_module.app.app_context():
        assert db.session.get(Contratante, cena['cliente']).mostrar_nome_executor


def test_local_de_outro_cliente_da_404(app_module, cena, liberado):
    c = _cliente(app_module)
    with app_module.app.app_context():
        hn_id = fabrica.local('Hospital Norte').id
    r = c.get(f'/api/v1/cliente/locais/{hn_id}')
    assert r.status_code == 404 and r.is_json and 'Hospital Norte' not in _corpo(r)
    assert c.get(f'/novo/cliente/locais/{hn_id}').status_code == 404


# ── A cobrança ────────────────────────────────────────────────────────────

def test_prazo_minimo_de_24_horas():
    from facilities.portal.servico import RegraDaCobranca, prazo_escolhido, prazo_minimo
    # 18/10 às 22h em Brasília: amanhã às 23h59 ainda passa das 24 h.
    agora = tempo.para_utc(datetime(2026, 10, 18).date(), time(22, 0))
    assert prazo_minimo(agora).isoformat() == '2026-10-19'
    # 18/10 às 23h59 + 1 min... o fim do dia 19 fica a 24 h exatas: vale.
    agora = tempo.para_utc(datetime(2026, 10, 18).date(), time(23, 59))
    assert prazo_minimo(agora).isoformat() == '2026-10-19'
    agora = tempo.para_utc(datetime(2026, 10, 18).date(), time(8, 0))
    with pytest.raises(RegraDaCobranca):
        prazo_escolhido('2026-10-18', agora)
    p = prazo_escolhido('2026-10-19', agora)
    assert tempo.local(p).strftime('%d/%m %H:%M') == '19/10 23:59'
    with pytest.raises(RegraDaCobranca):
        prazo_escolhido('2027-12-01', agora)
    with pytest.raises(RegraDaCobranca):
        prazo_escolhido('ontem', agora)


def _recusa(c, url, dados, frase):
    """A regra recusou o envio: 400, com a frase em ``error`` e nos recados."""
    j = fabrica.enviar(c, url, dados, status=400)
    assert j['error'] == frase and fabrica.frases(j) == [frase], (url, j)


def test_cobranca_do_comeco_ao_fim(app_module, cena, liberado):
    from app import db
    from facilities.core.models import Notification
    from facilities.portal.models import Cobranca
    c = _cliente(app_module)
    dados = {'client_id': cena['local'], 'titulo': 'Banheiro sujo',
             'texto': 'O 2º andar está sem limpeza.'}
    j = fabrica.enviar(c, '/api/v1/cliente/cobrancas', {**dados, 'prazo': _data(0)}, status=400)
    assert 'pelo menos 24 horas' in j['error']
    with app_module.app.app_context():
        assert Cobranca.query.count() == 0                  # hoje: menos de 24 h
    j = fabrica.enviar(c, '/api/v1/cliente/cobrancas', {**dados, 'prazo': _data(3)})
    with app_module.app.app_context():
        cob = Cobranca.query.one()
        cid = cob.id
        avisados = {n.user_id for n in Notification.query.filter_by(notification_type='cobranca')}
    assert j['destino'] == f'/novo/cliente/cobrancas/{cid}'
    assert fabrica.frases(j) == [f'Cobrança CB-{cid:05d} enviada à coordenação da operação.']
    # A coordenação do contrato e o gerente do cliente; ninguém de outro local.
    assert {cena['coord'], cena['ger']} <= avisados
    assert cena['outro'] not in avisados and cena['sup'] not in avisados
    # Aparece em Demandas, com a data escolhida.
    coord = fabrica.entrar(app_module, 'coord.gl@trino.com')
    [item] = fabrica.ler(coord, '/api/v1/demandas/?tipo=cobranca')['itens']
    assert (item['titulo'], item['numero'], item['estado'], item['link']) == \
        ('Banheiro sujo', f'CB-{cid:05d}', 'Aguardando a coordenação', f'/novo/cobrancas/{cid}')
    assert item['prazo'] == (tempo.hoje() + timedelta(days=3)).strftime('%d/%m') + ' 23:59'
    # O encarregado vê, mas não responde (o supervisor responde desde a regra
    # B, 05/11/2026: ver test_auditoria_permissoes); coordenador de outro
    # local nem abre.
    interna, responder = f'/api/v1/cobrancas/{cid}', f'/api/v1/cobrancas/{cid}/responder'
    enc = fabrica.entrar(app_module, 'enc.gl@trino.com')
    assert enc.get(f'/novo/cobrancas/{cid}').status_code == 200
    assert fabrica.ler(enc, interna)['pode_responder'] is False
    _recusa(enc, responder, {'texto': 'do encarregado'},
            'Quem responde a cobrança é a coordenação ou a supervisão da operação.')
    de_fora = fabrica.entrar(app_module, 'coord.hn@trino.com')
    assert de_fora.get(f'/novo/cobrancas/{cid}').status_code == 403
    r = de_fora.get(interna)
    assert r.status_code == 403 and r.is_json and 'Banheiro sujo' not in _corpo(r)
    assert de_fora.post(responder, data={'texto': 'de fora'}).status_code == 403
    with app_module.app.app_context():
        assert db.session.get(Cobranca, cid).status == 'aberta'
    # O cliente ainda não encerra: falta a resposta.
    confirmar = f'/api/v1/cliente/cobrancas/{cid}/confirmar'
    reabrir = f'/api/v1/cliente/cobrancas/{cid}/reabrir'
    _recusa(c, confirmar, {}, 'Só dá para confirmar depois da resposta da coordenação.')
    with app_module.app.app_context():
        assert db.session.get(Cobranca, cid).status == 'aberta'
    j = fabrica.enviar(coord, responder, {'texto': 'Limpeza refeita às 14h.'})
    assert j['destino'] == f'/novo/cobrancas/{cid}'
    assert fabrica.frases(j) == ['Resposta enviada. O cliente confirma ou reabre pelo portal.']
    with app_module.app.app_context():
        assert db.session.get(Cobranca, cid).status == 'respondida'
        assert Notification.query.filter_by(user_id=cena['cli'],
                                            notification_type='cobranca').count() == 1
    # Responder de novo não vale.
    _recusa(coord, responder, {'texto': 'segunda'},
            'Esta cobrança já foi respondida. Espere o cliente confirmar ou reabrir.')
    r = c.get(f'/api/v1/cliente/cobrancas/{cid}')
    assert [(e['autor'], e['texto']) for e in r.get_json()['eventos']] == [
        ('Cliente', 'O 2º andar está sem limpeza.'), ('Coordenação', 'Limpeza refeita às 14h.')]
    assert 'Carla Coordenadora' not in _corpo(r) and 'segunda' not in _corpo(r)
    # A equipe não encerra pelo portal.
    r = coord.post(confirmar)
    assert r.status_code == 403 and r.is_json
    with app_module.app.app_context():
        assert db.session.get(Cobranca, cid).status == 'respondida'
    # Reabrir pede o que falta e uma data nova (≥ 24 h).
    j = fabrica.enviar(c, reabrir, {'texto': 'Ainda sujo', 'prazo': _data(0)}, status=400)
    assert 'pelo menos 24 horas' in j['error']
    with app_module.app.app_context():
        assert db.session.get(Cobranca, cid).status == 'respondida'
    j = fabrica.enviar(c, reabrir, {'texto': 'Ainda sujo', 'prazo': _data(5)})
    assert fabrica.frases(j) == ['Cobrança reaberta. A coordenação da operação foi avisada.']
    with app_module.app.app_context():
        cob = db.session.get(Cobranca, cid)
        assert cob.status == 'aberta' and cob.reaberturas == 1
        assert tempo.local(cob.prazo).date().isoformat() == _data(5)
    fabrica.enviar(coord, responder, {'texto': 'Refeito de novo.'})
    j = fabrica.enviar(c, confirmar, {'texto': 'Agora sim'})
    assert fabrica.frases(j) == ['Obrigado! Cobrança encerrada.']
    with app_module.app.app_context():
        cob = db.session.get(Cobranca, cid)
        assert cob.status == 'fechada' and cob.fechada_em is not None
        assert [e.tipo for e in cob.eventos] == ['aberta', 'resposta', 'reaberta', 'resposta',
                                                 'confirmada']
    # Encerrada: sai de Demandas.
    assert fabrica.ler(coord, '/api/v1/demandas/?tipo=cobranca')['itens'] == []


def test_cobranca_so_nos_locais_do_cliente(app_module, cena, liberado):
    from facilities.portal.models import Cobranca
    with app_module.app.app_context():
        hn_id = fabrica.local('Hospital Norte').id
    c = _cliente(app_module)
    _recusa(c, '/api/v1/cliente/cobrancas', {'client_id': hn_id, 'titulo': 'Invasão',
                                             'texto': 'x', 'prazo': _data(3)},
            'Escolha uma das suas operações.')
    _recusa(c, '/api/v1/cliente/cobrancas', {'client_id': cena['local'], 'titulo': '',
                                             'texto': 'x', 'prazo': _data(3)},
            'Diga em poucas palavras o que está cobrando.')
    with app_module.app.app_context():
        assert Cobranca.query.count() == 0


def test_cobranca_atrasada_aparece_como_atrasada(app_module, cena, liberado):
    from app import User, db
    from facilities import demandas
    from facilities.portal import servico
    with app_module.app.app_context():
        cob = servico.abrir(db.session.get(User, cena['cli']), {
            'client_id': str(cena['local']), 'titulo': 'Vidros', 'texto': 'Limpar',
            'prazo': _data(2)})
        db.session.commit()
        depois = cob.prazo + timedelta(minutes=1)
        itens = [i for i in demandas.demandas([cena['local']], agora=depois)
                 if i['tipo'] == 'cobranca']
        assert itens and itens[0]['situacao'] == 'atrasada'
        assert cob.atrasada(depois)
