"""A rotina dos locais nas telas (React, Fase 3b; as páginas antigas saíram na
Fase 6b.2): o início e o local, a biblioteca e as rotas prontas, o checklist
(perguntas, POP/FIT), a rota (atividades, escala, turno), a planilha do
cliente, os feriados, o dia e a execução.

* sem login, 401 em JSON; as páginas pedem login;
* os dados de cada tela (as funções ``contexto_*``), em JSON;
* a porta, perfil a perfil: a mesma na página e na API; o endereço antigo só
  leva à tela, e os envios antigos saíram;
* os envios (as ações ``acao_*``): o estado no banco, o recado, a recusa e o
  endereço de volta, já na tela;
* quem é de outro local não vê nem altera nada de A (e a varredura de
  isolamento cobre cada rota com id).
"""
import io
import re
from datetime import date, datetime, timedelta

import pytest

from facilities import tempo
from tests import fabrica
from tests.conftest import CONTRATOS_SEMEADOS
from tests.fabrica import enviar, frases, ler
from tests.test_rotas_servico import Arquivo

LOCAL_A, LOCAL_B = CONTRATOS_SEMEADOS[0], CONTRATOS_SEMEADOS[1]
SEGREDO = 'ROTINA-SECRETA-A'
API = '/api/v1/rotas'


def _enviar_json(c, url, corpo, status=200):
    """O envio em JSON (``enviar`` manda como formulário; a API aceita os dois)."""
    r = c.post(url, json=corpo)
    assert r.status_code == status, (url, r.status_code, r.get_data(as_text=True)[:300])
    assert r.is_json, (url, r.mimetype)
    return r.get_json()


def _recado(corpo, frase):
    """O recado da ação é o primeiro, de sucesso. Depois dele só podem vir o
    da agenda refeita e o do dia sem tarefa (teste 360-3), que dependem do dia
    e da hora em que o teste roda."""
    textos = frases(corpo)
    assert textos and textos[0] == frase, textos
    assert corpo['recados'][0]['tipo'] == 'success', corpo
    assert all(t.startswith(('Agenda de hoje e amanhã refeita: ',
                             'Hoje não há tarefa desta rota: ')) for t in textos[1:]), textos


def _recusa(corpo, frase):
    """A recusa da regra: a frase em ``error`` e no recado, sem mais nada."""
    assert corpo['error'] == frase, corpo
    assert corpo['recados'] == [{'tipo': 'danger', 'texto': frase}], corpo


def _planilha():
    from facilities.rotas import plano_limpeza
    with open(plano_limpeza.caminho_da_planilha_trino_frio(), 'rb') as f:
        return f.read()


@pytest.fixture()
def cena(app_module, auth_client):
    """Em A: um checklist publicado com POP/FIT, uma rota com atividade e
    escala, uma execução de hoje com não conformidade e foto, uma ocorrência
    do público e um feriado. Na biblioteca: um checklist e uma rota pronta."""
    from app import User, db
    from facilities.rotas import feriados, ocorrencias, rotas_prontas
    from facilities.rotas import servico as s
    from facilities.rotas.models import NaoConformidade
    from facilities.cadastros.models import PontoInspecao
    with app_module.app.app_context():
        ids = fabrica.estrutura(app_module)
        enc = fabrica.pessoa(app_module, 'rot.enc@trino.com', 'encarregado', locais=[LOCAL_A],
                             nome='Encarregada Rotina')
        gerente = fabrica.pessoa(app_module, 'rot.gerente@trino.com', 'gerente',
                                 locais=[LOCAL_A], nome='Gerente Rotina')
        loc = fabrica.local()
        a = ids['local']
        m = s.criar_modelo(a, {'nome': f'Checklist {SEGREDO}'}, None)
        s.publicar(m, s.normalizar_itens([
            {'texto': f'Pergunta {SEGREDO}', 'tipo': 'sim_nao', 'problema_se': 'nao',
             'obrigatorio': True, 'como_fazer': 'Olhe tudo'},
            {'texto': 'Quantos rolos?', 'tipo': 'numero', 'minimo': '1', 'maximo': '5'}]),
            {'materiais': 'Pano', 'epi': 'Luva'}, None)
        doc = s.anexar_documento(m, Arquivo(b'%PDF-1.4 x', 'pop.pdf'), None)
        rota = s.salvar_rota(loc, None, {'nome': f'Rota {SEGREDO}', 'turno': 'T1',
                                         'hora_inicio': '00:00', 'hora_fim': '23:59',
                                         'tolerancia_min': '240', 'dias_semana': '1234567',
                                         'observacoes': 'Obs da rota'})
        item = s.salvar_item(rota, None, {'ponto_id': ids['ponto'], 'modelo_id': m.id,
                                          'horarios': tempo.agora().strftime('%H:%M')})
        s.salvar_escala(rota, {'user_id': enc, 'dias_semana': '12345',
                               'data_inicio': tempo.hoje().isoformat()})
        s.garantir_hoje([a])
        db.session.commit()
        tarefa = s.tarefas_do_dia([a], tempo.hoje())[0]
        codigo = s.itens_da_versao(m.versao_atual)[0]['codigo']
        ponto = db.session.get(PontoInspecao, ids['ponto'])
        ex, _ = s.registrar_execucao(db.session.get(User, enc), {
            'envio_id': 'rotina-a-0001', 'ponto': ponto.codigo_qr, 'tarefa_id': tarefa.id,
            'respostas': {codigo: 'nao'}, 'sem_sinal': True, 'observacao': 'Tudo certo',
            'lido_em': tarefa.previsto_para.isoformat()},
            {'depois': [Arquivo()]}, agora_utc=tarefa.previsto_para)
        db.session.commit()
        oc = ocorrencias.abrir(ponto, 'outro', f'Aviso {SEGREDO}')
        fer = feriados.cadastrar(loc, {'data': date(tempo.hoje().year, 7, 2).isoformat(),
                                       'nome': f'Feriado {SEGREDO}'}, None)
        lib = s.criar_modelo(None, {'nome': 'Checklist da biblioteca'}, None)
        s.publicar(lib, s.normalizar_itens([{'texto': 'Limpo?', 'tipo': 'sim_nao'}]), {}, None)
        pronta = rotas_prontas.salvar_modelo(None, {
            'nome': 'Rota pronta de teste', 'segmento': 'Escritório', 'turno': 'Diurno',
            'hora_inicio': '06:00', 'hora_fim': '18:00', 'dias_semana': '12345'}, [
            {'setor': 'Sanitários', 'ambiente': 'Banheiro', 'checklist_id': str(lib.id),
             'horarios': '08:00, 12:00', 'quantidade': '2'}])
        db.session.commit()
        nc = NaoConformidade.query.filter_by(execucao_id=ex.id).one().id
        ids.update(modelo=m.id, documento=doc.id, rota=rota.id, item=item.id, execucao=ex.id,
                   ocorrencia=oc.id, feriado=fer.id, biblioteca=lib.id, pronta=pronta.id, nc=nc,
                   enc=enc, gerente_id=gerente, tarefa=tarefa.id)
    ids['gerente'] = fabrica.entrar(app_module, 'rot.gerente@trino.com')
    return ids


# ── Login e porta ─────────────────────────────────────────────────────────

def _rotas_novas(app_module):
    for regra in app_module.app.url_map.iter_rules():
        modulo = getattr(app_module.app.view_functions[regra.endpoint], '__module__', '')
        if modulo != 'facilities.telas.rotas':
            continue
        caminho = regra.rule
        for arg in regra.arguments:
            caminho = caminho.replace(f'<int:{arg}>', '1').replace(f'<{arg}>', 'retirar')
        for m in sorted(regra.methods - {'HEAD', 'OPTIONS'}):
            yield m, caminho


def test_pede_login(app_module, client):
    rotas = list(_rotas_novas(app_module))
    assert len([1 for m, u in rotas if u.startswith('/api/v1/') and m == 'POST']) >= 25
    assert len([1 for m, u in rotas if u.startswith('/novo/')]) == 13
    for metodo, url in rotas:
        r = client.open(url, method=metodo)
        if url.startswith('/api/v1/'):
            assert r.status_code == 401 and r.is_json, (metodo, url)
        else:
            assert r.status_code == 302 and '/login' in r.headers['Location'], url


# Quem entra em cada tela: a rotina é acompanhada pela gestão, pelo supervisor
# e por quem só lê; montar (aplicar a rota pronta, a planilha) é da gestão; a
# rota pronta nova, do administrador.
ACOMPANHA = ('master', 'gerente', 'pleno', 'supervisor', 'visualizador')
MONTA = ('master', 'gerente', 'pleno')
SO_O_ADMINISTRADOR = ('master',)

TELAS = (
    # (a tela — a página é ela abaixo de /novo —, a API, quem entra, se é de
    #  um local: aí só abre para quem tem o local)
    ('/rotas/', f'{API}/inicio', ACOMPANHA, False),
    # Rotas ao vivo (27/12/2026): de todos os locais da carteira de quem abre.
    ('/rotas/ao-vivo', f'{API}/ao-vivo', ACOMPANHA, False),
    ('/rotas/locais/{local}', f'{API}/locais/{{local}}', ACOMPANHA, True),
    ('/rotas/biblioteca', f'{API}/biblioteca', ACOMPANHA, False),
    ('/rotas/biblioteca/rotas/nova', f'{API}/biblioteca/rotas/nova', SO_O_ADMINISTRADOR, False),
    ('/rotas/biblioteca/rotas/{pronta}', f'{API}/biblioteca/rotas/{{pronta}}', ACOMPANHA, False),
    ('/rotas/locais/{local}/rota-pronta', f'{API}/locais/{{local}}/rota-pronta', MONTA, True),
    ('/rotas/locais/{local}/importar-plano', f'{API}/locais/{{local}}/importar-plano', MONTA, True),
    ('/rotas/modelos/{modelo}', f'{API}/modelos/{{modelo}}', ACOMPANHA, True),
    ('/rotas/modelos/{biblioteca}', f'{API}/modelos/{{biblioteca}}', ACOMPANHA, False),
    ('/rotas/locais/{local}/feriados', f'{API}/locais/{{local}}/feriados', ACOMPANHA, True),
    ('/rotas/{rota}', f'{API}/{{rota}}', ACOMPANHA, True),
    ('/rotas/locais/{local}/dia', f'{API}/locais/{{local}}/dia', ACOMPANHA, True),
    ('/rotas/execucoes/{execucao}', f'{API}/execucoes/{{execucao}}', ACOMPANHA, True),
)

PAPEIS = ['master', 'visualizador', 'gerente', 'pleno', 'supervisor', 'encarregado', 'tecnico',
          'pleno-de-b']


@pytest.mark.parametrize('papel', PAPEIS)
def test_a_porta_de_cada_tela_perfil_a_perfil(app_module, cena, papel):
    """A página e a API têm a mesma porta: 200 para quem entra, 403 para quem
    não entra (sem nada de A na resposta). O endereço antigo não tem mais
    tela: só leva à nova, que é quem tem a porta."""
    base = papel.split('-')[0]
    de_a = not papel.endswith('de-b')
    if papel == 'gerente':
        c = cena['gerente']
    else:
        with app_module.app.app_context():
            fabrica.pessoa(app_module, f'porta3b.{papel}@trino.com', base,
                           locais=[LOCAL_A] if de_a else [LOCAL_B])
        c = fabrica.entrar(app_module, f'porta3b.{papel}@trino.com')
    codigos = {}
    for tela, api, quem, do_local in TELAS:
        tela, api = tela.format(**cena), api.format(**cena)
        esperado = 200 if base in quem and (de_a or not do_local) else 403
        r_api, r_pagina, r_antiga = c.get(api), c.get('/novo' + tela), c.get(tela)
        assert r_api.status_code == esperado and r_api.is_json, (papel, api, r_api.status_code)
        assert r_pagina.status_code == esperado, (papel, tela, r_pagina.status_code)
        if esperado != 200:
            assert SEGREDO not in r_api.get_data(as_text=True), (papel, api)
        assert r_antiga.status_code == 302, (papel, tela, r_antiga.status_code)
        assert r_antiga.headers['Location'] == '/novo' + tela, (papel, tela)
        codigos[tela] = r_api.status_code
    # Contraprova: quem a porta deixa entrar e quem ela recusa.
    acompanha = base in ('master', 'gerente', 'pleno', 'supervisor', 'visualizador')
    assert (codigos['/rotas/'] == 200) == acompanha, papel
    assert (codigos[f"/rotas/{cena['rota']}"] == 200) == (acompanha and de_a), papel
    assert (codigos[f"/rotas/locais/{cena['local']}/importar-plano"] == 200) == \
        (base in ('master', 'gerente', 'pleno') and de_a), papel
    assert (codigos['/rotas/biblioteca/rotas/nova'] == 200) == (papel == 'master'), papel


def test_quem_so_le_nao_recebe_as_acoes_e_o_servidor_recusa(app_module, cena):
    from app import db
    from facilities.rotas.models import Rota
    with app_module.app.app_context():
        fabrica.pessoa(app_module, 'rot.diretoria@trino.com', 'visualizador', all_clients=True)
    c = fabrica.entrar(app_module, 'rot.diretoria@trino.com')
    # A tela desenha as ações (escalar, incluir atividade, publicar) só com
    # ``pode_montar``; e a chave da foto guardada não vai para quem só lê.
    d = ler(c, f"{API}/{cena['rota']}")
    assert d['pode_montar'] is False and d['rota']['nome'] == f'Rota {SEGREDO}'
    m = ler(c, f"{API}/modelos/{cena['modelo']}")
    assert m['pode_montar'] is False and all('foto_ref' not in it for it in m['itens'])
    for url, dados in ((f"{API}/{cena['rota']}/ativo", {'ativo': '0'}),
                       (f"{API}/locais/{cena['local']}/rotas", {'nome': 'Invasão'})):
        enviar(c, url, dados, status=403)
        # O envio antigo (o formulário da página que saiu) não existe mais.
        assert c.post(url.replace('/api/v1', ''), data=dados).status_code in (404, 405), url
    with app_module.app.app_context():
        assert db.session.get(Rota, cena['rota']).is_active
        assert not Rota.query.filter_by(nome='Invasão').count()


def test_os_enderecos_antigos_so_levam_a_tela_e_os_envios_antigos_sairam(app_module, cena,
                                                                           auth_client):
    """As páginas antigas saíram (Fase 6b.2): o endereço antigo leva à tela,
    com a busca como veio; os formulários delas não têm mais para onde postar
    (o envio é o da API) e nada muda no banco."""
    from app import db
    from facilities.rotas.models import (ChecklistDocumento, ChecklistModelo, Feriado,
                                         OcorrenciaPublica, Rota, RotaItem, RotaModelo)
    c = auth_client
    a = cena['local']
    for antigo in (f'/rotas/locais/{a}/feriados?ano=2030',
                   f"/rotas/locais/{a}/rota-pronta?modelo={cena['pronta']}",
                   f'/rotas/locais/{a}/dia?data=2026-01-05', '/rotas/biblioteca?x=1'):
        r = c.get(antigo)
        assert r.status_code == 302 and r.headers['Location'] == '/novo' + antigo, antigo
    rota, pronta = cena['rota'], cena['pronta']
    for url, dados in (
            ('/rotas/biblioteca/modelos-prontos', {}),
            ('/rotas/biblioteca', {'nome': 'Envio antigo'}),
            ('/rotas/biblioteca/rotas/nova', {'nome': 'Envio antigo', 'turno': 'Diurno'}),
            (f'/rotas/biblioteca/rotas/{pronta}', {'nome': 'Envio antigo', 'turno': 'Diurno'}),
            (f'/rotas/biblioteca/rotas/{pronta}/ativo', {}),
            (f'/rotas/locais/{a}/rota-pronta/{pronta}', {'nome': 'Envio antigo', 'incluir': '0'}),
            (f'/rotas/locais/{a}/importar-plano', {}),
            (f'/rotas/locais/{a}/importar-plano/criar', {'chave': 'xpto'}),
            (f'/rotas/locais/{a}/modelos', {'nome': 'Envio antigo'}),
            (f'/rotas/locais/{a}/copiar', {'modelo_id': cena['biblioteca']}),
            (f"/rotas/modelos/{cena['modelo']}", {'texto': ['Envio antigo']}),
            (f"/rotas/modelos/{cena['modelo']}/documentos", {}),
            (f"/rotas/documentos/{cena['documento']}/retirar", {}),
            (f'/rotas/locais/{a}/feriados', {'data': '2031-03-10', 'nome': 'Envio antigo'}),
            (f"/rotas/locais/{a}/feriados/{cena['feriado']}/remover", {}),
            (f'/rotas/locais/{a}/rotas', {'nome': 'Envio antigo', 'turno': 'T1'}),
            (f'/rotas/{rota}', {'nome': 'Envio antigo', 'turno': 'T1'}),
            (f'/rotas/{rota}/ativo', {'ativo': '0'}),
            (f'/rotas/{rota}/itens', {'ponto_id': cena['ponto'], 'modelo_id': cena['modelo']}),
            (f"/rotas/{rota}/itens/{cena['item']}", {'ativo': '0'}),
            (f'/rotas/{rota}/escalas', {'user_id': cena['enc']}),
            (f'/rotas/{rota}/escalas/1/encerrar', {}),
            (f"/rotas/execucoes/{cena['execucao']}/corrigir", {'motivo': 'Envio antigo'}),
            (f"/rotas/nao-conformidades/{cena['nc']}/chamado", {}),
            (f"/rotas/ocorrencias/{cena['ocorrencia']}/resolver", {'resolucao': 'Envio antigo'})):
        assert c.post(url, data=dados).status_code in (404, 405), url
    with app_module.app.app_context():
        r = db.session.get(Rota, rota)
        assert r.is_active and r.nome == f'Rota {SEGREDO}' and len(r.escalas) == 1
        assert db.session.get(RotaItem, cena['item']).is_active
        assert db.session.get(RotaModelo, pronta).is_active
        assert db.session.get(ChecklistDocumento, cena['documento']).is_active
        assert db.session.get(Feriado, cena['feriado']) is not None
        assert db.session.get(OcorrenciaPublica, cena['ocorrencia']).status == 'aberta'
        assert Rota.query.filter_by(client_id=a).count() == 1
        for modelo in (RotaModelo, ChecklistModelo, Feriado):
            assert not modelo.query.filter_by(nome='Envio antigo').count(), modelo


# ── Os dados de cada tela ─────────────────────────────────────────────────

def test_inicio_local_e_biblioteca_trazem_os_dados_da_tela(app_module, cena, auth_client):
    c = auth_client
    a = cena['local']
    # O início: um cartão por local, em ordem alfabética, com o cliente e as
    # telas dos outros módulos (a preventiva, a equipe, as visitas e a
    # estrutura, todas nas telas novas).
    d = ler(c, f'{API}/inicio')
    # (Outros testes criam locais no mesmo banco: confere os semeados, na ordem.)
    assert [x['nome'] for x in d['locais'] if x['nome'] in CONTRATOS_SEMEADOS] == \
        sorted(CONTRATOS_SEMEADOS)
    [la] = [x for x in d['locais'] if x['id'] == a]
    assert la['nome'] == LOCAL_A and la['cliente'] == 'Grupo GL'
    assert la['links'] == {'preventiva': f'/novo/preventiva/locais/{a}',
                           'equipe': f'/novo/equipes/locais/{a}',
                           'visitas': f'/novo/visitas/locais/{a}',
                           'estrutura': f'/novo/cadastros/locais/{a}'}
    assert d['pode_montar'] is True

    # O local: os checklists (com a versão), o que dá para copiar da
    # biblioteca e as rotas (turno, horário e quantas atividades).
    d = ler(c, f'{API}/locais/{a}')
    assert d['local'] == {'id': a, 'nome': LOCAL_A}
    assert d['modelos'] == [{'id': cena['modelo'], 'nome': f'Checklist {SEGREDO}', 'versao': 1,
                             'copia': False}]
    assert d['biblioteca'] == [{'id': cena['biblioteca'], 'nome': 'Checklist da biblioteca'}]
    [modelo] = d['roteiros']
    assert d['rotas'] == [{'id': cena['rota'], 'nome': f'Rota {SEGREDO}', 'turno': 'T1',
                           'inicio': '00:00', 'fim': '23:59', 'atividades': 1, 'ativa': True,
                           # Teste de estresse 4: linhas com checklist divergente.
                           'divergentes': 0,
                           # Rota modelo: este turno, os dias e quem responde por ele.
                           'roteiro_id': modelo['id'], 'dias_semana': '1234567',
                           'responsaveis': [{'nome': 'Encarregada Rotina',
                                             'dias_semana': '12345', 'desde': None}]}]
    assert modelo == {'id': modelo['id'], 'nome': f'Rota {SEGREDO}', 'areas': 1,
                      'copiada_de': None}
    # Para onde copiar: as outras operações da carteira.
    assert a not in [x['id'] for x in d['destinos']] and d['destinos']
    assert d['pode_montar'] and d['ve_estrutura'] and d['links']['estrutura'] == f'/novo/cadastros/locais/{a}'
    assert d['dias'][0] == ['1', 'seg'] and len(d['dias']) == 7

    # A biblioteca: os checklists e as rotas prontas (quantos tipos de
    # ambiente e o horário).
    d = ler(c, f'{API}/biblioteca')
    assert d['modelos'] == [{'id': cena['biblioteca'], 'nome': 'Checklist da biblioteca',
                             'versao': 1}]
    assert d['rotas_prontas'] == [{'id': cena['pronta'], 'segmento': 'Escritório',
                                   'nome': 'Rota pronta de teste', 'ambientes': 1,
                                   'inicio': '06:00', 'fim': '18:00', 'ativa': True}]
    assert d['pode_montar']


def test_rotas_prontas_trazem_os_dados_da_tela(app_module, cena, auth_client):
    c = auth_client
    # A rota pronta: as linhas gravadas e, no fim, as em branco do formulário.
    d = ler(c, f"{API}/biblioteca/rotas/{cena['pronta']}")
    assert d['modelo']['nome'] == 'Rota pronta de teste' and d['modelo']['dias_semana'] == '12345'
    assert (d['modelo']['segmento'], d['modelo']['turno'], d['modelo']['inicio'],
            d['modelo']['fim']) == ('Escritório', 'Diurno', '06:00', '18:00')
    assert [ln['ambiente'] for ln in d['linhas']] == ['Banheiro', '', '', '']
    primeira = d['linhas'][0]
    assert (primeira['setor'], primeira['checklist_id'], primeira['horarios'],
            primeira['quantidade']) == ('Sanitários', cena['biblioteca'], '08:00, 12:00', 2)
    assert d['linhas'][-1] == {
        'setor': '', 'ambiente': '', 'checklist_id': None, 'horarios': '', 'quantidade': 1,
        'tempo_previsto_min': ''}
    assert d['checklists'] == [{'id': cena['biblioteca'], 'nome': 'Checklist da biblioteca'}]
    d = ler(c, f'{API}/biblioteca/rotas/nova')
    assert d['modelo'] is None and len(d['linhas']) == 3

    # Aplicar no local: a prévia abre a linha de quantidade 2 em dois
    # ambientes, cada um com o checklist e os horários.
    a = cena['local']
    d = ler(c, f"{API}/locais/{a}/rota-pronta?modelo={cena['pronta']}")
    assert [ln['ambiente'] for ln in d['linhas']] == ['Banheiro 1', 'Banheiro 2']
    assert all((ln['setor'], ln['checklist_id'], ln['checklist'], ln['horarios']) ==
               ('Sanitários', cena['biblioteca'], 'Checklist da biblioteca', '08:00, 12:00')
               for ln in d['linhas'])
    assert d['modelo']['id'] == cena['pronta']
    assert d['opcoes'] == [{'id': cena['pronta'], 'segmento': 'Escritório',
                            'nome': 'Rota pronta de teste'}]
    d = ler(c, f'{API}/locais/{a}/rota-pronta?modelo=xpto')
    assert d['modelo'] is None and d['linhas'] == []


def test_checklist_traz_os_dados_da_tela(app_module, cena, auth_client):
    from app import db
    from facilities.rotas import servico as s
    from facilities.rotas import telas as rt
    from facilities.rotas.models import ChecklistDocumento, ChecklistModelo
    c = auth_client
    with app_module.app.app_context():
        v = db.session.get(ChecklistModelo, cena['modelo']).versao_atual
        publicada = tempo.fmt(v.publicada_em)
        codigos = [i['codigo'] for i in s.itens_da_versao(v)]
        enviado = tempo.fmt(db.session.get(ChecklistDocumento, cena['documento']).enviado_em,
                            '%d/%m/%Y')
    d = ler(c, f"{API}/modelos/{cena['modelo']}")
    # A versão publicada, com a hora de Brasília.
    assert d['versao'] == {'numero': 1, 'publicada_em': publicada, 'materiais': 'Pano',
                           'epi': 'Luva'}
    assert [it['texto'] for it in d['itens']] == [f'Pergunta {SEGREDO}', 'Quantos rolos?']
    assert [it['codigo'] for it in d['itens']] == codigos
    assert [it['tipo'] for it in d['itens']] == ['sim_nao', 'numero']
    # A faixa do número vai escrita como o campo do formulário mostra.
    assert (d['itens'][1]['minimo'], d['itens'][1]['maximo']) == ('1.0', '5.0')
    assert d['itens'][0]['problema_se'] == 'nao' and d['itens'][0]['obrigatorio']
    assert d['itens'][0]['como_fazer'] == 'Olhe tudo'
    assert d['linhas_em_branco'] == rt.LINHAS_EM_BRANCO > 0
    # O POP/FIT: o arquivo continua no servidor, para baixar.
    assert d['documentos'] == [{'id': cena['documento'], 'nome': 'pop.pdf',
                                'url': f"/rotas/documentos/{cena['documento']}",
                                'enviado_em': enviado, 'visivel_cliente': False}]
    assert c.get(d['documentos'][0]['url']).status_code == 200
    assert d['modelo']['local'] == {'id': cena['local'], 'nome': LOCAL_A}
    assert [k for k, _ in d['tipos']] == ['sim_nao', 'conforme', 'numero', 'texto', 'escolha',
                                          'data_hora']
    d = ler(c, f"{API}/modelos/{cena['biblioteca']}")
    assert d['modelo']['local'] is None and d['pode_montar']


def test_rota_feriados_dia_e_execucao_trazem_os_dados_da_tela(app_module, cena, auth_client):
    from app import db
    from facilities.rotas import servico as s
    from facilities.rotas.models import Execucao, NaoConformidade, RotaItem
    c = auth_client
    a = cena['local']
    hoje = tempo.hoje()
    with app_module.app.app_context():
        horario = db.session.get(RotaItem, cena['item']).horarios
        ex_bd = db.session.get(Execucao, cena['execucao'])
        inicio, fim = tempo.fmt(ex_bd.iniciada_em, '%H:%M'), tempo.fmt(ex_bd.concluida_em, '%H:%M')
        lido = tempo.fmt(ex_bd.lido_em)
        codigos = [i['codigo'] for i in s.itens_da_versao(ex_bd.versao)]
        chamado = db.session.get(NaoConformidade, cena['nc']).chamado_id

    # A rota: o turno, as atividades (com os horários de hoje), quem pode ser
    # escalado e a escala.
    d = ler(c, f"{API}/{cena['rota']}")
    r = d['rota']
    assert (r['nome'], r['turno'], r['inicio'], r['fim'], r['tolerancia_min'], r['dias_semana'],
            r['observacoes']) == (f'Rota {SEGREDO}', 'T1', '00:00', '23:59', 240, '1234567',
                                  'Obs da rota')
    assert r['local'] == {'id': a, 'nome': LOCAL_A} and r['ativa']
    [it] = d['itens']
    assert it['ponto'] == 'Banheiro masculino 2º andar · Porta do banheiro'
    assert it['modelo'] == f'Checklist {SEGREDO}' and it['horarios'] == horario
    # A rota vale todos os dias: "hoje" é a hora que a agenda gera de verdade
    # hoje, como a tela a escreve (``tempo.hora_com_data``: de madrugada, com
    # a data na frente), e a frase pronta da linha.
    previsto = tempo.para_utc(hoje, datetime.strptime(horario, '%H:%M').time())
    assert it['hoje'] == [tempo.hora_com_data(previsto)]
    assert it['roda_hoje'] is True and it['hoje_texto'] == f"hoje: {it['hoje'][0]}"
    assert it['area_ativa'] is True
    # Há quem escalar: a tela mostra o seletor, sem o aviso de "ninguém".
    assert d['sem_quem_escalar'] is None
    # Quem pode ser escalado: a encarregada do local está na lista, e a lista
    # é a da regra (``pessoas_escalaveis``), em ordem alfabética — outras
    # pessoas do mesmo local, criadas por outros testes, entram também.
    pessoas = [(p['id'], p['nome']) for p in d['pessoas']]
    assert (cena['enc'], 'Encarregada Rotina') in pessoas
    with app_module.app.app_context():
        assert pessoas == [(p.id, p.name) for p in s.pessoas_escalaveis(a)]
    [e] = d['escalas']
    assert (e['nome'], e['dias_semana'], e['desde'], e['ate']) == (
        'Encarregada Rotina', '12345', hoje.strftime('%d/%m/%Y'), None)
    assert d['links']['estrutura'] == f'/novo/cadastros/locais/{a}' and d['hoje'] == hoje.isoformat()

    # Os feriados: os nacionais do ano, na ordem do calendário (a Sexta-feira
    # Santa muda de data), e os do local.
    d = ler(c, f'{API}/locais/{a}/feriados?ano=2030')
    assert d['ano'] == 2030
    assert [x['data'] for x in d['lista']] == ['01/01', '19/04', '21/04', '01/05', '07/09',
                                               '12/10', '02/11', '15/11', '20/11', '25/12']
    assert all(x['id'] is None for x in d['lista'])
    # Ano que não é ano é recusado com o motivo — nunca vira o ano de hoje
    # (``tempo.ler_ano``); sem ano, o de hoje.
    assert ler(c, f'{API}/locais/{a}/feriados?ano=xx', 400)['error'] == (
        'O ano dos feriados “xx” não é válido. Escolha um ano entre 2000 e 2100 e tente '
        'de novo.')
    assert ler(c, f'{API}/locais/{a}/feriados')['ano'] == hoje.year
    d = ler(c, f'{API}/locais/{a}/feriados')
    [do_local] = [x for x in d['lista'] if x['id'] is not None]
    assert do_local == {'id': cena['feriado'], 'data': '02/07', 'nome': f'Feriado {SEGREDO}',
                        'passou': date(hoje.year, 7, 2) < hoje}

    # O dia: a tarefa de hoje, feita na hora, com quem fez e a ocorrência do
    # público em aberto.
    d = ler(c, f'{API}/locais/{a}/dia')
    assert d['data'] == hoje.isoformat() and d['data_br'] == hoje.strftime('%d/%m/%Y')
    assert d['aderencia'] == {'no_prazo': 1, 'base': 1, 'pct': 100.0}
    [t] = [x for x in d['tarefas'] if x['execucao']]
    ex = t['execucao']
    assert ex['id'] == cena['execucao'] and ex['sem_sinal'] and ex['nao_conformes'] == 1
    assert (ex['pessoa'], ex['inicio'], ex['fim']) == ('Encarregada Rotina', inicio, fim)
    [o] = d['ocorrencias']
    assert o['id'] == cena['ocorrencia'] and o['titulo'] == 'Outro problema'
    assert o['texto'] == f'Aviso {SEGREDO}' and o['status'] == 'aberta' and d['pode_atender']

    # A execução: as respostas, a observação, a não conformidade (com o
    # chamado que a execução com problema abriu, na tela dos chamados) e a
    # foto, que continua no servidor.
    d = ler(c, f"{API}/execucoes/{cena['execucao']}")
    assert d['respostas'] == [{'codigo': codigos[0], 'texto': f'Pergunta {SEGREDO}',
                               'resposta': 'nao', 'corrigida': False, 'original': 'nao'}]
    assert d['execucao']['observacao'] == 'Tudo certo' and d['execucao']['lido_em'] == lido
    assert d['execucao']['dia'] == hoje.isoformat()
    assert chamado and d['nao_conformidades'] == [{
        'id': cena['nc'], 'item_texto': f'Pergunta {SEGREDO}', 'resposta': 'nao',
        'chamado': f'/novo/chamados/{chamado}'}]
    [f] = d['fotos']
    assert f['rotulo'] == 'Depois' and f['url'] == f"/rotas/fotos/{f['id']}"
    assert c.get(f['url']).status_code == 200
    assert d['pode_corrigir'] and [i['codigo'] for i in d['itens']] == codigos


def test_a_aderencia_do_dia_vai_como_numero(app_module, cena, auth_client, monkeypatch):
    """"Aderência à rota" aparece com vírgula ("81,8%", como o portal e o
    PDF), e não "81.8%": a API manda o número e a tela escreve (a vírgula e o
    "—" de quando não há base estão nos testes da tela, ``Rotas.test.tsx``)."""
    from facilities.rotas import servico
    a = cena['local']
    monkeypatch.setattr(servico, 'aderencia', lambda tarefas, agora=None: (9, 11, 81.8))
    assert ler(auth_client, f'{API}/locais/{a}/dia')['aderencia'] == {
        'no_prazo': 9, 'base': 11, 'pct': 81.8}
    monkeypatch.setattr(servico, 'aderencia', lambda tarefas, agora=None: (0, 0, None))
    assert ler(auth_client, f'{API}/locais/{a}/dia')['aderencia'] == {
        'no_prazo': 0, 'base': 0, 'pct': None}


# ── Os envios: o estado no banco, o recado, a recusa e a volta ────────────

def test_checklists_criar_copiar_publicar_e_documentos(app_module, cena, auth_client):
    from app import db
    from facilities.rotas import servico as s
    from facilities.rotas.models import ChecklistDocumento, ChecklistModelo
    from tests.test_rotas_servico import _png
    c = auth_client
    a = cena['local']
    # Criar no local: vai para o checklist novo, sem recado.
    j = enviar(c, f'{API}/locais/{a}/modelos', {'nome': 'Checklist novo do local'})
    assert j['recados'] == [] and re.fullmatch(r'/novo/rotas/modelos/\d+', j['destino']), j
    mid = int(j['destino'].rsplit('/', 1)[1])
    with app_module.app.app_context():
        m = db.session.get(ChecklistModelo, mid)
        assert (m.nome, m.client_id, m.versao_atual) == ('Checklist novo do local', a, None)
    j = enviar(c, f'{API}/locais/{a}/modelos', {'nome': ''}, status=400)
    _recusa(j, 'Dê um nome ao checklist (ex.: Limpeza de banheiro).')
    assert j['destino'] == f'/novo/rotas/locais/{a}'
    # Copiar da biblioteca: uma cópia por local.
    j = _enviar_json(c, f'{API}/locais/{a}/copiar', {'modelo_id': cena['biblioteca']})
    assert j['recados'] == [{'tipo': 'success', 'texto': '"Checklist da biblioteca" copiado para '
                             'esta operação. Ajuste o que precisar e publique.'}]
    assert j['destino'] == f'/novo/rotas/locais/{a}'
    with app_module.app.app_context():
        copia = ChecklistModelo.query.filter_by(client_id=a, origem_id=cena['biblioteca']).one()
        assert copia.nome == 'Checklist da biblioteca'
        assert [i['texto'] for i in s.itens_da_versao(copia.versao_atual)] == ['Limpo?']
        copia = copia.id
    assert {'id': copia, 'nome': 'Checklist da biblioteca', 'versao': 1, 'copia': True} in \
        ler(c, f'{API}/locais/{a}')['modelos']
    j = enviar(c, f'{API}/locais/{a}/copiar', {'modelo_id': cena['biblioteca']}, status=400)
    _recusa(j, 'Esta operação já tem uma cópia: "Checklist da biblioteca".')
    with app_module.app.app_context():
        assert ChecklistModelo.query.filter_by(client_id=a, origem_id=cena['biblioteca']).count() == 1
    # Publicar: com a foto de referência (o arquivo vai pela mesma ação).
    form = {'texto': ['Pia limpa?', ''], 'tipo': ['sim_nao', 'sim_nao'], 'opcoes': ['', ''],
            'minimo': ['', ''], 'maximo': ['', ''], 'problema_se': ['nao', ''],
            'mostrar_se': ['', ''], 'codigo': ['', ''], 'ordem': ['1', ''],
            'como_fazer': ['Esfregue', ''], 'foto_ref': ['', ''], 'obrigatorio': ['0'],
            'descricao': 'Resumo', 'materiais': 'Pano', 'exige_foto_antes': '1',
            'foto_ref_0': (io.BytesIO(_png()), 'ref.png')}
    j = enviar(c, f'{API}/modelos/{mid}', form, content_type='multipart/form-data')
    assert j['recados'] == [{'tipo': 'success', 'texto': 'Versão 1 publicada. As tarefas geradas '
                             'daqui em diante usam esta versão; o que já foi feito continua com '
                             'as perguntas da época.'}]
    assert j['destino'] == f'/novo/rotas/modelos/{mid}'
    j = enviar(c, f'{API}/modelos/{mid}', {'texto': ['']}, status=400)
    _recusa(j, 'O checklist precisa de pelo menos uma pergunta.')
    assert j['destino'] == f'/novo/rotas/modelos/{mid}'
    with app_module.app.app_context():
        m = db.session.get(ChecklistModelo, mid)
        [item] = s.itens_da_versao(m.versao_atual)
        assert (item['texto'], item['como_fazer'], item['obrigatorio'], item['problema_se']) == \
            ('Pia limpa?', 'Esfregue', True, 'nao')
        assert item['foto_ref']
        assert (m.descricao, m.exige_foto_antes, m.versao_atual.numero,
                m.versao_atual.materiais) == ('Resumo', True, 1, 'Pano')
    # A tela recebe a foto de referência como endereço do servidor.
    d = ler(c, f'{API}/modelos/{mid}')
    assert d['itens'][0]['referencia'].startswith('/rotas/referencias/')
    assert c.get(d['itens'][0]['referencia']).status_code == 200
    # POP/FIT: guardar, mostrar ao cliente, voltar a ser interno, retirar.
    j = enviar(c, f'{API}/modelos/{mid}/documentos',
               {'arquivo': (io.BytesIO(b'%PDF-1.4 teste'), 'pop.pdf')},
               content_type='multipart/form-data')
    assert j['recados'] == [{'tipo': 'success', 'texto': '"pop.pdf" guardado. Quem faz o '
                             'checklist vê o resumo e pode abrir o documento completo.'}]
    assert j['destino'] == f'/novo/rotas/modelos/{mid}'
    j = enviar(c, f'{API}/modelos/{mid}/documentos',
               {'arquivo': (io.BytesIO(b'nada'), 'pop.exe')},
               status=400, content_type='multipart/form-data')
    _recusa(j, 'Envie o POP/FIT em PDF, Excel, Word ou imagem (até 25 MB).')
    with app_module.app.app_context():
        did = ChecklistDocumento.query.filter_by(modelo_id=mid).one().id
    for acao, frase, estado in (
            ('cliente', '"pop.pdf" agora aparece no portal do cliente.', (True, True)),
            ('interno', '"pop.pdf" voltou a ser só da equipe.', (True, False)),
            ('retirar', '"pop.pdf" retirado do checklist.', (False, False))):
        j = enviar(c, f'{API}/documentos/{did}/{acao}')
        assert j['recados'] == [{'tipo': 'success', 'texto': frase}], acao
        assert j['destino'] == f'/novo/rotas/modelos/{mid}'
        with app_module.app.app_context():
            doc = db.session.get(ChecklistDocumento, did)
            assert (doc.is_active, doc.visivel_cliente) == estado, acao
    # Ação que não existe, e o documento já retirado: não encontrado.
    enviar(c, f"{API}/documentos/{cena['documento']}/xpto", status=404)
    enviar(c, f'{API}/documentos/{did}/cliente', status=404)
    with app_module.app.app_context():
        doc = db.session.get(ChecklistDocumento, did)
        assert (doc.is_active, doc.visivel_cliente) == (False, False)
        assert db.session.get(ChecklistDocumento, cena['documento']).is_active


def test_biblioteca_e_rotas_prontas_instalar_salvar_e_aplicar(app_module, cena, auth_client):
    from app import db
    from facilities.rotas.biblioteca_pronta import MODELOS, ROTAS
    from facilities.rotas.models import ChecklistModelo, Rota, RotaModelo
    c = auth_client
    # Os modelos prontos: instala o que falta; de novo, não duplica.
    nomes = [m['nome'] for m in MODELOS] + [r['nome'] for r in ROTAS]
    j = enviar(c, f'{API}/biblioteca/modelos-prontos')
    assert len(nomes) == 8
    assert j['recados'] == [{'tipo': 'success', 'texto': '8 modelos instalados: '
                             f'{", ".join(nomes)}.'}]
    assert j['destino'] == '/novo/rotas/biblioteca'
    j = enviar(c, f'{API}/biblioteca/modelos-prontos')
    assert j['recados'] == [{'tipo': 'success', 'texto': 'Os modelos prontos já estavam na biblioteca.'}]
    assert j['destino'] == '/novo/rotas/biblioteca'
    with app_module.app.app_context():
        for m in MODELOS:
            assert ChecklistModelo.query.filter_by(client_id=None, nome=m['nome']).count() == 1
        for r in ROTAS:
            assert RotaModelo.query.filter_by(nome=r['nome']).count() == 1
    # Checklist novo na biblioteca: vai para ele, sem recado.
    j = enviar(c, f'{API}/biblioteca', {'nome': 'Checklist novo da biblioteca'})
    assert re.fullmatch(r'/novo/rotas/modelos/\d+', j['destino']) and j['recados'] == [], j
    with app_module.app.app_context():
        m = db.session.get(ChecklistModelo, int(j['destino'].rsplit('/', 1)[1]))
        assert (m.nome, m.client_id) == ('Checklist novo da biblioteca', None)
    j = enviar(c, f'{API}/biblioteca', {'nome': ''}, status=400)
    _recusa(j, 'Dê um nome ao checklist (ex.: Limpeza de banheiro).')
    assert j['destino'] == '/novo/rotas/biblioteca'
    # Rota pronta nova e editada.
    form = {'turno': 'Diurno', 'hora_inicio': '07:00', 'hora_fim': '15:00', 'segmento': 'Loja',
            'dias_semana': ['1', '2'], 'setor': ['Loja', ''], 'ambiente': ['Vitrine', ''],
            'checklist_id': [str(cena['biblioteca']), ''], 'horarios': ['09:00', ''],
            'quantidade': ['1', '1']}
    j = enviar(c, f'{API}/biblioteca/rotas/nova', {**form, 'nome': 'Pronta nova'})
    assert j['recados'] == [{'tipo': 'success', 'texto': 'Rota pronta "Pronta nova" salva. As '
                             'operações que já aplicaram não mudam.'}]
    with app_module.app.app_context():
        p = RotaModelo.query.filter_by(nome='Pronta nova').one()
        assert (p.segmento, p.turno, p.hora_inicio.strftime('%H:%M'), p.hora_fim.strftime('%H:%M'),
                p.dias_semana, p.is_active) == ('Loja', 'Diurno', '07:00', '15:00', '12', True)
        assert [(i.setor, i.ambiente, i.checklist_id, i.horarios, i.quantidade)
                for i in p.itens] == [('Loja', 'Vitrine', cena['biblioteca'], '09:00', 1)]
        pid = p.id
    assert j['destino'] == f'/novo/rotas/biblioteca/rotas/{pid}'
    j = enviar(c, f'{API}/biblioteca/rotas/{pid}', {**form, 'nome': ''}, status=400)
    _recusa(j, 'Informe o nome da rota pronta.')
    assert j['destino'] == f'/novo/rotas/biblioteca/rotas/{pid}'
    j = enviar(c, f'{API}/biblioteca/rotas/{pid}/ativo')
    assert j['recados'] == [{'tipo': 'success', 'texto': 'Rota pronta desativada: some da lista '
                             'de quem aplica. Nada se apaga.'}]
    assert j['destino'] == '/novo/rotas/biblioteca'
    with app_module.app.app_context():
        p = db.session.get(RotaModelo, pid)
        assert p.is_active is False and p.nome == 'Pronta nova'
    # Aplicar a rota pronta no local: só as linhas marcadas.
    a = cena['local']
    aplicar = {'nome': 'Aplicada', 'turno': 'Diurno', 'hora_inicio': '06:00', 'hora_fim': '18:00',
               'tolerancia_min': '30', 'dias_semana': ['1', '2', '3'], 'incluir': ['0'],
               'setor': ['Sanitários', 'Sanitários'], 'ambiente': ['Banheiro 1', 'Banheiro 2'],
               'checklist_id': [str(cena['biblioteca'])] * 2, 'horarios': ['08:00', '08:00']}
    j = enviar(c, f"{API}/locais/{a}/rota-pronta/{cena['pronta']}", aplicar)
    assert j['recados'] == [{'tipo': 'success', 'texto': 'Rota "Aplicada" criada com 1 ponto '
                             'de checklist. Novos nesta operação: 1 ambiente, 1 ponto com QR e '
                             '1 checklist. Falta a escala: quem faz esta rota. A confirmação '
                             'de presença começa desligada.'}]
    with app_module.app.app_context():
        rota = Rota.query.filter_by(client_id=a, nome='Aplicada').one()
        assert (rota.turno, rota.dias_semana, rota.tolerancia_min, rota.presencas_por_turno) == \
            ('Diurno', '123', 30, 0)
        assert [(i.ponto.ambiente.nome, i.horarios) for i in rota.itens] == [('Banheiro 1', '08:00')]
        assert j['destino'] == f'/novo/rotas/{rota.id}'
    j = enviar(c, f"{API}/locais/{a}/rota-pronta/{cena['pronta']}",
               {**aplicar, 'nome': 'Sem ambiente', 'incluir': []}, status=400)
    _recusa(j, 'Marque pelo menos um ambiente para aplicar.')
    assert j['destino'] == f"/novo/rotas/locais/{a}/rota-pronta?modelo={cena['pronta']}"
    with app_module.app.app_context():
        assert not Rota.query.filter_by(nome='Sem ambiente').count()
    # A rota pronta desativada não se aplica mais.
    enviar(c, f'{API}/locais/{a}/rota-pronta/{pid}', {**aplicar, 'nome': 'Desativada'}, status=404)


def test_planilha_previa_recusa_e_criar(app_module, cena):
    from facilities.rotas.models import Rota
    c = cena['gerente']
    a = cena['local']
    url = f'{API}/locais/{a}/importar-plano'
    # A prévia volta como dados (a tela desenha e oferece o "Criar").
    r = c.post(url, data={'arquivo': (io.BytesIO(_planilha()), 'PLA_TF.xlsx')},
               content_type='multipart/form-data')
    assert r.status_code == 200 and r.is_json and r.headers['Cache-Control'] == 'no-store'
    j = r.get_json()
    p = j['previa']
    assert j['chave'].startswith(f'planos/{a}/') and j['ja_existem'] == [] and j['recados'] == []
    assert (len(p['rotas']), len(p['blocos']), len(p['checklists'])) == (8, 11, 37)
    # O que a leitura não entendeu ou ajustou vai junto, em frases.
    assert any('Rota 7' in x and 'fora do turno' in x for x in p['avisos']), p['avisos']
    assert [x['nome'] for x in p['rotas']][:2] == ['Rota 1 — GALPÃO FRIO — Andar administrativo',
                                                   'Rota 2 — Galpão Frio']
    assert p['rotas'][0]['responsavel'] == 'ROSA' and not any(x['existe'] for x in p['rotas'])
    with app_module.app.app_context():
        assert Rota.query.filter_by(client_id=a).count() == 1       # a prévia não grava
    # A recusa: sem arquivo.
    j2 = enviar(c, url, {}, status=400)
    _recusa(j2, 'Escolha o arquivo .xlsx do plano de limpeza.')
    assert j2['destino'] == f'/novo/rotas/locais/{a}/importar-plano'
    # Criar: o recado e as rotas.
    j3 = enviar(c, url + '/criar', {'chave': j['chave']})
    assert frases(j3) == ['Plano importado: 8 rotas com 52 atividades. Novos nesta operação: '
                          '4 setores, 11 blocos, 11 pontos com QR e 37 checklists. Falta '
                          'a escala: quem faz cada rota.']
    assert j3['recados'][0]['tipo'] == 'success' and j3['destino'] == f'/novo/rotas/locais/{a}'
    with app_module.app.app_context():
        assert Rota.query.filter_by(client_id=a).count() == 9
    j3 = enviar(c, url + '/criar', {'chave': j['chave']}, status=400)
    assert 'Já existe nesta operação' in j3['error'] and 'Substituir as rotas que já existem' in j3['error']
    assert j3['destino'] == f'/novo/rotas/locais/{a}/importar-plano'
    with app_module.app.app_context():
        assert Rota.query.filter_by(client_id=a).count() == 9
    j3 = enviar(c, url + '/criar', {'chave': 'xpto'}, status=400)
    _recusa(j3, 'A prévia venceu. Envie a planilha de novo.')


def test_rota_atividades_escala_e_feriados(app_module, cena, auth_client):
    from app import db
    from facilities.rotas.models import Feriado, Rota, RotaEscala, RotaItem
    c = auth_client
    a = cena['local']
    form = {'turno': '1º Turno', 'hora_inicio': '06:00', 'hora_fim': '14:00', 'tolerancia_min': '20',
            'dias_semana': ['1', '3'], 'feriado_no_form': '1'}
    j = _enviar_json(c, f'{API}/locais/{a}/rotas', {**form, 'nome': 'Rota nova'})
    assert j['recados'] == [{'tipo': 'success', 'texto': 'Rota criada. Agora inclua as atividades '
                             '(ponto, checklist e horários) e escale quem executa.'}]
    with app_module.app.app_context():
        r = Rota.query.filter_by(client_id=a, nome='Rota nova').one()
        assert (r.turno, r.hora_inicio.strftime('%H:%M'), r.hora_fim.strftime('%H:%M'),
                r.tolerancia_min, r.dias_semana) == ('1º Turno', '06:00', '14:00', 20, '13')
        # O formulário veio sem a caixa "funciona em feriado": desmarcada.
        assert r.funciona_em_feriado is False and r.is_active
        rid = r.id
    assert j['destino'] == f'/novo/rotas/{rid}'
    j = enviar(c, f'{API}/locais/{a}/rotas', {**form, 'nome': 'Sem dia', 'dias_semana': []},
               status=400)
    _recusa(j, 'Escolha pelo menos um dia da semana.')
    assert j['destino'] == f'/novo/rotas/locais/{a}'
    with app_module.app.app_context():
        assert not Rota.query.filter_by(nome='Sem dia').count()
    # Editar a rota.
    j = enviar(c, f'{API}/{rid}', {**form, 'nome': 'Rota nova', 'tolerancia_min': '45'})
    _recado(j, 'Rota atualizada. Vale a partir de agora.')
    assert j['destino'] == f'/novo/rotas/{rid}'
    # Atividades: várias de uma vez, a recusa, editar; tirar e voltar.
    with app_module.app.app_context():
        from facilities.cadastros import servico as cad
        from facilities.cadastros.models import Ambiente
        amb = db.session.get(Ambiente, cena['ambiente'])
        outro = cad.salvar_ponto(fabrica.local(), None, {'nome': 'Pia', 'ambiente_id': amb.id}, None)
        db.session.commit()
        outro = outro.id
    item = {'modelo_id': str(cena['modelo']), 'horarios': '07:00, 09:00', 'tempo_previsto_min': '15'}
    j = enviar(c, f'{API}/{rid}/itens', {**item, 'ponto_id': [str(cena['ponto']), str(outro)]})
    _recado(j, '2 pontos incluídos na rota, com o mesmo checklist e os mesmos horários.')
    j = enviar(c, f'{API}/{rid}/itens',
               {**item, 'ponto_id': str(cena['ponto']), 'horarios': '99:99'}, status=400)
    _recusa(j, 'Horário "99:99": use o formato 07:00.')
    assert j['destino'] == f'/novo/rotas/{rid}'
    with app_module.app.app_context():
        assert RotaItem.query.filter_by(rota_id=rid).count() == 2
        iid = RotaItem.query.filter_by(rota_id=rid).order_by(RotaItem.id).first().id
    j = enviar(c, f'{API}/{rid}/itens/{iid}',
               {**item, 'ponto_id': str(cena['ponto']), 'horarios': '08:00'})
    _recado(j, 'Atividade atualizada.')
    for ativo, frase in (('0', 'Atividade tirada da rota.'), ('1', 'Atividade reativada.'),
                         ('0', 'Atividade tirada da rota.')):
        j = enviar(c, f'{API}/{rid}/itens/{iid}', {'ativo': ativo})
        _recado(j, frase)
        assert j['destino'] == f'/novo/rotas/{rid}'
    # A atividade de outra rota não se mexe por esta.
    enviar(c, f"{API}/{rid}/itens/{cena['item']}", {'ativo': '0'}, status=404)
    # Escala: escalar e encerrar.
    esc = {'user_id': str(cena['enc']), 'data_inicio': tempo.hoje().isoformat(), 'dias_semana': ['1']}
    j = enviar(c, f'{API}/{rid}/escalas', esc)
    _recado(j, 'Encarregada Rotina entrou na escala desta rota.')
    with app_module.app.app_context():
        eid = RotaEscala.query.filter_by(rota_id=rid).one().id
    j = enviar(c, f'{API}/{rid}/escalas/{eid}/encerrar')
    _recado(j, 'Escala de Encarregada Rotina encerrada. O que ela já fez continua com o nome '
               'dela; as tarefas que ainda não começaram passam para a escala atual.')
    # Desativar a rota.
    j = enviar(c, f'{API}/{rid}/ativo', {'ativo': '0'})
    _recado(j, 'Rota desativada: não gera mais tarefas (o histórico fica).')
    assert j['destino'] == f'/novo/rotas/{rid}'
    with app_module.app.app_context():
        r = db.session.get(Rota, rid)
        assert (r.is_active, r.tolerancia_min) == (False, 45)
        assert sorted((i.ponto_id, i.horarios, i.is_active, i.tempo_previsto_min)
                      for i in r.itens) == [(cena['ponto'], '08:00', False, 15),
                                            (outro, '07:00, 09:00', True, 15)]
        assert [(e.user_id, e.is_active, e.dias_semana) for e in r.escalas] == [
            (cena['enc'], False, '1')]
        # A rota da cena não foi tocada.
        assert db.session.get(RotaItem, cena['item']).is_active
    # Feriados: cadastrar, recusar repetido, remover.
    ano = tempo.hoje().year + 1
    j = enviar(c, f'{API}/locais/{a}/feriados', {'data': f'{ano}-03-11', 'nome': 'Fer novo'})
    assert j['recados'] == [{'tipo': 'success', 'texto': f'Fer novo (11/03/{ano}) cadastrado. As '
                             'rotas que não funcionam em feriado não geram tarefa nesse dia.'}]
    assert j['destino'] == f'/novo/rotas/locais/{a}/feriados?ano={ano}'
    j = enviar(c, f'{API}/locais/{a}/feriados', {'data': f'{ano}-03-11', 'nome': 'X'}, status=400)
    _recusa(j, f'11/03/{ano} já está cadastrado nesta operação.')
    assert j['destino'] == f'/novo/rotas/locais/{a}/feriados'
    with app_module.app.app_context():
        fid = Feriado.query.filter_by(client_id=a, nome='Fer novo').one().id
        assert not Feriado.query.filter_by(client_id=a, nome='X').count()
    j = enviar(c, f'{API}/locais/{a}/feriados/{fid}/remover')
    assert j['recados'] == [{'tipo': 'success', 'texto': 'Feriado removido.'}]
    assert j['destino'] == f'/novo/rotas/locais/{a}/feriados?ano={ano}'
    with app_module.app.app_context():
        assert db.session.get(Feriado, fid) is None
        assert db.session.get(Feriado, cena['feriado']) is not None


def test_acompanhamento_corrigir_chamado_e_ocorrencia(app_module, cena, auth_client):
    from app import db
    from facilities.rotas.models import Execucao, NaoConformidade, OcorrenciaPublica
    c = auth_client
    ex = cena['execucao']
    codigo = ler(c, f'{API}/execucoes/{ex}')['itens'][0]['codigo']
    # Corrigir: a recusa (motivo curto) e a correção.
    j = enviar(c, f'{API}/execucoes/{ex}/corrigir', {f'r_{codigo}': 'sim', 'motivo': 'x'},
               status=400)
    _recusa(j, 'Diga o motivo da correção.')
    assert j['destino'] == f'/novo/rotas/execucoes/{ex}'
    assert ler(c, f'{API}/execucoes/{ex}')['correcoes'] == []
    j = _enviar_json(c, f'{API}/execucoes/{ex}/corrigir',
                     {f'r_{codigo}': 'sim', 'motivo': 'Errei a resposta'})
    assert j['recados'] == [{'tipo': 'success', 'texto': 'Correção registrada. A resposta original continua na trilha.'}]
    assert j['destino'] == f'/novo/rotas/execucoes/{ex}'
    with app_module.app.app_context():
        [correcao] = db.session.get(Execucao, ex).correcoes
        quando = tempo.fmt(correcao.created_at)
    # A tela mostra a resposta corrigida e a original, e a trilha da correção.
    d = ler(c, f'{API}/execucoes/{ex}')
    assert d['respostas'][0] == {'codigo': codigo, 'texto': f'Pergunta {SEGREDO}', 'resposta': 'sim',
                                 'corrigida': True, 'original': 'nao'}
    assert d['correcoes'] == [{'quando': quando, 'autor': 'Administrador',
                               'motivo': 'Errei a resposta'}]
    # A não conformidade vira chamado: o destino é o chamado, na tela dos
    # chamados.
    j = enviar(c, f"{API}/nao-conformidades/{cena['nc']}/chamado")
    with app_module.app.app_context():
        ch = db.session.get(NaoConformidade, cena['nc']).chamado_id
    assert ch and j['destino'] == f'/novo/chamados/{ch}' and j['recados'] == []
    d = ler(c, f'{API}/execucoes/{ex}')
    assert d['nao_conformidades'][0]['chamado'] == f'/novo/chamados/{ch}'
    # A ocorrência do público: resolvida pelo site (a volta é o dia de hoje).
    j = enviar(c, f"{API}/ocorrencias/{cena['ocorrencia']}/resolver", {'resolucao': 'Feito'})
    assert j['recados'] == [{'tipo': 'success', 'texto': 'Ocorrência resolvida.'}]
    assert j['destino'] == f"/novo/rotas/locais/{cena['local']}/dia"
    j = enviar(c, f"{API}/ocorrencias/{cena['ocorrencia']}/resolver", {'resolucao': 'x'},
               status=400)
    _recusa(j, 'Esta ocorrência já foi resolvida.')
    [o] = ler(c, f"{API}/locais/{cena['local']}/dia")['ocorrencias']
    assert o['status'] == 'resolvida' and o['resolvida']['resolucao'] == 'Feito'
    assert o['resolvida']['quem'] == 'Administrador'
    with app_module.app.app_context():
        oc = db.session.get(OcorrenciaPublica, cena['ocorrencia'])
        assert oc.status == 'resolvida' and oc.resolucao == 'Feito'
        assert db.session.get(Execucao, ex).correcoes


def test_quem_e_de_outro_local_nao_ve_nem_altera_a(app_module, cena):
    from app import db
    from facilities.rotas.models import ChecklistModelo, Rota
    with app_module.app.app_context():
        fabrica.pessoa(app_module, 'rot.plenob@trino.com', 'pleno', locais=[LOCAL_B])
    c = fabrica.entrar(app_module, 'rot.plenob@trino.com')
    a = cena['local']
    for url in (f'/api/v1/rotas/locais/{a}', f'/api/v1/rotas/locais/{a}/dia',
                f'/api/v1/rotas/locais/{a}/feriados', f'/api/v1/rotas/locais/{a}/rota-pronta',
                f'/api/v1/rotas/locais/{a}/importar-plano', f"/api/v1/rotas/{cena['rota']}",
                f"/api/v1/rotas/modelos/{cena['modelo']}", f"/api/v1/rotas/execucoes/{cena['execucao']}"):
        r = c.get(url)
        assert r.status_code in (403, 404) and r.is_json and SEGREDO not in r.get_data(as_text=True), url
    for url, dados in ((f"/api/v1/rotas/{cena['rota']}/ativo", {'ativo': '0'}),
                       (f"/api/v1/rotas/{cena['rota']}", {'nome': 'Invasão', 'turno': 'x'}),
                       (f'/api/v1/rotas/locais/{a}/modelos', {'nome': 'Invasão'}),
                       (f"/api/v1/rotas/modelos/{cena['modelo']}", {'texto': ['Invasão']}),
                       (f"/api/v1/rotas/documentos/{cena['documento']}/retirar", {}),
                       (f"/api/v1/rotas/locais/{a}/feriados/{cena['feriado']}/remover", {}),
                       (f"/api/v1/rotas/execucoes/{cena['execucao']}/corrigir", {'motivo': 'Invasão!'}),
                       (f"/api/v1/rotas/ocorrencias/{cena['ocorrencia']}/resolver", {'resolucao': 'x'})):
        r = c.post(url, data=dados)
        assert r.status_code in (403, 404) and r.is_json, url
    d = c.get('/api/v1/rotas/inicio').get_json()
    assert a not in [x['id'] for x in d['locais']]
    with app_module.app.app_context():
        assert db.session.get(Rota, cena['rota']).is_active
        assert not ChecklistModelo.query.filter_by(nome='Invasão').count()


def test_dentro_das_telas_os_links_levam_as_telas(app_module, cena, auth_client):
    c = auth_client
    from facilities.telas.cadastros import nova
    with app_module.app.app_context():
        assert nova('/rotas/locais/1') == '/novo/rotas/locais/1'
        assert nova('/rotas/documentos/1') == '/rotas/documentos/1'
        assert nova('/rotas/fotos/1') == '/rotas/fotos/1'
        assert nova('/rotas/referencias/1/abc') == '/rotas/referencias/1/abc'
        # Fase 4a: os chamados, as demandas e a preventiva também; as fotos e os
        # PDFs dos chamados continuam no servidor.
        assert nova('/chamados/1') == '/novo/chamados/1'
        assert nova('/chamados/anexos/1') == '/chamados/anexos/1'
        assert nova('/preventiva/locais/1') == '/novo/preventiva/locais/1'
        # Fase 4b: a equipe, os materiais e as visitas do local; a foto do pedido
        # de insumo e o aplicativo do supervisor continuam onde estão.
        assert nova('/equipes/locais/1') == '/novo/equipes/locais/1'
        assert nova('/equipes/locais/1/mes?m=2026-10') == '/novo/equipes/locais/1/mes?m=2026-10'
        assert nova('/visitas/locais/1') == '/novo/visitas/locais/1'
        assert nova('/materiais/') == '/novo/materiais/'
        assert nova('/materiais/pedidos') == '/novo/materiais/pedidos'
        assert nova('/materiais/pedidos/1/foto') == '/materiais/pedidos/1/foto'
        # Fase 1d: o aplicativo do supervisor e de quem usa o material também; a
        # foto da visita continua no servidor.
        assert nova('/app/visitas/1') == '/novo/app/visitas/1'
        assert nova('/app/visitas/fotos/1') == '/app/visitas/fotos/1'
        assert nova('/app/materiais') == '/novo/app/materiais'
        assert nova('/app/equipe') == '/novo/app/equipe'
    # Fase 6b.2: o endereço antigo só leva à tela, e o menu já aponta para ela.
    r = c.get('/rotas/')
    assert r.status_code == 302 and r.headers['Location'] == '/novo/rotas/'
    menu = [i['url'] for g in ler(c, '/api/v1/eu')['menu'] for i in g['itens']]
    assert '/novo/rotas/' in menu and '/novo/rotas/biblioteca' in menu
    assert not any(u.startswith('/rotas') for u in menu)
    # Os cadastros levam à rotina.
    a = cena['local']
    d = ler(c, f'/api/v1/cadastros/novo-contrato/{a}/estrutura')
    assert d['links']['rotas'] == f'/novo/rotas/locais/{a}'
    assert d['links']['importar'] == f'/novo/rotas/locais/{a}/importar-plano'


# ── Correções dos defeitos achados na Fase 3b ─────────────────────────────

def _form_da_rota_pronta(d):
    """O formulário da rota pronta como a tela manda: os campos com o que a
    API entregou, linha a linha (o tempo previsto vai num campo escondido)."""
    m, linhas = d['modelo'], d['linhas']
    return {'nome': m['nome'], 'segmento': m['segmento'], 'descricao': m['descricao'],
            'turno': m['turno'], 'hora_inicio': m['inicio'], 'hora_fim': m['fim'],
            'tolerancia_min': str(m['tolerancia_min']), 'dias_semana': list(m['dias_semana']),
            'setor': [ln['setor'] for ln in linhas],
            'ambiente': [ln['ambiente'] for ln in linhas],
            'checklist_id': ['' if ln['checklist_id'] is None else str(ln['checklist_id'])
                             for ln in linhas],
            'horarios': [ln['horarios'] for ln in linhas],
            'quantidade': [str(ln['quantidade']) for ln in linhas],
            'tempo_previsto_min': [str(ln['tempo_previsto_min']) for ln in linhas]}


def _form_de_aplicar(d):
    """O formulário de aplicar a rota pronta como a tela manda: a prévia que
    a API entregou, com todas as linhas marcadas."""
    m, linhas = d['modelo'], d['linhas']
    return {'nome': m['nome'], 'turno': m['turno'], 'hora_inicio': m['inicio'],
            'hora_fim': m['fim'], 'tolerancia_min': str(m['tolerancia_min']),
            'dias_semana': list(m['dias_semana']),
            'incluir': [str(i) for i in range(len(linhas))],
            'setor': [ln['setor'] for ln in linhas],
            'ambiente': [ln['ambiente'] for ln in linhas],
            'checklist_id': [str(ln['checklist_id']) for ln in linhas],
            'horarios': [ln['horarios'] for ln in linhas],
            'tempo_previsto_min': [str(ln['tempo_previsto_min']) for ln in linhas]}


def test_salvar_e_aplicar_rota_pronta_mantem_o_tempo_previsto(app_module, cena, auth_client):
    """O formulário da rota pronta não tem campo visível para o tempo
    previsto: antes, salvar (ou aplicar no local) devolvia cada linha ao
    padrão do tipo de ambiente. Agora a tela recebe o tempo nas linhas e manda
    de volta do mesmo jeito."""
    from app import db
    from facilities.rotas.models import Rota, RotaModelo
    c, rmid = auth_client, cena['pronta']
    with app_module.app.app_context():
        db.session.get(RotaModelo, rmid).itens[0].tempo_previsto_min = 47
        db.session.commit()
    d = ler(c, f'{API}/biblioteca/rotas/{rmid}')
    assert d['linhas'][0]['tempo_previsto_min'] == 47
    form = _form_da_rota_pronta(d)
    assert form['tempo_previsto_min'][0] == '47'
    j = enviar(c, f'{API}/biblioteca/rotas/{rmid}', form)
    assert frases(j) == ['Rota pronta "Rota pronta de teste" salva. As operações que já '
                         'aplicaram não mudam.']
    with app_module.app.app_context():
        m = db.session.get(RotaModelo, rmid)
        assert [(i.ambiente, i.quantidade, i.tempo_previsto_min) for i in m.itens] == [
            ('Banheiro', 2, 47)]
    # Aplicar no local: a prévia leva o tempo da linha, e a rota criada também.
    d = ler(c, f"{API}/locais/{cena['local']}/rota-pronta?modelo={rmid}")
    form = _form_de_aplicar(d)
    assert form['tempo_previsto_min'] == ['47', '47']          # quantidade 2
    form['nome'] = 'Rota aplicada com tempo'
    enviar(c, f"{API}/locais/{cena['local']}/rota-pronta/{rmid}", form)
    with app_module.app.app_context():
        rota = Rota.query.filter_by(nome='Rota aplicada com tempo').one()
        assert [i.tempo_previsto_min for i in rota.itens] == [47, 47]


def test_resolver_ocorrencia_volta_para_o_dia_que_estava_aberto(app_module, cena, auth_client):
    """A ocorrência em aberto aparece em todos os dias; resolvida a partir de
    um dia passado, a tela volta para aquele dia (antes, ia para hoje)."""
    from app import db
    from facilities.rotas.models import OcorrenciaPublica
    c, cid, oid = auth_client, cena['local'], cena['ocorrencia']
    ontem = (tempo.hoje() - timedelta(days=1)).isoformat()
    # O dia de ontem traz a ocorrência em aberto e a data, que a tela manda
    # de volta junto com o "Resolvida".
    d = ler(c, f'{API}/locais/{cid}/dia?data={ontem}')
    assert d['data'] == ontem and [o['id'] for o in d['ocorrencias']] == [oid]
    assert d['ocorrencias'][0]['status'] == 'aberta' and d['pode_atender']
    # Um dia que não é data é recusado INTEIRO, com o motivo, antes de agir
    # (``tempo.ler_dia``: data inválida nunca vira hoje) — a ocorrência segue
    # em aberto.
    j = enviar(c, f'{API}/ocorrencias/{oid}/resolver', {'resolucao': 'x', 'data': 'ontem'},
               status=400)
    assert j['error'] == ('A data da página “ontem” não é uma data válida. Escolha a data no '
                          'calendário (dia, mês e ano) e tente de novo.')
    with app_module.app.app_context():
        oc = db.session.get(OcorrenciaPublica, oid)
        assert (oc.status, oc.resolucao) == ('aberta', None)
    j = _enviar_json(c, f'{API}/ocorrencias/{oid}/resolver', {'resolucao': 'Feito', 'data': d['data']})
    assert frases(j) == ['Ocorrência resolvida.']
    assert j['destino'] == f'/novo/rotas/locais/{cid}/dia?data={ontem}'
    with app_module.app.app_context():
        oc = db.session.get(OcorrenciaPublica, oid)
        assert (oc.status, oc.resolucao) == ('resolvida', 'Feito')
    # Sem o dia: hoje, como antes.
    j = enviar(c, f'{API}/ocorrencias/{oid}/resolver', {'resolucao': 'x'}, status=400)
    _recusa(j, 'Esta ocorrência já foi resolvida.')
    assert j['destino'] == f'/novo/rotas/locais/{cid}/dia'


def test_copiar_com_id_que_nao_e_numero_e_nao_encontrado(app_module, cena, auth_client):
    """Antes, ``modelo_id`` que não é número dava erro do servidor (500)."""
    from facilities.rotas.models import ChecklistModelo
    a = cena['local']
    for bruto in ('abc', ''):
        j = enviar(auth_client, f'{API}/locais/{a}/copiar', {'modelo_id': bruto}, status=404)
        assert j['error']
    with app_module.app.app_context():
        assert not ChecklistModelo.query.filter(ChecklistModelo.client_id == a,
                                                ChecklistModelo.origem_id.isnot(None)).count()
