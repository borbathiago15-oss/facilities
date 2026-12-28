"""Rota modelo e um turno por instância (pedido do dono, 28/12/2026).

A rota é MODELO (áreas com QR, ordem e checklist, uma vez); cada turno tem
horário, responsável e registros próprios. Replicar para outro turno não
recadastra área nem QR; copiar para outra operação não mistura dados.
"""
import json
from datetime import timedelta

import pytest

from tests import fabrica
from tests.fabrica import enviar, frases, ler
from tests.test_rotas_servico import SEGUNDA, _executar, montar_cena, utc

API = '/api/v1/rotas'


@pytest.fixture()
def cena(app_module, auth_client):
    """"Limpeza 2º andar — turno 1" (07:00–15:00; banheiro 09:00 e 11:00; Ana)."""
    with app_module.app.app_context():
        ids = montar_cena(app_module)
        fabrica.pessoa(app_module, 'coord.rot@trino.com', 'pleno', locais=['Shopping Centro'])
        ids['bia'] = fabrica.pessoa(app_module, 'bia.rot@trino.com', 'encarregado',
                                    locais=['Shopping Centro'], nome='Bia')
        ids['destino'] = fabrica.local('Hospital Norte').id
    return ids


def _turno(c, rid, turno, inicio, fim, **extra):
    """"Incluir turno" pela API, como a tela. → o id do turno novo."""
    corpo = enviar(c, f'{API}/{rid}/turnos', {'turno': turno, 'hora_inicio': inicio,
                                              'hora_fim': fim, 'dias_semana': list('12345'),
                                              **extra})
    return int(corpo['destino'].rsplit('/', 1)[1])


def _tres_turnos(c, cena):
    tarde = _turno(c, cena['rota'], 'Tarde', '15:00', '23:00')
    noite = _turno(c, cena['rota'], 'Noite', '23:00', '07:00')
    return cena['rota'], tarde, noite


def _rota(rid):
    from app import db
    from facilities.rotas.models import Rota
    return db.session.get(Rota, rid)


def _itens(rid, so_ativos=True):
    """[(ponto, checklist, ordem, previsto, horários)] do turno."""
    return sorted((i.ponto_id, i.modelo_id, i.ordem, i.tempo_previsto_min, i.horarios)
                  for i in _rota(rid).itens if i.is_active or not so_ativos)


def _contagens():
    from facilities.cadastros.models import Ambiente, PontoInspecao, Setor
    from facilities.rotas.models import ChecklistModelo
    return (Setor.query.count(), Ambiente.query.count(), PontoInspecao.query.count(),
            ChecklistModelo.query.count(),
            sorted(p.codigo_qr for p in PontoInspecao.query))


def _segundo_ponto(app_module, cena):
    from app import db
    from facilities.cadastros import servico
    with app_module.app.app_context():
        p = servico.salvar_ponto(fabrica.local(), None, {'nome': 'Pia',
                                                         'ambiente_id': cena['ambiente']}, None)
        db.session.commit()
        return p.id


# ── Replicar para outro turno ─────────────────────────────────────────────

def test_a_rota_criada_nasce_com_modelo(app_module, cena):
    from facilities.rotas.models import Roteiro
    with app_module.app.app_context():
        r = _rota(cena['rota'])
        m = Roteiro.query.one()
        assert r.roteiro_id == m.id and m.nome == 'Limpeza 2º andar'
        [area] = m.itens
        assert [i.roteiro_item_id for i in r.itens] == [area.id]
        assert (area.ponto_id, area.modelo_id) == (cena['ponto'], cena['modelo'])


def test_tres_turnos_sem_recadastrar_area_nem_qr(app_module, auth_client, cena):
    with app_module.app.app_context():
        antes = _contagens()
    manha, tarde, noite = _tres_turnos(auth_client, cena)
    with app_module.app.app_context():
        from facilities.rotas.models import Rota, RotaEscala, RotaItem, Roteiro, RoteiroItem
        assert _contagens() == antes                      # nada de área, QR ou checklist novo
        assert (Roteiro.query.count(), RoteiroItem.query.count()) == (1, 1)
        assert Rota.query.count() == 3 and RotaItem.query.count() == 3
        assert len({_rota(r).roteiro_id for r in (manha, tarde, noite)}) == 1
        # 09:00 e 11:00 num turno das 07:00 = 2 h e 4 h depois do começo.
        assert [_itens(r)[0][4] for r in (manha, tarde, noite)] == \
            ['09:00, 11:00', '17:00, 19:00', '01:00, 03:00']
        assert _rota(tarde).nome == 'Limpeza 2º andar - Tarde'
        assert RotaEscala.query.count() == 1              # o turno novo nasce sem ninguém
        assert _rota(tarde).tolerancia_min == 15


def test_cada_turno_tem_o_seu_responsavel(app_module, auth_client, cena):
    manha, tarde, noite = _tres_turnos(auth_client, cena)
    enviar(auth_client, f'{API}/{tarde}/escalas', {
        'user_id': cena['bia'], 'data_inicio': '2026-10-01', 'dias_semana': list('12345')})

    def quadro():
        d = ler(auth_client, f"{API}/locais/{cena['local']}")
        assert [(m['nome'], m['areas'], m['copiada_de']) for m in d['roteiros']] == \
            [('Limpeza 2º andar', 1, None)]
        return {r['turno']: [p['nome'] for p in r['responsaveis']] for r in d['rotas']}

    assert quadro() == {'1º Turno': ['Ana'], 'Tarde': ['Bia'], 'Noite': []}
    # Trocar o responsável de um turno não mexe nos outros nem duplica a rota.
    escala = ler(auth_client, f'{API}/{tarde}')['escalas'][0]['id']
    enviar(auth_client, f'{API}/{tarde}/escalas/{escala}/encerrar')
    enviar(auth_client, f'{API}/{tarde}/escalas', {
        'user_id': cena['mariana'], 'data_inicio': '2026-10-01', 'dias_semana': list('12345')})
    depois = quadro()
    assert depois['1º Turno'] == ['Ana'] and depois['Noite'] == []
    assert depois['Tarde'][-1] == 'Mariana'
    d = ler(auth_client, f'{API}/{manha}')
    assert [(t['turno'], t['inicio']) for t in d['roteiro']['turnos']] == \
        [('1º Turno', '07:00'), ('Tarde', '15:00'), ('Noite', '23:00')]
    assert d['roteiro']['nome'] == 'Limpeza 2º andar'


def test_os_registros_de_um_turno_nao_se_misturam(app_module, auth_client, cena):
    manha, tarde, noite = _tres_turnos(auth_client, cena)
    with app_module.app.app_context():
        from app import db
        from facilities.rotas import servico
        from facilities.rotas.models import Execucao, Rota, TarefaDia
        # A segunda do cenário já passou: vale como rota montada antes dela.
        Rota.query.update({'vale_a_partir': None})
        servico.gerar(SEGUNDA)
        db.session.commit()
        por_rota = {r: TarefaDia.query.filter_by(rota_id=r, data=SEGUNDA)
                    .order_by(TarefaDia.previsto_para).all() for r in (manha, tarde, noite)}
        assert [len(v) for v in por_rota.values()] == [2, 2, 2]
        assert len({t.id for v in por_rota.values() for t in v}) == 6
        tarefa = por_rota[manha][0]
        _executar(cena['ana'], tarefa, utc(SEGUNDA, '09:05'),
                  respostas={'papel_higienico_reposto': 'sim', 'mictorios': 'conforme'})
        db.session.commit()
        assert [e.tarefa.rota_id for e in Execucao.query] == [manha]
        assert {t.status for t in TarefaDia.query.filter(
            TarefaDia.rota_id.in_([tarde, noite]))} == {'prevista'}
        assert TarefaDia.query.filter(TarefaDia.rota_id.in_([tarde, noite]),
                                      TarefaDia.user_id == cena['ana']).count() == 0


def test_area_incluida_mudada_e_tirada_vale_para_os_turnos(app_module, auth_client, cena):
    manha, tarde, noite = _tres_turnos(auth_client, cena)
    pia = _segundo_ponto(app_module, cena)
    corpo = enviar(auth_client, f'{API}/{tarde}/itens', {
        'ponto_id': pia, 'modelo_id': cena['modelo'], 'horarios': '16:00', 'ordem': '2'})
    assert any(f.startswith('Entrou também nos turnos 1º Turno e Noite') for f in frases(corpo))
    with app_module.app.app_context():
        from facilities.rotas.models import RoteiroItem
        assert RoteiroItem.query.count() == 2
        # 16:00 no turno das 15:00 = 1 h depois do começo de cada um.
        assert [[x[4] for x in _itens(r) if x[0] == pia] for r in (manha, tarde, noite)] == \
            [['08:00'], ['16:00'], ['00:00']]
        item = next(i.id for i in _rota(tarde).itens if i.ponto_id == pia)
    # Ordem e tempo são do modelo; o horário é só do turno.
    corpo = enviar(auth_client, f'{API}/{tarde}/itens/{item}', {
        'ponto_id': pia, 'modelo_id': cena['modelo'], 'horarios': '18:00', 'ordem': '5',
        'tempo_previsto_min': '12'})
    assert any('mudaram também nos turnos' in f for f in frases(corpo))
    with app_module.app.app_context():
        assert [[x[2:] for x in _itens(r) if x[0] == pia] for r in (manha, tarde, noite)] == \
            [[(5, 12, '08:00')], [(5, 12, '18:00')], [(5, 12, '00:00')]]
    # Só o horário mudou: os outros turnos nem são citados.
    corpo = enviar(auth_client, f'{API}/{tarde}/itens/{item}', {
        'ponto_id': pia, 'modelo_id': cena['modelo'], 'horarios': '19:00', 'ordem': '5',
        'tempo_previsto_min': '12'})
    assert not any('turnos' in f for f in frases(corpo))
    corpo = enviar(auth_client, f'{API}/{tarde}/itens/{item}', {'ativo': '0'})
    assert any(f.startswith('Saiu também dos turnos 1º Turno e Noite') for f in frases(corpo))
    with app_module.app.app_context():
        assert [len(_itens(r)) for r in (manha, tarde, noite)] == [1, 1, 1]
        assert [len(_itens(r, so_ativos=False)) for r in (manha, tarde, noite)] == [2, 2, 2]
    enviar(auth_client, f'{API}/{tarde}/itens/{item}', {'ativo': '1'})
    with app_module.app.app_context():
        assert [len(_itens(r)) for r in (manha, tarde, noite)] == [2, 2, 2]
        assert [[x[4] for x in _itens(r) if x[0] == pia] for r in (manha, tarde, noite)] == \
            [['08:00'], ['19:00'], ['00:00']]


def test_horario_que_nao_cabe_no_turno_fica_de_fora(app_module, auth_client, cena):
    curto = _turno(auth_client, cena['rota'], 'Reforço', '18:00', '21:00')
    menor = _turno(auth_client, cena['rota'], 'Fechamento', '22:00', '23:00')
    with app_module.app.app_context():
        assert _itens(curto)[0][4] == '20:00'             # 2 h cabe, 4 h não
        assert _itens(menor)[0][4] == '22:00'             # nenhum cabe: o começo do turno


def test_o_mesmo_turno_nao_entra_duas_vezes(app_module, auth_client, cena):
    _turno(auth_client, cena['rota'], 'Tarde', '15:00', '23:00')
    for dados, erro in (
            ({'turno': 'tarde', 'hora_inicio': '15:00', 'hora_fim': '23:00'}, 'já tem o turno'),
            ({'turno': '', 'hora_inicio': '15:00', 'hora_fim': '23:00'}, 'nome do turno'),
            ({'turno': 'X', 'hora_inicio': '', 'hora_fim': '23:00'}, 'Início'),
            ({'turno': 'X', 'hora_inicio': '01:00', 'hora_fim': '02:00',
              'turno_base_id': '99999'}, 'turno desta rota')):
        corpo = enviar(auth_client, f"{API}/{cena['rota']}/turnos",
                       {'dias_semana': list('12345'), **dados}, status=400)
        assert erro in corpo['error'], corpo
    with app_module.app.app_context():
        from facilities.rotas.models import Rota
        assert Rota.query.count() == 2


def test_desativar_um_turno_nao_mexe_nos_outros(app_module, auth_client, cena):
    manha, tarde, noite = _tres_turnos(auth_client, cena)
    corpo = enviar(auth_client, f'{API}/{tarde}/ativo', {'ativo': '0'})
    assert frases(corpo)[0].startswith('Turno desativado')
    with app_module.app.app_context():
        assert [_rota(r).is_active for r in (manha, tarde, noite)] == [True, False, True]


def test_tela_simples_tira_o_ultimo_horario_de_todos_os_turnos(app_module, auth_client, cena):
    manha, tarde, noite = _tres_turnos(auth_client, cena)
    base = f"/api/v1/cadastros/centros/{cena['local']}/rotas"
    d = ler(auth_client, f'{base}/{manha}')
    assert d['outros_turnos'] == ['Tarde', 'Noite']
    assert {x['sai_de_todos'] for x in d['linhas']} == {False}
    item = d['linhas'][0]['item_id']
    enviar(auth_client, f'{base}/{manha}/linhas/{item}/remover', {'hora': '09:00'})
    with app_module.app.app_context():
        assert _itens(tarde)[0][4] == '17:00, 19:00'      # o horário é só do turno
    corpo = enviar(auth_client, f'{base}/{manha}/linhas/{item}/remover', {'hora': '11:00'})
    assert any('saiu também dos turnos Tarde e Noite' in f for f in frases(corpo))
    with app_module.app.app_context():
        assert [_itens(r) for r in (manha, tarde, noite)] == [[], [], []]


# ── Todos os caminhos criam o modelo ──────────────────────────────────────

def test_rota_pronta_nasce_com_modelo(app_module, auth_client, cena):
    from facilities.rotas.models import Rota, RotaModelo
    enviar(auth_client, f'{API}/biblioteca/modelos-prontos')
    with app_module.app.app_context():
        rmid = RotaModelo.query.filter_by(
            nome='Escritório corporativo — turno diurno').one().id
    base = f"{API}/locais/{cena['destino']}/rota-pronta"
    previa = ler(auth_client, f"{API}/locais/{cena['destino']}/rota-pronta?modelo={rmid}")
    m, linhas = previa['modelo'], previa['linhas']
    enviar(auth_client, f'{base}/{rmid}', {
        'incluir': [str(i) for i in range(len(linhas))],
        'setor': [x['setor'] for x in linhas], 'ambiente': [x['ambiente'] for x in linhas],
        'checklist_id': [str(x['checklist_id']) for x in linhas],
        'horarios': [x['horarios'] for x in linhas],
        'tempo_previsto_min': [str(x['tempo_previsto_min']) for x in linhas],
        'nome': m['nome'], 'turno': m['turno'], 'hora_inicio': m['inicio'],
        'hora_fim': m['fim'], 'tolerancia_min': str(m['tolerancia_min']),
        'dias_semana': list(m['dias_semana'])})
    with app_module.app.app_context():
        r = Rota.query.filter_by(client_id=cena['destino']).one()
        ativos = [i for i in r.itens if i.is_active]
        assert ativos and r.roteiro_id
        assert all(i.roteiro_item_id for i in ativos)
        assert len(r.roteiro.itens) == len(ativos)


def test_planilha_cria_modelos_e_a_substituta_fica_com_o_nome(app_module):
    from tests.test_plano_limpeza import _aplicar
    with app_module.app.app_context():
        from facilities.rotas.models import Rota, Roteiro
        _aplicar(app_module)
        rotas = Rota.query.all()
        nomes = sorted(r.roteiro.nome for r in rotas)
        assert len(rotas) == 8 and len({r.roteiro_id for r in rotas}) == 8
        assert all(i.roteiro_item_id for r in rotas for i in r.itens if i.is_active)
        _aplicar(app_module, substituir=True)
        novas = Rota.query.filter_by(is_active=True).all()
        assert sorted(r.roteiro.nome for r in novas) == nomes
        antigos = Roteiro.query.filter(Roteiro.id.notin_([r.roteiro_id for r in novas])).all()
        assert len(antigos) == 8 and all('substituída em' in m.nome for m in antigos)


def test_tela_simples_inclui_a_area_em_todos_os_turnos(app_module, auth_client, cena):
    manha, tarde, noite = _tres_turnos(auth_client, cena)
    pia = _segundo_ponto(app_module, cena)
    with app_module.app.app_context():
        from app import db
        from facilities.cadastros.models import PontoInspecao
        db.session.get(PontoInspecao, pia).checklist_id = cena['modelo']
        db.session.commit()
    base = f"/api/v1/cadastros/centros/{cena['local']}/rotas"
    corpo = enviar(auth_client, f'{base}/{manha}/linhas',
                   {'hora': ['10:00', '12:00'], 'area': [str(pia), str(pia)]})
    assert any(f.startswith('A área nova entrou também nos turnos Tarde e Noite')
               for f in frases(corpo)), frases(corpo)
    with app_module.app.app_context():
        from facilities.rotas.models import RoteiroItem
        assert RoteiroItem.query.count() == 2
        # O segundo horário é só deste turno (a área já estava no modelo).
        assert [[x[4] for x in _itens(r) if x[0] == pia] for r in (manha, tarde, noite)] == \
            [['10:00, 12:00'], ['18:00'], ['02:00']]


# ── Copiar para outra operação ────────────────────────────────────────────

def _copiar(c, rid, destino, **kw):
    return enviar(c, f'{API}/{rid}/copiar', {'destino_id': str(destino)}, **kw)


def test_copiar_cria_na_operacao_de_destino_sem_misturar(app_module, auth_client, cena):
    from facilities.cadastros.models import PontoInspecao
    from facilities.rotas.models import (ChecklistModelo, Execucao, Rota, RotaEscala, Roteiro,
                                         TarefaDia)
    manha, tarde, noite = _tres_turnos(auth_client, cena)
    with app_module.app.app_context():
        from app import db
        from facilities.rotas import servico
        servico.gerar(SEGUNDA)
        db.session.commit()
        origem = {r: _itens(r) for r in (manha, tarde, noite)}
    corpo = _copiar(auth_client, manha, cena['destino'])
    assert corpo['destino'] == f"/novo/rotas/locais/{cena['destino']}"
    assert frases(corpo)[0].startswith('Rota copiada para Hospital Norte: 3 turnos e 1 área.')
    assert '1 ponto com QR novo' in frases(corpo)[0]
    with app_module.app.app_context():
        from app import db
        novo = Roteiro.query.filter_by(client_id=cena['destino']).one()
        assert novo.origem_id == _rota(manha).roteiro_id and novo.nome == 'Limpeza 2º andar'
        novas = Rota.query.filter_by(client_id=cena['destino']).order_by(Rota.hora_inicio).all()
        assert [(r.turno, r.roteiro_id) for r in novas] == \
            [('1º Turno', novo.id), ('Tarde', novo.id), ('Noite', novo.id)]
        [area] = novo.itens
        ponto = db.session.get(PontoInspecao, area.ponto_id)
        original = db.session.get(PontoInspecao, cena['ponto'])
        assert ponto.client_id == cena['destino'] and ponto.codigo_qr != original.codigo_qr
        assert (ponto.nome, ponto.ambiente.nome, ponto.ambiente.setor.nome) == \
            (original.nome, original.ambiente.nome, original.ambiente.setor.nome)
        ck = db.session.get(ChecklistModelo, area.modelo_id)
        assert ck.client_id == cena['destino'] and ck.id != cena['modelo']
        assert json.loads(ck.versao_atual.itens_json) == json.loads(
            db.session.get(ChecklistModelo, cena['modelo']).versao_atual.itens_json)
        assert [i.horarios for r in novas for i in r.itens] == \
            ['09:00, 11:00', '17:00, 19:00', '01:00, 03:00']
        ids = [r.id for r in novas]
        # Sem escala, leitura ou histórico da origem.
        assert RotaEscala.query.filter(RotaEscala.rota_id.in_(ids)).count() == 0
        assert Execucao.query.count() == 0
        assert TarefaDia.query.filter(TarefaDia.rota_id.in_(ids),
                                      TarefaDia.user_id.isnot(None)).count() == 0
        assert {r: _itens(r) for r in (manha, tarde, noite)} == origem
        item_novo = novas[0].itens[0].id
        rid_novo = novas[0].id
        ponto_novo = ponto.id
    # Editar a cópia não muda a origem.
    enviar(auth_client, f'{API}/{rid_novo}/itens/{item_novo}', {'ativo': '0'})
    with app_module.app.app_context():
        assert {r: _itens(r) for r in (manha, tarde, noite)} == origem
        assert all(a.is_active for a in _rota(manha).roteiro.itens)
    d = ler(auth_client, f"{API}/locais/{cena['destino']}")
    assert [m['copiada_de'] for m in d['roteiros']] == ['Shopping Centro']
    # Copiar de novo: usa as áreas e o checklist de lá (nenhum QR novo).
    with app_module.app.app_context():
        antes = _contagens()
    corpo = _copiar(auth_client, manha, cena['destino'])
    assert '1 área já existia lá; 0 pontos com QR novos' in frases(corpo)[0]
    with app_module.app.app_context():
        from app import db
        assert _contagens() == antes
        nomes = sorted(m.nome for m in Roteiro.query.filter_by(client_id=cena['destino']))
        assert nomes == ['Limpeza 2º andar', 'Limpeza 2º andar (2)']
        assert db.session.get(PontoInspecao, ponto_novo).is_active


def test_quem_nao_tem_a_operacao_de_destino_nao_copia(app_module, cena):
    from facilities.rotas.models import Rota
    c = fabrica.entrar(app_module, 'coord.rot@trino.com')
    d = ler(c, f"{API}/locais/{cena['local']}")
    assert cena['destino'] not in [x['id'] for x in d['destinos']]
    _copiar(c, cena['rota'], cena['destino'], status=403)
    with app_module.app.app_context():
        assert Rota.query.count() == 1
    # Quem não é da gestão não inclui turno nem copia.
    ana = fabrica.entrar(app_module, 'ana.rota@trino.com')
    enviar(ana, f"{API}/{cena['rota']}/turnos", {'turno': 'X'}, status=403)
    _copiar(ana, cena['rota'], cena['destino'], status=403)


def test_copiar_para_destino_invalido(app_module, auth_client, cena):
    for bruto in ('abc', '99999999999999999999', '999999'):
        enviar(auth_client, f"{API}/{cena['rota']}/copiar", {'destino_id': bruto}, status=404)
    for bruto, erro in (('', 'Escolha a operação'), (str(cena['local']), 'outra operação')):
        corpo = enviar(auth_client, f"{API}/{cena['rota']}/copiar", {'destino_id': bruto},
                       status=400)
        assert erro in corpo['error']


def test_area_desativada_no_destino_nao_grava_nada(app_module, auth_client, cena):
    from facilities.rotas.models import Rota, Roteiro
    _copiar(auth_client, cena['rota'], cena['destino'])
    with app_module.app.app_context():
        from app import db
        from facilities.cadastros.models import PontoInspecao
        PontoInspecao.query.filter_by(client_id=cena['destino']).one().is_active = False
        db.session.commit()
        antes = (Rota.query.count(), Roteiro.query.count())
    corpo = _copiar(auth_client, cena['rota'], cena['destino'], status=400)
    assert 'desativada na operação de destino' in corpo['error']
    with app_module.app.app_context():
        assert (Rota.query.count(), Roteiro.query.count()) == antes
