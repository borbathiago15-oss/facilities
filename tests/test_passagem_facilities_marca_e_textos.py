"""Passagem de Turno com a cara e a língua do Facilities.

A Passagem veio do Trino Intelligence, e vieram junto restos que o piso lê:

* a MARCA antiga — o sobretítulo do painel, o rodapé do relatório mensal e
  o logo da capa do PDF (o arquivo de logo da casa traz o nome do outro
  sistema por extenso);
* o "Master", perfil que no Facilities se chama administrador — e a tela
  mandava o encarregado pedir a ele, sem dizer que o gestor do contrato
  também configura;
* "carteira", palavra de quem já conhece o sistema;
* o cabeçalho da nova passagem que dizia "Encarregado" para qualquer um.

E duas coisas que a pessoa no posto precisa ver:

* a confirmação depois de encerrar (o painel é longo no celular, e nada
  dizia que o encerramento tinha entrado);
* o aviso dos envios guardados ao tocar em "Sair" — que no Facilities é um
  formulário POST, e não o link GET do Trino que a fila conhecia.
"""
import ast
import io
import json
import os
import re
import uuid

import pytest

from tests.conftest import TEST_ADMIN_PASSWORD
from tests.fabrica import ler
from facilities import tempo

RAIZ = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
PALAVRAS_PROIBIDAS = ('Master', 'Trino Intelligence', 'Torre de Comando', 'PDCA',
                      'carteira')


def _js(nome):
    """O JS sem as linhas de comentário — que citam o texto antigo de propósito."""
    with open(os.path.join(RAIZ, 'facilities', 'static', 'js', nome), encoding='utf-8') as f:
        return '\n'.join(l for l in f.read().splitlines()
                         if not l.lstrip().startswith('//'))


@pytest.fixture()
def contrato(app_module):
    from facilities.passagem.models import DiarioConfiguracao
    with app_module.app.app_context():
        cliente = app_module.Client.query.order_by(app_module.Client.id).first()
        admin = app_module.User.query.filter_by(email='admin@grupotrino.com.br').first()
        cfg = DiarioConfiguracao(
            client_id=cliente.id, nome='Limpeza — rotina do turno',
            turnos_json=json.dumps([{'nome': '1º Turno'}, {'nome': '2º Turno'}]),
            campos_json='[]',
            atividades_json=json.dumps([{'nome': 'Sanitários abastecidos',
                                         'codigo': 'sanitarios', 'obrigatorio': True}]),
            tipos_ocorrencia_json=json.dumps([{'nome': 'Vazamento'}]),
            ativo=True, created_by=admin.id)
        app_module.db.session.add(cfg)
        app_module.db.session.commit()
        return {'cid': cliente.id, 'cfg': cfg.id, 'admin': admin.id}


@pytest.fixture()
def mestre(app_module):
    c = app_module.app.test_client()
    c.post('/login', data={'email': 'admin@grupotrino.com.br',
                           'password': TEST_ADMIN_PASSWORD})
    return c


@pytest.fixture()
def pessoas(app_module):
    """Cria gente sob medida; ao fim, desativa (não apaga: turnos e avisos
    lançados por ela ainda apontam para o cadastro até a limpeza do teste)."""
    criadas = []

    def criar(nome, role, client_ids=()):
        with app_module.app.app_context():
            from app import Client, db
            u = app_module.User(name=nome, email=f'{uuid.uuid4().hex[:10]}@marca.test',
                                role=role, must_change_password=False)
            u.set_password('senha12345')
            u.clients = [db.session.get(Client, cid) for cid in client_ids]
            db.session.add(u)
            db.session.commit()
            criadas.append(u.id)
            c = app_module.app.test_client()
            c.post('/login', data={'email': u.email, 'password': 'senha12345'})
            return u.id, c

    yield criar
    with app_module.app.app_context():
        from app import db
        for uid in criadas:
            u = db.session.get(app_module.User, uid)
            u.is_active, u.is_deleted, u.clients = False, True, []
        db.session.commit()


# ── A marca ──────────────────────────────────────────────────────────────

def _sem_a_marca_antiga(c, tela, api):
    """A casca da tela e a leitura dela, sem o nome do outro sistema; devolve
    o que a tela recebe."""
    casca = c.get(tela)
    assert casca.status_code == 200
    assert 'intelligence' not in casca.get_data(as_text=True).lower()
    r = c.get(api)
    assert r.status_code == 200
    assert 'intelligence' not in r.get_data(as_text=True).lower()
    return r.get_json()


def test_o_painel_nao_tem_mais_a_marca_antiga(mestre, contrato):
    busca = f'?client_id={contrato["cid"]}'
    d = _sem_a_marca_antiga(mestre, '/novo/passagem-de-turno/' + busca,
                            '/api/v1/passagem/painel' + busca)
    # O sobretítulo do painel é o nome do sistema (a tela o escreve em
    # maiúsculas: "TRINO FACILITIES").
    assert d['nome_do_sistema'] == 'Trino Facilities'


def test_o_relatorio_mensal_nao_tem_mais_a_marca_antiga(mestre, contrato):
    busca = f'?client_id={contrato["cid"]}'
    d = _sem_a_marca_antiga(mestre, '/novo/passagem-de-turno/relatorio-mensal' + busca,
                            '/api/v1/passagem/relatorio-mensal' + busca)
    # O rodapé do relatório ("Grupo Trino · Trino Facilities — documento
    # confidencial…") leva o nome do sistema que o servidor manda.
    assert d['nome_do_sistema'] == 'Trino Facilities'
    # A marca é texto — o arquivo de logo traz o nome do outro sistema: o
    # relatório não recebe imagem nenhuma para o cabeçalho.
    assert not [k for k in list(d) + list(d['rel']) + list(d['links'])
                if 'logo' in k or 'imagem' in k]


def test_o_pdf_tem_a_marca_em_texto_e_nenhuma_imagem(app_module, mestre, contrato):
    from pypdf import PdfReader
    r = mestre.get('/passagem-de-turno/relatorio-mensal'
                   f'?client_id={contrato["cid"]}&format=pdf')
    assert r.status_code == 200
    leitor = PdfReader(io.BytesIO(r.data))
    texto = '\n'.join((p.extract_text() or '') for p in leitor.pages)
    assert 'GRUPO TRINO · FACILITIES' in texto
    assert 'intelligence' not in texto.lower()
    # O logo da casa é o do outro sistema: o PDF não embute imagem nenhuma.
    assert all(len(p.images) == 0 for p in leitor.pages)


# ── "Master", "carteira" e as outras palavras de dentro ──────────────────

def test_os_textos_da_fila_da_passagem_nao_falam_master():
    """O que sobrou de JS do servidor na passagem é a fila dos envios
    guardados (as telas, com os textos delas, são as de React)."""
    js = _js('fila-offline.js')
    for palavra in PALAVRAS_PROIBIDAS:
        assert palavra not in js, palavra


def test_as_mensagens_de_erro_da_passagem_nao_falam_master():
    """Toda frase que a API devolve com ``jsonify`` — é o que o alerta mostra."""
    caminho = os.path.join(RAIZ, 'facilities', 'passagem', 'rotas.py')
    arvore = ast.parse(open(caminho, encoding='utf-8').read())
    frases = []
    for no in ast.walk(arvore):
        if isinstance(no, ast.Call) and getattr(no.func, 'id', '') == 'jsonify':
            for sub in ast.walk(no):
                if isinstance(sub, ast.Constant) and isinstance(sub.value, str):
                    frases.append(sub.value)
    assert frases
    for frase in frases:
        for palavra in PALAVRAS_PROIBIDAS:
            assert palavra not in frase, frase


def test_quem_nao_tem_contrato_le_uma_frase_sem_carteira(pessoas):
    _uid, gestor = pessoas('Gestora Sem Contrato', 'pleno')
    assert gestor.get('/novo/passagem-de-turno/').status_code == 200
    r = gestor.get('/api/v1/passagem/painel')
    assert r.status_code == 200
    assert 'carteira' not in r.get_data(as_text=True)
    # Sem contrato nenhum, o painel vem vazio — é com isto que a tela escreve
    # "Você ainda não tem nenhum contrato liberado. Peça ao administrador
    # para vincular os seus contratos ao seu cadastro."
    d = r.get_json()
    assert d['clients'] == [] and d['client_id'] is None and d['dados'] is None
    assert d['turnos'] == [] and d['modelos'] == []
    assert d['links']['relatorio'] is None


# ── O cabeçalho diz o perfil de quem lança ───────────────────────────────

def _cabecalho_de(c, cid):
    """Quem lança, como o cabeçalho da nova passagem recebe: nome e perfil."""
    return ler(c, f'/api/v1/passagem/turno?client_id={cid}')['usuario']


def test_o_cabecalho_da_nova_passagem_diz_o_perfil(app_module, mestre, contrato, pessoas):
    assert _cabecalho_de(mestre, contrato['cid']) == {'nome': 'Administrador',
                                                      'perfil': 'Administrador'}
    # Fase 2: os rótulos da cadeia (o antigo "Gestor" é o Coordenador). O ASG
    # é um perfil à parte desde o teste de estresse (27/12/2026).
    for nome, role, rotulo in [('Ana Encarregada', 'encarregado', 'Encarregado'),
                               ('Zé ASG', 'asg', 'ASG'),
                               ('Téo Técnico', 'tecnico', 'Técnico de manutenção'),
                               ('Gil Gestor', 'pleno', 'Coordenador')]:
        _uid, c = pessoas(nome, role, [contrato['cid']])
        assert _cabecalho_de(c, contrato['cid']) == {'nome': nome, 'perfil': rotulo}


# ── A confirmação depois de encerrar ─────────────────────────────────────

def test_o_encerramento_diz_quantas_pendencias_ficaram(mestre, contrato):
    r = mestre.post('/passagem-de-turno/api/turnos', json={
        'client_id': contrato['cid'], 'configuracao_id': contrato['cfg'],
        'data_turno': tempo.hoje().isoformat(), 'turno': '1º Turno',
        'dados': {'atividade:sanitarios': {'concluido': True}},
        'pendencias': [{'titulo': 'Repor papel do 2º andar', 'prioridade': 'media'},
                       {'titulo': 'Torneira pingando no térreo', 'prioridade': 'baixa'}],
        'finalizar': True})
    assert r.status_code == 201
    assert r.get_json()['pendencias_deixadas'] == 2


# ── "Sair" com envio guardado ────────────────────────────────────────────

def test_a_fila_avisa_tambem_no_sair_por_formulario():
    js = _js('fila-offline.js')
    assert "document.addEventListener('submit'" in js
    envio = js[js.index("document.addEventListener('submit'"):]
    envio = envio[:envio.index('}, true);')]
    assert 'ehLogout(form.getAttribute(' in envio
    assert 'ev.preventDefault()' in envio
    assert 'conferirSaida()' in envio
    assert 'HTMLFormElement.prototype.submit.call(form)' in envio
    # A conferência é UMA, para o link e para o formulário: avisa dos envios
    # guardados e apaga as telas guardadas.
    conferir = js[js.index('function conferirSaida'):js.index('function ehLogout')]
    assert 'meus(itens).length' in conferir
    assert 'apagarTelasGuardadas()' in conferir
    assert r"/\/logout$/" in js


def test_o_sair_da_tela_e_o_formulario_que_a_fila_reconhece(mestre, contrato):
    """O contrato entre o menu (a casca das telas) e a fila: POST para
    .../logout. A casca carrega a fila, e o endereço do "Sair" que ela
    recebe é o que a fila reconhece — um envio, não um link."""
    html = mestre.get(f'/novo/passagem-de-turno/?client_id={contrato["cid"]}').get_data(as_text=True)
    assert 'js/fila-offline.js' in html
    sair = ler(mestre, '/api/v1/eu')['links']['sair']
    assert sair.endswith('/logout')
    # A mesma expressão com que a fila reconhece o "Sair" (``ehLogout``).
    assert r"/\/logout$/" in _js('fila-offline.js') and re.search(r'/logout$', sair)
    assert mestre.get(sair).status_code == 405
    r = mestre.post(sair)
    assert r.status_code == 302 and '/login' in r.headers['Location']
    assert mestre.get('/api/v1/eu').status_code == 401
