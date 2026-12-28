"""Celular compartilhado do armazém (regra do dono do produto, 28/12/2026).

O aparelho fica com a conta já aberta; quem pega escolhe o nome e a rota, sem
sair do aplicativo. A conta continua sendo quem autoriza — o nome escolhido só
diz a QUEM o registro é atribuído. O ASG não tem acesso próprio.
"""
import io
import json
from datetime import datetime, timedelta

import pytest

from facilities import tempo
from tests import fabrica
from tests.test_rotas_servico import SEGUNDA, _png, montar_cena, utc


@pytest.fixture()
def cena(app_module):
    """A cena das rotas, com dois ASG sem login na equipe (Joana e Bruno) e um
    de OUTRA operação (Paulo)."""
    from app import db
    from facilities.equipes import servico as equipes
    with app_module.app.app_context():
        ids = montar_cena(app_module)
        loc, outro = fabrica.local(), fabrica.local('Hospital Norte')
        joana = equipes.salvar_funcionario(loc, None, {'nome': 'Joana Prado',
                                                       'funcao': 'ASG'}, None)
        bruno = equipes.salvar_funcionario(loc, None, {'nome': 'Bruno Lima',
                                                       'funcao': 'ASG'}, None)
        paulo = equipes.salvar_funcionario(outro, None, {'nome': 'Paulo de Fora',
                                                         'funcao': 'ASG'}, None)
        db.session.commit()
        ids.update(joana=joana.id, bruno=bruno.id, paulo=paulo.id)
    return ids


def _aparelho(app_module):
    """O celular do armazém: a conta da Ana fica aberta nele."""
    return fabrica.entrar(app_module, 'ana.rota@trino.com')


def _assumir(c, cena, chave, rota=None, status=201, **extra):
    corpo = {'local': cena['local'], 'chave': chave, 'rota_id': rota or cena['rota'], **extra}
    r = c.post('/api/v1/campo/operador', json=corpo)
    assert r.status_code == status, (r.status_code, r.get_data(as_text=True)[:300])
    return r.get_json()


def _gerar(app_module):
    from app import db
    from facilities.rotas import servico as s
    from facilities.rotas.models import TarefaDia
    with app_module.app.app_context():
        s.gerar(tempo.hoje())
        db.session.commit()
        return [(t.id, t.ponto.codigo_qr) for t in
                TarefaDia.query.filter_by(data=tempo.hoje()).order_by(TarefaDia.previsto_para)]


def _sem_feriado_nem_fim_de_semana(app_module, cena):
    """A rota roda todos os dias, o dia inteiro: os testes por HTTP usam o
    relógio de verdade."""
    from app import db
    from facilities.rotas import servico as s
    from facilities.rotas.models import Rota, RotaEscala, RotaItem
    with app_module.app.app_context():
        rota = db.session.get(Rota, cena['rota'])
        s.salvar_rota(rota.local, rota, {'nome': rota.nome, 'turno': '1º Turno',
                                         'hora_inicio': '00:00', 'hora_fim': '23:59',
                                         'tolerancia_min': '15', 'dias_semana': '1234567'})
        item = db.session.get(RotaItem, cena['item'])
        s.salvar_item(rota, item, {'ponto_id': item.ponto_id, 'modelo_id': item.modelo_id,
                                   'horarios': '00:01, 00:02, 00:03'})
        RotaEscala.query.update({'dias_semana': '1234567'})
        db.session.commit()


def _enviar(c, tarefa, envio, status=201, **extra):
    tid, qr = tarefa
    agora = datetime.utcnow().replace(microsecond=0)
    corpo = {'envio_id': envio, 'ponto': qr, 'tarefa_id': tid, 'sem_sinal': True,
             'respostas': {'papel_higienico_reposto': 'sim', 'mictorios': 'conforme',
                           'vazamento': 'nao'},
             'lido_em': agora.isoformat() + 'Z', 'concluida_em': agora.isoformat() + 'Z',
             **extra}
    r = c.post('/app/api/execucoes', data={'corpo': json.dumps(corpo),
                                           'depois': (io.BytesIO(_png()), 'f.png')},
               content_type='multipart/form-data')
    assert r.status_code == status, (r.status_code, r.get_data(as_text=True)[:400])
    return r.get_json()


def _execucoes(app_module):
    from facilities.rotas.models import Execucao
    with app_module.app.app_context():
        return [(e.envio_id, e.autor_nome, e.user_id, e.assumido_id)
                for e in Execucao.query.order_by(Execucao.id)]


# ── A lista de nomes ──────────────────────────────────────────────────────

def test_lista_tem_o_pessoal_da_operacao_e_ninguem_de_fora(app_module, cena):
    dados = fabrica.ler(_aparelho(app_module), '/api/v1/campo/operadores')
    local = next(x for x in dados['locais'] if x['id'] == cena['local'])
    nomes_da_lista = [p['nome'] for p in local['pessoas']]
    assert {'Ana', 'Joana Prado', 'Bruno Lima'} <= set(nomes_da_lista)
    assert 'Paulo de Fora' not in nomes_da_lista
    assert [r['nome'] for r in local['rotas']] == ['Limpeza 2º andar — turno 1']
    joana = next(p for p in local['pessoas'] if p['nome'] == 'Joana Prado')
    assert joana['user_id'] is None and joana['chave'] == f"f{cena['joana']}"


def test_pessoa_de_fora_e_recusada_e_nao_troca(app_module, cena):
    from facilities.rotas.models import TurnoAssumido
    c = _aparelho(app_module)
    assert 'lista desta operação' in _assumir(c, cena, f"f{cena['paulo']}", status=409)['error']
    # Operação que não é da conta aberta: nem com um nome dela.
    with app_module.app.app_context():
        outro = fabrica.local('Hospital Norte').id
    r = c.post('/api/v1/campo/operador', json={'local': outro, 'chave': f"f{cena['paulo']}"})
    assert r.status_code == 403
    for lixo in ([1], 'x', {'local': 10 ** 30}, {}):
        assert c.post('/api/v1/campo/operador', json=lixo).status_code in (400, 403)
    with app_module.app.app_context():
        assert TurnoAssumido.query.count() == 0


# ── A troca e a quem cada registro é atribuído ────────────────────────────

def test_troca_de_operador_atribui_certo_e_nao_mexe_no_turno_anterior(app_module, cena):
    from facilities.rotas.models import TurnoAssumido
    _sem_feriado_nem_fim_de_semana(app_module, cena)
    t1, t2, t3 = _gerar(app_module)
    c = _aparelho(app_module)

    joana = _assumir(c, cena, f"f{cena['joana']}")['operador']
    assert joana['nome'] == 'Joana Prado' and joana['turno'] == '1º Turno'
    # Tocar de novo com a mesma pessoa e rota não cria outro registro.
    assert _assumir(c, cena, f"f{cena['joana']}", anterior=joana['id'])['operador']['id'] \
        == joana['id']
    _enviar(c, t1, 'envio-joana-1', assumido_id=joana['id'])
    antes = _execucoes(app_module)

    bruno = _assumir(c, cena, f"f{cena['bruno']}", anterior=joana['id'])['operador']
    _enviar(c, t2, 'envio-bruno-1', assumido_id=bruno['id'])
    _enviar(c, t3, 'envio-da-conta')                      # ninguém escolhido

    depois = _execucoes(app_module)
    assert depois[0] == antes[0]                          # o turno anterior não muda
    assert [x[1] for x in depois] == ['Joana Prado', 'Bruno Lima', 'Ana']
    assert {x[2] for x in depois} == {cena['ana']}        # quem autoriza: a conta aberta
    with app_module.app.app_context():                    # a troca fica registrada
        linhas = TurnoAssumido.query.order_by(TurnoAssumido.id).all()
        assert [(x.nome, x.user_id, x.encerrado_em is None) for x in linhas] == [
            ('Joana Prado', cena['ana'], False), ('Bruno Lima', cena['ana'], True)]


def test_envio_guardado_sem_sinal_leva_quem_fez_e_nao_quem_reenviou(app_module, cena):
    _sem_feriado_nem_fim_de_semana(app_module, cena)
    t1, t2, t3 = _gerar(app_module)
    c = _aparelho(app_module)
    joana = _assumir(c, cena, f"f{cena['joana']}")['operador']
    _assumir(c, cena, f"f{cena['bruno']}", anterior=joana['id'])
    # O de Joana sobe depois da troca: continua dela (o registro encerrado vale).
    _enviar(c, t1, 'guardado-da-joana', assumido_id=joana['id'])
    # A troca feita sem sinal vai junto com o registro e nasce no servidor,
    # com a hora do aparelho; reenviar não cria outra linha.
    quando = (datetime.utcnow() - timedelta(hours=2)).replace(microsecond=0)
    sem_sinal = {'local': cena['local'], 'chave': f"f{cena['joana']}", 'rota_id': cena['rota'],
                 'em': quando.isoformat() + 'Z'}
    _enviar(c, t2, 'troca-sem-sinal-1', operador=sem_sinal)
    _enviar(c, t3, 'troca-sem-sinal-2', operador=sem_sinal)
    ex = _execucoes(app_module)
    assert [x[1] for x in ex] == ['Joana Prado'] * 3
    assert ex[1][3] == ex[2][3] != joana['id']


def test_turno_assumido_de_outra_conta_ou_operacao_nao_vale(app_module, cena):
    _sem_feriado_nem_fim_de_semana(app_module, cena)
    t1 = _gerar(app_module)[0]
    ana = _aparelho(app_module)
    dela = _assumir(ana, cena, f"f{cena['joana']}")['operador']
    mariana = fabrica.entrar(app_module, 'mariana.rota@trino.com')
    r = _enviar(mariana, t1, 'com-turno-alheio', status=409, assumido_id=dela['id'])
    assert r['motivo'] == 'operador'
    _enviar(ana, t1, 'de-outra-operacao', status=409,
            operador={'local': cena['local'] + 1, 'chave': f"f{cena['paulo']}"})
    assert _execucoes(app_module) == []


def test_chegada_e_de_quem_opera_o_aparelho(app_module, cena):
    from app import db
    from facilities.cadastros import servico as cadastros
    from facilities.rotas.models import Chegada
    _sem_feriado_nem_fim_de_semana(app_module, cena)
    with app_module.app.app_context():
        from facilities.cadastros.models import PontoInspecao
        loc = fabrica.local()
        porta = db.session.get(PontoInspecao, cena['ponto'])
        entrada = cadastros.salvar_ponto(loc, None, {'nome': 'Portaria',
                                                     'ambiente_id': porta.ambiente_id}, None)
        entrada.entrada_do_local = True
        db.session.commit()
        qr_entrada = entrada.codigo_qr
    t1, t2, _ = _gerar(app_module)
    c = _aparelho(app_module)

    def chegar(op):
        r = c.post('/app/api/chegada', json={'ponto': qr_entrada, 'assumido_id': op['id'],
                                             'gps': {'lat': -12.977749, 'lng': -38.501630,
                                                     'precisao': 20}})
        assert r.status_code in (200, 201), r.get_data(as_text=True)[:300]
        return r.get_json()

    joana = _assumir(c, cena, f"f{cena['joana']}")['operador']
    primeira = chegar(joana)
    assert primeira['nova'] is True
    bruno = _assumir(c, cena, f"f{cena['bruno']}", anterior=joana['id'])['operador']
    # A chegada da Joana não vale para o Bruno.
    r = _enviar(c, t1, 'bruno-sem-chegada', status=409, assumido_id=bruno['id'])
    assert r['motivo'] == 'sem_chegada'
    assert chegar(bruno)['nova'] is True
    _enviar(c, t1, 'bruno-com-chegada', assumido_id=bruno['id'])
    assert chegar(joana)['nova'] is False                 # uma por pessoa e dia
    turno = fabrica.ler(c, f"/app/api/turno?local={cena['local']}&operando=1")
    assert set(turno['chegadas_operadores']) == {f"f{cena['joana']}", f"f{cena['bruno']}"}
    with app_module.app.app_context():
        assert sorted(x.autor_nome for x in Chegada.query) == ['Bruno Lima', 'Joana Prado']


def test_nao_realizada_e_chamado_saem_com_o_nome_de_quem_opera(app_module, cena):
    from facilities.chamados.models import Chamado
    from facilities.rotas.models import TarefaDia
    _sem_feriado_nem_fim_de_semana(app_module, cena)
    t1 = _gerar(app_module)[0]
    c = _aparelho(app_module)
    joana = _assumir(c, cena, f"f{cena['joana']}")['operador']
    r = c.post(f'/app/api/tarefas/{t1[0]}/nao-realizada',
               json={'motivo': 'outro', 'texto': 'porta trancada', 'assumido_id': joana['id']})
    assert r.status_code == 200, r.get_data(as_text=True)[:300]
    fabrica.enviar(c, '/api/v1/chamados/', {'client_id': cena['local'], 'titulo': 'Torneira',
                                            'assumido_id': str(joana['id'])})
    with app_module.app.app_context():
        from app import db
        assert 'registrado por Joana Prado' in db.session.get(TarefaDia, t1[0]).motivo_texto
        ch = Chamado.query.filter_by(titulo='Torneira').one()
        assert ch.solicitante_nome == 'Joana Prado' and ch.solicitante_id == cena['ana']
        numero = ch.id
    assert fabrica.ler(c, f'/api/v1/chamados/{numero}')['chamado']['solicitante'] == 'Joana Prado'


# ── ASG sem login: escala, tarefas, responsável, equipe ───────────────────

def _so_a_joana_na_rota(app_module, cena):
    from app import db
    from facilities.rotas import servico as s
    from facilities.rotas.models import Rota, RotaEscala
    with app_module.app.app_context():
        RotaEscala.query.update({'is_active': False})
        e = s.salvar_escala(db.session.get(Rota, cena['rota']),
                            {'user_id': f"f{cena['joana']}", 'dias_semana': '12345',
                             'data_inicio': '2026-10-01'})
        db.session.commit()
        assert e.user_id is None and e.funcionario_id == cena['joana']
        assert e.nome == 'Joana Prado'


def test_asg_sem_login_entra_na_escala_e_nas_tarefas(app_module, cena):
    from app import db
    from facilities.cadastros import montagem
    from facilities.rotas import servico as s
    from facilities.rotas.models import TarefaDia
    _so_a_joana_na_rota(app_module, cena)
    with app_module.app.app_context():
        s.gerar(SEGUNDA)
        db.session.commit()
        tarefas = TarefaDia.query.filter_by(data=SEGUNDA).all()
        assert tarefas and all(t.user_id is None and t.funcionario_id == cena['joana']
                               and t.escalado_nome == 'Joana Prado' for t in tarefas)
        # A implantação não fica presa por falta de login.
        assert [p.nome for p in montagem.escalados_da_operacao(fabrica.local())] \
            == ['Joana Prado']
        # O turno que passa sem registro é contado como de todo mundo.
        assert s.fechar_perdidas(utc(SEGUNDA, '15:01')) == len(tarefas)
        db.session.commit()


def test_quem_resolve_e_o_asg_da_rota_e_o_chamado_vai_ao_encarregado(app_module, cena):
    from app import db
    from facilities import responsavel
    from facilities.chamados import servico as chamados
    from facilities.rotas import servico as s
    _so_a_joana_na_rota(app_module, cena)
    with app_module.app.app_context():
        s.gerar(SEGUNDA)
        db.session.commit()
        agora = utc(SEGUNDA, '10:00')
        quem = responsavel.quem_resolve(cena['local'], agora)
        assert (quem.nome, quem.papel, quem.user_id, quem.atribuido) \
            == ('Joana Prado', 'rota', None, True)
        tela = responsavel.exibir(None, cena['local'], agora)
        assert tela['rotulo'] == 'Joana Prado (na rota hoje)'
        # O chamado precisa de um login: quem recebe é o encarregado.
        recebe = chamados.responsavel_automatico(cena['local'], agora=agora)
        assert recebe.papel == 'encarregado' and recebe.user_id is not None


def test_contagem_da_equipe_bate_com_o_asg_sem_login(app_module, cena):
    from facilities.equipes import servico as equipes
    _so_a_joana_na_rota(app_module, cena)
    with app_module.app.app_context():
        cid = cena['local']
        registros = equipes.equipe_do_local(fabrica.local())
        total = equipes.contar_pessoas([cid])[cid]
        assert total == equipes.pessoas_na_equipe(registros) == len(registros)
        joana = [r for r in registros
                 if r['funcionario'] is not None and r['funcionario'].id == cena['joana']]
        assert len(joana) == 1


def test_presenca_confirmada_no_aparelho_leva_quem_estava_com_ele(app_module, cena):
    from app import db
    from facilities.rotas.models import ConfirmacaoPresenca
    c = _aparelho(app_module)
    joana = _assumir(c, cena, f"f{cena['joana']}")['operador']
    with app_module.app.app_context():
        agora = datetime.utcnow()
        pedido = ConfirmacaoPresenca(rota_id=cena['rota'], client_id=cena['local'],
                                     user_id=cena['ana'], data=tempo.hoje(),
                                     pedido_em=agora - timedelta(minutes=1),
                                     prazo_ate=agora + timedelta(minutes=10))
        db.session.add(pedido)
        db.session.commit()
        pid = pedido.id
    assert c.get('/app/api/presenca').get_json()['pedido']['local_id'] == cena['local']
    r = c.post(f'/app/api/presenca/{pid}', json={
        'assumido_id': joana['id'],
        'gps': {'lat': -12.977749, 'lng': -38.501630, 'precisao': 20}})
    assert r.status_code == 200, r.get_data(as_text=True)[:300]
    with app_module.app.app_context():
        linha = db.session.get(ConfirmacaoPresenca, pid)
        assert linha.autor_nome == 'Joana Prado' and linha.user_id == cena['ana']


def test_tela_de_equipe_diz_quem_e_quem_sem_somar_quem_so_supervisiona(app_module, cena):
    with app_module.app.app_context():
        fabrica.pessoa(app_module, 'sueli.sup@trino.com', 'supervisor',
                       locais=['Shopping Centro'], nome='Sueli')
    c = fabrica.entrar(app_module, 'sueli.sup@trino.com')
    dados = fabrica.ler(c, f"/api/v1/equipes/locais/{cena['local']}")
    ativos = [p for p in dados['equipe'] if p['ativo']]
    assert len(ativos) == dados['total_de_pessoas']
    quem = {p['nome']: p['papel_rotulo'] for p in ativos}
    assert quem['Ana'] == 'Encarregado'
    assert quem['Joana Prado'] == quem['Bruno Lima'] == 'ASG (executa)'
    # Quem não está numa rota nem no cadastro aparece à parte, sem contar.
    fora = {p['nome']: p['papel_rotulo'] for p in dados['acompanham']}
    assert fora == {'Mariana': 'Encarregado', 'Sueli': 'Supervisor'}
    assert not set(fora) & set(quem)


# ── Material, aviso do público e a tela inicial ───────────────────────────

def _material(app_module, cena):
    """Sabão líquido com 10 L em estoque na operação."""
    from app import db
    from facilities.core.models import User
    from facilities.materiais import servico as materiais
    with app_module.app.app_context():
        mat = materiais.salvar_material(None, {'nome': 'Sabão líquido', 'unidade': 'L'})
        gestor = User.query.filter(User.role == 'master').first()
        materiais.movimentar(gestor, fabrica.local(), {'material_id': str(mat.id),
                                                       'quantidade': '10'}, 'entrada')
        db.session.commit()
        return mat.id


def test_consumo_e_pedido_de_material_saem_no_nome_de_quem_opera(app_module, cena):
    from facilities.materiais.models import MovimentoEstoque, PedidoInsumo
    mat = _material(app_module, cena)
    c = _aparelho(app_module)
    joana = _assumir(c, cena, f"f{cena['joana']}")['operador']

    def mandar(caminho, **campos):
        r = c.post(f'/api/v1/campo/materiais/{caminho}',
                   data={'client_id': cena['local'], 'material_id': mat, **campos})
        assert r.status_code == 200, r.get_data(as_text=True)[:300]
        return r.get_json()

    mandar('consumo', quantidade='1', assumido_id=joana['id'])
    mandar('pedido', texto='acabando', assumido_id=joana['id'])
    bruno = _assumir(c, cena, f"f{cena['bruno']}", anterior=joana['id'])['operador']
    # O mesmo pedido, de outra pessoa, é outro pedido; e a troca sem sinal
    # também vale.
    mandar('pedido', texto='acabando', assumido_id=bruno['id'])
    mandar('consumo', quantidade='2', operador=json.dumps(
        {'local': cena['local'], 'chave': f"f{cena['joana']}", 'rota_id': cena['rota']}))
    mandar('consumo', quantidade='3')                      # ninguém escolhido

    with app_module.app.app_context():
        consumos = MovimentoEstoque.query.filter_by(tipo='consumo').order_by(MovimentoEstoque.id)
        assert [m.pessoa_nome for m in consumos] == ['Joana Prado', 'Joana Prado', 'Ana']
        assert {m.user_id for m in consumos} == {cena['ana']}
        assert [p.pessoa_nome for p in PedidoInsumo.query.order_by(PedidoInsumo.id)] \
            == ['Joana Prado', 'Bruno Lima']
    meus = fabrica.ler(c, '/api/v1/campo/materiais')['meus']
    assert [m['detalhe'].rsplit('pedido por ', 1)[1] for m in meus] == ['Bruno Lima',
                                                                         'Joana Prado']


def test_material_recusa_turno_assumido_que_nao_e_deste_aparelho(app_module, cena):
    from facilities.materiais.models import MovimentoEstoque
    mat = _material(app_module, cena)
    dela = _assumir(_aparelho(app_module), cena, f"f{cena['joana']}")['operador']
    mariana = fabrica.entrar(app_module, 'mariana.rota@trino.com')
    for valor in (dela['id'], 'x', 10 ** 30):
        r = mariana.post('/api/v1/campo/materiais/consumo',
                         data={'client_id': cena['local'], 'material_id': mat,
                               'quantidade': '1', 'assumido_id': valor})
        assert r.status_code < 500
        assert any('quem está operando' in x['texto'] for x in r.get_json()['recados'])
    with app_module.app.app_context():
        assert MovimentoEstoque.query.filter_by(tipo='consumo').count() == 0


def _avisar(app_module, cena):
    from app import db
    from facilities.cadastros.models import PontoInspecao
    from facilities.rotas import ocorrencias
    with app_module.app.app_context():
        ponto = db.session.get(PontoInspecao, cena['ponto'])
        oc = ocorrencias.abrir(ponto, 'limpeza', 'chão molhado')
        db.session.commit()
        return oc.id


def test_atendimento_do_aviso_sai_no_nome_de_quem_opera(app_module, cena):
    from app import db
    from facilities.rotas import ocorrencias
    from facilities.rotas.models import OcorrenciaPublica
    primeiro, segundo = _avisar(app_module, cena), _avisar(app_module, cena)
    c = _aparelho(app_module)
    joana = _assumir(c, cena, f"f{cena['joana']}")['operador']

    def agir(oid, acao, **corpo):
        r = c.post(f'/app/api/ocorrencias/{oid}/{acao}', json=corpo)
        assert r.status_code == 200, r.get_data(as_text=True)[:300]

    agir(primeiro, 'atender', assumido_id=joana['id'])
    bruno = _assumir(c, cena, f"f{cena['bruno']}", anterior=joana['id'])['operador']
    agir(primeiro, 'resolver', assumido_id=bruno['id'])    # o turno seguinte conclui
    agir(segundo, 'decidir', decisao='voltar', assumido_id=bruno['id'])

    with app_module.app.app_context():
        a, b = db.session.get(OcorrenciaPublica, primeiro), db.session.get(OcorrenciaPublica,
                                                                           segundo)
        assert (a.atendeu_nome, a.resolveu_nome) == ('Joana Prado', 'Bruno Lima')
        assert (b.atendeu_nome, b.decidiu_nome) == ('Bruno Lima', 'Bruno Lima')
        assert {a.atendida_por, a.resolvida_por, b.decisao_por} == {cena['ana']}
        textos = [p['texto'] for p in ocorrencias.historico(a)]
        assert textos[1:] == ['Em atendimento por Joana Prado', 'Concluído por Bruno Lima']
        # Quem pediu não vê o nome de ninguém da equipe.
        assert not any('Joana' in p['texto'] for p in ocorrencias.historico(a, com_nomes=False))
        # Em aberto, quem está com o aviso é quem o pegou — mesmo sem login.
        assert b.quem_pegou.name == 'Bruno Lima'
    # Corpo que não é um objeto não vira erro 500.
    assert c.post(f'/app/api/ocorrencias/{segundo}/atender', json=[1]).status_code < 500


def test_inicio_traz_o_turno_de_cada_rota_e_de_cada_operador(app_module, cena):
    """O cartão de quem assumiu o aparelho sai daqui: as contagens da rota
    dele e a chegada dele, não as da conta nem as de outro turno."""
    _sem_feriado_nem_fim_de_semana(app_module, cena)
    _gerar(app_module)
    c = _aparelho(app_module)
    joana = _assumir(c, cena, f"f{cena['joana']}")['operador']
    assert (joana['inicio'], joana['fim']) == ('00:00', '23:59')
    dados = fabrica.ler(c, '/api/v1/campo/inicio')
    cartao = next(x for x in dados['turno'] if x['local_id'] == cena['local'])
    da_rota = cartao['por_rota'][str(cena['rota'])]
    assert da_rota['total'] == 3 and da_rota['abertas'] == 3
    assert cartao['chegadas_operadores'] == {}
    assert cartao['url_turno'].endswith(f"/app/turno?local={cena['local']}")
    assert cartao['posto']['supervisor']['texto'] and cartao['posto']['endereco']['texto']
