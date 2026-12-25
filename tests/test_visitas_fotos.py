"""Fase 10 — fotos na visita de supervisão.

Decisões do dono: a visita obedece ao que o checklist pede (antes, depois,
por item) e aceita até 5 fotos livres; com não conformidade, as fotos vão
para o chamado como foto de "antes"; o cliente vê as visitas feitas, com as
fotos, no portal (o nome de quem fez segue o interruptor R5).
"""
import io

import pytest

from facilities import tempo
from tests import fabrica
from tests.test_rotas_servico import Arquivo, _png


@pytest.fixture()
def cena(app_module):
    from app import db
    from facilities.rotas import servico as rotas
    from facilities.visitas import servico
    with app_module.app.app_context():
        ids = fabrica.estrutura(app_module)
        loc = fabrica.local()
        ids['sup'] = fabrica.pessoa(app_module, 'sup.foto@trino.com', 'supervisor',
                                    locais=['Shopping Centro'], nome='Sueli Supervisora')
        ids['fora'] = fabrica.pessoa(app_module, 'fora.foto@trino.com', 'supervisor',
                                     locais=['Hospital Norte'])
        coord = fabrica.pessoa(app_module, 'coord.foto@trino.com', 'pleno',
                               locais=['Shopping Centro'])
        m = rotas.criar_modelo(loc.id, {'nome': 'Qualidade com foto'}, None)
        rotas.publicar(m, rotas.normalizar_itens([
            {'texto': 'Extintor no lugar?', 'tipo': 'sim_nao', 'obrigatorio': True,
             'problema_se': 'nao', 'exige_foto': True}]), {'exige_foto_depois': '1'}, None)
        from app import User
        servico.salvar_programada(loc, None, {
            'nome': 'Visita com foto', 'modelo_id': str(m.id), 'intervalo_dias': '7',
            'proxima_em': tempo.hoje().isoformat(), 'supervisor_id': str(ids['sup'])},
            db.session.get(User, coord))
        servico.gerar_visitas(tempo.hoje())
        db.session.commit()
        from facilities.visitas.models import Visita
        ids['visita'] = Visita.query.one().id
        ids['item'] = rotas.normalizar_itens([{'texto': 'Extintor no lugar?'}])[0]['codigo']
    return ids


def _registrar(app_module, cena, resposta='sim', fotos=None):
    from app import User, db
    from facilities.visitas import servico
    from facilities.visitas.models import Visita
    with app_module.app.app_context():
        v = db.session.get(Visita, cena['visita'])
        servico.registrar(db.session.get(User, cena['sup']), v, {cena['item']: resposta},
                          fotos=fotos)
        db.session.commit()
        return v.id


def test_foto_que_o_checklist_pede_e_obrigatoria(app_module, cena):
    from facilities.visitas.servico import RegraDaVisita
    item = f"item:{cena['item']}"
    with pytest.raises(RegraDaVisita, match='foto'):
        _registrar(app_module, cena, fotos={'depois': [Arquivo()]})
    with pytest.raises(RegraDaVisita, match='DEPOIS'):
        _registrar(app_module, cena, fotos={item: [Arquivo()]})
    with pytest.raises(RegraDaVisita, match='não é imagem'):
        _registrar(app_module, cena, fotos={item: [Arquivo(b'nao sou foto', 'x.png')],
                                            'depois': [Arquivo()]})
    with pytest.raises(RegraDaVisita, match='5 fotos'):
        _registrar(app_module, cena, fotos={item: [Arquivo()], 'depois': [Arquivo()],
                                            'livre': [Arquivo() for _ in range(6)]})
    from app import db
    from facilities.visitas.models import Visita, VisitaFoto
    with app_module.app.app_context():
        assert db.session.get(Visita, cena['visita']).status == 'prevista'
        assert VisitaFoto.query.count() == 0
    _registrar(app_module, cena, fotos={item: [Arquivo()], 'depois': [Arquivo()],
                                        'livre': [Arquivo(), Arquivo()]})
    with app_module.app.app_context():
        assert sorted(f.momento for f in VisitaFoto.query) == ['depois', 'item', 'livre',
                                                                'livre']


def test_nao_conforme_leva_as_fotos_ao_chamado(app_module, cena):
    from app import db
    from facilities.chamados.models import ChamadoAnexo
    from facilities.visitas.models import Visita
    item = f"item:{cena['item']}"
    _registrar(app_module, cena, 'nao', fotos={item: [Arquivo()], 'depois': [Arquivo()],
                                               'livre': [Arquivo()]})
    with app_module.app.app_context():
        v = db.session.get(Visita, cena['visita'])
        anexos = ChamadoAnexo.query.filter_by(chamado_id=v.chamado_id).all()
        assert len(anexos) == 3 and {a.momento for a in anexos} == {'antes'}
        assert {a.storage_key for a in anexos} == {f.storage_key for f in v.fotos}
        aid = anexos[0].id
    coord = fabrica.entrar(app_module, 'coord.foto@trino.com')
    r = coord.get(f'/chamados/anexos/{aid}')
    assert r.status_code == 200 and r.mimetype == 'image/png'


def test_a_foto_da_visita_segue_a_carteira(app_module, cena):
    from facilities.visitas.models import VisitaFoto
    item = f"item:{cena['item']}"
    _registrar(app_module, cena, fotos={item: [Arquivo()], 'depois': [Arquivo()]})
    with app_module.app.app_context():
        fid = VisitaFoto.query.first().id
    sup = fabrica.entrar(app_module, 'sup.foto@trino.com')
    # A tela da visita feita mostra as fotos, cada uma no endereço que o
    # servidor continua servindo.
    d = fabrica.ler(sup, f"/api/v1/campo/visitas/{cena['visita']}")
    assert d['visita']['status'] == 'feita' and len(d['fotos']) == 2
    assert f'/app/visitas/fotos/{fid}' in [f['url'] for f in d['fotos']]
    assert sorted((f['alt'], f['legenda']) for f in d['fotos']) == [
        ('Foto depois', 'Depois'), ('Foto do item', 'Extintor no lugar?')]
    for f in d['fotos']:
        r = sup.get(f['url'])
        assert r.status_code == 200 and r.mimetype == 'image/png'
    fora = fabrica.entrar(app_module, 'fora.foto@trino.com')
    assert fora.get(f'/app/visitas/fotos/{fid}').status_code == 403
    r = fora.get(f"/api/v1/campo/visitas/{cena['visita']}")
    assert r.status_code == 403 and '/app/visitas/fotos/' not in r.get_data(as_text=True)


def test_tela_manda_as_fotos_pelo_formulario(app_module, cena):
    from app import db
    from facilities.visitas.models import Visita
    sup = fabrica.entrar(app_module, 'sup.foto@trino.com')
    url = f"/api/v1/campo/visitas/{cena['visita']}"
    tela = f"/novo/app/visitas/{cena['visita']}"
    assert sup.get(tela).status_code == 200
    # O que a tela recebe para pedir as fotos: a do item, a de depois (a de
    # antes este checklist não pede) e as livres.
    d = fabrica.ler(sup, url)
    assert d['pode_fazer'] is True
    assert d['exige_foto_depois'] is True and d['exige_foto_antes'] is False
    assert [(i['codigo'], i['texto'], i['exige_foto']) for i in d['itens']] == [
        (cena['item'], 'Extintor no lugar?', True)]
    assert d['fotos'] == []
    # Sem a foto que o checklist pede, a regra recusa e nada é gravado.
    corpo = fabrica.enviar(sup, url, {f"r_{cena['item']}": 'sim'}, 400,
                           content_type='multipart/form-data')
    assert 'foto' in corpo['error']
    with app_module.app.app_context():
        v = db.session.get(Visita, cena['visita'])
        assert v.status == 'prevista' and len(v.fotos) == 0
    corpo = fabrica.enviar(sup, url, {
        f"r_{cena['item']}": 'sim', f"f_item:{cena['item']}": (io.BytesIO(_png()), 'a.png'),
        'f_depois': (io.BytesIO(_png()), 'b.png'),
        'f_livre': [(io.BytesIO(_png()), 'c.png'), (io.BytesIO(_png()), 'd.png')]},
        content_type='multipart/form-data')
    assert corpo['recados'] == [{'tipo': 'success', 'texto': 'Visita registrada. Tudo conforme.'}]
    assert corpo['destino'] == tela
    with app_module.app.app_context():
        v = db.session.get(Visita, cena['visita'])
        assert v.status == 'feita' and len(v.fotos) == 4
        assert sorted(f.momento for f in v.fotos) == ['depois', 'item', 'livre', 'livre']
    d = fabrica.ler(sup, url)
    assert d['pode_fazer'] is False
    assert sorted(f['legenda'] for f in d['fotos']) == ['Da visita', 'Da visita', 'Depois',
                                                        'Extintor no lugar?']
    # O envio antigo não existe mais; o endereço antigo só leva à tela.
    assert sup.post(f"/app/visitas/{cena['visita']}",
                    data={f"r_{cena['item']}": 'sim'}).status_code in (404, 405)
    r = sup.get(f"/app/visitas/{cena['visita']}")
    assert r.status_code == 302 and r.headers['Location'] == tela


def test_cliente_ve_a_visita_com_fotos_no_portal(app_module, cena):
    from app import db
    from facilities.cadastros.models import Contratante
    from facilities.visitas.models import VisitaFoto
    item = f"item:{cena['item']}"
    _registrar(app_module, cena, fotos={item: [Arquivo()], 'depois': [Arquivo()]})
    app_module.app.config['CLIENTE_EXTERNO_LIBERADO'] = True
    with app_module.app.app_context():
        fabrica.cliente(app_module, 'cli.foto@gl.com', cena['cliente'])
        fid = VisitaFoto.query.first().id
    c = fabrica.entrar_com_codigo(app_module, 'cli.foto@gl.com')
    url = f"/api/v1/cliente/locais/{cena['local']}"
    assert c.get(f"/novo/cliente/locais/{cena['local']}").status_code == 200
    r = c.get(url)
    assert r.status_code == 200 and 'Sueli Supervisora' not in r.get_data(as_text=True)
    [v] = r.get_json()['visitas']
    assert v['id'] == cena['visita'] and v['nome'] == 'Visita com foto'
    assert v['nao_conformes'] == 0
    # Quem fez aparece pelo cargo, não pelo nome (interruptor R5 desligado).
    assert v['detalhe'].endswith(' · Supervisor')
    assert len(v['fotos']) == 2
    assert f'/cliente/fotos/visita/{fid}' in [f['url'] for f in v['fotos']]
    for f in v['fotos']:
        foto = c.get(f['url'])
        assert foto.status_code == 200 and foto.mimetype == 'image/png'
    with app_module.app.app_context():
        db.session.get(Contratante, cena['cliente']).mostrar_nome_executor = True
        db.session.commit()
    [v] = fabrica.ler(c, url)['visitas']
    assert v['detalhe'].endswith(' · Sueli Supervisora')


def test_cliente_de_outro_contratante_nao_ve_a_foto(app_module, cena):
    from app import db
    from facilities.cadastros import servico as cad
    from facilities.visitas.models import VisitaFoto
    item = f"item:{cena['item']}"
    _registrar(app_module, cena, fotos={item: [Arquivo()], 'depois': [Arquivo()]})
    app_module.app.config['CLIENTE_EXTERNO_LIBERADO'] = True
    with app_module.app.app_context():
        emp = cad.salvar_empresa(None, {'nome': 'Outra'}, None)
        hn = cad.salvar_contratante(None, {'nome': 'Grupo HN', 'empresa_id': emp.id}, None)
        db.session.commit()
        fabrica.cliente(app_module, 'cli.hn@hn.com', hn.id)
        fid = VisitaFoto.query.first().id
    c = fabrica.entrar_com_codigo(app_module, 'cli.hn@hn.com')
    assert c.get(f'/cliente/fotos/visita/{fid}').status_code == 404
