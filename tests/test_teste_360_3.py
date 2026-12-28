"""As correções do teste 360-3 — um bloco por item.

1. Rota criada (ou atividade incluída) no MEIO do turno gera a tarefa de hoje:
   uma por atividade, no último horário que passou, com prazo até o fim do
   turno. Com o turno encerrado, a tela diz por quê e quando é a primeira.
2. A equipe convidada trabalha antes de aceitar: a conta nasce com o convite
   (sem senha), entra em "Responde a", como responsável e na escala, e o
   administrador vê o sistema como ela pelo "Ver como".
3. "Tarefa para um turno" num contrato sem modelo de passagem: o servidor
   recusa dizendo o que falta e quem resolve (a tela desliga o botão — a
   prova dela está em ``frontend/src/passagem/Painel.test.tsx``).
4. Áreas em lote: a lista digitada numa linha só (vírgula, ponto e vírgula,
   tabulação) vira uma área por nome, e não uma área com os nomes colados.
5. "Abrir chamado": a caixa "Área" oferece também as áreas do local que têm
   QR (o local sem Passagem ficava com a caixa desligada); o chamado guarda
   o nome da área em "Onde?".
8. O elogio pelo QR: as estrelas por escolher se veem (contorno escuro, e
   não cinza-claro sobre branco), a escolhida fica cheia e a nota aparece
   escrita; enviar sem estrela devolve o recado, com o comentário guardado.
9. O pedido de limpeza pelo QR sempre toca o sino de alguém: sem ninguém
   da rota nem da supervisão, o aviso sobe para a gestão do local.
11. A página de instalar tem UM botão "Instalar o aplicativo", o mesmo no
   Android e no iPhone, e os dois roteiros com os mesmos quatro passos.
6. A Passagem sem contrato no endereço (o menu, o atalho, um aviso) abre o
   contrato EM USO — o último escolhido —, e não o primeiro da lista.
10. A Passagem aberta pelo aplicativo abre o local onde a pessoa registrou a
    chegada hoje (a tela do app leva o local no link: ``CascaCampo.test.tsx``).
"""
from datetime import date, datetime, time, timedelta

import pytest

from facilities import tempo
from tests import fabrica
from tests.fabrica import enviar, frases, ler
from tests.test_centros import _areas, montado  # noqa: F401  (montado é fixture)
from tests.test_novo_contrato import (  # noqa: F401  (fixture e auxiliares)
    _cliente_e_local, _convidar, _token, base)

EU = '/api/v1/eu'
CADASTROS = '/api/v1/cadastros'

TERCA = date(2026, 11, 3)            # dia comum
QUARTA = date(2026, 11, 4)


def _utc(dia, hhmm):
    h, m = map(int, hhmm.split(':'))
    return tempo.para_utc(dia, time(h, m))


def _s():
    from facilities.rotas import servico
    return servico


def _tarefas(rota_id, dia):
    from facilities.rotas.models import TarefaDia
    return {tempo.fmt(t.previsto_para, '%H:%M'): t
            for t in TarefaDia.query.filter_by(rota_id=rota_id, data=dia)
            .order_by(TarefaDia.previsto_para)}


# ── 1. A rota criada hoje gera a tarefa de hoje ───────────────────────────

@pytest.fixture()
def rota_nova(app_module):
    """Um local com o checklist publicado e uma rota (06h–22h, tolerância 15)
    recém-criada, ainda SEM atividade e sem escala; a Lia é a auxiliar."""
    from app import db
    s = _s()
    with app_module.app.app_context():
        ids = fabrica.estrutura(app_module)
        loc = fabrica.local()
        lia = fabrica.pessoa(app_module, 'lia.360@trino.com', 'encarregado', locais=[loc.id],
                             nome='Lia Auxiliar')
        m = s.criar_modelo(loc.id, {'nome': 'Banheiro 360-3'}, None)
        s.publicar(m, s.normalizar_itens([{'texto': 'Piso limpo?', 'tipo': 'sim_nao'}]), {},
                   None)
        rota = s.salvar_rota(loc, None, {'nome': 'Limpeza 360-3', 'turno': 'T1',
                                         'hora_inicio': '06:00', 'hora_fim': '22:00',
                                         'tolerancia_min': '15', 'dias_semana': '1234567'})
        db.session.commit()
        ids.update(rota=rota.id, modelo=m.id, lia=lia)
    return ids


def _montar(ids, horarios, agora, escalar=True):
    """Inclui a atividade e escala a Lia, replanejando como a tela faz."""
    from app import db
    from facilities.rotas.models import Rota
    s = _s()
    rota = db.session.get(Rota, ids['rota'])
    item = s.salvar_item(rota, None, {'ponto_id': ids['ponto'], 'modelo_id': ids['modelo'],
                                      'horarios': horarios})
    s.replanejar(rota, agora_utc=agora)
    if escalar:
        s.salvar_escala(rota, {'user_id': ids['lia'], 'dias_semana': '1234567',
                               'data_inicio': TERCA.isoformat()})
        s.replanejar(rota, agora_utc=agora + timedelta(minutes=2))
    db.session.commit()
    return rota, item


def test_rota_criada_no_meio_do_turno_gera_a_tarefa_de_hoje(app_module, rota_nova):
    """O defeito: rota criada às 14h com a atividade das 8h não gerava nada
    para hoje (só amanhã) e a tela não dizia. Agora a de hoje nasce, uma só,
    para a auxiliar escalada, e pode ser feita até o fim do turno."""
    from app import User, db
    s = _s()
    with app_module.app.app_context():
        rota, _item = _montar(rota_nova, '08:00', _utc(TERCA, '14:00'))
        hoje = _tarefas(rota.id, TERCA)
        assert list(hoje) == ['08:00']
        t = hoje['08:00']
        assert t.user_id == rota_nova['lia'] and t.status == 'prevista'
        # Não nasce atrasada: vale até o fim do turno (22h), e some depois.
        assert s.situacao(t, _utc(TERCA, '14:30')) == 'no_horario'
        assert s.situacao(t, _utc(TERCA, '21:59')) == 'no_horario'
        assert t.fim_do_turno == _utc(TERCA, '22:00')
        # Amanhã segue a agenda normal, com a tolerância da rota.
        amanha = _tarefas(rota.id, QUARTA)
        assert list(amanha) == ['08:00'] and amanha['08:00'].tolerancia_min == 15
        # A auxiliar vê a tarefa no turno dela.
        lia = db.session.get(User, rota_nova['lia'])
        turno = s.turno_de_hoje(lia, rota_nova['local'], agora_utc=_utc(TERCA, '14:30'))
        minhas = [x for x in turno['tarefas'] if x['rota'] == 'Limpeza 360-3']
        assert [(x['hora'], x['minha'], x['situacao']) for x in minhas] == \
            [('08:00', True, 'no_horario')]
        # A tela da rota diz o que há hoje.
        agenda = s.agenda_de_hoje(rota, _utc(TERCA, '14:30'))
        assert agenda['texto'] == 'Hoje: 1 tarefa na agenda para Lia Auxiliar — 08:00.'


def test_a_tarefa_de_hoje_nao_se_repete_nem_some(app_module, rota_nova):
    """Mexer de novo na rota, a rotina e a rede de segurança das telas não
    criam outra "de hoje"; a que existe continua com a mesma pessoa."""
    from app import db
    s = _s()
    with app_module.app.app_context():
        rota, _item = _montar(rota_nova, '08:00, 10:00', _utc(TERCA, '14:00'))
        # Só o ÚLTIMO horário que passou — não uma tarefa por horário perdido.
        assert list(_tarefas(rota.id, TERCA)) == ['10:00']
        s.replanejar(rota, agora_utc=_utc(TERCA, '15:00'))
        s.gerar(TERCA, agora_utc=_utc(TERCA, '15:05'))
        s.gerar(TERCA, agora_utc=_utc(TERCA, '23:30'))
        db.session.commit()
        hoje = _tarefas(rota.id, TERCA)
        assert list(hoje) == ['10:00'] and hoje['10:00'].user_id == rota_nova['lia']


def test_com_horario_ainda_por_vir_nao_nasce_a_que_passou(app_module, rota_nova):
    """A decisão de 23/10/2026 continua: mudar a rota às 14h não faz nascer a
    tarefa das 9h quando a atividade ainda tem horário hoje (a das 17h)."""
    with app_module.app.app_context():
        rota, _item = _montar(rota_nova, '09:00, 17:00', _utc(TERCA, '14:00'))
        hoje = _tarefas(rota.id, TERCA)
        assert list(hoje) == ['17:00'] and hoje['17:00'].tolerancia_min == 15


def test_atividade_que_ja_teve_tarefa_hoje_nao_ganha_outra(app_module, rota_nova):
    """Rota que já rodava: a das 8h foi feita; trocar o horário para 9h às
    14h não cria uma segunda tarefa do mesmo ponto no mesmo dia."""
    from app import db
    from facilities.rotas.models import CONCLUIDA_NO_PRAZO
    s = _s()
    with app_module.app.app_context():
        rota, item = _montar(rota_nova, '08:00', _utc(TERCA, '05:00'))
        hoje = _tarefas(rota.id, TERCA)
        assert list(hoje) == ['08:00'] and hoje['08:00'].tolerancia_min == 15
        hoje['08:00'].status = CONCLUIDA_NO_PRAZO
        db.session.commit()
        s.salvar_item(rota, item, {'ponto_id': rota_nova['ponto'],
                                   'modelo_id': rota_nova['modelo'], 'horarios': '09:00'})
        s.replanejar(rota, agora_utc=_utc(TERCA, '14:00'))
        db.session.commit()
        assert list(_tarefas(rota.id, TERCA)) == ['08:00']
        assert list(_tarefas(rota.id, QUARTA)) == ['09:00']


def test_com_o_turno_encerrado_nao_gera_e_a_tela_diz_quando_comeca(app_module, rota_nova):
    """Rota criada depois do fim do turno: nada hoje (nasceria perdida); a
    tela diz por quê e quando é a primeira."""
    from app import db
    s = _s()
    with app_module.app.app_context():
        rota, _item = _montar(rota_nova, '08:00', _utc(TERCA, '22:30'))
        assert _tarefas(rota.id, TERCA) == {}
        assert list(_tarefas(rota.id, QUARTA)) == ['08:00']
        agenda = s.agenda_de_hoje(rota, _utc(TERCA, '22:40'))
        assert agenda['horas'] == []
        assert agenda['texto'] == ('Hoje não há tarefa desta rota: o turno de hoje (06:00 às '
                                   '22:00) já terminou. A primeira é amanhã, 04/11, às 08:00.')
        # A rodada que chega depois do fim do turno também não cria a de hoje
        # (ela nasceria já perdida, com aviso de "tarefa não feita").
        rota.vale_a_partir = _utc(TERCA, '14:00')
        db.session.commit()
        s.gerar(TERCA, agora_utc=_utc(TERCA, '23:00'))
        db.session.commit()
        assert _tarefas(rota.id, TERCA) == {}


def test_a_tela_da_rota_explica_o_dia_sem_tarefa(app_module, rota_nova):
    with app_module.app.app_context():
        from app import db
        from facilities.rotas.models import Rota
        s = _s()
        rota = db.session.get(Rota, rota_nova['rota'])
        # Sem atividade ainda.
        assert s.agenda_de_hoje(rota, _utc(TERCA, '10:00'))['texto'] == \
            'Hoje não há tarefa desta rota: a rota ainda não tem atividade.'
        # Rota só de segunda a sexta, vista num sábado.
        rota.dias_semana = '12345'
        _montar(rota_nova, '08:00', _utc(TERCA, '05:00'))
        sabado = date(2026, 11, 7)
        assert s.agenda_de_hoje(rota, _utc(sabado, '10:00'))['texto'] == (
            'Hoje não há tarefa desta rota: hoje (sáb) não é dia desta rota. '
            'A primeira é seg, 09/11, às 08:00.')
        rota.is_active = False
        assert s.agenda_de_hoje(rota, _utc(sabado, '10:00'))['motivo'] == \
            'a rota está desativada'


def test_pela_tela_a_rota_de_hoje_aparece_no_turno_da_auxiliar(app_module, auth_client,
                                                               rota_nova):
    """De ponta a ponta, pela API das telas e na hora de agora: a gestão cria
    a rota (turno do dia inteiro), inclui a atividade da meia-noite — que já
    passou — e escala a auxiliar; ela abre o aplicativo e a tarefa de hoje
    está lá, no horário."""
    if tempo.local(datetime.utcnow()).time() >= time(23, 50):
        pytest.skip('a menos de 10 minutos da meia-noite o turno de hoje está acabando')
    cid = rota_nova['local']
    corpo = enviar(auth_client, f'/api/v1/rotas/locais/{cid}/rotas',
                   {'nome': 'Rota do dia 360-3', 'turno': 'Dia', 'hora_inicio': '00:00',
                    'hora_fim': '23:59', 'tolerancia_min': '1',
                    'dias_semana': list('1234567')})
    rid = int(corpo['destino'].rsplit('/', 1)[1])
    enviar(auth_client, f'/api/v1/rotas/{rid}/itens',
           {'ponto_id': rota_nova['ponto'], 'modelo_id': rota_nova['modelo'],
            'horarios': '00:00'})
    recados = frases(enviar(auth_client, f'/api/v1/rotas/{rid}/escalas',
                            {'user_id': rota_nova['lia'], 'dias_semana': list('1234567'),
                             'data_inicio': tempo.hoje().isoformat()}))
    assert recados[0] == 'Lia Auxiliar entrou na escala desta rota.'
    assert not any(f.startswith('Hoje não há tarefa') for f in recados)
    agenda = ler(auth_client, f'/api/v1/rotas/{rid}')['agenda']
    # (A hora da madrugada sai com a data na frente — ``tempo.hora_com_data``.)
    assert agenda == {'texto': 'Hoje: 1 tarefa na agenda para Lia Auxiliar — '
                               f'{tempo.hoje().strftime("%d/%m/%Y")} 00:00.',
                      'tem_hoje': True}
    lia = fabrica.entrar(app_module, 'lia.360@trino.com')
    turno = ler(lia, '/api/v1/campo/turno')['dados']
    minhas = [t for t in turno['tarefas'] if t['rota'] == 'Rota do dia 360-3']
    assert [(t['hora'], t['minha'], t['situacao']) for t in minhas] == \
        [('00:00', True, 'no_horario')]


# ── 2. A equipe convidada trabalha antes de aceitar ───────────────────────

def _pessoa_do_email(app_module, email):
    from app import User
    with app_module.app.app_context():
        u = User.por_email(email)
        return None if u is None else {
            'id': u.id, 'ativo': u.is_active, 'pendente': u.convite_pendente, 'perfil': u.role,
            'superior': u.superior_id, 'locais': sorted(c.id for c in u.clients)}


def test_convidado_pendente_ja_e_superior_responsavel_e_entra_na_escala(app_module, auth_client,
                                                                         base):  # noqa: F811
    """O defeito: quem foi convidado e ainda não aceitou não era ninguém —
    não aparecia em "Responde a", nem como responsável, nem na escala."""
    c, _ctid, cid = _cliente_e_local(app_module, base)
    r, j = _convidar(c, cid, role='supervisor', nome='Sara Convidada',
                     email='sara.360@trino.com')
    assert r.status_code == 200, j
    sara = _pessoa_do_email(app_module, 'sara.360@trino.com')
    # A conta nasceu com o convite: ativa, no perfil e no local, sem senha.
    assert sara == {'id': sara['id'], 'ativo': True, 'pendente': True, 'perfil': 'supervisor',
                    'superior': base['gerente'], 'locais': [cid]}
    # Ninguém entra por ela: nenhuma senha abre, nem vazia.
    porta = app_module.app.test_client()
    for senha in ('', '!convite-pendente', 'senha12345'):
        assert porta.post('/login', data={'email': 'sara.360@trino.com',
                                          'password': senha}).status_code == 401
    # "Responde a": a convidada aparece, marcada; e vale como superior.
    equipe = ler(c, f'{CADASTROS}/novo-contrato/{cid}/equipe')
    assert {'id': sara['id'], 'nome': 'Sara Convidada', 'perfil': 'Supervisor',
            'papel': 'supervisor', 'pendente': True} in equipe['superiores']
    assert [(u['nome'], u['pendente']) for u in equipe['equipe']] == [('Sara Convidada', True)]
    r, j = _convidar(c, cid, role='encarregado', nome='Enzo Convidado',
                     email='enzo.360@trino.com', superior_id=str(sara['id']))
    assert r.status_code == 200, j
    enzo = _pessoa_do_email(app_module, 'enzo.360@trino.com')
    assert enzo['superior'] == sara['id'] and enzo['pendente'] and enzo['locais'] == [cid]
    # Na escala das rotas do local, o convidado já está.
    with app_module.app.app_context():
        from facilities.rotas import servico
        assert [p.name for p in servico.pessoas_escalaveis(cid)] == \
            ['Enzo Convidado', 'Sara Convidada']
    # Gestor responsável do local: o coordenador convidado, ainda pendente.
    r, j = _convidar(c, cid, role='pleno', nome='Caio Convidado', email='caio.360@trino.com')
    assert r.status_code == 200, j
    caio = _pessoa_do_email(app_module, 'caio.360@trino.com')
    contratos = ler(auth_client, '/api/v1/admin/contratos')
    assert {'id': caio['id'], 'nome': 'Caio Convidado', 'pendente': True} in contratos['gestores']
    local = next(x for x in contratos['locais'] if x['id'] == cid)
    enviar(auth_client, f'/api/v1/admin/contratos/{cid}',
           {'name': local['nome'], 'cost_center': local['centro_de_custo'],
            'responsible_user_id': str(caio['id']), 'contratante_id': str(local['cliente_id']),
            'estado_id': str(local['estado_id'])})
    local = next(x for x in ler(auth_client, '/api/v1/admin/contratos')['locais']
                 if x['id'] == cid)
    assert local['responsavel_id'] == caio['id']
    # A lista de Pessoas marca quem ainda não aceitou.
    pessoas = {p['email']: p for p in ler(auth_client, '/api/v1/admin/usuarios')['pessoas']}
    assert pessoas['sara.360@trino.com']['convite_pendente'] is True
    assert pessoas['gerente.nc@trino.com']['convite_pendente'] is False


def test_ver_como_de_convidado_pendente_sem_senha(app_module, auth_client, base):  # noqa: F811
    """O administrador simula o papel de quem foi convidado e ainda não
    aceitou: sem senha temporária, e a conta continua sem senha."""
    c, _ctid, cid = _cliente_e_local(app_module, base)
    r, j = _convidar(c, cid, role='encarregado', nome='Lara Convidada',
                     email='lara.360@trino.com')
    assert r.status_code == 200, j
    lara = _pessoa_do_email(app_module, 'lara.360@trino.com')
    pessoas = {p['email']: p for p in ler(auth_client, '/api/v1/admin/usuarios')['pessoas']}
    assert pessoas['lara.360@trino.com']['pode_ver_como'] is True
    destino = enviar(auth_client, f"/api/v1/admin/usuarios/{lara['id']}/ver-como")['destino']
    assert destino == '/novo/app'
    eu = ler(auth_client, EU)
    assert (eu['nome'], eu['papel']) == ('Lara Convidada', 'encarregado')
    assert eu['ver_como']['pessoa'] == 'Lara Convidada'
    # O aplicativo de campo abre com o local dela.
    assert ler(auth_client, '/api/v1/campo/turno')['dados']['usuario'] == lara['id']
    assert enviar(auth_client, '/api/v1/ver-como/sair')['destino'] == '/novo/admin/usuarios'
    depois = _pessoa_do_email(app_module, 'lara.360@trino.com')
    assert depois == lara and depois['pendente'] is True


def test_aceitar_o_convite_e_criar_a_senha_da_conta_que_ja_existia(app_module, base):  # noqa: F811
    """A conta é a MESMA do convite: o que a gestão ligou a ela antes do aceite
    (ser superior de alguém) continua valendo."""
    from app import User, db
    from facilities.cadastros.models import Convite
    c, _ctid, cid = _cliente_e_local(app_module, base)
    r, j = _convidar(c, cid, role='supervisor', nome='Sofia Convidada',
                     email='sofia.360@trino.com')
    token = _token(j['link'])
    sofia = _pessoa_do_email(app_module, 'sofia.360@trino.com')
    r, _j = _convidar(c, cid, role='encarregado', nome='Edu Convidado',
                      email='edu.360@trino.com', superior_id=str(sofia['id']))
    assert r.status_code == 200
    publico = app_module.app.test_client()
    r = publico.post(f'/convite/{token}', data={'senha': 'senha-forte-1',
                                                'confirma': 'senha-forte-1'})
    assert r.status_code == 302 and '/login' in r.headers['Location']
    depois = _pessoa_do_email(app_module, 'sofia.360@trino.com')
    assert depois == {**sofia, 'pendente': False}
    with app_module.app.app_context():
        assert User.query.filter(User.email == 'sofia.360@trino.com').count() == 1
        conv = Convite.query.filter_by(email='sofia.360@trino.com').one()
        assert conv.situacao() == 'aceito' and conv.usuario_id == sofia['id']
        assert User.por_email('edu.360@trino.com').superior_id == sofia['id']
        fabrica.CRIADAS.update({'sofia.360@trino.com'})
    fabrica.entrar(app_module, 'sofia.360@trino.com', 'senha-forte-1')
    # O link é de uso único, e não toma a conta que já tem senha.
    assert publico.get(f'/convite/{token}').status_code == 404
    # Convite de antes desta mudança (sem conta): aceitar ainda cria a conta.
    r, j = _convidar(c, cid, role='encarregado', nome='Ana Antiga', email='ana.antiga@trino.com')
    token = _token(j['link'])
    with app_module.app.app_context():
        conv = Convite.query.filter_by(email='ana.antiga@trino.com').one()
        conta = db.session.get(User, conv.usuario_id)
        conv.usuario_id = None
        db.session.flush()
        conta.clients = []
        db.session.delete(conta)
        db.session.commit()
    assert _pessoa_do_email(app_module, 'ana.antiga@trino.com') is None
    r = publico.post(f'/convite/{token}', data={'senha': 'senha-forte-2',
                                                'confirma': 'senha-forte-2'})
    assert r.status_code == 302
    ana = _pessoa_do_email(app_module, 'ana.antiga@trino.com')
    assert ana['ativo'] and not ana['pendente'] and ana['locais'] == [cid]
    fabrica.CRIADAS.add('ana.antiga@trino.com')


def test_cancelar_o_convite_desliga_a_conta_e_o_link_novo_religa(app_module, base):  # noqa: F811
    from app import User
    from facilities.cadastros.models import Convite
    c, _ctid, cid = _cliente_e_local(app_module, base)
    r, j = _convidar(c, cid, role='encarregado', nome='Nina Convidada',
                     email='nina.360@trino.com')
    nina = _pessoa_do_email(app_module, 'nina.360@trino.com')
    with app_module.app.app_context():
        conv_id = Convite.query.filter_by(email='nina.360@trino.com').one().id
    enviar(c, f'{CADASTROS}/convites/{conv_id}/cancelar')
    assert _pessoa_do_email(app_module, 'nina.360@trino.com') == {**nina, 'ativo': False}
    # Link novo: o convite volta a valer, e a conta com ele.
    novo = _token(enviar(c, f'{CADASTROS}/convites/{conv_id}/novo-link')['link'])
    assert _pessoa_do_email(app_module, 'nina.360@trino.com') == nina
    # Convidar de novo o mesmo e-mail fica com a MESMA conta (no perfil novo).
    enviar(c, f'{CADASTROS}/convites/{conv_id}/cancelar')
    r, j = _convidar(c, cid, role='tecnico', nome='Nina Convidada', email='nina.360@trino.com')
    assert r.status_code == 200, j
    assert _pessoa_do_email(app_module, 'nina.360@trino.com') == {**nina, 'perfil': 'tecnico'}
    with app_module.app.app_context():
        assert User.query.filter(User.email == 'nina.360@trino.com').count() == 1
    # O link cancelado não abre; o do convite novo cria a senha.
    publico = app_module.app.test_client()
    assert publico.get(f'/convite/{novo}').status_code == 404
    r = publico.post(f"/convite/{_token(j['link'])}", data={'senha': 'senha-forte-3',
                                                           'confirma': 'senha-forte-3'})
    assert r.status_code == 302
    fabrica.CRIADAS.add('nina.360@trino.com')
    fabrica.entrar(app_module, 'nina.360@trino.com', 'senha-forte-3')


def test_editar_pessoa_para_o_email_de_um_convidado_pendente_diz_o_recado(app_module, auth_client,
                                                                          base):  # noqa: F811
    """O convite pendente já é uma conta: trocar o e-mail de OUTRA pessoa para
    o dele devolve o recado — antes a gravação quebrava (erro 500) antes da
    conferência do e-mail."""
    from app import User, db
    c, _ctid, cid = _cliente_e_local(app_module, base)
    r, j = _convidar(c, cid, role='encarregado', nome='Pedro Pendente',
                     email='pedro.pendente.360@trino.com')
    assert r.status_code == 200, j
    with app_module.app.app_context():
        outra = fabrica.pessoa(app_module, 'olga.outra.360@trino.com', 'encarregado',
                               nome='Olga Outra')
    r = auth_client.post(f'/api/v1/admin/usuarios/{outra}', json={
        'name': 'Olga Outra', 'email': 'pedro.pendente.360@trino.com', 'role': 'encarregado',
        'is_active': True, 'clients': [cid]})
    assert r.status_code == 400, r.get_data(as_text=True)
    assert r.get_json()['error'] == 'Já existe uma pessoa com este e-mail.'
    with app_module.app.app_context():
        assert db.session.get(User, outra).email == 'olga.outra.360@trino.com'
        assert User.query.filter_by(email='pedro.pendente.360@trino.com').count() == 1
    # Sem trocar o e-mail, a edição continua valendo.
    r = auth_client.post(f'/api/v1/admin/usuarios/{outra}', json={
        'name': 'Olga de Outra', 'email': 'olga.outra.360@trino.com', 'role': 'encarregado',
        'is_active': True, 'clients': [cid]})
    assert r.status_code == 200, r.get_data(as_text=True)
    with app_module.app.app_context():
        assert db.session.get(User, outra).name == 'Olga de Outra'


# ── 3. Tarefa para um turno sem modelo de passagem ────────────────────────

def test_tarefa_para_um_turno_sem_modelo_diz_o_que_falta(app_module, auth_client, base):
    """O contrato não tem modelo de passagem ativo. O painel não oferece
    modelo nenhum (é o que desliga o botão na tela), e o servidor, se o
    pedido chegar assim mesmo, responde o que falta — nada é gravado.

    Desde o teste de estresse o local novo já nasce com o modelo padrão; o
    contrato sem modelo continua existindo (o local antigo, o gestor que
    desativou o padrão) — é o que este teste monta."""
    from app import db
    from facilities.passagem.models import DiarioConfiguracao, DiarioTarefaTurno
    _c, _ctid, cid = _cliente_e_local(app_module, base)
    with app_module.app.app_context():
        for cfg in DiarioConfiguracao.query.filter_by(client_id=cid):
            cfg.ativo = False
        db.session.commit()

    painel = ler(auth_client, f'/api/v1/passagem/painel?client_id={cid}')
    assert painel['client_id'] == cid and painel['e_gestao'] is True
    assert painel['modelos'] == []

    r = auth_client.post('/passagem-de-turno/api/tarefas-turno', json={
        'client_id': cid, 'configuracao_id': '', 'data_turno': tempo.hoje().isoformat(),
        'turno': '', 'titulo': 'Conferir a câmara', 'forma_resposta': 'sim_nao'})
    assert r.status_code == 400
    erro = r.get_json()['error']
    assert erro.startswith('Esta operação ainda não tem um modelo de passagem.')
    assert 'Sem o modelo não dá para atribuir tarefa a um turno' in erro
    assert 'cadastrar o modelo de passagem' in erro
    with app_module.app.app_context():
        assert DiarioTarefaTurno.query.filter_by(client_id=cid).count() == 0


# ── 4. Áreas em lote: cada nome vira uma área ─────────────────────────────

@pytest.mark.parametrize('texto, nomes', [
    ('Banheiro 01\nBanheiro 02\r\n  Recepção  ', ['Banheiro 01', 'Banheiro 02', 'Recepção']),
    ('Banheiro 01, Banheiro 02,Copa', ['Banheiro 01', 'Banheiro 02', 'Copa']),
    ('Banheiro 01; Banheiro 02 ;Copa;', ['Banheiro 01', 'Banheiro 02', 'Copa']),
    ('Banheiro 01\tBanheiro 02\tCopa', ['Banheiro 01', 'Banheiro 02', 'Copa']),
    ('- Copa\n• Recepção\n* Vestiário', ['Copa', 'Recepção', 'Vestiário']),
    ('Copa, copa\nCOPA; Sala   de  reunião', ['Copa', 'Sala de reunião']),
    ('Banheiro 01 — 2º andar', ['Banheiro 01 — 2º andar']),      # o travessão é do nome
    (' ,; \n', []),
    (None, []),
])
def test_a_lista_de_nomes_separa_por_linha_virgula_ponto_e_virgula_e_tabulacao(texto, nomes):
    from facilities.cadastros.centros import separar_nomes
    assert separar_nomes(texto) == nomes


def test_areas_em_lote_numa_linha_so_viram_uma_area_por_nome(app_module, montado):  # noqa: F811
    """Antes: "Banheiro 01, Banheiro 02, Copa" criava UMA área chamada assim."""
    c, cid = montado['c'], montado['cid']
    j = enviar(c, f'/api/v1/cadastros/centros/{cid}/areas', {
        'areas': 'Banheiro 01, Banheiro 02; Copa\tRecepção\nVestiário'})
    assert frases(j) == ['5 áreas cadastradas, cada uma com o seu QR e o seu checklist.']
    areas = _areas(app_module, cid)
    assert set(areas) == {'Banheiro 01', 'Banheiro 02', 'Copa', 'Recepção', 'Vestiário'}
    # Cada uma com o SEU checklist — o que só acontece com o nome separado.
    assert areas['Banheiro 02'][1] == 'Limpeza de banheiro — padrão Trino'
    assert areas['Copa'][1] == 'Limpeza de copa e cozinha — padrão Trino'
    assert areas['Vestiário'][1] == 'Limpeza de vestiário — padrão Trino'
    # O nome repetido continua recusando o lote inteiro, também separado por vírgula.
    j = enviar(c, f'/api/v1/cadastros/centros/{cid}/areas', {'areas': 'Doca 1, copa'},
               status=400)
    assert j['error'].startswith('Já existe nesta operação: copa.')
    assert 'Doca 1' not in _areas(app_module, cid)


# ── 5. A área no novo chamado ─────────────────────────────────────────────

def test_abrir_chamado_oferece_as_areas_com_qr_do_local(app_module, montado):  # noqa: F811
    """O local montado pelo cadastro de áreas e rotas não tinha Passagem de
    Turno: a lista de áreas vinha vazia e a caixa ficava desligada. (Desde o
    teste de estresse o local novo nasce com a área do modelo padrão de
    passagem; as áreas com QR continuam vindo junto.)"""
    from app import db
    from facilities.chamados.models import Chamado
    from facilities.passagem.models import DiarioArea
    c, cid = montado['c'], montado['cid']
    enviar(c, f'/api/v1/cadastros/centros/{cid}/areas', {'areas': 'Banheiro 01\nRecepção'})
    pontos = {nome: v[0] for nome, v in _areas(app_module, cid).items()}
    with app_module.app.app_context():
        padrao = [{'id': a.id, 'nome': a.nome}
                  for a in DiarioArea.query.filter_by(client_id=cid, ativo=True)]
    assert [a['nome'] for a in padrao] == ['Limpeza e conservação']

    d = ler(c, f'/api/v1/chamados/novo?client_id={cid}')
    assert d['areas'][str(cid)] == padrao + [
        {'id': f"ponto:{pontos['Banheiro 01']}", 'nome': 'Banheiro 01'},
        {'id': f"ponto:{pontos['Recepção']}", 'nome': 'Recepção'}]

    # Com uma área da Passagem de mesmo nome, o nome não aparece duas vezes.
    with app_module.app.app_context():
        area = DiarioArea(client_id=cid, nome='recepção', ativo=True)
        db.session.add(area)
        db.session.commit()
        area_id = area.id
    d = ler(c, f'/api/v1/chamados/novo?client_id={cid}')
    assert d['areas'][str(cid)] == padrao + [
        {'id': area_id, 'nome': 'recepção'},
        {'id': f"ponto:{pontos['Banheiro 01']}", 'nome': 'Banheiro 01'}]

    # O chamado aberto com a área do QR: o nome dela vai para "Onde?", na
    # frente do que a pessoa escreveu; a coluna da área da Passagem fica vazia.
    def abrir(titulo, **campos):
        # Operação sem rota nem encarregado: quem abre escolhe a fila.
        j = enviar(c, '/api/v1/chamados/', {'client_id': str(cid), 'titulo': titulo,
                                            'prioridade': 'media', 'fila': 'manutencao', **campos},
                   content_type='multipart/form-data')
        assert frases(j)[0].startswith('Chamado OS-'), j
        with app_module.app.app_context():
            ch = Chamado.query.filter_by(client_id=cid, titulo=titulo).one()
            return ch.area_id, ch.local

    assert abrir('Torneira vazando', area_id=f"ponto:{pontos['Banheiro 01']}",
                 local='pia da esquerda') == (None, 'Banheiro 01 — pia da esquerda')
    assert abrir('Lâmpada queimada', area_id=f"ponto:{pontos['Banheiro 01']}") == (
        None, 'Banheiro 01')
    # Quem já escreveu o nome da área em "Onde?" não o vê repetido.
    assert abrir('Porta emperrada', area_id=f"ponto:{pontos['Banheiro 01']}",
                 local='Banheiro 01, fundo') == (None, 'Banheiro 01, fundo')
    # A área da Passagem continua indo para a coluna dela.
    assert abrir('Balcão riscado', area_id=str(area_id), local='entrada') == (area_id, 'entrada')


def test_area_com_qr_de_outro_local_nao_entra_no_chamado(app_module, montado):  # noqa: F811
    from facilities.cadastros.models import PontoInspecao
    from facilities.chamados.models import Chamado
    import re
    import uuid
    c, cid = montado['c'], montado['cid']
    # Outro centro de custo do mesmo cliente, com uma área (e o QR) dele.
    j = enviar(c, f"/api/v1/cadastros/centros/clientes/{montado['ctid']}/centros", {
        'name': f'CD Vizinho {uuid.uuid4().hex[:6]}', 'cost_center': 'CC-02',
        'estado_id': str(montado['ba'])})
    vizinho = int(re.fullmatch(r'/novo/centros/(\d+)', j['destino']).group(1))
    enviar(c, f'/api/v1/cadastros/centros/{vizinho}/areas', {'areas': 'Copa'})
    with app_module.app.app_context():
        fora = PontoInspecao.query.filter_by(client_id=vizinho, nome='Copa').one().id
    for area in (f'ponto:{fora}', 'ponto:abc', 'ponto:'):
        j = enviar(c, '/api/v1/chamados/', {'client_id': str(cid), 'titulo': 'Área de fora',
                                            'prioridade': 'media', 'area_id': area},
                   status=400, content_type='multipart/form-data')
        assert j['error'] == 'A área escolhida não é desta operação.', (area, j)
    with app_module.app.app_context():
        assert Chamado.query.filter_by(client_id=cid, titulo='Área de fora').count() == 0


# ── 6 e 10. O contrato da Passagem ────────────────────────────────────────

PASSAGEM = '/api/v1/passagem'


def test_passagem_sem_contrato_no_endereco_abre_o_contrato_em_uso(app_module, auth_client):
    """O administrador vê todos os contratos. Antes, qualquer tela da Passagem
    aberta sem ``client_id`` (o menu, o atalho do início) caía no primeiro da
    ordem alfabética, mesmo com outro contrato escolhido um toque antes."""
    c = auth_client
    d = ler(c, f'{PASSAGEM}/painel')
    ids = [x['id'] for x in d['clients']]
    assert len(ids) >= 2
    primeiro, escolhido = ids[0], ids[-1]
    # Sessão nova, nada escolhido: continua sendo o primeiro da lista.
    assert d['client_id'] == primeiro
    assert ler(c, f'{PASSAGEM}/turno')['client_id'] == primeiro

    # A pessoa escolhe o contrato no painel…
    assert ler(c, f'{PASSAGEM}/painel?client_id={escolhido}')['client_id'] == escolhido
    # …e as telas abertas sem contrato no endereço ficam NELE.
    assert ler(c, f'{PASSAGEM}/turno')['client_id'] == escolhido
    assert ler(c, f'{PASSAGEM}/painel')['client_id'] == escolhido
    assert ler(c, f'{PASSAGEM}/configuracao')['client_id'] == escolhido
    # O contrato que não existe no endereço não joga a pessoa para o primeiro.
    assert ler(c, f'{PASSAGEM}/painel?client_id=999999')['client_id'] == escolhido
    assert ler(c, f'{PASSAGEM}/configuracao?client_id=999999')['client_id'] == escolhido
    # Na tela de lançar, o contrato pedido que a pessoa não vê não vira outro.
    assert ler(c, f'{PASSAGEM}/turno?client_id=999999')['client_id'] is None
    # Trocar pelo seletor da tela de lançar também vale para as outras.
    assert ler(c, f'{PASSAGEM}/turno?client_id={primeiro}')['client_id'] == primeiro
    assert ler(c, f'{PASSAGEM}/painel')['client_id'] == primeiro

    # A escolha é da sessão: outra entrada da mesma pessoa começa do zero.
    assert ler(c, f'{PASSAGEM}/painel?client_id={escolhido}')['client_id'] == escolhido
    outra = app_module.app.test_client()
    from tests.conftest import ADMIN_EMAIL, TEST_ADMIN_PASSWORD
    outra.post('/login', data={'email': ADMIN_EMAIL, 'password': TEST_ADMIN_PASSWORD})
    assert ler(outra, f'{PASSAGEM}/painel')['client_id'] == primeiro


def test_contrato_em_uso_que_saiu_da_carteira_nao_vale(app_module):
    """O contrato lembrado só vale enquanto a pessoa o vê."""
    from app import Client, User, db
    from tests.conftest import CONTRATOS_SEMEADOS
    with app_module.app.app_context():
        uid = fabrica.pessoa(app_module, 'passagem.360@trino.com', 'pleno',
                             locais=list(CONTRATOS_SEMEADOS[:2]), nome='Coord Passagem')
        dois = sorted(CONTRATOS_SEMEADOS[:2])
        a, b = (fabrica.local(n).id for n in dois)
    c = fabrica.entrar(app_module, 'passagem.360@trino.com')
    assert ler(c, f'{PASSAGEM}/painel')['client_id'] == a
    assert ler(c, f'{PASSAGEM}/painel?client_id={b}')['client_id'] == b
    assert ler(c, f'{PASSAGEM}/turno')['client_id'] == b
    with app_module.app.app_context():
        u = db.session.get(User, uid)
        u.clients = [db.session.get(Client, a)]
        db.session.commit()
    d = ler(c, f'{PASSAGEM}/turno')
    assert d['client_id'] == a and [x['id'] for x in d['clients']] == [a]


def test_passagem_pelo_app_abre_o_local_da_chegada_de_hoje(app_module):
    """A auxiliar atende dois locais e hoje leu o QR da entrada do segundo. O
    botão "Passagem" do aplicativo não leva contrato: abria o primeiro local
    da lista, e não aquele em que ela está."""
    from datetime import datetime as dt
    from app import db
    from facilities.cadastros.models import PontoInspecao
    from facilities.rotas import chegadas
    from tests.conftest import CONTRATOS_SEMEADOS
    dois = sorted(CONTRATOS_SEMEADOS[:2])
    with app_module.app.app_context():
        ids = fabrica.estrutura(app_module, nome_local=dois[1])
        a, b = fabrica.local(dois[0]).id, ids['local']
        uid = fabrica.pessoa(app_module, 'app.360@trino.com', 'encarregado', locais=dois,
                             nome='Bia do App')
    c = fabrica.entrar(app_module, 'app.360@trino.com')
    # O link do aplicativo continua sem contrato: quem decide é o servidor.
    assert ler(c, '/api/v1/campo/links')['passagem'] == '/novo/passagem-de-turno/turno'
    # Sem chegada hoje: o primeiro da lista, como sempre.
    assert ler(c, f'{PASSAGEM}/turno')['client_id'] == a

    with app_module.app.app_context():
        ponto = db.session.get(PontoInspecao, ids['ponto'])
        chegadas._gravar(uid, ponto, tempo.hoje(), dt.utcnow() - timedelta(minutes=5), True)
        db.session.commit()
    d = ler(c, f'{PASSAGEM}/turno')
    assert d['client_id'] == b                      # o local onde ela chegou
    # O local que o app leva no link (``?client_id=``) vale, e fica valendo —
    # é uma escolha mais nova do que a chegada.
    assert ler(c, f'{PASSAGEM}/turno?client_id={a}')['client_id'] == a
    assert ler(c, f'{PASSAGEM}/turno')['client_id'] == a


# ── 8. As estrelas do elogio ──────────────────────────────────────────────

def _luminancia(cor):
    def canal(v):
        v = v / 255
        return v / 12.92 if v <= 0.03928 else ((v + 0.055) / 1.055) ** 2.4
    r, g, b = (int(cor[i:i + 2], 16) for i in (1, 3, 5))
    return 0.2126 * canal(r) + 0.7152 * canal(g) + 0.0722 * canal(b)


def _contraste_com_branco(cor):
    return 1.05 / (_luminancia(cor) + 0.05)


def test_as_estrelas_do_elogio_tem_contraste_para_serem_vistas():
    """A regra da tela, lida do CSS de verdade: a estrela por escolher e a
    escolhida têm de se destacar do fundo branco (a cinza-claro antiga dava
    1,5:1; aqui exige-se 4,5:1, o mínimo de texto)."""
    import re
    from pathlib import Path
    css = (Path(__file__).resolve().parents[1] / 'facilities/static/css/app.css').read_text('utf-8')

    def cor_de(seletor):
        """A cor da regra ``seletor { … color: var(--nome, #reserva) … }``:
        o valor da variável, que tem de ser o mesmo da reserva escrita."""
        regra = re.search(re.escape(seletor) + r'\s*\{([^}]*)\}', css).group(1)
        nome, reserva = re.search(r'color:\s*var\((--[\w-]+),\s*(#[0-9a-fA-F]{6})\)',
                                  regra).groups()
        valor = re.search(re.escape(nome) + r':\s*(#[0-9a-fA-F]{6})', css).group(1)
        assert valor.lower() == reserva.lower(), (nome, valor, reserva)
        return valor

    por_escolher = cor_de('.fc-estrela')
    escolhida = cor_de('.fc-estrela-radio:checked ~ .fc-estrela')
    assert _contraste_com_branco(por_escolher) >= 4.5, por_escolher
    assert _contraste_com_branco(escolhida) >= 4.5, escolhida
    assert por_escolher.lower() != escolhida.lower()
    assert _contraste_com_branco('#cbd5e1') < 2          # a cor antiga, para comparar
    # A escolhida fica CHEIA e a por escolher é um contorno: a diferença não
    # depende só da cor. E a nota escolhida aparece por escrito.
    assert '.fc-estrela .fc-estrela-cheia { display: none; }' in css
    assert '.fc-estrela-radio:checked ~ .fc-estrela .fc-estrela-cheia { display: inline-block; }' in css
    assert '.fc-estrela-radio:checked + .fc-estrela + .fc-estrela-dito { display: block; }' in css


def test_elogio_mostra_as_estrelas_e_devolve_o_recado_sem_perder_o_comentario(app_module):
    from facilities.rotas.models import ElogioPublico
    with app_module.app.app_context():
        qr = fabrica.estrutura(app_module)['qr']
    c = app_module.app.test_client()
    html = c.get(f'/q/{qr}/elogio').get_data(as_text=True)
    assert html.count('name="nota"') == 5
    # Cada estrela tem o contorno e a cheia, e a nota por escrito.
    assert html.count('bi bi-star fc-estrela-vazia') == 5
    assert html.count('bi bi-star-fill fc-estrela-cheia') == 5
    for dito in ('5 de 5 — ótimo', '4 de 5 — bom', '3 de 5 — regular', '2 de 5 — ruim',
                 '1 de 5 — péssimo'):
        assert dito in html
    # Sem "required" no campo escondido: o aviso do navegador não aparecia em
    # todo celular, e o botão parecia não fazer nada.
    assert 'required' not in html[html.index('fc-estrelas'):html.index('</fieldset>')]

    # Enviar sem estrela: o recado diz o que fazer e o comentário continua lá.
    r = c.post(f'/q/{qr}/elogio', data={'texto': 'Banheiro muito limpo'})
    assert r.status_code == 400
    html = r.get_data(as_text=True)
    assert 'Toque em uma estrela para dar a nota, de 1 a 5 estrelas, e envie de novo.' in html
    assert '>Banheiro muito limpo</textarea>' in html
    with app_module.app.app_context():
        assert ElogioPublico.query.count() == 0
    # Com a estrela, o elogio entra.
    r = c.post(f'/q/{qr}/elogio', data={'nota': '4', 'texto': 'Banheiro muito limpo'})
    assert r.status_code == 200 and 'Obrigado!' in r.get_data(as_text=True)
    with app_module.app.app_context():
        e = ElogioPublico.query.one()
        assert (e.nota, e.texto) == (4, 'Banheiro muito limpo')


# ── 9. O pedido de limpeza pelo QR toca o sino ────────────────────────────

def _sino(app_module, uid):
    from facilities.core.models import Notification
    with app_module.app.app_context():
        return [(n.title, n.link) for n in Notification.query.filter_by(user_id=uid)
                .order_by(Notification.id)]


def _pedir_limpeza(app_module, qr):
    r = app_module.app.test_client().post(f'/q/{qr}/ocorrencia', data={'pedido': 'limpeza'})
    assert r.status_code == 302 and '/acompanhar/' in r.headers['Location'], r.status_code


@pytest.fixture()
def sem_sobras_de_outros_testes(app_module):
    """O banco é um só para a suíte inteira: o gestor ou o supervisor que
    outro teste deixou ativo (com o local à vista) receberia o aviso no lugar
    de quem este teste cria. Saem de cena durante o teste e voltam no fim."""
    from app import User, db
    with app_module.app.app_context():
        sobras = [u.id for u in User.query.filter(
            User.role.in_(('supervisor', 'pleno', 'gerente')), User.is_active.is_(True))]
        User.query.filter(User.id.in_(sobras or [-1])).update(
            {'is_active': False}, synchronize_session=False)
        db.session.commit()
    yield
    with app_module.app.app_context():
        User.query.filter(User.id.in_(sobras or [-1])).update(
            {'is_active': True}, synchronize_session=False)
        db.session.commit()


def test_pedido_de_limpeza_pelo_qr_avisa_a_gestao_quando_nao_ha_supervisao(
        app_module, sem_sobras_de_outros_testes):
    """O local só tem o gerente (a equipe ainda não entrou): o pedido de
    limpeza não tocava o sino de ninguém — nem o alerta fixo do administrador
    aparecia, porque para ele o local "tem quem avisar"."""
    from facilities.chamados import sem_aviso
    from facilities.core.models import User
    with app_module.app.app_context():
        ids = fabrica.estrutura(app_module)
        gerente = fabrica.pessoa(app_module, 'limpeza.360@trino.com', 'gerente',
                                 locais=['Shopping Centro'], nome='Gil Gerente')
    cid = ids['local']
    _pedir_limpeza(app_module, ids['qr'])
    assert _sino(app_module, gerente) == [
        ('Checar aviso: Pedido de limpeza', f'/rotas/locais/{cid}/dia')]

    # Com a supervisão no local, vale a regra de sempre: a supervisora e, sem
    # ninguém escalado no ponto, a coordenação — o gerente não recebe mais um.
    with app_module.app.app_context():
        sup = fabrica.pessoa(app_module, 'limpeza.sup.360@trino.com', 'supervisor',
                             locais=['Shopping Centro'], nome='Sueli Supervisora')
    _pedir_limpeza(app_module, ids['qr'])
    assert _sino(app_module, sup) == [
        ('Checar aviso: Pedido de limpeza', f'/rotas/locais/{cid}/dia')]
    assert len(_sino(app_module, gerente)) == 1

    # O local sem NINGUÉM: nada a gravar para ninguém, e o administrador vê o
    # alerta fixo no sino (o que já existia desde o teste 360-2).
    with app_module.app.app_context():
        from app import db
        for uid in (gerente, sup):
            u = db.session.get(User, uid)
            u.is_active = False
        db.session.commit()
        admin = User.query.filter_by(role='master', is_active=True).first()
        antes = sem_aviso.quantos(admin)
    _pedir_limpeza(app_module, ids['qr'])
    assert len(_sino(app_module, gerente)) == 1 and len(_sino(app_module, sup)) == 1
    with app_module.app.app_context():
        admin = User.query.filter_by(role='master', is_active=True).first()
        assert sem_aviso.quantos(admin) >= max(antes, 1)
        [alerta] = [p for p in sem_aviso.pendencias(admin) if p['local'].id == cid]
        assert alerta['avisos'] == 3


# ── 11. Instalar o aplicativo: um botão só, igual no Android e no iPhone ──

def test_pagina_de_instalar_tem_um_botao_so_e_os_dois_roteiros_iguais(app_module, auth_client):
    import os
    import re
    for c in (app_module.app.test_client(), auth_client):
        r = c.get('/app/instalar')
        html = r.get_data(as_text=True)
        assert r.status_code == 200
        # UM botão, com o mesmo nome para os dois aparelhos, antes dos roteiros.
        assert html.count('data-instalar-app') == 1
        botao = re.search(r'<a [^>]*data-instalar-app[^>]*>(.*?)</a>', html, re.S)
        assert re.sub(r'<[^>]+>', '', botao.group(1)).strip() == 'Instalar o aplicativo'
        # Sem JavaScript, o botão leva aos roteiros.
        assert 'href="#como-instalar"' in botao.group(0) and 'id="como-instalar"' in html
        assert html.index('data-instalar-app') < html.index('Android (Chrome)') \
            < html.index('iPhone (Safari)')
        assert 'data-instalar-recado' in html
        # O que o botão faz vem de um arquivo do servidor: a política da
        # página (CSP) não aceita script embutido.
        assert '<script src="/static/js/instalar-app.js"></script>' in html
        assert not re.search(r'<script(?![^>]*\bsrc=)[^>]*>', html)
        # Os dois roteiros: os mesmos quatro passos, na mesma ordem.
        passos = {}
        for qual in ('android', 'iphone'):
            bloco = html.split(f'data-passos="{qual}"')[1].split('</ol>')[0]
            passos[qual] = re.findall(r'<li>(.*?)</li>', bloco, re.S)
            assert len(passos[qual]) == 4, qual
            assert passos[qual][0].startswith('Abra este endereço no <strong>')
            assert 'e entre com o seu e-mail e senha.' in passos[qual][0]
            assert passos[qual][2].startswith('Confirme em <strong>')
        assert passos['android'][3] == passos['iphone'][3]      # o ícone na tela
        assert 'Instalar o aplicativo' in passos['android'][1]
        assert 'Adicionar à Tela de Início' in passos['iphone'][1]
    r = app_module.app.test_client().get('/static/js/instalar-app.js')
    assert r.status_code == 200
    fonte = r.get_data(as_text=True)
    # Os três caminhos do botão: a instalação do navegador (Android), os
    # passos do aparelho (iPhone, ou navegador que não avisou) e "já instalado".
    for trecho in ("'beforeinstallprompt'", '.prompt()', "'appinstalled'", 'iPhone|iPad|iPod',
                   'navigator.maxTouchPoints', '(display-mode: standalone)',
                   'navigator.standalone'):
        assert trecho in fonte, trecho
    r.close()
    assert os.path.exists(os.path.join(app_module.app.static_folder, 'js', 'instalar-app.js'))
