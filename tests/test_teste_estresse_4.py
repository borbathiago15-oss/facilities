"""As correções do teste de estresse 4 — um bloco por item.

1. Checklist legado divergente do ambiente: a linha de rota que ficou com o
   checklist antigo é MARCADA (na rota, na lista de rotas e na API) e a gestão
   acerta em um toque — a linha ou todas as da rota. Nada é trocado sozinho e
   nada se perde (o que já foi feito guarda o checklist com que foi feito).
2. Equipe: a lista reflete quem está nas rotas, uma pessoa = um registro e um
   login = um registro (no cadastro, na escala do dia e na API).
3. Paradas de madrugada: a hora vem com a data completa (dd/mm/aaaa) na
   madrugada, na virada do dia e no turno que atravessa a meia-noite.
4. "Rotas ao vivo": os dados que a tela separa em linhas (o texto colado é
   da tela: ``frontend/src/rotas/AoVivo.test.tsx``).
5. Aviso pelo QR: a frase diz que os fora do prazo são os mesmos de
   "Atrasado agora" — e os números continuam os de antes.
6. Hierarquia: quem pode ser o superior é conferido PELO PERFIL, no servidor,
   em Pessoas e acessos, no convite e na conta que nasce do convite.
7. A migração que apaga os 3 clientes vazios do teste (``b7e4d2a9c1f3``): só
   os três nomes, só os vazios, com quarentena, trilha e a volta.
"""
import importlib.util
import json
import os
import tempfile
from datetime import date, datetime, timedelta

import pytest
import sqlalchemy as sa

from facilities import tempo
from tests import fabrica
from tests.fabrica import enviar, ler
from tests.test_hierarquia_acesso import cadeia  # noqa: F401  (fixture)
from tests.test_novo_contrato import _convidar, _token
from tests.test_portal_cliente import liberado  # noqa: F401  (fixture)
from tests.test_rotas_ao_vivo import (  # noqa: F401  (fixtures e auxiliares)
    DIA, _executar, _locais, _manha_em_andamento, _tarefas, _turno, cena)
from tests.test_teste_estresse import (  # noqa: F401  (fixtures e auxiliares)
    _as, _avisar_pelo_qr, _ponto_de_qr, base, dois_clientes)
from tests.test_teste_estresse_3 import (  # noqa: F401  (fixtures e auxiliares)
    EQUIPE_DE_HOJE, _local_da_equipe, atrasados_agora, rota_com_tres_pontos)

CADASTROS = '/api/v1/cadastros'
ROTAS = '/api/v1/rotas'
EQUIPES = '/api/v1/equipes'
PADRAO = ' — padrão Trino'
TODOS = '1234567'


def _textos(j, tipo=None):
    """As frases dos recados (sem as da agenda de hoje, que dependem da hora
    em que o teste roda)."""
    return [r['texto'] for r in j['recados']
            if (tipo is None or r['tipo'] == tipo)
            and not r['texto'].startswith(('Agenda de hoje e amanhã refeita',
                                           'Hoje não há tarefa desta rota'))]


# ── 1. Checklist legado divergente do ambiente ────────────────────────────

@pytest.fixture()
def rota_com_legado(app_module, rota_com_tres_pontos):
    """A rota com o banheiro certo e duas linhas LEGADAS: a doca e a recepção
    com o checklist de banheiro (como ficava a linha montada antes de o
    sistema ler o ambiente)."""
    from facilities.rotas.models import RotaItem
    d = rota_com_tres_pontos
    c, rid, pts = d['c'], d['rota'], d['pontos']
    enviar(c, f'{ROTAS}/{rid}/itens', {'ponto_id': str(pts['Banheiro masculino']),
                                       'modelo_id': 'auto', 'horarios': '07:00'})
    banheiro = next(m for m in ler(c, f'{ROTAS}/{rid}')['modelos']
                    if m['nome'].startswith('Limpeza de banheiro'))
    enviar(c, f'{ROTAS}/{rid}/itens', {
        'ponto_id': [str(pts['Doca 3']), str(pts['Recepção'])],
        'modelo_id': str(banheiro['id']), 'horarios': '09:00'})
    with app_module.app.app_context():
        itens = {i.ponto_id: i.id for i in RotaItem.query.filter_by(rota_id=rid)}
    return {**d, 'banheiro': banheiro['id'],
            'itens': {nome: itens[pid] for nome, pid in pts.items()}}


def _linhas(c, rid):
    return {it['id']: it for it in ler(c, f'{ROTAS}/{rid}')['itens']}


def test_linha_com_checklist_legado_vem_marcada_na_rota_e_na_lista(app_module, rota_com_legado):
    """O defeito: o alerta só aparecia na hora de incluir; a linha antiga com
    o checklist errado ficava calada, e a tarefa saía todo dia com ele."""
    d = rota_com_legado
    c, rid, itens = d['c'], d['rota'], d['itens']
    tela = ler(c, f'{ROTAS}/{rid}')
    linhas = {it['id']: it for it in tela['itens']}
    assert tela['divergentes'] == 2
    assert linhas[itens['Banheiro masculino']]['divergencia'] is None
    doca = linhas[itens['Doca 3']]['divergencia']
    assert (doca['tem'], doca['pede'], doca['origem']) == (
        'Limpeza de banheiro', 'Piso operacional, docas e armazém', 'pelo ambiente')
    assert doca['texto'] == (
        'Esta linha está com o checklist de "Limpeza de banheiro", mas pelo ambiente este '
        'ponto pede o de "Piso operacional, docas e armazém". É escolha antiga (de antes de o '
        'sistema ler o ambiente) ou feita à mão: nada foi trocado sozinho.')
    assert linhas[itens['Recepção']]['divergencia']['pede'] == 'Limpeza de recepção e escritório'
    # A lista de rotas do local já avisa quantas linhas estão assim.
    [rota] = [r for r in ler(c, f"{ROTAS}/locais/{d['a1']}")['rotas'] if r['id'] == rid]
    assert rota['divergentes'] == 2
    # Só de ler, nada mudou: a sinalização não troca checklist de ninguém.
    with app_module.app.app_context():
        from facilities.rotas.models import RotaItem
        assert {i.modelo_id for i in RotaItem.query.filter_by(rota_id=rid)} == {d['banheiro']}


def test_acertar_a_linha_e_a_rota_troca_o_checklist_sem_perder_nada(app_module, rota_com_legado):
    """A gestão acerta a linha (ou todas) em um toque: a linha é a MESMA, só
    passa a apontar para o checklist que o ponto pede. O que já foi feito com
    o checklist antigo continua guardado com a versão dele."""
    from app import db
    from facilities.rotas.models import Execucao, RotaItem, TarefaDia
    d = rota_com_legado
    c, rid, itens = d['c'], d['rota'], d['itens']
    # Uma parada da doca já feita, com o checklist antigo (o de banheiro).
    with app_module.app.app_context():
        ontem = tempo.hoje() - timedelta(days=1)
        item = db.session.get(RotaItem, itens['Doca 3'])
        versao_antiga = item.modelo.versao_atual.id
        feita = TarefaDia(rota_id=rid, rota_item_id=item.id, client_id=d['a1'],
                          ponto_id=item.ponto_id, versao_id=versao_antiga, data=ontem,
                          previsto_para=_as(ontem, '09:00'), fim_do_turno=_as(ontem, '14:00'),
                          tolerancia_min=15)
        db.session.add(feita)
        db.session.flush()
        ex = _executar(feita, d['gerente'], _as(ontem, '09:05'))
        db.session.commit()
        feita_id, ex_id = feita.id, ex.id
        linhas_antes = sorted(i.id for i in RotaItem.query.filter_by(rota_id=rid))
    # A linha da doca, sozinha.
    j = enviar(c, f"{ROTAS}/{rid}/itens/{itens['Doca 3']}/checklist/acertar")
    assert _textos(j, 'success') == [
        '1 linha passou para o checklist que o ponto pede. As tarefas que ainda não começaram '
        'já saem com ele; o que já foi feito ficou como estava.']
    assert j['destino'] == f'/novo/rotas/{rid}'
    linhas = _linhas(c, rid)
    assert linhas[itens['Doca 3']]['divergencia'] is None
    assert linhas[itens['Doca 3']]['modelo'] == 'Piso operacional, docas e armazém' + PADRAO
    assert linhas[itens['Recepção']]['divergencia'] is not None       # a outra segue marcada
    # Todas as que faltam, de uma vez.
    j = enviar(c, f'{ROTAS}/{rid}/checklists/acertar')
    assert _textos(j, 'success')[0].startswith(
        '1 linha passou para o checklist que o ponto pede.')
    tela = ler(c, f'{ROTAS}/{rid}')
    assert tela['divergentes'] == 0
    assert {it['id']: it['modelo'] for it in tela['itens']} == {
        itens['Banheiro masculino']: 'Limpeza de banheiro' + PADRAO,
        itens['Doca 3']: 'Piso operacional, docas e armazém' + PADRAO,
        itens['Recepção']: 'Limpeza de recepção e escritório' + PADRAO}
    # De novo: não há o que acertar, e a tela diz.
    j = enviar(c, f'{ROTAS}/{rid}/checklists/acertar')
    assert _textos(j) == ['Nenhuma linha desta rota está com checklist divergente.']
    # A linha que já está certa recusa o acerto, com a frase (400, não 500).
    j = enviar(c, f"{ROTAS}/{rid}/itens/{itens['Doca 3']}/checklist/acertar", status=400)
    assert j['error'] == 'O checklist desta linha já é o que o ponto pede.'
    with app_module.app.app_context():
        # Nenhuma linha saiu nem nasceu: são as mesmas três.
        assert sorted(i.id for i in RotaItem.query.filter_by(rota_id=rid)) == linhas_antes
        # O que foi feito ontem com o checklist antigo ficou como estava.
        assert db.session.get(TarefaDia, feita_id).versao_id == versao_antiga
        assert db.session.get(Execucao, ex_id).versao_id == versao_antiga
        # O que ainda vai acontecer (amanhã) sai com o checklist novo.
        amanha = tempo.hoje() + timedelta(days=1)
        novo = db.session.get(RotaItem, itens['Doca 3']).modelo.versao_atual.id
        assert novo != versao_antiga
        assert {t.versao_id for t in TarefaDia.query.filter_by(
            rota_item_id=itens['Doca 3'], data=amanha)} == {novo}


def test_so_a_gestao_do_local_acerta_o_checklist(app_module, rota_com_legado):
    """A validação é do servidor: quem não monta a rota não acerta checklist —
    nem o supervisor do próprio local, nem a gestão de outro local."""
    from facilities.rotas.models import RotaItem
    d = rota_com_legado
    rid, iid = d['rota'], d['itens']['Doca 3']
    supervisor = fabrica.entrar(app_module, 'sup.alfa@trino.com')         # do local, só acompanha
    de_fora = fabrica.entrar(app_module, 'coord.alfa@trino.com')         # gestão do 2º armazém
    for quem in (supervisor, de_fora):
        for url in (f'{ROTAS}/{rid}/checklists/acertar',
                    f'{ROTAS}/{rid}/itens/{iid}/checklist/acertar'):
            r = quem.post(url)
            assert r.status_code == 403 and r.is_json, (url, r.status_code)
    assert app_module.app.test_client().post(
        f'{ROTAS}/{rid}/checklists/acertar').status_code in (401, 302)
    # A linha de OUTRA rota não é acertada pelo endereço desta.
    with app_module.app.app_context():
        from app import Client, db
        from facilities.rotas import servico as rotas
        outra = rotas.salvar_rota(db.session.get(Client, d['a1']), None, {
            'nome': 'Outra rota', 'turno': '2º Turno', 'hora_inicio': '14:00',
            'hora_fim': '22:00', 'tolerancia_min': '15', 'dias_semana': TODOS})
        db.session.commit()
        outra_id = outra.id
    assert d['c'].post(f'{ROTAS}/{outra_id}/itens/{iid}/checklist/acertar').status_code == 404
    with app_module.app.app_context():
        assert {i.modelo_id for i in RotaItem.query.filter_by(rota_id=rid)} == {d['banheiro']}


def test_linha_que_nao_da_para_acertar_fica_como_esta_e_diz_por_que(app_module,
                                                                    rota_com_legado):
    """A rota que já tem o mesmo ponto com o checklist certo: acertar a linha
    antiga criaria duas iguais. Ela fica como está, e a frase diz o que fazer."""
    from facilities.rotas.models import RotaItem
    d = rota_com_legado
    c, rid, itens, pts = d['c'], d['rota'], d['itens'], d['pontos']
    enviar(c, f'{ROTAS}/{rid}/itens', {'ponto_id': str(pts['Doca 3']), 'modelo_id': 'auto',
                                       'horarios': '11:00'})
    j = enviar(c, f'{ROTAS}/{rid}/checklists/acertar')
    assert _textos(j, 'success')[0].startswith('1 linha passou')           # a da recepção
    [aviso] = _textos(j, 'warning')
    assert aviso == (f'A rota já tem "Ponto 2" com o checklist "Piso operacional, docas e '
                     f'armazém{PADRAO}". Tire uma das duas linhas da rota (em "Alterar") em '
                     'vez de deixar as duas iguais.')
    with app_module.app.app_context():
        from app import db
        assert db.session.get(RotaItem, itens['Doca 3']).modelo_id == d['banheiro']
    assert ler(c, f'{ROTAS}/{rid}')['divergentes'] == 1


# ── 2. Equipe: quem está nas rotas, uma pessoa = um registro ──────────────

@pytest.fixture()
def equipe_das_rotas(app_module, dois_clientes):
    """No 1º armazém do Alfa: três rotas — Manhã e Tarde (da Bia Lima) e
    Ronda (do Caio Souza). No cadastro de funcionários: "Bia Lima" SEM login
    (cadastrada à mão, antes de ter o aplicativo), a Dora (sem rota) e o Edu
    Reis duas vezes (o legado de antes da regra)."""
    from app import Client, db
    from facilities.equipes.models import Funcionario
    from facilities.rotas import servico as rotas
    d, s = dois_clientes, dois_clientes['sufixo']
    with app_module.app.app_context():
        bia = fabrica.pessoa(app_module, f'bia.e4.{s}@trino.com', 'asg', locais=[d['a1']],
                             nome='Bia Lima')
        caio = fabrica.pessoa(app_module, f'caio.e4.{s}@trino.com', 'asg', locais=[d['a1']],
                              nome='Caio Souza')
        loc = db.session.get(Client, d['a1'])
        ids = {}
        for nome, turno, inicio, fim, quem in (
                ('Manhã', '1º Turno', '06:00', '14:00', bia),
                ('Tarde', '2º Turno', '14:00', '22:00', bia),
                ('Ronda', 'Comercial', '08:00', '17:00', caio)):
            r = rotas.salvar_rota(loc, None, {
                'nome': nome, 'turno': turno, 'hora_inicio': inicio, 'hora_fim': fim,
                'tolerancia_min': '15', 'dias_semana': TODOS, 'funciona_em_feriado': '1'})
            rotas.salvar_escala(r, {'user_id': quem, 'dias_semana': TODOS,
                                    'data_inicio': '2026-01-01'})
            ids[nome] = r.id
        for nome in ('Bia Lima', 'Dora', 'Edu Reis', 'Edu Reis'):
            db.session.add(Funcionario(client_id=loc.id, nome=nome, funcao='ASG'))
        db.session.commit()
        funcs = {}
        for f in Funcionario.query.filter_by(client_id=loc.id).order_by(Funcionario.id):
            funcs.setdefault(f.nome, []).append(f.id)
    return {**d, 'bia': bia, 'caio': caio, 'rotas': ids, 'funcs': funcs}


def test_equipe_do_local_reflete_as_rotas_uma_pessoa_um_registro(app_module, equipe_das_rotas):
    """O defeito: a lista de funcionários só mostrava o cadastro feito à mão —
    quem estava nas rotas não aparecia, e a pessoa cadastrada à mão que também
    tinha login na rota existia duas vezes (um cadastro, um login)."""
    from app import Client, db
    from facilities.equipes import servico as eq
    d = equipe_das_rotas
    with app_module.app.app_context():
        equipe = eq.equipe_do_local(db.session.get(Client, d['a1']))
        resumo = [(r['nome'], r['origem'], r['rotas'], r['ligar'].id if r['ligar'] else None,
                   len(r['repetidos'])) for r in equipe]
        chaves = [r['chave'] for r in equipe]
    assert resumo == [
        # A Bia do cadastro e a Bia das rotas são UMA: falta só ligar o login.
        ('Bia Lima', 'cadastro', ['Manhã', 'Tarde'], d['bia'], 0),
        # O Caio só existia na rota: agora aparece na equipe.
        ('Caio Souza', 'rota', ['Ronda'], None, 0),
        ('Dora', 'cadastro', [], None, 0),
        # O cadastro repetido de antes da regra fica DENTRO do registro dele.
        ('Edu Reis', 'cadastro', [], None, 1)]
    assert len(set(chaves)) == len(chaves) == 4
    assert chaves[1] == f"u{d['caio']}"
    # A API da tela entrega a mesma lista, com o login a ligar e as rotas.
    tela = ler(d['c'], f"{EQUIPES}/locais/{d['a1']}")
    assert [(p['nome'], p['origem'], p['rotas']) for p in tela['equipe']] == [
        (nome, origem, rotas) for nome, origem, rotas, _l, _r in resumo]
    bia, caio, _dora, edu = tela['equipe']
    assert bia['login'] is None and bia['ligar']['id'] == d['bia']
    assert bia['funcionario']['id'] == d['funcs']['Bia Lima'][0]
    assert caio['funcionario'] is None and caio['login']['id'] == d['caio']
    assert [x['id'] for x in edu['repetidos']] == [d['funcs']['Edu Reis'][1]]
    # Ninguém aparece duas vezes: nem pelo nome, nem pelo login.
    nomes = [p['nome'] for p in tela['equipe']]
    logins = [(p['login'] or p['ligar'] or {}).get('id') for p in tela['equipe']]
    assert len(nomes) == len(set(nomes))
    assert len([x for x in logins if x]) == len({x for x in logins if x})


def test_servidor_recusa_a_mesma_pessoa_e_o_mesmo_login_duas_vezes(app_module,
                                                                   equipe_das_rotas):
    from facilities.equipes.models import Funcionario
    d = equipe_das_rotas
    c, api = d['c'], f"{EQUIPES}/locais/{d['a1']}/funcionarios"
    # A mesma pessoa, escrita de outro jeito (caixa, acento, espaços).
    for nome in ('Bia Lima', '  bia   LIMA ', 'Bía Lima'):
        j = enviar(c, api, {'nome': nome, 'funcao': 'ASG'}, status=400)
        assert j['error'].startswith('Bia Lima já está na equipe desta operação.'), nome
    # Homônimos de verdade: as duas matrículas distinguem.
    enviar(c, api, {'nome': 'Fábio Dias', 'matricula': '100'})
    enviar(c, api, {'nome': 'Fabio Dias', 'matricula': '200'})
    j = enviar(c, api, {'nome': 'Fábio Dias'}, status=400)
    assert 'informe a matrícula das duas' in j['error']
    # Ligar o login da Bia ao cadastro que já existe: vale, e continua UMA Bia.
    fid = d['funcs']['Bia Lima'][0]
    enviar(c, f'{EQUIPES}/funcionarios/{fid}', {'nome': 'Bia Lima', 'funcao': 'ASG',
                                                'user_id': str(d['bia'])})
    tela = ler(c, f"{EQUIPES}/locais/{d['a1']}")
    [bia] = [p for p in tela['equipe'] if p['nome'] == 'Bia Lima']
    assert bia['login']['id'] == d['bia'] and bia['ligar'] is None
    assert bia['rotas'] == ['Manhã', 'Tarde']
    # O mesmo login num segundo cadastro: recusado.
    j = enviar(c, api, {'nome': 'Outra Pessoa', 'user_id': str(d['bia'])}, status=400)
    assert j['error'].startswith('Este login já está ligado a Bia Lima')
    with app_module.app.app_context():
        assert Funcionario.query.filter_by(user_id=d['bia']).count() == 1
        nomes = [f.nome for f in Funcionario.query.filter_by(client_id=d['a1'], is_active=True)]
        assert nomes.count('Bia Lima') == 1 and 'Outra Pessoa' not in nomes


def test_presenca_pela_rota_liga_o_login_ao_cadastro_que_ja_existe(app_module,
                                                                   equipe_das_rotas):
    """O defeito: lançar a presença de quem estava na rota criava um SEGUNDO
    funcionário para a pessoa que já tinha cadastro (sem login) no local."""
    from app import User, db
    from facilities.equipes import servico as eq
    from facilities.equipes.models import Funcionario
    d = equipe_das_rotas
    with app_module.app.app_context():
        gerente = db.session.get(User, d['gerente'])
        bia = eq.funcionario_da_pessoa(db.session.get(User, d['bia']), d['a1'], gerente)
        caio = eq.funcionario_da_pessoa(db.session.get(User, d['caio']), d['a1'], gerente)
        db.session.commit()
        # A Bia: o cadastro que já existia ganhou o login. O Caio: nasceu um.
        assert (bia.id, bia.user_id) == (d['funcs']['Bia Lima'][0], d['bia'])
        assert caio.user_id == d['caio'] and caio.nome == 'Caio Souza'
        ativos = [f.nome for f in Funcionario.query.filter_by(client_id=d['a1'], is_active=True)]
        assert (ativos.count('Bia Lima'), ativos.count('Caio Souza')) == (1, 1)
        # De novo: devolve o mesmo, não cria outro.
        assert eq.funcionario_da_pessoa(db.session.get(User, d['bia']), d['a1'],
                                        gerente).id == bia.id
        assert Funcionario.query.filter_by(user_id=d['bia']).count() == 1


def test_equipe_do_dia_nao_repete_a_pessoa(app_module, equipe_das_rotas):
    """A escala do dia: a Bia do posto (sem login) e a Bia das rotas são uma
    linha só, que diz as rotas; o Caio, em duas rotas no dia, vem em linhas
    seguidas — a segunda marcada — e conta como UMA pessoa."""
    from app import Client, User, db
    from facilities.equipes import servico as eq
    from facilities.rotas import servico as rotas
    d = equipe_das_rotas
    with app_module.app.app_context():
        loc = db.session.get(Client, d['a1'])
        gerente = db.session.get(User, d['gerente'])
        posto = eq.salvar_posto(loc, None, {'nome': 'Portaria', 'hora_inicio': '06:00',
                                            'hora_fim': '14:00'})
        eq.salvar_escala(loc, {'funcionario_id': d['funcs']['Bia Lima'][0], 'posto_id': posto.id,
                               'dias_semana': TODOS, 'data_inicio': '2026-01-01'}, gerente)
        noite = rotas.salvar_rota(loc, None, {
            'nome': 'Ronda da noite', 'turno': 'Noturno', 'hora_inicio': '18:00',
            'hora_fim': '23:00', 'tolerancia_min': '15', 'dias_semana': TODOS,
            'funciona_em_feriado': '1'})
        rotas.salvar_escala(noite, {'user_id': d['caio'], 'dias_semana': TODOS,
                                    'data_inicio': '2026-01-01'})
        db.session.commit()
        linhas = eq.escalados_do_dia([d['a1']], DIA)
        resumo = [(x['nome'], x['posto_nome'], x['continua'],
                   sorted(r.nome for r in x.get('tambem_na_rota') or []))
                  for x in linhas]
        pessoas = eq.pessoas_do_dia(linhas)
        chaves = [x['pessoa_chave'] for x in linhas]
    assert resumo == [
        ('Bia Lima', 'Portaria', False, ['Manhã', 'Tarde']),
        ('Caio Souza', 'Rota Ronda', False, []),
        ('Caio Souza', 'Rota Ronda da noite', True, [])]
    assert pessoas == 2 and chaves == [f"u{d['bia']}", f"u{d['caio']}", f"u{d['caio']}"]
    # A "Equipe de hoje" (a API do aplicativo) entrega o mesmo: uma linha da
    # Bia, com as rotas no detalhe, e a segunda linha do Caio marcada.
    loc = _local_da_equipe(d['c'], d['a1'])
    assert loc['pessoas'] == 2
    assert [(x['funcionario'], x['continua']) for x in loc['linhas']] == [
        ('Bia Lima', False), ('Caio Souza', False), ('Caio Souza', True)]
    assert loc['linhas'][0]['detalhe'].endswith(' · também na rota Manhã, Tarde')
    assert loc['linhas'][1]['pessoa'] == loc['linhas'][2]['pessoa'] != loc['linhas'][0]['pessoa']


@pytest.mark.parametrize('a, b, igual', [
    ('José da Silva', '  jose   DA silva ', True),
    ('Ana', 'Aná', True),
    ('Ana Lima', 'Ana Lins', False),
    ('', '', True),
])
def test_mesmo_nome_ignora_caixa_acento_e_espaco(a, b, igual):
    from facilities.equipes.servico import mesmo_nome
    assert (mesmo_nome(a) == mesmo_nome(b)) is igual


# ── 3. Paradas de madrugada: a data completa junto da hora ────────────────

@pytest.mark.parametrize('quando, agora, vira, esperado', [
    # A parada das 09:00 de hoje, num turno do dia: só a hora.
    ('2027-04-06 09:00', '2027-04-06 10:00', False, None),
    # Madrugada (00:00 a 05:59): sempre com a data.
    ('2027-04-06 00:30', '2027-04-06 02:47', False, '06/04/2027'),
    ('2027-04-06 05:59', '2027-04-06 10:00', False, '06/04/2027'),
    ('2027-04-06 06:00', '2027-04-06 10:00', False, None),
    # A de ontem às 23:40 ainda na tela, e a de amanhã vista hoje.
    ('2027-04-05 23:40', '2027-04-06 00:10', False, '05/04/2027'),
    ('2027-04-07 00:30', '2027-04-06 22:00', False, '07/04/2027'),
    # O turno que atravessa a meia-noite: toda hora dele sai com a data.
    ('2027-04-06 22:15', '2027-04-06 22:30', True, '06/04/2027'),
    # A virada do ano e a do mês não confundem o dia.
    ('2027-01-01 00:05', '2026-12-31 23:50', False, '01/01/2027'),
    ('2027-02-28 23:55', '2027-03-01 00:05', False, '28/02/2027'),
])
def test_data_completa_quando_a_hora_sozinha_e_ambigua(quando, agora, vira, esperado):
    def utc(texto):
        dia, hora = texto.split(' ')
        return _as(date.fromisoformat(dia), hora)
    assert tempo.data_se_ambigua(utc(quando), utc(agora), vira) == esperado
    hora = quando.split(' ')[1]
    assert tempo.hora_com_data(utc(quando), utc(agora), vira) == (
        f'{esperado} {hora}' if esperado else hora)
    assert tempo.e_madrugada(utc(quando)) is (int(hora[:2]) < 6)


def test_data_completa_sem_instante_nao_inventa():
    assert tempo.data_se_ambigua(None) is None


def test_paradas_da_madrugada_saem_com_a_data_completa_no_ao_vivo(app_module, cena):
    """O defeito: às 02:30 a vigília que começou ontem dizia "Está devendo:
    23:00, 02:00" — sem dizer que a das 23:00 era de ontem e a das 02:00, de
    hoje. E a parada feita à 00:30 saía como "00:30", de dia nenhum."""
    from app import db
    from facilities.rotas import ao_vivo
    d = cena
    ontem, amanha = DIA - timedelta(days=1), DIA + timedelta(days=1)
    with app_module.app.app_context():
        p = ao_vivo.painel(_locais(d), agora=_as(DIA, '02:30'))
        # A parada das 23:00 de ontem, feita à 00:30 de hoje.
        t23, _t02 = _tarefas(d['vigilia'], ontem)
        _executar(t23, d['bia'], _as(DIA, '00:30'), no_prazo=False)
        db.session.commit()
        depois = ao_vivo.painel(_locais(d), agora=_as(DIA, '02:30'))
    br = '%d/%m/%Y'
    vigilia = _turno(p, d['a2'], 'Noturno', de_ontem=True)
    # O turno e a rota dizem as duas datas.
    periodo = f'das 22:00 de {ontem.strftime(br)} às 06:00 de {DIA.strftime(br)}'
    assert vigilia['periodo'] == periodo and vigilia['horario'] == 'das 22:00 às 06:00'
    [rota] = vigilia['rotas']
    assert rota['periodo'] == periodo
    # Cada parada atrasada com o dia dela: a de antes e a de depois da virada.
    assert [(a['hora'], a['data']) for a in rota['atrasadas_lista']] == [
        ('23:00', ontem.strftime(br)), ('02:00', DIA.strftime(br))]
    # A vigília de hoje (ainda não começou): a próxima parada é de hoje à
    # noite, e o turno acaba amanhã — tudo com a data.
    de_hoje = _turno(p, d['a2'], 'Noturno', de_ontem=False)
    assert de_hoje['periodo'] == (
        f'das 22:00 de {DIA.strftime(br)} às 06:00 de {amanha.strftime(br)}')
    assert (de_hoje['rotas'][0]['proxima']['hora'], de_hoje['rotas'][0]['proxima']['data']) == (
        '23:00', DIA.strftime(br))
    # O turno do dia continua só com a hora: sem a chave ``data``.
    ronda = _turno(p, d['a2'], '1º Turno')
    assert ronda['periodo'] is None and ronda['rotas'][0]['periodo'] is None
    assert ronda['rotas'][0]['proxima']['hora'] == '08:00'
    assert 'data' not in ronda['rotas'][0]['proxima']
    # A parada feita de madrugada: a hora com a data de HOJE.
    feita = _turno(depois, d['a2'], 'Noturno', de_ontem=True)['rotas'][0]
    assert (feita['ultima']['hora'], feita['ultima']['data']) == ('00:30', DIA.strftime(br))
    assert [(a['hora'], a['data']) for a in feita['atrasadas_lista']] == [
        ('02:00', DIA.strftime(br))]


def test_turno_do_dia_segue_so_com_a_hora(app_module, cena):
    """Às 10:00, na rota da manhã, nada ganha data: a hora basta. E a vigília
    que acabou às 06:00 diz em que dia terminou."""
    from app import db
    from facilities.rotas import ao_vivo
    from facilities.rotas import servico as rotas
    d = cena
    ontem = DIA - timedelta(days=1)
    with app_module.app.app_context():
        _manha_em_andamento(d)
        t23, t02 = _tarefas(d['vigilia'], ontem)
        _executar(t23, d['bia'], _as(ontem, '23:05'))
        _executar(t02, d['bia'], _as(DIA, '02:04'))
        db.session.commit()
        rotas.fechar_perdidas(_as(DIA, '06:05'))
        db.session.commit()
        p = ao_vivo.painel(_locais(d), agora=_as(DIA, '10:00'))
    [manha] = _turno(p, d['a1'], '1º Turno')['rotas']
    assert manha['periodo'] is None
    assert manha['ultima']['hora'] == '09:10' and 'data' not in manha['ultima']
    assert manha['proxima']['hora'] == '11:00' and 'data' not in manha['proxima']
    assert manha['desvios_lista'] and all('data' not in x for x in manha['desvios_lista'])
    # A vigília terminou de madrugada: "Terminou em 06/04/2027 às 02:04".
    [vigilia] = _turno(p, d['a2'], 'Noturno', de_ontem=True)['rotas']
    assert (vigilia['terminou'], vigilia['terminou_data']) == ('02:04', DIA.strftime('%d/%m/%Y'))
    assert (vigilia['ultima']['hora'], vigilia['ultima']['data']) == (
        '02:04', DIA.strftime('%d/%m/%Y'))


def test_api_do_ao_vivo_entrega_as_datas_para_a_tela(app_module, cena, monkeypatch):
    """A API da tela (o JSON que o React lê) leva o período com as duas datas
    e a data de cada parada da madrugada."""
    from facilities.rotas import telas as rt
    d = cena
    de_verdade = rt.contexto_ao_vivo
    monkeypatch.setattr(rt, 'contexto_ao_vivo',
                        lambda args: de_verdade(args, agora=_as(DIA, '02:30')))
    tela = ler(d['c'], f'{ROTAS}/ao-vivo')
    ontem = DIA - timedelta(days=1)
    [local] = [x for g in tela['grupos'] for x in g['locais'] if x['id'] == d['a2']]
    [vigilia] = [t for t in local['turnos'] if t['nome'] == 'Noturno' and t['de_ontem']]
    assert vigilia['periodo'] == (
        f"das 22:00 de {ontem.strftime('%d/%m/%Y')} às 06:00 de {DIA.strftime('%d/%m/%Y')}")
    assert vigilia['rotas'][0]['atrasadas_lista'] == [
        {'onde': vigilia['rotas'][0]['atrasadas_lista'][0]['onde'], 'hora': '23:00',
         'data': ontem.strftime('%d/%m/%Y')},
        {'onde': vigilia['rotas'][0]['atrasadas_lista'][1]['onde'], 'hora': '02:00',
         'data': DIA.strftime('%d/%m/%Y')}]
    assert (tela['agora'], tela['data_br']) == ('02:30', DIA.strftime('%d/%m/%Y'))


# ── 5. Aviso pelo QR: a frase não parece conta em dobro ───────────────────

@pytest.mark.parametrize('abertos, atrasados, com_linha, esperado', [
    (0, 0, True, ''),
    (1, 0, True, '1 aviso pelo QR em aberto, que não está fora do prazo.'),
    (3, 0, True, '3 avisos pelo QR em aberto, nenhum fora do prazo.'),
    (1, 1, True, '1 aviso pelo QR em aberto, fora do prazo. É o mesmo aviso de '
                 '"Atrasado agora", acima: não é outro.'),
    (1, 1, False, '1 aviso pelo QR em aberto, fora do prazo.'),
    (2, 2, True, '2 avisos pelo QR em aberto, todos fora do prazo. São os mesmos avisos de '
                 '"Atrasado agora", acima: não são outros.'),
    (3, 1, True, '3 avisos pelo QR em aberto: 1 fora do prazo e 2 no prazo ou sem prazo. O que '
                 'está fora do prazo é o mesmo aviso de "Atrasado agora", acima: não é outro.'),
    (5, 2, True, '5 avisos pelo QR em aberto: 2 fora do prazo e 3 no prazo ou sem prazo. Os 2 '
                 'fora do prazo são os mesmos avisos de "Atrasado agora", acima: não são '
                 'outros.'),
    (5, 2, False, '5 avisos pelo QR em aberto: 2 fora do prazo e 3 no prazo ou sem prazo.'),
    # Entrada torta não vira conta impossível: os atrasados cabem nos abertos.
    (2, 9, False, '2 avisos pelo QR em aberto, todos fora do prazo.'),
])
def test_frase_dos_avisos_pelo_qr(abertos, atrasados, com_linha, esperado):
    from facilities import atrasos
    assert atrasos.avisos_em_palavras(abertos, atrasados, com_linha) == esperado


def test_aviso_pelo_qr_na_equipe_de_hoje_sem_parecer_dupla_contagem(app_module,
                                                                    atrasados_agora):
    """O defeito (de apresentação): "Atrasado agora: … 1 aviso pelo QR" e, logo
    abaixo, "2 avisos do público em aberto · 1 fora do prazo" — o mesmo aviso
    com dois nomes parecia contado duas vezes. A conta NÃO muda: muda a frase."""
    from app import User, db
    from facilities import atrasos
    from facilities.rotas.models import OcorrenciaPublica
    d = atrasados_agora
    loc = _local_da_equipe(d['c'], d['a1'])
    # Os números de sempre: 2 em aberto, 1 fora do prazo (e agora o que sobra).
    assert {k: loc['avisos'][k] for k in ('abertos', 'atrasados', 'no_prazo')} == {
        'abertos': 2, 'atrasados': 1, 'no_prazo': 1}
    assert loc['avisos']['abertos'] == loc['avisos']['atrasados'] + loc['avisos']['no_prazo']
    assert loc['avisos']['texto'] == (
        '2 avisos pelo QR em aberto: 1 fora do prazo e 1 no prazo ou sem prazo. O que está '
        'fora do prazo é o mesmo aviso de "Atrasado agora", acima: não é outro.')
    assert 'público' not in loc['avisos']['texto']
    # "Atrasado agora" continua a mesma conta de antes (teste de estresse 3):
    # o aviso entra UMA vez nela.
    assert (loc['atraso']['total'], loc['atraso']['texto']) == (
        4, '1 parada da rota, 1 chamado, 1 aviso pelo QR e 1 cobrança do cliente')
    with app_module.app.app_context():
        conta = atrasos.para(db.session.get(User, d['gerente']), [d['a1']])[d['a1']]
        assert conta['avisos'] == loc['avisos']['atrasados'] == 1
        assert OcorrenciaPublica.query.filter_by(client_id=d['a1']).count() == 2
    # O local sem aviso nenhum não ganha frase.
    assert not _local_da_equipe(d['c'], d['a2'])['avisos']


# ── 6. Hierarquia: o superior conferido pelo perfil, no servidor ──────────

def test_tabela_do_superior_por_perfil_e_coerente():
    """Todo perfil que pode ser superior está num nível ACIMA de quem responde
    a ele (a cadeia não fecha ciclo), e quem fica fora da cadeia não entra."""
    from facilities.core import hierarquia as h
    from facilities.core.models import NIVEL_NA_CADEIA, PERFIS
    assert set(h.SUPERIORES_POR_PERFIL) == set(NIVEL_NA_CADEIA)
    for perfil, superiores in h.SUPERIORES_POR_PERFIL.items():
        for sup in superiores:
            assert NIVEL_NA_CADEIA[sup] < NIVEL_NA_CADEIA[perfil], (perfil, sup)
    assert h.SUPERIORES_POR_PERFIL['gerente'] == ()
    assert h.SUPERIORES_POR_PERFIL['asg'] == ('gerente', 'pleno', 'supervisor', 'encarregado')
    # O técnico não lidera ninguém; o encarregado, só o ASG.
    assert 'tecnico' not in h.PERFIS_QUE_LIDERAM and 'asg' not in h.PERFIS_QUE_LIDERAM
    assert [p for p, sups in h.SUPERIORES_POR_PERFIL.items() if 'encarregado' in sups] == ['asg']
    for fora in ('master', 'visualizador', 'cliente'):
        assert h.perfis_de_superior(fora) is None
    para_a_tela = h.superiores_por_perfil_para_a_tela()
    assert set(para_a_tela) == set(PERFIS)
    assert para_a_tela['master'] == para_a_tela['cliente'] == para_a_tela['gerente'] == []
    assert para_a_tela['tecnico'] == ['gerente', 'pleno', 'supervisor']


@pytest.mark.parametrize('perfil, superior, comeco', [
    ('asg', 'encarregado', None),
    ('asg', 'gerente', None),
    ('tecnico', 'supervisor', None),
    ('encarregado', 'pleno', None),
    ('supervisor', 'gerente', None),
    ('pleno', 'gerente', None),
    # Acima no desenho, mas não lidera este perfil.
    ('asg', 'tecnico', 'ASG responde a gerente, coordenador, supervisor ou encarregado. Téo é '
                       'Técnico de manutenção, perfil que não tem este abaixo dele'),
    # No mesmo nível ou abaixo.
    ('tecnico', 'encarregado', 'O superior precisa estar num nível acima'),
    ('encarregado', 'encarregado', 'O superior precisa estar num nível acima'),
    ('supervisor', 'encarregado', 'O superior precisa estar num nível acima'),
    ('pleno', 'supervisor', 'O superior precisa estar num nível acima'),
    ('asg', 'asg', 'O superior precisa estar num nível acima'),
    # Fora da cadeia, dos dois lados.
    ('asg', 'master', 'O superior precisa estar num nível acima'),
    ('asg', 'cliente', 'O superior precisa estar num nível acima'),
    ('gerente', 'gerente', 'O superior precisa estar num nível acima, e o gerente é o topo'),
    ('master', 'gerente', 'Administrador, diretoria e cliente ficam fora da cadeia'),
    ('cliente', 'gerente', 'Administrador, diretoria e cliente ficam fora da cadeia'),
    ('visualizador', 'gerente', 'Administrador, diretoria e cliente ficam fora da cadeia'),
])
def test_recusa_do_superior_por_perfil(perfil, superior, comeco):
    from facilities.core.hierarquia import recusa_do_superior
    recusa = recusa_do_superior(perfil, superior, 'Téo')
    if comeco is None:
        assert recusa is None
    else:
        assert recusa.startswith(comeco), recusa


def _editar(c, uid, email, role, superior, status=200, **extra):
    dados = {'name': 'Pessoa E4', 'email': email, 'role': role,
             'superior_id': str(superior or ''), 'is_active': '1', **extra}
    return enviar(c, f'/api/v1/admin/usuarios/{uid}', dados, status=status)


def test_pessoas_e_acessos_recusa_superior_invalido_para_o_perfil(app_module, cadeia,  # noqa: F811
                                                                  auth_client):
    """O defeito: o servidor aceitava o ASG abaixo de um técnico (só olhava
    "um nível acima") — par que tela nenhuma oferece. Agora a régua é por
    perfil, e é o servidor que recusa (a tela só deixa de oferecer)."""
    from app import User, db
    hospital = cadeia['locais']['Hospital Norte']
    with app_module.app.app_context():
        tec = fabrica.pessoa(app_module, 'tec.e4@trino.com', 'tecnico', locais=['Hospital Norte'],
                             superior_id=cadeia['sup'], nome='Téo Técnico')
        asg = fabrica.pessoa(app_module, 'asg.e4@trino.com', 'asg', locais=['Hospital Norte'],
                             superior_id=cadeia['enc'], nome='Ana Auxiliar')

    def superior_de(uid):
        with app_module.app.app_context():
            return db.session.get(User, uid).superior_id
    # ASG abaixo do técnico: recusado, e nada muda no banco.
    j = _editar(auth_client, asg, 'asg.e4@trino.com', 'asg', tec, status=400, clients=[hospital])
    assert j['error'] == (
        'ASG responde a gerente, coordenador, supervisor ou encarregado. Téo Técnico é Técnico '
        'de manutenção, perfil que não tem este abaixo dele: escolha outra pessoa.')
    assert superior_de(asg) == cadeia['enc']
    # Técnico abaixo do encarregado (mesmo nível): recusado.
    j = _editar(auth_client, tec, 'tec.e4@trino.com', 'tecnico', cadeia['enc'], status=400,
                clients=[hospital])
    assert j['error'].startswith('O superior precisa estar num nível acima') and (
        'Técnico de manutenção responde a gerente, coordenador ou supervisor' in j['error'])
    assert superior_de(tec) == cadeia['sup']
    # Coordenador abaixo do supervisor; gerente abaixo de qualquer um: recusados.
    j = _editar(auth_client, cadeia['coord2'], 'coord2.cadeia@trino.com', 'pleno', cadeia['sup'],
                status=400, clients=[cadeia['locais']['Condomínio Sul']])
    assert 'Coordenador responde a gerente' in j['error']
    j = _editar(auth_client, cadeia['ger'], 'ger.cadeia@trino.com', 'gerente', cadeia['coord'],
                status=400)
    assert 'o gerente é o topo da cadeia' in j['error']
    assert superior_de(cadeia['ger']) is None and superior_de(cadeia['coord2']) is None
    # Superior que não existe (ou a própria pessoa): recusado, sem erro 500.
    for sup in (999999999, asg):
        r = auth_client.post(f'/api/v1/admin/usuarios/{asg}', data={
            'name': 'Ana', 'email': 'asg.e4@trino.com', 'role': 'asg', 'superior_id': str(sup),
            'is_active': '1', 'clients': [hospital]})
        assert r.status_code == 400 and r.is_json, (sup, r.status_code)
    # O que a régua permite continua valendo: ASG sob o supervisor (pula o
    # encarregado) e técnico sob o coordenador.
    _editar(auth_client, asg, 'asg.e4@trino.com', 'asg', cadeia['sup'], clients=[hospital])
    _editar(auth_client, tec, 'tec.e4@trino.com', 'tecnico', cadeia['coord'], clients=[hospital])
    assert (superior_de(asg), superior_de(tec)) == (cadeia['sup'], cadeia['coord'])
    # A tela recebe a mesma tabela, pronta — oferece só quem o servidor aceita.
    tela = ler(auth_client, '/api/v1/admin/usuarios')
    assert tela['superiores_por_perfil']['asg'] == ['gerente', 'pleno', 'supervisor',
                                                    'encarregado']
    assert tela['superiores_por_perfil']['tecnico'] == ['gerente', 'pleno', 'supervisor']
    assert tela['superiores_por_perfil']['gerente'] == []
    assert tela['superiores_por_perfil']['master'] == []


def test_trocar_o_perfil_de_quem_lidera_segue_a_tabela(app_module, cadeia,  # noqa: F811
                                                       auth_client):
    """O encarregado com um ASG abaixo não vira técnico (o técnico não lidera
    equipe): antes a troca passava, e o ASG ficava sob um técnico."""
    from app import User, db
    hospital = cadeia['locais']['Hospital Norte']
    with app_module.app.app_context():
        fabrica.pessoa(app_module, 'asg2.e4@trino.com', 'asg', locais=['Hospital Norte'],
                       superior_id=cadeia['enc'], nome='Bruno Auxiliar')
    j = _editar(auth_client, cadeia['enc'], 'enc.cadeia@trino.com', 'tecnico', cadeia['sup'],
                status=400, clients=[hospital])
    assert j['error'].startswith('Bruno Auxiliar está abaixo desta pessoa na cadeia.')
    with app_module.app.app_context():
        assert db.session.get(User, cadeia['enc']).role == 'encarregado'
    # Sem ninguém abaixo, a troca vale.
    j = _editar(auth_client, cadeia['enc2'], 'enc2.cadeia@trino.com', 'tecnico',
                cadeia['coord2'], clients=[cadeia['locais']['Condomínio Sul']])
    with app_module.app.app_context():
        assert db.session.get(User, cadeia['enc2']).role == 'tecnico'


def test_convite_recusa_superior_invalido_para_o_perfil(app_module, dois_clientes):
    """A mesma régua no convite (o passo "Equipe" do Novo contrato), e na
    conta que nasce dele."""
    from app import User, db
    from facilities.cadastros import montagem
    from facilities.cadastros.models import Convite
    d, s = dois_clientes, dois_clientes['sufixo']
    c = d['c']
    r, j = _convidar(c, d['a1'], role='tecnico', nome='Téo Pendente',
                     email=f'teo.e4.{s}@trino.com')
    assert r.status_code == 200, j
    r, j = _convidar(c, d['a1'], role='encarregado', nome='Enzo Pendente',
                     email=f'enzo.e4.{s}@trino.com')
    assert r.status_code == 200, j
    with app_module.app.app_context():
        teo = User.por_email(f'teo.e4.{s}@trino.com').id
        enzo = User.por_email(f'enzo.e4.{s}@trino.com').id
    # ASG respondendo ao técnico: recusado no servidor, com a frase.
    r, j = _convidar(c, d['a1'], role='asg', nome='Aux Um', email=f'aux1.e4.{s}@trino.com',
                     superior_id=str(teo))
    assert r.status_code == 400, j
    assert j['error'] == (
        'ASG responde a gerente, coordenador, supervisor ou encarregado. Téo Pendente é Técnico '
        'de manutenção, perfil que não tem este abaixo dele: escolha outra pessoa.')
    with app_module.app.app_context():
        assert User.por_email(f'aux1.e4.{s}@trino.com') is None
    # Técnico respondendo ao encarregado: recusado.
    r, j = _convidar(c, d['a1'], role='tecnico', nome='Tec Dois', email=f'tec2.e4.{s}@trino.com',
                     superior_id=str(enzo))
    assert r.status_code == 400 and j['error'].startswith(
        'O superior precisa estar num nível acima'), j
    # A tela do convite recebe a tabela e só oferece quem lidera.
    tela = ler(c, f"{CADASTROS}/novo-contrato/{d['a1']}/equipe")
    assert tela['superiores_por_perfil']['asg'] == ['gerente', 'pleno', 'supervisor',
                                                    'encarregado']
    assert 'Téo Pendente' not in [x['nome'] for x in tela['superiores']]
    assert 'Enzo Pendente' in [x['nome'] for x in tela['superiores']]
    # ASG respondendo ao encarregado: vale, e a conta nasce com o superior.
    r, j = _convidar(c, d['a1'], role='asg', nome='Aux Dois', email=f'aux2.e4.{s}@trino.com',
                     superior_id=str(enzo))
    assert r.status_code == 200, j
    token = _token(j['link'])
    with app_module.app.app_context():
        aux = User.por_email(f'aux2.e4.{s}@trino.com')
        assert aux.superior_id == enzo
        aux_id = aux.id
    # Com o ASG abaixo, o encarregado não vira técnico pela tela de Pessoas…
    admin = app_module.app.test_client()
    admin.post('/login', data={'email': 'admin@grupotrino.com.br',
                               'password': os.environ['ADMIN_PASSWORD']})
    j = _editar(admin, enzo, f'enzo.e4.{s}@trino.com', 'tecnico', '', status=400,
                clients=[d['a1']])
    assert j['error'].startswith('Aux Dois está abaixo desta pessoa na cadeia.')
    # … e se o perfil dele mudar por fora (dado antigo), a conta do convite
    # refeita NÃO fica sob quem não pode ser superior dela.
    with app_module.app.app_context():
        db.session.get(User, enzo).role = 'tecnico'
        db.session.commit()
        convite = Convite.query.filter_by(usuario_id=aux_id).one()
        conta = montagem._conta_do_convite(convite, db.session.get(User, aux_id))
        db.session.commit()
        assert conta.id == aux_id and conta.superior_id is None
        assert conta.role == 'asg' and [x.id for x in conta.clients] == [d['a1']]
    # O convite continua valendo: a pessoa entra, sem superior, e a gestão escolhe outro.
    r = app_module.app.test_client().post(f'/convite/{token}', data={
        'senha': 'senha-forte-e4', 'confirma': 'senha-forte-e4'})
    assert r.status_code == 302
    with app_module.app.app_context():
        u = db.session.get(User, aux_id)
        assert u.superior_id is None and not u.convite_pendente
        fabrica.CRIADAS.add(u.email)


# ── 7. A migração que apaga os 3 clientes vazios do teste ─────────────────

RAIZ = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
_spec = importlib.util.spec_from_file_location(
    'mig_b7e4d2a9c1f3',
    os.path.join(RAIZ, 'migrations', 'versions',
                 'b7e4d2a9c1f3_estresse4_apaga_clientes_vazios.py'))
MIG = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(MIG)

B = 940000          # ids altos: nunca colidem com o que a suíte cria
MU, NU, XI = '[ESTRESSE-4] Mu Transportes', '[ESTRESSE-4] Nu Varejo', '[ESTRESSE-4] Xi Condomínios'
QUARENTENA = '_quarentena_b7e4d2a9c1f3_contratantes'


def _rodar(conn, passo):
    from alembic.migration import MigrationContext
    from alembic.operations import Operations
    with Operations.context(MigrationContext.configure(conn)):
        getattr(MIG, passo)()


def _inserir(conn, modelo, **valores):
    conn.execute(modelo.__table__.insert().values(**valores))


def _semear_clientes(conn, vinculo):
    """Uma empresa com: o Mu e o Xi VAZIOS; o Nu com um vínculo (``vinculo``:
    um local, uma conta do portal ou um convite); e três clientes que NÃO
    podem ser tocados — um de verdade, um do teste com outro nome e um com o
    nome quase igual (outra caixa)."""
    from facilities.cadastros.models import Contratante, Convite, Empresa
    from facilities.core.models import Client, User
    _inserir(conn, Empresa, id=B, nome='Empresa E4 da migração')
    _inserir(conn, User, id=B + 1, name='Adm E4', email='adm.e4.mig@trino.com',
             email_index='e4-mig-adm', password_hash='x', role='master')
    nomes = {B + 11: MU, B + 12: NU, B + 13: XI, B + 14: 'Cliente de verdade E4',
             B + 15: '[ESTRESSE-4] Omicron Indústria', B + 16: MU.lower()}
    for cid, nome in nomes.items():
        _inserir(conn, Contratante, id=cid, empresa_id=B, nome=nome, centro_custo='E4',
                 gerente_id=B + 1 if cid == B + 11 else None)
    if vinculo == 'local':
        _inserir(conn, Client, id=B + 21, name='Local do Nu E4', contratante_id=B + 12)
    elif vinculo == 'conta':
        _inserir(conn, User, id=B + 22, name='Contato do Nu', email='contato.nu.e4@nu.com',
                 email_index='e4-mig-contato', password_hash='x', role='cliente',
                 cliente_id=B + 12)
    elif vinculo == 'convite':
        _inserir(conn, Convite, id=B + 23, token_hash='e4-mig-token', nome='Convidado do Nu',
                 email='convidado.nu.e4@nu.com', email_index='e4-mig-convite', role='cliente',
                 cliente_id=B + 12, criado_por_id=B + 1,
                 expira_em=datetime.utcnow() + timedelta(days=7))
    return nomes


def _clientes(conn):
    return {r[0]: r[1] for r in conn.execute(sa.text(
        'SELECT id, nome FROM contratantes WHERE id >= :b ORDER BY id'), {'b': B})}


def _linhas_de(conn, tabela):
    return [tuple(str(v) for v in r) for r in conn.execute(sa.text(
        f'SELECT * FROM {tabela} WHERE id >= :b ORDER BY id'), {'b': B})]


MOTIVO = {'local': 'tem 1 local', 'conta': 'tem 1 conta do portal do cliente',
          'convite': 'tem 1 convite'}


def _ida_volta_ida(conn, vinculo):
    nomes = _semear_clientes(conn, vinculo)
    antes = _linhas_de(conn, 'contratantes')
    total_antes = conn.execute(sa.text('SELECT COUNT(*) FROM contratantes')).scalar()
    _rodar(conn, 'upgrade')
    # Saíram o Mu e o Xi (vazios). O Nu (com vínculo) ficou, e mais ninguém saiu.
    ficam = {k: v for k, v in nomes.items() if k not in (B + 11, B + 13)}
    assert _clientes(conn) == ficam
    assert conn.execute(sa.text('SELECT COUNT(*) FROM contratantes')).scalar() == total_antes - 2
    # A quarentena guarda as duas linhas inteiras (a regra da casa).
    guardados = {r[0]: (r[1], r[2]) for r in conn.execute(sa.text(
        f'SELECT id, nome, gerente_id FROM {QUARENTENA} ORDER BY id'))}
    assert guardados == {B + 11: (MU, B + 1), B + 13: (XI, None)}
    # A trilha dos cadastros diz o que saiu e como era.
    eventos = conn.execute(sa.text(
        "SELECT entidade_id, acao, antes_json, depois_json, user_id FROM cadastro_eventos "
        "WHERE entidade = 'contratante' AND entidade_id >= :b ORDER BY entidade_id"),
        {'b': B}).fetchall()
    assert [(e[0], e[1], e[4]) for e in eventos] == [(B + 11, 'apagado', None),
                                                     (B + 13, 'apagado', None)]
    assert json.loads(eventos[0][2])['nome'] == MU
    assert json.loads(eventos[0][3]) == {'nome': None, 'is_active': False}
    # O administrador recebe o resultado, cliente a cliente, com o motivo.
    [aviso] = conn.execute(sa.text(
        'SELECT title, message FROM notifications WHERE user_id = :u'), {'u': B + 1}).fetchall()
    assert aviso[0] == 'Clientes de teste do estresse 4: resultado da limpeza'
    assert f'"{MU}" (id {B + 11}): apagado — estava vazio.' in aviso[1]
    assert f'"{XI}" (id {B + 13}): apagado — estava vazio.' in aviso[1]
    assert f'"{NU}" (id {B + 12}): NÃO apagado — {MOTIVO[vinculo]}.' in aviso[1]
    assert 'Omicron' not in aviso[1] and 'Cliente de verdade' not in aviso[1]
    depois = _linhas_de(conn, 'contratantes')
    # A volta devolve as duas linhas, iguais, com o mesmo id.
    _rodar(conn, 'downgrade')
    assert _linhas_de(conn, 'contratantes') == antes
    # De novo: o mesmo resultado, sem duplicar a quarentena.
    _rodar(conn, 'upgrade')
    assert _linhas_de(conn, 'contratantes') == depois
    assert conn.execute(sa.text(f'SELECT COUNT(*) FROM {QUARENTENA}')).scalar() == 2
    # Outra vez, já sem o que apagar: só o Nu existe, e continua existindo.
    _rodar(conn, 'upgrade')
    assert _clientes(conn) == ficam


@pytest.mark.parametrize('vinculo', ['local', 'conta', 'convite'])
def test_migracao_apaga_so_os_clientes_vazios_do_estresse_4(app_module, vinculo):
    """Só os três nomes, só os vazios; quarentena antes do DELETE; trilha e
    aviso; a volta devolve. No Postgres roda no banco da suíte, numa transação
    desfeita no fim; no SQLite, num banco temporário só deste teste."""
    from app import db
    url = os.environ.get('TEST_DATABASE_URL', '').strip()
    with app_module.app.app_context():
        if 'postgres' in url:
            db.session.remove()
            conn = db.engine.connect()
            trans = conn.begin()
            try:
                _ida_volta_ida(conn, vinculo)
            finally:
                trans.rollback()
                conn.close()
            return
        fd, caminho = tempfile.mkstemp(suffix='.db')
        os.close(fd)
        motor = sa.create_engine(f'sqlite:///{caminho}')
        try:
            db.metadata.create_all(motor)
            with motor.connect() as conn:
                trans = conn.begin()
                _ida_volta_ida(conn, vinculo)
                trans.commit()
        finally:
            motor.dispose()
            os.remove(caminho)


def test_migracao_sem_os_clientes_do_teste_nao_faz_nada(app_module):
    """Desenvolvimento e CI: o banco não tem esses nomes — nada é criado
    (nem a quarentena), nada é apagado, ninguém é avisado."""
    from app import db
    fd, caminho = tempfile.mkstemp(suffix='.db')
    os.close(fd)
    motor = sa.create_engine(f'sqlite:///{caminho}')
    try:
        with app_module.app.app_context():
            db.metadata.create_all(motor)
            with motor.connect() as conn:
                trans = conn.begin()
                from facilities.cadastros.models import Contratante, Empresa
                _inserir(conn, Empresa, id=B, nome='Empresa E4 da migração')
                _inserir(conn, Contratante, id=B + 14, empresa_id=B, nome='Cliente de verdade E4')
                _rodar(conn, 'upgrade')
                assert _clientes(conn) == {B + 14: 'Cliente de verdade E4'}
                assert QUARENTENA not in sa.inspect(conn).get_table_names()
                assert conn.execute(sa.text('SELECT COUNT(*) FROM notifications')).scalar() == 0
                assert conn.execute(sa.text('SELECT COUNT(*) FROM cadastro_eventos')).scalar() == 0
                _rodar(conn, 'downgrade')
                assert _clientes(conn) == {B + 14: 'Cliente de verdade E4'}
                trans.commit()
    finally:
        motor.dispose()
        os.remove(caminho)


def test_migracao_confere_todas_as_tabelas_que_apontam_para_o_cliente(app_module):
    """A conferência de "está vazio" lê do banco TODA chave estrangeira para
    ``contratantes`` — se nascer uma tabela nova ligada ao cliente, ela entra
    sozinha. As três que existiam quando a limpeza rodou têm rótulo;
    ``contratos`` nasceu depois (migração c3f9a1d5e7b2), quando a limpeza já
    tinha acontecido."""
    from app import db
    with app_module.app.app_context():
        insp = sa.inspect(db.engine)
        apontam = sorted((t, c) for t in insp.get_table_names()
                         if not t.startswith('_quarentena_')
                         for fk in insp.get_foreign_keys(t) if fk['referred_table'] == 'contratantes'
                         for c in fk['constrained_columns'])
    assert apontam == [('clients', 'contratante_id'), ('contratos', 'contratante_id'),
                       ('convites', 'cliente_id'), ('users', 'cliente_id')]
    assert set(apontam) - set(MIG.ROTULOS) == {('contratos', 'contratante_id')}
    assert MIG.NOMES == (MU, NU, XI) and MIG.down_revision == 'a9c4e7f1b2d6'


def test_trilha_dos_cadastros_sabe_dizer_apagado(app_module, auth_client):
    """O evento que a migração grava — cliente que não existe mais, sem autor
    (``user_id`` nulo) — abre na trilha dos cadastros: "Cliente · Apagado ·
    sistema", com o nome que ele tinha."""
    from facilities.cadastros.models import ACOES, CadastroEvento
    from facilities.extensions import db
    assert ACOES['apagado'] == 'Apagado'
    sumido = B + 77                      # id de um cliente que não existe
    with app_module.app.app_context():
        ev = CadastroEvento(
            entidade='contratante', entidade_id=sumido, client_id=None, acao='apagado',
            antes_json=json.dumps({'id': sumido, 'nome': MU, 'centro_custo': 'E4-MU',
                                   'gerente_id': None, 'is_active': True,
                                   'created_at': '2026-12-27T12:00:00'}, ensure_ascii=False),
            depois_json=json.dumps({'nome': None, 'is_active': False}), user_id=None)
        db.session.add(ev)
        db.session.commit()
        eid = ev.id
    try:
        d = ler(auth_client, '/api/v1/cadastros/trilha?entidade=contratante')
        [na_tela] = [e for e in d['eventos'] if e['id'] == eid]
        assert (na_tela['entidade'], na_tela['acao'], na_tela['autor']) == (
            'Cliente', 'Apagado', 'sistema')
        assert na_tela['entidade_id'] == sumido and na_tela['com_antes']
        assert ['Nome', MU, '—'] in na_tela['mudancas']
    finally:
        with app_module.app.app_context():
            db.session.delete(db.session.get(CadastroEvento, eid))
            db.session.commit()
