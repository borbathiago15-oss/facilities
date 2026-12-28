"""O aplicativo de campo nas telas do sistema, Fase 1d: a equipe do dia, os
materiais e as visitas de supervisão (``/novo/app/equipe``,
``/novo/app/materiais``, ``/novo/app/visitas`` e ``/novo/app/visitas/<id>``).

* sem login, 401 em JSON; as páginas pedem login;
* os dados de cada tela (``contexto_app_*``), com as datas e as horas já
  escritas;
* a porta, perfil a perfil, igual na página e na API; o endereço antigo de
  cada tela só leva à nova;
* os envios (``acao_app_*`` e ``acao_fazer``): o estado no banco, o recado e
  a recusa (400), com o endereço de volta já na tela nova; as fotos no
  próprio formulário; os envios antigos saíram;
* quem é de outro local não vê nem altera nada de A (e a varredura de
  isolamento cobre cada rota com id);
* o início do campo, o painel de demandas, o chamado e as visitas do local
  levam a estas telas.
"""
import io
import json
import re
import struct
import zlib
from datetime import timedelta
from decimal import Decimal

import pytest

from facilities import tempo
from tests import fabrica
from tests.conftest import CONTRATOS_SEMEADOS

LOCAL_A, LOCAL_B = CONTRATOS_SEMEADOS[0], CONTRATOS_SEMEADOS[1]
SEGREDO = 'CAMPO-1D-SECRETO-A'
MODULO = 'facilities.telas.campo_app'


def _png():
    def bloco(tipo, dados):
        c = tipo + dados
        return struct.pack('>I', len(dados)) + c + struct.pack('>I', zlib.crc32(c))
    return (b'\x89PNG\r\n\x1a\n' + bloco(b'IHDR', struct.pack('>IIBBBBB', 1, 1, 8, 2, 0, 0, 0))
            + bloco(b'IDAT', zlib.compress(b'\x00\x0a\x78\x1e')) + bloco(b'IEND', b''))


def _nova(c, url, **kw):
    r = c.post(url, **kw)
    assert r.is_json, (url, r.status_code, r.get_data(as_text=True)[:300])
    return r, r.get_json()


def _confere(r, j, tipo, texto, destino):
    """O recado da ação e o endereço de volta (já na tela nova); na recusa da
    regra, 400 com a mesma frase em ``error``."""
    assert j['recados'] == [{'tipo': tipo, 'texto': texto}], j
    assert j['destino'] == destino, (j['destino'], destino)
    assert r.status_code == (400 if tipo == 'danger' else 200), (r.status_code, j)
    if tipo == 'danger':
        assert j['error'] == texto
    else:
        assert 'error' not in j


def _leva_a_nova(c, endereco):
    """O endereço antigo de uma tela só leva à nova: o mesmo caminho abaixo
    de ``/novo``, com a mesma busca, sem guardar."""
    r = c.get(endereco)
    assert r.status_code == 302, (endereco, r.status_code)
    assert r.headers['Location'] == '/novo' + endereco, (endereco, r.headers['Location'])
    assert r.headers['Cache-Control'] == 'no-store'


def _envio_antigo_saiu(c, url, **kw):
    """O formulário antigo não existe mais: quem envia é a tela nova, pela API."""
    r = c.post(url, **kw)
    assert r.status_code in (404, 405), (url, r.status_code)


def _numero(app_module, chamado_id):
    from app import db
    from facilities.chamados.models import Chamado
    with app_module.app.app_context():
        return db.session.get(Chamado, chamado_id).numero


@pytest.fixture()
def cena(app_module, auth_client):
    """Em A: duas funcionárias escaladas hoje (uma com login), um checklist
    de visita com pergunta condicional, número, escolha e foto no item, duas
    visitas abertas hoje (uma de outra supervisora) e uma feita; dois
    materiais, um chamado aberto e um pedido de insumo. Em B: um local com
    escala própria."""
    from app import Client, User, db
    from facilities.chamados import servico as chs
    from facilities.equipes import servico as eq
    from facilities.materiais import servico as mat
    from facilities.rotas import servico as s
    from facilities.visitas import servico as vis
    from facilities.visitas.models import Visita
    with app_module.app.app_context():
        ids = fabrica.estrutura(app_module)
        a = ids['local']
        b = fabrica.local(LOCAL_B).id
        loc = db.session.get(Client, a)
        admin = User.query.filter_by(email='admin@grupotrino.com.br').one()
        enc = fabrica.pessoa(app_module, 'c1d.enc@trino.com', 'encarregado', locais=[LOCAL_A],
                             nome='Encarregada Campo')
        sup = fabrica.pessoa(app_module, 'c1d.sup@trino.com', 'supervisor', locais=[LOCAL_A],
                             nome='Supervisora Campo')
        outra = fabrica.pessoa(app_module, 'c1d.outra@trino.com', 'supervisor',
                               locais=[LOCAL_A], nome='Outra Supervisora')
        m = s.criar_modelo(a, {'nome': f'Checklist {SEGREDO}'}, None)
        s.publicar(m, s.normalizar_itens([
            {'texto': 'Uniforme completo?', 'tipo': 'sim_nao', 'obrigatorio': True,
             'problema_se': 'nao', 'codigo': 'uniforme'},
            {'texto': 'Qual peça faltou?', 'tipo': 'texto', 'codigo': 'peca',
             'mostrar_se': 'uniforme=nao', 'exige_foto': True},
            {'texto': 'Temperatura da câmara', 'tipo': 'numero', 'codigo': 'temp',
             'minimo': '0', 'maximo': '8'},
            {'texto': 'Estado do piso', 'tipo': 'escolha', 'codigo': 'piso',
             'opcoes': 'Limpo;Sujo'},
        ]), {}, None)
        rota = s.salvar_rota(loc, None, {'nome': f'Rota {SEGREDO}', 'turno': 'T1',
                                         'hora_inicio': '00:00', 'hora_fim': '23:59',
                                         'tolerancia_min': '60', 'dias_semana': '1234567'})
        ana = eq.salvar_funcionario(loc, None, {'nome': f'Ana {SEGREDO}', 'funcao': 'ASG',
                                                'user_id': str(enc)}, admin)
        mariana = eq.salvar_funcionario(loc, None, {'nome': 'Mariana Lima'}, admin)
        posto = eq.salvar_posto(loc, None, {'nome': 'Limpeza manhã', 'hora_inicio': '07:00',
                                            'hora_fim': '15:00', 'rota_id': str(rota.id)})
        posto2 = eq.salvar_posto(loc, None, {'nome': 'Portaria', 'hora_inicio': '06:00',
                                             'hora_fim': '18:00'})
        inicio = (tempo.hoje() - timedelta(days=20)).isoformat()
        esc = eq.salvar_escala(loc, {'funcionario_id': ana.id, 'posto_id': posto.id,
                                     'dias_semana': '1234567', 'data_inicio': inicio}, admin)
        esc2 = eq.salvar_escala(loc, {'funcionario_id': mariana.id, 'posto_id': posto2.id,
                                      'dias_semana': '1234567', 'data_inicio': inicio}, admin)
        db.session.flush()
        ontem = eq.registrar_presenca(admin, esc, tempo.hoje() - timedelta(days=1), 'faltou',
                                      '')
        # Em B: uma escala que ninguém de A pode ver.
        loc_b = db.session.get(Client, b)
        bia = eq.salvar_funcionario(loc_b, None, {'nome': 'Bia de B'}, admin)
        pb = eq.salvar_posto(loc_b, None, {'nome': 'Posto B', 'hora_inicio': '07:00',
                                           'hora_fim': '15:00'})
        esc_b = eq.salvar_escala(loc_b, {'funcionario_id': bia.id, 'posto_id': pb.id,
                                         'dias_semana': '1234567', 'data_inicio': inicio}, admin)
        prog = vis.salvar_programada(loc, None, {
            'nome': f'Visita {SEGREDO}', 'modelo_id': str(m.id), 'intervalo_dias': '7',
            'proxima_em': tempo.hoje().isoformat(), 'supervisor_id': str(sup)}, admin)
        prog_outra = vis.salvar_programada(loc, None, {
            'nome': 'Visita da outra', 'modelo_id': str(m.id), 'intervalo_dias': '7',
            'proxima_em': tempo.hoje().isoformat(), 'supervisor_id': str(outra)}, admin)
        prog_feita = vis.salvar_programada(loc, None, {
            'nome': 'Visita já feita', 'modelo_id': str(m.id), 'intervalo_dias': '7',
            'proxima_em': tempo.hoje().isoformat()}, admin)
        db.session.flush()
        vis.gerar_visitas(tempo.hoje())
        feita = Visita.query.filter_by(programada_id=prog_feita.id).one()

        class Arquivo:
            filename = 'foto.png'

            def __init__(self):
                self.stream = io.BytesIO(_png())

            def read(self, *a):
                return self.stream.read(*a)

            def seek(self, *a):
                return self.stream.seek(*a)

            def tell(self):
                return self.stream.tell()
        vis.registrar(db.session.get(User, sup), feita,
                      {'uniforme': 'nao', 'peca': f'Bota {SEGREDO}', 'piso': 'Limpo'},
                      'Obs da visita', fotos={'livre': [Arquivo()], 'item:peca': [Arquivo()]})
        detergente = mat.salvar_material(None, {'nome': 'Detergente neutro', 'unidade': 'L',
                                                'preco_unitario': '12,90'})
        pano = mat.salvar_material(None, {'nome': 'Pano de chão', 'unidade': 'un'})
        mat.movimentar(admin, loc, {'material_id': str(detergente.id), 'quantidade': '10'},
                       'entrada')
        ch = chs.abrir(admin, a, f'Vazamento {SEGREDO}', descricao='Pinga')
        pedido = mat.pedir(db.session.get(User, enc), loc, {
            'material_id': str(pano.id), 'quantidade': '5', 'texto': f'Pedido {SEGREDO}'})
        db.session.commit()
        ids.update(local_b=b, enc=enc, sup=sup, outra=outra, modelo=m.id, rota=rota.id,
                   ana=ana.id, mariana=mariana.id, escala=esc.id, escala2=esc2.id,
                   escala_b=esc_b.id, falta_ontem=ontem.id,
                   visita=Visita.query.filter_by(programada_id=prog.id).one().id,
                   visita_outra=Visita.query.filter_by(programada_id=prog_outra.id).one().id,
                   feita=feita.id, chamado_feita=feita.chamado_id,
                   detergente=detergente.id, pano=pano.id, chamado=ch.id, pedido=pedido.id)
    return ids


# ── Login e porta ─────────────────────────────────────────────────────────

def _rotas_novas(app_module):
    for regra in app_module.app.url_map.iter_rules():
        modulo = getattr(app_module.app.view_functions[regra.endpoint], '__module__', '')
        if modulo != MODULO:
            continue
        caminho = regra.rule
        for arg in regra.arguments:
            caminho = caminho.replace(f'<int:{arg}>', '1')
        for m in sorted(regra.methods - {'HEAD', 'OPTIONS'}):
            yield m, caminho


def test_pede_login(app_module, client):
    rotas = list(_rotas_novas(app_module))
    assert len([1 for m, u in rotas if u.startswith('/api/v1/') and m == 'POST']) == 5
    assert len([1 for m, u in rotas if u.startswith('/api/v1/') and m == 'GET']) == 4
    assert len([1 for m, u in rotas if u.startswith('/novo/')]) == 4
    for metodo, url in rotas:
        r = client.open(url, method=metodo)
        if url.startswith('/api/v1/'):
            assert r.status_code == 401 and r.is_json, (metodo, url)
        else:
            assert r.status_code == 302 and '/login' in r.headers['Location'], url


TELAS = (
    # (o endereço de sempre, a API) — a tela é o endereço abaixo de /novo
    ('/app/equipe', '/api/v1/campo/equipe'),
    ('/app/materiais', '/api/v1/campo/materiais'),
    ('/app/visitas', '/api/v1/campo/visitas'),
    ('/app/visitas/{visita}', '/api/v1/campo/visitas/{visita}'),
    ('/app/visitas/{feita}', '/api/v1/campo/visitas/{feita}'),
    ('/app/visitas/999999', '/api/v1/campo/visitas/999999'),
)

PAPEIS = ['master', 'visualizador', 'gerente', 'pleno', 'supervisor', 'encarregado', 'tecnico',
          'supervisor-de-b']


@pytest.mark.parametrize('papel', PAPEIS)
def test_a_porta_perfil_a_perfil(app_module, cena, papel):
    """O mesmo código de resposta na página e na API, perfil a perfil; o
    endereço antigo de cada tela só leva à nova (quem abre ou recusa é ela)."""
    base = papel.split('-')[0]
    de_a = not papel.endswith('de-b')
    with app_module.app.app_context():
        fabrica.pessoa(app_module, f'porta1d.{papel}@trino.com', base,
                       locais=[LOCAL_A] if de_a else [LOCAL_B])
    c = fabrica.entrar(app_module, f'porta1d.{papel}@trino.com')
    # Quem a porta deixa entrar e quem ela recusa.
    gestao = base in ('master', 'gerente', 'pleno')
    lanca = gestao or base == 'supervisor'          # a presença e as visitas
    ve_a_visita = (lanca or base == 'visualizador') and de_a
    esperado = {
        # O encarregado também abre a equipe de hoje, só para ver (teste de
        # estresse 2).
        '/app/equipe': 200 if (lanca or base == 'encarregado') else 403,
        '/app/materiais': 403 if base == 'visualizador' else 200,
        '/app/visitas': 200 if lanca else 403,
        f"/app/visitas/{cena['visita']}": 200 if ve_a_visita else 403,
        f"/app/visitas/{cena['feita']}": 200 if ve_a_visita else 403,
        '/app/visitas/999999': 404,
    }
    for tela, api in TELAS:
        tela, api = tela.format(**cena), api.format(**cena)
        r_api, r_nova = c.get(api), c.get('/novo' + tela)
        assert r_api.status_code == esperado[tela], (papel, api, r_api.status_code)
        assert r_nova.status_code == esperado[tela], (papel, tela, r_nova.status_code)
        if r_api.status_code != 200:
            assert r_api.is_json and SEGREDO not in r_api.get_data(as_text=True), (papel, api)
        _leva_a_nova(c, tela)


def test_o_cliente_do_portal_nao_entra(app_module, cena):
    app_module.app.config['CLIENTE_EXTERNO_LIBERADO'] = True
    try:
        with app_module.app.app_context():
            fabrica.cliente(app_module, 'cliente.c1d@gl.com', cena['cliente'])
        c = fabrica.entrar_com_codigo(app_module, 'cliente.c1d@gl.com')
        for tela, api in TELAS:
            tela, api = tela.format(**cena), api.format(**cena)
            # A conta de cliente fica no portal: nem o endereço antigo a leva.
            r_antigo, r_api, r_nova = c.get(tela), c.get(api), c.get('/novo' + tela)
            assert r_antigo.status_code == r_api.status_code == r_nova.status_code == 403, tela
            assert SEGREDO not in r_api.get_data(as_text=True)
    finally:
        app_module.app.config['CLIENTE_EXTERNO_LIBERADO'] = False


# ── Os dados de cada tela ─────────────────────────────────────────────────

def test_a_equipe_traz_os_escalados_do_dia(app_module, cena):
    sup = fabrica.entrar(app_module, 'c1d.sup@trino.com')
    hoje = tempo.hoje()
    ontem = (hoje - timedelta(days=1)).isoformat()
    d = fabrica.ler(sup, '/api/v1/campo/equipe')
    assert d['dia'] == hoje.strftime('%d/%m/%Y') and d['data'] == hoje.isoformat()
    assert d['amanha'] is None
    assert d['ontem'] == f'/novo/app/equipe?data={ontem}'
    _leva_a_nova(sup, f'/app/equipe?data={ontem}')
    assert [x['nome'] for x in d['locais']] == [LOCAL_A]
    [loc] = d['locais']
    # Na ordem do horário do posto, sem presença lançada ainda.
    assert [(x['escala_id'], x['funcionario'], x['detalhe'], x['presenca'])
            for x in loc['linhas']] == [
        (cena['escala2'], 'Mariana Lima', 'Portaria · das 06:00 às 18:00', None),
        (cena['escala'], f'Ana {SEGREDO}', 'Limpeza manhã · das 07:00 às 15:00 · ASG', None)]
    assert d['situacoes'] == [['veio', 'Veio'], ['faltou', 'Faltou'], ['atrasou', 'Atrasou']]
    # Quem pode cobrir: os funcionários do posto e — desde o teste de estresse —
    # quem tem login de campo neste local (o banco dos testes é um só: outros
    # arquivos deixam gente no local semeado, por isso "contém", não "é igual").
    assert {'Mariana Lima', f'Ana {SEGREDO}'} <= {f['nome'] for f in loc['cobridores']}
    # O dia de ontem: a falta, sem cobertura, e quem pode cobrir.
    d = fabrica.ler(sup, f'/api/v1/campo/equipe?data={ontem}')
    assert d['data'] == ontem
    assert d['amanha'] == f'/novo/app/equipe?data={hoje.isoformat()}'
    [ana] = [x for x in d['locais'][0]['linhas'] if x['escala_id'] == cena['escala']]
    assert ana['presenca'] == {'id': cena['falta_ontem'], 'situacao': 'faltou',
                               'rotulo': 'Faltou', 'cobertura': None}
    assert {'id': cena['mariana'], 'nome': 'Mariana Lima'} in d['locais'][0]['cobridores']
    # Fora da janela (de 7 dias atrás até hoje), ou data que não é data: a
    # tela RECUSA com o motivo e o que fazer — nunca mostra "hoje" em
    # silêncio no lugar do dia pedido (``tempo.ler_dia``).
    primeiro = hoje - timedelta(days=7)
    amanha = hoje + timedelta(days=1)
    for pedido in (hoje - timedelta(days=8), amanha, hoje.replace(year=2001, month=1, day=1)):
        r = sup.get(f'/api/v1/campo/equipe?data={pedido.isoformat()}')
        assert r.status_code == 400 and r.get_json() == {'error': (
            f'O dia {pedido:%d/%m/%Y} está fora do que esta tela mostra: de '
            f'{primeiro:%d/%m/%Y} até hoje ({hoje:%d/%m/%Y}). Escolha um dia dentro desse '
            'intervalo e tente de novo.')}, pedido
    r = sup.get('/api/v1/campo/equipe?data=31-02-2026')
    assert r.status_code == 400 and r.get_json() == {'error': (
        'O dia da equipe “31-02-2026” não é uma data válida. Escolha a data no calendário '
        '(dia, mês e ano) e tente de novo.')}
    # O primeiro dia da janela ainda abre.
    assert fabrica.ler(sup, f'/api/v1/campo/equipe?data={primeiro.isoformat()}')['data'] == \
        primeiro.isoformat()


def test_os_materiais_trazem_o_que_a_pessoa_pode_lancar(app_module, cena):
    from app import db
    from facilities.materiais.models import PedidoInsumo
    enc = fabrica.entrar(app_module, 'c1d.enc@trino.com')
    d = fabrica.ler(enc, '/api/v1/campo/materiais')
    assert [x['nome'] for x in d['locais']] == [LOCAL_A]
    assert [(m['id'], f"{m['nome']} ({m['unidade']})") for m in d['materiais']] == [
        (cena['detergente'], 'Detergente neutro (L)'), (cena['pano'], 'Pano de chão (un)')]
    # Os chamados em aberto do local, o mais novo primeiro, pelo número e o
    # título (o longo é cortado em 50 letras, COM reticências: quem lê sabe
    # que continua).
    assert [c['id'] for c in d['chamados']] == [cena['chamado'], cena['chamado_feita']]
    vazamento, da_visita = d['chamados']
    assert vazamento['rotulo'] == f"{_numero(app_module, cena['chamado'])} · Vazamento {SEGREDO}"
    titulo = 'Visita de supervisão: 1 não conformidade — Visita já feita'
    cortado = 'Visita de supervisão: 1 não conformidade — Visita…'
    assert len(titulo) > 50 and len(cortado) == 50 and titulo.startswith(cortado[:-1])
    assert da_visita['rotulo'] == f"{_numero(app_module, cena['chamado_feita'])} · {cortado}"
    assert [(r['id'], r['rotulo']) for r in d['rotas']] == [
        (cena['rota'], f'{LOCAL_A} · Rota {SEGREDO}')]
    # Os pedidos da própria pessoa: o que pediu, onde, quando (hora de
    # Brasília) e a situação.
    [p] = d['meus']
    with app_module.app.app_context():
        criado_em = db.session.get(PedidoInsumo, cena['pedido']).criado_em
    assert p['id'] == cena['pedido']
    assert p['resumo'] == f'5 un de Pano de chão · Pedido {SEGREDO}'
    assert p['detalhe'] == (f"{LOCAL_A} · {tempo.fmt(criado_em, '%d/%m %H:%M')} · "
                            'Aguardando o gestor')
    assert '12,90' not in str(d)                       # quem consome não vê preço


def test_as_visitas_trazem_as_que_esperam_a_pessoa(app_module, cena):
    sup = fabrica.entrar(app_module, 'c1d.sup@trino.com')
    d = fabrica.ler(sup, '/api/v1/campo/visitas')
    # Só as que esperam por ela (a da outra supervisora não).
    [v] = d['visitas']
    assert v == {'id': cena['visita'], 'nome': f'Visita {SEGREDO}', 'local': LOCAL_A,
                 'ate': tempo.hoje().strftime('%d/%m'),
                 # O dia do vencimento: a tela escreve "hoje", "ontem" ou a data.
                 'ate_dia': tempo.hoje().isoformat(), 'selo': 'hoje',
                 'url': f"/novo/app/visitas/{cena['visita']}"}
    _leva_a_nova(sup, f"/app/visitas/{cena['visita']}")


def test_a_visita_aberta_traz_o_checklist(app_module, cena):
    sup = fabrica.entrar(app_module, 'c1d.sup@trino.com')
    vid = cena['visita']
    d = fabrica.ler(sup, f'/api/v1/campo/visitas/{vid}')
    assert d['pode_fazer'] is True
    v = d['visita']
    assert (v['id'], v['nome'], v['local'], v['status']) == (
        vid, f'Visita {SEGREDO}', LOCAL_A, 'prevista')
    assert v['ate'] == tempo.hoje().strftime('%d/%m/%Y')
    assert [(i['codigo'], i['texto'], i['tipo']) for i in d['itens']] == [
        ('uniforme', 'Uniforme completo?', 'sim_nao'), ('peca', 'Qual peça faltou?', 'texto'),
        ('temp', 'Temperatura da câmara', 'numero'), ('piso', 'Estado do piso', 'escolha')]
    uniforme, peca, temp, piso = d['itens']
    # A pergunta condicional leva o texto da pergunta de que depende.
    assert peca['mostrar_se'] == {'codigo': 'uniforme', 'valor': 'nao',
                                  'texto': 'Uniforme completo?'}
    assert uniforme['mostrar_se'] is None
    assert peca['exige_foto'] is True and uniforme['obrigatorio'] is True
    assert [i['exige_foto'] for i in (uniforme, temp, piso)] == [False, False, False]
    # O número como a tela escreve: "0" e "8", não o "0.0" do Python.
    assert (temp['minimo'], temp['maximo']) == ('0', '8')
    assert (uniforme['minimo'], uniforme['maximo']) == (None, None)
    assert piso['opcoes'] == ['Limpo', 'Sujo']
    assert not d['exige_foto_antes'] and not d['exige_foto_depois']
    assert d['respostas'] == [] and d['fotos'] == []
    # A visita de outra supervisora: de quem é, sem o checklist.
    d = fabrica.ler(sup, f"/api/v1/campo/visitas/{cena['visita_outra']}")
    assert d['pode_fazer'] is False and d['itens'] == []
    assert d['visita']['supervisor'] == 'Outra Supervisora'


def test_a_visita_feita_traz_as_respostas_e_as_fotos(app_module, cena):
    from app import db
    from facilities.visitas.models import Visita, VisitaFoto
    sup = fabrica.entrar(app_module, 'c1d.sup@trino.com')
    d = fabrica.ler(sup, f"/api/v1/campo/visitas/{cena['feita']}")
    with app_module.app.app_context():
        feita_em = db.session.get(Visita, cena['feita']).feita_em
        fotos = [(f.id, f.momento) for f in VisitaFoto.query.filter_by(visita_id=cena['feita'])
                 .order_by(VisitaFoto.id)]
    v = d['visita']
    assert v['status'] == 'feita' and v['quem_fez'] == 'Supervisora Campo'
    assert v['feita_em'] == tempo.fmt(feita_em, '%d/%m/%Y %H:%M') and v['ate'] is None
    assert v['n_nao_conformes'] == 1
    assert v['chamado'] == {'numero': _numero(app_module, cena['chamado_feita']),
                            'status_rotulo': 'Aberto',
                            'url': f"/novo/chamados/{cena['chamado_feita']}"}
    assert v['observacao'] == 'Obs da visita'
    # As fotos continuam servidas pelo servidor, com a legenda de cada uma
    # (a do item leva o texto da pergunta).
    assert [m for _i, m in fotos] == ['livre', 'item']
    assert [(f['url'], f['legenda'], f['alt']) for f in d['fotos']] == [
        (f'/app/visitas/fotos/{fotos[0][0]}', 'Da visita', 'Foto da visita'),
        (f'/app/visitas/fotos/{fotos[1][0]}', 'Qual peça faltou?', 'Foto do item')]
    for f in d['fotos']:
        r = sup.get(f['url'])
        assert r.status_code == 200 and r.mimetype == 'image/png', f['url']
    # Cada resposta vai com o valor gravado e com o que a tela escreve: "Não"
    # (não o código ``nao``) e, sem resposta, "Sem resposta" (não um traço).
    assert [(r['codigo'], r['texto'], r['valor'], r['valor_rotulo']) for r in d['respostas']] == [
        ('uniforme', 'Uniforme completo?', 'nao', 'Não'),
        ('peca', 'Qual peça faltou?', f'Bota {SEGREDO}', f'Bota {SEGREDO}'),
        ('temp', 'Temperatura da câmara', '—', 'Sem resposta'),
        ('piso', 'Estado do piso', 'Limpo', 'Limpo')]
    assert d['itens'] == [] and d['pode_fazer'] is False


# ── Os envios (``acao_app_*`` e ``acao_fazer``) ───────────────────────────

def _estado_da_equipe(app_module):
    from app import db
    from facilities.equipes.models import Cobertura, Presenca
    with app_module.app.app_context():
        db.session.expire_all()
        return (sorted((p.funcionario_id, p.data.isoformat(), p.situacao, p.observacao)
                       for p in Presenca.query.all()),
                sorted((c.presenca_id, c.funcionario_id, c.motivo) for c in Cobertura.query.all()))


def _apagar_presencas(app_module):
    from app import db
    from facilities.equipes.models import Cobertura, Presenca
    with app_module.app.app_context():
        Cobertura.query.delete()
        Presenca.query.delete()
        db.session.commit()


def test_presenca_e_cobertura_gravam_e_recusam(app_module, cena):
    sup = fabrica.entrar(app_module, 'c1d.sup@trino.com')
    hoje = tempo.hoje().isoformat()
    ana, mariana = cena['ana'], cena['mariana']
    volta = '/novo/app/equipe?data=' + hoje

    def escala(k):
        return f"{volta}#escala-{cena[k]}"
    casos = [
        # (o envio, o recado, a volta, as presenças que ficam no banco)
        # A falta SEM cobertura não sai como sucesso mudo: o posto da Ana tem
        # rota, e as tarefas continuam no nome dela até alguém cobrir.
        ({'escala_id': cena['escala'], 'data': hoje, 'situacao': 'faltou'},
         ('warning', f'Ana {SEGREDO}: faltou. Falta sem cobertura: as tarefas da rota de hoje '
                     f'continuam no nome de Ana {SEGREDO} até alguém cobrir. Registre quem '
                     'cobriu.'),
         escala('escala'), [(ana, hoje, 'faltou', None)]),
        # O posto sem rota (a portaria): o aviso só pede a cobertura.
        ({'escala_id': cena['escala2'], 'data': hoje, 'situacao': 'faltou'},
         ('warning', 'Mariana Lima: faltou. Falta sem cobertura: registre quem cobriu, se '
                     'alguém cobriu.'),
         escala('escala2'), [(mariana, hoje, 'faltou', None)]),
        ({'escala_id': cena['escala'], 'data': hoje, 'situacao': 'veio'},
         ('success', f'Ana {SEGREDO}: veio.'), escala('escala'), [(ana, hoje, 'veio', None)]),
        ({'escala_id': cena['escala2'], 'data': hoje, 'situacao': 'atrasou',
          'observacao': 'ônibus'},
         ('success', 'Mariana Lima: atrasou.'), escala('escala2'),
         [(mariana, hoje, 'atrasou', 'ônibus')]),
        # A recusa da regra: nada é gravado.
        ({'escala_id': cena['escala'], 'data': hoje, 'situacao': 'xpto'},
         ('danger', 'Escolha: veio, faltou ou atrasou.'), escala('escala'), []),
    ]
    for dados, (tipo, texto), destino, presencas in casos:
        _apagar_presencas(app_module)
        r, j = _nova(sup, '/api/v1/campo/equipe/presenca', data=dados)
        _confere(r, j, tipo, texto, destino)
        assert _estado_da_equipe(app_module) == (presencas, []), dados
    # Fora da janela, ou data que não é data: a presença é RECUSADA com o
    # motivo e o que fazer, e nada é gravado — antes valia "hoje" em silêncio,
    # e quem lançava o dia 20 gravava a presença no dia de hoje sem saber.
    _apagar_presencas(app_module)
    for data, motivo in (('2001-01-01', 'O dia 01/01/2001 está fora do que esta tela mostra: '),
                         ('31-02-2026', 'O dia da equipe “31-02-2026” não é uma data válida. ')):
        r, j = _nova(sup, '/api/v1/campo/equipe/presenca',
                     data={'escala_id': cena['escala'], 'data': data, 'situacao': 'veio'})
        assert r.status_code == 400 and set(j) == {'error'}, (data, j)
        assert j['error'].startswith(motivo) and j['error'].endswith('e tente de novo.'), j
        assert _estado_da_equipe(app_module) == ([], []), data
    # O formulário antigo saiu: não grava nada.
    _apagar_presencas(app_module)
    _envio_antigo_saiu(sup, '/app/equipe/presenca', data=casos[0][0])
    assert _estado_da_equipe(app_module) == ([], [])
    # Escala que não existe: 404.
    r = sup.post('/api/v1/campo/equipe/presenca', data={'escala_id': '999999'})
    assert r.status_code == 404 and r.is_json
    # A cobertura (e a recusa: quem faltou cobre a si; motivo curto).
    from app import User, db
    from facilities.equipes import servico as eq
    from facilities.equipes.models import EscalaTrabalho
    for dados, (tipo, texto), cobre in (
            ({'funcionario_id': ana, 'motivo': 'atestado'},
             ('danger', 'Quem faltou não cobre a própria falta.'), None),
            ({'funcionario_id': mariana, 'motivo': 'x'},
             ('danger', 'Diga o motivo da cobertura (ex.: atestado, folga trocada).'), None),
            ({'funcionario_id': mariana, 'motivo': 'atestado médico'},
             ('success', 'Cobertura registrada: Mariana Lima.'), (mariana, 'atestado médico'))):
        _apagar_presencas(app_module)
        with app_module.app.app_context():
            p = eq.registrar_presenca(db.session.get(User, cena['sup']),
                                      db.session.get(EscalaTrabalho, cena['escala']),
                                      tempo.hoje(), 'faltou', '')
            db.session.commit()
            prid = p.id
        _envio_antigo_saiu(sup, f'/app/equipe/presencas/{prid}/cobertura', data=dados)
        r, j = _nova(sup, f'/api/v1/campo/equipe/presencas/{prid}/cobertura', data=dados)
        _confere(r, j, tipo, texto, volta)
        presencas, coberturas = _estado_da_equipe(app_module)
        assert presencas == [(ana, hoje, 'faltou', None)], dados
        assert coberturas == ([(prid,) + cobre] if cobre else []), dados


def _estado_dos_materiais(app_module):
    from app import db
    from facilities.materiais.models import MovimentoEstoque, PedidoInsumo
    with app_module.app.app_context():
        db.session.expire_all()
        return (sorted((m.client_id, m.material_id, m.tipo, str(m.quantidade), m.user_id)
                       for m in MovimentoEstoque.query.all()),
                sorted((p.client_id, p.material_id or 0, p.texto or '', p.status,
                        bool(p.foto_key)) for p in PedidoInsumo.query.all()))


def _apagar_lancamentos(app_module, antes):
    """Volta o estoque e os pedidos ao que eram (o consumo e o pedido novos saem)."""
    from app import db
    from facilities.materiais.models import Consumo, MovimentoEstoque, PedidoInsumo
    with app_module.app.app_context():
        movs, peds = antes
        for m in MovimentoEstoque.query.filter(MovimentoEstoque.id.notin_(movs)).all():
            Consumo.query.filter_by(movimento_id=m.id).delete()
            db.session.delete(m)
        PedidoInsumo.query.filter(PedidoInsumo.id.notin_(peds)).delete(synchronize_session=False)
        db.session.commit()


def _ids_dos_materiais(app_module):
    from facilities.materiais.models import MovimentoEstoque, PedidoInsumo
    with app_module.app.app_context():
        return ([m.id for m in MovimentoEstoque.query.all()],
                [p.id for p in PedidoInsumo.query.all()])


def test_consumo_e_pedido_gravam_e_recusam(app_module, cena):
    enc = fabrica.entrar(app_module, 'c1d.enc@trino.com')
    a = cena['local']
    antes = _ids_dos_materiais(app_module)
    movs_antes, pedidos_antes = _estado_dos_materiais(app_module)
    consumo, pedido = '/app/materiais/consumo', '/app/materiais/pedido'
    casos = [
        # (o envio, os dados, o recado, o movimento novo, o pedido novo)
        (consumo, {'client_id': a, 'material_id': cena['detergente'], 'quantidade': '1,5',
                   'chamado_id': cena['chamado'], 'rota_id': cena['rota']},
         ('success', f'Consumo registrado: 1,5 L de Detergente neutro ({LOCAL_A}).'),
         (a, cena['detergente'], 'consumo', Decimal('-1.5'), cena['enc']), None),
        (consumo, {'client_id': a, 'material_id': cena['detergente'], 'quantidade': 'abc'},
         ('danger', 'A quantidade: use só números (ex.: 1,5).'), None, None),
        # A operação da cena não tem gestão ativa: o pedido fica registrado e
        # a tela DIZ que ninguém foi avisado (não um "enviado" que não chegou).
        (pedido, {'client_id': a, 'material_id': '', 'texto': 'saco de lixo 100 L'},
         ('warning', 'Pedido registrado, mas esta operação não tem gestão ativa para '
                     'recebê-lo: ninguém foi avisado. Os administradores foram alertados; '
                     'avise também o seu supervisor por outro meio.'), None,
         (a, 0, 'saco de lixo 100 L', 'aberto', False)),
        (pedido, {'client_id': a, 'material_id': '', 'texto': ''},
         ('danger', 'Diga o que está faltando: escolha o material ou escreva.'), None, None),
    ]
    for envio, dados, (tipo, texto), movimento, novo_pedido in casos:
        _apagar_lancamentos(app_module, antes)
        # O formulário antigo saiu: não lança nada.
        _envio_antigo_saiu(enc, envio, data=dados)
        assert _estado_dos_materiais(app_module) == (movs_antes, pedidos_antes), envio
        r, j = _nova(enc, '/api/v1/campo' + envio.removeprefix('/app'), data=dados)
        _confere(r, j, tipo, texto, '/novo/app/materiais')
        movs, pedidos = _estado_dos_materiais(app_module)
        novos = [m for m in movs if m not in movs_antes]
        assert [(c, m, t, Decimal(q), u) for c, m, t, q, u in novos] == (
            [movimento] if movimento else []), dados
        assert [m for m in movs if m in movs_antes] == movs_antes
        assert pedidos == sorted(pedidos_antes + ([novo_pedido] if novo_pedido else [])), dados
    # Com um gestor ativo na operação o pedido chega a alguém: a tela diz a
    # quem foi e o prazo da resposta. O pedido com foto, no próprio formulário.
    with app_module.app.app_context():
        fabrica.pessoa(app_module, 'c1d.gestor@trino.com', 'pleno', locais=[LOCAL_A])
    _apagar_lancamentos(app_module, antes)
    r, j = _nova(enc, '/api/v1/campo/materiais/pedido', data={
        'client_id': str(a), 'texto': 'papel toalha', 'foto': (io.BytesIO(_png()), 'f.png')},
        content_type='multipart/form-data')
    _confere(r, j, 'success', 'Pedido enviado à gestão da operação. Prazo para a resposta: 48 h.',
             '/novo/app/materiais')
    assert (a, 0, 'papel toalha', 'aberto', True) in _estado_dos_materiais(app_module)[1]
    # O perfil que não lança material: 403.
    with app_module.app.app_context():
        fabrica.pessoa(app_module, 'c1d.dir@trino.com', 'visualizador', locais=[LOCAL_A])
    d = fabrica.entrar(app_module, 'c1d.dir@trino.com')
    dados = casos[0][1]
    estado = _estado_dos_materiais(app_module)
    r = d.post('/api/v1/campo/materiais/consumo', data=dados)
    assert r.status_code == 403 and r.is_json
    assert _estado_dos_materiais(app_module) == estado


def _estado_da_visita(app_module, vid):
    from app import db
    from facilities.visitas.models import Visita, VisitaFoto
    with app_module.app.app_context():
        db.session.expire_all()
        v = db.session.get(Visita, vid)
        return (v.status, v.feita_por, v.respostas_json, v.observacao, v.n_nao_conformes,
                bool(v.chamado_id),
                sorted((f.momento, f.item_codigo) for f in VisitaFoto.query.filter_by(visita_id=vid)))


def _reabrir(app_module, vid):
    from app import db
    from facilities.chamados.models import Chamado, ChamadoAnexo
    from facilities.visitas.models import PREVISTA, Visita, VisitaFoto
    with app_module.app.app_context():
        v = db.session.get(Visita, vid)
        VisitaFoto.query.filter_by(visita_id=vid).delete()
        if v.chamado_id:
            ch = db.session.get(Chamado, v.chamado_id)
            v.chamado_id = None
            db.session.flush()
            ChamadoAnexo.query.filter_by(chamado_id=ch.id).delete()
            for rel in ('historico', 'eventos'):
                for x in list(getattr(ch, rel, []) or []):
                    db.session.delete(x)
            db.session.delete(ch)
        v.status, v.feita_por, v.feita_em, v.versao_id = PREVISTA, None, None, None
        v.respostas_json, v.observacao, v.n_nao_conformes = None, None, 0
        db.session.commit()


def test_registrar_a_visita_grava_e_recusa(app_module, cena):
    from app import db
    from facilities.visitas.models import Visita
    sup = fabrica.entrar(app_module, 'c1d.sup@trino.com')
    vid = cena['visita']
    volta = f'/novo/app/visitas/{vid}'
    prevista = ('prevista', None, None, None, 0, False, [])
    casos = [
        # (as respostas, as fotos, o recado, o que fica no banco)
        ({'r_uniforme': 'sim', 'r_temp': '5', 'r_piso': 'Limpo', 'observacao': 'ok'}, {},
         ('success', 'Visita registrada. Tudo conforme.'),
         ('feita', cena['sup'], {'uniforme': 'sim', 'temp': '5', 'piso': 'Limpo'}, 'ok', 0,
          False, [])),
        # A recusa: falta a pergunta obrigatória; a visita continua aberta.
        ({'r_temp': '5'}, {}, ('danger', 'Responda: "Uniforme completo?".'), prevista),
        # Não conforme, com a foto do item e as fotos livres: abre o chamado.
        ({'r_uniforme': 'nao', 'r_peca': 'bota'}, {'f_item:peca': 1, 'f_livre': 2},
         ('warning', 'Visita registrada. 1 item não conforme: o chamado {numero} foi '
                     'aberto e a gestão foi avisada.'),
         ('feita', cena['sup'], {'uniforme': 'nao', 'peca': 'bota'}, None, 1, True,
          [('item', 'peca'), ('livre', None), ('livre', None)])),
    ]
    for dados, fotos, (tipo, texto), esperado in casos:
        _reabrir(app_module, vid)

        def corpo():
            campos = dict(dados)
            for campo, n in fotos.items():
                campos[campo] = [(io.BytesIO(_png()), f'{campo}{i}.png') for i in range(n)]
            return {'data': campos, 'content_type': 'multipart/form-data'}
        # O formulário antigo saiu: a visita continua como estava.
        _envio_antigo_saiu(sup, f'/app/visitas/{vid}', **corpo())
        assert _estado_da_visita(app_module, vid) == prevista
        r, j = _nova(sup, f'/api/v1/campo/visitas/{vid}', **corpo())
        estado = _estado_da_visita(app_module, vid)
        # O número do chamado aberto é o que o banco deu a ele.
        with app_module.app.app_context():
            v = db.session.get(Visita, vid)
            numero = v.chamado.numero if v.chamado_id else ''
        _confere(r, j, tipo, texto.format(numero=numero), volta)
        respostas = json.loads(estado[2]) if estado[2] else None
        assert estado[:2] + (respostas,) + estado[3:] == esperado, dados
    assert re.fullmatch(r'OS-\d+', numero)
    # Já registrada: a recusa.
    r, j = _nova(sup, f'/api/v1/campo/visitas/{vid}', data={'r_uniforme': 'sim'})
    _confere(r, j, 'danger', 'Esta visita já foi registrada por Supervisora Campo.', volta)
    assert _estado_da_visita(app_module, vid) == estado


# ── Isolamento ────────────────────────────────────────────────────────────

def test_quem_e_de_outro_local_nao_ve_nem_altera_a(app_module, cena):
    with app_module.app.app_context():
        fabrica.pessoa(app_module, 'c1d.supb@trino.com', 'supervisor', locais=[LOCAL_B])
        fabrica.pessoa(app_module, 'c1d.encb@trino.com', 'encarregado', locais=[LOCAL_B])
    supb = fabrica.entrar(app_module, 'c1d.supb@trino.com')
    encb = fabrica.entrar(app_module, 'c1d.encb@trino.com')
    for c, url in ((supb, '/api/v1/campo/equipe'), (supb, '/api/v1/campo/visitas'),
                   (encb, '/api/v1/campo/materiais')):
        r = c.get(url)
        assert r.status_code == 200 and SEGREDO not in r.get_data(as_text=True), url
        assert LOCAL_A not in r.get_data(as_text=True), url
    d = supb.get('/api/v1/campo/equipe').get_json()
    assert [x['nome'] for x in d['locais']] == [LOCAL_B]
    for vid in (cena['visita'], cena['feita']):
        r = supb.get(f'/api/v1/campo/visitas/{vid}')
        assert r.status_code == 403 and SEGREDO not in r.get_data(as_text=True)
    antes = (_estado_da_equipe(app_module), _estado_dos_materiais(app_module),
             _estado_da_visita(app_module, cena['visita']))
    assert supb.post('/api/v1/campo/equipe/presenca', data={
        'escala_id': cena['escala'], 'situacao': 'veio'}).status_code == 403
    assert supb.post(f"/api/v1/campo/equipe/presencas/{cena['falta_ontem']}/cobertura", data={
        'funcionario_id': cena['mariana'], 'motivo': 'atestado'}).status_code == 403
    assert supb.post(f"/api/v1/campo/visitas/{cena['visita']}",
                     data={'r_uniforme': 'sim'}).status_code == 403
    for url in ('/api/v1/campo/materiais/consumo', '/api/v1/campo/materiais/pedido'):
        r = encb.post(url, data={'client_id': cena['local'], 'material_id': cena['detergente'],
                                 'quantidade': '1', 'texto': 'x'})
        assert r.status_code == 403 and r.is_json, url
    assert (_estado_da_equipe(app_module), _estado_dos_materiais(app_module),
            _estado_da_visita(app_module, cena['visita'])) == antes


# ── Os endereços que levam a estas telas ──────────────────────────────────

def test_os_links_levam_as_telas_novas(app_module, cena, auth_client):
    from facilities.telas.cadastros import nova
    with app_module.app.app_context():
        assert nova('/app/equipe') == '/novo/app/equipe'
        assert nova('/app/equipe?data=2026-11-01') == '/novo/app/equipe?data=2026-11-01'
        assert nova('/app/materiais') == '/novo/app/materiais'
        assert nova('/app/visitas') == '/novo/app/visitas'
        assert nova('/app/visitas/7') == '/novo/app/visitas/7'
        # O início do aplicativo: a tela nova, sem a barra do fim.
        assert nova('/app/') == '/novo/app'
        # A foto da visita e o resto do aplicativo continuam onde estão.
        for url in ('/app/visitas/fotos/7', '/app/api/execucoes', '/app/instalar',
                    '/app/materiais/pedidos/1/foto'):
            assert nova(url) == url
    sup = fabrica.entrar(app_module, 'c1d.sup@trino.com')
    d = fabrica.ler(sup, '/api/v1/campo/inicio')
    assert d['equipe'] == '/novo/app/equipe' and d['material'] == '/novo/app/materiais'
    assert d['visitas'] == {'url': '/novo/app/visitas', 'abertas': 1}
    # O endereço antigo de cada tela só leva à nova, com a busca que veio.
    for endereco in ('/app/equipe', '/app/equipe?data=2026-11-01', '/app/materiais',
                     '/app/visitas', f"/app/visitas/{cena['visita']}"):
        _leva_a_nova(sup, endereco)
    a = cena['local']
    # As visitas do local, o chamado aberto pela visita e o painel de demandas.
    d = fabrica.ler(auth_client, f'/api/v1/visitas/locais/{a}')
    assert d['recentes'] and all(v['url'].startswith('/novo/app/visitas/') for v in d['recentes'])
    d = fabrica.ler(auth_client, f"/api/v1/chamados/{cena['chamado_feita']}")
    assert d['chamado']['visita'] == f"/novo/app/visitas/{cena['feita']}"
    itens = fabrica.ler(auth_client, '/api/v1/demandas/')['itens']
    assert [i['link'] for i in itens if i['tipo'] == 'visita'] and all(
        i['link'].startswith('/novo/app/visitas/') for i in itens if i['tipo'] == 'visita')
    # O menu do site leva ao início do aplicativo, não às telas de dentro dele.
    menu = [i['url'] for g in fabrica.ler(auth_client, '/api/v1/eu')['menu'] for i in g['itens']]
    assert [u for u in menu if u.startswith('/novo/app')] == ['/novo/app']
