"""Cadastro simplificado: Cliente › Centro de custo › Áreas › Rotas
(decisões do dono, 27/10/2026).

* O gerente abre o cliente, cria o centro de custo e escreve as áreas, uma
  por linha: cada área ganha um QR e o checklist que combina com o nome.
* A rota é digitada em linhas — "06:00 · Banheiro 01" —; o checklist vem da
  área; a mesma área em dois horários fica num item só.
* Quem é do posto não abre; cliente de outro gerente não abre.
* O app usa o checklist da área como escopo da limpeza fora da rota.

As telas são as de React: leem e enviam pela API
(``/api/v1/cadastros/centros/...``), com a porta em ``/novo/clientes`` e
``/novo/centros/...``.
"""
import re

import pytest

from facilities import tempo
from tests import fabrica
from tests.test_novo_contrato import _png, base  # noqa: F401  (base é fixture)

API = '/api/v1/cadastros/centros'


@pytest.fixture()
def montado(app_module, base):  # noqa: F811
    """O gerente com um cliente e um centro de custo vazio."""
    import io
    import uuid
    c = fabrica.entrar(app_module, 'gerente.nc@trino.com')
    j = fabrica.enviar(c, '/api/v1/cadastros/novo-contrato/cliente', {
        'nome': f'Cliente Centros {uuid.uuid4().hex[:4]}', 'empresa_id': str(base['empresa']),
        'logo': (io.BytesIO(_png()), 'logo.png')}, content_type='multipart/form-data')
    ctid = int(re.fullmatch(r'/novo/novo-contrato/cliente/(\d+)/local', j['destino']).group(1))
    nome = f'CD Teste {uuid.uuid4().hex[:6]}'
    # O centro de custo é de um local só (teste de estresse): código único.
    cc = f'CC-{uuid.uuid4().hex[:6]}'
    j = fabrica.enviar(c, f'{API}/clientes/{ctid}/centros', {
        'name': nome, 'cost_center': cc, 'estado_id': str(base['ba'])})
    assert fabrica.frases(j) == [f'Centro de custo "{nome}" criado. Agora cadastre as áreas.']
    cid = int(re.fullmatch(r'/novo/centros/(\d+)', j['destino']).group(1))
    return {'c': c, 'ctid': ctid, 'cid': cid, 'cc': cc, **base}


def _areas(app_module, cid):
    from facilities.cadastros.models import PontoInspecao
    with app_module.app.app_context():
        return {p.nome: (p.id, p.checklist.nome if p.checklist else None,
                         p.ambiente.nome, p.ambiente.setor.nome)
                for p in PontoInspecao.query.filter_by(client_id=cid, is_active=True)}


def test_menu_e_lista_de_clientes(app_module, montado):
    c = montado['c']
    menu = {i['rotulo']: i['url'] for g in fabrica.ler(c, '/api/v1/eu')['menu']
            for i in g['itens']}
    assert menu['Áreas e rotas dos clientes'] == '/novo/clientes'
    assert c.get('/novo/clientes').status_code == 200
    # A lista: o cliente com o centro de custo dele ("Centro de custo CC-01").
    d = fabrica.ler(c, f'{API}/clientes')
    [cliente] = [x for x in d['clientes'] if x['id'] == montado['ctid']]
    assert cliente['nome'].startswith('Cliente Centros ')
    [centro] = cliente['centros']
    assert (centro['id'], centro['centro_custo']) == (montado['cid'], montado['cc'])
    assert centro['nome'].startswith('CD Teste ')
    # O cliente aberto: o resumo de cada centro ("0 área(s) · 0 rota(s)").
    d = fabrica.ler(c, f"{API}/clientes/{montado['ctid']}")
    assert d['cliente']['id'] == montado['ctid']
    [centro] = d['centros']
    assert (centro['id'], centro['areas'], centro['rotas']) == (montado['cid'], 0, 0)
    assert c.get(f"/novo/clientes/{montado['ctid']}").status_code == 200


def test_areas_uma_por_linha_com_qr_e_checklist(app_module, montado):
    c, cid = montado['c'], montado['cid']
    j = fabrica.enviar(c, f'{API}/{cid}/areas', {
        'areas': 'Banheiro 01\nBanheiro 02\n  Recepção  \nCopa\nbanheiro 01\n'})
    assert fabrica.frases(j) == [
        '4 área(s) cadastrada(s), cada uma com o seu QR e o seu checklist.']
    assert j['destino'] == f'/novo/centros/{cid}'
    areas = _areas(app_module, cid)
    assert set(areas) == {'Banheiro 01', 'Banheiro 02', 'Recepção', 'Copa'}
    assert areas['Banheiro 01'][1] == areas['Banheiro 02'][1] == \
        'Limpeza de banheiro — padrão Trino'
    assert areas['Recepção'][1] == 'Limpeza de recepção e escritório — padrão Trino'
    assert areas['Copa'][1] == 'Limpeza de copa e cozinha — padrão Trino'
    assert areas['Copa'][2:] == ('Copa', 'Geral')         # ambiente = área; setor escondido
    with app_module.app.app_context():
        from facilities.rotas.models import ChecklistModelo
        # Uma cópia por modelo no centro de custo, não uma por área.
        assert ChecklistModelo.query.filter_by(client_id=cid).count() == 3
    # A tela: cada área com o número do QR dela ("QR 001" … "QR 004"), o
    # checklist e o endereço de "Imprimir as etiquetas QR".
    d = fabrica.ler(c, f'{API}/{cid}')
    assert [(p['numero'], p['nome']) for p in sorted(d['areas'], key=lambda p: p['numero'])] == [
        (1, 'Banheiro 01'), (2, 'Banheiro 02'), (3, 'Recepção'), (4, 'Copa')]
    nomes = {m['id']: m['nome'] for m in d['checklists']}
    assert {p['nome']: nomes[p['checklist_id']] for p in d['areas']} == {
        nome: checklist for nome, (_id, checklist, _amb, _setor) in areas.items()}
    assert d['links']['etiquetas'] == f'/cadastros/locais/{cid}/etiquetas.pdf'
    pdf = c.get(d['links']['etiquetas'])
    assert pdf.status_code == 200 and pdf.data.startswith(b'%PDF')
    # Repetida: recusa o lote inteiro, dizendo qual.
    j = fabrica.enviar(c, f'{API}/{cid}/areas', {'areas': 'Vestiário\nCopa'}, status=400)
    assert 'Já existe neste centro de custo: Copa' in j['error']
    assert 'Vestiário' not in _areas(app_module, cid)


def test_trocar_o_checklist_da_area(app_module, montado):
    c, cid = montado['c'], montado['cid']
    fabrica.enviar(c, f'{API}/{cid}/areas', {'areas': 'Sala de reunião\nBanheiro'})
    areas = _areas(app_module, cid)
    with app_module.app.app_context():
        from facilities.rotas.models import ChecklistModelo
        banheiro = ChecklistModelo.query.filter_by(
            client_id=cid, nome='Limpeza de banheiro — padrão Trino').one().id
    sala = areas['Sala de reunião'][0]
    j = fabrica.enviar(c, f'{API}/{cid}/areas/{sala}/checklist', {'checklist_id': str(banheiro)})
    assert fabrica.frases(j) == [
        'Sala de reunião: checklist "Limpeza de banheiro — padrão Trino". Vale para as '
        'linhas de rota desta área daqui em diante.']
    assert _areas(app_module, cid)['Sala de reunião'][1] == 'Limpeza de banheiro — padrão Trino'
    [area] = [p for p in fabrica.ler(c, f'{API}/{cid}')['areas'] if p['id'] == sala]
    assert area['checklist_id'] == banheiro


def _rota(c, cid, **campos):
    dados = {'nome': 'Banheiros — manhã', 'turno': '1º Turno', 'hora_inicio': '06:00',
             'hora_fim': '14:00', 'dias_semana': list('1234567')}
    dados.update(campos)
    j = fabrica.enviar(c, f'{API}/{cid}/rotas', dados)
    assert fabrica.frases(j) == [
        f'Rota "{dados["nome"]}" criada. Agora digite os horários e as áreas.']
    return int(re.fullmatch(rf'/novo/centros/{cid}/rotas/(\d+)', j['destino']).group(1))


def test_rota_digitada_em_linhas(app_module, montado):
    from facilities.rotas.models import RotaItem
    c, cid = montado['c'], montado['cid']
    fabrica.enviar(c, f'{API}/{cid}/areas', {'areas': 'Banheiro 01\nBanheiro 02'})
    areas = _areas(app_module, cid)
    b1, b2 = areas['Banheiro 01'][0], areas['Banheiro 02'][0]
    rid = _rota(c, cid)
    j = fabrica.enviar(c, f'{API}/{cid}/rotas/{rid}/linhas', {
        'hora': ['06:00', '06:30', '10:00', '', ''], 'area': [b1, b2, b1, '', '']})
    # O recado conta o que entrou (teste de estresse 3).
    assert fabrica.frases(j)[0] == '3 horários incluídos na rota.'
    assert j['destino'] == f'/novo/centros/{cid}/rotas/{rid}'
    with app_module.app.app_context():
        itens = {i.ponto_id: i.horarios for i in RotaItem.query.filter_by(rota_id=rid)}
        assert itens == {b1: '06:00, 10:00', b2: '06:30'}
    # A tela da rota: uma linha por horário, na ordem, com a área e o checklist dela.
    d = fabrica.ler(c, f'{API}/{cid}/rotas/{rid}')
    assert [(x['hora'], x['area'], x['checklist']) for x in d['linhas']] == [
        ('06:00', 'Banheiro 01', 'Limpeza de banheiro — padrão Trino'),
        ('06:30', 'Banheiro 02', 'Limpeza de banheiro — padrão Trino'),
        ('10:00', 'Banheiro 01', 'Limpeza de banheiro — padrão Trino')]
    assert c.get(f'/novo/centros/{cid}/rotas/{rid}').status_code == 200
    # Fora do turno: a mensagem diz o turno.
    j = fabrica.enviar(c, f'{API}/{cid}/rotas/{rid}/linhas', {'hora': ['15:00'], 'area': [b1]},
                       status=400)
    assert 'fora do turno' in j['error'] and '06:00' in j['error'] and '14:00' in j['error']
    # Linha com horário e sem área: diz qual linha.
    j = fabrica.enviar(c, f'{API}/{cid}/rotas/{rid}/linhas', {'hora': ['07:00'], 'area': ['']},
                       status=400)
    assert j['error'] == 'Linha 1: escolha a área.'
    with app_module.app.app_context():
        assert {i.ponto_id: i.horarios for i in RotaItem.query.filter_by(rota_id=rid)} == itens
    # Tirar um horário: o outro da mesma área fica; tirar o último tira a área.
    with app_module.app.app_context():
        it1 = RotaItem.query.filter_by(rota_id=rid, ponto_id=b1).one().id
        it2 = RotaItem.query.filter_by(rota_id=rid, ponto_id=b2).one().id
    for item, hora in ((it1, '06:00'), (it2, '06:30')):
        j = fabrica.enviar(c, f'{API}/{cid}/rotas/{rid}/linhas/{item}/remover', {'hora': hora})
        assert fabrica.frases(j)[0] == \
            'Horário tirado da rota (o que já foi feito continua no histórico).'
    with app_module.app.app_context():
        from app import db
        assert db.session.get(RotaItem, it1).horarios == '10:00'
        assert db.session.get(RotaItem, it2).is_active is False
    assert [x['hora'] for x in fabrica.ler(c, f'{API}/{cid}/rotas/{rid}')['linhas']] == ['10:00']


def test_escala_e_tarefas_no_app(app_module, montado):
    from app import Client, db
    c, cid = montado['c'], montado['cid']
    fabrica.enviar(c, f'{API}/{cid}/areas', {'areas': 'Banheiro 01\nAuditório'})
    areas = _areas(app_module, cid)
    rid = _rota(c, cid, hora_inicio='00:00', hora_fim='23:59')
    agora = tempo.agora()
    fabrica.enviar(c, f'{API}/{cid}/rotas/{rid}/linhas',
                   {'hora': [agora.strftime('%H:%M')], 'area': [areas['Banheiro 01'][0]]})
    with app_module.app.app_context():
        nome = db.session.get(Client, cid).name
        ana = fabrica.pessoa(app_module, 'ana.centros@trino.com', 'encarregado',
                             locais=[nome], nome='Ana Centros')
    d = fabrica.ler(c, f'{API}/{cid}/rotas/{rid}')
    assert d['escalados'] == [] and 'Ana Centros' in [p['nome'] for p in d['pessoas']]
    j = fabrica.enviar(c, f'{API}/{cid}/rotas/{rid}/escala',
                       {'user_id': str(ana), 'data_inicio': agora.date().isoformat()})
    assert fabrica.frases(j)[0] == 'Ana Centros faz esta rota.'
    assert fabrica.ler(c, f'{API}/{cid}/rotas/{rid}')['escalados'] == [
        {'nome': 'Ana Centros', 'desde': agora.date().strftime('%d/%m/%Y')}]
    # O "Meu turno" da Ana: o que a tela do aplicativo recebe.
    app_ana = fabrica.entrar(app_module, 'ana.centros@trino.com')
    assert app_ana.get(f'/novo/app/turno?local={cid}').status_code == 200
    dados = fabrica.ler(app_ana, '/api/v1/campo/turno')['dados']
    assert [t['ponto_nome'] for t in dados['tarefas'] if t['minha']] == ['Banheiro 01']
    # A área fora da rota (Auditório) tem o checklist dela como escopo.
    with app_module.app.app_context():
        from facilities.cadastros.models import PontoInspecao
        aud = db.session.get(PontoInspecao, areas['Auditório'][0])
        qr, vid = aud.codigo_qr, aud.checklist.versao_atual.id
    assert dados['pontos'][qr]['escopo'] == [vid]


def test_quem_nao_monta_nao_abre(app_module, montado):
    cid, ctid = montado['cid'], montado['ctid']
    from app import Client, db
    with app_module.app.app_context():
        nome = db.session.get(Client, cid).name
        fabrica.pessoa(app_module, 'enc.centros@trino.com', 'encarregado', locais=[nome])
        fabrica.pessoa(app_module, 'outro.gerente@trino.com', 'gerente')
    enc = fabrica.entrar(app_module, 'enc.centros@trino.com')
    # A porta da página (``/novo`` + o endereço) e a da leitura que a alimenta.
    for url in ('/clientes', f'/clientes/{ctid}', f'/centros/{cid}'):
        assert enc.get('/novo' + url).status_code == 403, url
        assert enc.get(API + (url if url.startswith('/clientes') else url[len('/centros'):])
                       ).status_code == 403, url
    fabrica.enviar(enc, f'{API}/{cid}/areas', {'areas': 'X'}, status=403)
    fabrica.enviar(enc, f'{API}/clientes/{ctid}/centros',
                   {'name': 'Centro do posto', 'estado_id': str(montado['ba'])}, status=403)
    # Outro gerente: o cliente e o centro não são dele.
    outro = fabrica.entrar(app_module, 'outro.gerente@trino.com')
    assert outro.get(f'/novo/clientes/{ctid}').status_code == 403
    assert outro.get(f'{API}/clientes/{ctid}').status_code == 403
    assert outro.get(f'/novo/centros/{cid}').status_code == 403
    assert outro.get(f'{API}/{cid}').status_code == 403
    fabrica.enviar(outro, f'{API}/{cid}/areas', {'areas': 'X'}, status=403)
    assert ctid not in [x['id'] for x in fabrica.ler(outro, f'{API}/clientes')['clientes']]
    assert _areas(app_module, cid) == {}
    with app_module.app.app_context():
        assert Client.query.filter_by(name='Centro do posto').count() == 0


def test_copia_desativada_nao_volta_sozinha(app_module, montado):
    """O checklist que a gestão desativou não volta: a área nova fica sem
    checklist, e a rota pede para escolher um."""
    from app import db
    from facilities.rotas.models import ChecklistModelo
    c, cid = montado['c'], montado['cid']
    fabrica.enviar(c, f'{API}/{cid}/areas', {'areas': 'Banheiro 01'})
    with app_module.app.app_context():
        ChecklistModelo.query.filter_by(client_id=cid).one().is_active = False
        db.session.commit()
    fabrica.enviar(c, f'{API}/{cid}/areas', {'areas': 'Banheiro 02'})
    areas = _areas(app_module, cid)
    assert areas['Banheiro 02'][1] is None
    rid = _rota(c, cid)
    j = fabrica.enviar(c, f'{API}/{cid}/rotas/{rid}/linhas',
                       {'hora': ['06:00'], 'area': [areas['Banheiro 02'][0]]}, status=400)
    assert 'está sem checklist' in j['error']
    with app_module.app.app_context():
        from facilities.rotas.models import RotaItem
        assert RotaItem.query.filter_by(rota_id=rid).count() == 0
