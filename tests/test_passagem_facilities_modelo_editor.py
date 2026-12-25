"""O editor do modelo de passagem: salvar sem mexer em nada devolve o modelo IGUAL.

O defeito, como apareceu no celular: o administrador criou os modelos
prontos, abriu o de Manutenção em Configurar e tocou em "Salvar modelo" sem
mudar nada. A pergunta "Situação geral do turno" — uma ESCOLHA com o
semáforo 🟢 Normal / 🟡 Atenção / 🔴 Crítico — voltou como Sim/Não
obrigatória, sem as opções. O editor não oferecia o tipo "escolha" (o
seletor ficava em branco), não mandava as opções, e o servidor lia o tipo
vazio como Sim/Não. Daí em diante o encarregado via uma chave "Concluído"
no lugar do semáforo, e a pergunta passava a pesar na aderência.

O que se prova:

* o corpo que o editor manda (``salvar`` em frontend/src/passagem/
  Configuracao.tsx, com as perguntas de ``perguntasParaSalvar``), com o
  modelo pronto aberto e nada mudado, devolve tipo, opções, obrigatoriedade
  e código de toda pergunta — e o resto do modelo;
* o editor oferece todo tipo que os modelos prontos usam — a lista dele é a
  mesma do servidor;
* o corpo da tela ANTIGA (tipo vazio, sem opções — ainda guardada no
  navegador de alguém) não estraga mais a pergunta que já existia;
* pergunta NOVA com tipo inválido é recusada, em vez de virar Sim/Não.

O editor é a tela de React: o que é só dela (as opções e o código que a
linha manda, os exemplos, o recado "Modelo salvo" depois de salvar) é
conferido lá (vitest, ``frontend/src/passagem``).
"""
import json
import os
import re

import pytest

from facilities.passagem.models import DiarioConfiguracao
from facilities.passagem.modelos_prontos import MODELOS, SEMAFORO
from tests.fabrica import ler

RAIZ = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


def _tipos_do_editor():
    """Os tipos que o editor oferece no seletor: a lista ``TIPOS`` da tela
    (``frontend/src/passagem/gestao.ts``)."""
    with open(os.path.join(RAIZ, 'frontend', 'src', 'passagem', 'gestao.ts'),
              encoding='utf-8') as f:
        ts = f.read()
    m = re.search(r'export const TIPOS\b[^=]*=\s*\[(.*?)\];', ts, re.S)
    assert m, 'lista TIPOS não encontrada no editor'
    return set(re.findall(r"\['([a-z_]+)'", m.group(1)))


@pytest.fixture()
def contrato(app_module, auth_client):
    """Um contrato com os três modelos prontos criados pelo formulário."""
    with app_module.app.app_context():
        cid = app_module.Client.query.order_by(app_module.Client.id).first().id
    r = auth_client.post('/passagem-de-turno/modelos-prontos',
                         data={'client_id': cid, 'servico': list(MODELOS)})
    assert r.status_code == 302
    return cid


def _configs_da_tela(c, cid):
    """O que o editor recebe: os modelos do contrato (``configs``)."""
    assert c.get(f'/novo/passagem-de-turno/configuracao?client_id={cid}').status_code == 200
    d = ler(c, f'/api/v1/passagem/configuracao?client_id={cid}')
    assert d['client_id'] == cid
    return d['configs']


def _nome(item):
    return item['nome'] if isinstance(item, dict) else item


def _corpo_do_editor(m):
    """O corpo que o editor monta com o modelo ``m`` aberto e nada mudado.

    Linha a linha, como a tela (``salvar`` e ``perguntasParaSalvar``): cada
    pergunta leva nome, o código que a linha guardou, o tipo do seletor, a
    obrigatoriedade e — na escolha — as opções da caixa, uma por linha.
    """
    perguntas = []
    for x in m['perguntas']:
        p = {'nome': x['nome'], 'codigo': x['codigo'], 'tipo': x['tipo'],
             'obrigatorio': x['obrigatorio']}
        if x['tipo'] == 'escolha':
            p['opcoes'] = [o.strip() for o in '\n'.join(x['opcoes']).split('\n') if o.strip()]
        perguntas.append(p)
    return {'client_id': m['client_id'], 'nome': m['nome'], 'area_id': m['area_id'],
            'descricao': m['descricao'], 'ativo': m['ativo'],
            'turnos': [{'nome': _nome(t)} for t in m['turnos']],
            'perguntas': perguntas,
            'tipos_ocorrencia': [{'nome': _nome(t)} for t in m['tipos_ocorrencia']]}


def _retrato(cfg):
    """Tudo o que o modelo guarda e a tela do encarregado lê."""
    return {'nome': cfg.nome, 'area_id': cfg.area_id, 'descricao': cfg.descricao,
            'ativo': cfg.ativo, 'turnos': json.loads(cfg.turnos_json),
            'atividades': json.loads(cfg.atividades_json),
            'campos': json.loads(cfg.campos_json),
            'tipos_ocorrencia': json.loads(cfg.tipos_ocorrencia_json)}


def _situacao_geral(cfg):
    campos = json.loads(cfg.campos_json)
    return next((c for c in campos if c['nome'] == 'Situação geral do turno'), None)


# ── Salvar sem mudar nada ────────────────────────────────────────────────

def test_salvar_modelo_pronto_sem_mudar_nada_devolve_o_mesmo_modelo(
        app_module, auth_client, contrato):
    modelos = _configs_da_tela(auth_client, contrato)
    assert len(modelos) == len(MODELOS)
    with app_module.app.app_context():
        antes = {c.id: _retrato(c) for c in
                 DiarioConfiguracao.query.filter_by(client_id=contrato)}

    for m in modelos:
        r = auth_client.put(f'/passagem-de-turno/api/configuracoes/{m["id"]}',
                            json=_corpo_do_editor(m))
        assert r.status_code == 200, r.get_data(as_text=True)

    with app_module.app.app_context():
        for cfg in DiarioConfiguracao.query.filter_by(client_id=contrato):
            assert _retrato(cfg) == antes[cfg.id], cfg.nome
            # O semáforo continua semáforo: escolha, obrigatória, com as três
            # opções — e FORA da rotina que conta na aderência.
            semaforo = _situacao_geral(cfg)
            assert semaforo is not None, cfg.nome
            assert semaforo['tipo'] == 'escolha'
            assert semaforo['opcoes'] == SEMAFORO
            assert semaforo['obrigatorio'] is True
            assert 'Situação geral do turno' not in [
                a['nome'] for a in json.loads(cfg.atividades_json)]


def test_o_editor_oferece_todo_tipo_que_os_modelos_prontos_usam(auth_client, contrato):
    """O seletor de tipo em branco era a raiz do defeito."""
    oferecidos = _tipos_do_editor()
    usados = {p['tipo'] for modelo in MODELOS.values() for p in modelo['perguntas']}
    assert usados <= oferecidos
    from facilities.passagem.rotas import TIPOS_DE_PERGUNTA
    assert oferecidos == set(TIPOS_DE_PERGUNTA)
    # E é com esses tipos que os modelos prontos chegam ao editor.
    chegam = {p['tipo'] for m in _configs_da_tela(auth_client, contrato)
              for p in m['perguntas']}
    assert chegam == usados


def test_o_corpo_da_tela_antiga_nao_estraga_a_escolha(app_module, auth_client, contrato):
    """A tela antiga mandava ``tipo: ''`` e nenhuma opção para o semáforo.

    Quem ainda tiver o JS velho no navegador não pode transformar a
    pergunta em Sim/Não: a pergunta que já existe guarda tipo e opções.
    """
    with app_module.app.app_context():
        cfg = DiarioConfiguracao.query.filter_by(
            client_id=contrato, nome=MODELOS['manutencao']['nome']).one()
        cfg_id = cfg.id
        from facilities.passagem.rotas import _config_payload
        m = _config_payload(cfg)
    corpo = _corpo_do_editor(m)
    for p in corpo['perguntas']:
        if p['tipo'] == 'escolha':
            p['tipo'] = ''
            p.pop('opcoes')
    r = auth_client.put(f'/passagem-de-turno/api/configuracoes/{cfg_id}', json=corpo)
    assert r.status_code == 200
    with app_module.app.app_context():
        semaforo = _situacao_geral(DiarioConfiguracao.query.get(cfg_id))
    assert semaforo is not None
    assert (semaforo['tipo'], semaforo['opcoes']) == ('escolha', SEMAFORO)


def test_pergunta_nova_com_tipo_invalido_e_recusada(app_module, auth_client, contrato):
    with app_module.app.app_context():
        cfg = DiarioConfiguracao.query.filter_by(
            client_id=contrato, nome=MODELOS['limpeza']['nome']).one()
        cfg_id, antes = cfg.id, _retrato(cfg)
    for tipo in ('', 'semaforo'):
        r = auth_client.put(f'/passagem-de-turno/api/configuracoes/{cfg_id}', json={
            'perguntas': [{'nome': 'Pergunta nova', 'codigo': 'pergunta_nova',
                           'tipo': tipo, 'obrigatorio': True}]})
        assert r.status_code == 400
        assert r.is_json and 'tipo de resposta' in r.get_json()['error']
    r = auth_client.post('/passagem-de-turno/api/configuracoes', json={
        'client_id': contrato, 'nome': 'Modelo com tipo errado',
        'perguntas': [{'nome': 'X', 'tipo': 'semaforo'}]})
    assert r.status_code == 400
    with app_module.app.app_context():
        # Nada mudou: nem o modelo existente, nem um modelo novo pela metade.
        assert _retrato(DiarioConfiguracao.query.get(cfg_id)) == antes
        assert DiarioConfiguracao.query.filter_by(
            nome='Modelo com tipo errado').count() == 0


def test_pergunta_sem_a_chave_tipo_continua_sendo_sim_nao(auth_client, contrato):
    """O formato antigo — quem nunca mandou tipo — segue valendo."""
    r = auth_client.post('/passagem-de-turno/api/configuracoes', json={
        'client_id': contrato, 'nome': 'Formato antigo',
        'perguntas': [{'nome': 'Portaria aberta no horário', 'obrigatorio': True}]})
    assert r.status_code == 201
    assert r.get_json()['perguntas'][0]['tipo'] == 'sim_nao'
