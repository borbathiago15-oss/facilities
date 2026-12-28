"""O aplicativo de campo nas telas novas (``/api/v1/campo/...``).

* o início (``campo.rotas.contexto_inicio``): o turno de cada local da pessoa;
  todo endereço que ele entrega é o de uma tela nova (``/novo/...``);
* o "Meu dia" de quem está no posto (``campo/meu_dia.py``): o horário de
  hoje, o endereço da operação e o supervisor — o que falta vem com o motivo
  e o que fazer, nunca em branco;
* o "Meu turno" (``rotas.telas._dados_do_turno``): as tarefas de hoje, os
  checklists e os pontos pelo código do QR — o que a tela guarda para
  trabalhar sem internet;
* cada pessoa vê só os locais dela.
"""
import json
from datetime import datetime, time, timedelta

from facilities import tempo
from tests import fabrica
from tests.test_rotas_servico import SEGUNDA, montar_cena, utc

LOCAL_A, LOCAL_B = fabrica.CONTRATOS_SEMEADOS[0], fabrica.CONTRATOS_SEMEADOS[1]


def test_inicio_pede_login(client):
    r = client.get('/api/v1/campo/inicio')
    assert r.status_code == 401 and r.is_json


def test_inicio_traz_o_turno_de_cada_local_da_pessoa(app_module):
    with app_module.app.app_context():
        fabrica.pessoa(app_module, 'campo.ana@trino.com', papel='encarregado', locais=[LOCAL_A])
        a = fabrica.local(LOCAL_A).id
    c = fabrica.entrar(app_module, 'campo.ana@trino.com')
    d = c.get('/api/v1/campo/inicio').get_json()
    cartao = dict(d['turno'][0])
    # Para o celular compartilhado: o endereço e o supervisor da operação.
    posto = cartao.pop('posto')
    assert posto['endereco']['texto'] and posto['supervisor']['texto']
    assert [cartao] == [{'local': LOCAL_A, 'local_id': a, 'situacao': 'sem_entrada',
                         'entrada': None, 'chegou_as': None, 'chegou_dia': None,
                         'tarefas': 0, 'abertas': 0, 'de_ontem': 0,
                         'url': f'/novo/app/turno?local={a}',
                         'url_turno': f'/novo/app/turno?local={a}',
                         'por_rota': {}, 'chegadas_operadores': {}}]
    # O dia (de Brasília) em que os dados saíram: a tela só escreve "hoje"
    # enquanto este for o dia de hoje.
    assert d['data'] == tempo.hoje().isoformat() and d['hoje'] == f'{tempo.hoje():%d/%m/%Y}'
    assert d['tem_locais'] is True and d['links']['ler_qr'] == '/novo/app/ler-qr'
    assert d['passagem'] == [{'nome': LOCAL_A,
                              'url': f'/novo/passagem-de-turno/turno?client_id={a}'}]
    # O endereço antigo do turno só leva à tela nova, com o local que veio.
    r = c.get(f'/app/turno?local={a}')
    assert r.status_code == 302 and r.headers['Location'] == d['turno'][0]['url']
    r = c.get('/app/')
    assert r.status_code == 302 and r.headers['Location'] == '/novo/app'


def test_inicio_nunca_mostra_local_de_outra_pessoa(app_module):
    with app_module.app.app_context():
        fabrica.pessoa(app_module, 'campo.bia@trino.com', papel='tecnico', locais=[LOCAL_B])
    d = fabrica.entrar(app_module, 'campo.bia@trino.com').get('/api/v1/campo/inicio').get_json()
    nomes = [t['local'] for t in d['turno']] + [p['nome'] for p in (d['passagem'] or [])]
    assert LOCAL_A not in nomes and LOCAL_B in [t['local'] for t in d['turno']]


def test_sem_local_liberado(app_module):
    with app_module.app.app_context():
        fabrica.pessoa(app_module, 'campo.sem@trino.com', papel='encarregado')
    d = fabrica.entrar(app_module, 'campo.sem@trino.com').get('/api/v1/campo/inicio').get_json()
    assert d['tem_locais'] is False and d['turno'] == []
    # Sem operação liberada não há "Meu dia" a mostrar.
    assert d['meu_dia'] is None


# ── "Meu dia": o horário de hoje, o endereço e o supervisor ───────────────

def test_meu_dia_traz_o_horario_o_endereco_e_o_supervisor(app_module):
    """Quem está no posto lê, na tela inicial, o horário de hoje, o endereço
    da operação e quem é o supervisor. O que falta vem com o motivo e o que
    fazer — nunca em branco."""
    from facilities.campo import meu_dia
    cena = _cena(app_module)
    with app_module.app.app_context():
        from app import User, db
        ana, loc = db.session.get(User, cena['ana']), fabrica.local()
        endereco_antes = loc.endereco
        try:
            # Segunda-feira, 10h: a Ana está na rota das 07:00 às 15:00. A
            # operação está sem endereço e sem supervisor ativo.
            loc.endereco = ''
            db.session.commit()
            d = meu_dia.montar(ana, [loc], agora_utc=utc(SEGUNDA, '10:00'))
            assert d['data'] == SEGUNDA.isoformat()
            assert d['tem_escala_hoje'] is True and d['aviso'] is None and d['proximo'] is None
            [op] = d['operacoes']
            assert (op['local_id'], op['local']) == (loc.id, 'Shopping Centro')
            assert [(h['rotulo'], h['turno'], h['inicio'], h['fim'], h['dia'], h['texto'])
                    for h in op['horarios']] == [
                ('Limpeza 2º andar — turno 1', '1º Turno', '07:00', '15:00',
                 SEGUNDA.isoformat(), 'das 07:00 às 15:00')]
            assert op['endereco'] == {'tem': False, 'texto': 'Endereço não cadastrado',
                                      'acao': 'peça à gestão'}
            assert op['supervisor'] == {
                'tem': False, 'nomes': [], 'texto': 'Sem supervisor nesta operação',
                'motivo': 'não há supervisor ativo ligado a esta operação',
                'acao': 'Avise a gestão para ligar um supervisor a esta operação '
                        '(Pessoas e acessos).'}
            # Com o endereço no cadastro e um supervisor ligado à operação.
            loc.endereco = 'Av. Brasil, 100 — Centro'
            fabrica.pessoa(app_module, 'meudia.sup@trino.com', papel='supervisor',
                           locais=['Shopping Centro'], nome='Sérgio Supervisor')
            [op] = meu_dia.montar(ana, [loc], agora_utc=utc(SEGUNDA, '10:00'))['operacoes']
            assert op['endereco'] == {'tem': True, 'texto': 'Av. Brasil, 100 — Centro',
                                      'acao': None}
            assert op['supervisor'] == {'tem': True, 'nomes': ['Sérgio Supervisor'],
                                        'texto': 'Sérgio Supervisor', 'motivo': None,
                                        'acao': None}
            # Sábado: a rota é de segunda a sexta. A tela DIZ que não há escala
            # hoje e qual é o próximo dia de trabalho — com o endereço e o
            # supervisor da operação de lá.
            sabado = SEGUNDA + timedelta(days=5)
            d = meu_dia.montar(ana, [loc], agora_utc=utc(sabado, '10:00'))
            assert d['tem_escala_hoje'] is False
            assert d['proximo']['dia'] == (SEGUNDA + timedelta(days=7)).isoformat()
            assert d['aviso'] == ('Você não está na escala de hoje. Seu próximo dia de '
                                  'trabalho: 26/10/2026 (segunda-feira), das 07:00 às 15:00.')
            [op] = d['operacoes']
            assert op['horarios'] == [] and op['endereco']['tem'] and op['supervisor']['tem']
            # A API da tela inicial entrega o mesmo bloco, do dia de hoje.
            c = fabrica.entrar(app_module, 'ana.rota@trino.com')
            m = c.get('/api/v1/campo/inicio').get_json()['meu_dia']
            assert m['data'] == tempo.hoje().isoformat()
            assert [o['local'] for o in m['operacoes']] == ['Shopping Centro']
            assert m['operacoes'][0]['endereco']['texto'] == 'Av. Brasil, 100 — Centro'
            assert m['operacoes'][0]['supervisor']['nomes'] == ['Sérgio Supervisor']
            assert m['tem_escala_hoje'] is (tempo.hoje().isoweekday() <= 5)
        finally:
            db.session.rollback()
            fabrica.local().endereco = endereco_antes
            db.session.commit()


def test_meu_dia_sem_escala_nenhuma_e_so_para_quem_esta_no_posto(app_module):
    with app_module.app.app_context():
        fabrica.pessoa(app_module, 'meudia.novo@trino.com', papel='asg', locais=[LOCAL_B])
        fabrica.pessoa(app_module, 'meudia.gestor@trino.com', papel='pleno', locais=[LOCAL_B])
    m = fabrica.entrar(app_module, 'meudia.novo@trino.com') \
        .get('/api/v1/campo/inicio').get_json()['meu_dia']
    # Sem escala nenhuma: a tela diz isso e a quem perguntar — e ainda mostra
    # o endereço e o supervisor da operação da pessoa.
    assert m['tem_escala_hoje'] is False and m['proximo'] is None
    assert m['aviso'] == ('Você não está em nenhuma escala nos próximos 14 dias. '
                          'Fale com o supervisor para saber o seu horário.')
    assert [o['local'] for o in m['operacoes']] == [LOCAL_B]
    for bloco in ('endereco', 'supervisor'):
        assert m['operacoes'][0][bloco]['texto']
    # A gestão tem as telas dela: sem "Meu dia".
    d = fabrica.entrar(app_module, 'meudia.gestor@trino.com').get('/api/v1/campo/inicio')
    assert d.get_json()['meu_dia'] is None


# ── "Meu turno" (/api/v1/campo/turno) ─────────────────────────────────────

def test_turno_pede_login(client):
    for url in ('/api/v1/campo/turno', '/api/v1/campo/links'):
        r = client.get(url)
        assert r.status_code == 401 and r.is_json


def _utc(dia, hora):
    """A hora de Brasília (``HH:MM``) de um dia, como a API a escreve (UTC)."""
    h, m = (int(x) for x in hora.split(':'))
    return (datetime.combine(dia, time(h, m)) + timedelta(hours=3)).strftime('%Y-%m-%dT%H:%M:%SZ')


def test_turno_traz_as_tarefas_os_checklists_e_os_pontos(app_module):
    cena = _cena(app_module)
    c = fabrica.entrar(app_module, 'ana.rota@trino.com')
    r = c.get('/api/v1/campo/turno')
    assert r.status_code == 200 and r.headers['Cache-Control'] == 'no-store'
    d = r.get_json()['dados']
    assert set(d) == {
        'usuario', 'agora', 'tarefas', 'versoes', 'pontos', 'preventivas', 'locais',
        'ocorrencias', 'situacoes', 'tolerancia_atraso_min', 'motivos', 'motivos_atraso',
        'motivos_atraso_ordem', 'motivos_nao_feito', 'motivos_nao_feito_ordem', 'motivos_troca',
        'motivos_troca_ordem'}
    assert d['usuario'] == cena['ana']
    assert d['locais'] == [{'id': cena['local'], 'nome': 'Shopping Centro', 'entrada': None,
                            'entrada_nome': None, 'chegada': None}]
    # O ponto, pelo código do QR, com os checklists que valem nele.
    assert d['pontos'] == {cena['qr']: {
        'id': cena['ponto'], 'nome': 'Porta do banheiro',
        'ambiente': 'Banheiro masculino 2º andar', 'descricao': '', 'local': 'Shopping Centro',
        'local_id': cena['local'], 'entrada': False, 'extras': [cena['versao']],
        'escopo': [cena['versao']]}}
    # O checklist publicado, pergunta a pergunta.
    assert d['versoes'] == {str(cena['versao']): {
        'id': cena['versao'], 'modelo': 'Limpeza de banheiro', 'numero': 1, 'procedimento': '',
        'epi': '', 'materiais': '', 'documentos': [], 'foto_antes': False, 'foto_depois': True,
        'itens': [
            {'codigo': 'papel_higienico_reposto', 'texto': 'Papel higiênico reposto?',
             'tipo': 'sim_nao', 'obrigatorio': True, 'exige_foto': False, 'problema_se': 'nao'},
            {'codigo': 'mictorios', 'texto': 'Mictórios', 'tipo': 'conforme',
             'obrigatorio': True, 'exige_foto': False},
            {'codigo': 'vazamento', 'texto': 'Vazamento?', 'tipo': 'sim_nao',
             'obrigatorio': False, 'exige_foto': False, 'problema_se': ''},
            {'codigo': 'onde_vaza', 'texto': 'Onde vaza', 'tipo': 'texto', 'obrigatorio': True,
             'exige_foto': False, 'mostrar_se': {'codigo': 'vazamento', 'valor': 'sim'}},
            {'codigo': 'cloro_ppm', 'texto': 'Cloro (ppm)', 'tipo': 'numero',
             'obrigatorio': False, 'exige_foto': False, 'minimo': 1.0, 'maximo': 3.0}]}}
    # As tarefas de hoje: a rota é de segunda a sexta, às 9h e às 11h, da Ana.
    hoje = tempo.hoje()
    horas = ['09:00', '11:00'] if hoje.isoweekday() <= 5 else []
    assert [t['hora'] for t in d['tarefas']] == horas
    for t, hora in zip(d['tarefas'], horas):
        assert t.pop('situacao') in ('prevista', 'no_horario', 'atrasada')
        assert isinstance(t.pop('id'), int)
        # Celular compartilhado: por onde "Sua" segue a rota de quem opera.
        assert (t.pop('rota_id'), t.pop('user_id'), t.pop('funcionario_id')) == (
            cena['rota'], cena['ana'], None)
        assert t == {
            'hora': hora, 'previsto': _utc(hoje, hora), 'fim_turno': _utc(hoje, '15:00'),
            'rota': 'Limpeza 2º andar — turno 1', 'local': 'Shopping Centro',
            'local_id': cena['local'], 'ambiente': 'Banheiro masculino 2º andar',
            'ponto': cena['qr'], 'ponto_nome': 'Porta do banheiro', 'versao': cena['versao'],
            'escalado': 'Ana', 'minha': True, 'status': 'prevista', 'tolerancia': 15,
            'tempo_previsto_min': None}
    assert d['preventivas'] == [] and d['ocorrencias'] == []
    # Os motivos vão com a ordem em que a tela os mostra.
    assert d['tolerancia_atraso_min'] == 10
    for nome in ('motivos_atraso', 'motivos_nao_feito', 'motivos_troca'):
        assert sorted(d[nome + '_ordem']) == sorted(d[nome]) and d[nome + '_ordem'][-1] == 'outro'
    assert r.get_json()['links']['ler_qr'] == '/novo/app/ler-qr'
    # O endereço antigo só leva à tela nova, com a busca que veio.
    r = c.get(f"/app/turno?local={cena['local']}&x=2")
    assert r.status_code == 302
    assert r.headers['Location'] == f"/novo/app/turno?local={cena['local']}&x=2"


def test_turno_nunca_mostra_local_de_outra_pessoa(app_module):
    cena = _cena(app_module)
    with app_module.app.app_context():
        fabrica.pessoa(app_module, 'turno.bia@trino.com', papel='tecnico', locais=[LOCAL_B])
    c = fabrica.entrar(app_module, 'turno.bia@trino.com')
    d = c.get('/api/v1/campo/turno').get_json()['dados']
    assert [l['nome'] for l in d['locais']] == [LOCAL_B]
    assert 'Shopping Centro' not in json.dumps(d, ensure_ascii=False)
    assert d['tarefas'] == [] and all(p['local'] == LOCAL_B for p in d['pontos'].values())
    # Nem pedindo o local de outra pessoa pelo endereço.
    r = c.get(f'/api/v1/campo/turno?local={cena["local"]}&client_id={cena["local"]}')
    assert 'Shopping Centro' not in r.get_data(as_text=True)


def test_links_seguem_o_perfil(app_module):
    with app_module.app.app_context():
        fabrica.pessoa(app_module, 'links.tec@trino.com', papel='tecnico', locais=[LOCAL_A])
    d = fabrica.entrar(app_module, 'links.tec@trino.com').get('/api/v1/campo/links').get_json()
    inicio = fabrica.entrar(app_module, 'links.tec@trino.com').get('/api/v1/campo/inicio').get_json()
    assert d == inicio['links'] and d['ler_qr'] == '/novo/app/ler-qr'


def _cena(app_module):
    with app_module.app.app_context():
        return montar_cena(app_module)
