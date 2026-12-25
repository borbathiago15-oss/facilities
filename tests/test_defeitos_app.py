"""Defeitos do aplicativo corrigidos em 21/10/2026, para não voltarem.

* o service worker tinha dois tratadores de push: cada aviso virava duas
  notificações (a primeira vazia) e o toque abria duas telas;
* ao subir UMA execução guardada sem sinal, todas as tarefas do aparelho
  passavam a "Enviada";
* o encarregado via, em Demandas, um link para a tela "Hoje" do local, que
  é da gestão (403); o supervisor via "Pontos e QR do local" sem poder abrir;
* o Chart.js (205 KB) carregava em toda tela, inclusive no celular do posto.
"""
import os
import re

from tests import fabrica

RAIZ = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


def _arquivo(*partes):
    with open(os.path.join(RAIZ, 'facilities', *partes), encoding='utf-8') as f:
        return f.read()


def _fonte(*partes):
    """Um arquivo das telas novas (React), de onde elas são compiladas."""
    with open(os.path.join(RAIZ, 'frontend', 'src', *partes), encoding='utf-8') as f:
        return f.read()


def test_service_worker_trata_o_push_uma_vez_so():
    sw = _arquivo('static', 'pwa', 'sw.js')
    assert sw.count("addEventListener('push'") == 1
    assert sw.count("addEventListener('notificationclick'") == 1
    # O servidor manda {titulo, texto, link, marca} (core/push.py).
    assert 'd.texto' in sw and 'd.corpo' not in sw


def test_fila_marca_enviada_so_a_tarefa_que_subiu():
    # A fila (servida pelo servidor) diz QUAL tarefa subiu…
    assert "tarefa_id: it.tarefa_id" in _arquivo('static', 'js', 'fila-offline.js')
    # …e o "Meu turno" (tela nova) marca só essa.
    tsx = _fonte('campo', 'turno', 'Turno.tsx')
    bloco = re.search(r"const subiu = \(ev: Event\) => \{.*?"
                      r"addEventListener\('trino-fila:enviado', subiu\);", tsx, re.S).group(0)
    assert "f[d.tarefa_id] = 'Enviada'" in bloco
    # Item guardado por uma versão anterior (sem tarefa_id) não fica preso.
    assert "f[k] === 'Guardada no aparelho'" in bloco
    # E o servidor manda: tarefa já registrada apaga a marca local.
    assert ("if (t.status !== 'prevista') desmarcarFeita(dados.usuario, t.id)"
            in _fonte('campo', 'turno', 'regras.ts'))
    assert 'apagarMarcasVencidas(dados)' in tsx


def test_chart_js_so_no_painel_da_passagem():
    # Nenhuma página do servidor carrega o Chart.js: nem a base, nem a casca
    # das telas novas.
    for pasta, _, nomes in os.walk(os.path.join(RAIZ, 'facilities', 'templates')):
        for nome in nomes:
            with open(os.path.join(pasta, nome), encoding='utf-8') as f:
                assert 'chart.umd' not in f.read(), nome
    # Quem carrega é o painel da passagem, só quando abre.
    assert "s.src = '/static/vendor/chart/chart.umd.min.js';" in _fonte('passagem', 'graficos.ts')
    assert os.path.isfile(os.path.join(RAIZ, 'facilities', 'static', 'vendor', 'chart',
                                       'chart.umd.min.js'))
    raiz = os.path.join(RAIZ, 'frontend', 'src')
    usam = []
    for pasta, _, nomes in os.walk(raiz):
        for nome in nomes:
            if nome.endswith(('.ts', '.tsx')) and '.test.' not in nome:
                with open(os.path.join(pasta, nome), encoding='utf-8') as f:
                    if 'carregarChart()' in f.read():
                        usam.append(os.path.relpath(os.path.join(pasta, nome), raiz))
    assert sorted(usam) == ['passagem/Painel.tsx', 'passagem/graficos.ts']


def test_encarregado_nao_recebe_link_que_da_403(app_module):
    from app import db
    from facilities.rotas import ocorrencias
    from facilities.cadastros.models import PontoInspecao
    with app_module.app.app_context():
        ids = fabrica.estrutura(app_module)
        ocorrencias.abrir(db.session.get(PontoInspecao, ids['ponto']), 'outro', 'Vazamento')
        db.session.commit()
        fabrica.pessoa(app_module, 'enc.def@trino.com', 'encarregado', locais=['Shopping Centro'])
        fabrica.pessoa(app_module, 'sup.def@trino.com', 'supervisor', locais=['Shopping Centro'])
        cid = ids['local']
    aviso = 'Outro problema · Banheiro masculino 2º andar · Porta do banheiro'
    hoje_do_local = f'/novo/rotas/locais/{cid}/dia'
    enc = fabrica.entrar(app_module, 'enc.def@trino.com')
    # A tela "Hoje" do local é da gestão: o encarregado não entra…
    assert enc.get(hoje_do_local).status_code == 403
    # …então o aviso do público leva ao aplicativo, que ele abre.
    for api, lista in (('/api/v1/demandas/', 'itens'), ('/api/v1/inicio', 'primeiro')):
        r = enc.get(api)
        assert r.status_code == 200, api
        assert [(i['titulo'], i['link']) for i in r.get_json()[lista]] == [(aviso, '/novo/app')]
        assert f'/rotas/locais/{cid}/dia' not in r.get_data(as_text=True), api
    assert enc.get('/novo/app').status_code == 200
    # O supervisor, que abre a "Hoje", recebe o link dela.
    sup = fabrica.entrar(app_module, 'sup.def@trino.com')
    itens = fabrica.ler(sup, '/api/v1/demandas/')['itens']
    assert [(i['titulo'], i['link']) for i in itens] == [(aviso, hoje_do_local)]
    assert sup.get(hoje_do_local).status_code == 200
    # "Pontos e QR do local" é do cadastro, que o supervisor não abre: a tela
    # das rotas do local não mostra o link (``ve_estrutura``).
    d = fabrica.ler(sup, f'/api/v1/rotas/locais/{cid}')
    assert d['ve_estrutura'] is False
    assert sup.get(f'/novo/cadastros/locais/{cid}').status_code == 403
    assert sup.get(f'/api/v1/cadastros/locais/{cid}').status_code == 403
    linhas = [l.strip() for l in _fonte('rotas', 'Inicio.tsx').splitlines()
              if 'Pontos e QR do local' in l]
    assert len(linhas) == 1 and linhas[0].startswith('{dados.ve_estrutura && ')
