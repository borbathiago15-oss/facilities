"""Os achados do teste 360 de 26/12/2026 — um bloco por item.

P1
1. A etiqueta de um ponto pelo endereço ``/cadastros/qr/ponto/<id>/etiqueta.pdf``
   respondia 404: agora leva ao endereço de sempre
   (``/cadastros/locais/<local>/etiquetas.pdf?ponto=<id>``), para ponto de
   local antigo e de local novo.
2. As telas de estrutura mostram o código da etiqueta e o endereço público do
   QR (para copiar).

Os outros itens (pessoas e locais, quem é avisado, abrir agora, prévia do
relatório, ver como, nova demanda, aviso ao administrador) têm os testes nos
blocos abaixo, cada um com o seu título.
"""
import pytest

from tests import fabrica
from tests.test_centros import montado  # noqa: F401  (fixture: o local novo)
from tests.test_novo_contrato import base  # noqa: F401  (fixture do ``montado``)

CAD = '/api/v1/cadastros'


# ── 1. A etiqueta de um ponto: um endereço só, antigo e novo ──────────────

def _pontos_do_local(c, cid):
    """Os pontos que a tela "Estrutura e QR" do local desenha."""
    d = fabrica.ler(c, f'{CAD}/locais/{cid}')
    return [p for s in d['setores'] for a in s['ambientes'] for p in a['pontos']]


@pytest.fixture()
def local_antigo(app_module):
    """Um local semeado (os de antes do "Novo contrato"), com a estrutura
    cadastrada na tela completa: setor → ambiente → ponto."""
    with app_module.app.app_context():
        return fabrica.estrutura(app_module)


def test_etiqueta_pelo_endereco_do_ponto_abre_o_pdf_no_local_antigo(app_module, auth_client,
                                                                    local_antigo):
    cid, pid = local_antigo['local'], local_antigo['ponto']
    # O endereço que respondia 404: leva ao de sempre, com o ponto escolhido.
    r = auth_client.get(f'/cadastros/qr/ponto/{pid}/etiqueta.pdf')
    assert r.status_code == 302
    assert r.headers['Location'] == f'/cadastros/locais/{cid}/etiquetas.pdf?ponto={pid}'
    r = auth_client.get(r.headers['Location'])
    assert r.status_code == 200 and r.mimetype == 'application/pdf' and r.data[:4] == b'%PDF'
    # E o endereço de sempre continua abrindo direto (um ponto e a folha toda).
    for url in (f'/cadastros/locais/{cid}/etiquetas.pdf?ponto={pid}',
                f'/cadastros/locais/{cid}/etiquetas.pdf'):
        r = auth_client.get(url)
        assert r.status_code == 200 and r.data[:4] == b'%PDF', url


def test_etiqueta_pelo_endereco_do_ponto_abre_o_pdf_no_local_novo(app_module, montado):  # noqa: F811
    """O local criado pelo cadastro novo (cliente › centro de custo › áreas)."""
    c, cid = montado['c'], montado['cid']
    fabrica.enviar(c, f'{CAD}/centros/{cid}/areas', {'areas': 'Banheiro 01\nRecepção'})
    areas = fabrica.ler(c, f'{CAD}/centros/{cid}')['areas']
    assert len(areas) == 2
    for area in areas:
        pid = area['id']
        de_sempre = f'/cadastros/locais/{cid}/etiquetas.pdf?ponto={pid}'
        # A tela entrega o endereço de sempre…
        assert area['etiqueta'] == de_sempre
        r = c.get(de_sempre)
        assert r.status_code == 200 and r.data[:4] == b'%PDF'
        # …e o endereço pelo ponto leva a ele.
        r = c.get(f'/cadastros/qr/ponto/{pid}/etiqueta.pdf')
        assert r.status_code == 302 and r.headers['Location'] == de_sempre
        assert c.get(r.headers['Location']).data[:4] == b'%PDF'


def test_as_telas_entregam_um_endereco_so_para_a_etiqueta(app_module, auth_client, local_antigo):
    """Local antigo: o link "Etiqueta" de cada ponto tem o formato de sempre
    (``etiquetas.pdf?ponto=``) nas três telas de estrutura."""
    antigo = local_antigo['local']
    [ponto] = _pontos_do_local(auth_client, antigo)
    assert ponto['etiqueta'] == f"/cadastros/locais/{antigo}/etiquetas.pdf?ponto={ponto['id']}"
    # A mesma estrutura pela tela de áreas e pelo passo "Estrutura e QR".
    [area] = fabrica.ler(auth_client, f'{CAD}/centros/{antigo}')['areas']
    assert area['etiqueta'] == ponto['etiqueta']
    passo = fabrica.ler(auth_client, f'{CAD}/novo-contrato/{antigo}/estrutura')
    [do_passo] = [p for s in passo['setores'] for a in s['ambientes'] for p in a['pontos']]
    assert do_passo['etiqueta'] == ponto['etiqueta']


def test_local_novo_tem_o_mesmo_endereco_na_tela_completa(app_module, montado):  # noqa: F811
    """O local novo, aberto pela tela completa da estrutura: o mesmo formato
    do local antigo."""
    c, novo = montado['c'], montado['cid']
    fabrica.enviar(c, f'{CAD}/centros/{novo}/areas', {'areas': 'Copa'})
    [p] = _pontos_do_local(c, novo)
    assert p['etiqueta'] == f"/cadastros/locais/{novo}/etiquetas.pdf?ponto={p['id']}"
    assert c.get(p['etiqueta']).data[:4] == b'%PDF'


def test_etiqueta_pelo_endereco_do_ponto_segue_a_regra_de_sempre(app_module, auth_client,
                                                                 local_antigo):
    """Ponto que não existe: 404. Sem login: a tela de entrar. Quem não lê a
    estrutura do local não ganha a etiqueta por este endereço."""
    pid = local_antigo['ponto']
    assert auth_client.get('/cadastros/qr/ponto/999999/etiqueta.pdf').status_code == 404
    anonimo = app_module.app.test_client()
    r = anonimo.get(f'/cadastros/qr/ponto/{pid}/etiqueta.pdf')
    assert r.status_code == 302 and '/login' in r.headers['Location']
    with app_module.app.app_context():
        fabrica.pessoa(app_module, 'enc.etq@trino.com', 'encarregado', locais=['Shopping Centro'])
        fabrica.pessoa(app_module, 'ger.etq@trino.com', 'gerente', locais=['Hospital Norte'])
        fabrica.pessoa(app_module, 'ger.dentro.etq@trino.com', 'gerente',
                       locais=['Shopping Centro'])
    # As mesmas respostas do endereço de sempre, para as mesmas pessoas.
    de_sempre = f"/cadastros/locais/{local_antigo['local']}/etiquetas.pdf?ponto={pid}"
    for email in ('enc.etq@trino.com', 'ger.etq@trino.com'):
        c = fabrica.entrar(app_module, email)
        recusa = c.get(de_sempre).status_code
        assert recusa in (403, 404)
        assert c.get(f'/cadastros/qr/ponto/{pid}/etiqueta.pdf').status_code == recusa
    c = fabrica.entrar(app_module, 'ger.dentro.etq@trino.com')
    r = c.get(f'/cadastros/qr/ponto/{pid}/etiqueta.pdf')
    assert r.status_code == 302 and r.headers['Location'] == de_sempre


def test_endereco_da_etiqueta_nao_vira_tela(app_module):
    """A etiqueta é arquivo: o endereço dela nunca é levado a ``/novo``."""
    from facilities.telas.cadastros import nova
    with app_module.app.test_request_context('/'):
        for url in ('/cadastros/qr/ponto/2/etiqueta.pdf',
                    '/cadastros/locais/1/etiquetas.pdf?ponto=2'):
            assert nova(url) == url


# ── 2. O código da etiqueta e o link público do QR ────────────────────────

def test_estrutura_mostra_o_codigo_da_etiqueta_e_o_link_publico(app_module, auth_client,
                                                                local_antigo):
    cid, codigo = local_antigo['local'], local_antigo['qr']
    [ponto] = _pontos_do_local(auth_client, cid)
    # O código é o do QR (o que sai impresso embaixo dele na etiqueta e que a
    # pessoa digita no aplicativo quando a câmera não abre).
    assert ponto['codigo'] == codigo
    # O link público é o endereço completo que o QR carrega…
    assert ponto['link_publico'].startswith('http')
    assert ponto['link_publico'].endswith(f'/q/{codigo}')
    # …e abre sem login o formulário do público.
    anonimo = app_module.app.test_client()
    caminho = '/' + ponto['link_publico'].split('/', 3)[3]
    r = anonimo.get(caminho)
    assert r.status_code == 200 and 'É aqui?' in r.get_data(as_text=True)
    # As outras duas telas de estrutura entregam os mesmos dois dados.
    [area] = fabrica.ler(auth_client, f'{CAD}/centros/{cid}')['areas']
    assert (area['codigo'], area['link_publico']) == (codigo, ponto['link_publico'])
    passo = fabrica.ler(auth_client, f'{CAD}/novo-contrato/{cid}/estrutura')
    [do_passo] = [p for s in passo['setores'] for a in s['ambientes'] for p in a['pontos']]
    assert (do_passo['codigo'], do_passo['link_publico']) == (codigo, ponto['link_publico'])


# ── 3. Uma pessoa em vários locais, e os vínculos mudam depois ────────────

ADMIN = '/api/v1/admin'
NC = '/api/v1/cadastros/novo-contrato'


def _locais(*nomes):
    return [fabrica.local(n).id for n in nomes]


def _da_lista(c, email):
    [p] = [x for x in fabrica.ler(c, f'{ADMIN}/usuarios')['pessoas'] if x['email'] == email]
    return p


def test_administrador_vincula_a_varios_locais_ao_criar_e_muda_depois(app_module, auth_client):
    """Em Pessoas: a pessoa nasce com vários locais e os vínculos mudam depois."""
    with app_module.app.app_context():
        shopping, hospital, sul = _locais('Shopping Centro', 'Hospital Norte', 'Condomínio Sul')
    email = 't360.varios@trino.com'
    try:
        r = auth_client.post(f'{ADMIN}/usuarios', data={
            'name': 'Vários Locais', 'email': email, 'role': 'supervisor',
            'clients': [str(shopping), str(hospital)]})
        assert r.status_code == 200, r.get_data(as_text=True)[:300]
        p = _da_lista(auth_client, email)
        assert sorted(p['locais']) == sorted([shopping, hospital])
        # A lista diz em quais locais a pessoa está, pelo nome.
        assert p['locais_nomes'] == ['Hospital Norte', 'Shopping Centro']
        # Depois: tira um, põe outro.
        fabrica.enviar(auth_client, f"{ADMIN}/usuarios/{p['id']}", {
            'name': 'Vários Locais', 'email': email, 'role': 'supervisor', 'is_active': '1',
            'clients': [str(hospital), str(sul)]})
        p = _da_lista(auth_client, email)
        assert sorted(p['locais']) == sorted([hospital, sul])
        assert p['locais_nomes'] == ['Condomínio Sul', 'Hospital Norte']
    finally:
        fabrica.CRIADAS.add(email)      # o conftest desliga ao fim do teste


@pytest.fixture()
def equipe_do_gerente(app_module):
    """Um gerente com dois locais na carteira, um encarregado só no primeiro."""
    with app_module.app.app_context():
        ger = fabrica.pessoa(app_module, 't360.ger@trino.com', 'gerente', nome='Gerente T360',
                             locais=['Shopping Centro', 'Hospital Norte'])
        enc = fabrica.pessoa(app_module, 't360.enc@trino.com', 'encarregado',
                             nome='Encarregado T360', locais=['Shopping Centro'])
        shopping, hospital, sul = _locais('Shopping Centro', 'Hospital Norte', 'Condomínio Sul')
    return {'c': fabrica.entrar(app_module, 't360.ger@trino.com'), 'ger': ger, 'enc': enc,
            'shopping': shopping, 'hospital': hospital, 'sul': sul}


def _na_equipe(c, cid, uid):
    [p] = [x for x in fabrica.ler(c, f'{NC}/{cid}/equipe')['equipe'] if x['id'] == uid]
    return p


def test_gestao_muda_os_locais_de_quem_ja_trabalha_no_local(app_module, equipe_do_gerente):
    from app import User, db
    from facilities.core.models import Notification
    e = equipe_do_gerente
    c, enc = e['c'], e['enc']
    p = _na_equipe(c, e['shopping'], enc)
    assert (p['locais'], p['locais_nomes'], p['pode_alterar']) == (
        [e['shopping']], ['Shopping Centro'], True)
    # Passa a ver os dois locais do gerente.
    r = fabrica.enviar(c, f"{NC}/{e['shopping']}/equipe/{enc}/locais",
                       {'locais': [str(e['shopping']), str(e['hospital'])]})
    assert fabrica.frases(r) == [
        'Locais de Encarregado T360 atualizados: Hospital Norte, Shopping Centro.']
    assert r['destino'] == f"/novo/novo-contrato/{e['shopping']}/equipe"
    assert sorted(_na_equipe(c, e['shopping'], enc)['locais']) == sorted(
        [e['shopping'], e['hospital']])
    with app_module.app.app_context():
        # A pessoa fica sabendo que os locais dela mudaram.
        aviso = Notification.query.filter_by(user_id=enc, title='Os seus locais mudaram').one()
        assert 'Gerente T360' in aviso.message and 'Hospital Norte' in aviso.message
    # Sem mudança: diz que já eram estes, sem aviso novo.
    r = fabrica.enviar(c, f"{NC}/{e['shopping']}/equipe/{enc}/locais",
                       {'locais': [str(e['shopping']), str(e['hospital'])]})
    assert fabrica.frases(r) == ['Os locais de Encarregado T360 já eram estes.']
    # Tira um: fica só o Hospital (e some da equipe do Shopping).
    fabrica.enviar(c, f"{NC}/{e['shopping']}/equipe/{enc}/locais", {'locais': [str(e['hospital'])]})
    with app_module.app.app_context():
        assert [x.name for x in db.session.get(User, enc).clients] == ['Hospital Norte']
        assert Notification.query.filter_by(user_id=enc,
                                            title='Os seus locais mudaram').count() == 2


def test_gestao_so_mexe_nos_locais_da_carteira_dela(app_module, equipe_do_gerente):
    from app import User, db
    e = equipe_do_gerente
    c, enc = e['c'], e['enc']
    url = f"{NC}/{e['shopping']}/equipe/{enc}/locais"
    # Local que não é do gerente: recusa, e nada muda.
    r = fabrica.enviar(c, url, {'locais': [str(e['shopping']), str(e['sul'])]}, status=400)
    assert r['error'] == 'Um dos locais escolhidos não está entre os seus.'
    # Sem nenhum local: recusa (quem trabalha por local fica com ao menos um).
    r = fabrica.enviar(c, url, {}, status=400)
    assert 'precisa ficar com ao menos um local' in r['error']
    with app_module.app.app_context():
        u = db.session.get(User, enc)
        assert [x.name for x in u.clients] == ['Shopping Centro']
        # O local que a pessoa tem FORA da carteira do gerente não é tocado.
        u.clients = u.clients + [fabrica.local('Condomínio Sul')]
        db.session.commit()
    fabrica.enviar(c, url, {'locais': [str(e['hospital'])]})
    with app_module.app.app_context():
        assert sorted(x.name for x in db.session.get(User, enc).clients) == [
            'Condomínio Sul', 'Hospital Norte']


def test_quem_altera_os_locais_segue_a_regra_do_convite(app_module, equipe_do_gerente):
    """O coordenador não mexe no gerente; quem é do posto não abre a tela."""
    e = equipe_do_gerente
    with app_module.app.app_context():
        fabrica.pessoa(app_module, 't360.coord@trino.com', 'pleno', nome='Coord T360',
                       locais=['Shopping Centro'])
    coord = fabrica.entrar(app_module, 't360.coord@trino.com')
    # O coordenador vê o gerente na equipe, sem o "alterar"…
    assert _na_equipe(coord, e['shopping'], e['ger'])['pode_alterar'] is False
    # …e o envio direto é recusado.
    r = fabrica.enviar(coord, f"{NC}/{e['shopping']}/equipe/{e['ger']}/locais",
                       {'locais': [str(e['shopping'])]}, status=400)
    assert r['error'].startswith('Você só altera os locais de quem você pode convidar')
    # O encarregado ele altera (é quem ele convida).
    assert _na_equipe(coord, e['shopping'], e['enc'])['pode_alterar'] is True
    # Quem é do posto não abre a tela nem envia.
    posto = fabrica.entrar(app_module, 't360.enc@trino.com')
    assert posto.get(f"/api/v1/cadastros/novo-contrato/{e['shopping']}/equipe").status_code == 403
    assert posto.post(f"{NC}/{e['shopping']}/equipe/{e['enc']}/locais",
                      data={'locais': [str(e['shopping'])]}).status_code == 403
    # Pessoa que não existe: 404.
    assert e['c'].post(f"{NC}/{e['shopping']}/equipe/999999/locais",
                       data={'locais': [str(e['shopping'])]}).status_code == 404


def test_gestao_inclui_no_local_quem_ja_tem_acesso(app_module, equipe_do_gerente):
    """O convite recusa o e-mail que já existe; agora a gestão inclui a pessoa
    no local sem depender do administrador."""
    from app import User, db
    e = equipe_do_gerente
    c = e['c']
    with app_module.app.app_context():
        tec = fabrica.pessoa(app_module, 't360.tec@trino.com', 'tecnico', nome='Técnico T360',
                             locais=['Condomínio Sul'])
        fabrica.pessoa(app_module, 't360.dir@trino.com', 'visualizador', nome='Diretora T360')
    url = f"{NC}/{e['hospital']}/equipe/incluir"
    # O convite para o e-mail que já existe aponta o caminho.
    r = fabrica.enviar(c, f"{NC}/{e['hospital']}/equipe", {
        'nome': 'Técnico T360', 'email': 't360.tec@trino.com', 'role': 'tecnico',
        'locais': [str(e['hospital'])]}, status=400)
    assert 'Incluir quem já tem acesso' in r['error']
    r = fabrica.enviar(c, url, {'email': 'T360.Tec@trino.com '})
    assert fabrica.frases(r) == [
        'Técnico T360 agora também vê Hospital Norte e recebe os avisos deste local. '
        'Não precisa de convite: ela continua entrando com a senha dela.']
    with app_module.app.app_context():
        assert sorted(x.name for x in db.session.get(User, tec).clients) == [
            'Condomínio Sul', 'Hospital Norte']
    assert fabrica.frases(fabrica.enviar(c, url, {'email': 't360.tec@trino.com'})) == [
        'Técnico T360 já tinha este local.']
    # Quem não existe, e o perfil que não é por local marcado.
    r = fabrica.enviar(c, url, {'email': 'ninguem.t360@trino.com'}, status=400)
    assert r['error'].startswith('Não há ninguém com este e-mail no sistema.')
    r = fabrica.enviar(c, url, {'email': 't360.dir@trino.com'}, status=400)
    assert 'são alterados pelo administrador' in r['error']


# ── 3 (chamado). Antes de salvar, quem será avisado ───────────────────────
# ── 8. Ninguém avisado: o administrador recebe o alerta ───────────────────

CH = '/api/v1/chamados'


def _avisos_do_chamado(app_module, numero_ou_id):
    """{nome de quem recebeu: tipo do aviso} dos avisos que apontam para o chamado."""
    from app import User, db
    from facilities.core.models import Notification
    with app_module.app.app_context():
        avisos = Notification.query.filter_by(link=f'/chamados/{numero_ou_id}').all()
        return {db.session.get(User, n.user_id).name: n.notification_type for n in avisos}


def _id_do_chamado(resposta):
    import re
    return int(re.fullmatch(r'/novo/chamados/(\d+)', resposta['destino']).group(1))


@pytest.fixture()
def posto_com_gestao(app_module):
    """Shopping Centro: um gerente e um supervisor ligados, e o encarregado
    que abre o chamado."""
    with app_module.app.app_context():
        fabrica.pessoa(app_module, 't360.ch.ger@trino.com', 'gerente', nome='Gerente Avisado',
                       locais=['Shopping Centro'])
        fabrica.pessoa(app_module, 't360.ch.sup@trino.com', 'supervisor',
                       nome='Supervisora Avisada', locais=['Shopping Centro'])
        fabrica.pessoa(app_module, 't360.ch.enc@trino.com', 'encarregado', nome='Encarregado',
                       locais=['Shopping Centro', 'Condomínio Sul'])
        # Do outro local: não é avisado do Shopping.
        fabrica.pessoa(app_module, 't360.ch.fora@trino.com', 'gerente', nome='Gerente de Fora',
                       locais=['Hospital Norte'])
        shopping, hospital, sul = _locais('Shopping Centro', 'Hospital Norte', 'Condomínio Sul')
    return {'c': fabrica.entrar(app_module, 't360.ch.enc@trino.com'), 'shopping': shopping,
            'hospital': hospital, 'sul': sul}


def test_antes_de_salvar_a_tela_diz_quem_sera_avisado_e_o_aviso_cumpre(app_module,
                                                                      posto_com_gestao):
    c, shopping = posto_com_gestao['c'], posto_com_gestao['shopping']
    d = fabrica.ler(c, f'{CH}/avisados?client_id={shopping}')
    nomes = {p['nome']: p['perfil'] for p in d['pessoas']}
    # Quem está ligado ao local, com o perfil; quem é de outro local, não.
    assert nomes['Gerente Avisado'] == 'Gerente'
    assert nomes['Supervisora Avisada'] == 'Supervisor'
    assert 'Gerente de Fora' not in nomes and 'Encarregado' not in nomes
    assert (d['client_id'], d['so_voce']) == (shopping, False)
    # A lista vem em ordem de nome.
    assert [p['nome'] for p in d['pessoas']] == sorted(nomes, key=str.lower)
    # O formulário aberto já com o contrato escolhido traz a mesma lista.
    novo = fabrica.ler(c, f'{CH}/novo?client_id={shopping}')
    assert novo['avisados'] == d
    # Sem contrato escolhido (a pessoa tem dois), a tela pede ao escolher.
    assert fabrica.ler(c, f'{CH}/novo')['avisados'] is None
    # O que a tela prometeu é o que o aviso faz: as MESMAS pessoas.
    r = fabrica.enviar(c, f'{CH}/', {'client_id': shopping, 'titulo': 'Vazamento na copa',
                                     'prioridade': 'media', 'categoria': 'outro'})
    assert 'Os gestores do contrato foram avisados.' in ' '.join(fabrica.frases(r))
    avisos = _avisos_do_chamado(app_module, _id_do_chamado(r))
    assert set(avisos) == set(nomes)
    assert set(avisos.values()) == {'chamado'}


def test_quem_sera_avisado_so_abre_para_quem_abre_chamado_no_local(app_module, posto_com_gestao):
    c = posto_com_gestao['c']
    # Local fora da carteira, local que não existe e sem local: 404.
    for busca in (f"?client_id={posto_com_gestao['hospital']}", '?client_id=999999', ''):
        assert c.get(f'{CH}/avisados{busca}').status_code == 404, busca
    assert app_module.app.test_client().get(
        f"{CH}/avisados?client_id={posto_com_gestao['shopping']}").status_code == 401


def test_sem_ninguem_para_avisar_a_tela_avisa_antes_e_o_administrador_e_alertado(
        app_module, posto_com_gestao):
    """O Condomínio Sul não tem gestor nem supervisor: a tela diz ANTES de
    salvar que ninguém será avisado, e depois o administrador recebe o alerta."""
    c, sul = posto_com_gestao['c'], posto_com_gestao['sul']
    d = fabrica.ler(c, f'{CH}/avisados?client_id={sul}')
    assert d == {'client_id': sul, 'pessoas': [], 'so_voce': False}
    r = fabrica.enviar(c, f'{CH}/', {'client_id': sul, 'titulo': 'Portão não fecha',
                                     'prioridade': 'alta', 'categoria': 'outro'})
    [recado] = r['recados']
    assert recado['tipo'] == 'warning' and 'ninguém foi avisado' in recado['texto']
    assert 'O administrador recebeu um aviso' in recado['texto']
    chamado = _id_do_chamado(r)
    avisos = _avisos_do_chamado(app_module, chamado)
    # Só administradores recebem, e todos com o aviso próprio deste caso.
    assert avisos['Administrador'] == 'chamado_sem_aviso'
    assert set(avisos.values()) == {'chamado_sem_aviso'}
    # O alerta está no sino do administrador, diz o local e leva ao chamado.
    from facilities.core.models import Notification
    with app_module.app.app_context():
        n = Notification.query.filter_by(link=f'/chamados/{chamado}').first()
        assert n.title.endswith('Aberto sem ninguém avisado') and n.status == 'unread'
        assert 'Condomínio Sul' in n.message and 'Portão não fecha' in n.message
    adm = fabrica.entrar(app_module, 'admin@grupotrino.com.br', 'test-admin-pass')
    assert fabrica.ler(adm, '/api/v1/eu')['avisos_nao_lidos'] >= 1
    assert adm.get(f'/api/v1/chamados/{chamado}').status_code == 200


def test_quando_so_quem_abre_cuida_do_local_nao_ha_alerta(app_module, posto_com_gestao):
    """O gerente é a única gestão do Condomínio Sul e abre o chamado ele
    mesmo: "ninguém além de você" — não é chamado perdido, sem alerta."""
    sul = posto_com_gestao['sul']
    with app_module.app.app_context():
        fabrica.pessoa(app_module, 't360.ch.so@trino.com', 'gerente', nome='Gerente Sozinho',
                       locais=['Condomínio Sul'])
    c = fabrica.entrar(app_module, 't360.ch.so@trino.com')
    assert fabrica.ler(c, f'{CH}/avisados?client_id={sul}') == {
        'client_id': sul, 'pessoas': [], 'so_voce': True}
    # Um contrato só: a lista já vem com o formulário.
    assert fabrica.ler(c, f'{CH}/novo')['avisados']['so_voce'] is True
    r = fabrica.enviar(c, f'{CH}/', {'client_id': sul, 'titulo': 'Trocar lâmpada do hall',
                                     'prioridade': 'baixa', 'categoria': 'eletrica'})
    [recado] = r['recados']
    assert recado['tipo'] == 'success' and 'Ninguém mais foi avisado' in recado['texto']
    assert _avisos_do_chamado(app_module, _id_do_chamado(r)) == {}
    # E o encarregado do mesmo local agora tem a quem avisar.
    outro = posto_com_gestao['c']
    assert [p['nome'] for p in fabrica.ler(outro, f'{CH}/avisados?client_id={sul}')['pessoas']] \
        == ['Gerente Sozinho']


def test_administrador_que_abre_nao_alerta_a_si_mesmo(app_module, auth_client, posto_com_gestao):
    """O administrador abre chamado num local sem gestão: a tela já disse a
    ele; o alerta vai aos OUTROS administradores."""
    sul = posto_com_gestao['sul']
    with app_module.app.app_context():
        fabrica.pessoa(app_module, 't360.ch.adm2@trino.com', 'master', nome='Outra Administradora')
    assert fabrica.ler(auth_client, f'{CH}/avisados?client_id={sul}')['pessoas'] == []
    r = fabrica.enviar(auth_client, f'{CH}/', {'client_id': sul, 'titulo': 'Infiltração',
                                               'prioridade': 'media', 'categoria': 'outro'})
    avisos = _avisos_do_chamado(app_module, _id_do_chamado(r))
    assert avisos['Outra Administradora'] == 'chamado_sem_aviso'
    assert 'Administrador' not in avisos
    assert set(avisos.values()) == {'chamado_sem_aviso'}
