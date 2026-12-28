"""As telas da gestão da Passagem de turno (Fase 2b): o painel, o relatório
mensal e a configuração dos modelos.

* sem login, 401 em JSON; as páginas (``/novo/...``) pedem login;
* os dados de ``contexto_painel``, ``contexto_relatorio_mensal`` e
  ``contexto_configuracao``, conferidos contra o que a cena lançou;
* a porta, perfil a perfil: a configuração só com a permissão
  ``diario_config``; quem só lê (a diretoria) não recebe as ações;
* quem é de outro local não vê nada de A, nem pedindo o contrato de A;
* os endereços da passagem apontam para as telas (``/novo``); o endereço
  antigo de cada uma só leva à tela, e o PDF do fechamento continua nele
  (``?format=pdf``). Fase 6b.2: as páginas do servidor saíram — os valores
  esperados são os que elas mostravam.
"""
import json
from datetime import datetime, timedelta

import pytest

from facilities import tempo
from tests import fabrica
from tests.test_telas_passagem import (LOCAL_A, LOCAL_B, SEGREDO, _modelo_da_cena,  # noqa: F401
                                       _no_banco, cena)


def test_pede_login(client):
    for url in ('/api/v1/passagem/painel', '/api/v1/passagem/relatorio-mensal?client_id=1',
                '/api/v1/passagem/configuracao'):
        r = client.get(url)
        assert r.status_code == 401 and r.is_json, url
    for url in ('/novo/passagem-de-turno/', '/novo/passagem-de-turno/relatorio-mensal?client_id=1',
                '/novo/passagem-de-turno/configuracao'):
        r = client.get(url)
        assert r.status_code == 302 and '/login' in r.headers['Location'], url


@pytest.fixture()
def gestor(app_module, cena):  # noqa: F811
    """Um gestor (pleno) do local A, com a pendência da gestão e o chamado
    aberto a partir da ocorrência — o painel mostra "Ver OS"."""
    with app_module.app.app_context():
        fabrica.pessoa(app_module, 'passagem.gestor@trino.com', 'pleno', locais=[LOCAL_A],
                       nome='Gestor Passagem')
    c = fabrica.entrar(app_module, 'passagem.gestor@trino.com')
    r = c.post('/passagem-de-turno/api/pendencias', json={
        'client_id': cena['local'], 'titulo': f'Gestão {SEGREDO}', 'descricao': 'Conferir',
        'prioridade': 'alta'})
    assert r.status_code == 201, r.get_data(as_text=True)
    from facilities.passagem.models import DiarioOcorrencia
    with app_module.app.app_context():
        oc = DiarioOcorrencia.query.filter_by(turno_id=cena['turno']).one().id
    r = c.post(f'/passagem-de-turno/api/ocorrencias/{oc}/chamado')
    assert r.status_code in (200, 201), r.get_data(as_text=True)
    return {**cena, 'gestor': c, 'ocorrencia': oc}


def test_painel_traz_os_dados_do_local(app_module, gestor):
    from facilities.chamados.models import Chamado
    c = gestor['gestor']
    q = f"?client_id={gestor['local']}&periodo=30d"
    r = c.get('/api/v1/passagem/painel' + q)
    assert r.status_code == 200 and r.headers['Cache-Control'] == 'no-store'
    d = r.get_json()
    hoje = tempo.hoje()
    pendencias, _ = _no_banco(app_module, gestor)
    with app_module.app.app_context():
        chamado = Chamado.query.one()
        chamado = {'id': chamado.id, 'numero': chamado.numero, 'status_rotulo': chamado.status_rotulo}
    # Os gráficos e os modelos: o que a cena lançou (uma passagem, uma
    # avaria, duas pendências abertas hoje).
    assert d['dados']['pareto'] == [{'tipo': 'Avaria', 'qtd': 1, 'pct': 100.0, 'acumulado': 100.0,
                                     'vital': True}]
    assert d['dados']['turnos_comparativo'] == [
        {'turno': '1º Turno', 'turnos': 1, 'ocorrencias': 1, 'cumpridas': 1, 'exigidas': 1,
         'pct': 100.0, 'faixa': 'ok'},
        {'turno': '2º Turno', 'turnos': 0, 'ocorrencias': 0, 'cumpridas': 0, 'exigidas': 0,
         'pct': None, 'faixa': 'neutro'}]
    burndown = d['dados']['burndown']
    assert burndown['labels'][-1] == hoje.strftime('%d/%m')
    assert burndown['labels'] == [(hoje - timedelta(days=n)).strftime('%d/%m')
                                  for n in range(len(burndown['labels']) - 1, -1, -1)]
    assert burndown['criadas'] == [0] * (len(burndown['labels']) - 1) + [2]
    assert burndown['resolvidas'] == [0] * len(burndown['labels'])
    assert d['modelos'] == [{'id': gestor['cfg'], 'nome': 'Expedição — rotina',
                             'turnos': [{'nome': '1º Turno'}, {'nome': '2º Turno'}]}]
    assert d['client_id'] == gestor['local'] and d['periodo'] == '30d'
    assert d['dados']['periodo_label'] == 'Últimos 30 dias' and d['dados']['n_turnos'] == 1
    assert (d['dados']['inicio'], d['dados']['fim']) == (
        (hoje - timedelta(days=29)).strftime('%d/%m/%Y'), hoje.strftime('%d/%m/%Y'))
    assert d['dados']['aderencia']['pct'] == 100.0 and d['dados']['aderencia']['faixa'] == 'ok'
    assert d['dados']['areas_disponiveis'] == [{'id': gestor['area'], 'nome': 'Expedição'}]
    assert d['dados']['turnos_disponiveis'] == ['1º Turno', '2º Turno']
    # As ocorrências: a que já virou chamado mostra a OS ("Ver OS-…").
    [o] = d['dados']['ocorrencias']
    assert o['id'] == gestor['ocorrencia']
    assert o['descricao'] == f'Pallet {SEGREDO}' and o['gravidade'] == 'critica'
    assert o['quando'] == {'dia': hoje.strftime('%d/%m'), 'turno': '1º Turno'}
    # O chamado abre na tela dele (Fase 4a), abaixo de /novo.
    acomp = o['chamado'].pop('acompanhamento')
    assert o['chamado'] == {**chamado, 'url': f"/novo/chamados/{chamado['id']}"}
    # Com quem está, para quando e o próximo passo — nunca em branco.
    assert set(acomp) == {'responsavel', 'previsao', 'proximo_passo'}
    assert acomp['responsavel']['rotulo'] and acomp['proximo_passo']
    assert acomp['previsao']['tem'] is True and acomp['previsao']['texto']
    assert chamado['numero'].startswith('OS-') and chamado['status_rotulo'] == 'Aberto'
    # As críticas: as pendências em aberto, a mais velha primeiro.
    assert [x['id'] for x in d['dados']['criticas']] == pendencias
    assert [x['titulo'] for x in d['dados']['criticas']] == [f'Devolução {SEGREDO}', f'Gestão {SEGREDO}']
    assert d['dados']['n_criticas'] == 2
    # Os últimos turnos, com a área.
    assert d['turnos'] == [{'id': gestor['turno'], 'data': hoje.strftime('%d/%m/%Y'),
                            'area': 'Expedição', 'turno': '1º Turno', 'status': 'encerrado'}]
    # O que o gestor pode: lançar, abrir chamado, deixar pendência e tarefa
    # para um turno (``e_gestao``) e configurar.
    assert d['pode_gravar'] and d['pode_chamado'] and d['pode_ver_chamado']
    assert d['e_gestao'] and d['pode_configurar']
    # Os endereços da passagem são os das telas.
    assert d['links'] == {
        'nova_passagem': f"/novo/passagem-de-turno/turno?client_id={gestor['local']}",
        'relatorio': f"/novo/passagem-de-turno/relatorio-mensal?client_id={gestor['local']}",
        'configurar': f"/novo/passagem-de-turno/configuracao?client_id={gestor['local']}",
        'ver_turno': '/novo/passagem-de-turno/turno/'}


def test_painel_com_o_recorte_da_query_string(app_module, gestor):
    """Área de fora vira "todas"; turno e período passam como vieram."""
    c = gestor['gestor']
    d = c.get(f"/api/v1/passagem/painel?client_id={gestor['local']}&periodo=custom"
              f"&de=2000-01-01&ate=2000-01-02&turno=2º Turno&area_id=999999").get_json()
    assert d['periodo'] == 'custom' and d['de'] == '2000-01-01' and d['ate'] == '2000-01-02'
    assert d['turno_sel'] == '2º Turno' and d['area_sel'] == d['todas_as_areas'] == 0
    assert d['dados']['n_turnos'] == 0 and d['dados']['ocorrencias'] == [] and d['turnos'] == []
    assert d['dados']['inicio'] == '01/01/2000' and d['dados']['fim'] == '02/01/2000'
    d = c.get(f"/api/v1/passagem/painel?client_id={gestor['local']}&periodo=xpto").get_json()
    assert d['periodo'] == '7d'


def test_relatorio_traz_os_dados_do_mes(app_module, gestor):
    from facilities.passagem.analitico import MESES
    c = gestor['gestor']
    hoje = tempo.hoje()
    q = f"?client_id={gestor['local']}&mes={hoje.month}&ano={hoje.year}&area_id={gestor['area']}"
    antes = tempo.agora().replace(second=0, microsecond=0, tzinfo=None)
    r = c.get('/api/v1/passagem/relatorio-mensal' + q)
    assert r.status_code == 200 and r.headers['Cache-Control'] == 'no-store'
    d = r.get_json()
    rel = d['rel']
    assert d['cliente'] == {'id': gestor['local'], 'nome': LOCAL_A}
    assert d['mes'] == hoje.month and d['ano'] == hoje.year and d['area_sel'] == gestor['area']
    assert rel['area'] == 'Expedição'
    assert rel['competencia'] == f'{MESES[hoje.month - 1]}/{hoje.year}'
    assert rel['turnos'] == {'total': 1, 'por_turno': [['1º Turno', 1]]}
    assert rel['aderencia']['pct'] == 100.0 and rel['aderencia']['meta'] == 95.0
    assert rel['ocorrencias']['total'] == 1
    assert rel['ocorrencias']['mais_frequente'] == {'tipo': 'Avaria', 'qtd': 1}
    assert [x['descricao'] for x in rel['ocorrencias']['atencao']] == [f'Pallet {SEGREDO}']
    assert rel['ocorrencias']['lista'][0]['data'] == hoje.strftime('%d/%m/%Y')
    em_aberto = [x['titulo'] for x in rel['pendencias']['lista_em_aberto']]
    assert sorted(em_aberto) == sorted([f'Devolução {SEGREDO}', f'Gestão {SEGREDO}'])
    assert [x['nome'] for x in rel['rotinas']] == ['Doca limpa']
    assert rel['bordo'] == [{'data': hoje.strftime('%d/%m/%Y'), 'turno': '1º Turno',
                             'texto': f'Observação {SEGREDO}'}]
    # Quem emitiu e quando (a hora de Brasília em que o relatório foi pedido).
    assert rel['emitido_por'] == 'Gestor Passagem'
    emitido = datetime.strptime(rel['emitido_em'], '%d/%m/%Y %H:%M')
    assert antes <= emitido <= tempo.agora().replace(tzinfo=None)
    assert [n for n, _ in d['meses']] == list(range(1, 13)) and hoje.year in d['anos']
    # O PDF continua no servidor: o link é o do endereço de sempre, com a área da tela.
    assert d['links']['pdf'] == (f"/passagem-de-turno/relatorio-mensal?client_id={gestor['local']}"
                                 f"&mes={hoje.month}&ano={hoje.year}&format=pdf"
                                 f"&area_id={gestor['area']}")
    r = c.get(d['links']['pdf'])
    assert r.status_code == 200 and r.mimetype == 'application/pdf'
    assert d['links']['painel'] == f"/novo/passagem-de-turno/?client_id={gestor['local']}"
    # Sem o ``format=pdf``, o mesmo endereço só leva à tela, com a busca como veio.
    r = c.get('/passagem-de-turno/relatorio-mensal' + q)
    assert r.status_code == 302 and r.headers['Location'] == '/novo/passagem-de-turno/relatorio-mensal' + q


def test_relatorio_recusa_sem_contrato_ou_fora_da_regua(app_module, gestor):
    """Sem contrato ou com a competência fora da régua: 400 com a frase da
    regra, na API (em JSON) e no PDF, que sai do mesmo
    ``contexto_relatorio_mensal``."""
    c = gestor['gestor']
    local = f"?client_id={gestor['local']}"
    for q, frase in (('', 'Escolha a operação.'), (local + '&mes=0', 'Competência inválida.'),
                     (local + '&ano=1999', 'Competência inválida.'),
                     (local + '&mes=abc', 'Competência inválida.')):
        r = c.get('/api/v1/passagem/relatorio-mensal' + q)
        assert r.status_code == 400 and r.is_json and r.get_json() == {'error': frase}, q
        r = c.get('/passagem-de-turno/relatorio-mensal' + q + ('&' if q else '?') + 'format=pdf')
        assert r.status_code == 400 and r.mimetype != 'application/pdf', q
        assert frase in r.get_data(as_text=True), q


def test_configuracao_traz_os_dados_do_local(app_module, gestor):
    from facilities.passagem.modelos_prontos import MODELOS
    c = gestor['gestor']
    q = f"?client_id={gestor['local']}&editar={gestor['cfg']}"
    r = c.get('/api/v1/passagem/configuracao' + q)
    assert r.status_code == 200 and r.headers['Cache-Control'] == 'no-store'
    d = r.get_json()
    assert d['configs'] == [_modelo_da_cena(gestor)]
    assert d['areas'] == [{'id': gestor['area'], 'nome': 'Expedição', 'ativo': True,
                           'modelos': 1, 'modelos_ativos': 1}]
    # O modelo já foi usado numa passagem (o aviso de "já foi usado em 1 turno").
    assert d['usos'] == {str(gestor['cfg']): 1}
    assert d['editar'] == gestor['cfg'] and d['client_id'] == gestor['local']
    # Os modelos prontos oferecidos: os do catálogo, na ordem dele.
    assert [m['chave'] for m in d['modelos_prontos']] == list(MODELOS) == [
        'limpeza', 'portaria', 'manutencao']
    assert [(m['area'], m['turnos']) for m in d['modelos_prontos']] == [
        (MODELOS[k]['area'], list(MODELOS[k]['turnos'])) for k in MODELOS]
    assert d['links']['modelos_prontos'] == '/passagem-de-turno/modelos-prontos'
    assert d['links']['painel'] == f"/novo/passagem-de-turno/?client_id={gestor['local']}"


def test_configuracao_mostra_o_recado_dos_modelos_prontos(app_module, gestor):
    """O "Criar modelos" é o formulário de sempre (redireciona); o recado
    dele chega à tela pela API."""
    c = gestor['gestor']
    r = c.post('/passagem-de-turno/modelos-prontos',
               data={'client_id': gestor['local'], 'servico': 'limpeza'})
    assert r.status_code == 302
    d = c.get(f"/api/v1/passagem/configuracao?client_id={gestor['local']}").get_json()
    # Um modelo só: no singular, sem "(s)".
    assert d['recados'][0]['tipo'] == 'success'
    assert d['recados'][0]['texto'].startswith('Modelo criado: Limpeza')
    assert '(s)' not in d['recados'][0]['texto']
    assert any(m['nome'].startswith('Limpeza') for m in d['configs'])
    # De uma vez só: o recado não volta.
    assert c.get(f"/api/v1/passagem/configuracao?client_id={gestor['local']}").get_json()['recados'] == []


PAPEIS = ['visualizador', 'encarregado', 'tecnico', 'supervisor', 'pleno', 'gerente']

# O que o painel oferece a cada perfil do local — o que a página antiga
# desenhava: "Nova passagem" e "marcar resolvida" (``pode_gravar``), "Abrir
# chamado" (``pode_chamado``), "Deixar pendência" e "Tarefa para um turno"
# (``e_gestao``) e "Configurar" (``pode_configurar``).
ACOES = {
    'visualizador': dict(pode_gravar=False, pode_chamado=False, e_gestao=False, pode_configurar=False),
    'encarregado': dict(pode_gravar=True, pode_chamado=True, e_gestao=False, pode_configurar=False),
    'tecnico': dict(pode_gravar=True, pode_chamado=True, e_gestao=False, pode_configurar=False),
    'supervisor': dict(pode_gravar=True, pode_chamado=True, e_gestao=False, pode_configurar=False),
    'pleno': dict(pode_gravar=True, pode_chamado=True, e_gestao=True, pode_configurar=True),
    'gerente': dict(pode_gravar=True, pode_chamado=True, e_gestao=True, pode_configurar=True),
    # A permissão fina concedida dá o "Configurar", e só ele.
    'supervisor+config': dict(pode_gravar=True, pode_chamado=True, e_gestao=False, pode_configurar=True),
}


@pytest.mark.parametrize('papel', PAPEIS + ['supervisor+config'])
def test_a_porta_de_cada_perfil(app_module, cena, papel):  # noqa: F811
    """O painel e o relatório abrem para todo perfil do local; a configuração
    só com ``diario_config`` (concedida ou de gestão). A página (``/novo``) e
    a API têm a mesma porta; o endereço antigo só leva à página."""
    base, conceder = papel.split('+')[0], '+config' in papel
    with app_module.app.app_context():
        extra = {'permissions_json': json.dumps(['diario_config'])} if conceder else {}
        fabrica.pessoa(app_module, f'porta2b.{base}@trino.com', base, locais=[LOCAL_A], **extra)
    c = fabrica.entrar(app_module, f'porta2b.{base}@trino.com')
    hoje = tempo.hoje()
    q = f"?client_id={cena['local']}"
    qr = q + f'&mes={hoje.month}&ano={hoje.year}'
    pode_config = base in ('pleno', 'gerente') or conceder
    for antiga, nova, api, abre in (
            ('/passagem-de-turno/' + q, '/novo/passagem-de-turno/' + q, '/api/v1/passagem/painel' + q, True),
            ('/passagem-de-turno/relatorio-mensal' + qr, '/novo/passagem-de-turno/relatorio-mensal' + qr,
             '/api/v1/passagem/relatorio-mensal' + qr, True),
            ('/passagem-de-turno/configuracao' + q, '/novo/passagem-de-turno/configuracao' + q,
             '/api/v1/passagem/configuracao' + q, pode_config)):
        # O endereço antigo não pergunta quem é: leva à página, com a busca como veio.
        r = c.get(antiga)
        assert r.status_code == 302 and r.headers['Location'] == nova, (papel, antiga)
        r_api = c.get(api)
        r_nova = c.get(nova)
        if abre:
            assert r_api.status_code == 200, (papel, api)
            assert r_nova.status_code == 200, (papel, nova)
        else:
            # Sem a permissão fina: a página volta ao início (que mostra o
            # aviso); a API responde 403 em JSON, como as outras do módulo.
            assert r_api.status_code == 403 and r_api.is_json, (papel, api)
            assert r_api.get_json() == {'error': 'Você não tem permissão para esta configuração.'}
            assert SEGREDO not in r_api.get_data(as_text=True)
            assert r_nova.status_code == 302 and r_nova.headers['Location'] == '/novo/', (papel, nova)
    # As ações do painel: as que este perfil pode usar.
    d = fabrica.ler(c, '/api/v1/passagem/painel' + q)
    assert {k: d[k] for k in ACOES[papel]} == ACOES[papel], papel
    assert d['pode_configurar'] == pode_config, papel
    if base == 'visualizador':
        # A diretoria só lê: nenhuma ação de gravar, e o servidor recusa.
        assert not (d['pode_gravar'] or d['pode_chamado'] or d['e_gestao'])
        [p] = [x for x in d['dados']['criticas']]
        assert c.post(f"/passagem-de-turno/api/pendencias/{p['id']}/resolver",
                      json={'resolucao': 'x'}).status_code == 403


def test_quem_e_de_outro_local_nao_ve_a_gestao_de_a(app_module, gestor):
    with app_module.app.app_context():
        fabrica.pessoa(app_module, 'passagem.gestorb@trino.com', 'pleno', locais=[LOCAL_B])
    c = fabrica.entrar(app_module, 'passagem.gestorb@trino.com')
    q = f"?client_id={gestor['local']}"
    # O painel e a configuração abrem no local de B, sem nada de A.
    for url in ('/api/v1/passagem/painel' + q, '/api/v1/passagem/configuracao' + q):
        r = c.get(url)
        assert r.status_code == 200 and SEGREDO not in r.get_data(as_text=True), url
        d = r.get_json()
        assert d['client_id'] != gestor['local'] and [x['nome'] for x in d['clients']] == [LOCAL_B]
    d = c.get('/api/v1/passagem/configuracao' + q + f"&editar={gestor['cfg']}").get_json()
    assert d['configs'] == [] or all(x['client_id'] != gestor['local'] for x in d['configs'])
    # O relatório de A: 403, antes de qualquer consulta.
    r = c.get('/api/v1/passagem/relatorio-mensal' + q)
    assert r.status_code == 403 and r.is_json and SEGREDO not in r.get_data(as_text=True)
    assert c.get('/novo/passagem-de-turno/relatorio-mensal' + q).status_code == 200


def test_a_nova_passagem_e_a_leitura_voltam_ao_painel_novo(app_module, cena):  # noqa: F811
    c = cena['ana']
    painel = f"/novo/passagem-de-turno/?client_id={cena['local']}"
    assert c.get(f"/api/v1/passagem/turno?client_id={cena['local']}").get_json()['links']['painel'] == painel
    assert c.get(f"/api/v1/passagem/turno/{cena['turno']}").get_json()['links']['painel'] == painel
    # O endereço antigo da leitura leva à tela, e o menu aponta para o painel dela.
    r = c.get(f"/passagem-de-turno/turno/{cena['turno']}")
    assert r.status_code == 302
    assert r.headers['Location'] == f"/novo/passagem-de-turno/turno/{cena['turno']}"
    menu = [i['url'] for g in c.get('/api/v1/eu').get_json()['menu'] for i in g['itens']]
    assert '/novo/passagem-de-turno/' in menu and not any(u.startswith('/passagem-de-turno') for u in menu)
