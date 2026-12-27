"""As correções do teste de estresse (27/12/2026) — um bloco por item.

6. Centro de custo repetido: o código de um local (e o de um cliente) não
   entra em outro; a recusa diz de quem ele já é. Vale no "Novo contrato", em
   "Áreas e rotas dos clientes", em Cadastros › Clientes e em Administração ›
   Locais. Editar o resto de um cadastro antigo, sem mexer no código, passa.
"""
import re
import uuid

import pytest

from tests import fabrica
from tests.fabrica import enviar, frases, ler
from tests.test_novo_contrato import (  # noqa: F401  (fixture e auxiliares)
    _cliente_e_local, base)

CADASTROS = '/api/v1/cadastros'


def _novo_cliente(c, base, nome=None, centro_custo=''):  # noqa: F811
    nome = nome or f'Cliente Estresse {uuid.uuid4().hex[:6]}'
    j = enviar(c, f'{CADASTROS}/novo-contrato/cliente',
               {'nome': nome, 'centro_custo': centro_custo, 'empresa_id': str(base['empresa'])},
               content_type='multipart/form-data')
    return int(re.fullmatch(r'/novo/novo-contrato/cliente/(\d+)/local', j['destino']).group(1))


def _novo_local(c, base, ctid, codigo, status=200, nome=None):  # noqa: F811
    return enviar(c, f'{CADASTROS}/novo-contrato/cliente/{ctid}/local', {
        'name': nome or f'Local Estresse {uuid.uuid4().hex[:6]}', 'estado_id': str(base['ba']),
        'cost_center': codigo}, status=status)


# ── 6. Centro de custo repetido ───────────────────────────────────────────

def test_centro_de_custo_do_local_nao_se_repete(app_module, base):  # noqa: F811
    """O defeito: dois locais ficavam com o mesmo centro de custo, sem aviso.
    Agora o segundo é recusado, com o nome de quem já usa o código — sem
    olhar maiúsculas nem espaços, no mesmo cliente ou em outro."""
    from app import Client
    c = fabrica.entrar(app_module, 'gerente.nc@trino.com')
    ctid = _novo_cliente(c, base, nome='Cliente Um do Estresse')
    codigo = f'EST-{uuid.uuid4().hex[:6].upper()}'
    j = _novo_local(c, base, ctid, codigo, nome=f'Armazém {codigo}')
    assert 'cadastrado' in frases(j)[0]
    esperado = (f'O centro de custo "{codigo}" já é do local "Armazém {codigo}" (cliente '
                'Cliente Um do Estresse). Cada local tem o seu código: use outro ou deixe o '
                'campo em branco.')
    # No mesmo cliente, com outra caixa e espaços nas pontas.
    j = _novo_local(c, base, ctid, f'  {codigo.lower()} ', status=400)
    assert j['error'] == esperado
    # Em outro cliente também: o código é da casa, não do cliente.
    outro = _novo_cliente(c, base)
    assert _novo_local(c, base, outro, codigo, status=400)['error'] == esperado
    # Pelo cadastro simplificado ("Novo centro de custo") é a mesma regra.
    j = enviar(c, f'{CADASTROS}/centros/clientes/{outro}/centros', {
        'name': f'CD {uuid.uuid4().hex[:6]}', 'cost_center': codigo,
        'estado_id': str(base['ba'])}, status=400)
    assert j['error'] == esperado
    with app_module.app.app_context():
        assert Client.query.filter_by(cost_center=codigo).count() == 1
    # Sem código, ou com outro código, entra.
    assert 'cadastrado' in frases(_novo_local(c, base, outro, ''))[0]
    assert 'cadastrado' in frases(_novo_local(c, base, outro, codigo + '-B'))[0]


def test_centro_de_custo_na_administracao_de_locais(app_module, auth_client):
    """Administração › Locais: criar ou trocar para um código que já é de
    outro local é recusado; salvar o local sem mexer no código passa, mesmo
    que o cadastro antigo já estivesse repetido."""
    from app import Client, db
    api = '/api/v1/admin/contratos'
    codigo = f'ADM-{uuid.uuid4().hex[:6].upper()}'
    nome_a, nome_b = f'Local A {codigo}', f'Local B {codigo}'
    enviar(auth_client, api, {'name': nome_a, 'cost_center': codigo})
    j = enviar(auth_client, api, {'name': nome_b, 'cost_center': codigo.lower()}, status=400)
    assert j['error'] == (f'O centro de custo "{codigo}" já é do local "{nome_a}". Cada local '
                          'tem o seu código: use outro ou deixe o campo em branco.')
    enviar(auth_client, api, {'name': nome_b, 'cost_center': codigo + '-2'})
    with app_module.app.app_context():
        a = Client.query.filter_by(name=nome_a).one().id
        b = Client.query.filter_by(name=nome_b).one().id
    # Trocar o código de B para o de A: recusado, e B fica como estava.
    j = enviar(auth_client, f'{api}/{b}', {'name': nome_b, 'cost_center': codigo,
                                           'is_active': '1'}, status=400)
    assert f'já é do local "{nome_a}"' in j['error']
    with app_module.app.app_context():
        assert db.session.get(Client, b).cost_center == codigo + '-2'
        # Um repetido ANTIGO (gravado antes da regra) não trava a edição do resto.
        db.session.get(Client, b).cost_center = codigo
        db.session.commit()
    j = enviar(auth_client, f'{api}/{b}', {'name': nome_b, 'cost_center': codigo,
                                           'endereco': 'Rua do Estresse, 1', 'is_active': '1'})
    assert frases(j) == [f'Local {nome_b} atualizado.']
    # O local desativado continua dono do código (o histórico dele sai com ele).
    enviar(auth_client, f'{api}/{a}', {'name': nome_a, 'cost_center': codigo})
    with app_module.app.app_context():
        assert not db.session.get(Client, a).is_active
        db.session.get(Client, b).cost_center = None
        db.session.commit()
    j = enviar(auth_client, api, {'name': f'Local C {codigo}', 'cost_center': codigo}, status=400)
    assert j['error'].startswith(f'O centro de custo "{codigo}" já é do local "{nome_a}", que '
                                 'está desativado.')


def test_centro_de_custo_do_cliente_nao_se_repete(app_module, base):  # noqa: F811
    """O centro de custo "pai" (o do cliente) também é de um cliente só."""
    from facilities.cadastros.models import Contratante
    c = fabrica.entrar(app_module, 'gerente.nc@trino.com')
    codigo = f'CLI{uuid.uuid4().hex[:4].upper()}'
    _novo_cliente(c, base, nome='Cliente Dono do Código', centro_custo=codigo)
    j = enviar(c, f'{CADASTROS}/novo-contrato/cliente',
               {'nome': 'Cliente Repetido', 'centro_custo': f' {codigo.lower()}',
                'empresa_id': str(base['empresa'])},
               status=400, content_type='multipart/form-data')
    assert j['error'] == (f'O centro de custo "{codigo}" já é do cliente "Cliente Dono do '
                          'Código". Cada cliente tem o seu código: use outro ou deixe o campo '
                          'em branco.')
    with app_module.app.app_context():
        assert Contratante.query.filter_by(nome='Cliente Repetido').count() == 0
        assert Contratante.query.filter_by(nome='Cliente Dono do Código').count() == 1


def test_centro_de_custo_em_cadastros_clientes(app_module, auth_client, base):  # noqa: F811
    """Cadastros › Clientes (o administrador): o mesmo código em dois clientes
    é recusado ao criar e ao trocar; salvar sem mexer no código passa."""
    from app import db
    from facilities.cadastros.models import Contratante
    api = f'{CADASTROS}/clientes'
    codigo = f'CAD{uuid.uuid4().hex[:4].upper()}'
    form = {'empresa_id': str(base['empresa'])}
    enviar(auth_client, api, {**form, 'nome': 'Cliente Alfa', 'centro_custo': codigo})
    j = enviar(auth_client, api, {**form, 'nome': 'Cliente Beta', 'centro_custo': codigo},
               status=400)
    assert j['error'].startswith(f'O centro de custo "{codigo}" já é do cliente "Cliente Alfa".')
    enviar(auth_client, api, {**form, 'nome': 'Cliente Beta', 'centro_custo': codigo + 'B'})
    with app_module.app.app_context():
        alfa = Contratante.query.filter_by(nome='Cliente Alfa').one().id
        beta = Contratante.query.filter_by(nome='Cliente Beta').one().id
    j = enviar(auth_client, f'{api}/{beta}', {**form, 'nome': 'Cliente Beta',
                                              'centro_custo': codigo}, status=400)
    assert 'já é do cliente "Cliente Alfa"' in j['error']
    # O dono salva o próprio cadastro sem trocar o código: passa.
    enviar(auth_client, f'{api}/{alfa}', {**form, 'nome': 'Cliente Alfa Renomeado',
                                          'centro_custo': codigo})
    with app_module.app.app_context():
        assert db.session.get(Contratante, alfa).nome == 'Cliente Alfa Renomeado'
        assert db.session.get(Contratante, beta).centro_custo == codigo + 'B'


# ── 5. O cadastro de equipe é do cliente do local ─────────────────────────

def _id_do_local(j):
    return int(re.fullmatch(r'/novo/novo-contrato/(\d+)/estrutura', j['destino']).group(1))


@pytest.fixture()
def dois_clientes(app_module, base):  # noqa: F811
    """O gerente com dois clientes: o Alfa (dois locais) e o Beta (um local).
    Cada cliente tem o seu supervisor; a coordenadora cuida só do 2º local do
    Alfa. Todos respondem ao gerente."""
    from app import User, db
    c = fabrica.entrar(app_module, 'gerente.nc@trino.com')
    sufixo = uuid.uuid4().hex[:6]
    alfa = _novo_cliente(c, base, nome=f'Alfa {sufixo}')
    beta = _novo_cliente(c, base, nome=f'Beta {sufixo}')
    a1 = _id_do_local(_novo_local(c, base, alfa, '', nome=f'Alfa Armazém 1 {sufixo}'))
    a2 = _id_do_local(_novo_local(c, base, alfa, '', nome=f'Alfa Armazém 2 {sufixo}'))
    b1 = _id_do_local(_novo_local(c, base, beta, '', nome=f'Beta Loja 1 {sufixo}'))
    with app_module.app.app_context():
        sup_a = fabrica.pessoa(app_module, 'sup.alfa@trino.com', 'supervisor', locais=[a1],
                               nome='Supervisor Alfa')
        sup_b = fabrica.pessoa(app_module, 'sup.beta@trino.com', 'supervisor', locais=[b1],
                               nome='Supervisor Beta')
        coord_a = fabrica.pessoa(app_module, 'coord.alfa@trino.com', 'pleno', locais=[a2],
                                 nome='Coordenadora Alfa')
        for uid in (sup_a, sup_b, coord_a):
            db.session.get(User, uid).superior_id = base['gerente']
        # O coordenador da base não cuida de nenhum destes locais.
        db.session.commit()
    return {'c': c, 'alfa': alfa, 'beta': beta, 'a1': a1, 'a2': a2, 'b1': b1, 'sufixo': sufixo,
            'sup_a': sup_a, 'sup_b': sup_b, 'coord_a': coord_a, **base}


def test_equipe_do_local_lista_so_o_cliente_dele(app_module, dois_clientes):
    """O defeito: a tela de equipe de um local do Alfa oferecia, em "Responde
    a" e nos locais, as pessoas e os locais do Beta (a carteira inteira de
    quem convida). Agora vêm os do cliente do local — pela mesma régua de
    "quem faz" da rota — e os locais do outro cliente ficam à parte."""
    d, s = dois_clientes, dois_clientes['sufixo']
    tela = ler(d['c'], f"{CADASTROS}/novo-contrato/{d['a1']}/equipe")
    assert tela['local']['cliente'] == f'Alfa {s}'
    # "Responde a": quem cuida de algum local do Alfa (o supervisor do 1º
    # armazém e a coordenadora do 2º). O supervisor do Beta e o coordenador
    # que não cuida de local nenhum do cliente ficam de fora.
    assert sorted(x['nome'] for x in tela['superiores']) == ['Coordenadora Alfa',
                                                              'Supervisor Alfa']
    # Os locais para marcar: os dois do Alfa. O do Beta, à parte, com o nome do cliente.
    assert [x['nome'] for x in tela['locais']] == [f'Alfa Armazém 1 {s}', f'Alfa Armazém 2 {s}']
    assert tela['outros_locais'] == [{'cliente': f'Beta {s}',
                                      'locais': [{'id': d['b1'], 'nome': f'Beta Loja 1 {s}'}]}]
    # Do outro lado é o espelho.
    tela = ler(d['c'], f"{CADASTROS}/novo-contrato/{d['b1']}/equipe")
    assert [x['nome'] for x in tela['superiores']] == ['Supervisor Beta']
    assert [x['id'] for x in tela['locais']] == [d['b1']]
    assert [g['cliente'] for g in tela['outros_locais']] == [f'Alfa {s}']
    assert sorted(x['id'] for x in tela['outros_locais'][0]['locais']) == sorted([d['a1'], d['a2']])


def test_quem_escala_na_rota_e_quem_responde_no_convite_sao_a_mesma_regua(app_module,
                                                                           dois_clientes):
    """A lista de "quem faz" da rota já era só a do local; o cadastro de
    equipe passa a usar a mesma conta (``hierarquia.quem_ve_os_locais``)."""
    from facilities.cadastros import montagem
    from facilities.core.hierarquia import quem_ve_o_local, quem_ve_os_locais
    from facilities.core.models import Client, User
    from facilities.rotas.servico import pessoas_escalaveis
    from app import db
    d = dois_clientes
    with app_module.app.app_context():
        assert [u.name for u in pessoas_escalaveis(d['a1'])] == ['Supervisor Alfa']
        assert [u.name for u in pessoas_escalaveis(d['b1'])] == ['Supervisor Beta']
        # Vários locais de uma vez = a união de um por um.
        juntos = quem_ve_os_locais([d['a1'], d['a2']])
        assert juntos == quem_ve_o_local(d['a1']) | quem_ve_o_local(d['a2'])
        assert {d['sup_a'], d['coord_a'], d['gerente']} <= juntos and d['sup_b'] not in juntos
        assert quem_ve_os_locais([]) == set()
        gerente = db.session.get(User, d['gerente'])
        a1 = db.session.get(Client, d['a1'])
        assert {u.id for u in montagem.superiores_do_local(gerente, a1)} == {
            d['gerente'], d['sup_a'], d['coord_a']}


def test_convite_e_locais_de_outro_cliente_continuam_ao_alcance(app_module, dois_clientes):
    """A lista mudou; o que o envio aceita, não: quem atende dois clientes
    ainda recebe os locais dos dois (a parte "outros clientes" da tela)."""
    from app import User, db
    d = dois_clientes
    j = enviar(d['c'], f"{CADASTROS}/novo-contrato/{d['a1']}/equipe/{d['sup_a']}/locais",
               {'locais': [str(d['a1']), str(d['b1'])]})
    assert frases(j)[0].startswith('Locais de Supervisor Alfa atualizados: ')
    with app_module.app.app_context():
        assert {c.id for c in db.session.get(User, d['sup_a']).clients} == {d['a1'], d['b1']}
    # Agora ele cuida também do Beta: entra no "Responde a" do local do Beta,
    # e a tela do Alfa mostra o local do Beta dele (marcado) na parte dos outros.
    tela = ler(d['c'], f"{CADASTROS}/novo-contrato/{d['b1']}/equipe")
    assert sorted(x['nome'] for x in tela['superiores']) == ['Supervisor Alfa', 'Supervisor Beta']
    tela = ler(d['c'], f"{CADASTROS}/novo-contrato/{d['a1']}/equipe")
    [rui] = [u for u in tela['equipe'] if u['id'] == d['sup_a']]
    assert sorted(rui['locais']) == sorted([d['a1'], d['b1']])
    assert d['b1'] in {x['id'] for g in tela['outros_locais'] for x in g['locais']}


# ── 4. A passagem de turno não nasce bloqueada no cliente novo ────────────

PASSAGEM = '/api/v1/passagem/turno'
MODELO_PADRAO = '/passagem-de-turno/api/modelo-padrao'
NOME_DO_PADRAO = 'Limpeza e conservação — rotina do turno'


def test_local_novo_ja_nasce_com_o_modelo_padrao_de_passagem(app_module, base):  # noqa: F811
    """O defeito: no cliente novo a passagem abria bloqueada ("não tem um
    modelo de passagem... peça ao gestor"). Agora o local criado pelo
    assistente já tem o modelo de limpeza — e a passagem salva de primeira."""
    from facilities.passagem.models import DiarioArea, DiarioConfiguracao, DiarioTurno
    c = fabrica.entrar(app_module, 'gerente.nc@trino.com')
    ctid = _novo_cliente(c, base)
    cid = _id_do_local(_novo_local(c, base, ctid, ''))
    with app_module.app.app_context():
        [cfg] = DiarioConfiguracao.query.filter_by(client_id=cid).all()
        assert (cfg.nome, cfg.ativo) == (NOME_DO_PADRAO, True)
        assert DiarioArea.query.get(cfg.area_id).nome == 'Limpeza e conservação'
        cfg_id = cfg.id
    tela = ler(c, f'{PASSAGEM}?client_id={cid}')
    assert [m['nome'] for m in tela['configs']] == [NOME_DO_PADRAO]
    assert [a['nome'] for a in tela['areas']] == ['Limpeza e conservação']
    assert [t['nome'] for t in tela['configs'][0]['turnos']] == ['1º Turno', '2º Turno', '3º Turno']
    assert tela['pode_configurar'] is True
    assert tela['links']['configurar'] == f'/novo/passagem-de-turno/configuracao?client_id={cid}'
    # O primeiro turno do cliente novo salva (antes: 400, "não tem um modelo").
    r = c.post('/passagem-de-turno/api/turnos', json={
        'client_id': cid, 'configuracao_id': cfg_id, 'data_turno': tela['hoje'],
        'turno': '1º Turno', 'dados': {}, 'finalizar': False})
    assert r.status_code in (200, 201), r.get_data(as_text=True)[:300]
    with app_module.app.app_context():
        assert DiarioTurno.query.filter_by(client_id=cid).count() == 1


def test_local_criado_pelo_administrador_tambem_nasce_com_o_modelo(app_module, auth_client):
    from app import Client
    from facilities.passagem.models import DiarioConfiguracao
    nome = f'Local Passagem {uuid.uuid4().hex[:6]}'
    enviar(auth_client, '/api/v1/admin/contratos', {'name': nome})
    with app_module.app.app_context():
        cid = Client.query.filter_by(name=nome).one().id
        assert [m.nome for m in DiarioConfiguracao.query.filter_by(client_id=cid)] == [
            NOME_DO_PADRAO]


def test_local_antigo_sem_modelo_ganha_o_botao_do_modelo_padrao(app_module):
    """O local que já existia sem modelo continua bloqueado para quem está no
    posto, mas quem pode configurar cria o modelo padrão com um toque — sem
    duplicar, sem reativar nada sozinho."""
    from app import db
    from facilities.passagem.models import DiarioConfiguracao
    with app_module.app.app_context():
        loc = fabrica.local().id
        fabrica.pessoa(app_module, 'gestora.passagem@trino.com', 'pleno', locais=[loc],
                       nome='Gestora Passagem')
        fabrica.pessoa(app_module, 'asg.passagem@trino.com', 'encarregado', locais=[loc],
                       nome='ASG Passagem')
        assert DiarioConfiguracao.query.filter_by(client_id=loc).count() == 0
    gestora = fabrica.entrar(app_module, 'gestora.passagem@trino.com')
    asg = fabrica.entrar(app_module, 'asg.passagem@trino.com')
    # Quem está no posto: sem botão (e o envio dele é recusado).
    tela = ler(asg, f'{PASSAGEM}?client_id={loc}')
    assert tela['configs'] == [] and tela['pode_configurar'] is False
    assert asg.post(MODELO_PADRAO, json={'client_id': loc}).status_code == 403
    # A gestão: vê o botão e cria.
    tela = ler(gestora, f'{PASSAGEM}?client_id={loc}')
    assert tela['configs'] == [] and tela['pode_configurar'] is True
    r = gestora.post(MODELO_PADRAO, json={'client_id': loc})
    assert r.status_code == 200 and r.get_json()['criados'] == [NOME_DO_PADRAO]
    assert r.get_json()['mensagem'] == (f'Modelo padrão criado: {NOME_DO_PADRAO}. Ajuste o que '
                                        'precisar em Configurar.')
    assert [m['nome'] for m in ler(asg, f'{PASSAGEM}?client_id={loc}')['configs']] == [
        NOME_DO_PADRAO]
    # De novo: nada duplica.
    r = gestora.post(MODELO_PADRAO, json={'client_id': loc})
    assert r.status_code == 200 and r.get_json()['criados'] == []
    with app_module.app.app_context():
        [cfg] = DiarioConfiguracao.query.filter_by(client_id=loc).all()
        # O gestor desativou o padrão: o botão não o reativa sozinho — diz onde resolver.
        cfg.ativo = False
        db.session.commit()
    r = gestora.post(MODELO_PADRAO, json={'client_id': loc})
    assert r.status_code == 409 and 'está desativado' in r.get_json()['error']
    # Sem o local no envio: 400 com a frase, não 500.
    assert gestora.post(MODELO_PADRAO, json={}).status_code == 400
    # Local que não é da carteira dela: recusado.
    with app_module.app.app_context():
        outro = fabrica.local(fabrica.CONTRATOS_SEMEADOS[1]).id
    assert gestora.post(MODELO_PADRAO, json={'client_id': outro}).status_code in (403, 404)
    with app_module.app.app_context():
        assert DiarioConfiguracao.query.filter_by(client_id=outro).count() == 0


# ── 1. A equipe de hoje sai das rotas; a tela do supervisor é por cliente ──

EQUIPE = '/api/v1/campo/equipe'


@pytest.fixture()
def supervisao(app_module, dois_clientes):
    """A supervisora cuida de três locais de dois clientes. Em cada cliente há
    uma rota com um ASG escalado — e NENHUMA escala de posto lançada (o caso
    do teste de estresse: "equipe de hoje vazia com ASG escalado na rota")."""
    from datetime import timedelta
    from app import Client, User, db
    from facilities import tempo
    from facilities.cadastros import servico as cad
    from facilities.rotas import servico as rotas
    d, ids = dois_clientes, {}
    with app_module.app.app_context():
        ids['sup'] = fabrica.pessoa(app_module, 'sup.dia@trino.com', 'supervisor',
                                    locais=[d['a1'], d['a2'], d['b1']], nome='Sueli Supervisora')
        ids['ana'] = fabrica.pessoa(app_module, 'ana.rota@trino.com', 'encarregado',
                                    locais=[d['a1']], nome='Ana da Rota')
        ids['bruno'] = fabrica.pessoa(app_module, 'bruno.rota@trino.com', 'encarregado',
                                      locais=[d['b1']], nome='Bruno da Rota')
        ids['carla'] = fabrica.pessoa(app_module, 'carla.rota@trino.com', 'encarregado',
                                      locais=[d['a1']], nome='Carla Reserva')
        db.session.get(User, ids['sup']).superior_id = d['gerente']
        for chave, quem in (('a1', 'ana'), ('b1', 'bruno')):
            loc = db.session.get(Client, d[chave])
            setor = cad.salvar_setor(loc, None, {'nome': 'Geral'}, None)
            amb = cad.salvar_ambiente(loc, None, {'nome': 'Banheiro', 'setor_id': setor.id}, None)
            ponto = cad.salvar_ponto(loc, None, {'nome': 'Porta', 'ambiente_id': amb.id}, None)
            m = rotas.criar_modelo(loc.id, {'nome': 'Banheiro'}, None)
            rotas.publicar(m, rotas.normalizar_itens([{'texto': 'Limpo?', 'tipo': 'sim_nao'}]),
                           {}, None)
            rota = rotas.salvar_rota(loc, None, {
                'nome': 'Manhã', 'turno': '1º Turno', 'hora_inicio': '00:00',
                'hora_fim': '23:59', 'tolerancia_min': '60', 'dias_semana': '1234567'})
            rotas.salvar_item(rota, None, {'ponto_id': ponto.id, 'modelo_id': m.id,
                                           'horarios': '08:00, 12:00'})
            rotas.salvar_escala(rota, {
                'user_id': ids[quem], 'dias_semana': '1234567',
                'data_inicio': (tempo.hoje() - timedelta(days=3)).isoformat()})
            ids[f'rota_{chave}'] = rota.id
        db.session.commit()
        ids['hoje'] = tempo.hoje().isoformat()
    return {**d, **ids, 'cs': fabrica.entrar(app_module, 'sup.dia@trino.com')}


def _local_da_tela(tela, local_id):
    [loc] = [x for c in tela['clientes'] for x in c['locais'] if x['id'] == local_id]
    return loc


def test_equipe_de_hoje_sai_das_rotas_e_a_tela_e_por_cliente(app_module, supervisao):
    """O defeito: a tela lia só a escala de posto — com o ASG escalado na
    rota, vinha "Ninguém escalado neste dia nos seus locais"."""
    d, s = supervisao, supervisao['sufixo']
    tela = ler(d['cs'], EQUIPE)
    assert tela['e_hoje'] is True and tela['cliente'] is None
    # Por cliente, em ordem de nome; o local sem rota nem escala vai à parte.
    assert [c['nome'] for c in tela['clientes']] == [f'Alfa {s}', f'Beta {s}']
    alfa, beta = tela['clientes']
    assert [x['id'] for x in alfa['locais']] == [d['a1']]
    assert alfa['sem_nada'] == [f'Alfa Armazém 2 {s}']
    assert [x['id'] for x in beta['locais']] == [d['b1']] and beta['sem_nada'] == []
    # O filtro: todos + um botão por cliente, cada um com o seu endereço.
    assert [(f['id'], f['nome']) for f in tela['filtro']] == [
        (None, 'Todos os clientes'), (d['alfa'], f'Alfa {s}'), (d['beta'], f'Beta {s}')]
    assert tela['filtro'][1]['url'].endswith(f"/app/equipe?data={d['hoje']}&cliente={d['alfa']}")
    # A equipe do dia: quem a ROTA escala, com o horário da rota.
    a1 = _local_da_tela(tela, d['a1'])
    assert a1['linhas'] == [{
        'escala_id': None, 'funcionario_id': None, 'funcionario': 'Ana da Rota',
        'detalhe': 'Rota Manhã · 00:00 às 23:59 · Encarregado / ASG', 'presenca': None,
        'da_rota': {'rota_id': d['rota_a1'], 'user_id': d['ana']}}]
    assert [x['funcionario'] for x in _local_da_tela(tela, d['b1'])['linhas']] == [
        'Bruno da Rota']
    # O andamento das rotas do dia, no mesmo cartão (as tarefas nascem aqui
    # se o agendador ainda não rodou).
    [rota] = a1['rotas']
    assert (rota['nome'], rota['horario'], rota['quem'], rota['total'], rota['feitas']) == (
        'Manhã', '00:00 às 23:59', 'Ana da Rota', 2, 0)
    assert 0 <= rota['atrasadas'] <= 2 and rota['nao_feitas'] == 0
    assert a1['url_rotas'] == f"/novo/rotas/locais/{d['a1']}/dia?data={d['hoje']}"
    # Quem ainda não tem cadastro de funcionário pode cobrir (vai pelo login).
    assert {'id': f"u{d['carla']}", 'nome': 'Carla Reserva'} in a1['cobridores']
    # A lista de antes (os locais com equipe no dia) continua vindo.
    assert sorted(x['id'] for x in tela['locais']) == sorted([d['a1'], d['b1']])

    # Um cliente só: a tela do supervisor por cliente.
    tela = ler(d['cs'], f"{EQUIPE}?cliente={d['beta']}")
    assert tela['cliente'] == d['beta']
    assert [c['nome'] for c in tela['clientes']] == [f'Beta {s}']
    assert [x['id'] for x in tela['locais']] == [d['b1']]
    assert f"cliente={d['beta']}" in tela['ontem']
    # Cliente que não é dela (ou lixo no endereço): volta a mostrar todos.
    assert ler(d['cs'], f'{EQUIPE}?cliente=999999')['cliente'] is None
    assert ler(d['cs'], f'{EQUIPE}?cliente=abc')['cliente'] is None


def test_presenca_e_cobertura_de_quem_esta_escalado_na_rota(app_module, supervisao):
    from app import db
    from facilities.equipes.models import (Cobertura, EscalaTrabalho, Funcionario, Posto,
                                           Presenca)
    from facilities.rotas.models import TarefaDia
    d = supervisao
    ler(d['cs'], EQUIPE)                       # as tarefas de hoje nascem aqui
    envio = {'rota_id': str(d['rota_a1']), 'user_id': str(d['ana']), 'data': d['hoje']}
    j = enviar(d['cs'], f'{EQUIPE}/presenca', {**envio, 'situacao': 'veio',
                                               'cliente': str(d['alfa'])})
    assert frases(j) == ['Ana da Rota: veio.']
    assert j['destino'].endswith(f"cliente={d['alfa']}#rota-{d['rota_a1']}-{d['ana']}")
    with app_module.app.app_context():
        # O funcionário (do login) e o posto (da rota) nasceram com a presença;
        # escala de posto, nenhuma — a escala do dia continua saindo da rota.
        ana = Funcionario.query.filter_by(user_id=d['ana']).one()
        assert (ana.client_id, ana.nome, ana.funcao) == (d['a1'], 'Ana da Rota',
                                                         'Encarregado / ASG')
        posto = Posto.query.filter_by(rota_id=d['rota_a1']).one()
        assert (posto.nome, posto.hora_inicio.strftime('%H:%M'),
                posto.hora_fim.strftime('%H:%M')) == ('Manhã', '00:00', '23:59')
        [p] = Presenca.query.filter_by(client_id=d['a1']).all()
        assert (p.funcionario_id, p.posto_id, p.situacao, p.registrada_por) == (
            ana.id, posto.id, 'veio', d['sup'])
        assert EscalaTrabalho.query.filter_by(client_id=d['a1']).count() == 0
        ana_id, presenca_id = ana.id, p.id
    linha = _local_da_tela(ler(d['cs'], EQUIPE), d['a1'])['linhas'][0]
    assert linha['presenca']['situacao'] == 'veio' and linha['funcionario_id'] == ana_id
    assert linha['da_rota'] == {'rota_id': d['rota_a1'], 'user_id': d['ana']}

    # Corrigir para falta e registrar quem cobriu: a Carla ainda não tinha
    # cadastro de funcionário — vai pelo login, e as tarefas da rota passam a ela.
    assert frases(enviar(d['cs'], f'{EQUIPE}/presenca', {**envio, 'situacao': 'faltou'})) == [
        'Ana da Rota: faltou. Registre quem cobriu, se alguém cobriu.']
    j = enviar(d['cs'], f'{EQUIPE}/presencas/{presenca_id}/cobertura',
               {'user_id': str(d['carla']), 'motivo': 'atestado médico'})
    assert frases(j) == ['Cobertura registrada: Carla Reserva. 2 tarefa(s) da rota passaram '
                         'para Carla Reserva.']
    with app_module.app.app_context():
        carla = Funcionario.query.filter_by(user_id=d['carla']).one()
        assert Cobertura.query.filter_by(presenca_id=presenca_id).one().funcionario_id == carla.id
        assert {t.user_id for t in TarefaDia.query.filter_by(rota_id=d['rota_a1'])
                .filter(TarefaDia.data == db.func.date(d['hoje']))} == {d['carla']}
    linha = _local_da_tela(ler(d['cs'], EQUIPE), d['a1'])['linhas'][0]
    assert linha['presenca']['cobertura'] == {'funcionario': 'Carla Reserva',
                                              'motivo': 'atestado médico'}

    # Quem não está escalado naquela rota não ganha presença por ela.
    enviar(d['cs'], f'{EQUIPE}/presenca', {'rota_id': str(d['rota_a1']),
                                           'user_id': str(d['bruno']), 'data': d['hoje'],
                                           'situacao': 'veio'}, status=400)
    # O supervisor do outro cliente não lança no local que não é dele.
    assert fabrica.entrar(app_module, 'sup.beta@trino.com').post(
        f'{EQUIPE}/presenca', data={**envio, 'situacao': 'veio'}).status_code in (403, 404)
    with app_module.app.app_context():
        assert Presenca.query.filter_by(client_id=d['a1']).count() == 1


def test_escala_de_posto_vale_no_lugar_da_linha_da_rota(app_module, supervisao):
    """Com a escala de posto lançada (o posto ligado à rota), a pessoa aparece
    uma vez só — pela escala, como sempre foi."""
    from datetime import timedelta
    from app import Client, User, db
    from facilities import tempo
    from facilities.equipes import servico as eq
    d = supervisao
    with app_module.app.app_context():
        loc = db.session.get(Client, d['a1'])
        gerente = db.session.get(User, d['gerente'])
        ana = eq.salvar_funcionario(loc, None, {'nome': 'Ana da Rota', 'funcao': 'ASG',
                                                'user_id': str(d['ana'])}, gerente)
        posto = eq.salvar_posto(loc, None, {'nome': 'Limpeza — manhã', 'hora_inicio': '07:00',
                                            'hora_fim': '15:00', 'rota_id': str(d['rota_a1'])})
        esc = eq.salvar_escala(loc, {
            'funcionario_id': ana.id, 'posto_id': posto.id, 'dias_semana': '1234567',
            'data_inicio': (tempo.hoje() - timedelta(days=3)).isoformat()}, gerente)
        db.session.commit()
        escala_id, ana_id = esc.id, ana.id
    [linha] = _local_da_tela(ler(d['cs'], EQUIPE), d['a1'])['linhas']
    assert linha == {'escala_id': escala_id, 'funcionario_id': ana_id,
                     'funcionario': 'Ana da Rota',
                     'detalhe': 'Limpeza — manhã · 07:00 às 15:00 · ASG', 'presenca': None}


def test_grade_do_mes_mostra_quem_esta_escalado_so_na_rota(app_module, supervisao):
    from datetime import date, timedelta
    d = supervisao
    hoje = date.fromisoformat(d['hoje'])
    # Os dias deste mês em que a rota escala a Ana (a escala começou há 3 dias).
    previstos = sum(1 for n in range(4) if (hoje - timedelta(days=n)).month == hoje.month)
    c = fabrica.entrar(app_module, 'gerente.nc@trino.com')
    grade = ler(c, f"/api/v1/equipes/locais/{d['a1']}/mes")
    [linha] = grade['linhas']
    assert (linha['funcionario'], linha['posto']) == ('Ana da Rota', 'Rota Manhã')
    assert grade['totais'] == {'previstos': previstos, 'lancados': 0, 'faltas': 0,
                               'cobertas': 0}
    assert linha['celulas'][hoje.day - 1]['tipo'] == 'pendente'
    ler(d['cs'], EQUIPE)
    enviar(d['cs'], f'{EQUIPE}/presenca', {'rota_id': str(d['rota_a1']),
                                           'user_id': str(d['ana']), 'data': d['hoje'],
                                           'situacao': 'veio'})
    grade = ler(c, f"/api/v1/equipes/locais/{d['a1']}/mes")
    assert grade['totais']['lancados'] == 1
    assert grade['linhas'][0]['celulas'][hoje.day - 1]['tipo'] == 'veio'
