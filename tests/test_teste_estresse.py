"""As correções do teste de estresse (27/12/2026) — um bloco por item.

1. Equipe de hoje: sai também de quem as ROTAS escalam no dia (não só das
   escalas de posto), e a tela do supervisor é uma só, por cliente.
2. Relatório do mês: a tarefa em aberto ou já venceu ou ainda vai vencer
   (colunas separadas; a futura não entra na nota); o mês em andamento traz a
   projeção do fechamento; local com movimento não aparece "sem movimento".
3. SLA do aviso pelo QR, por cliente e categoria: prazo padrão da categoria
   quando o cliente não definiu o dele (0 = sem prazo), responsável
   automático (o escalado; senão supervisor → coordenador → gerente), alerta
   de estouro uma vez só e relatório de cumprimento (tela e planilha).
4. Passagem de turno: o local novo nasce com o modelo padrão, e o local antigo
   sem modelo ganha o botão de criar.
5. Equipe do contrato: as listas mostram as pessoas e os locais do CLIENTE do
   local (a régua de "quem faz" da rota).
7. A segunda leva: o gestor do portal do cliente aparece na equipe do local;
   o checklist sugerido segue o tipo da área (a primeira palavra do nome);
   os 27 estados aparecem no cadastro do local; a etiqueta do QR diz o
   cliente e o local por extenso; o aviso do QR aparece também em Chamados.
6. Centro de custo repetido: o código de um local (e o de um cliente) não
   entra em outro; a recusa diz de quem ele já é. Vale no "Novo contrato", em
   "Áreas e rotas dos clientes", em Cadastros › Clientes e em Administração ›
   Locais. Editar o resto de um cadastro antigo, sem mexer no código, passa.
"""
import re
import uuid
from datetime import date, time, timedelta

import pytest

from facilities import tempo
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
    assert 'cadastrada' in frases(j)[0]
    esperado = (f'O centro de custo "{codigo}" já é da operação "Armazém {codigo}" (cliente '
                'Cliente Um do Estresse). Cada operação tem o seu código: use outro ou deixe o '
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
    assert 'cadastrada' in frases(_novo_local(c, base, outro, ''))[0]
    assert 'cadastrada' in frases(_novo_local(c, base, outro, codigo + '-B'))[0]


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
    assert j['error'] == (f'O centro de custo "{codigo}" já é da operação "{nome_a}". Cada operação '
                          'tem o seu código: use outro ou deixe o campo em branco.')
    enviar(auth_client, api, {'name': nome_b, 'cost_center': codigo + '-2'})
    with app_module.app.app_context():
        a = Client.query.filter_by(name=nome_a).one().id
        b = Client.query.filter_by(name=nome_b).one().id
    # Trocar o código de B para o de A: recusado, e B fica como estava.
    j = enviar(auth_client, f'{api}/{b}', {'name': nome_b, 'cost_center': codigo,
                                           'is_active': '1'}, status=400)
    assert f'já é da operação "{nome_a}"' in j['error']
    with app_module.app.app_context():
        assert db.session.get(Client, b).cost_center == codigo + '-2'
        # Um repetido ANTIGO (gravado antes da regra) não trava a edição do resto.
        db.session.get(Client, b).cost_center = codigo
        db.session.commit()
    j = enviar(auth_client, f'{api}/{b}', {'name': nome_b, 'cost_center': codigo,
                                           'endereco': 'Rua do Estresse, 1', 'is_active': '1'})
    assert frases(j) == [f'Operação {nome_b} atualizada.']
    # O local desativado continua dono do código (o histórico dele sai com ele).
    enviar(auth_client, f'{api}/{a}', {'name': nome_a, 'cost_center': codigo})
    with app_module.app.app_context():
        assert not db.session.get(Client, a).is_active
        db.session.get(Client, b).cost_center = None
        db.session.commit()
    j = enviar(auth_client, api, {'name': f'Local C {codigo}', 'cost_center': codigo}, status=400)
    assert j['error'].startswith(f'O centro de custo "{codigo}" já é da operação "{nome_a}", que '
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
    assert frases(j)[0].startswith('Operações de Supervisor Alfa atualizadas: ')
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
        ids['ana'] = fabrica.pessoa(app_module, 'ana.estresse@trino.com', 'encarregado',
                                    locais=[d['a1']], nome='Ana da Rota')
        ids['bruno'] = fabrica.pessoa(app_module, 'bruno.estresse@trino.com', 'encarregado',
                                      locais=[d['b1']], nome='Bruno da Rota')
        ids['carla'] = fabrica.pessoa(app_module, 'carla.estresse@trino.com', 'encarregado',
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
        'detalhe': 'Rota Manhã · das 00:00 às 23:59 · Encarregado', 'presenca': None,
        'da_rota': {'rota_id': d['rota_a1'], 'user_id': d['ana']},
        # Teste de estresse 4: uma pessoa = um registro (a chave é o login).
        'pessoa': f"u{d['ana']}", 'continua': False}]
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
                                                         'Encarregado')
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
        'Ana da Rota: faltou. Falta sem cobertura: as tarefas da rota de hoje continuam no '
        'nome de Ana da Rota até alguém cobrir. Registre quem cobriu.']
    j = enviar(d['cs'], f'{EQUIPE}/presencas/{presenca_id}/cobertura',
               {'user_id': str(d['carla']), 'motivo': 'atestado médico'})
    assert frases(j) == ['Cobertura registrada: Carla Reserva. 2 tarefas da rota passaram '
                         'para Carla Reserva.']
    with app_module.app.app_context():
        carla = Funcionario.query.filter_by(user_id=d['carla']).one()
        assert Cobertura.query.filter_by(presenca_id=presenca_id).one().funcionario_id == carla.id
        assert {t.user_id for t in TarefaDia.query.filter_by(rota_id=d['rota_a1'])
                .filter(TarefaDia.data == db.func.date(d['hoje']))} == {d['carla']}
    linha = _local_da_tela(ler(d['cs'], EQUIPE), d['a1'])['linhas'][0]
    assert linha['presenca']['cobertura'] == {'funcionario': 'Carla Reserva',
                                              'motivo': 'atestado médico',
                                              'causa': None, 'valor': None}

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
                     'detalhe': 'Limpeza — manhã · das 07:00 às 15:00 · ASG', 'presenca': None,
                     'pessoa': f"u{d['ana']}", 'continua': False}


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


# ── 2. Relatório do mês: vencidas × futuras, a projeção e o "sem movimento" ─

MARCO = date(2027, 3, 1)


def _as(dia, hhmm):
    h, m = map(int, hhmm.split(':'))
    return tempo.para_utc(dia, time(h, m))


@pytest.fixture()
def rotina_do_mes(app_module, dois_clientes):
    """Um local com uma rota de três horários por dia (08:00, 12:00 e 16:00,
    30 min de tolerância), todos os dias. Nenhuma tarefa gerada ainda."""
    from app import Client, db
    from facilities.cadastros import servico as cad
    from facilities.rotas import servico as rotas
    d = dois_clientes
    with app_module.app.app_context():
        asg = fabrica.pessoa(app_module, 'asg.mes@trino.com', 'encarregado', locais=[d['a1']],
                             nome='Ana do Mês')
        loc = db.session.get(Client, d['a1'])
        setor = cad.salvar_setor(loc, None, {'nome': 'Geral'}, None)
        amb = cad.salvar_ambiente(loc, None, {'nome': 'Banheiro', 'setor_id': setor.id}, None)
        ponto = cad.salvar_ponto(loc, None, {'nome': 'Porta', 'ambiente_id': amb.id}, None)
        m = rotas.criar_modelo(loc.id, {'nome': 'Banheiro'}, None)
        rotas.publicar(m, rotas.normalizar_itens([{'texto': 'Limpo?', 'tipo': 'sim_nao'}]), {}, None)
        rota = rotas.salvar_rota(loc, None, {
            'nome': 'Limpeza', 'turno': '1º Turno', 'hora_inicio': '07:00', 'hora_fim': '18:00',
            'tolerancia_min': '30', 'dias_semana': '1234567',
            'feriado_no_form': '1'})        # a rota NÃO funciona em feriado
        rotas.salvar_item(rota, None, {'ponto_id': ponto.id, 'modelo_id': m.id,
                                       'horarios': '08:00, 12:00, 16:00'})
        rotas.salvar_escala(rota, {'user_id': asg, 'dias_semana': '1234567',
                                   'data_inicio': '2026-01-01'})
        db.session.commit()
        return {**d, 'asg': asg, 'rota': rota.id}


def _gerar(local_id, dia):
    from app import db
    from facilities.rotas import servico as rotas
    from facilities.rotas.models import TarefaDia
    rotas.gerar(dia, client_ids=[local_id], agora_utc=_as(dia, '00:00'))
    db.session.commit()
    return (TarefaDia.query.filter_by(client_id=local_id, data=dia)
            .order_by(TarefaDia.previsto_para).all())


def _feita_no_prazo(t):
    from facilities.rotas.models import CONCLUIDA_NO_PRAZO
    t.status, t.encerrada_em = CONCLUIDA_NO_PRAZO, t.previsto_para + timedelta(minutes=5)


def _mes_pela_metade(local_id):
    """8, 9 e 10 de março; são 13:00 do dia 10. Dia 8: as três no prazo. Dia
    9: duas no prazo e uma perdida. Dia 10: a das 08:00 feita, a das 12:00
    VENCIDA (passou das 12:30 e ninguém fez) e a das 16:00 FUTURA."""
    from app import db
    from facilities.rotas import servico as rotas
    for t in _gerar(local_id, date(2027, 3, 8)):
        _feita_no_prazo(t)
    for t in _gerar(local_id, date(2027, 3, 9))[:2]:
        _feita_no_prazo(t)
    db.session.commit()
    rotas.fechar_perdidas(_as(date(2027, 3, 10), '00:00'))
    _feita_no_prazo(_gerar(local_id, date(2027, 3, 10))[0])
    db.session.commit()
    return _as(date(2027, 3, 10), '13:00')


def test_relatorio_separa_a_tarefa_vencida_da_futura(app_module, rotina_do_mes):
    """O defeito: "Previstas 9" ao lado de "No prazo 6" e "Não feitas 1" — as
    duas que faltavam (uma vencida, uma que ainda ia vencer) sumiam na conta,
    e a aderência parecia cair por causa de tarefa futura. Agora cada uma tem
    a sua coluna, e a futura não entra na nota."""
    from app import Client, db
    from facilities.relatorios import cliente as rel
    from facilities.telas.relatorios import corpo_do_relatorio
    with app_module.app.app_context():
        agora = _mes_pela_metade(rotina_do_mes['a1'])
        d = rel.dados(db.session.get(Client, rotina_do_mes['a1']), MARCO, agora=agora)
        [r] = d['rotinas']
        assert (r['previstas'], r['no_prazo'], r['com_atraso'], r['nao_feitas']) == (9, 6, 0, 1)
        assert (r['vencidas'], r['a_vencer']) == (1, 1)
        # A conta fecha: tudo o que estava previsto está em alguma coluna.
        assert r['previstas'] == (r['no_prazo'] + r['com_atraso'] + r['nao_feitas']
                                  + r['vencidas'] + r['a_vencer'])
        # A aderência só conta o que já venceu ou foi encerrado: 6 de 8. A
        # tarefa das 16:00 (futura) não entra — nem na coluna, nem na nota.
        assert (r['apuradas'], r['pct']) == (8, 75.0)
        ader = d['nota']['indicadores']['aderencia']
        assert (ader['bom'], ader['base'], ader['pct']) == (6, 8, 75.0)
        assert d['nota']['nota'] == 75.0 and d['nota']['situacao'] == 'com_nota'
        assert d['nota']['movimento']['tarefas_a_vencer'] == 1
        assert d['nota']['movimento']['tarefas_vencidas'] == 1
        # Na tela: as duas colunas aparecem, com a frase que diz o que são.
        corpo = corpo_do_relatorio(d, [], None, False)
        assert corpo['rotinas_em_aberto'] is True
        assert (corpo['rotinas'][0]['vencidas'], corpo['rotinas'][0]['a_vencer']) == (1, 1)
        assert 'já contam contra a aderência' in corpo['rotinas_nota']
        assert 'não entram na conta' in corpo['rotinas_nota']


def test_relatorio_do_mes_em_andamento_projeta_o_fechamento(app_module, rotina_do_mes):
    """O mês pela metade não é o mês: a tela diz até onde os números vão, o
    que falta vencer e a projeção do fechamento (no ritmo de hoje e no melhor
    caso). Março de 2027 tem a Sexta-feira Santa no dia 26: a rota não
    funciona em feriado, e o dia fica fora da projeção."""
    from app import Client, db
    from facilities.relatorios import cliente as rel
    from facilities.rotas import servico as rotas
    from facilities.telas.relatorios import corpo_do_relatorio
    with app_module.app.app_context():
        agora = _mes_pela_metade(rotina_do_mes['a1'])
        loc = db.session.get(Client, rotina_do_mes['a1'])
        # De 11 a 31/03 são 21 dias; menos o feriado, 20 dias × 3 horários.
        assert rotas.programadas_no_periodo(loc.id, date(2027, 3, 11), date(2027, 3, 31)) == 60
        assert rotas.programadas_no_periodo(loc.id, date(2027, 3, 26), date(2027, 3, 26)) == 0
        a = rel.dados(loc, MARCO, agora=agora)['andamento']
        assert a['apurado_ate'] == date(2027, 3, 10) and a['dias_restantes'] == 21
        # (Teste de estresse 2: a conta diz também o que é de hoje, o que já
        # foi gerado para depois e o total — 8 apuradas + 61 que faltam = 69.)
        assert a['tarefas'] == {'apuradas': 8, 'no_prazo': 6, 'vencidas': 1, 'a_vencer': 1,
                                'a_vencer_hoje': 1, 'a_vencer_depois': 0, 'previstas': 9,
                                'programadas': 60, 'faltam': 61, 'total_do_mes': 69}
        # No ritmo de hoje: 75%. No melhor caso (as 61 que faltam, no prazo):
        # 67 de 69 = 97,1%. A nota acompanha (só a aderência tem dado).
        assert a['aderencia'] == {'no_ritmo': 75.0, 'melhor': 97.1}
        assert a['nota'] == {'no_ritmo': 75.0, 'melhor': 97.1}
        corpo = corpo_do_relatorio(rel.dados(loc, MARCO, agora=agora), [], None, False)
        frases = corpo['andamento']['frases']
        assert frases[0] == ('Mês em andamento: os números vão até 10/03 e faltam 21 dias para '
                             'o mês fechar. Eles ainda mudam.')
        assert '8 já venceram ou foram encerradas (6 no prazo; 1 vencida e ainda em aberto)' \
            in frases[1]
        assert '1 de hoje e 60 programadas até o fim do mês' in frases[1]
        assert 'aderência à rota de 75,0% se o ritmo de hoje se mantiver' in frases[2]
        assert 'até 97,1% se todas as tarefas que faltam forem feitas no prazo' in frases[2]
        # O mês fechado não tem projeção: é o número final.
        fechado = rel.dados(loc, MARCO, agora=_as(date(2027, 4, 5), '09:00'))
        assert fechado['andamento'] is None
        assert corpo_do_relatorio(fechado, [], None, False)['andamento'] is None


def test_local_com_movimento_nao_aparece_como_sem_movimento(app_module, rotina_do_mes):
    """O defeito: o local que começou hoje (três tarefas a vencer e um chamado
    em aberto) aparecia como "sem movimento no mês", igual ao que não tem
    nada. Agora: "sem nota ainda", com o que há no mês — e "sem movimento" só
    para quem não tem nada mesmo."""
    from app import Client, User, db
    from facilities.chamados import servico as chs
    from facilities.paineis import servico as notas
    from facilities.relatorios import cliente as rel
    from facilities.telas.relatorios import corpo_do_relatorio
    r = rotina_do_mes
    with app_module.app.app_context():
        dia = date(2027, 3, 10)
        _gerar(r['a1'], dia)
        ch = chs.abrir(db.session.get(User, r['gerente']), r['a1'], 'Torneira pingando')
        db.session.flush()
        ch.aberto_em = _as(dia, '07:10')
        db.session.commit()
        agora = _as(dia, '07:30')
        com, sem = db.session.get(Client, r['a1']), db.session.get(Client, r['a2'])
        linhas = {x['local'].id: x for x in notas.notas([com, sem], MARCO, date(2027, 3, 31),
                                                        agora)}
        assert linhas[com.id]['nota'] is None and linhas[sem.id]['nota'] is None
        assert linhas[com.id]['situacao'] == 'em_andamento'
        assert linhas[sem.id]['situacao'] == 'sem_movimento'
        mov = linhas[com.id]['movimento']
        assert (mov['tarefas'], mov['tarefas_a_vencer'], mov['chamados_em_aberto']) == (3, 3, 1)
        resumo = notas.resumo(list(linhas.values()))
        assert (resumo['sem_dado'], resumo['em_andamento']) == (2, 1)
        # No relatório do local com movimento.
        corpo = corpo_do_relatorio(rel.dados(com, MARCO, agora=agora), [], None, False)
        assert corpo['nota'] is None
        assert corpo['sem_nota'] == {
            'situacao': 'em_andamento', 'texto': 'sem nota ainda',
            'detalhe': 'Há movimento no mês: 3 tarefas da rota a vencer e 1 chamado em aberto. '
                       'A nota só conta o que já venceu ou foi encerrado.'}
        bases = {i['chave']: i['base'] for i in corpo['indicadores']}
        assert bases['aderencia'] == '3 tarefas a vencer'
        assert bases['chamados'] == '1 em aberto, nenhum resolvido'
        assert bases['visitas'] == 'nada a medir'
        # No do local sem nada: aí sim, sem movimento.
        vazio = corpo_do_relatorio(rel.dados(sem, MARCO, agora=agora), [], None, False)
        assert vazio['sem_nota'] == {
            'situacao': 'sem_movimento', 'texto': 'Sem dados: sem movimento no mês',
            'detalhe': 'Nada para medir no mês: nenhuma tarefa da rota, aviso pelo QR, visita '
                       'ou chamado. A nota aparece quando houver o que medir.'}
        assert {i['base'] for i in vazio['indicadores']} == {'nada a medir'}


def test_pdf_e_excel_do_relatorio_trazem_as_colunas_e_a_projecao(app_module, rotina_do_mes):
    """O PDF e o Excel dizem o mesmo que a tela (as mesmas frases) — e o
    relatório liberado ANTES disto (sem as chaves novas) continua abrindo."""
    import io
    import json
    from openpyxl import load_workbook
    from app import Client, db
    from facilities.relatorios import arquivos, cliente as rel
    from facilities.telas.relatorios import corpo_do_relatorio
    with app_module.app.app_context():
        agora = _mes_pela_metade(rotina_do_mes['a1'])
        d = rel.dados(db.session.get(Client, rotina_do_mes['a1']), MARCO, agora=agora)
        assert arquivos.pdf(d, [], None).startswith(b'%PDF')
        wb = load_workbook(io.BytesIO(arquivos.excel(d)))
        cabecalho = [c.value for c in wb['Rotinas por ambiente'][1]]
        # Mês em andamento (teste de estresse 3): o previsto para o mês inteiro
        # (9 na agenda + 60 programadas) separado do que já está na agenda (9).
        assert cabecalho == ['Ambiente', 'Previstas no mês (estimativa)', 'Já na agenda',
                             'No prazo', 'Com atraso', 'Não feitas', 'Vencidas em aberto',
                             'A vencer', 'Aderência (%)']
        assert [c.value for c in wb['Rotinas por ambiente'][2]][1:] == [69, 9, 6, 0, 1, 1, 1, 75]
        resumo = [[c.value for c in linha] for linha in wb['Resumo'].iter_rows()]
        [andamento] = [x for x in resumo if x[0] == 'Mês em andamento']
        assert andamento[1] == rel.frases_do_andamento(d['andamento'])[0]
        # Como era gravado antes: sem ``andamento``, sem as colunas e sem o
        # movimento da nota. Volta do JSON e abre igual.
        antigo = rel._de_json(json.loads(json.dumps(rel._para_json(d))))
        del antigo['andamento']
        for linha in antigo['rotinas']:
            for chave in ('vencidas', 'a_vencer', 'apuradas'):
                del linha[chave]
        for chave in ('movimento', 'situacao'):
            del antigo['nota'][chave]
        antigo['nota']['nota'] = antigo['nota']['faixa'] = None
        corpo = corpo_do_relatorio(antigo, [], None, True)
        assert corpo['andamento'] is None and corpo['rotinas_em_aberto'] is False
        assert corpo['sem_nota']['texto'] == 'Sem dados: sem movimento no mês'
        assert arquivos.pdf(antigo, [], None).startswith(b'%PDF')
        assert arquivos.excel(antigo)[:2] == b'PK'


def test_telas_do_mes_em_andamento_no_relatorio_e_no_painel(app_module, rotina_do_mes):
    """Pelas telas, no mês de verdade: o local com duas tarefas a vencer (e
    nada vencido) abre o relatório como "sem nota ainda", com o mês em
    andamento; e o painel separa "em andamento" de "sem movimento"."""
    from datetime import datetime
    from app import db
    from facilities.rotas import servico as rotas
    from facilities.rotas.models import TarefaDia
    r = rotina_do_mes
    with app_module.app.app_context():
        hoje = tempo.hoje()
        rotas.gerar(hoje, client_ids=[r['a1']])
        db.session.commit()
        tarefas = TarefaDia.query.filter_by(client_id=r['a1'], data=hoje).all()
        assert tarefas
        for t in tarefas:      # todas ainda por vencer, seja a hora que for
            t.previsto_para = datetime.utcnow() + timedelta(hours=2)
            t.fim_do_turno = datetime.utcnow() + timedelta(hours=4)
        db.session.commit()
        n = len(tarefas)
    mes = tempo.hoje().strftime('%Y-%m')
    tela = ler(r['c'], f"/api/v1/relatorios/cliente/{r['a1']}/{mes}")
    corpo = tela['corpo']
    assert corpo['nota'] is None and corpo['sem_nota']['situacao'] == 'em_andamento'
    assert f'{n} tarefa' in corpo['sem_nota']['detalhe']
    assert corpo['andamento']['tarefas']['a_vencer'] == n
    assert corpo['andamento']['frases'][0].startswith('Mês em andamento: os números vão até ')
    assert corpo['rotinas_em_aberto'] is True
    assert (corpo['rotinas'][0]['vencidas'], corpo['rotinas'][0]['a_vencer']) == (0, n)
    # O PDF e o Excel do mês em andamento saem (a prévia da gestão).
    for formato, comeco in (('pdf', b'%PDF'), ('xlsx', b'PK')):
        arq = r['c'].get(f"/relatorios/cliente/{r['a1']}/{mes}/arquivo.{formato}")
        assert arq.status_code == 200 and arq.data.startswith(comeco), formato
    # O painel: os dois locais do Alfa, um em andamento e um sem movimento.
    painel = ler(r['c'], '/api/v1/painel')
    linhas = {x['local_id']: x for x in painel['linhas']}
    assert linhas[r['a1']]['nota'] is None
    assert linhas[r['a1']]['sem_nota']['situacao'] == 'em_andamento'
    assert linhas[r['a2']]['sem_nota']['situacao'] == 'sem_movimento'
    assert painel['resumo']['em_andamento'] >= 1
    assert painel['resumo']['sem_dado'] >= painel['resumo']['em_andamento'] + 1


# ── 3. O SLA do aviso pelo QR, por cliente e categoria ────────────────────

def _ponto_de_qr(local_id, nome='Porta'):
    """Um ponto com QR num local (setor → ambiente → ponto); devolve o id."""
    from app import Client, db
    from facilities.cadastros import servico as cad
    loc = db.session.get(Client, local_id)
    setor = cad.salvar_setor(loc, None, {'nome': f'Setor {uuid.uuid4().hex[:4]}'}, None)
    amb = cad.salvar_ambiente(loc, None, {'nome': 'Banheiro', 'setor_id': setor.id}, None)
    return cad.salvar_ponto(loc, None, {'nome': nome, 'ambiente_id': amb.id}, None).id


@pytest.fixture()
def qr_do_sla(app_module, dois_clientes):
    """Um ponto com QR em cada local dos dois clientes, SEM rota (ninguém
    escalado): o 1º do Alfa tem supervisor, o 2º só a coordenadora, o do Beta
    tem supervisor. Nenhum cliente definiu prazo."""
    from app import db
    d = dois_clientes
    with app_module.app.app_context():
        pontos = {chave: _ponto_de_qr(d[chave]) for chave in ('a1', 'a2', 'b1')}
        db.session.commit()
    return {**d, 'pontos': pontos}


def _avisar_pelo_qr(ponto_id, tipo, quando, texto='piso molhado'):
    """O aviso do público (o serviço que a página do QR chama); devolve o id."""
    from app import db
    from facilities.cadastros.models import PontoInspecao
    from facilities.rotas import ocorrencias
    oc = ocorrencias.abrir(db.session.get(PontoInspecao, ponto_id), tipo, texto,
                           agora_utc=quando)
    db.session.commit()
    return oc.id


def _avisos_de_sla(uid):
    from facilities.core.models import Notification
    from facilities.rotas.sla import TIPO_DO_ALERTA
    return [(n.title, n.link) for n in Notification.query.filter_by(
        user_id=uid, notification_type=TIPO_DO_ALERTA).order_by(Notification.id)]


def _avisados_do_aviso(oc):
    """Quem recebeu no sino o "Checar aviso" deste aviso do QR."""
    from facilities.core.models import Notification
    return [n.user_id for n in Notification.query.filter_by(
        notification_type='ocorrencia', title=f'Checar aviso: {oc.titulo}')
        .order_by(Notification.id)]


def test_aviso_do_qr_nasce_com_prazo_e_com_responsavel(app_module, qr_do_sla):
    """O erro: no cliente que não configurou prazo, o aviso do QR nascia sem
    prazo e, sem ninguém escalado, sem responsável e sem ninguém saber. Agora
    vale o SLA padrão da categoria, e o aviso nunca fica sem alguém ciente.

    O dono é quem RESOLVE (regra única do responsável, 27/12/2026,
    ``facilities.responsavel``): quem está na rota ou o encarregado da
    operação. Sem os dois — o caso daqui —, o aviso nasce "Não atribuído" e
    quem cuida da operação (o supervisor; sem ele, a coordenadora; sem os
    dois, o gerente do cliente) é avisado para atribuir: acompanha, não vira
    o dono."""
    from app import db
    from facilities.rotas.models import OcorrenciaPublica
    from facilities.rotas.sla import PRAZO_PADRAO_MIN
    d, agora = qr_do_sla, _as(tempo.hoje(), '10:00')
    with app_module.app.app_context():
        casos = (('a1', 'sujo', d['sup_a']),            # supervisor da operação
                 ('a2', 'quebrado', d['coord_a']),      # sem supervisor: a coordenadora
                 ('b1', 'vazamento', d['sup_b']))
        for chave, tipo, acompanha in casos:
            oc = db.session.get(OcorrenciaPublica,
                                _avisar_pelo_qr(d['pontos'][chave], tipo, agora))
            assert oc.prazo == agora + timedelta(minutes=PRAZO_PADRAO_MIN[tipo]), (chave, tipo)
            assert oc.responsavel_id is None, (chave, tipo)
            assert _avisados_do_aviso(oc) == [acompanha], (chave, tipo)
        assert (PRAZO_PADRAO_MIN['sujo'], PRAZO_PADRAO_MIN['quebrado'],
                PRAZO_PADRAO_MIN['vazamento']) == (30, 240, 60)
        # Sem supervisor nem coordenador na operação, quem fica sabendo é o
        # gerente do cliente.
        from app import User
        db.session.get(User, d['coord_a']).is_active = False
        db.session.commit()
        oc = db.session.get(OcorrenciaPublica,
                            _avisar_pelo_qr(d['pontos']['a2'], 'lixo', agora))
        assert oc.responsavel_id is None and _avisados_do_aviso(oc) == [d['gerente']]


def test_escalado_na_rota_continua_sendo_o_responsavel(app_module, supervisao):
    """Com alguém escalado no ponto, nada muda: o aviso é dele — só ganha o
    prazo padrão."""
    from app import db
    from facilities.cadastros.models import PontoInspecao
    from facilities.rotas import servico as rotas
    from facilities.rotas.models import OcorrenciaPublica
    d = supervisao
    with app_module.app.app_context():
        rotas.garantir_hoje([d['a1']])
        db.session.commit()
        ponto = PontoInspecao.query.filter_by(client_id=d['a1']).one()
        oc = db.session.get(OcorrenciaPublica,
                            _avisar_pelo_qr(ponto.id, 'falta_papel', None))
        assert oc.responsavel_id == d['ana']
        assert round((oc.prazo - oc.criada_em).total_seconds() / 60) == 30


def test_sla_do_cliente_vale_no_lugar_do_padrao(app_module, qr_do_sla, auth_client):
    """Cadastros › Clientes: o prazo do cliente vale no lugar do padrão; 0 =
    o cliente não tem prazo naquela categoria; vazio volta ao padrão."""
    from app import db
    from facilities.cadastros.models import Contratante
    from facilities.rotas.models import OcorrenciaPublica
    d, agora = qr_do_sla, _as(tempo.hoje(), '10:00')
    with app_module.app.app_context():
        cli = db.session.get(Contratante, d['alfa'])
        nome, eid = cli.nome, cli.empresa_id
    url = f'{CADASTROS}/clientes/{d["alfa"]}'
    j = enviar(auth_client, url, {'nome': nome, 'empresa_id': eid, 'prazo_sujo': '45',
                                  'prazo_outro': '0'})
    assert frases(j) == ['Cliente atualizado.']
    tela = ler(auth_client, f'{CADASTROS}/clientes')
    assert tela['prazos_padrao']['sujo'] == 30 and tela['prazos_padrao']['quebrado'] == 240
    do_alfa = next(x for x in tela['clientes'] if x['id'] == d['alfa'])
    assert do_alfa['prazos'] == {'sujo': 45, 'outro': 0}
    with app_module.app.app_context():
        def minutos(chave, tipo):
            oc = db.session.get(OcorrenciaPublica,
                                _avisar_pelo_qr(d['pontos'][chave], tipo, agora))
            return None if oc.prazo is None else round((oc.prazo - agora).total_seconds() / 60)
        assert minutos('a1', 'sujo') == 45          # o do cliente
        assert minutos('a2', 'sujo') == 45          # vale para todos os locais dele
        assert minutos('a1', 'outro') is None       # 0 = sem prazo
        assert minutos('a1', 'limpeza') == 30       # não definido: o padrão
        assert minutos('b1', 'sujo') == 30          # o outro cliente segue no padrão
    # Fora da faixa continua recusado — e a recusa diz como ficar sem prazo.
    j = enviar(auth_client, url, {'nome': nome, 'empresa_id': eid, 'prazo_sujo': '3'},
               status=400)
    assert j['error'] == ('Prazo de "Local sujo": em minutos, de 5 a 10080 (7 dias) — '
                          'ou 0 para ficar sem prazo.')


def test_estouro_do_sla_avisa_uma_vez_quem_responde_e_quem_acompanha(app_module, qr_do_sla):
    """O erro: o aviso vencia e ninguém era avisado. Agora a rotina avisa —
    uma vez — o responsável e quem acompanha o local; resolvido não avisa."""
    from app import User, db
    from facilities.rotas import ocorrencias, sla
    from facilities.rotas import servico as rotas
    from facilities.rotas.models import OcorrenciaPublica
    d, agora = qr_do_sla, _as(tempo.hoje(), '10:00')
    with app_module.app.app_context():
        no_a1 = _avisar_pelo_qr(d['pontos']['a1'], 'sujo', agora)           # vence 10:30
        no_a2 = _avisar_pelo_qr(d['pontos']['a2'], 'sujo', agora)           # vence 10:30
        resolvido = _avisar_pelo_qr(d['pontos']['b1'], 'sujo', agora)
        ocorrencias.resolver(db.session.get(OcorrenciaPublica, resolvido),
                             db.session.get(User, d['sup_b']), 'Limpo.',
                             agora + timedelta(minutes=10))
        db.session.commit()
        # Antes do prazo: nada.
        assert sla.avisar_estouros(agora + timedelta(minutes=29)) == 0
        assert _avisos_de_sla(d['sup_a']) == []
        # Passou do prazo: a rotina de 15 em 15 minutos avisa (pelo agendador).
        reg = rotas.rodar(origem='teste', agora_utc=agora + timedelta(minutes=31))
        assert reg.erro in (None, ''), reg.erro
        link_a1 = f'/rotas/locais/{d["a1"]}/dia?aviso={no_a1}'
        link_a2 = f'/rotas/locais/{d["a2"]}/dia?aviso={no_a2}'
        assert _avisos_de_sla(d['sup_a']) == [('Prazo estourado: Local sujo', link_a1)]
        assert _avisos_de_sla(d['coord_a']) == [('Prazo estourado: Local sujo', link_a2)]
        assert _avisos_de_sla(d['sup_b']) == []        # resolvido no prazo: sem alerta
        from facilities.core.models import Notification
        n = Notification.query.filter_by(user_id=d['sup_a'], link=link_a1).one()
        assert 'venceu às' in n.message and 'continua em aberto' in n.message
        # Roda de novo: ninguém recebe o mesmo alerta duas vezes.
        assert sla.avisar_estouros(agora + timedelta(minutes=46)) == 0
        db.session.commit()
        assert len(_avisos_de_sla(d['sup_a'])) == 1 and len(_avisos_de_sla(d['coord_a'])) == 1


def test_estouro_do_sla_chama_o_escalado_pelo_turno(app_module, supervisao):
    """Com alguém escalado, o alerta vai para o celular dele (abre no turno,
    no ponto) e para a supervisão (abre na tela do dia)."""
    from app import db
    from facilities.cadastros.models import PontoInspecao
    from facilities.rotas import servico as rotas, sla
    from facilities.rotas.models import OcorrenciaPublica
    d = supervisao
    with app_module.app.app_context():
        rotas.garantir_hoje([d['a1']])
        db.session.commit()
        ponto = PontoInspecao.query.filter_by(client_id=d['a1']).one()
        oc = db.session.get(OcorrenciaPublica, _avisar_pelo_qr(ponto.id, 'sujo', None))
        assert oc.responsavel_id == d['ana']
        assert sla.avisar_estouros(oc.prazo + timedelta(minutes=1)) == 1
        db.session.commit()
        assert _avisos_de_sla(d['ana']) == [
            ('Prazo estourado: Local sujo', f'/app/turno?ponto={ponto.codigo_qr}&aviso={oc.id}')]
        assert _avisos_de_sla(d['sup']) == [
            ('Prazo estourado: Local sujo', f'/rotas/locais/{d["a1"]}/dia?aviso={oc.id}')]


def test_relatorio_de_cumprimento_do_sla_por_cliente_e_categoria(app_module, qr_do_sla):
    """O relatório: por cliente e categoria, quantos chegaram, quantos foram
    resolvidos dentro e fora do prazo, quantos estouraram em aberto, o
    cumprimento e o tempo médio — na tela e na planilha."""
    import io
    from app import User, db
    from facilities.rotas import ocorrencias
    from facilities.rotas.models import OcorrenciaPublica
    d = qr_do_sla
    # Os avisos são de ONTEM às 08:00: o que ficou em aberto já estourou.
    hoje = tempo.hoje() - timedelta(days=1)
    cedo = _as(hoje, '08:00')
    with app_module.app.app_context():
        sup_a, sup_b = db.session.get(User, d['sup_a']), db.session.get(User, d['sup_b'])

        def resolvido_em(chave, tipo, minutos, quem):
            oc = db.session.get(OcorrenciaPublica,
                                _avisar_pelo_qr(d['pontos'][chave], tipo, cedo))
            ocorrencias.resolver(oc, quem, 'Feito.', cedo + timedelta(minutes=minutos))
        resolvido_em('a1', 'sujo', 10, sup_a)        # no prazo (30)
        resolvido_em('a1', 'sujo', 20, sup_a)        # no prazo
        resolvido_em('a2', 'sujo', 90, sup_a)        # fora do prazo
        _avisar_pelo_qr(d['pontos']['a1'], 'sujo', cedo)          # estourado em aberto
        resolvido_em('a1', 'quebrado', 60, sup_a)    # no prazo (240)
        resolvido_em('b1', 'vazamento', 30, sup_b)   # no prazo (60)
        db.session.commit()
    c = d['c']                                       # o gerente dos dois clientes
    busca = f'?de={hoje.isoformat()}&ate={hoje.isoformat()}'
    j = ler(c, f'/api/v1/relatorios/sla{busca}')
    assert j['de'] == hoje.isoformat() and j['links']['xlsx'].endswith(busca)
    clientes = {x['cliente_id']: x for x in j['clientes']}
    alfa, beta = clientes[d['alfa']], clientes[d['beta']]
    assert [x['rotulo'] for x in alfa['categorias']] == ['Local sujo', 'Algo quebrado']
    sujo = alfa['categorias'][0]
    assert (sujo['sla'], sujo['origem']) == ('30 min', 'padrão do sistema')
    assert (sujo['recebidos'], sujo['no_prazo'], sujo['fora_do_prazo']) == (4, 2, 1)
    assert (sujo['estourados'], sujo['em_aberto_no_prazo']) == (1, 0)
    # Cumprimento: 2 no prazo sobre 4 com resultado (2 + 1 fora + 1 estourado).
    assert (sujo['medidos'], sujo['pct'], sujo['faixa']) == (4, '50,0%', 'critica')
    assert sujo['tempo_medio'] == '40 min'           # (10 + 20 + 90) / 3
    quebrado = alfa['categorias'][1]
    assert (quebrado['sla'], quebrado['recebidos'], quebrado['pct']) == ('4 h', 1, '100,0%')
    assert alfa['total']['recebidos'] == 5 and alfa['total']['no_prazo'] == 3
    assert alfa['total']['pct'] == '60,0%'           # 3 de 5
    assert [x['rotulo'] for x in beta['categorias']] == ['Vazamento ou entupimento']
    assert beta['total']['pct'] == '100,0%' and beta['total']['tempo_medio'] == '30 min'
    assert j['total']['recebidos'] == 6 and j['total']['no_prazo'] == 4
    assert j['total']['estourados'] == 1
    # O SLA de cada categoria do cliente vai junto (todas, com ou sem aviso).
    assert {'tipo': 'vazamento', 'rotulo': 'Vazamento ou entupimento', 'prazo': '1 h',
            'origem': 'padrão do sistema', 'sem_prazo': False, 'motivo': None,
            'acao': None} in alfa['sla']
    assert len(alfa['sla']) == 9
    # A página existe e a planilha traz as mesmas linhas.
    assert c.get('/novo/relatorios/sla').status_code == 200
    r = c.get(f'/relatorios/sla/arquivo.xlsx{busca}')
    assert r.status_code == 200 and 'spreadsheetml' in r.headers['Content-Type']
    from openpyxl import load_workbook
    wb = load_workbook(io.BytesIO(r.data))
    assert wb.sheetnames == ['Cumprimento do SLA', 'SLA por categoria']
    linhas = [list(x) for x in wb['Cumprimento do SLA'].iter_rows(values_only=True)]
    assert linhas[0][:5] == ['Cliente', 'Categoria', 'SLA (min)', 'De onde vem o SLA',
                             'Recebidos']
    do_sujo = next(x for x in linhas if x[0] == alfa['cliente'] and x[1] == 'Local sujo')
    assert do_sujo[2:7] == [30, 'padrão do sistema', 4, 2, 1]
    assert any(x[1] == 'Total geral' and x[4] == 6 for x in linhas)
    # Quem não lê relatórios (o encarregado) não entra — a porta de sempre.
    with app_module.app.app_context():
        fabrica.pessoa(app_module, 'asg.sla@trino.com', 'encarregado', locais=[d['a1']])
        db.session.commit()
    asg = fabrica.entrar(app_module, 'asg.sla@trino.com')
    assert asg.get(f'/api/v1/relatorios/sla{busca}').status_code == 403


def test_botao_do_modelo_padrao_recusa_envio_torto_sem_quebrar(app_module, dois_clientes):
    """A varredura de entradas hostis achou: uma lista no lugar do objeto e um
    id que não cabe na coluna derrubavam a rota nova (erro 500)."""
    c = dois_clientes['c']
    url = '/passagem-de-turno/api/modelo-padrao'
    assert c.post(url, json=[1, 2]).status_code == 400
    assert c.post(url, json={'client_id': 'abc'}).status_code == 400
    assert c.post(url, json={'client_id': 10 ** 30}).status_code == 404
    assert c.post(url, json={'client_id': -1}).status_code == 404


# ── 7. A segunda leva ─────────────────────────────────────────────────────

def test_gestor_do_portal_aparece_na_equipe_do_local(app_module, dois_clientes):
    """O erro: a conta do portal do cliente é do CLIENTE (não tem local
    marcado) e por isso não aparecia em "Quem já trabalha aqui"."""
    d = dois_clientes
    with app_module.app.app_context():
        from app import db
        from facilities.cadastros.models import Contratante
        portal = fabrica.cliente(app_module, f'portal.{d["sufixo"]}@cliente.com', d['alfa'])
        nome_alfa = db.session.get(Contratante, d['alfa']).nome
    for chave in ('a1', 'a2'):                       # os dois locais do cliente
        equipe = ler(d['c'], f'{CADASTROS}/novo-contrato/{d[chave]}/equipe')['equipe']
        [conta] = [u for u in equipe if u['id'] == portal]
        # (Teste de estresse 2: na equipe ele aparece como o contato do cliente.)
        assert conta['perfil'] == 'Contato do cliente'
        assert conta['portal'] == nome_alfa and conta['pode_alterar'] is False
        assert conta['locais'] == [] and conta['todos_os_locais'] is False
    # No local de OUTRO cliente ela não aparece.
    equipe = ler(d['c'], f'{CADASTROS}/novo-contrato/{d["b1"]}/equipe')['equipe']
    assert portal not in [u['id'] for u in equipe]
    # Quem trabalha no local continua na lista, sem a marca do portal.
    equipe = ler(d['c'], f'{CADASTROS}/novo-contrato/{d["a1"]}/equipe')['equipe']
    [sup] = [u for u in equipe if u['id'] == d['sup_a']]
    assert 'portal' not in sup


@pytest.mark.parametrize('area, modelo', [
    ('Banheiro masculino 2º andar', 'Limpeza de banheiro'),
    ('Sanitários', 'Limpeza de banheiro'),
    ('Toalete PCD', 'Limpeza de banheiro'),
    ('WC', 'Limpeza de banheiro'),
    ('Vestiário feminino', 'Limpeza de vestiário'),
    ('Copa', 'Limpeza de copa e cozinha'),
    ('Refeitório', 'Limpeza de copa e cozinha'),
    ('Cantina', 'Limpeza de copa e cozinha'),
    ('Área externa', 'Área externa e calçada'),
    ('Garagem', 'Área externa e calçada'),
    ('Portaria', 'Área externa e calçada'),
    ('Doca 3', 'Piso operacional, docas e armazém'),
    ('Galpões', 'Piso operacional, docas e armazém'),
    ('Depósito', 'Piso operacional, docas e armazém'),
    ('Almoxarifado', 'Piso operacional, docas e armazém'),
    ('Expedição', 'Piso operacional, docas e armazém'),
    ('Recepção', 'Limpeza de recepção e escritório'),
    ('Sala de reunião', 'Limpeza de recepção e escritório'),
    # Os que saíam errado: vale a PRIMEIRA palavra do nome (o tipo da área).
    ('Escritório do armazém', 'Limpeza de recepção e escritório'),
    ('Recepção da doca', 'Limpeza de recepção e escritório'),
    ('Sala de expediente', 'Limpeza de recepção e escritório'),
    ('Vestíbulo', 'Limpeza de recepção e escritório'),
    ('Copacabana', 'Limpeza de recepção e escritório'),
    ('Banheiro do galpão', 'Limpeza de banheiro'),
    ('Copa do escritório', 'Limpeza de copa e cozinha'),
    ('Área sem nome conhecido', 'Limpeza de recepção e escritório'),
])
def test_checklist_sugerido_segue_o_tipo_da_area(area, modelo):
    from facilities.cadastros.centros import nome_sugerido
    assert nome_sugerido(area) == f'{modelo} — padrão Trino'


def test_area_nova_ganha_o_checklist_do_tipo_dela(app_module, dois_clientes):
    """Do nome à área criada: o depósito ganha o checklist de piso
    operacional; o escritório do armazém, o de escritório."""
    from app import Client, User, db
    from facilities.cadastros import centros
    from facilities.rotas.models import ChecklistModelo
    d = dois_clientes
    with app_module.app.app_context():
        loc, autor = db.session.get(Client, d['a1']), db.session.get(User, d['gerente'])
        for area, origem in (('Depósito', 'Piso operacional, docas e armazém — padrão Trino'),
                             ('Escritório do armazém',
                              'Limpeza de recepção e escritório — padrão Trino')):
            copia = centros.checklist_sugerido(loc, area, autor)
            assert db.session.get(ChecklistModelo, copia.origem_id).nome == origem, area
        db.session.rollback()


def test_os_27_estados_aparecem_no_cadastro_do_local(app_module, dois_clientes):
    """O erro: só os estados ativados pelo administrador apareciam, e o
    gestor ficava sem como cadastrar o local num estado novo. Agora os 27
    aparecem, e o escolhido passa a "em uso" sozinho."""
    from app import db
    from facilities.cadastros.models import Estado
    d = dois_clientes
    with app_module.app.app_context():
        rr = Estado.query.filter_by(sigla='RR').one()
        rr.is_active = False                 # um estado que ninguém ativou
        db.session.commit()
        rr_id = rr.id
    tela = ler(d['c'], f'{CADASTROS}/novo-contrato/cliente/{d["alfa"]}/local')
    assert len(tela['estados']) == 27
    assert {'id': rr_id, 'nome': 'Roraima'} in tela['estados']
    j = enviar(d['c'], f'{CADASTROS}/novo-contrato/cliente/{d["alfa"]}/local', {
        'name': f'Alfa Boa Vista {d["sufixo"]}', 'estado_id': str(rr_id), 'cost_center': ''})
    lid = _id_do_local(j)
    with app_module.app.app_context():
        from app import Client
        assert db.session.get(Client, lid).estado_id == rr_id
        assert db.session.get(Estado, rr_id).is_active is True        # entrou em uso
    # Sem estado (ou com um que não existe) continua recusado.
    j = enviar(d['c'], f'{CADASTROS}/novo-contrato/cliente/{d["alfa"]}/local', {
        'name': f'Alfa sem estado {d["sufixo"]}', 'estado_id': '99999', 'cost_center': ''},
        status=400)
    assert j['error'] == 'Escolha o estado da operação.'


def test_etiqueta_do_qr_diz_o_cliente_e_o_local(app_module, qr_do_sla):
    """O erro: na etiqueta o cliente só aparecia no cabeçalho (e sumia quando
    havia logo) e o local ia sem dizer o que era. Agora: "Cliente: …" e
    "Operação: …", no PDF e na prévia da tela."""
    import io
    from pypdf import PdfReader
    from facilities.cadastros import etiquetas
    assert etiquetas.linhas_de_cliente_e_local('Grupo Alfa', 'Armazém 1') == [
        ('Cliente:', 'Grupo Alfa'), ('Operação:', 'Armazém 1')]
    assert etiquetas.linhas_de_cliente_e_local(None, 'Armazém 1') == [('Operação:', 'Armazém 1')]
    d = qr_do_sla
    with app_module.app.app_context():
        from app import Client, db
        loc = db.session.get(Client, d['a1'])
        nome_local, nome_cliente = loc.name, loc.contratante.nome
    r = d['c'].get(f'/cadastros/locais/{d["a1"]}/etiquetas.pdf')
    assert r.status_code == 200 and r.headers['Content-Type'] == 'application/pdf'
    texto = ' '.join(p.extract_text() or '' for p in PdfReader(io.BytesIO(r.data)).pages)
    texto = ' '.join(texto.split())
    assert f'Cliente: {nome_cliente}' in texto and f'Operação: {nome_local}' in texto
    # A prévia da tela recebe os dois nomes.
    previa = ler(d['c'], f'{CADASTROS}/locais/{d["a1"]}/etiquetas')
    assert previa['cliente'] == nome_cliente and previa['local']['nome'] == nome_local


def test_aviso_do_qr_aparece_tambem_em_chamados(app_module, qr_do_sla):
    """O erro: o aviso do público pelo QR só aparecia no dia da rota e no
    aplicativo do campo — quem procurava em Chamados não achava."""
    from datetime import datetime
    d = qr_do_sla
    agora = datetime.utcnow()
    with app_module.app.app_context():
        vencido = _avisar_pelo_qr(d['pontos']['a1'], 'sujo', agora - timedelta(hours=2))
        no_prazo = _avisar_pelo_qr(d['pontos']['b1'], 'quebrado', agora - timedelta(minutes=5))
    c = d['c']                                    # o gerente dos dois clientes

    def avisos(busca=''):
        return {a['id']: a for a in ler(c, f'/api/v1/chamados/{busca}')['avisos_do_qr']
                if a['id'] in (vencido, no_prazo)}
    lista = avisos()
    assert set(lista) == {vencido, no_prazo}
    a = lista[vencido]
    assert a['titulo'] == 'Local sujo' and a['atrasada'] is True and a['situacao'] == 'Recebida'
    assert a['onde'].endswith('· Banheiro · Porta') and a['prazo']
    assert a['url'] == f'/novo/rotas/locais/{d["a1"]}/dia'
    # Sem ninguém na rota nem encarregado na operação, o aviso está "Não
    # atribuído" (regra única do responsável, 27/12/2026): o supervisor
    # acompanha, avisado, mas não aparece como o responsável.
    assert a['responsavel'] is None
    assert lista[no_prazo]['atrasada'] is False
    # O vencido vem antes; o filtro de local e a visão da lista valem para ele.
    ids = [x['id'] for x in ler(c, '/api/v1/chamados/')['avisos_do_qr']
           if x['id'] in (vencido, no_prazo)]
    assert ids == [vencido, no_prazo]
    assert set(avisos(f'?client_id={d["b1"]}')) == {no_prazo}
    assert set(avisos('?visao=atrasados')) == {vencido}
    assert avisos('?visao=confirmar') == {} and avisos('?prioridade=alta') == {}
    # Quem atende pelo celular (o encarregado do local) vai ao ponto, no turno.
    with app_module.app.app_context():
        fabrica.pessoa(app_module, 'asg.chamados@trino.com', 'encarregado', locais=[d['a1']])
        from app import db
        db.session.commit()
    asg = fabrica.entrar(app_module, 'asg.chamados@trino.com')
    [do_asg] = [x for x in ler(asg, '/api/v1/chamados/')['avisos_do_qr'] if x['id'] == vencido]
    assert do_asg['url'].startswith('/novo/app/turno?ponto=')


def test_asg_e_um_perfil_separado_do_encarregado_com_o_mesmo_acesso(app_module, dois_clientes):
    """O erro: encarregado e ASG eram um perfil só ("Encarregado / ASG") — na
    equipe, na escala e no portal não dava para saber quem era quem. Agora
    são dois perfis; o ASG tem o MESMO acesso (nada foi restringido) e pode
    responder a um encarregado."""
    from app import User, db
    from facilities.campo.rotas import PERFIS_DO_CAMPO
    from facilities.core.models import (MODULOS_DO_PERFIL, NIVEL_NA_CADEIA, PERFIS)
    from facilities.equipes.servico import PERFIS_QUE_COBREM
    from facilities.rotas.servico import PERFIS_ESCALAVEIS, PERFIS_QUE_EXECUTAM
    assert (PERFIS['encarregado'], PERFIS['asg']) == ('Encarregado', 'ASG')
    assert MODULOS_DO_PERFIL['asg'] == MODULOS_DO_PERFIL['encarregado']
    assert NIVEL_NA_CADEIA['asg'] > NIVEL_NA_CADEIA['encarregado']
    for lista in (PERFIS_DO_CAMPO, PERFIS_QUE_COBREM, PERFIS_ESCALAVEIS, PERFIS_QUE_EXECUTAM):
        assert 'asg' in lista and 'encarregado' in lista
    d = dois_clientes
    c = d['c']                                       # o gerente
    with app_module.app.app_context():
        enc = fabrica.pessoa(app_module, 'enc.lider@trino.com', 'encarregado', locais=[d['a1']],
                             nome='Elias Encarregado')
        db.session.get(User, enc).superior_id = d['sup_a']
        db.session.commit()
    # O convite oferece os dois perfis; o encarregado está na lista do
    # "Responde a" (a tela só o mostra quando a função escolhida é ASG).
    tela = ler(c, f'{CADASTROS}/novo-contrato/{d["a1"]}/equipe')
    assert ['encarregado', 'Encarregado'] in tela['perfis'] and ['asg', 'ASG'] in tela['perfis']
    assert {'id': enc, 'papel': 'encarregado'}.items() <= next(
        s for s in tela['superiores'] if s['id'] == enc).items()
    # Convidar um ASG que responde ao encarregado: aceito.
    email = f'asg.{d["sufixo"]}@trino.com'
    j = enviar(c, f'{CADASTROS}/novo-contrato/{d["a1"]}/equipe', {
        'nome': 'Zeca ASG', 'email': email, 'role': 'asg', 'superior_id': str(enc),
        'locais': [str(d['a1'])]}, content_type='multipart/form-data')
    assert 'error' not in j
    with app_module.app.app_context():
        zeca = User.query.filter_by(email=email).one()
        assert (zeca.role, zeca.superior_id, zeca.perfil_rotulo) == ('asg', enc, 'ASG')
        assert zeca.can_view('chamados') and zeca.can_view('diario_operacional')
    # Um supervisor NÃO pode responder a um encarregado: a cadeia recusa.
    j = enviar(c, f'{CADASTROS}/novo-contrato/{d["a1"]}/equipe', {
        'nome': 'Sup Errado', 'email': f'sup.errado.{d["sufixo"]}@trino.com', 'role': 'supervisor',
        'superior_id': str(enc), 'locais': [str(d['a1'])]},
        content_type='multipart/form-data', status=400)
    assert j['error'].startswith('O superior precisa estar num nível acima')
    # Na equipe do local cada um aparece com o seu perfil.
    equipe = {u['id']: u['perfil'] for u in
              ler(c, f'{CADASTROS}/novo-contrato/{d["a1"]}/equipe')['equipe']}
    assert equipe[enc] == 'Encarregado' and equipe[zeca.id] == 'ASG'


# ── 8. Textos crus ────────────────────────────────────────────────────────

def test_historico_do_cadastro_fala_em_palavras_e_nao_em_coluna_do_banco(app_module,
                                                                          dois_clientes):
    """O erro: o histórico mostrava ``cost_center``, ``is_active``,
    ``estado_id: 5`` e ``True`` — o nome da coluna e o valor cru."""
    from app import Client, db
    from facilities.cadastros import servico
    from facilities.cadastros.models import Estado
    from facilities.telas.cadastros import _campo_da_trilha
    d = dois_clientes
    with app_module.app.app_context():
        loc = db.session.get(Client, d['a2'])
        antes = servico.foto(loc)
        pe = Estado.query.filter_by(sigla='PE').one()
        loc.estado_id, loc.is_active, loc.endereco = pe.id, False, 'Rua do Teste, 10'
        loc.cost_center = f'CC-HIST-{d["sufixo"]}'
        from app import User
        servico.registrar('local', loc, 'alterado', antes, db.session.get(User, d['gerente']),
                          client_id=loc.id)
        db.session.commit()
    tela = ler(d['c'], f'{CADASTROS}/locais/{d["a2"]}/trilha')
    ev = tela['eventos'][0]
    mudancas = {campo: (a, b) for campo, a, b in ev['mudancas']}
    assert mudancas['Estado'][1] == 'Pernambuco'              # não o número do estado
    assert mudancas['Ativo'] == ('sim', 'não')                # não True / False
    assert mudancas['Endereço'][1] == 'Rua do Teste, 10'
    assert mudancas['Centro de custo'][1] == f'CC-HIST-{d["sufixo"]}'
    # Nenhum nome de coluna na tela, em evento nenhum do local.
    for evento in tela['eventos']:
        for campo, antes_, depois in evento['mudancas']:
            assert '_' not in campo and campo[0].isupper(), campo
            assert antes_ not in ('True', 'False', 'None') and depois not in ('True', 'False',
                                                                              'None')
    # A coluna que ainda não tem nome na lista sai sem sublinhado, nunca crua.
    assert _campo_da_trilha('turno_padrao_id') == 'Turno padrao'
    assert _campo_da_trilha('raio_gps_m') == 'Raio da posição (metros)'


def test_recusas_falam_a_lingua_de_quem_esta_no_posto(app_module, dois_clientes):
    """O erro: "falta o client_id", "Informe o contrato (client_id)" e "Diga o
    local (?local=<id>)" — nome de campo e de parâmetro na frase da tela."""
    c = dois_clientes['c']
    r = c.post('/passagem-de-turno/api/turnos', json={})
    assert r.status_code == 400
    assert r.get_json()['error'] == ('Envio incompleto: falta a operação. '
                                     'Recarregue a tela e tente de novo.')
    r = c.get('/app/api/turno')
    assert r.status_code == 400 and r.get_json()['error'] == 'Escolha a operação.'
    for frase in (r.get_json()['error'],):
        assert 'client_id' not in frase and '<id>' not in frase
