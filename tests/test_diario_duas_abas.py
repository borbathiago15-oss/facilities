"""A tela do encarregado dividida em duas: Pendências e Passagem de turno.

Era uma página só empilhando DOIS trabalhos diferentes:

* resolver o que o turno passado deixou — que se faz ao CHEGAR, e ao longo
  do dia, conforme as coisas se resolvem;
* preencher a passagem — que se faz ao SAIR.

Com sete pendências abertas, responder uma pergunta do checklist custava
rolar a lista inteira. No celular a página passava de 4.000px.

A divisão segue o que o encarregado de fato faz: RECEBI de um lado,
ENTREGO do outro.

As abas são desenhadas pela tela (React: ``frontend/src/passagem/
Passagem.tsx``, com os testes dela). O que se prova aqui é o que o SERVIDOR
entrega para ela decidir (``/api/v1/passagem/turno``):

* a lista de pendências — é por ela que a tela abre em Pendências quando há
  alguma, e na passagem quando não há: o encarregado chega para saber o que
  recebeu;
* o contador da aba conta o que existe (o tamanho da lista), e fica vermelho
  quando há vencida (``vencida``): é o número que ele olha enquanto preenche
  do outro lado;
* o que se RECEBEU vem junto, na mesma leitura: o que o turno anterior
  deixou e as pendências em aberto.
"""
import json

import pytest

from tests.conftest import TEST_ADMIN_PASSWORD
from tests.fabrica import ler
from facilities import tempo
from facilities.passagem.models import DiarioConfiguracao, DiarioPendencia, DiarioTurno


@pytest.fixture()
def operacao(app_module):
    with app_module.app.app_context():
        from app import db
        cliente = app_module.Client.query.order_by(app_module.Client.id).first()
        admin = app_module.User.query.filter_by(
            email='admin@grupotrino.com.br').first()
        cfg = DiarioConfiguracao(
            client_id=cliente.id, nome='Passagem CD',
            turnos_json=json.dumps([{'nome': '1º Turno'}]),
            campos_json='[]',
            atividades_json=json.dumps([{'nome': 'Rua organizada',
                                         'codigo': 'rua'}]),
            tipos_ocorrencia_json='[]', ativo=True, created_by=admin.id)
        db.session.add(cfg)
        db.session.commit()
        return {'cid': cliente.id, 'cfg': cfg.id, 'admin': admin.id}


@pytest.fixture()
def mestre(app_module):
    c = app_module.app.test_client()
    c.post('/login', data={'email': 'admin@grupotrino.com.br',
                           'password': TEST_ADMIN_PASSWORD})
    return c


def _pendencia(app_module, operacao, titulo='Devolução 445.221', dias=0):
    from datetime import datetime, timedelta
    from app import db
    p = DiarioPendencia(client_id=operacao['cid'], titulo=titulo,
                        status='aberta', prioridade='media',
                        created_by=operacao['admin'],
                        created_at=datetime.utcnow() - timedelta(days=dias))
    db.session.add(p)
    db.session.commit()
    return p


def _abrir(mestre, operacao):
    """O que a tela da nova passagem recebe para este contrato."""
    assert mestre.get(
        f"/novo/passagem-de-turno/turno?client_id={operacao['cid']}").status_code == 200
    d = ler(mestre, f"/api/v1/passagem/turno?client_id={operacao['cid']}")
    assert d['client_id'] == operacao['cid']
    return d


# ── A aba que abre primeiro e o contador dela ────────────────────────────

def test_com_pendencia_abre_em_pendencias(app_module, mestre, operacao):
    """Ele chega ao turno para saber o que recebeu: havendo pendência, a
    lista vai preenchida (é com ela que a tela abre em Pendências)."""
    with app_module.app.app_context():
        _pendencia(app_module, operacao)
    d = _abrir(mestre, operacao)
    assert [p['titulo'] for p in d['pendencias']] == ['Devolução 445.221']


def test_sem_pendencia_abre_na_passagem(app_module, mestre, operacao):
    """Não recebeu nada: a primeira coisa a fazer é preencher — a lista vai
    vazia, e a tela abre na passagem."""
    d = _abrir(mestre, operacao)
    assert d['pendencias'] == []
    # Pendência já resolvida não volta a ser "recebida".
    with app_module.app.app_context():
        from app import db
        p = _pendencia(app_module, operacao)
        p.status = 'resolvida'
        db.session.commit()
    assert _abrir(mestre, operacao)['pendencias'] == []


def test_o_contador_da_aba_conta_o_que_existe(app_module, mestre, operacao):
    with app_module.app.app_context():
        for i in range(3):
            _pendencia(app_module, operacao, titulo=f'Pendência {i}')
    d = _abrir(mestre, operacao)
    assert len(d['pendencias']) == 3
    assert sorted(p['titulo'] for p in d['pendencias']) == [
        'Pendência 0', 'Pendência 1', 'Pendência 2']
    # Nenhuma vencida: o contador não fica vermelho.
    assert not any(p['vencida'] for p in d['pendencias'])


def test_pendencia_vencida_pinta_o_contador(app_module, mestre, operacao):
    """A aba precisa gritar mesmo com o encarregado do outro lado."""
    with app_module.app.app_context():
        _pendencia(app_module, operacao, dias=5)
    [p] = _abrir(mestre, operacao)['pendencias']
    assert p['vencida'] is True and p['dias'] == 5


def test_o_que_recebi_vem_junto_com_as_pendencias(app_module, mestre, operacao):
    """O turno anterior e as pendências são a mesma coisa: o que chegou. Vêm
    na mesma leitura, e a tela os mostra do mesmo lado (a aba Pendências)."""
    with app_module.app.app_context():
        from app import db
        _pendencia(app_module, operacao)
        t = DiarioTurno(client_id=operacao['cid'],
                        configuracao_id=operacao['cfg'],
                        data_turno=tempo.hoje(), turno='1º Turno',
                        status='encerrado', dados_json='{}',
                        observacao='Rua 3 ficou bagunçada.',
                        created_by=operacao['admin'])
        db.session.add(t)
        db.session.commit()
    d = _abrir(mestre, operacao)
    # "O turno anterior deixou": o bloco da área que a tela abre escolhida.
    [anterior] = d['anteriores']
    assert anterior['chave'] == d['anterior_inicial']
    assert anterior['turno'] == {'turno': '1º Turno',
                                 'data': tempo.hoje().strftime('%d/%m'),
                                 'observacao': 'Rua 3 ficou bagunçada.'}
    assert anterior['tem_o_que_ler'] is True
    # "Pendências em aberto".
    assert [p['titulo'] for p in d['pendencias']] == ['Devolução 445.221']
