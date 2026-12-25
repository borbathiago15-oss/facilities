"""Passagem de Turno: o que a tela DIZ — nomes, caminhos, plurais e botões.

Nada aqui muda conta nenhuma. O que se prova é o que quem usa lê:

* O CAMINHO NO TOPO diz onde a pessoa está. Todas as telas da passagem (e a
  Torre) mostravam "Dashboard", o padrão do ``base.html`` — e no celular é a
  única palavra que sobra na barra.
* O NOME ANTIGO SAIU. "Diário Operacional" ainda aparecia no sobretítulo da
  Nova passagem, nas duas faixas do PDF e no nome do arquivo baixado (que
  ainda saía "CD-Eletro---PB", com hífens repetidos).
* O PDF É DO QUE ESTÁ NA TELA. Com uma área escolhida, "Baixar PDF" baixava
  o relatório do contrato inteiro.
* O BOTÃO SÓ APARECE PARA QUEM PODE USÁ-LO. O Visualizador lê a Passagem e
  abre Plano de Ação: via "Abrir PDCA" e "marcar resolvida", clicava e
  recebia 403.
* O SISTEMA SABE CONTAR. "1 turno(s) encerrado(s)", "0 dia(s)", "há 0h",
  "slas críticos": cada um, sozinho, é pequeno; juntos dizem ao leitor que
  ninguém revisou a tela.

As telas são as de React (Fase 6b.2: as páginas do servidor saíram). O que
elas ESCREVEM — o caminho no topo, o plural, o "agora", o rótulo do botão —
é conferido lá (vitest, ``frontend/src/passagem``). Aqui fica o que o
SERVIDOR entrega para a tela escrever certo: o endereço do PDF com a área
escolhida, quem pode cada ação, os números com a casa decimal, as contagens
— lidos na API das telas (``/api/v1/passagem/...``) — e o PDF, que continua
saindo do servidor. Os testes de texto seguram o que é combinado entre a
tela e um arquivo do servidor (o ``app.css``, o service worker, a fila sem
internet): decisões que uma edição distraída de um dos lados desfaria.
"""
import io
import json
import os
from datetime import datetime, time, timedelta

import pytest

from tests import fabrica
from tests.conftest import TEST_ADMIN_PASSWORD
from facilities import tempo

RAIZ = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


# ── Cenário ──────────────────────────────────────────────────────────────

@pytest.fixture()
def contrato(app_module):
    """Um contrato com um modelo de uma rotina obrigatória e dois turnos."""
    from facilities.passagem.models import DiarioConfiguracao

    with app_module.app.app_context():
        cliente = app_module.Client.query.order_by(app_module.Client.id).first()
        admin = app_module.User.query.filter_by(
            email='admin@grupotrino.com.br').first()
        cfg = DiarioConfiguracao(
            client_id=cliente.id, nome='Expedição — passagem',
            turnos_json=json.dumps([{'nome': 'T1'}, {'nome': 'T2'}]),
            campos_json='[]',
            atividades_json=json.dumps([{'nome': 'Conferência da doca',
                                         'codigo': 'doca',
                                         'obrigatorio': True}]),
            tipos_ocorrencia_json=json.dumps([{'nome': 'Avaria'}]),
            ativo=True, created_by=admin.id)
        app_module.db.session.add(cfg)
        app_module.db.session.commit()
        return {'client_id': cliente.id, 'config_id': cfg.id,
                'user_id': admin.id, 'cliente': cliente.name}


@pytest.fixture()
def mestre(app_module):
    c = app_module.app.test_client()
    c.post('/login', data={'email': 'admin@grupotrino.com.br',
                           'password': TEST_ADMIN_PASSWORD})
    return c


@pytest.fixture()
def visualizador(app_module, contrato):
    """A diretoria: lê tudo, trabalha nas Ferramentas, não grava na Passagem."""
    with app_module.app.app_context():
        from app import Client, db
        u = app_module.User.query.filter_by(email='diretoria.vis@trino.com').first()
        if u is None:
            u = app_module.User(name='Diretoria Visualizadora',
                                email='diretoria.vis@trino.com')
            db.session.add(u)
        u.role = 'visualizador'
        u.is_active = True
        u.is_deleted = False
        u.must_change_password = False
        u.permissions_json = '[]'
        u.set_password('senha12345')
        db.session.flush()
        u.clients = [Client.query.get(contrato['client_id'])]
        db.session.commit()
    c = app_module.app.test_client()
    c.post('/login', data={'email': 'diretoria.vis@trino.com',
                           'password': 'senha12345'})
    return c


def _turno(app_module, contrato, dia, nome='T1', cumpriu=True,
           status='encerrado'):
    from facilities.passagem.models import DiarioTurno
    t = DiarioTurno(
        client_id=contrato['client_id'], configuracao_id=contrato['config_id'],
        data_turno=dia, turno=nome, status=status,
        dados_json=json.dumps({'atividade:doca': {'concluido': cumpriu}}),
        created_by=contrato['user_id'],
        submitted_at=datetime.utcnow() if status == 'encerrado' else None)
    app_module.db.session.add(t)
    app_module.db.session.flush()
    return t


def _pendencia_da_gestao(app_module, contrato, titulo, criada_ha=timedelta(0),
                         prioridade='media', resolvida=False):
    """Pendência aberta pela gestão (sem turno de origem)."""
    from facilities.passagem.models import DiarioPendencia
    criada = datetime.utcnow() - criada_ha
    p = DiarioPendencia(
        client_id=contrato['client_id'], titulo=titulo, prioridade=prioridade,
        status='resolvida' if resolvida else 'aberta',
        created_by=contrato['user_id'], created_at=criada,
        resolved_at=datetime.utcnow() if resolvida else None,
        resolved_by=contrato['user_id'] if resolvida else None,
        resolucao='Trocada a mangueira.' if resolvida else None)
    app_module.db.session.add(p)
    app_module.db.session.flush()
    return p


def _passou_por(app_module, pendencia, turnos):
    """A trilha: a pendência atravessou estes turnos."""
    from facilities.passagem.models import DiarioPendenciaEvento
    for t in turnos:
        app_module.db.session.add(DiarioPendenciaEvento(
            pendencia_id=pendencia.id, turno_id=t.id, tipo='recebida',
            created_by=pendencia.created_by))
    app_module.db.session.flush()


def _codigo_js(nome):
    """O JS sem os comentários de linha — que citam de propósito o texto
    antigo para explicar por que ele saiu."""
    with open(os.path.join(RAIZ, 'facilities', 'static', 'js', nome), encoding='utf-8') as f:
        return '\n'.join(l for l in f.read().splitlines()
                         if not l.lstrip().startswith('//'))


def _codigo_da_tela(nome):
    """A tela de React (``frontend/src/passagem``), sem os comentários de linha."""
    with open(os.path.join(RAIZ, 'frontend', 'src', 'passagem', nome), encoding='utf-8') as f:
        return '\n'.join(l for l in f.read().splitlines()
                         if not l.lstrip().startswith('//'))


def _css():
    with open(os.path.join(RAIZ, 'facilities', 'static', 'css', 'app.css'),
              encoding='utf-8') as f:
        return f.read()


def _painel(c, contrato, **recorte):
    """O painel da gestão, como a tela o recebe (``/api/v1/passagem/painel``)."""
    busca = ''.join(f'&{k}={v}' for k, v in recorte.items())
    return fabrica.ler(c, f'/api/v1/passagem/painel?client_id={contrato["client_id"]}{busca}')


def _relatorio(c, contrato, **recorte):
    """O fechamento do mês (``/api/v1/passagem/relatorio-mensal``)."""
    busca = ''.join(f'&{k}={v}' for k, v in recorte.items())
    return fabrica.ler(c, '/api/v1/passagem/relatorio-mensal'
                          f'?client_id={contrato["client_id"]}{busca}')


# ── O caminho no topo ────────────────────────────────────────────────────

def test_a_nova_passagem_volta_para_o_painel_do_mesmo_contrato(mestre, contrato):
    """O nível de cima do caminho ("Passagem de Turno") volta para o painel
    do MESMO contrato: o endereço sai do servidor, a tela só o usa."""
    d = fabrica.ler(mestre, f'/api/v1/passagem/turno?client_id={contrato["client_id"]}')
    assert d['client_id'] == contrato['client_id']
    assert d['links']['painel'] == f'/novo/passagem-de-turno/?client_id={contrato["client_id"]}'


# ── O nome antigo ────────────────────────────────────────────────────────

@pytest.fixture()
def contrato_cd_eletro(app_module, contrato):
    """O contrato com o nome que produzia "CD-Eletro---PB" no arquivo.

    O cliente é do seed (sobrevive entre testes): o nome volta ao fim.
    """
    with app_module.app.app_context():
        c = app_module.Client.query.get(contrato['client_id'])
        antigo = c.name
        c.name = 'CD Eletro - PB'
        app_module.db.session.commit()
    yield contrato
    with app_module.app.app_context():
        c = app_module.Client.query.get(contrato['client_id'])
        c.name = antigo
        app_module.db.session.commit()


def test_o_pdf_baixa_com_o_nome_novo_e_sem_hifen_repetido(mestre, contrato_cd_eletro):
    r = mestre.get('/passagem-de-turno/relatorio-mensal'
                   f'?client_id={contrato_cd_eletro["client_id"]}'
                   '&mes=10&ano=2026&format=pdf')
    assert r.status_code == 200
    disp = r.headers.get('Content-Disposition', '')
    assert 'Passagem-de-Turno-CD-Eletro-PB-10-2026.pdf' in disp
    assert '--' not in disp and 'Diario' not in disp


def test_o_pdf_com_area_leva_a_area_no_nome(app_module, mestre, contrato_cd_eletro):
    from facilities.passagem.models import DiarioArea
    with app_module.app.app_context():
        a = DiarioArea(client_id=contrato_cd_eletro['client_id'],
                       nome='Doca 2 - Norte', ativo=True)
        app_module.db.session.add(a)
        app_module.db.session.commit()
        area_id = a.id
    r = mestre.get('/passagem-de-turno/relatorio-mensal'
                   f'?client_id={contrato_cd_eletro["client_id"]}'
                   f'&area_id={area_id}&mes=10&ano=2026&format=pdf')
    disp = r.headers.get('Content-Disposition', '')
    assert 'Passagem-de-Turno-CD-Eletro-PB-Doca-2-Norte-10-2026.pdf' in disp


def test_o_pdf_traz_passagem_de_turno_nas_faixas(app_module, mestre, contrato):
    from pypdf import PdfReader
    with app_module.app.app_context():
        _turno(app_module, contrato, tempo.hoje())
        app_module.db.session.commit()
    r = mestre.get('/passagem-de-turno/relatorio-mensal'
                   f'?client_id={contrato["client_id"]}&format=pdf')
    texto = '\n'.join((p.extract_text() or '')
                      for p in PdfReader(io.BytesIO(r.data)).pages)
    assert 'PASSAGEM DE TURNO' in texto
    # Capa e faixa do topo das páginas: as duas largaram o nome antigo.
    assert 'PASSAGEM DE TURNO · RELATÓRIO EXECUTIVO MENSAL' in texto
    assert 'OPERACIONAL' not in texto


# ── O PDF é do que está na tela ──────────────────────────────────────────

def _endereco_do_pdf(c, contrato, **recorte):
    """Para onde aponta o "Baixar PDF" da tela (``links.pdf`` do relatório)."""
    return _relatorio(c, contrato, **recorte)['links']['pdf']


def test_baixar_pdf_leva_a_area_escolhida(app_module, mestre, contrato):
    from facilities.passagem.models import DiarioArea
    with app_module.app.app_context():
        a = DiarioArea(client_id=contrato['client_id'], nome='Expedição',
                       ativo=True)
        app_module.db.session.add(a)
        app_module.db.session.commit()
        area_id = a.id
    href = _endereco_do_pdf(mestre, contrato, area_id=area_id)
    assert href.startswith('/passagem-de-turno/relatorio-mensal?')
    assert 'format=pdf' in href
    assert f'area_id={area_id}' in href
    # E é o PDF da área que esse endereço entrega (o nome dela vai no arquivo).
    r = mestre.get(href)
    assert r.status_code == 200 and r.mimetype == 'application/pdf'
    assert 'Expedi' in r.headers['Content-Disposition']


def test_baixar_pdf_sem_area_nao_inventa_area(app_module, mestre, contrato):
    from facilities.passagem.models import DiarioArea
    with app_module.app.app_context():
        app_module.db.session.add(DiarioArea(client_id=contrato['client_id'],
                                             nome='Expedição', ativo=True))
        app_module.db.session.commit()
    href = _endereco_do_pdf(mestre, contrato)
    assert 'format=pdf' in href
    assert 'area_id' not in href
    r = mestre.get(href)
    assert r.status_code == 200 and r.mimetype == 'application/pdf'
    assert 'Expedi' not in r.headers['Content-Disposition']


# ── O botão só aparece para quem pode usá-lo ─────────────────────────────

@pytest.fixture()
def painel_com_acao(app_module, contrato):
    """Uma ocorrência no período e uma pendência de prioridade alta."""
    from facilities.passagem.models import DiarioOcorrencia
    with app_module.app.app_context():
        t = _turno(app_module, contrato, tempo.hoje())
        app_module.db.session.add(DiarioOcorrencia(
            client_id=contrato['client_id'], turno_id=t.id, tipo='Avaria',
            descricao='Palete tombado na doca 3.', status='aberta',
            created_by=contrato['user_id']))
        p = _pendencia_da_gestao(app_module, contrato, 'Doca 3 interditada',
                                 prioridade='alta')
        app_module.db.session.commit()
        return {'pendencia_id': p.id}


def test_o_visualizador_nao_ve_abrir_pdca_nem_marcar_resolvida(
        visualizador, contrato, painel_com_acao):
    d = _painel(visualizador, contrato)
    # O painel abre e mostra o que há para ver...
    assert [o['descricao'] for o in d['dados']['ocorrencias']] == [
        'Palete tombado na doca 3.']
    assert [x['titulo'] for x in d['dados']['criticas']] == ['Doca 3 interditada']
    # ...mas não oferece as duas ações que dariam 403 no clique: a tela só
    # desenha "Abrir chamado" com ``pode_chamado`` e "marcar resolvida" com
    # ``pode_gravar``.
    assert d['pode_chamado'] is False
    assert d['pode_gravar'] is False


def test_e_o_403_que_o_botao_escondia_e_real(visualizador, painel_com_acao):
    """A razão de esconder: a rota recusa o Visualizador."""
    r = visualizador.post(
        f'/passagem-de-turno/api/pendencias/{painel_com_acao["pendencia_id"]}/resolver',
        json={'resolucao': 'Feito.'})
    assert r.status_code == 403


def test_o_master_continua_vendo_as_duas_acoes(mestre, contrato, painel_com_acao):
    d = _painel(mestre, contrato)
    assert d['pode_chamado'] is True
    assert d['pode_gravar'] is True
    # E há onde usá-las: a ocorrência ainda sem chamado ("Abrir chamado", e
    # não "Ver OS") e a pendência crítica em aberto ("marcar resolvida").
    assert [o['chamado'] for o in d['dados']['ocorrencias']] == [None]
    assert [x['id'] for x in d['dados']['criticas']] == [painel_com_acao['pendencia_id']]


# ── O painel sabe contar ─────────────────────────────────────────────────

def test_raio_x_mostra_uma_casa_decimal(app_module, mestre, contrato):
    """18 de 19 é 94,7% — abaixo da meta. Arredondado, virava "95%"."""
    hoje = tempo.hoje()
    with app_module.app.app_context():
        for i in range(19):
            _turno(app_module, contrato, hoje - timedelta(days=i),
                   cumpriu=(i != 0))
        app_module.db.session.commit()
    [rotina] = _painel(mestre, contrato, periodo='30d')['dados']['rotinas']
    assert (rotina['nome'], rotina['cumprida'], rotina['exigida']) == (
        'Conferência da doca', 18, 19)
    # O número vai com a casa decimal (a tela escreve "94,7%"), e a faixa é
    # a do número real: abaixo da meta.
    assert rotina['pct'] == 94.7
    assert rotina['faixa'] == 'alerta'


def test_pendencia_que_acabou_de_entrar_diz_agora(app_module, mestre, contrato):
    with app_module.app.app_context():
        _pendencia_da_gestao(app_module, contrato, 'Empilhadeira 4 parada',
                             prioridade='alta')
        app_module.db.session.commit()
    [p] = _painel(mestre, contrato)['dados']['criticas']
    assert p['titulo'] == 'Empilhadeira 4 parada'
    # Zero dia e zero hora: é com isto que a tela escreve "agora", e não
    # "há 0h" (``idade`` em frontend/src/passagem/gestao.ts).
    assert (p['dias'], p['horas']) == (0, 0)
    # De prioridade alta e ainda não vencida: a etiqueta é a de alerta.
    assert (p['alta'], p['vencida']) == (True, False)


def test_o_painel_conta_um_turno_uma_ocorrencia_e_uma_atividade(app_module, mestre,
                                                               contrato):
    """As contagens com que a tela escreve, no singular, "1 turno encerrado
    no recorte", "1 ocorrência ÷ 1 turno" e "1 de 1 atividade"."""
    from facilities.passagem.models import DiarioOcorrencia
    with app_module.app.app_context():
        t = _turno(app_module, contrato, tempo.hoje())
        app_module.db.session.add(DiarioOcorrencia(
            client_id=contrato['client_id'], turno_id=t.id, tipo='Avaria',
            descricao='Uma só.', status='aberta', created_by=contrato['user_id']))
        app_module.db.session.commit()
    d = _painel(mestre, contrato, periodo='hoje')['dados']
    assert d['n_turnos'] == 1
    assert (d['indice_ocorrencias']['ocorrencias'], d['indice_ocorrencias']['turnos']) == (1, 1)
    assert (d['aderencia']['cumpridas'], d['aderencia']['exigidas']) == (1, 1)


# ── O relatório sabe contar ──────────────────────────────────────────────

def test_o_relatorio_conta_os_turnos_e_os_dias_de_cada_pendencia(app_module, mestre,
                                                                contrato):
    """As contagens com que a tela escreve "passou por 2 turnos" / "passou
    por 1 turno" e, na coluna Parada, "há 5 dias" / "hoje"."""
    hoje = tempo.hoje()
    # Aberta ao meio-dia (de Brasília) de cinco dias atrás: hora fixa, para
    # a conta dos dias não depender da hora em que o teste roda.
    ha_cinco_dias = datetime.utcnow() - tempo.para_utc(hoje - timedelta(days=5),
                                                       time(12, 0))
    with app_module.app.app_context():
        turnos = [_turno(app_module, contrato, hoje, nome)
                  for nome in ('T1', 'T2')]
        # Uma que atravessou dois turnos e uma que atravessou um só.
        velha = _pendencia_da_gestao(app_module, contrato, 'Rampa 2 quebrada',
                                     criada_ha=ha_cinco_dias)
        _passou_por(app_module, velha, turnos)
        nova = _pendencia_da_gestao(app_module, contrato, 'Etiqueta faltando')
        _passou_por(app_module, nova, turnos[:1])
        app_module.db.session.commit()
    linhas = {x['titulo']: x for x in
              _relatorio(mestre, contrato)['rel']['pendencias']['lista_em_aberto']}
    assert sorted(linhas) == ['Etiqueta faltando', 'Rampa 2 quebrada']
    # Uma atravessou dois turnos; a outra, um só.
    assert linhas['Rampa 2 quebrada']['passagens'] == 2
    assert linhas['Etiqueta faltando']['passagens'] == 1
    # A aberta agora não é "0 dia(s)": é de hoje (zero dia). A velha, há 5.
    assert linhas['Etiqueta faltando']['dias'] == 0
    assert linhas['Rampa 2 quebrada']['dias'] == 5


def test_celulas_compostas_do_bloco_3_empilham_no_celular():
    """Pendência e Turno têm vários filhos; no cartão do celular eles
    empilham (`cel-pilha`) em vez de virar colunas espremidas. A tela marca
    as duas células; a regra que as empilha é a do ``app.css`` do servidor."""
    tela = _codigo_da_tela('Relatorio.tsx')
    assert 'className="small cel-pilha" data-rot="Pendência"' in tela
    assert 'className="small cel-pilha" data-rot="Turno"' in tela
    assert '.tab-cartao td.cel-pilha { display: block; }' in _css()


# ── Configuração ─────────────────────────────────────────────────────────

def test_a_lista_de_modelos_recebe_as_contagens(mestre, contrato):
    """As contagens com que a tela escreve "1 pergunta · 2 turnos · 0 turnos
    lançados" — o número de usos vem como NÚMERO, por modelo (o aviso de
    uso não o pesca mais do texto da linha)."""
    d = fabrica.ler(mestre, f'/api/v1/passagem/configuracao?client_id={contrato["client_id"]}')
    [m] = d['configs']
    assert (m['id'], m['nome']) == (contrato['config_id'], 'Expedição — passagem')
    assert [p['nome'] for p in m['perguntas']] == ['Conferência da doca']
    assert m['turnos'] == [{'nome': 'T1'}, {'nome': 'T2'}]
    # Nenhum turno lançado: o modelo não entra em ``usos`` (a tela lê zero).
    assert d['usos'] == {}


# ── Torre de Comando ─────────────────────────────────────────────────────


# ── Sino ─────────────────────────────────────────────────────────────────


# ── A nova passagem: nome de quem anota e o "×" ──────────────────────────

def test_a_passagem_entrega_o_nome_de_quem_anota(app_module, mestre, contrato):
    with app_module.app.app_context():
        nome = app_module.User.query.filter_by(
            email='admin@grupotrino.com.br').one().name
    d = fabrica.ler(mestre, f'/api/v1/passagem/turno?client_id={contrato["client_id"]}')
    assert nome and d['usuario']['nome'] == nome


def test_a_tela_da_passagem_mostra_o_nome_e_remove_sem_caixa_vermelha():
    tela = _codigo_da_tela('Passagem.tsx')
    # "— agora" ganhou o nome de quem anotou: o que o servidor entrega acima.
    assert "(dados.usuario.nome || '').trim()" in tela
    # O "×" virou o link "Remover" no celular, nas duas listas.
    assert tela.count('<BotaoRemover classeDaLinha="pending-row"') == 1
    assert tela.count('<BotaoRemover classeDaLinha="occurrence-row"') == 1
    assert '<span className="dt-remover-txt">Remover</span>' in tela
    assert '.dt-linha-remover .dt-remover-txt { display: inline; }' in _css()


# ── Sem internet: o que a tela promete ───────────────────────────────────

def test_a_caixa_de_guardado_nao_promete_envio_com_a_tela_fechada():
    """Não há envio em segundo plano: o SW não tem 'sync', e a fila só roda
    com o sistema aberto. "Pode fechar a tela" era promessa falsa."""
    sw = open(os.path.join(RAIZ, 'facilities', 'static', 'pwa', 'sw.js'), encoding='utf-8').read()
    assert "'sync'" not in sw          # se um dia tiver, este texto pode mudar
    tela = _codigo_da_tela('Passagem.tsx')
    assert 'pode fechar a tela' not in tela
    assert 'com o sistema aberto neste' in tela
    # E a caixa vira "Enviado" quando a fila confirma.
    assert "addEventListener('trino-fila:enviado'" in tela


def test_a_fila_separa_falta_de_rede_de_falta_de_sessao():
    """Sem sinal, o item dizia "Aguardando você entrar no sistema"."""
    js = _codigo_js('fila-offline.js')
    sessao = js[js.index('function sessao()'):]
    sessao = sessao[:sessao.index('function avisarEnviado')]
    # Falha de rede e resposta que não é o JSON do servidor → 'rede'.
    assert sessao.count("{situacao: 'rede'}") >= 3
    assert "{situacao: 'sessao'}" in sessao
    fila = js[js.index('function enviarPendentes'):]
    assert "quem.situacao === 'rede'" in fila
    assert "new CustomEvent('trino-fila:enviado'" in js
