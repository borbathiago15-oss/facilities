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

from facilities import tempo
from tests import fabrica
from tests.test_centros import montado  # noqa: F401  (fixture: o local novo)
from tests.test_novo_contrato import base  # noqa: F401  (fixture do ``montado``)
# O Shopping Centro com um setembro de 2026 cheio (rotinas, chamado, fotos).
from tests.test_relatorio_cliente import cena as cena_do_relatorio  # noqa: F401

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
        'Operações de Encarregado T360 atualizadas: Hospital Norte, Shopping Centro.']
    assert r['destino'] == f"/novo/novo-contrato/{e['shopping']}/equipe"
    assert sorted(_na_equipe(c, e['shopping'], enc)['locais']) == sorted(
        [e['shopping'], e['hospital']])
    with app_module.app.app_context():
        # A pessoa fica sabendo que os locais dela mudaram.
        aviso = Notification.query.filter_by(user_id=enc, title='As suas operações mudaram').one()
        assert 'Gerente T360' in aviso.message and 'Hospital Norte' in aviso.message
    # Sem mudança: diz que já eram estes, sem aviso novo.
    r = fabrica.enviar(c, f"{NC}/{e['shopping']}/equipe/{enc}/locais",
                       {'locais': [str(e['shopping']), str(e['hospital'])]})
    assert fabrica.frases(r) == ['As operações de Encarregado T360 já eram estas.']
    # Tira um: fica só o Hospital (e some da equipe do Shopping).
    fabrica.enviar(c, f"{NC}/{e['shopping']}/equipe/{enc}/locais", {'locais': [str(e['hospital'])]})
    with app_module.app.app_context():
        assert [x.name for x in db.session.get(User, enc).clients] == ['Hospital Norte']
        assert Notification.query.filter_by(user_id=enc,
                                            title='As suas operações mudaram').count() == 2


def test_gestao_so_mexe_nos_locais_da_carteira_dela(app_module, equipe_do_gerente):
    from app import User, db
    e = equipe_do_gerente
    c, enc = e['c'], e['enc']
    url = f"{NC}/{e['shopping']}/equipe/{enc}/locais"
    # Local que não é do gerente: recusa, e nada muda.
    r = fabrica.enviar(c, url, {'locais': [str(e['shopping']), str(e['sul'])]}, status=400)
    assert r['error'] == 'Uma das operações escolhidas não está entre as suas.'
    # Sem nenhum local: recusa (quem trabalha por local fica com ao menos um).
    r = fabrica.enviar(c, url, {}, status=400)
    assert 'precisa ficar com ao menos uma operação' in r['error']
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
    assert r['error'].startswith('Você só altera as operações de quem você pode convidar')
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
        'Técnico T360 agora também vê Hospital Norte e recebe os avisos desta operação. '
        'Não precisa de convite: ela continua entrando com a senha dela.']
    with app_module.app.app_context():
        assert sorted(x.name for x in db.session.get(User, tec).clients) == [
            'Condomínio Sul', 'Hospital Norte']
    assert fabrica.frases(fabrica.enviar(c, url, {'email': 't360.tec@trino.com'})) == [
        'Técnico T360 já tinha esta operação.']
    # Quem não existe, e o perfil que não é por local marcado.
    r = fabrica.enviar(c, url, {'email': 'ninguem.t360@trino.com'}, status=400)
    assert r['error'].startswith('Não há ninguém com este e-mail no sistema.')
    r = fabrica.enviar(c, url, {'email': 't360.dir@trino.com'}, status=400)
    assert 'são alteradas pelo administrador' in r['error']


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
    assert 'A gestão da operação foi avisada.' in ' '.join(fabrica.frases(r))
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
    assert (d['client_id'], d['pessoas'], d['so_voce']) == (sul, [], False)
    # O encarregado que abre é o próprio responsável automático.
    assert d['responsavel']['e_voce'] is True
    r = fabrica.enviar(c, f'{CH}/', {'client_id': sul, 'titulo': 'Portão não fecha',
                                     'prioridade': 'alta', 'categoria': 'outro'})
    [recado] = r['recados']
    assert recado['tipo'] == 'warning' and 'Ninguém da gestão foi avisado' in recado['texto']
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
    d = fabrica.ler(c, f'{CH}/avisados?client_id={sul}')
    assert (d['client_id'], d['pessoas'], d['so_voce']) == (sul, [], True)
    # Um contrato só: a lista já vem com o formulário.
    assert fabrica.ler(c, f'{CH}/novo')['avisados']['so_voce'] is True
    r = fabrica.enviar(c, f'{CH}/', {'client_id': sul, 'titulo': 'Trocar lâmpada do hall',
                                     'prioridade': 'baixa', 'categoria': 'eletrica'})
    [recado] = r['recados']
    # O chamado nasce com o encarregado do local, que recebe o aviso dele; o
    # gerente que abriu é a gestão: nenhum alerta ao administrador.
    assert recado['tipo'] == 'success' and 'que já recebeu o aviso' in recado['texto']
    assert _avisos_do_chamado(app_module, _id_do_chamado(r)) == {'Encarregado': 'chamado'}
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
    # O encarregado (responsável automático) recebe o dele; gestão não há.
    assert avisos.pop('Encarregado') == 'chamado'
    assert set(avisos.values()) == {'chamado_sem_aviso'}


# ── 4. Quando a preventiva e a visita abrem, e o "Abrir agora" ────────────

@pytest.fixture()
def cena_da_abertura(app_module):
    """Shopping Centro com estrutura, um checklist publicado, o técnico, a
    coordenação (monta), a supervisora (supervisiona) e a diretoria (consulta)."""
    from app import db
    from facilities.rotas import servico as rotas
    with app_module.app.app_context():
        ids = fabrica.estrutura(app_module)
        loc = fabrica.local()
        ids['tec'] = fabrica.pessoa(app_module, 't360.ab.tec@trino.com', 'tecnico',
                                    locais=['Shopping Centro'], nome='Caio Técnico')
        ids['coord'] = fabrica.pessoa(app_module, 't360.ab.coord@trino.com', 'pleno',
                                      locais=['Shopping Centro'], nome='Coordenação')
        ids['sup'] = fabrica.pessoa(app_module, 't360.ab.sup@trino.com', 'supervisor',
                                    locais=['Shopping Centro'], nome='Sueli Supervisora')
        fabrica.pessoa(app_module, 't360.ab.dir@trino.com', 'visualizador', nome='Diretoria')
        fabrica.pessoa(app_module, 't360.ab.enc@trino.com', 'encarregado',
                       locais=['Shopping Centro'])
        m = rotas.criar_modelo(loc.id, {'nome': 'Limpeza do filtro'}, None)
        rotas.publicar(m, rotas.normalizar_itens([
            {'texto': 'Filtro lavado?', 'tipo': 'sim_nao', 'obrigatorio': True,
             'problema_se': 'nao'}]), {}, None)
        db.session.commit()
        ids['modelo'] = m.id
    return ids


def _daqui_a(dias):
    from datetime import timedelta
    from facilities import tempo
    return tempo.hoje() + timedelta(days=dias)


def _novo_plano(c, cena, proxima, antecedencia='2', responsavel=True):
    """Cadastra o plano pela tela e devolve o que a tela mostra dele."""
    cid = cena['local']
    fabrica.enviar(c, f'/api/v1/preventiva/locais/{cid}', {
        'nome': 'Filtro do secador', 'ponto_id': cena['ponto'], 'modelo_id': cena['modelo'],
        'intervalo_dias': '30', 'antecedencia_dias': antecedencia,
        'proxima_em': proxima.isoformat(), 'prioridade': 'media',
        'responsavel_id': cena['tec'] if responsavel else ''})
    return _plano_na_tela(c, cid)


def _plano_na_tela(c, cid):
    [p] = fabrica.ler(c, f'/api/v1/preventiva/locais/{cid}')['planos']
    return p


def test_preventiva_diz_o_dia_em_que_abre_e_a_situacao_da_rotina(app_module, cena_da_abertura):
    from datetime import datetime, timedelta
    from app import db
    from facilities.rotas.models import AgendadorExecucao
    cid = cena_da_abertura['local']
    c = fabrica.entrar(app_module, 't360.ab.coord@trino.com')
    p = _novo_plano(c, cena_da_abertura, _daqui_a(10))
    # Abre no vencimento menos a antecedência; hoje ainda não.
    assert p['abre_em'] == _daqui_a(8).strftime('%d/%m/%Y')
    assert (p['abre'], p['ordem_aberta'], p['pode_abrir_agora']) == ('depois', None, True)
    d = fabrica.ler(c, f'/api/v1/preventiva/locais/{cid}')
    assert d['pode_abrir'] is True
    # A rotina nunca passou neste banco: a tela avisa que está parada.
    # (Teste 360-2: a situação ganhou quem chamou, o erro e o "Rodar agora".)
    assert {k: d['rotina'][k] for k in ('a_cada_min', 'parada', 'ultima')} == {
        'a_cada_min': 5, 'parada': True, 'ultima': None}
    assert (d['rotina']['origem'], d['rotina']['ok'], d['rotina']['erro']) == (None, None, None)
    assert d['rotina']['pode_rodar'] is True and d['rotina']['rodar'] == '/api/v1/rotina/rodar'
    with app_module.app.app_context():
        agora = datetime.utcnow()
        db.session.add(AgendadorExecucao(iniciada_em=agora - timedelta(minutes=3),
                                         concluida_em=agora - timedelta(minutes=3), ok=True))
        db.session.commit()
    try:
        r = fabrica.ler(c, f'/api/v1/preventiva/locais/{cid}')['rotina']
        assert r['parada'] is False and ' às ' in r['ultima']
        # A mesma informação na tela das visitas.
        assert fabrica.ler(c, f'/api/v1/visitas/locais/{cid}')['rotina'] == r
        with app_module.app.app_context():
            reg = AgendadorExecucao.query.one()
            reg.concluida_em = datetime.utcnow() - timedelta(hours=2)
            db.session.commit()
        # Mais de meia hora sem passar: parada, com a hora da última.
        r = fabrica.ler(c, f'/api/v1/preventiva/locais/{cid}')['rotina']
        assert r['parada'] is True and r['ultima']
    finally:
        with app_module.app.app_context():
            AgendadorExecucao.query.delete()
            db.session.commit()
    # Com a data de hoje (antecedência zero): abre na próxima passada.
    fabrica.enviar(c, f"/api/v1/preventiva/{p['id']}", {
        'nome': 'Filtro do secador', 'ponto_id': cena_da_abertura['ponto'],
        'modelo_id': cena_da_abertura['modelo'], 'intervalo_dias': '30',
        'antecedencia_dias': '0', 'proxima_em': _daqui_a(0).isoformat(), 'prioridade': 'media'})
    assert _plano_na_tela(c, cid)['abre'] == 'hoje'


def test_abrir_agora_abre_a_ordem_avisa_e_nao_duplica(app_module, cena_da_abertura):
    from app import db
    from facilities.chamados.models import Chamado, ChamadoEvento
    from facilities.core.models import Notification
    from facilities.preventiva.models import PlanoPreventivo, PreventivaOrdem
    cid, tec = cena_da_abertura['local'], cena_da_abertura['tec']
    c = fabrica.entrar(app_module, 't360.ab.coord@trino.com')
    venc = _daqui_a(10)
    p = _novo_plano(c, cena_da_abertura, venc)
    r = fabrica.enviar(c, f"/api/v1/preventiva/{p['id']}/abrir-agora", {})
    [recado] = r['recados']
    assert recado['tipo'] == 'success'
    assert f"com vencimento em {venc.strftime('%d/%m/%Y')}" in recado['texto']
    assert 'Aviso enviado a: Caio Técnico.' in recado['texto']
    assert 'A rotina automática continua igual' in recado['texto']
    assert r['destino'] == f'/novo/preventiva/locais/{cid}'
    with app_module.app.app_context():
        [ciclo] = PreventivaOrdem.query.filter_by(plano_id=p['id']).all()
        ch = db.session.get(Chamado, ciclo.chamado_id)
        assert (ciclo.vencimento, ch.responsavel_id, ch.origem) == (venc, tec, 'preventiva')
        # O vencimento do plano NÃO anda: a rotina é quem agenda o próximo.
        assert db.session.get(PlanoPreventivo, p['id']).proxima_em == venc
        # O técnico recebeu o aviso, e a trilha diz quem abriu e como.
        assert Notification.query.filter_by(user_id=tec, link=f'/chamados/{ch.id}').count() == 1
        ev = ChamadoEvento.query.filter_by(chamado_id=ch.id, tipo='aberto').one()
        assert ev.created_by == cena_da_abertura['coord'] and 'Abrir agora' in ev.texto
        numero = ch.numero
    # A tela mostra a ordem aberta e tira o botão.
    p = _plano_na_tela(c, cid)
    assert (p['abre'], p['pode_abrir_agora']) == ('aberta', False)
    assert p['ordem_aberta']['numero'] == numero
    # Clicar de novo não duplica: diz qual é a ordem.
    r = fabrica.enviar(c, f"/api/v1/preventiva/{p['id']}/abrir-agora", {})
    [recado] = r['recados']
    assert recado['tipo'] == 'info' and numero in recado['texto']
    with app_module.app.app_context():
        assert PreventivaOrdem.query.filter_by(plano_id=p['id']).count() == 1
        assert Notification.query.filter_by(user_id=tec).count() == 1


def test_abrir_agora_nao_quebra_a_rotina(app_module, cena_da_abertura):
    """Na data, a rotina encontra a ordem já aberta, não abre outra e só
    agenda o ciclo seguinte; o ciclo seguinte abre normalmente."""
    from datetime import time, timedelta
    from app import db
    from facilities import tempo
    from facilities.preventiva import servico
    from facilities.preventiva.models import PlanoPreventivo, PreventivaOrdem
    c = fabrica.entrar(app_module, 't360.ab.coord@trino.com')
    venc = _daqui_a(10)
    p = _novo_plano(c, cena_da_abertura, venc)
    fabrica.enviar(c, f"/api/v1/preventiva/{p['id']}/abrir-agora", {})
    with app_module.app.app_context():
        # Antes do dia de abrir: a rotina não mexe em nada.
        assert servico.gerar_ordens(_daqui_a(1), tempo.para_utc(_daqui_a(1), time(8, 0))) == 0
        assert db.session.get(PlanoPreventivo, p['id']).proxima_em == venc
        # No dia de abrir (vencimento − 2): nenhuma ordem nova; o plano anda.
        dia = venc - timedelta(days=2)
        assert servico.gerar_ordens(dia, tempo.para_utc(dia, time(0, 5))) == 0
        plano = db.session.get(PlanoPreventivo, p['id'])
        assert plano.proxima_em == venc + timedelta(days=30)
        assert PreventivaOrdem.query.filter_by(plano_id=plano.id).count() == 1
        # O ciclo seguinte abre sozinho, na data dele.
        dia = plano.proxima_em - timedelta(days=2)
        assert servico.gerar_ordens(dia, tempo.para_utc(dia, time(0, 5))) == 1
        assert sorted(o.vencimento for o in PreventivaOrdem.query.filter_by(
            plano_id=plano.id)) == [venc, venc + timedelta(days=30)]
        db.session.commit()


def test_abrir_agora_e_da_gestao_e_da_supervisao(app_module, cena_da_abertura):
    from app import db
    from facilities.preventiva.models import PlanoPreventivo, PreventivaOrdem
    cid = cena_da_abertura['local']
    coord = fabrica.entrar(app_module, 't360.ab.coord@trino.com')
    p = _novo_plano(coord, cena_da_abertura, _daqui_a(10))
    url = f"/api/v1/preventiva/{p['id']}/abrir-agora"
    # A Diretoria consulta, sem o botão; o posto nem abre a tela.
    diretoria = fabrica.entrar(app_module, 't360.ab.dir@trino.com')
    d = fabrica.ler(diretoria, f'/api/v1/preventiva/locais/{cid}')
    assert d['pode_abrir'] is False and d['planos'][0]['pode_abrir_agora'] is False
    assert diretoria.post(url).status_code == 403
    assert fabrica.entrar(app_module, 't360.ab.enc@trino.com').post(url).status_code == 403
    assert app_module.app.test_client().post(url).status_code == 401
    # Plano que não existe: 404. Plano desativado: a regra recusa, sem abrir.
    assert coord.post('/api/v1/preventiva/999999/abrir-agora').status_code == 404
    with app_module.app.app_context():
        db.session.get(PlanoPreventivo, p['id']).is_active = False
        db.session.commit()
    r = fabrica.enviar(coord, url, {}, status=400)
    assert r['error'].startswith('Este plano está desativado')
    with app_module.app.app_context():
        assert PreventivaOrdem.query.filter_by(plano_id=p['id']).count() == 0
        db.session.get(PlanoPreventivo, p['id']).is_active = True
        db.session.commit()
    # A supervisora vê o botão e abre.
    sup = fabrica.entrar(app_module, 't360.ab.sup@trino.com')
    assert _plano_na_tela(sup, cid)['pode_abrir_agora'] is True
    assert fabrica.enviar(sup, url, {})['recados'][0]['tipo'] == 'success'


def test_abrir_agora_sem_ninguem_para_avisar_diz_e_alerta_o_administrador(app_module,
                                                                          cena_da_abertura):
    """Plano sem responsável num local sem gestor ativo: a ordem abre, a tela
    diz que ninguém foi avisado e o administrador recebe o alerta (item 8)."""
    from app import User, db
    from facilities.core.models import Notification
    coord = fabrica.entrar(app_module, 't360.ab.coord@trino.com')
    p = _novo_plano(coord, cena_da_abertura, _daqui_a(10), responsavel=False)
    adm = fabrica.entrar(app_module, 'admin@grupotrino.com.br', 'test-admin-pass')
    with app_module.app.app_context():
        # Não sobra gestor para avisar. Na suíte inteira, o banco é um só e
        # ficam gestores de outros arquivos ligados ao local semeado: para
        # este teste, todos (menos o administrador) ficam inativos — e voltam
        # ao final.
        desligados = [u.id for u in User.query.filter(User.is_active.is_(True),
                                                      User.role != 'master')]
        User.query.filter(User.id.in_(desligados)).update({'is_active': False},
                                                          synchronize_session=False)
        db.session.commit()
    try:
        r = fabrica.enviar(adm, f"/api/v1/preventiva/{p['id']}/abrir-agora", {})
    finally:
        with app_module.app.app_context():
            User.query.filter(User.id.in_(desligados)).update({'is_active': True},
                                                              synchronize_session=False)
            db.session.commit()
    assert 'Ninguém foi avisado' in r['recados'][0]['texto']
    assert 'O administrador recebeu um alerta.' in r['recados'][0]['texto']
    with app_module.app.app_context():
        assert Notification.query.filter_by(notification_type='chamado_sem_aviso').count() >= 1


def _nova_programacao(c, cena, proxima, supervisor=True):
    cid = cena['local']
    fabrica.enviar(c, f'/api/v1/visitas/locais/{cid}', {
        'nome': 'Visita semanal', 'modelo_id': cena['modelo'], 'intervalo_dias': '7',
        'proxima_em': proxima.isoformat(),
        'supervisor_id': cena['sup'] if supervisor else ''})
    [p] = fabrica.ler(c, f'/api/v1/visitas/locais/{cid}')['programadas']
    return p


def test_visita_diz_quando_abre_e_o_abrir_agora_nao_quebra_a_rotina(app_module,
                                                                   cena_da_abertura):
    from datetime import time, timedelta
    from app import db
    from facilities import tempo
    from facilities.core.models import Notification
    from facilities.visitas import servico
    from facilities.visitas.models import Visita, VisitaProgramada
    cid, sup = cena_da_abertura['local'], cena_da_abertura['sup']
    c = fabrica.entrar(app_module, 't360.ab.coord@trino.com')
    # Com a data de hoje: abre na próxima passada da rotina.
    p = _nova_programacao(c, cena_da_abertura, _daqui_a(0))
    assert (p['abre'], p['visita_aberta'], p['pode_abrir_agora']) == ('hoje', None, True)
    data = _daqui_a(5)
    fabrica.enviar(c, f"/api/v1/visitas/programadas/{p['id']}", {
        'nome': 'Visita semanal', 'modelo_id': cena_da_abertura['modelo'],
        'intervalo_dias': '7', 'proxima_em': data.isoformat(), 'supervisor_id': sup})
    [p] = fabrica.ler(c, f'/api/v1/visitas/locais/{cid}')['programadas']
    assert p['abre'] == 'depois'
    # Abrir agora: a visita nasce, a supervisora é avisada, a data não anda.
    r = fabrica.enviar(c, f"/api/v1/visitas/programadas/{p['id']}/abrir-agora", {})
    [recado] = r['recados']
    assert recado['tipo'] == 'success'
    assert f"para fazer até {data.strftime('%d/%m/%Y')}" in recado['texto']
    assert 'Aviso enviado a: Sueli Supervisora.' in recado['texto']
    assert r['destino'] == f'/novo/visitas/locais/{cid}'
    with app_module.app.app_context():
        [v] = Visita.query.filter_by(programada_id=p['id']).all()
        assert (v.vencimento, v.status, v.supervisor_id) == (data, 'prevista', sup)
        assert db.session.get(VisitaProgramada, p['id']).proxima_em == data
        assert Notification.query.filter_by(user_id=sup, notification_type='visita').count() == 1
        vid = v.id
    # A tela mostra que já abriu, sem o botão; e a visita está na lista do aplicativo.
    d = fabrica.ler(c, f'/api/v1/visitas/locais/{cid}')
    [p] = d['programadas']
    assert (p['abre'], p['pode_abrir_agora']) == ('aberta', False)
    assert p['visita_aberta']['url'].endswith(f'/visitas/{vid}')
    assert [x['id'] for x in d['recentes']] == [vid]
    da_sup = fabrica.entrar(app_module, 't360.ab.sup@trino.com')
    assert [x['id'] for x in fabrica.ler(da_sup, '/api/v1/campo/visitas')['visitas']] == [vid]
    # De novo: não duplica.
    r = fabrica.enviar(c, f"/api/v1/visitas/programadas/{p['id']}/abrir-agora", {})
    assert r['recados'][0]['tipo'] == 'info' and 'já foi aberta' in r['recados'][0]['texto']
    with app_module.app.app_context():
        assert Visita.query.filter_by(programada_id=p['id']).count() == 1
        # Na data, a rotina não abre outra e agenda a seguinte; a seguinte abre.
        assert servico.gerar_visitas(data, tempo.para_utc(data, time(0, 5))) == 0
        prog = db.session.get(VisitaProgramada, p['id'])
        assert prog.proxima_em == data + timedelta(days=7)
        assert servico.gerar_visitas(prog.proxima_em,
                                     tempo.para_utc(prog.proxima_em, time(0, 5))) == 1
        assert Visita.query.filter_by(programada_id=prog.id).count() == 2
        db.session.commit()


def test_abrir_a_visita_agora_e_da_gestao_e_da_supervisao(app_module, cena_da_abertura):
    from app import db
    from facilities.visitas.models import Visita, VisitaProgramada
    cid = cena_da_abertura['local']
    coord = fabrica.entrar(app_module, 't360.ab.coord@trino.com')
    p = _nova_programacao(coord, cena_da_abertura, _daqui_a(5), supervisor=False)
    url = f"/api/v1/visitas/programadas/{p['id']}/abrir-agora"
    diretoria = fabrica.entrar(app_module, 't360.ab.dir@trino.com')
    d = fabrica.ler(diretoria, f'/api/v1/visitas/locais/{cid}')
    assert d['pode_abrir'] is False and d['programadas'][0]['pode_abrir_agora'] is False
    assert diretoria.post(url).status_code == 403
    assert fabrica.entrar(app_module, 't360.ab.enc@trino.com').post(url).status_code == 403
    assert coord.post('/api/v1/visitas/programadas/999999/abrir-agora').status_code == 404
    with app_module.app.app_context():
        db.session.get(VisitaProgramada, p['id']).is_active = False
        db.session.commit()
    r = fabrica.enviar(coord, url, {}, status=400)
    assert r['error'].startswith('Esta programação está desativada')
    with app_module.app.app_context():
        assert Visita.query.filter_by(programada_id=p['id']).count() == 0
        db.session.get(VisitaProgramada, p['id']).is_active = True
        db.session.commit()
    # Sem supervisor escolhido: o aviso vai aos supervisores do local.
    sup = fabrica.entrar(app_module, 't360.ab.sup@trino.com')
    r = fabrica.enviar(sup, url, {})
    assert 'Aviso enviado a: Sueli Supervisora.' in r['recados'][0]['texto']


# ── 5. A prévia do relatório como o cliente vê (não libera nada) ──────────

def _relatorio_gravado(app_module, cid, mes):
    """O registro do relatório do mês no banco (``None`` = nunca mexido)."""
    from datetime import date
    from facilities.relatorios import cliente as rel
    ano, m = (int(x) for x in mes.split('-'))
    with app_module.app.app_context():
        r = rel.relatorio_do_mes(cid, date(ano, m, 1))
        return None if r is None else (r.liberado_em, r.recado, r.congelado_json)


def test_previa_mostra_como_o_cliente_veria_e_nao_libera_nada(app_module, cena_do_relatorio):  # noqa: F811
    cid = cena_do_relatorio['local']
    coord = fabrica.entrar(app_module, 'coord.rel@trino.com')
    url = f'/relatorios/cliente/{cid}/2026-09'
    api = '/api/v1' + url
    gestao = fabrica.ler(coord, api)
    # A tela do relatório leva à prévia.
    assert gestao['links']['previa'] == f'/novo{url}/previa'
    assert coord.get(f'/novo{url}/previa').status_code == 200
    d = fabrica.ler(coord, api + '/previa')
    assert d['previa'] == {'versao': 'atual', 'liberado': False, 'liberado_em': None,
                           'mes_fechado': True, 'pode_gerir': True}
    # O mesmo corpo que a gestão confere — e só o que o portal entrega: nada
    # de escolher fotos, do "mudou" ou de liberar.
    assert d['corpo'] == gestao['corpo']
    assert set(d) == {'local', 'cliente', 'mes', 'nome_do_mes', 'recado', 'corpo', 'previa',
                      'links'}
    assert d['links']['relatorio'] == '/novo' + url
    assert d['links']['pdf'] == url + '/arquivo.pdf'
    # Abrir a prévia (a página, os dados, as duas versões) não grava nada.
    for versao in ('', '?versao=atual', '?versao=liberada', '?versao=xpto'):
        assert fabrica.ler(coord, api + '/previa' + versao)['previa']['versao'] == 'atual'
    assert _relatorio_gravado(app_module, cid, '2026-09') is None
    # E o cliente continua sem ver: o portal não lista o relatório.
    app_module.app.config['CLIENTE_EXTERNO_LIBERADO'] = True
    with app_module.app.app_context():
        fabrica.cliente(app_module, 'cli.t360@gl.com', cena_do_relatorio['cliente'])
    cli = fabrica.entrar_com_codigo(app_module, 'cli.t360@gl.com')
    assert fabrica.ler(cli, '/api/v1/cliente/relatorios') == {'relatorios': []}
    assert cli.get(f'/api/v1/cliente/relatorios/{cid}/2026-09').status_code == 404
    # A prévia é da equipe: a conta de cliente não abre.
    assert cli.get(api + '/previa').status_code in (302, 403)
    assert cli.get(f'/novo{url}/previa').status_code in (302, 403)


def test_previa_do_mes_corrente_abre_e_a_liberacao_real_continua_fechada(app_module,
                                                                        cena_do_relatorio):  # noqa: F811
    """O que o teste 360 pediu: ver como o cliente vê SEM liberar por engano
    o relatório real do mês corrente."""
    from facilities import tempo
    cid = cena_do_relatorio['local']
    mes = tempo.hoje().strftime('%Y-%m')
    coord = fabrica.entrar(app_module, 'coord.rel@trino.com')
    api = f'/api/v1/relatorios/cliente/{cid}/{mes}'
    d = fabrica.ler(coord, api + '/previa')
    assert d['mes'] == mes
    assert d['previa'] == {'versao': 'atual', 'liberado': False, 'liberado_em': None,
                           'mes_fechado': False, 'pode_gerir': True}
    # A liberação real do mês que não acabou continua recusada.
    j = fabrica.enviar(coord, api + '/liberar', status=400)
    assert 'O mês ainda não acabou' in j['error']
    assert _relatorio_gravado(app_module, cid, mes) is None


def test_previa_separa_a_versao_do_cliente_da_versao_de_agora(app_module, cena_do_relatorio):  # noqa: F811
    cid = cena_do_relatorio['local']
    coord = fabrica.entrar(app_module, 'coord.rel@trino.com')
    url = f'/relatorios/cliente/{cid}/2026-09'
    api = '/api/v1' + url
    fabrica.enviar(coord, api + '/recado', {'recado': 'Recado da liberação.'})
    fabrica.enviar(coord, api + '/liberar')
    # Depois da liberação, a gestão muda o recado: o cliente continua com o antigo.
    fabrica.enviar(coord, api + '/recado', {'recado': 'Recado novo, ainda não liberado.'})
    antes = _relatorio_gravado(app_module, cid, '2026-09')
    # Sem pedir versão: a que o cliente tem hoje.
    d = fabrica.ler(coord, api + '/previa')
    assert (d['previa']['versao'], d['previa']['liberado']) == ('liberada', True)
    assert d['previa']['liberado_em'] and d['recado'] == 'Recado da liberação.'
    assert d['links']['pdf'] == url + '/arquivo.pdf?versao=liberada'
    assert (d['links']['atual'], d['links']['liberada']) == (
        f'/novo{url}/previa?versao=atual', f'/novo{url}/previa?versao=liberada')
    # É o mesmo que o portal entrega ao cliente (as fotos, pelos endereços da equipe).
    app_module.app.config['CLIENTE_EXTERNO_LIBERADO'] = True
    with app_module.app.app_context():
        fabrica.cliente(app_module, 'cli2.t360@gl.com', cena_do_relatorio['cliente'])
    cli = fabrica.entrar_com_codigo(app_module, 'cli2.t360@gl.com')
    do_portal = fabrica.ler(cli, f'/api/v1/cliente/relatorios/{cid}/2026-09')
    sem_fotos = lambda corpo: {k: v for k, v in corpo.items() if k != 'fotos'}  # noqa: E731
    assert sem_fotos(d['corpo']) == sem_fotos(do_portal['corpo'])
    assert [f['legenda'] for f in d['corpo']['fotos']] == [
        f['legenda'] for f in do_portal['corpo']['fotos']]
    assert do_portal['recado'] == d['recado']
    # A versão de agora: o recado novo, sem mexer na do cliente.
    agora = fabrica.ler(coord, api + '/previa?versao=atual')
    assert agora['previa']['versao'] == 'atual' and agora['previa']['liberado'] is True
    assert agora['recado'] == 'Recado novo, ainda não liberado.'
    assert agora['links']['pdf'] == url + '/arquivo.pdf'
    # O arquivo de cada versão abre.
    for endereco in (d['links']['pdf'], agora['links']['pdf'], d['links']['xlsx']):
        assert coord.get(endereco).status_code == 200, endereco
    # Nada mudou no banco por ver as prévias.
    assert _relatorio_gravado(app_module, cid, '2026-09') == antes
    assert fabrica.ler(cli, f'/api/v1/cliente/relatorios/{cid}/2026-09')['recado'] == \
        'Recado da liberação.'


def test_previa_abre_para_quem_le_o_relatorio(app_module, cena_do_relatorio):  # noqa: F811
    cid = cena_do_relatorio['local']
    url = f'/relatorios/cliente/{cid}/2026-09'
    api = '/api/v1' + url + '/previa'
    # O supervisor lê o relatório: vê a prévia (sem gerir).
    sup = fabrica.entrar(app_module, 'sup.rel@trino.com')
    assert fabrica.ler(sup, api)['previa']['pode_gerir'] is False
    # Coordenador de outro local, quem é do posto e sem entrar: a mesma porta do relatório.
    fora = fabrica.entrar(app_module, 'fora.rel@trino.com')
    assert fora.get(api).status_code == 403 and fora.get(f'/novo{url}/previa').status_code == 403
    assert fabrica.entrar(app_module, 'asg.rel@trino.com').get(api).status_code == 403
    assert app_module.app.test_client().get(api).status_code == 401
    assert sup.get(f'/api/v1/relatorios/cliente/999999/2026-09/previa').status_code == 404
    # O arquivo da versão liberada de um mês não liberado não existe.
    assert sup.get(url + '/arquivo.pdf?versao=liberada').status_code == 404
    assert sup.get(url + '/arquivo.pdf').status_code == 200


# ── 6. "Ver como": o administrador vê o sistema como outra pessoa ─────────

EU = '/api/v1/eu'
SAIR_DO_MODO = '/api/v1/ver-como/sair'


def _ver_como(uid):
    return f'/api/v1/admin/usuarios/{uid}/ver-como'


def _conta(app_module, uid):
    """O que o "Ver como" NÃO pode mexer na conta da pessoa."""
    from app import User, db
    with app_module.app.app_context():
        u = db.session.get(User, uid)
        return (u.password_hash, u.session_epoch, u.must_change_password, u.totp_ativo,
                u.totp_segredo, u.failed_login_count, u.is_active, u.role)


def _registros(app_module):
    from facilities.core.models import VerComoRegistro
    with app_module.app.app_context():
        return [(r.admin.name, r.pessoa.name, r.perfil, r.pode_agir, r.envios, r.motivo_fim,
                 r.encerrado_em is not None)
                for r in VerComoRegistro.query.order_by(VerComoRegistro.id).all()]


@pytest.fixture()
def equipe_para_ver(app_module):
    """Shopping Centro: um supervisor, uma encarregada e um coordenador."""
    with app_module.app.app_context():
        ids = {
            'sup': fabrica.pessoa(app_module, 't360.vc.sup@trino.com', 'supervisor',
                                  nome='Sílvia Supervisora', locais=['Shopping Centro']),
            'asg': fabrica.pessoa(app_module, 't360.vc.asg@trino.com', 'encarregado',
                                  nome='Ana ASG', locais=['Shopping Centro']),
            'coord': fabrica.pessoa(app_module, 't360.vc.coord@trino.com', 'pleno',
                                    nome='Carlos Coordenador', locais=['Shopping Centro']),
        }
        ids['shopping'] = _locais('Shopping Centro')[0]
    return ids


def test_ver_como_mostra_o_sistema_da_pessoa_registra_e_volta(app_module, auth_client,
                                                               equipe_para_ver):
    sup = equipe_para_ver['sup']
    # O que a própria supervisora vê quando entra com a senha dela.
    dela = fabrica.ler(fabrica.entrar(app_module, 't360.vc.sup@trino.com'), EU)
    antes = _conta(app_module, sup)
    eu_admin = fabrica.ler(auth_client, EU)
    assert eu_admin['ver_como'] is None and eu_admin['papel'] == 'master'
    # A tela de Pessoas diz quem pode ser visto: a equipe, não a própria conta.
    pessoas = {p['email']: p for p in fabrica.ler(auth_client, '/api/v1/admin/usuarios')['pessoas']}
    assert pessoas['t360.vc.sup@trino.com']['pode_ver_como'] is True
    assert pessoas['admin@grupotrino.com.br']['pode_ver_como'] is False

    r = fabrica.enviar(auth_client, _ver_como(sup))
    # A porta de entrada do perfil dela: o aplicativo de campo.
    assert r['destino'] == '/novo/app'
    eu = fabrica.ler(auth_client, EU)
    # O menu, o perfil e a pessoa são os dela — pelas mesmas regras de sempre.
    for chave in ('id', 'nome', 'perfil', 'papel', 'menu', 'cliente'):
        assert eu[chave] == dela[chave], chave
    modo = eu['ver_como']
    assert (modo['pessoa'], modo['perfil'], modo['admin'], modo['agir']) == (
        'Sílvia Supervisora', 'Supervisor', 'Administrador', False)
    assert modo['sair'] == SAIR_DO_MODO and ' às ' in modo['desde']
    # O que é só do administrador deixa de abrir: ele está vendo como ela.
    assert auth_client.get('/api/v1/admin/usuarios').status_code == 403
    # O registro: quem, como quem, com que perfil, só para ver, em aberto.
    assert _registros(app_module) == [
        ('Administrador', 'Sílvia Supervisora', 'supervisor', False, 0, None, False)]

    # A saída: uma chamada, de qualquer tela, e volta para Pessoas.
    assert fabrica.enviar(auth_client, SAIR_DO_MODO)['destino'] == '/novo/admin/usuarios'
    de_volta = fabrica.ler(auth_client, EU)
    assert de_volta['ver_como'] is None and de_volta['id'] == eu_admin['id']
    assert _registros(app_module) == [
        ('Administrador', 'Sílvia Supervisora', 'supervisor', False, 0, 'voltou', True)]
    # A lista da auditoria, na tela de Pessoas.
    lista = fabrica.ler(auth_client, '/api/v1/admin/usuarios')['ver_como']
    assert len(lista) == 1
    linha = lista[0]
    assert (linha['admin'], linha['pessoa'], linha['perfil'], linha['agir'], linha['envios'],
            linha['como_terminou']) == ('Administrador', 'Sílvia Supervisora', 'Supervisor',
                                        False, 0, 'Voltou ao Administrador')
    assert ' às ' in linha['inicio'] and ' às ' in linha['fim']
    # Sair fora do modo não faz nada (e não vira erro).
    assert fabrica.enviar(auth_client, SAIR_DO_MODO)['destino'] == '/novo/'
    # A conta da pessoa não foi tocada: senha, sessão, segunda etapa.
    assert _conta(app_module, sup) == antes


def test_ver_como_so_ver_nao_envia_e_ver_e_testar_grava_em_nome_da_pessoa(app_module, auth_client,
                                                                          equipe_para_ver):
    from facilities.chamados.models import Chamado
    asg, shopping = equipe_para_ver['asg'], equipe_para_ver['shopping']
    chamado = {'client_id': shopping, 'titulo': 'Lâmpada queimada', 'prioridade': 'media',
               'categoria': 'outro'}

    def chamados():
        with app_module.app.app_context():
            return [(c.titulo, c.solicitante_id) for c in Chamado.query.all()]

    # Só ver: a leitura abre, o envio é recusado e nada é gravado.
    fabrica.enviar(auth_client, _ver_como(asg))
    assert fabrica.ler(auth_client, f'{CH}/novo?client_id={shopping}')['avisados'] is not None
    recusa = fabrica.enviar(auth_client, f'{CH}/', chamado, status=403)
    assert 'só para ver: nada foi enviado' in recusa['error']
    assert chamados() == []
    fabrica.enviar(auth_client, SAIR_DO_MODO)

    # Ver e testar envios: o chamado nasce em nome da pessoa, e fica contado.
    fabrica.enviar(auth_client, _ver_como(asg), {'agir': '1'})
    assert fabrica.ler(auth_client, EU)['ver_como']['agir'] is True
    fabrica.enviar(auth_client, f'{CH}/', chamado)
    assert chamados() == [('Lâmpada queimada', asg)]
    fabrica.enviar(auth_client, SAIR_DO_MODO)
    assert _registros(app_module) == [
        ('Administrador', 'Ana ASG', 'encarregado', False, 0, 'voltou', True),
        ('Administrador', 'Ana ASG', 'encarregado', True, 1, 'voltou', True)]


def test_ver_como_nao_mexe_na_conta_da_pessoa(app_module, auth_client, equipe_para_ver):
    from app import User, db
    from facilities.core.models import PushInscricao
    sup = equipe_para_ver['sup']
    with app_module.app.app_context():
        # A pessoa de teste recém-criada: senha temporária por trocar.
        db.session.get(User, sup).must_change_password = True
        db.session.commit()
    antes = _conta(app_module, sup)
    fabrica.enviar(auth_client, _ver_como(sup), {'agir': '1'})
    # A troca obrigatória e a segunda etapa são da pessoa: o administrador,
    # que já entrou com as dele, não é barrado (era o motivo da senha temporária).
    app_module.app.config['MFA_OBRIGATORIO_GESTAO'] = True
    assert fabrica.ler(auth_client, EU)['papel'] == 'supervisor'
    assert auth_client.get('/api/v1/inicio').status_code == 200
    # A senha e a segunda etapa da pessoa: nem ler (a leitura sorteia o
    # segredo dela), nem mudar.
    for metodo, url in (('get', '/api/v1/conta/seguranca'), ('get', '/api/v1/trocar-senha'),
                        ('post', '/api/v1/conta/seguranca/codigo-novo'),
                        ('post', '/api/v1/conta/seguranca/ativar'),
                        ('post', '/api/v1/conta/seguranca/desativar'),
                        ('post', '/api/v1/trocar-senha')):
        r = getattr(auth_client, metodo)(url, json={} if metodo == 'post' else None)
        assert r.status_code == 403, url
        assert 'a senha e a segunda etapa da pessoa não aparecem nem mudam' in r.get_json()['error']
    # O aviso no celular é do aparelho do administrador: não passa para a pessoa.
    r = auth_client.post('/app/api/push', json={
        'endpoint': 'https://fcm.googleapis.com/fcm/send/abc', 'keys': {'p256dh': 'x', 'auth': 'y'}})
    assert r.status_code == 200 and r.get_json() == {'ok': True}
    with app_module.app.app_context():
        assert PushInscricao.query.count() == 0
    assert _conta(app_module, sup) == antes
    fabrica.enviar(auth_client, SAIR_DO_MODO)
    assert _conta(app_module, sup) == antes


def test_ver_como_e_so_do_administrador_e_so_para_a_equipe(app_module, auth_client,
                                                           equipe_para_ver):
    from app import User, db
    sup, coord = equipe_para_ver['sup'], equipe_para_ver['coord']
    # Quem não é administrador não entra no modo (nem a gestão), e sem entrar, 401.
    gestor = fabrica.entrar(app_module, 't360.vc.coord@trino.com')
    assert gestor.post(_ver_como(sup), json={}).status_code == 403
    assert app_module.app.test_client().post(_ver_como(sup), json={}).status_code == 401
    with app_module.app.app_context():
        outro_admin = fabrica.pessoa(app_module, 't360.vc.adm@trino.com', 'master',
                                     nome='Outra Administradora')
        cliente = fabrica.pessoa(app_module, 't360.vc.cli@gl.com', 'cliente', nome='Cliente GL')
        inativa = fabrica.pessoa(app_module, 't360.vc.off@trino.com', 'encarregado',
                                 nome='Inês Inativa', locais=['Shopping Centro'])
        db.session.get(User, inativa).is_active = False
        eu = User.query.filter_by(email='admin@grupotrino.com.br').one().id
        db.session.commit()
    recusas = {
        eu: 'Esta é a sua própria conta.',
        outro_admin: 'não vale para outro administrador',
        # Teste 360-2: a conta de cliente pode ser vista (só para ver), mas
        # esta não está ligada a um cliente ativo.
        cliente: 'não está ligada a um cliente ativo',
        inativa: 'Inês Inativa está desativada',
    }
    for uid, frase in recusas.items():
        assert frase in fabrica.enviar(auth_client, _ver_como(uid), status=400)['error']
    assert fabrica.enviar(auth_client, _ver_como(999999), status=404)['error'] == \
        'Pessoa não encontrada.'
    assert _registros(app_module) == []
    assert fabrica.ler(auth_client, EU)['ver_como'] is None
    # Dentro do modo, quem pede é a pessoa: não dá para "ver como" outra por dentro.
    fabrica.enviar(auth_client, _ver_como(coord), {'agir': '1'})
    assert fabrica.ler(auth_client, EU)['papel'] == 'pleno'
    assert auth_client.post(_ver_como(sup), json={}).status_code == 403
    assert fabrica.ler(auth_client, EU)['nome'] == 'Carlos Coordenador'


def test_sair_do_sistema_no_ver_como_encerra_o_modo_sem_derrubar_a_pessoa(app_module, auth_client,
                                                                          equipe_para_ver):
    from app import User, db
    from facilities.core.models import PushInscricao
    asg = equipe_para_ver['asg']
    # A própria pessoa está usando o sistema, com o aviso no celular ligado.
    dela = fabrica.entrar(app_module, 't360.vc.asg@trino.com')
    with app_module.app.app_context():
        db.session.add(PushInscricao(user_id=asg, endpoint='https://fcm.googleapis.com/x',
                                     p256dh='p', auth='a'))
        admin = User.query.filter_by(email='admin@grupotrino.com.br').one()
        epoca_do_admin = admin.session_epoch or 0
        db.session.commit()
    antes = _conta(app_module, asg)
    fabrica.enviar(auth_client, _ver_como(asg))
    assert auth_client.post('/logout').status_code == 302
    # Quem saiu foi o administrador: a sessão dele acabou, o modo fechou.
    assert auth_client.get(EU).status_code == 401
    assert _registros(app_module) == [
        ('Administrador', 'Ana ASG', 'encarregado', False, 0, 'saiu', True)]
    with app_module.app.app_context():
        admin = User.query.filter_by(email='admin@grupotrino.com.br').one()
        assert (admin.session_epoch or 0) == epoca_do_admin + 1
        # A pessoa continua com a sessão e com os avisos no celular.
        assert PushInscricao.query.filter_by(user_id=asg).count() == 1
    assert _conta(app_module, asg) == antes
    assert fabrica.ler(dela, EU)['nome'] == 'Ana ASG'
    # O administrador entra de novo: é ele mesmo, fora do modo.
    de_novo = app_module.app.test_client()
    de_novo.post('/login', data={'email': 'admin@grupotrino.com.br',
                                 'password': 'test-admin-pass'})
    assert fabrica.ler(de_novo, EU)['ver_como'] is None


def test_ver_como_acaba_se_a_pessoa_e_desativada_ou_se_o_admin_troca_de_pessoa(
        app_module, auth_client, equipe_para_ver):
    from app import User, db
    sup, asg = equipe_para_ver['sup'], equipe_para_ver['asg']
    fabrica.enviar(auth_client, _ver_como(sup))
    with app_module.app.app_context():
        db.session.get(User, sup).is_active = False
        db.session.commit()
    # A pessoa foi desativada no meio: o pedido seguinte já é do administrador.
    eu = fabrica.ler(auth_client, EU)
    assert eu['papel'] == 'master' and eu['ver_como'] is None
    assert _registros(app_module) == [
        ('Administrador', 'Sílvia Supervisora', 'supervisor', False, 0, 'pessoa', True)]
    # O mesmo administrador, em dois navegadores: entrar como outra pessoa no
    # segundo fecha o registro do primeiro, que volta a ser o administrador.
    fabrica.enviar(auth_client, _ver_como(asg))
    outro = app_module.app.test_client()
    outro.post('/login', data={'email': 'admin@grupotrino.com.br', 'password': 'test-admin-pass'})
    fabrica.enviar(outro, _ver_como(asg), {'agir': '1'})
    assert fabrica.ler(auth_client, EU)['ver_como'] is None
    assert fabrica.ler(outro, EU)['nome'] == 'Ana ASG'
    assert _registros(app_module)[1:] == [
        ('Administrador', 'Ana ASG', 'encarregado', False, 0, 'trocou', True),
        ('Administrador', 'Ana ASG', 'encarregado', True, 0, None, False)]


# ── 7. "Nova demanda": o botão e de onde cada demanda vem ─────────────────

def test_demandas_tem_o_nova_demanda_para_quem_abre_chamado(app_module, auth_client,
                                                           posto_com_gestao):
    shopping = posto_com_gestao['shopping']
    # O administrador: o botão e os atalhos para onde as outras demandas nascem.
    links = fabrica.ler(auth_client, '/api/v1/demandas/')['links']
    assert links == {'cobrancas': '/novo/cobrancas/', 'novo_chamado': '/novo/chamados/novo',
                     'rotina': '/novo/rotas/', 'estrutura': '/novo/cadastros/',
                     'app': '/novo/app'}
    # Com o local no filtro, o formulário já abre nele.
    links = fabrica.ler(auth_client, f'/api/v1/demandas/?local={shopping}')['links']
    assert links['novo_chamado'] == f'/novo/chamados/novo?client_id={shopping}'
    assert auth_client.get(links['novo_chamado']).status_code == 200
    assert fabrica.ler(auth_client, f'{CH}/novo?client_id={shopping}')['client_id'] == shopping
    # O caminho inteiro: a demanda criada pelo botão aparece na fila.
    fabrica.enviar(auth_client, f'{CH}/', {'client_id': shopping, 'titulo': 'Demanda pelo botão',
                                           'prioridade': 'media', 'categoria': 'outro'})
    fila = fabrica.ler(auth_client, f'/api/v1/demandas/?local={shopping}')['itens']
    assert [(i['tipo'], i['titulo']) for i in fila] == [('chamado', 'Demanda pelo botão')]
    # Quem é do posto abre chamado: tem o botão; a rotina e a estrutura, que
    # ele não abre, não viram atalho.
    posto = fabrica.ler(posto_com_gestao['c'], '/api/v1/demandas/')['links']
    assert posto['novo_chamado'] == '/novo/chamados/novo'
    assert (posto['rotina'], posto['estrutura'], posto['app']) == (None, None, '/novo/app')


def test_demandas_sem_botao_para_quem_so_acompanha(app_module):
    with app_module.app.app_context():
        fabrica.pessoa(app_module, 't360.dem.dir@trino.com', 'visualizador', nome='Dora Diretora',
                       locais=['Shopping Centro'])
    c = fabrica.entrar(app_module, 't360.dem.dir@trino.com')
    links = fabrica.ler(c, '/api/v1/demandas/')['links']
    # A Diretoria só lê: sem "Nova demanda" (e o formulário recusa), com os
    # atalhos das telas que ela abre.
    assert links['novo_chamado'] is None
    assert c.get('/api/v1/chamados/novo').status_code == 403
    assert (links['rotina'], links['estrutura']) == ('/novo/rotas/', '/novo/cadastros/')


# ── Nenhuma entrada dá 500: as rotas novas com id que não cabe na coluna ───

@pytest.mark.parametrize('inteiro', [2 ** 31, 10 ** 20])
def test_rotas_novas_com_id_gigante_respondem_404(app_module, auth_client, inteiro):
    """A regra da auditoria de entradas (nenhuma entrada do usuário dá 500)
    nas rotas que o teste 360 criou: id que não cabe na coluna é registro
    que não existe."""
    mes = tempo.hoje().strftime('%Y-%m')
    assert auth_client.get(f'/cadastros/qr/ponto/{inteiro}/etiqueta.pdf').status_code == 404
    assert auth_client.get(f'/novo/relatorios/cliente/{inteiro}/{mes}/previa').status_code == 404
    for url in (f'/api/v1/relatorios/cliente/{inteiro}/{mes}/previa',
                f'/api/v1/chamados/avisados?client_id={inteiro}'):
        r = auth_client.get(url)
        assert r.status_code == 404 and r.get_json()['error'], url
    for url in (f'/api/v1/preventiva/{inteiro}/abrir-agora',
                f'/api/v1/visitas/programadas/{inteiro}/abrir-agora',
                f'/api/v1/admin/usuarios/{inteiro}/ver-como',
                f'/api/v1/cadastros/novo-contrato/{inteiro}/equipe/incluir',
                f'/api/v1/cadastros/novo-contrato/{inteiro}/equipe/1/locais'):
        r = auth_client.post(url, json={})
        assert r.status_code == 404 and r.get_json()['error'], url
