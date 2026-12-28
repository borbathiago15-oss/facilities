"""Fase 1 — os cadastros pela tela, e quem pode o quê.

* empresa, cliente e estado: só o administrador;
* estrutura do local: administrador e gestor (só nos locais da carteira); a
  diretoria consulta; encarregado e técnico não abrem;
* o formulário de locais liga cliente e estado;
* as etiquetas saem em PDF; o endereço do QR exige login e carteira.

A tela é a de React: lê e envia pela API (``/api/v1/cadastros/...`` e, para
os locais, ``/api/v1/admin/contratos``), com a porta da página em
``/novo/cadastros/...``. As etiquetas e o ``/q/<código>`` continuam no servidor.
"""
from tests import fabrica

API = '/api/v1/cadastros'


def _ids(app_module):
    with app_module.app.app_context():
        return fabrica.estrutura(app_module)


def _na_tela(c, cid, inativos=False):
    """Os nomes que a tela da estrutura do local desenha: o setor, o ambiente,
    o equipamento e o ponto ativos — e os desativados só com ``?inativos=1``
    (``com_inativos``), como a tela filtra."""
    d = fabrica.ler(c, f'{API}/locais/{cid}' + ('?inativos=1' if inativos else ''))
    assert d['com_inativos'] is inativos
    nomes = []
    for s in d['setores']:
        nomes.append(s['nome'])
        for a in s['ambientes']:
            if not (a['ativo'] or d['com_inativos']):
                continue
            nomes.append(a['nome'])
            nomes += [x['nome'] for x in a['equipamentos'] + a['pontos']
                      if x['ativo'] or d['com_inativos']]
    return nomes


def test_admin_cadastra_empresa_cliente_estado_e_liga_o_local(app_module, auth_client):
    j = fabrica.enviar(auth_client, f'{API}/empresas', {'nome': 'Trino Serviços', 'cnpj': ''})
    assert fabrica.frases(j) == ['Empresa Trino Serviços cadastrada.']
    assert j['destino'] == '/novo/cadastros/empresas'
    with app_module.app.app_context():
        from facilities.cadastros.models import Empresa, Estado
        emp = Empresa.query.filter_by(nome='Trino Serviços').one().id
        mg = Estado.query.filter_by(sigla='MG').one().id
    j = fabrica.enviar(auth_client, f'{API}/clientes', {'nome': 'Grupo GL', 'empresa_id': emp,
                                                        'centro_custo': 'GL'})
    assert fabrica.frases(j) == [
        'Cliente Grupo GL cadastrado. Agora ligue as operações dele em Operações.']
    j = fabrica.enviar(auth_client, f'{API}/estados/{mg}/ativo', {'ativo': '1'})
    assert fabrica.frases(j) == ['Minas Gerais ativado.']
    with app_module.app.app_context():
        from facilities.cadastros.models import Contratante
        cli = Contratante.query.filter_by(nome='Grupo GL').one().id
    j = fabrica.enviar(auth_client, '/api/v1/admin/contratos', {
        'name': 'GL — Armazém 2', 'cost_center': 'GL-02', 'contratante_id': cli,
        'estado_id': mg})
    assert fabrica.frases(j)[0].startswith('Operação GL — Armazém 2 cadastrada.')
    assert j['destino'] == '/novo/admin/contratos'
    with app_module.app.app_context():
        from app import Client
        loc = Client.query.filter_by(name='GL — Armazém 2').one()
        assert loc.contratante.nome == 'Grupo GL' and loc.estado.sigla == 'MG'
        assert loc.cost_center == 'GL-02'
        lid = loc.id
    # A tela dos locais mostra o local ligado ao cliente e ao estado.
    d = fabrica.ler(auth_client, '/api/v1/admin/contratos')
    [na_tela] = [x for x in d['locais'] if x['id'] == lid]
    assert (na_tela['nome'], na_tela['cliente'], na_tela['estado'], na_tela['centro_de_custo']) == \
        ('GL — Armazém 2', 'Grupo GL', 'MG', 'GL-02')
    # Cliente › Contrato › Operação: a operação nova caiu no contrato único do
    # cliente (o de mesmo nome), e a tela recebe o contrato dela.
    assert (na_tela['contrato'], na_tela['de_teste'], na_tela['pessoas']) == ('Grupo GL', False, 0)
    [do_admin] = [x for x in d['clientes'] if x['id'] == cli]
    assert (do_admin['nome'], do_admin['ativo']) == ('Grupo GL', True)
    [unico] = do_admin['contratos']
    assert unico == {'id': na_tela['contrato_id'], 'nome': 'Grupo GL', 'unico': True}
    assert do_admin['contrato_padrao_id'] == unico['id']
    # E os cadastros do grupo, o cliente com a operação dele, dentro do contrato.
    [gl] = [x for x in fabrica.ler(auth_client, f'{API}/clientes')['clientes'] if x['id'] == cli]
    [op] = gl['locais']
    assert (op['id'], op['nome'], op['estado'], op['ativo'], op['contrato'], op['pessoas']) == \
        (lid, 'GL — Armazém 2', 'MG', True, 'Grupo GL', 0)
    [k] = gl['contratos']
    assert (k['nome'], k['ativo'], k['unico']) == ('Grupo GL', True, True)
    assert [o['id'] for o in k['operacoes']] == [lid]


def test_local_aceita_qualquer_estado_e_ele_entra_em_uso(app_module, auth_client):
    """Teste de estresse (27/12/2026): os 27 estados valem no cadastro do
    local — o que ainda não estava "em uso" passa a estar (antes era recusado
    com "Escolha um estado ativo")."""
    with app_module.app.app_context():
        from facilities.cadastros.models import Estado
        rj = Estado.query.filter_by(sigla='RJ').one()
        assert not rj.is_active
        rj = rj.id
    fabrica.enviar(auth_client, '/api/v1/admin/contratos', {'name': 'Local no RJ', 'estado_id': rj})
    with app_module.app.app_context():
        from app import Client, db
        assert Client.query.filter_by(name='Local no RJ').one().estado_id == rj
        assert db.session.get(Estado, rj).is_active
    # O estado que não existe continua recusado.
    j = fabrica.enviar(auth_client, '/api/v1/admin/contratos',
                       {'name': 'Local em lugar nenhum', 'estado_id': 99999}, status=400)
    assert j['error'] == 'Escolha o estado da operação.'
    assert j['destino'] == '/novo/admin/contratos'
    with app_module.app.app_context():
        assert Client.query.filter_by(name='Local em lugar nenhum').first() is None


def test_local_sem_cliente_continua_valendo(app_module, auth_client):
    j = fabrica.enviar(auth_client, '/api/v1/admin/contratos',
                       {'name': 'Local antigo sem cliente'})
    assert fabrica.frases(j)[0].startswith('Operação Local antigo sem cliente cadastrada.')
    with app_module.app.app_context():
        from app import Client
        loc = Client.query.filter_by(name='Local antigo sem cliente').one()
        assert loc.contratante_id is None and loc.estado_id is None


def test_admin_monta_a_arvore_pela_tela(app_module, auth_client):
    with app_module.app.app_context():
        cid = fabrica.local('Condomínio Sul').id
    base = f'{API}/locais/{cid}'
    j = fabrica.enviar(auth_client, f'{base}/setor', {'nome': 'Área comum'})
    assert fabrica.frases(j) == ['Setor "Área comum" cadastrado.']
    assert j['destino'] == f'/novo/cadastros/locais/{cid}'
    with app_module.app.app_context():
        from facilities.cadastros.models import Ambiente, PontoInspecao, Setor
        sid = Setor.query.filter_by(client_id=cid, nome='Área comum').one().id
    j = fabrica.enviar(auth_client, f'{base}/ambiente', {'nome': 'Hall', 'setor_id': sid})
    assert fabrica.frases(j) == ['Ambiente "Hall" cadastrado.']
    with app_module.app.app_context():
        aid = Ambiente.query.filter_by(nome='Hall').one().id
    j = fabrica.enviar(auth_client, f'{base}/equipamento', {'nome': 'Elevador', 'ambiente_id': aid})
    assert fabrica.frases(j) == ['Equipamento "Elevador" cadastrado.']
    j = fabrica.enviar(auth_client, f'{base}/ponto', {'nome': 'Porta do hall', 'ambiente_id': aid})
    assert fabrica.frases(j) == ['Ponto "Porta do hall" cadastrado.']
    assert _na_tela(auth_client, cid) == ['Área comum', 'Hall', 'Elevador', 'Porta do hall']
    assert auth_client.get(f'/novo/cadastros/locais/{cid}').status_code == 200
    with app_module.app.app_context():
        pid = PontoInspecao.query.filter_by(nome='Porta do hall').one().id
    j = fabrica.enviar(auth_client, f'{base}/ponto/{pid}/ativo', {'ativo': '0'})
    assert fabrica.frases(j) == ['Ponto desativado (com o que estava dentro dele).']
    assert _na_tela(auth_client, cid) == ['Área comum', 'Hall', 'Elevador']
    assert _na_tela(auth_client, cid, inativos=True) == ['Área comum', 'Hall', 'Elevador',
                                                        'Porta do hall']
    # Reativar com os desativados à mostra: a volta continua mostrando.
    j = fabrica.enviar(auth_client, f'{base}/ponto/{pid}/ativo', {'ativo': '1', 'inativos': '1'})
    assert fabrica.frases(j) == ['Ponto reativado.']
    assert j['destino'] == f'/novo/cadastros/locais/{cid}?inativos=1'
    assert 'Porta do hall' in _na_tela(auth_client, cid)


def test_erro_de_cadastro_volta_com_a_mensagem(app_module, auth_client):
    ids = _ids(app_module)
    j = fabrica.enviar(auth_client, f"{API}/locais/{ids['local']}/setor",
                       {'nome': 'administrativo'}, status=400)
    assert j['error'] == 'Já existe "Administrativo" aqui.'
    assert j['recados'] == [{'tipo': 'danger', 'texto': j['error']}]
    assert j['destino'] == f"/novo/cadastros/locais/{ids['local']}"
    with app_module.app.app_context():
        from facilities.cadastros.models import Setor
        assert Setor.query.filter_by(client_id=ids['local']).count() == 1


def test_item_de_outro_local_da_404(app_module, auth_client):
    ids = _ids(app_module)
    with app_module.app.app_context():
        outro = fabrica.local('Hospital Norte').id
    fabrica.enviar(auth_client, f"{API}/locais/{outro}/setor/{ids['setor']}",
                   {'nome': 'Sequestro'}, status=404)
    fabrica.enviar(auth_client, f"{API}/locais/{outro}/ponto/{ids['ponto']}/ativo",
                   {'ativo': '0'}, status=404)
    with app_module.app.app_context():
        from app import db
        from facilities.cadastros.models import PontoInspecao, Setor
        assert db.session.get(Setor, ids['setor']).nome == 'Administrativo'
        assert db.session.get(PontoInspecao, ids['ponto']).is_active
    # No local dele, o mesmo envio vale (a recusa era pelo local, não pelo item).
    fabrica.enviar(auth_client, f"{API}/locais/{ids['local']}/ponto/{ids['ponto']}/ativo",
                   {'ativo': '0'})


def test_gestor_estrutura_so_os_locais_dele(app_module):
    ids = _ids(app_module)
    with app_module.app.app_context():
        fabrica.pessoa(app_module, 'gestor.estrutura@trino.com', 'pleno',
                       locais=['Shopping Centro'])
        outro = fabrica.local('Hospital Norte').id
    c = fabrica.entrar(app_module, 'gestor.estrutura@trino.com')
    assert c.get(f"/novo/cadastros/locais/{ids['local']}").status_code == 200
    assert fabrica.ler(c, f"{API}/locais/{ids['local']}")['pode_alterar'] is True
    fabrica.enviar(c, f"{API}/locais/{ids['local']}/setor", {'nome': 'Novo do gestor'})
    assert c.get(f'/novo/cadastros/locais/{outro}').status_code == 403
    fabrica.ler(c, f'{API}/locais/{outro}', status=403)
    fabrica.enviar(c, f'{API}/locais/{outro}/setor', {'nome': 'X'}, status=403)
    # Empresa, cliente e estado são do administrador.
    j = fabrica.enviar(c, f'{API}/empresas', {'nome': 'Pirata'}, status=403)
    assert j == {'error': 'Acesso restrito ao administrador.'}
    fabrica.enviar(c, f'{API}/clientes', {'nome': 'Pirata', 'empresa_id': ids['empresa']},
                   status=403)
    fabrica.enviar(c, f"{API}/estados/{ids['estado']}/ativo", {'ativo': '0'}, status=403)
    for so_admin in ('empresas', 'clientes', 'estados'):
        fabrica.ler(c, f'{API}/{so_admin}', status=403)
        r = c.get(f'/novo/cadastros/{so_admin}')
        assert r.status_code == 302 and r.headers['Location'] == '/novo/', so_admin
    # No início dos cadastros, só os locais dele.
    d = fabrica.ler(c, f'{API}/inicio')
    assert [x['id'] for x in d['locais']] == [ids['local']] and d['e_admin'] is False
    with app_module.app.app_context():
        from app import db
        from facilities.cadastros.models import Contratante, Empresa, Estado, Setor
        assert Empresa.query.filter_by(nome='Pirata').first() is None
        assert Contratante.query.filter_by(nome='Pirata').first() is None
        assert db.session.get(Estado, ids['estado']).is_active
        assert Setor.query.filter_by(nome='Novo do gestor').count() == 1
        assert Setor.query.filter_by(nome='X').count() == 0


def test_diretoria_consulta_e_nao_altera(app_module):
    ids = _ids(app_module)
    with app_module.app.app_context():
        fabrica.pessoa(app_module, 'diretoria.cad@trino.com', 'visualizador', all_clients=True)
    c = fabrica.entrar(app_module, 'diretoria.cad@trino.com')
    assert c.get(f"/novo/cadastros/locais/{ids['local']}").status_code == 200
    d = fabrica.ler(c, f"{API}/locais/{ids['local']}")
    # Consulta: a estrutura vem inteira, sem as ações (``pode_alterar``).
    assert d['pode_alterar'] is False
    assert _na_tela(c, ids['local']) == ['Administrativo', 'Banheiro masculino 2º andar',
                                         'Secador de mãos', 'Porta do banheiro']
    j = fabrica.enviar(c, f"{API}/locais/{ids['local']}/setor", {'nome': 'Da diretoria'},
                       status=403)
    assert j['error'] == 'Seu perfil pode consultar, mas não alterar a estrutura.'
    fabrica.enviar(c, f"{API}/locais/{ids['local']}/setor/{ids['setor']}/ativo", {'ativo': '0'},
                   status=403)
    with app_module.app.app_context():
        from app import db
        from facilities.cadastros.models import Setor
        assert Setor.query.filter_by(nome='Da diretoria').count() == 0
        assert db.session.get(Setor, ids['setor']).is_active


def test_encarregado_e_tecnico_nao_abrem_cadastros(app_module):
    ids = _ids(app_module)
    for papel in ('encarregado', 'tecnico'):
        email = f'{papel}.cad@trino.com'
        with app_module.app.app_context():
            fabrica.pessoa(app_module, email, papel, locais=['Shopping Centro'])
        c = fabrica.entrar(app_module, email)
        assert c.get('/novo/cadastros/').status_code == 403
        fabrica.ler(c, f'{API}/inicio', status=403)
        assert c.get(f"/novo/cadastros/locais/{ids['local']}").status_code == 403
        fabrica.ler(c, f"{API}/locais/{ids['local']}", status=403)
        fabrica.ler(c, f"{API}/locais/{ids['local']}/trilha", status=403)
        fabrica.enviar(c, f"{API}/locais/{ids['local']}/setor", {'nome': 'Do piso'}, status=403)
    with app_module.app.app_context():
        from facilities.cadastros.models import Setor
        assert Setor.query.filter_by(nome='Do piso').count() == 0


def test_etiquetas_saem_em_pdf(app_module, auth_client):
    ids = _ids(app_module)
    r = auth_client.get(f"/cadastros/locais/{ids['local']}/etiquetas.pdf")
    assert r.status_code == 200 and r.mimetype == 'application/pdf'
    assert r.data[:4] == b'%PDF'
    r = auth_client.get(f"/cadastros/locais/{ids['local']}/etiquetas.pdf?ponto={ids['ponto']}")
    assert r.data[:4] == b'%PDF'


def test_qr_sem_login_e_publico_e_com_login_exige_carteira(app_module, auth_client):
    ids = _ids(app_module)
    anonimo = app_module.app.test_client()
    # Fase 4B: sem login, o QR abre o formulário PÚBLICO de ocorrência (D47),
    # que não mostra nada do cadastro além do nome do lugar.
    r = anonimo.get(f"/q/{ids['qr']}")
    assert r.status_code == 200 and 'É aqui?' in r.get_data(as_text=True)
    assert 'Porta do banheiro' in auth_client.get(f"/q/{ids['qr']}").get_data(as_text=True)
    assert auth_client.get('/q/codigo-que-nao-existe').status_code == 404
    with app_module.app.app_context():
        fabrica.pessoa(app_module, 'enc.fora@trino.com', 'encarregado', locais=['Hospital Norte'])
        fabrica.pessoa(app_module, 'enc.dentro@trino.com', 'encarregado',
                       locais=['Shopping Centro'])
    assert fabrica.entrar(app_module, 'enc.fora@trino.com').get(
        f"/q/{ids['qr']}").status_code == 403
    # Quem executa vai direto ao turno, já no ponto (Fase 4A).
    r = fabrica.entrar(app_module, 'enc.dentro@trino.com').get(f"/q/{ids['qr']}")
    assert r.status_code == 302 and r.headers['Location'] == f"/novo/app/turno?ponto={ids['qr']}"


def test_menu_mostra_cadastros_para_a_gestao(app_module, auth_client):
    """O início dos cadastros: para o administrador, os cadastros do grupo
    ("Empresas do grupo", "Clientes", "Estados") com a contagem de cada um e a
    "Estrutura dos locais", com todos os locais; e o item no menu."""
    from app import Client
    from facilities.cadastros.models import Contratante, Empresa, Estado
    ids = _ids(app_module)
    assert auth_client.get('/novo/cadastros/').status_code == 200
    d = fabrica.ler(auth_client, f'{API}/inicio')
    assert d['e_admin'] is True and d['pode_novo_contrato'] is True
    with app_module.app.app_context():
        assert (d['n_empresas'], d['n_clientes'], d['n_estados']) == (
            Empresa.query.count(), Contratante.query.count(),
            Estado.query.filter_by(is_active=True).count()) == (1, 1, 1)
        ativos = {c.id for c in Client.query.filter_by(is_active=True, is_deleted=False)}
    assert ativos and ativos <= {x['id'] for x in d['locais']}
    [shopping] = [x for x in d['locais'] if x['id'] == ids['local']]
    assert shopping == {'id': ids['local'], 'nome': 'Shopping Centro', 'cliente': 'Grupo GL',
                        'estado': 'BA', 'contrato': 'Grupo GL',
                        'contrato_id': shopping['contrato_id'], 'de_teste': False,
                        'de_teste_marcada': False, 'selo_de_teste': None}
    # O que a tela escreve na conta: só os ativos (aqui, todos).
    assert (d['n_empresas_ativas'], d['n_clientes_ativos']) == (1, 1)
    menu = {i['rotulo']: i['url'] for g in fabrica.ler(auth_client, '/api/v1/eu')['menu']
            if g['titulo'] == 'Cadastros' for i in g['itens']}
    assert menu['Empresas do grupo'] == '/novo/cadastros/empresas'
    assert menu['Estrutura e QR das operações'] == '/novo/cadastros/'


def test_mudar_de_ambiente_pela_tela(app_module, auth_client):
    """"Alterar ou mudar de ambiente": o envio leva o ambiente escolhido, com
    os outros campos como a tela os manda. O ponto e o equipamento mudam, e o
    QR continua."""
    with app_module.app.app_context():
        cid = fabrica.local('Condomínio Sul').id
    base = f'{API}/locais/{cid}'
    fabrica.enviar(auth_client, f'{base}/setor', {'nome': 'Bloco A'})
    with app_module.app.app_context():
        from facilities.cadastros.models import Ambiente, Equipamento, PontoInspecao, Setor
        from facilities.extensions import db
        sid = Setor.query.filter_by(client_id=cid, nome='Bloco A').one().id
    for nome in ('Hall', 'Garagem'):
        fabrica.enviar(auth_client, f'{base}/ambiente', {'nome': nome, 'setor_id': sid})
    with app_module.app.app_context():
        hall, garagem = (Ambiente.query.filter_by(setor_id=sid, nome=n).one().id for n in ('Hall', 'Garagem'))
    fabrica.enviar(auth_client, f'{base}/equipamento', {'nome': 'Bomba', 'ambiente_id': hall})
    fabrica.enviar(auth_client, f'{base}/ponto', {'nome': 'Portão', 'ambiente_id': hall})
    with app_module.app.app_context():
        ponto = PontoInspecao.query.filter_by(nome='Portão').one()
        pid, qr = ponto.id, ponto.codigo_qr
        eid = Equipamento.query.filter_by(nome='Bomba').one().id
    # A tela oferece os ambientes ativos do local como destino, e os dois
    # estão no Hall.
    d = fabrica.ler(auth_client, base)
    [bloco] = [x for x in d['todos_setores'] if x['id'] == sid]
    assert sorted((a['id'], a['nome']) for a in bloco['ambientes']) == sorted(
        [(hall, 'Hall'), (garagem, 'Garagem')])
    [no_hall] = [a for x in d['setores'] for a in x['ambientes'] if a['id'] == hall]
    assert [p['id'] for p in no_hall['pontos']] == [pid]
    assert [e['id'] for e in no_hall['equipamentos']] == [eid]
    # Os campos como a tela os manda (os que não mudam, vazios), com o
    # destino escolhido.
    campos = {'ponto': ('nome', 'descricao', 'equipamento_id', 'ambiente_id'),
              'equipamento': ('nome', 'patrimonio', 'fabricante', 'modelo', 'ambiente_id')}
    for entidade, oid, nome in (('ponto', pid, 'Portão'), ('equipamento', eid, 'Bomba')):
        dados = {c: '' for c in campos[entidade]}
        dados.update(nome=nome, ambiente_id=garagem)
        j = fabrica.enviar(auth_client, f'{base}/{entidade}/{oid}', dados)
        assert fabrica.frases(j) == [f'{entidade.capitalize()} atualizado.']
    with app_module.app.app_context():
        ponto = db.session.get(PontoInspecao, pid)
        assert (ponto.ambiente_id, ponto.codigo_qr) == (garagem, qr)
        assert db.session.get(Equipamento, eid).ambiente_id == garagem
    # E é na Garagem que a tela passa a mostrar os dois.
    d = fabrica.ler(auth_client, base)
    [na_garagem] = [a for x in d['setores'] for a in x['ambientes'] if a['id'] == garagem]
    assert [p['id'] for p in na_garagem['pontos']] == [pid]
    assert [e['id'] for e in na_garagem['equipamentos']] == [eid]
    # O ponto continua abrindo pelo mesmo QR.
    assert 'Portão' in auth_client.get(f'/q/{qr}').get_data(as_text=True)
