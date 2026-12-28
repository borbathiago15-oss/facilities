"""Bloco do técnico, etapa 2 (decisões do dono, 22/10/2026): o que as TELAS
recebem do servidor.

* o início do aplicativo (``/api/v1/campo/inicio``): um cartão por local da
  carteira — leva ao leitor do QR da entrada quando o local tem entrada e a
  pessoa ainda não chegou; diz a hora da chegada depois dela; direto ao turno
  quando o local não tem entrada.
* o "Meu turno" (``/api/v1/campo/turno``): o JSON traz os locais (entrada e
  chegada de hoje), o ``local_id`` e a marca de entrada dos pontos, e o tempo
  previsto das tarefas — o que o aplicativo usa para abrir a tela certa,
  também sem sinal.
* ``/app/api/materiais?local=``: o catálogo para o "Faltou material".
* ``/q/<código>``: "É aqui?", os itens do checklist como problemas, e o POST
  sem tipo grava o tipo "itens" com os itens marcados (só texto: "outro").
"""
import json
import re

from tests import fabrica
from tests.fabrica import ler
from tests.test_tecnico_etapa1 import POSICAO, _entrada
from tests.test_rotas_servico import montar_cena


def _cena(app_module):
    with app_module.app.app_context():
        return montar_cena(app_module)


def _dados_do_turno(c, url='/api/v1/campo/turno'):
    """O JSON do "Meu turno", como a tela recebe."""
    return ler(c, url)['dados']


def _cartao(c, local_id):
    """O cartão do local no início do aplicativo (um por local da carteira)."""
    [cartao] = [x for x in ler(c, '/api/v1/campo/inicio')['turno'] if x['local_id'] == local_id]
    return cartao


def test_inicio_mostra_um_cartao_por_local(app_module):
    cena = _cena(app_module)
    c = fabrica.entrar(app_module, 'ana.rota@trino.com')
    assert c.get('/novo/app').status_code == 200
    # Um cartão por local da carteira (a Ana só tem o Shopping Centro).
    assert [x['local_id'] for x in ler(c, '/api/v1/campo/inicio')['turno']] == [cena['local']]
    turno = f'/novo/app/turno?local={cena["local"]}'
    # Sem ponto de entrada: o turno abre direto.
    cartao = _cartao(c, cena['local'])
    assert (cartao['situacao'], cartao['local'], cartao['url']) == \
        ('sem_entrada', 'Shopping Centro', turno)
    assert cartao['entrada'] is None and cartao['chegou_as'] is None
    with app_module.app.app_context():
        entrada = _entrada(app_module, cena)
        qr_entrada = entrada.codigo_qr
    # Tem entrada e ainda não chegou: o cartão leva ao leitor do QR e diz qual
    # é a entrada.
    cartao = _cartao(c, cena['local'])
    assert (cartao['situacao'], cartao['entrada'], cartao['url']) == \
        ('sem_chegada', 'Portaria', '/novo/app/ler-qr')
    assert cartao['chegou_as'] is None
    # Sem a posição do celular a chegada não é registrada: o cartão continua
    # pedindo o QR da entrada.
    r = c.post('/app/api/chegada', json={'ponto': qr_entrada})
    assert r.status_code == 409 and r.get_json()['motivo'] == 'sem_localizacao'
    assert _cartao(c, cena['local'])['situacao'] == 'sem_chegada'
    # Chegou (confirmou, com a posição): o cartão diz a hora e leva ao turno.
    r = c.post('/app/api/chegada', json={'ponto': qr_entrada, 'gps': POSICAO})
    assert r.status_code == 201
    cartao = _cartao(c, cena['local'])
    assert (cartao['situacao'], cartao['local'], cartao['url']) == \
        ('chegou', 'Shopping Centro', turno)
    assert cartao['chegou_as'] == r.get_json()['chegada']['hora']
    # O dia da chegada vai junto: a do turno da noite é de ontem, e a tela
    # só escreve "hoje" no que é de hoje.
    assert cartao['chegou_dia'] == r.get_json()['chegada']['data']


def test_turno_leva_os_locais_as_entradas_e_o_tempo_previsto(app_module):
    cena = _cena(app_module)
    from app import db
    from facilities.rotas.models import RotaItem
    with app_module.app.app_context():
        db.session.get(RotaItem, cena['item']).tempo_previsto_min = 30
        db.session.commit()
    c = fabrica.entrar(app_module, 'ana.rota@trino.com')
    dados = _dados_do_turno(c)
    assert dados['locais'] == [{'id': cena['local'], 'nome': 'Shopping Centro', 'entrada': None,
                                'entrada_nome': None, 'chegada': None}]
    assert dados['pontos'][cena['qr']]['local_id'] == cena['local']
    assert dados['pontos'][cena['qr']]['entrada'] is False
    for t in dados['tarefas']:
        assert t['local_id'] == cena['local'] and t['tempo_previsto_min'] == 30
    assert dados['motivos_nao_feito']['faltou_material'] == 'Faltou material'
    assert dados['motivos_nao_feito_ordem'] == ['faltou_material', 'equipamento', 'sem_acesso', 'outro']
    assert dados['motivos_atraso_ordem'][-1] == 'outro'
    assert 'entradas' not in dados
    with app_module.app.app_context():
        entrada = _entrada(app_module, cena)
        qr_entrada = entrada.codigo_qr
    assert c.post('/app/api/chegada', json={'ponto': qr_entrada, 'gps': POSICAO}).status_code == 201
    dados = _dados_do_turno(c, f'/api/v1/campo/turno?local={cena["local"]}')
    local = dados['locais'][0]
    assert local['entrada'] == qr_entrada and local['entrada_nome'] == 'Portaria'
    assert local['chegada'] and re.match(r'\d\d:\d\d$', local['chegada']['hora'])
    assert dados['pontos'][qr_entrada]['entrada'] is True
    # A tela tem o endereço do leitor para o botão "Ler o QR".
    assert ler(c, '/api/v1/campo/turno')['links']['ler_qr'] == '/novo/app/ler-qr'
    assert c.get(f'/novo/app/turno?local={cena["local"]}').status_code == 200


def test_api_de_materiais_do_local(app_module):
    cena = _cena(app_module)
    with app_module.app.app_context():
        from app import db
        from facilities.materiais import servico as materiais
        sabao = materiais.salvar_material(None, {'nome': 'Sabão em pó', 'unidade': 'kg'})
        pano = materiais.salvar_material(None, {'nome': 'Pano de chão', 'unidade': 'un'})
        materiais.salvar_material(None, {'nome': 'Água sanitária', 'unidade': 'L'})
        admin = app_module.User.query.filter_by(email='admin@grupotrino.com.br').one()
        materiais.movimentar(admin, fabrica.local(), {'material_id': pano.id, 'quantidade': '3'},
                             'entrada')
        db.session.commit()
        fora = fabrica.local('Hospital Norte').id
        ids = (pano.id, sabao.id)
    c = fabrica.entrar(app_module, 'ana.rota@trino.com')
    lista = c.get(f"/app/api/materiais?local={cena['local']}").get_json()
    # Primeiro o que o local já tem em estoque, depois o resto do catálogo.
    assert lista[0] == {'id': ids[0], 'nome': 'Pano de chão', 'unidade': 'un', 'no_local': True}
    assert [m['nome'] for m in lista[1:]] == ['Água sanitária', 'Sabão em pó']
    assert not any(m['no_local'] for m in lista[1:])
    assert c.get(f'/app/api/materiais?local={fora}').status_code == 403
    assert c.get('/app/api/materiais').status_code == 400


def test_pagina_publica_pergunta_e_aqui_e_lista_os_itens(app_module):
    cena = _cena(app_module)
    c = app_module.app.test_client()
    html = c.get(f"/q/{cena['qr']}").get_data(as_text=True)
    assert 'Você está no Porta do banheiro · Shopping Centro. É aqui?' in html
    assert 'data-passo="lugar"' in html and 'data-passo="problema"' in html \
        and 'data-passo="foto"' in html
    assert '>Sim<' in html and 'Não, voltar' in html
    # Os itens do checklist do ponto, como caixas; os tipos de antes não aparecem.
    assert 'name="itens" value="papel_higienico_reposto"' in html
    assert 'Problema: Papel higiênico reposto?' in html
    assert 'name="tipo"' not in html and 'Local sujo' not in html
    assert 'Outro (escreva)' in html and 'name="site"' in html      # campo-isca
    assert 'js/publico-qr.js' in html and 'Não pedimos seu nome' in html
    # Ponto sem checklist: os tipos de antes, menos o "itens".
    with app_module.app.app_context():
        from facilities.cadastros import servico as cad
        solto = cad.salvar_ponto(fabrica.local(), None, {'nome': 'Copa', 'ambiente_id':
                                                         cena['ambiente']}, None)
        from app import db
        db.session.commit()
        qr_solto = solto.codigo_qr
    html = c.get(f'/q/{qr_solto}').get_data(as_text=True)
    assert 'name="tipo" value="sujo"' in html and 'name="itens"' not in html
    assert 'Itens do checklist' not in html


def test_post_publico_sem_tipo_grava_os_itens(app_module):
    cena = _cena(app_module)
    from facilities.rotas.models import OcorrenciaPublica
    c = app_module.app.test_client()
    r = c.post(f"/q/{cena['qr']}/ocorrencia",
               data={'itens': ['papel_higienico_reposto', 'mictorios'], 'texto': ''},
               content_type='multipart/form-data')
    assert r.status_code == 302, r.get_data(as_text=True)[:300]
    with app_module.app.app_context():
        oc = OcorrenciaPublica.query.one()
        assert oc.tipo == 'itens' and oc.itens == ['papel_higienico_reposto', 'mictorios']
        assert json.loads(oc.itens_json) == ['papel_higienico_reposto', 'mictorios']
        assert oc.texto is None and oc.autor_id is None
    html = c.get(r.headers['Location']).get_data(as_text=True)
    # O que foi marcado, em palavras (27/10/2026) — não o "Itens do checklist".
    assert 'Itens do checklist' not in html and 'Mictórios' in html and 'Recebida' in html
    # Só o texto: "outro". Nada: recusado com a mensagem da tela.
    r = c.post(f"/q/{cena['qr']}/ocorrencia", data={'texto': 'Porta não fecha'},
               content_type='multipart/form-data')
    assert r.status_code == 302
    with app_module.app.app_context():
        assert OcorrenciaPublica.query.filter_by(tipo='outro').one().texto == 'Porta não fecha'
    r = c.post(f"/q/{cena['qr']}/ocorrencia", data={'texto': ''}, content_type='multipart/form-data')
    assert r.status_code == 400 and 'Marque o que está acontecendo' in r.get_data(as_text=True)
    # O tipo de antes continua aceito (ponto sem checklist, formulário antigo).
    r = c.post(f"/q/{cena['qr']}/ocorrencia", data={'tipo': 'sujo'}, content_type='multipart/form-data')
    assert r.status_code == 302

