"""As regras novas da Passagem (teste de persona, 27/12/2026).

* **Turno sem artigo.** "Tarefa para o Tarde", "do Manhã": o nome do turno é
  o que a gestão cadastrou, e a frase sai como "turno Tarde" (``turno_dito``).
* **Responsável, previsão e próximo passo** em toda pendência e tarefa da
  gestão — nunca em branco: sem responsável ou sem prazo, o motivo e o que
  fazer (``facilities/responsavel.py``).
* **Escolher responsável sem ninguém disponível**: a ação é bloqueada com o
  motivo e o que fazer, na tela e no servidor (``MSG_SEM_QUEM_ASSUMA``).
* **Data inválida não vira "hoje"**: 400 com a frase de ``tempo.DataInvalida``.
* **O recado não promete aviso que não saiu** (tarefa e chamado).
* **Arquivo de 0 KB não é gravado** (``core.anexos.exigir_conteudo``).
* **Operação de teste**: a tela dela funciona e leva o selo
  "Teste — fora dos indicadores".
* **Sem dados não é zero**; o período diz o estado real (parcial × consolidado).
"""
import io
from datetime import date, datetime, timedelta
from types import SimpleNamespace

import pytest

from facilities import de_teste, responsavel, tempo, textos
from facilities.core.anexos import ARQUIVO_VAZIO
from facilities.passagem import analitico as an
from facilities.passagem import rotas
from facilities.passagem.models import (DiarioAnexo, DiarioPendencia, DiarioTarefaTurno,
                                        DiarioTurno)
from tests.fabrica import ler
from tests.test_passagem_facilities_avisos import (  # noqa: F401 — fixtures
    _entrar, cena, mestre, pessoas)


# ── O nome do turno dentro da frase ──────────────────────────────────────

@pytest.mark.parametrize('nome, meio, inicio', [
    ('Manhã', 'turno Manhã', 'Turno Manhã'),
    ('Tarde', 'turno Tarde', 'Turno Tarde'),
    ('1º Turno', '1º Turno', '1º Turno'),          # já traz a palavra: não repete
    ('Turno A', 'Turno A', 'Turno A'),
    ('turno da noite', 'turno da noite', 'turno da noite'),
    ('  Noturno  ', 'turno Noturno', 'Turno Noturno'),   # "Noturno" não é "turno"
    ('', 'turno', 'Turno'), (None, 'turno', 'Turno'),
])
def test_turno_dito_sem_artigo_e_sem_repetir(nome, meio, inicio):
    assert rotas.turno_dito(nome) == meio
    assert rotas.turno_dito(nome, inicio_de_frase=True) == inicio


def test_passagem_ja_encerrada_diz_o_turno_sem_artigo(app_module, mestre, cena):
    corpo = {'client_id': cena['A'], 'configuracao_id': cena['cfg'],
             'data_turno': tempo.hoje().isoformat(), 'turno': 'Manhã', 'finalizar': True}
    assert mestre.post('/passagem-de-turno/api/turnos', json=corpo).status_code == 201
    r = mestre.post('/passagem-de-turno/api/turnos', json=corpo)
    assert r.status_code == 409
    erro = r.get_json()['error']
    # Modelo + turno pela regra única de nomes, e "turno Manhã" (não "do Manhã").
    assert erro.startswith('A passagem Manutenção predial — rotina do turno · turno Manhã, de '
                           + tempo.hoje().strftime('%d/%m/%Y') + ', já foi encerrada.')
    assert 'do Manhã' not in erro


# ── A tarefa da gestão: recado honesto e acompanhamento ──────────────────

def test_mensagem_da_tarefa_diz_quantos_foram_avisados():
    hoje = date(2026, 12, 27)
    assert rotas.mensagem_da_tarefa('Tarde', hoje, 1, hoje=hoje) == (
        'Tarefa enviada para o turno Tarde de hoje. 1 pessoa da equipe foi avisada.')
    assert rotas.mensagem_da_tarefa('1º Turno', hoje + timedelta(days=1), 3, hoje=hoje) == (
        'Tarefa enviada para o 1º Turno de amanhã. 3 pessoas da equipe foram avisadas.')
    # Ninguém para avisar: a tela diz isso, e o que fazer.
    sem = rotas.mensagem_da_tarefa('Tarde', hoje, 0, hoje=hoje)
    assert sem.startswith('Tarefa enviada para o turno Tarde de hoje. Ninguém foi avisado: ')
    assert 'Avise o turno por telefone ou mensagem' in sem and 'foram avisadas' not in sem
    # Dia que já passou: o aviso vem junto (só "ontem" quando É ontem).
    passado = rotas.mensagem_da_tarefa('Tarde', hoje - timedelta(days=1), 2, hoje=hoje)
    assert passado.startswith('Tarefa enviada para o turno Tarde de ontem. ')
    assert passado.endswith('Atenção: esse dia já passou — a tarefa só será vista se a '
                            'passagem desse turno ainda for lançada.')
    antigo = rotas.mensagem_da_tarefa('Tarde', date(2026, 12, 1), 2, hoje=hoje)
    assert 'de 01/12/2026. ' in antigo and 'hoje' not in antigo


def _tarefa(cliente_http, cena, **mais):
    corpo = {'client_id': cena['A'], 'configuracao_id': cena['cfg'],
             'data_turno': tempo.hoje().isoformat(), 'turno': 'Tarde',
             'titulo': 'Conferir a bomba da caixa d’água'}
    corpo.update(mais)
    return cliente_http.post('/passagem-de-turno/api/tarefas-turno', json=corpo)


def test_tarefa_sem_equipe_nao_promete_aviso(app_module, mestre, cena):
    r = _tarefa(mestre, cena)
    assert r.status_code == 201
    corpo = r.get_json()
    assert corpo['avisados'] == 0
    assert 'Ninguém foi avisado' in corpo['mensagem']


def test_data_da_tarefa_invalida_e_recusada_e_nao_vira_hoje(app_module, mestre, cena):
    r = _tarefa(mestre, cena, data_turno='31/02/2026')
    assert r.status_code == 400
    assert r.get_json()['error'].startswith('A data do turno “31/02/2026” não é uma data válida.')
    r = _tarefa(mestre, cena, data_turno='')
    assert r.status_code == 400
    assert r.get_json()['error'] == 'Informe a data do turno: escolha o dia no calendário.'
    with app_module.app.app_context():
        assert DiarioTarefaTurno.query.count() == 0
    # Na leitura: sem data, nada a listar; data inválida, 400 com o motivo.
    base = (f'/passagem-de-turno/api/tarefas-turno?client_id={cena["A"]}'
            f'&configuracao_id={cena["cfg"]}&turno=Tarde')
    assert ler(mestre, base) == {'tarefas': []}
    assert ler(mestre, base + '&data_turno=') == {'tarefas': []}
    erro = ler(mestre, base + '&data_turno=2026-02-31', 400)['error']
    assert erro.startswith('A data do turno “2026-02-31” não é uma data válida.')


def test_a_tarefa_por_responder_traz_responsavel_previsao_e_proximo_passo(
        app_module, mestre, cena, pessoas):
    assert _tarefa(mestre, cena).status_code == 201
    base = (f'/passagem-de-turno/api/tarefas-turno?client_id={cena["A"]}'
            f'&configuracao_id={cena["cfg"]}&turno=Tarde'
            f'&data_turno={tempo.hoje().isoformat()}')
    [t] = ler(mestre, base)['tarefas']
    acomp = t['acompanhamento']
    # Sem ninguém na rota nem encarregado: "Não atribuído", com motivo e ação.
    assert acomp['responsavel']['atribuido'] is False
    assert acomp['responsavel']['rotulo'] == responsavel.NAO_ATRIBUIDO
    assert acomp['responsavel']['motivo'] and acomp['responsavel']['acao']
    assert acomp['proximo_passo'].startswith('Atribuir um responsável: ')
    assert acomp['previsao']['tem'] is True
    assert acomp['previsao']['texto'] == 'até o encerramento do turno Tarde de hoje'
    # Com o encarregado ligado à operação, é ele (a regra do dono).
    pessoas('Encarregada de A', 'encarregado', [cena['A']])
    [t] = ler(mestre, base)['tarefas']
    acomp = t['acompanhamento']
    assert acomp['responsavel']['atribuido'] is True
    assert acomp['responsavel']['nome'] == 'Encarregada de A'
    assert acomp['proximo_passo'] == rotas.PROXIMO_PASSO_DA_TAREFA
    # Respondida, deixa de ser cobrança: sem acompanhamento.
    enc = _entrar(app_module, pessoas('Outra encarregada', 'encarregado', [cena['A']]))
    r = enc.post(f'/passagem-de-turno/api/tarefas-turno/{t["id"]}/responder',
                 json={'resposta': 'sim'})
    assert r.status_code == 200
    [t] = ler(mestre, base)['tarefas']
    assert t['acompanhamento'] is None


# ── A pendência da gestão: responsável, prazo e o que a tela diz ─────────

def _pendencia(cliente_http, cena, **mais):
    corpo = {'client_id': cena['A'], 'titulo': 'Trocar a lâmpada da garagem'}
    corpo.update(mais)
    return cliente_http.post('/passagem-de-turno/api/pendencias', json=corpo)


def test_pendencia_sem_responsavel_e_sem_prazo_diz_o_motivo_e_o_que_fazer(mestre, cena):
    r = _pendencia(mestre, cena)
    assert r.status_code == 201
    corpo = r.get_json()
    acomp = corpo['acompanhamento']
    assert acomp['responsavel']['atribuido'] is False
    assert acomp['responsavel']['rotulo'] == responsavel.NAO_ATRIBUIDO
    assert acomp['previsao'] == {
        'quando': None, 'texto': responsavel.SEM_PREVISAO, 'tem': False, 'vencida': False,
        'motivo': an.MOTIVO_SEM_PRAZO, 'acao': an.ACAO_SEM_PRAZO}
    assert corpo['mensagem'].startswith('Pendência registrada. Sem responsável: ')
    assert f'Sem prazo: {an.MOTIVO_SEM_PRAZO}. {an.ACAO_SEM_PRAZO}' in corpo['mensagem']


def test_pendencia_com_responsavel_e_prazo_diz_quem_e_ate_quando(mestre, cena, pessoas):
    tec = pessoas('Técnico de A', 'tecnico', [cena['A']])
    r = _pendencia(mestre, cena, assigned_to=tec, due_date=tempo.hoje().isoformat())
    assert r.status_code == 201
    corpo = r.get_json()
    assert corpo['acompanhamento']['responsavel']['nome'] == 'Técnico de A'
    assert corpo['acompanhamento']['responsavel']['atribuido'] is True
    assert corpo['acompanhamento']['previsao']['texto'] == 'até hoje'
    assert corpo['acompanhamento']['previsao']['vencida'] is False
    assert corpo['acompanhamento']['proximo_passo'] == an.PROXIMO_PASSO_DA_PENDENCIA
    assert corpo['mensagem'] == ('Pendência registrada. Responsável: Técnico de A. '
                                 'Prazo: até hoje.')


def test_prazo_invalido_ou_passado_e_recusado_com_o_motivo(app_module, mestre, cena):
    r = _pendencia(mestre, cena, due_date='31/02/2026')
    assert r.status_code == 400
    assert r.get_json()['error'].startswith('O prazo “31/02/2026” não é uma data válida.')
    ontem = tempo.hoje() - timedelta(days=1)
    r = _pendencia(mestre, cena, due_date=ontem.isoformat())
    assert r.status_code == 400
    assert r.get_json()['error'] == (f'O prazo ({ontem:%d/%m/%Y}) já passou. '
                                     'Escolha hoje ou uma data à frente.')
    with app_module.app.app_context():
        assert DiarioPendencia.query.count() == 0


def test_escolher_responsavel_sem_ninguem_disponivel_e_bloqueado_com_motivo(
        app_module, mestre, cena, pessoas):
    """A tela recebe a lista de quem pode assumir; vazia, mostra o motivo e o
    que fazer no lugar do seletor — e o servidor recusa com a MESMA frase."""
    url = f'/api/v1/passagem/painel?client_id={cena["A"]}'
    tela = ler(mestre, url)
    assert tela['pessoas'] == []
    assert tela['sem_quem_assuma'] == rotas.MSG_SEM_QUEM_ASSUMA
    assert 'Ligue alguém à operação em Pessoas e acessos' in rotas.MSG_SEM_QUEM_ASSUMA
    r = _pendencia(mestre, cena, assigned_to=999999)
    assert r.status_code == 400 and r.get_json()['error'] == rotas.MSG_SEM_QUEM_ASSUMA
    # Quem não trabalha na operação, quem está desativado e quem só lê não entram.
    pessoas('Técnico de B', 'tecnico', [cena['B']])
    pessoas('Técnico desligado', 'tecnico', [cena['A']], ativo=False)
    pessoas('Diretora', 'visualizador', [cena['A']])
    assert ler(mestre, url)['pessoas'] == []
    # Com gente ativa na operação, a lista vem por nome (sem olhar acento).
    zeca = pessoas('Zeca Técnico', 'tecnico', [cena['A']])
    ana = pessoas('Ágata Encarregada', 'encarregado', [cena['A']])
    assert [(p['id'], p['nome']) for p in ler(mestre, url)['pessoas']] == [
        (ana, 'Ágata Encarregada'), (zeca, 'Zeca Técnico')]
    with app_module.app.app_context():
        assert [p['id'] for p in rotas.pessoas_para_pendencia(cena['A'])] == [ana, zeca]


def test_as_criticas_do_painel_e_a_fila_do_piso_trazem_o_acompanhamento(
        app_module, mestre, cena, pessoas):
    tec = pessoas('Técnico de A', 'tecnico', [cena['A']])
    amanha = tempo.hoje() + timedelta(days=1)
    com = _pendencia(mestre, cena, titulo='Com dono', prioridade='alta', assigned_to=tec,
                     due_date=amanha.isoformat()).get_json()['id']
    sem = _pendencia(mestre, cena, titulo='Sem dono', prioridade='alta').get_json()['id']
    criticas = {x['id']: x for x in
                ler(mestre, f'/api/v1/passagem/painel?client_id={cena["A"]}')['dados']['criticas']}
    assert criticas[com]['acompanhamento']['responsavel']['nome'] == 'Técnico de A'
    assert criticas[com]['acompanhamento']['previsao']['texto'] == 'até amanhã'
    assert criticas[com]['acompanhamento']['proximo_passo'] == an.PROXIMO_PASSO_DA_PENDENCIA
    # Sem pessoa gravada vale a regra do dono (quem está na rota ou o
    # encarregado); o técnico não é encarregado, então fica "Não atribuído".
    quem = criticas[sem]['acompanhamento']['responsavel']
    assert quem['atribuido'] is False and quem['motivo'] and quem['acao']
    assert criticas[sem]['acompanhamento']['previsao']['tem'] is False
    assert criticas[sem]['acompanhamento']['previsao']['motivo'] == an.MOTIVO_SEM_PRAZO
    assert criticas[sem]['acompanhamento']['proximo_passo'].startswith('Atribuir um responsável: ')
    # A tela de quem lança mostra o mesmo, pendência a pendência.
    piso = {p['id']: p for p in
            ler(mestre, f'/api/v1/passagem/turno?client_id={cena["A"]}')['pendencias']}
    assert piso[com]['acompanhamento'] == criticas[com]['acompanhamento']
    assert piso[sem]['acompanhamento']['responsavel']['atribuido'] is False


def test_prazo_vencido_aparece_como_vencido(app_module, mestre, cena, pessoas):
    with app_module.app.app_context():
        p = DiarioPendencia(client_id=cena['A'], titulo='Antiga', status='aberta',
                            prioridade='alta', due_date=date(2026, 1, 5),
                            created_by=cena['admin'])
        app_module.db.session.add(p)
        app_module.db.session.commit()
        acomp = an.acompanhamentos_das_pendencias([p])[p.id]
    assert acomp['previsao']['vencida'] is True
    assert acomp['previsao']['texto'] == 'até 05/01/2026'      # nunca "hoje"


# ── O chamado aberto pela Passagem ───────────────────────────────────────

def _chamado(**campos):
    base = dict(numero='OS-7', status_rotulo='Aberto', sem_responsavel=True,
                fila_rotulo='Manutenção', responsavel=None, responsavel_id=None,
                atribuicao=SimpleNamespace(regra=None, motivo='não há ninguém na rota'),
                avisados_na_abertura=set(), autor_cuida_do_local=False,
                administradores_alertados=None)
    base.update(campos)
    return SimpleNamespace(**base)


def test_recado_do_chamado_so_diz_que_avisou_quando_avisou():
    # Não atribuído e ninguém avisado: diz as duas coisas, e o que fazer.
    texto, tom = rotas.recado_do_chamado(_chamado(), True)
    assert tom == 'warning'
    assert texto.startswith('Chamado OS-7 aberto. ATENÇÃO: ele não foi atribuído — está na '
                            'fila Manutenção. Motivo: não há ninguém na rota.')
    assert 'Ninguém foi avisado' in texto and 'foi avisada' not in texto
    # Não atribuído, gestão avisada.
    texto, tom = rotas.recado_do_chamado(_chamado(avisados_na_abertura={4}), True)
    assert tom == 'warning' and texto.endswith('A gestão da operação foi avisada para atribuir.')
    # Não atribuído e quem abriu é a única gestão: não finge que avisou outro.
    texto, _ = rotas.recado_do_chamado(_chamado(autor_cuida_do_local=True), True)
    assert 'Ninguém mais foi avisado: você é a única pessoa da gestão' in texto
    # O administrador alertado entra na frase quando o alerta saiu.
    texto, _ = rotas.recado_do_chamado(_chamado(administradores_alertados=[1]), True)
    assert texto.endswith('O administrador recebeu um aviso de que este chamado ficou sem '
                          'destinatário.')
    # Atribuído pela regra: com quem ficou e por quê.
    dono = SimpleNamespace(name='Rui Técnico')
    atribuido = _chamado(sem_responsavel=False, responsavel=dono, responsavel_id=9,
                         atribuicao=SimpleNamespace(regra='está na rota de hoje', motivo=None),
                         avisados_na_abertura={9, 4})
    texto, tom = rotas.recado_do_chamado(atribuido, True)
    assert (texto, tom) == ('Chamado OS-7 aberto. Responsável: Rui Técnico (está na rota de '
                            'hoje). A gestão da operação foi avisada.', 'success')
    # Só o próprio responsável foi avisado: a gestão NÃO foi.
    atribuido.avisados_na_abertura = {9}
    texto, _ = rotas.recado_do_chamado(atribuido, True)
    assert 'Ninguém da gestão foi avisado' in texto and 'foi avisada.' not in texto
    # A ocorrência que já tinha chamado.
    texto, tom = rotas.recado_do_chamado(_chamado(sem_responsavel=False), False)
    assert (texto, tom) == ('Esta ocorrência já tinha o chamado OS-7 (Aberto).', 'success')
    texto, tom = rotas.recado_do_chamado(_chamado(), False)
    assert tom == 'warning' and 'não está atribuído — está na fila Manutenção' in texto


def test_acompanhamento_do_chamado_so_para_o_que_esta_em_aberto(app_module, cena):
    prazo = datetime.utcnow() + timedelta(hours=3)
    ch = SimpleNamespace(em_aberto=True, numero='OS-7', status_rotulo='Em atendimento',
                         motivo_espera='', responsavel=None, client_id=cena['A'], prazo=prazo)
    with app_module.app.app_context():
        acomp = rotas.acompanhamento_do_chamado(ch)
        assert acomp['previsao']['tem'] is True and acomp['previsao']['vencida'] is False
        assert acomp['responsavel']['atribuido'] is False
        assert acomp['proximo_passo'].startswith('Atribuir um responsável: ')
        ch.em_aberto = False
        assert rotas.acompanhamento_do_chamado(ch) is None
        assert rotas.acompanhamento_do_chamado(None) is None


# ── Anexo vazio ──────────────────────────────────────────────────────────

def test_arquivo_de_zero_kb_nao_e_gravado(app_module, mestre, cena):
    r = mestre.post('/passagem-de-turno/api/turnos', json={
        'client_id': cena['A'], 'configuracao_id': cena['cfg'],
        'data_turno': tempo.hoje().isoformat(), 'turno': 'Manhã', 'finalizar': False})
    assert r.status_code == 201
    turno_id = r.get_json()['id']
    r = mestre.post(f'/passagem-de-turno/api/turnos/{turno_id}/anexos',
                    data={'atividade': 'rondas', 'arquivo': (io.BytesIO(b''), 'foto.png')},
                    content_type='multipart/form-data')
    assert r.status_code == 400
    assert r.get_json() == {'error': ARQUIVO_VAZIO}
    with app_module.app.app_context():
        assert DiarioAnexo.query.count() == 0


# ── Operação de teste: a tela dela funciona, com o selo ──────────────────

def test_operacao_de_teste_leva_o_selo_e_a_real_nao(app_module, mestre, cena):
    hoje = tempo.hoje()

    def selos():
        q = f'?client_id={cena["A"]}'
        return [ler(mestre, '/api/v1/passagem/painel' + q)['selo_de_teste'],
                ler(mestre, '/api/v1/passagem/turno' + q)['selo_de_teste'],
                ler(mestre, '/api/v1/passagem/configuracao' + q)['selo_de_teste'],
                ler(mestre, f'/api/v1/passagem/relatorio-mensal{q}&mes={hoje.month}'
                            f'&ano={hoje.year}')['selo_de_teste']]

    assert selos() == [None, None, None, None]
    with app_module.app.app_context():
        op = app_module.db.session.get(app_module.Client, cena['A'])
        nome_real = op.name
        op.name = '[ESTRESSE-4] Nu Varejo'
        app_module.db.session.commit()
    try:
        # A tela da própria operação continua abrindo — só avisa.
        assert selos() == [de_teste.ROTULO] * 4
        # E o PDF dela sai, com o selo na capa (o documento é dela).
        r = mestre.get(f'/passagem-de-turno/relatorio-mensal?client_id={cena["A"]}'
                       f'&mes={hoje.month}&ano={hoje.year}&format=pdf')
        assert r.status_code == 200 and r.data[:4] == b'%PDF'
    finally:
        with app_module.app.app_context():
            app_module.db.session.get(app_module.Client, cena['A']).name = nome_real
            app_module.db.session.commit()


# ── Números sem base e o estado real do período ──────────────────────────

def test_percentual_sem_base_e_sem_dados_e_zero_medido_e_zero():
    assert an.pct_ou_sem_dados(None) == textos.SEM_DADOS == 'Sem dados'
    assert an.pct_ou_sem_dados(0.0) == '0,0%'
    assert an.pct_ou_sem_dados(93.46) == '93,5%'


@pytest.mark.parametrize('dias, desde, frase', [
    (0, 'hoje', 'desde hoje'),
    (0, 'ontem', 'desde ontem'),          # menos de 24 h, mas nasceu ontem
    (1, 'ontem', 'há 1 dia (desde ontem)'),
    (12, '15/12/2026', 'há 12 dias (desde 15/12/2026)'),
    (3, None, 'há 3 dias'),
    (0, None, 'desde hoje'),
])
def test_parada_dita_so_fala_hoje_quando_e_hoje(dias, desde, frase):
    assert an.parada_dita(dias, desde) == frase


def test_o_fechamento_do_mes_diz_o_estado_real_do_periodo(app_module, mestre, cena):
    hoje = tempo.hoje()
    with app_module.app.app_context():
        aberto = an.fechamento_mensal(cena['A'], hoje.year, hoje.month)
        passado = hoje.replace(day=1) - timedelta(days=1)
        fechado = an.fechamento_mensal(cena['A'], passado.year, passado.month)
    # Mês em curso: em aberto, parcial até hoje — nunca "consolidado".
    assert aberto['fechado'] is False
    assert aberto['textos']['scorecard_titulo'] == f'Scorecard parcial do mês (até {hoje:%d/%m})'
    assert aberto['textos']['estado'] == f'Mês em aberto: parcial até {hoje:%d/%m}'
    # Mês que já acabou: fechado, consolidado.
    assert fechado['fechado'] is True
    assert fechado['textos']['scorecard_titulo'] == 'Scorecard consolidado do mês'
    assert fechado['textos']['estado'] == 'Mês fechado'
    # Sem turno nem pendência: "Sem dados" e o porquê — nunca "0 de 0" nem 0%.
    t = fechado['textos']
    assert t['aderencia_valor'] == t['pendencias_valor'] == t['ocorrencias_valor'] == 'Sem dados'
    assert t['aderencia_nota'].startswith('Nenhuma atividade obrigatória exigida no período')
    assert t['pendencias_nota'] == 'Nenhuma pendência aberta no mês: nada a medir'
    assert t['ocorrencias_nota'] == 'Nenhum turno encerrado na competência: nada a medir'
    assert not any('0 de 0' in v for v in t.values())
    # A tela recebe as mesmas frases (as do PDF).
    tela = ler(mestre, f'/api/v1/passagem/relatorio-mensal?client_id={cena["A"]}'
                       f'&mes={passado.month}&ano={passado.year}')['rel']
    assert tela['fechado'] is True and tela['textos'] == t


def test_textos_do_fechamento_contam_no_numero_certo():
    rel = {'fechado': True, 'em_andamento': False, 'fim_apurado': date(2026, 11, 30),
           'aderencia': {'pct': 50.0, 'cumpridas': 1, 'exigidas': 2, 'meta': 95.0},
           'pendencias': {'pct': 100.0, 'resolvidas': 1, 'abertas': 1},
           'ocorrencias': {'total': 0, 'pareto': []}, 'turnos': {'total': 2}}
    t = an.textos_do_fechamento(rel)
    assert t['aderencia_valor'] == '50,0%'
    assert t['aderencia_nota'] == '1 de 2 atividades obrigatórias · meta 95%'
    assert t['pendencias_nota'] == '1 resolvida de 1 aberta no mês'
    # Houve turno e nenhuma ocorrência: o zero foi MEDIDO, e aparece.
    assert (t['ocorrencias_valor'], t['ocorrencias_nota']) == ('0', 'Nenhum desvio registrado')
    rel['aderencia'] = {'pct': 100.0, 'cumpridas': 1, 'exigidas': 1, 'meta': 95.0}
    rel['pendencias'] = {'pct': 33.3, 'resolvidas': 2, 'abertas': 6}
    t = an.textos_do_fechamento(rel)
    assert t['aderencia_nota'] == '1 de 1 atividade obrigatória · meta 95%'
    assert t['pendencias_nota'] == '2 resolvidas de 6 abertas no mês'


def test_a_pendencia_em_aberto_do_relatorio_diz_desde_quando_e_com_quem(
        app_module, mestre, cena, pessoas):
    tec = pessoas('Técnico de A', 'tecnico', [cena['A']])
    hoje = tempo.hoje()
    with app_module.app.app_context():
        velha = DiarioPendencia(client_id=cena['A'], titulo='Portão emperrado', status='aberta',
                                prioridade='alta', created_by=cena['admin'], assigned_to=tec,
                                created_at=datetime.utcnow() - timedelta(days=5, hours=1))
        nova = DiarioPendencia(client_id=cena['A'], titulo='Lâmpada queimada', status='aberta',
                               prioridade='media', created_by=cena['admin'])
        app_module.db.session.add_all([velha, nova])
        app_module.db.session.commit()
    rel = ler(mestre, f'/api/v1/passagem/relatorio-mensal?client_id={cena["A"]}'
                      f'&mes={hoje.month}&ano={hoje.year}')['rel']
    linhas = {x['titulo']: x for x in rel['pendencias']['lista_em_aberto']}
    velha, nova = linhas['Portão emperrado'], linhas['Lâmpada queimada']
    assert velha['dias'] == 5
    assert velha['parada'].startswith('há 5 dias (desde ') and 'hoje' not in velha['parada']
    assert velha['acompanhamento']['responsavel']['nome'] == 'Técnico de A'
    # A de agora há pouco: "desde hoje" — porque o dia É hoje.
    assert (nova['dias'], nova['desde'], nova['parada']) == (0, 'hoje', 'desde hoje')
    assert nova['aberta_em'] == hoje.strftime('%d/%m/%Y')
    assert nova['acompanhamento']['previsao']['tem'] is False
    assert nova['acompanhamento']['proximo_passo']


# ── O "onde" da passagem, sem repetir nome ───────────────────────────────

def test_a_leitura_da_passagem_traz_o_onde_sem_repetir(app_module, mestre, cena):
    from facilities.passagem.models import DiarioArea, DiarioConfiguracao
    with app_module.app.app_context():
        area = DiarioArea(client_id=cena['A'], nome='Manutenção predial', ativo=True,
                          created_by=cena['admin'])
        app_module.db.session.add(area)
        app_module.db.session.flush()
        app_module.db.session.get(DiarioConfiguracao, cena['cfg']).area_id = area.id
        app_module.db.session.commit()
        operacao = app_module.db.session.get(app_module.Client, cena['A']).name
    r = mestre.post('/passagem-de-turno/api/turnos', json={
        'client_id': cena['A'], 'configuracao_id': cena['cfg'],
        'data_turno': tempo.hoje().isoformat(), 'turno': 'Manhã', 'finalizar': True})
    assert r.status_code == 201
    tela = ler(mestre, f'/api/v1/passagem/turno/{r.get_json()["id"]}')
    # Área "Manutenção predial" + modelo "Manutenção predial — rotina do
    # turno": o nome da área sai UMA vez (regra única de ``nomes.juntar``).
    assert tela['onde'] == f'{operacao} · Manutenção predial — rotina do turno'
    assert tela['onde'].count('Manutenção predial') == 1
    with app_module.app.app_context():
        assert DiarioTurno.query.count() == 1
