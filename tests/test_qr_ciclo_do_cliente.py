"""O ciclo de quem usa o QR público (28/12/2026).

* o envio com foto conclui ou diz o motivo e o que fazer — nunca 500, nunca
  tela parada; sem armazenamento, o pedido entra sem a foto;
* "Pedir limpeza" não pede foto nem texto;
* quem resolve decide (voltar para limpar, ou não será realizado neste
  momento) e quem pediu lê a decisão, a hora e o recado no acompanhamento;
  concluído, o recado de fechamento também;
* o elogio avisa a gestão da operação, e só ela.
"""
import io
from datetime import timedelta

import pytest

from facilities import tempo
from facilities.rotas import ocorrencias
from tests import fabrica
from tests.test_chamados import so_resolvem
from tests.test_portal_cliente import liberado  # noqa: F401  (fixture)
from tests.test_rotas_servico import _png


@pytest.fixture()
def cena(app_module):
    from app import db
    with app_module.app.app_context():
        ids = fabrica.estrutura(app_module)
        ids['ana'] = fabrica.pessoa(app_module, 'ana.ciclo@trino.com', 'encarregado',
                                    locais=['Shopping Centro'], nome='Ana Ciclo')
        ids['sup'] = fabrica.pessoa(app_module, 'sup.ciclo@trino.com', 'supervisor',
                                    locais=['Shopping Centro'], nome='Saulo Supervisor')
        ids['coord'] = fabrica.pessoa(app_module, 'coord.ciclo@trino.com', 'pleno',
                                      locais=['Shopping Centro'])
        ids['fora'] = fabrica.pessoa(app_module, 'fora.ciclo@trino.com', 'supervisor',
                                     locais=['Hospital Norte'])
        ids['cli'] = fabrica.cliente(app_module, 'cliente.ciclo@gl.com', ids['cliente'])
        db.session.commit()
        so_resolvem(ids['local'], ids['ana'])
    return ids


def _visitante(app_module):
    return app_module.app.test_client()


def _enviar(c, qr, foto=None, **campos):
    dados = dict(campos)
    if foto is not None:
        dados['foto'] = (io.BytesIO(foto[0]), foto[1])
    return c.post(f'/q/{qr}/ocorrencia', data=dados, content_type='multipart/form-data')


def _ocorrencias(app_module):
    from facilities.rotas.models import OcorrenciaPublica
    with app_module.app.app_context():
        return OcorrenciaPublica.query.count()


def _oc(app_module, oid=None):
    """A ocorrência (a única, ou a ``oid``), solta da sessão para conferir."""
    from app import db
    from facilities.rotas.models import OcorrenciaPublica
    with app_module.app.app_context():
        oc = (db.session.get(OcorrenciaPublica, oid) if oid
              else OcorrenciaPublica.query.one())
        db.session.expunge(oc)
        return oc


def _pedir(app_module, cena, **campos):
    """Um pedido pelo QR; devolve (visitante, endereço do acompanhamento, id)."""
    c = _visitante(app_module)
    r = _enviar(c, cena['qr'], **(campos or {'pedido': 'limpeza'}))
    assert r.status_code == 302, r.get_data(as_text=True)[:400]
    url = r.headers['Location']
    token = url.split('/acompanhar/')[1].split('?')[0]
    with app_module.app.app_context():
        from facilities.rotas.models import OcorrenciaPublica
        oid = OcorrenciaPublica.query.filter_by(token=token).one().id
    return c, url, oid


def _avisos(app_module, uid):
    from facilities.core.models import Notification
    with app_module.app.app_context():
        return [(n.title, n.link) for n in Notification.query.filter_by(user_id=uid)
                .order_by(Notification.id)]


# ── O envio com foto ──────────────────────────────────────────────────────

# Cabeçalho de PNG de verdade e o resto cortado: passa pela conferência do
# cabeçalho e não abre na hora de reduzir.
_PNG_CORTADO = _png()[:41]


@pytest.mark.parametrize('foto,frase', [
    ((b'', 'foto.jpg'), 'A foto chegou vazia (0 KB)'),
    ((b'isto nao e uma imagem', 'foto.jpg'), 'Não deu para ler a foto'),
    ((b'GIF89a' + b'\x00' * 40, 'foto.gif'), 'Não deu para ler a foto'),
    ((_PNG_CORTADO, 'foto.png'), 'Não deu para ler a foto'),
])
def test_foto_recusada_diz_o_motivo_e_nada_e_gravado(app_module, cena, foto, frase):
    r = _enviar(_visitante(app_module), cena['qr'], foto=foto, tipo='sujo',
                texto='piso molhado perto da pia')
    html = r.get_data(as_text=True)
    assert r.status_code == 400 and frase in html, html[:600]
    assert 'o aviso ainda não foi enviado' in html and 'sem escolher foto' in html
    # O que a pessoa marcou e escreveu volta, e a página abre no passo da foto.
    assert 'piso molhado perto da pia</textarea>' in html
    assert 'name="tipo" value="sujo" checked' in html and 'data-passo-inicial="foto"' in html
    assert _ocorrencias(app_module) == 0
    # Sem a foto, o mesmo envio entra.
    assert _enviar(_visitante(app_module), cena['qr'], tipo='sujo').status_code == 302
    assert _ocorrencias(app_module) == 1


def test_foto_grande_demais_e_recusada_com_o_motivo(app_module, cena, monkeypatch):
    monkeypatch.setattr(ocorrencias, 'FOTO_MAX', 20)
    r = _enviar(_visitante(app_module), cena['qr'], foto=(_png(), 'f.png'), tipo='sujo')
    assert r.status_code == 400 and 'A foto é grande demais' in r.get_data(as_text=True)
    assert _ocorrencias(app_module) == 0


@pytest.mark.parametrize('caminho', ['ocorrencia', 'elogio'])
def test_envio_acima_do_limite_do_servidor_responde_na_propria_pagina(app_module, cena,
                                                                      monkeypatch, caminho):
    monkeypatch.setitem(app_module.app.config, 'MAX_CONTENT_LENGTH', 500)
    r = _visitante(app_module).post(
        f"/q/{cena['qr']}/{caminho}", content_type='multipart/form-data',
        data={'tipo': 'sujo', 'nota': '5', 'foto': (io.BytesIO(b'x' * 2000), 'f.jpg')})
    html = r.get_data(as_text=True)
    assert r.status_code == 413
    # A página do QR (não a tela de erro do sistema, com "Voltar ao início").
    assert 'fc-publico' in html and ('A foto é grande demais' in html
                                     or 'comentário mais curto' in html), html[:600]
    assert _ocorrencias(app_module) == 0


@pytest.mark.parametrize('pedido,dito', [({'pedido': 'limpeza'}, 'Recebemos o seu pedido'),
                                         ({'tipo': 'sujo'}, 'Recebemos o seu aviso')])
def test_sem_armazenamento_o_pedido_entra_sem_a_foto_e_a_tela_diz(app_module, cena,
                                                                  monkeypatch, pedido, dito):
    def fora_do_ar(*_a, **_k):
        raise OSError('armazenamento fora do ar')
    monkeypatch.setattr(app_module.app.extensions['facilities_storage'], 'save', fora_do_ar)
    c = _visitante(app_module)
    r = _enviar(c, cena['qr'], foto=(_png(), 'f.png'), **pedido)
    assert r.status_code == 302 and 'sem_foto=1' in r.headers['Location']
    html = c.get(r.headers['Location']).get_data(as_text=True)
    assert f'{dito}, mas a foto não foi guardada' in html and 'Não precisa enviar de novo' in html
    oc = _oc(app_module)
    assert oc.foto_key is None and oc.status == 'aberta'


def test_pedir_limpeza_sem_foto_e_sem_texto(app_module, cena):
    _c, _url, oid = _pedir(app_module, cena, pedido='limpeza')
    oc = _oc(app_module, oid)
    assert (oc.tipo, oc.texto, oc.foto_key, oc.status) == ('limpeza', None, None, 'aberta')
    # Só o tipo do problema, sem texto nem foto, também basta.
    _c, _url, oid = _pedir(app_module, cena, tipo='lixo')
    assert _oc(app_module, oid).texto is None


def test_pedir_limpeza_recusado_volta_ao_passo_do_botao(app_module, cena):
    """Sem JavaScript a pessoa pode escolher a foto e tocar em "Pedir limpeza";
    recusada a foto, a página diz o motivo e abre onde está o botão."""
    r = _enviar(_visitante(app_module), cena['qr'], (b'', 'vazia.png'), pedido='limpeza')
    html = r.get_data(as_text=True)
    assert r.status_code == 400 and 'o aviso ainda não foi enviado' in html
    assert 'data-passo-inicial="escolha"' in html
    assert _ocorrencias(app_module) == 0


def test_outro_problema_pede_o_texto_e_a_pagina_diz_por_que(app_module, cena):
    c = _visitante(app_module)
    pagina = c.get(f"/q/{cena['qr']}").get_data(as_text=True)
    assert 'sem isso a equipe não sabe o que procurar' in pagina
    # Sem "required" no navegador: só o texto escrito já vale, e um campo
    # obrigatório num passo escondido deixava o botão Enviar sem fazer nada.
    assert 'name="tipo"' in pagina and 'required' not in pagina
    r = _enviar(c, cena['qr'], tipo='outro')
    html = r.get_data(as_text=True)
    assert r.status_code == 400 and 'Conte em poucas palavras' in html
    assert 'data-passo-inicial="problema"' in html
    assert _enviar(c, cena['qr'], texto='a porta não fecha').status_code == 302
    assert _oc(app_module).tipo == 'outro'


def test_texto_com_byte_nulo_nao_quebra(app_module, cena):
    _c, _url, oid = _pedir(app_module, cena, tipo='sujo', texto='piso\x00 molhado')
    assert _oc(app_module, oid).texto == 'piso molhado'


# ── A decisão de quem resolve ─────────────────────────────────────────────

def _decidir(c, oid, status=200, **corpo):
    return fabrica.enviar(c, f'/api/v1/rotas/ocorrencias/{oid}/decidir', corpo, status)


def test_voltar_para_limpar_grava_e_aparece_para_quem_pediu(app_module, cena):
    visitante, url, oid = _pedir(app_module, cena)
    assert 'quando a equipe atender' in visitante.get(url).get_data(as_text=True)
    ana = fabrica.entrar(app_module, 'ana.ciclo@trino.com')
    feito = _decidir(ana, oid, decisao='voltar')
    assert 'voltar para limpar' in feito['recados'][0]['texto']
    oc = _oc(app_module, oid)
    assert (oc.status, oc.decisao, oc.decisao_por) == ('em_atendimento', 'voltar', cena['ana'])
    assert oc.atendida_por == cena['ana'] and oc.decisao_em is not None
    assert oc.mensagem_cliente == 'A equipe vai voltar para limpar.'
    html = visitante.get(url).get_data(as_text=True)
    assert 'Resposta da equipe' in html and 'Voltar para limpar' in html
    assert 'A equipe vai voltar para limpar.' in html and 'Em atendimento' in html
    assert tempo.fmt(oc.decisao_em, '%d/%m/%Y às %H:%M') in html
    assert 'Ana Ciclo' not in html                       # página pública sem nomes
    # Com recado próprio, vale o da pessoa.
    _decidir(ana, oid, decisao='voltar', recado='Passo aí às 15h.')
    assert 'Passo aí às 15h.' in visitante.get(url).get_data(as_text=True)


def test_nao_sera_realizado_pede_motivo_e_encerra(app_module, cena):
    visitante, url, oid = _pedir(app_module, cena)
    sup = fabrica.entrar(app_module, 'sup.ciclo@trino.com')
    recusado = _decidir(sup, oid, 400, decisao='nao_agora')
    assert 'o motivo' in recusado['error'] and _oc(app_module, oid).status == 'aberta'
    _decidir(sup, oid, decisao='nao_agora', recado='A área está em obra até sexta.')
    oc = _oc(app_module, oid)
    assert (oc.status, oc.decisao, oc.decisao_por) == ('nao_realizada', 'nao_agora', cena['sup'])
    assert oc.mensagem_cliente == 'A área está em obra até sexta.' and oc.resolvida_em is None
    html = visitante.get(url).get_data(as_text=True)
    assert 'Não será realizado neste momento' in html and 'A área está em obra até sexta.' in html
    assert 'fica aberto até a equipe concluir' not in html and 'Concluído' not in html
    assert 'quando a equipe atender' not in html
    # Sai de "em aberto" e não é atendido, concluído nem decidido de novo.
    with app_module.app.app_context():
        assert oid not in [o.id for o in ocorrencias.abertas([cena['local']])]
        assert not ocorrencias.atrasada(_oc(app_module, oid),
                                        oc.criada_em + timedelta(days=3))
    for acao, corpo in (('atender', {}), ('resolver', {}), ('decidir', {'decisao': 'voltar'})):
        r = sup.post(f'/app/api/ocorrencias/{oid}/{acao}', json=corpo)
        assert r.status_code == 409 and 'não será realizado' in r.get_json()['error'], acao
    assert _oc(app_module, oid).status == 'nao_realizada'
    # Na tela do dia: a situação e a decisão, com o nome de quem decidiu.
    [linha] = [o for o in fabrica.ler(sup, f"/api/v1/rotas/locais/{cena['local']}/dia")
               ['ocorrencias'] if o['id'] == oid]
    assert linha['status'] == 'nao_realizada'
    assert linha['situacao'] == 'Não será realizado neste momento'
    assert 'decidido por Saulo Supervisor: A área está em obra até sexta.' in \
        linha['historico'][-1]


def test_o_aplicativo_de_campo_decide_pela_mesma_regra(app_module, cena):
    _v, _url, oid = _pedir(app_module, cena)
    ana = fabrica.entrar(app_module, 'ana.ciclo@trino.com')
    r = ana.post(f'/app/api/ocorrencias/{oid}/decidir',
                 json={'decisao': 'nao_agora', 'recado': 'Sem material hoje.'})
    assert r.status_code == 200, r.get_data(as_text=True)
    assert r.get_json() == {'ok': True, 'status': 'nao_realizada',
                            'situacao': 'Não será realizado neste momento'}


def test_decidir_tem_a_mesma_permissao_de_atender(app_module, cena, liberado):  # noqa: F811
    _v, _url, oid = _pedir(app_module, cena)
    fora = fabrica.entrar(app_module, 'fora.ciclo@trino.com')
    assert fora.post(f'/app/api/ocorrencias/{oid}/decidir',
                     json={'decisao': 'voltar'}).status_code == 403
    cli = fabrica.entrar_com_codigo(app_module, 'cliente.ciclo@gl.com')
    assert cli.post(f'/app/api/ocorrencias/{oid}/decidir',
                    json={'decisao': 'voltar'}).status_code == 403
    assert _visitante(app_module).post(f'/app/api/ocorrencias/{oid}/decidir',
                                       json={'decisao': 'voltar'}).status_code in (400, 401, 302)
    assert _oc(app_module, oid).status == 'aberta'


@pytest.mark.parametrize('corpo', [
    [{'decisao': 'voltar'}], 'voltar', 7, {'decisao': 5}, {'decisao': ['voltar']},
    {'decisao': 'apagar'}, {'decisao': 'nao_agora', 'recado': {'a': 1}}, {},
])
def test_decisao_com_entrada_estranha_e_400(app_module, cena, corpo):
    _v, _url, oid = _pedir(app_module, cena)
    ana = fabrica.entrar(app_module, 'ana.ciclo@trino.com')
    for url in (f'/app/api/ocorrencias/{oid}/decidir',
                f'/api/v1/rotas/ocorrencias/{oid}/decidir'):
        r = ana.post(url, json=corpo)
        assert r.status_code == 400 and r.get_json()['error'], (url, r.status_code)
    assert _oc(app_module, oid).status == 'aberta'


def test_o_recado_de_fechamento_aparece_no_acompanhamento(app_module, cena):
    visitante, url, oid = _pedir(app_module, cena)
    ana = fabrica.entrar(app_module, 'ana.ciclo@trino.com')
    _decidir(ana, oid, decisao='voltar', recado='Passo aí às 15h.')
    fabrica.enviar(ana, f'/api/v1/rotas/ocorrencias/{oid}/resolver',
                   {'resolucao': 'Piso limpo e seco.'})
    oc = _oc(app_module, oid)
    # O fechamento não apaga o recado da decisão: cada um no seu campo.
    assert (oc.status, oc.mensagem_cliente, oc.resolucao) == (
        'resolvida', 'Passo aí às 15h.', 'Piso limpo e seco.')
    html = visitante.get(url).get_data(as_text=True)
    assert 'Ao concluir' in html and 'Piso limpo e seco.' in html and 'Concluído' in html
    assert 'Voltar para limpar' in html and 'Passo aí às 15h.' in html
    assert html.count('Piso limpo e seco.') == 1
    # Sem decisão antes, o fechamento é o recado para quem pediu.
    outro, url2, oid2 = _pedir(app_module, cena, tipo='lixo')
    fabrica.enviar(ana, f'/api/v1/rotas/ocorrencias/{oid2}/resolver',
                   {'resolucao': 'Lixeira esvaziada.'})
    assert _oc(app_module, oid2).mensagem_cliente == 'Lixeira esvaziada.'
    assert 'Lixeira esvaziada.' in outro.get(url2).get_data(as_text=True)


def test_anotacao_de_antes_da_regra_continua_interna(app_module, cena):
    """O aviso concluído antes de ``mensagem_cliente`` existir guardou uma
    anotação da equipe: ela não passa a aparecer para quem leu o QR."""
    from app import db
    from facilities.rotas.models import OcorrenciaPublica
    visitante, url, oid = _pedir(app_module, cena)
    with app_module.app.app_context():
        oc = db.session.get(OcorrenciaPublica, oid)
        oc.status, oc.resolvida_em, oc.resolvida_por = 'resolvida', oc.criada_em, cena['ana']
        oc.resolucao = 'ANOTACAO-ANTIGA'
        db.session.commit()
    html = visitante.get(url).get_data(as_text=True)
    assert 'ANOTACAO-ANTIGA' not in html and 'Concluído' in html


def test_nao_realizado_na_conta_do_prazo(app_module, cena):
    """Respondido como "não será realizado": parcela própria (a soma das
    parcelas continua igual aos recebidos); com o prazo vencido, conta como
    não cumprido, pela mesma regra do painel."""
    from app import Client, db
    from facilities.rotas import sla
    from facilities.rotas.models import OcorrenciaPublica
    _v, _url, oid = _pedir(app_module, cena, tipo='sujo')
    ana = fabrica.entrar(app_module, 'ana.ciclo@trino.com')
    _decidir(ana, oid, decisao='nao_agora', recado='Em obra.')
    with app_module.app.app_context():
        oc = db.session.get(OcorrenciaPublica, oid)
        loc = db.session.get(Client, cena['local'])
        dia = tempo.local(oc.criada_em).date()
        for agora, medidos, pct in ((oc.criada_em, 0, None),
                                    (oc.prazo + timedelta(minutes=1), 1, 0.0)):
            conta = sla.cumprimento([loc], dia, dia, agora=agora)['total']
            assert conta['recebidos'] == 1 and conta['nao_realizados'] == 1
            assert sum(conta[k] for k, _r in sla.PARCELAS) == conta['recebidos']
            assert (conta['estourados'], conta['em_aberto_no_prazo'], conta['resolvidos']) == \
                (0, 0, 0)
            assert (conta['medidos'], conta['pct']) == (medidos, pct)
            assert '1 não será realizado' in sla.fechamento(conta)
            assert '_nao_cumpridos' not in conta


# ── O elogio avisa a gestão ───────────────────────────────────────────────

def test_elogio_avisa_a_gestao_da_operacao_e_so_ela(app_module, cena):
    r = _visitante(app_module).post(f"/q/{cena['qr']}/elogio",
                                    data={'nota': '4', 'texto': 'Tudo limpo'})
    assert r.status_code == 200 and 'Obrigado!' in r.get_data(as_text=True)
    esperado = [('Elogio: 4 de 5 estrelas', f"/rotas/locais/{cena['local']}/dia")]
    assert _avisos(app_module, cena['sup']) == esperado
    assert _avisos(app_module, cena['coord']) == esperado
    assert _avisos(app_module, cena['fora']) == []
    assert _avisos(app_module, cena['cli']) == []
    assert _avisos(app_module, cena['ana']) == []          # não está escalada no ponto
