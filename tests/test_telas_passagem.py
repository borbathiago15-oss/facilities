"""A Passagem de turno nas telas (``/api/v1/passagem/...``, Fase 2a).

* sem login, 401 em JSON; as páginas (``/novo/...``) pedem login;
* a nova passagem: o que ``passagem.rotas.contexto_turno`` monta — os
  modelos, os turnos já encerrados, as pendências e o turno anterior de cada
  área;
* a leitura: o que ``contexto_ver_turno`` monta — checklist, provas,
  pendências, ocorrências, correção;
* a porta, perfil a perfil: a diretoria (só leitura) não abre a nova
  passagem e lê a passagem lançada; quem é de outro local não vê a passagem
  de A, nem pelo id;
* os endereços da passagem apontam para as telas (``/novo``); o endereço
  antigo de cada uma só leva à tela (Fase 6b.2: as páginas do servidor
  saíram). Os valores esperados são os que as páginas antigas mostravam.
"""
import io
import json

import pytest

from facilities import tempo
from tests import fabrica

LOCAL_A, LOCAL_B = fabrica.CONTRATOS_SEMEADOS[0], fabrica.CONTRATOS_SEMEADOS[1]
SEGREDO = 'SEGREDO-DA-PASSAGEM-A'


def _png():
    import struct
    import zlib

    def bloco(tipo, dados):
        c = tipo + dados
        return struct.pack('>I', len(dados)) + c + struct.pack('>I', zlib.crc32(c))
    return (b'\x89PNG\r\n\x1a\n' + bloco(b'IHDR', struct.pack('>IIBBBBB', 1, 1, 8, 2, 0, 0, 0))
            + bloco(b'IDAT', zlib.compress(b'\x00\x0a\x78\x1e')) + bloco(b'IEND', b''))


@pytest.fixture()
def cena(app_module):
    """O local A com uma área, um modelo (rotina + número), uma passagem
    encerrada com ocorrência, pendência e foto, e uma pendência aberta."""
    from app import db
    from facilities.passagem.models import DiarioArea, DiarioConfiguracao
    with app_module.app.app_context():
        a = fabrica.local(LOCAL_A).id
        admin = app_module.User.query.filter_by(email='admin@grupotrino.com.br').one()
        area = DiarioArea(client_id=a, nome='Expedição', ativo=True, created_by=admin.id)
        db.session.add(area)
        db.session.flush()
        cfg = DiarioConfiguracao(
            client_id=a, area_id=area.id, nome='Expedição — rotina',
            turnos_json=json.dumps([{'nome': '1º Turno'}, {'nome': '2º Turno'}]),
            campos_json=json.dumps([{'nome': 'Volumes', 'codigo': 'vol', 'tipo': 'numero'}]),
            atividades_json=json.dumps([{'nome': 'Doca limpa', 'codigo': 'doca'}]),
            tipos_ocorrencia_json=json.dumps([{'nome': 'Avaria'}]), ativo=True, created_by=admin.id)
        db.session.add(cfg)
        db.session.commit()
        ids = {'local': a, 'cfg': cfg.id, 'area': area.id}
        fabrica.pessoa(app_module, 'passagem.ana@trino.com', 'encarregado', locais=[LOCAL_A],
                       nome='Ana Passagem')
    ana = fabrica.entrar(app_module, 'passagem.ana@trino.com')
    r = ana.post('/passagem-de-turno/api/turnos', json={
        'client_id': a, 'configuracao_id': ids['cfg'], 'data_turno': tempo.hoje().isoformat(),
        'turno': '1º Turno', 'dados': {'atividade:doca': {'concluido': True, 'observacao': 'Varrida'},
                                       'vol': '42'},
        'observacao': f'Observação {SEGREDO}',
        'ocorrencias': [{'tipo': 'Avaria', 'referencia': 'NF 9', 'descricao': f'Pallet {SEGREDO}',
                         'gravidade': 'critica'}],
        'pendencias': [{'titulo': f'Devolução {SEGREDO}', 'referencia': 'NF 10', 'prioridade': 'alta'}],
        'finalizar': True})
    assert r.status_code == 201, r.get_data(as_text=True)
    ids['turno'] = r.get_json()['id']
    r = ana.post(f"/passagem-de-turno/api/turnos/{ids['turno']}/anexos",
                 data={'atividade': 'doca', 'arquivo': (io.BytesIO(_png()), 'doca.png')},
                 content_type='multipart/form-data')
    assert r.status_code in (200, 201), r.get_data(as_text=True)
    ids['ana'] = ana
    return ids


def test_pede_login(client):
    for url in ('/api/v1/passagem/turno', '/api/v1/passagem/turno/1'):
        r = client.get(url)
        assert r.status_code == 401 and r.is_json
    for url in ('/novo/passagem-de-turno/turno', '/novo/passagem-de-turno/turno/1'):
        r = client.get(url)
        assert r.status_code == 302 and '/login' in r.headers['Location']


# O modelo da cena, como a tela o recebe (``passagem.rotas._config_payload``):
# a rotina e o número viram as perguntas, na ordem.
def _modelo_da_cena(cena):
    return {
        'id': cena['cfg'], 'client_id': cena['local'], 'nome': 'Expedição — rotina',
        'area_id': cena['area'], 'descricao': '', 'ativo': True,
        'turnos': [{'nome': '1º Turno'}, {'nome': '2º Turno'}],
        'campos': [{'nome': 'Volumes', 'codigo': 'vol', 'tipo': 'numero'}],
        'atividades': [{'nome': 'Doca limpa', 'codigo': 'doca'}],
        'perguntas': [
            {'nome': 'Doca limpa', 'codigo': 'doca', 'tipo': 'sim_nao', 'obrigatorio': True, 'ordem': 0},
            {'nome': 'Volumes', 'codigo': 'vol', 'tipo': 'numero', 'obrigatorio': False, 'opcoes': [],
             'ordem': 1}],
        'tipos_ocorrencia': [{'nome': 'Avaria'}]}


def _no_banco(app_module, cena):
    """Os ids do que a cena lançou: as pendências em aberto do local (da mais
    velha para a mais nova) e as fotos da passagem."""
    from facilities.passagem.models import DiarioAnexo, DiarioPendencia
    with app_module.app.app_context():
        pendencias = [p.id for p in DiarioPendencia.query
                      .filter_by(client_id=cena['local'], status='aberta')
                      .order_by(DiarioPendencia.created_at, DiarioPendencia.id)]
        anexos = [a.id for a in DiarioAnexo.query.filter_by(turno_id=cena['turno'])
                  .order_by(DiarioAnexo.id)]
    return pendencias, anexos


def test_nova_passagem_traz_os_dados_do_local(app_module, cena):
    c = cena['ana']
    url = f"?client_id={cena['local']}"
    r = c.get('/api/v1/passagem/turno' + url)
    assert r.status_code == 200 and r.headers['Cache-Control'] == 'no-store'
    novo = r.get_json()
    pendencias, anexos = _no_banco(app_module, cena)
    # Os modelos e os turnos encerrados, inteiros.
    assert novo['configs'] == [_modelo_da_cena(cena)]
    assert novo['encerrados'] == {str(cena['cfg']): {tempo.hoje().isoformat(): ['1º Turno']}}
    assert novo['client_id'] == cena['local'] and novo['hoje'] == tempo.hoje().isoformat()
    assert novo['usuario'] == {'nome': 'Ana Passagem', 'perfil': 'Encarregado / ASG'}
    assert novo['areas'] == [{'id': cena['area'], 'nome': 'Expedição'}]
    # As pendências em aberto do local, com o que a tela escreve.
    assert [p['id'] for p in novo['pendencias']] == pendencias and len(pendencias) == 1
    p = novo['pendencias'][0]
    assert p['titulo'] == f'Devolução {SEGREDO}' and p['referencia'] == 'NF 10' and p['alta'] is True
    assert p['origem_turno'] == '1º Turno' and p['origem_data'] == tempo.hoje().strftime('%d/%m')
    # O turno anterior, um bloco por área.
    assert [b['chave'] for b in novo['anteriores']] == [f"area-{cena['area']}"]
    b = novo['anteriores'][0]
    assert b['turno'] == {'turno': '1º Turno', 'data': tempo.hoje().strftime('%d/%m'),
                          'observacao': f'Observação {SEGREDO}'}
    assert b['autor'] == 'Ana Passagem' and b['area'] == 'Expedição' and b['tem_o_que_ler'] is True
    assert b['ocorrencias'] == [{'tipo': 'Avaria', 'referencia': 'NF 9', 'gravidade': 'critica',
                                 'descricao': f'Pallet {SEGREDO}'}]
    # A foto continua no servidor, no endereço de sempre.
    assert [(a['nome'], a['url']) for a in b['anexos']] == [
        ('doca.png', f'/passagem-de-turno/anexos/{anexos[0]}')] and len(anexos) == 1
    r = c.get(b['anexos'][0]['url'])
    assert r.status_code == 200 and r.data == _png()
    assert novo['anterior_inicial'] == f"area-{cena['area']}"
    assert novo['links']['painel'] == f"/novo/passagem-de-turno/?client_id={cena['local']}"
    assert novo['links']['ver_turno'] == '/novo/passagem-de-turno/turno/'


def test_leitura_traz_os_dados_da_passagem(app_module, cena):
    from app import db
    from facilities.passagem.models import DiarioTurno
    c = cena['ana']
    r = c.get(f"/api/v1/passagem/turno/{cena['turno']}")
    assert r.status_code == 200 and r.headers['Cache-Control'] == 'no-store'
    d = r.get_json()
    _, anexos = _no_banco(app_module, cena)
    with app_module.app.app_context():
        encerrado_em = tempo.fmt(db.session.get(DiarioTurno, cena['turno']).submitted_at)
    assert d['turno']['turno'] == '1º Turno' and d['turno']['status'] == 'encerrado'
    assert d['cliente'] == LOCAL_A and d['configuracao'] == 'Expedição — rotina'
    assert d['autor'] == 'Ana Passagem' and d['congelada'] is True
    # Corrigir é do autor, enquanto o turno seguinte não fechou: a tela
    # mostra o botão com ``pode_corrigir``.
    assert d['pode_corrigir'] is True
    # A hora do encerramento, em Brasília (gravada em UTC).
    assert d['turno']['encerrado_em'] == encerrado_em != '—'
    assert [(x['nome'], x['feito'], x['observacao']) for x in d['linhas']] == [('Doca limpa', True, 'Varrida')]
    assert [(a['nome'], a['url']) for a in d['linhas'][0]['anexos']] == [
        ('doca.png', f'/passagem-de-turno/anexos/{anexos[0]}')]
    assert d['campos'] == [{'nome': 'Volumes', 'valor': '42', 'anexos': []}]
    assert [p['titulo'] for p in d['pendencias']] == [f'Devolução {SEGREDO}']
    assert d['pendencias'][0]['status'] == 'aberta'
    assert d['ocorrencias'] == [{'tipo': 'Avaria', 'referencia': 'NF 9', 'gravidade': 'critica',
                                 'descricao': f'Pallet {SEGREDO}'}]
    assert d['links']['corrigir'] == f"/passagem-de-turno/api/turnos/{cena['turno']}/corrigir"
    # A correção aparece na leitura (quem, o que mudou e por quê).
    r = c.post(d['links']['corrigir'], json={'data_turno': tempo.hoje().isoformat(),
                                              'turno': '1º Turno', 'observacao': 'Corrigida',
                                              'motivo': 'Faltou a doca 3'})
    assert r.status_code == 200, r.get_data(as_text=True)
    d = c.get(f"/api/v1/passagem/turno/{cena['turno']}").get_json()
    assert [(x['quem'], x['campos'], x['motivo']) for x in d['correcoes']] == [
        ('Ana Passagem', 'observação', 'Faltou a doca 3')]
    assert d['turno']['observacao'] == 'Corrigida'


def test_quem_nao_e_o_autor_nao_corrige(app_module, cena):
    with app_module.app.app_context():
        fabrica.pessoa(app_module, 'passagem.mari@trino.com', 'encarregado', locais=[LOCAL_A])
    c = fabrica.entrar(app_module, 'passagem.mari@trino.com')
    assert c.get(f"/api/v1/passagem/turno/{cena['turno']}").get_json()['pode_corrigir'] is False


# A porta de cada perfil do local: (a nova passagem, a leitura). Lança quem
# GRAVA no módulo; a diretoria só lê. É o que as páginas antigas respondiam.
PORTA = {'visualizador': (403, 200), 'encarregado': (200, 200), 'tecnico': (200, 200),
         'supervisor': (200, 200), 'pleno': (200, 200)}


@pytest.mark.parametrize('papel', list(PORTA))
def test_a_porta_de_cada_perfil(app_module, cena, papel):
    """O mesmo código de resposta na página (``/novo``) e na API; o endereço
    antigo não tem porta nem tela: só leva à página, que tem."""
    with app_module.app.app_context():
        fabrica.pessoa(app_module, f'porta.{papel}@trino.com', papel, locais=[LOCAL_A])
    c = fabrica.entrar(app_module, f'porta.{papel}@trino.com')
    q = f"?client_id={cena['local']}"
    lancar, ler = PORTA[papel]
    for antiga, nova, api, esperado in (
            ('/passagem-de-turno/turno' + q, '/novo/passagem-de-turno/turno' + q,
             '/api/v1/passagem/turno' + q, lancar),
            (f"/passagem-de-turno/turno/{cena['turno']}",
             f"/novo/passagem-de-turno/turno/{cena['turno']}",
             f"/api/v1/passagem/turno/{cena['turno']}", ler)):
        r = c.get(antiga)
        assert r.status_code == 302 and r.headers['Location'] == nova, (papel, antiga)
        assert r.headers['Cache-Control'] == 'no-store'
        r = c.get(api)
        assert r.status_code == esperado, (papel, api)
        if esperado != 200:
            assert r.is_json and SEGREDO not in r.get_data(as_text=True)
        # A página: a mesma porta (a casca, com as telas compiladas).
        assert c.get(nova).status_code == esperado, (papel, nova)
    if papel == 'visualizador':
        # A diretoria lê a passagem lançada, mas não abre a tela de lançar.
        assert c.get('/api/v1/passagem/turno' + q).status_code == 403
        assert c.get(f"/api/v1/passagem/turno/{cena['turno']}").status_code == 200


def test_quem_e_de_outro_local_nao_ve_a_passagem_de_a(app_module, cena):
    with app_module.app.app_context():
        fabrica.pessoa(app_module, 'passagem.bia@trino.com', 'encarregado', locais=[LOCAL_B])
    c = fabrica.entrar(app_module, 'passagem.bia@trino.com')
    r = c.get(f"/api/v1/passagem/turno/{cena['turno']}")
    assert r.status_code == 403 and r.is_json and SEGREDO not in r.get_data(as_text=True)
    assert c.get(f"/novo/passagem-de-turno/turno/{cena['turno']}").status_code == 403
    assert c.get('/api/v1/passagem/turno/999999').status_code == 404
    # Pedindo o local de A pelo endereço, a tela abre sem nada de A.
    r = c.get(f"/api/v1/passagem/turno?client_id={cena['local']}")
    assert r.status_code == 200
    d = r.get_json()
    assert SEGREDO not in r.get_data(as_text=True)
    assert d['client_id'] is None and d['configs'] == [] and d['pendencias'] == []
    assert [x['nome'] for x in d['clients']] == [LOCAL_B]


def test_dentro_das_telas_novas_a_passagem_e_a_nova(app_module, cena):
    """O início do campo leva à passagem das telas; o endereço antigo do
    aplicativo também (não há mais página do servidor atrás dele)."""
    c = cena['ana']
    d = c.get('/api/v1/campo/inicio').get_json()
    assert d['links']['passagem'] == '/novo/passagem-de-turno/turno'
    assert [x['url'] for x in d['passagem']] == [f"/novo/passagem-de-turno/turno?client_id={cena['local']}"]
    assert c.get('/api/v1/campo/links').get_json()['passagem'] == '/novo/passagem-de-turno/turno'
    r = c.get('/app/')
    assert r.status_code == 302 and r.headers['Location'] == '/novo/app'
