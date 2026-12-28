"""As correções do teste 360-2 — um bloco por item.

1. A rotina automática (tarefas de rota, ordens preventivas, visitas) roda
   também no servidor do site e pelo botão "Rodar a rotina agora"; a tela diz
   quando passou, quem chamou e o erro.
2. "Abrir agora" (preventiva e visita) confirma e entrega o link do que abriu.
3. QR público: "Pedir limpeza" sem login; o pedido fica aberto até a equipe
   concluir, com o andamento na página pública, nas Demandas e no relatório
   ("Elogios do público").
4. Etiqueta do QR: prévia na tela, abrir e baixar o PDF.
5. Sino: alerta FIXO quando há demanda aberta num local sem ninguém para ser
   avisado, com a ação que corrige (ligar um gestor ou supervisor).
6. Passagem: sem modelo ou sem turno nada é salvo, com a frase do que falta;
   o rascunho salvo volta para a tela.
7. "Ver como" de cliente (só para ver) e foto de conclusão obrigatória por
   tipo de chamado ou por área.
8. Aplicativo instalado: um nome e um ícone só (manifestos, iPhone e a página
   "Instalar no celular").
"""
import io
import json
import re
import struct
import subprocess
import zlib
from datetime import datetime, timedelta
from pathlib import Path

import pytest

from facilities import tempo
from tests import fabrica
# O Shopping Centro com checklist, técnico, coordenação, supervisora e diretoria.
from tests.test_teste_360 import (  # noqa: F401  (fixture e auxiliares)
    _daqui_a, _nova_programacao, _novo_plano, cena_da_abertura)

RAIZ = Path(__file__).resolve().parent.parent
EU = '/api/v1/eu'
AVISOS = '/api/v1/avisos'
RODAR = '/api/v1/rotina/rodar'
SUL = 'Condomínio Sul'


def _png():
    """Um PNG de 1x1 de verdade (assinatura e CRC corretos)."""
    def bloco(tipo, dados):
        c = tipo + dados
        return struct.pack('>I', len(dados)) + c + struct.pack('>I', zlib.crc32(c) & 0xffffffff)
    return (b'\x89PNG\r\n\x1a\n' + bloco(b'IHDR', struct.pack('>IIBBBBB', 1, 1, 8, 2, 0, 0, 0))
            + bloco(b'IDAT', zlib.compress(b'\x00\x10\x20\x30')) + bloco(b'IEND', b''))


def _admin(app_module):
    return fabrica.entrar(app_module, 'admin@grupotrino.com.br', 'test-admin-pass')


# ── 1. A rotina automática ────────────────────────────────────────────────

def test_comando_da_rotina_diz_quem_chamou_e_nao_repete_logo_depois(app_module):
    """O laço do servidor do site chama ``agendador rodar --origem web
    --se-faz-mais-de 4``: roda, registra quem chamou e, se outra porta já
    rodou há pouco, não repete."""
    from facilities.rotas.models import AgendadorExecucao
    runner = app_module.app.test_cli_runner()
    r = runner.invoke(args=['agendador', 'rodar', '--origem', 'web', '--se-faz-mais-de', '4'])
    assert r.exit_code == 0, r.output
    # A primeira linha é a de sempre (o log do cron); a segunda diz a origem.
    assert 'tarefa(s) gerada(s)' in r.output and 'Rodada (web):' in r.output
    assert 'ordens preventivas abertas' in r.output and 'visitas abertas' in r.output
    with app_module.app.app_context():
        reg = AgendadorExecucao.query.one()
        assert (reg.origem, reg.ok, reg.erro) == ('web', True, None)
        assert reg.concluida_em is not None
    # Logo depois (o serviço agendador chegando 1 minuto depois do site).
    r = runner.invoke(args=['agendador', 'rodar', '--se-faz-mais-de', '4'])
    assert r.exit_code == 0 and 'passou há menos de 4 min' in r.output
    with app_module.app.app_context():
        assert AgendadorExecucao.query.count() == 1
    # Sem a opção, roda sempre (o Cron do Railway, como antes).
    r = runner.invoke(args=['agendador', 'rodar'])
    assert r.exit_code == 0 and 'Rodada (comando):' in r.output
    with app_module.app.app_context():
        assert AgendadorExecucao.query.count() == 2


def test_servidor_do_site_roda_a_rotina_sozinho():
    """O ``docker-entrypoint.sh`` (o serviço ``web``) chama a rotina a cada 5
    minutos, ligado por padrão — sem depender do serviço de Cron."""
    caminho = RAIZ / 'docker-entrypoint.sh'
    texto = caminho.read_text()
    assert subprocess.run(['sh', '-n', str(caminho)], capture_output=True).returncode == 0
    assert '"${AGENDADOR_NO_WEB:-1}" != "0"' in texto            # ligado por padrão
    assert 'flask --app facilities agendador rodar --origem web --se-faz-mais-de 4' in texto
    assert 'sleep "${AGENDADOR_INTERVALO:-300}"' in texto         # a cada 5 minutos
    # Um erro numa rodada não derruba o site nem para o laço.
    assert '|| echo "agendador (web): rodada com erro' in texto
    # O laço começa antes de o servidor subir (o ``exec`` troca o processo).
    assert texto.index('agendador rodar --origem web') < texto.rindex('exec ')
    # E o serviço agendador continua como estava (o reforço).
    cron = json.loads((RAIZ / 'railway' / 'agendador.json').read_text())['deploy']
    assert cron['startCommand'] == 'flask --app facilities agendador rodar'
    assert cron['cronSchedule'] == '*/5 * * * *'


def test_tela_diz_quem_chamou_a_ultima_passada_e_o_erro(app_module, cena_da_abertura):  # noqa: F811
    from app import db
    from facilities.rotas.models import AgendadorExecucao
    cid = cena_da_abertura['local']
    c = fabrica.entrar(app_module, 't360.ab.coord@trino.com')
    with app_module.app.app_context():
        agora = datetime.utcnow()
        db.session.add(AgendadorExecucao(
            origem='web', iniciada_em=agora - timedelta(minutes=2),
            concluida_em=agora - timedelta(minutes=2), ok=False, tarefas_geradas=3,
            erro='preventivas: ValueError: plano sem checklist'))
        db.session.commit()
    r = fabrica.ler(c, f'/api/v1/preventiva/locais/{cid}')['rotina']
    assert (r['parada'], r['origem'], r['ok'], r['tarefas_geradas']) == (
        False, 'pelo servidor do sistema', False, 3)
    assert r['erro'] == 'preventivas: ValueError: plano sem checklist'
    assert ' às ' in r['ultima'] and r['pode_rodar'] is True and r['rodar'] == RODAR
    # A mesma situação na tela das visitas.
    assert fabrica.ler(c, f'/api/v1/visitas/locais/{cid}')['rotina'] == r
    # A Diretoria lê a situação, mas não roda a rotina.
    diretoria = fabrica.entrar(app_module, 't360.ab.dir@trino.com')
    assert fabrica.ler(diretoria, f'/api/v1/preventiva/locais/{cid}')['rotina']['pode_rodar'] is False


def test_rodar_a_rotina_agora_gera_as_tarefas_a_ordem_e_a_visita(app_module, cena_da_abertura):  # noqa: F811
    from app import db
    from facilities.preventiva.models import PreventivaOrdem
    from facilities.rotas import servico as rotas
    from facilities.rotas.models import AgendadorExecucao, TarefaDia
    from facilities.visitas.models import Visita
    cid = cena_da_abertura['local']
    c = fabrica.entrar(app_module, 't360.ab.coord@trino.com')
    # Uma preventiva e uma visita com a data de hoje, e uma rota de todo dia.
    _novo_plano(c, cena_da_abertura, _daqui_a(0), antecedencia='0')
    _nova_programacao(c, cena_da_abertura, _daqui_a(0))
    with app_module.app.app_context():
        rota = rotas.salvar_rota(fabrica.local(), None, {
            'nome': 'Limpeza do dia', 'turno': '1º Turno', 'hora_inicio': '07:00',
            'hora_fim': '15:00', 'tolerancia_min': '15', 'dias_semana': '1234567'})
        rotas.salvar_item(rota, None, {'ponto_id': cena_da_abertura['ponto'],
                                       'modelo_id': cena_da_abertura['modelo'],
                                       'horarios': '09:00'})
        rotas.salvar_escala(rota, {'user_id': cena_da_abertura['tec'], 'dias_semana': '1234567',
                                   'data_inicio': _daqui_a(-1).isoformat()})
        db.session.commit()
        assert (PreventivaOrdem.query.count(), Visita.query.count(), TarefaDia.query.count()) == (
            0, 0, 0)
    volta = f'/novo/preventiva/locais/{cid}'
    # Quem cuida de OUTRO local roda a rotina só no dele: aqui nada abre.
    with app_module.app.app_context():
        fabrica.pessoa(app_module, 't3602.ro.fora@trino.com', 'pleno', locais=['Hospital Norte'])
    fora = fabrica.entrar(app_module, 't3602.ro.fora@trino.com')
    r = fabrica.enviar(fora, RODAR, {})
    assert r['recados'][0]['texto'] == (
        'Rotina executada agora nos seus locais: 0 tarefas de rota geradas, '
        '0 ordens preventivas abertas e 0 visitas abertas.')
    with app_module.app.app_context():
        assert (PreventivaOrdem.query.count(), Visita.query.count(), TarefaDia.query.count()) == (
            0, 0, 0)
    # A coordenação do local: hoje e amanhã (a rotina adianta o dia seguinte),
    # a ordem e a visita — nos locais dela.
    assert fabrica.ler(c, f'/api/v1/preventiva/locais/{cid}')['rotina']['so_os_seus'] is True
    r = fabrica.enviar(c, RODAR, {'volta': volta})
    [recado] = r['recados']
    assert recado['tipo'] == 'success' and r['destino'] == volta
    assert recado['texto'] == (
        'Rotina executada agora nos seus locais: 2 tarefas de rota geradas, '
        '1 ordem preventiva aberta e 1 visita aberta.')
    with app_module.app.app_context():
        assert (PreventivaOrdem.query.count(), Visita.query.count(), TarefaDia.query.count()) == (
            1, 1, 2)
        # Não é a rodada do agendador: a "última passada" continua sendo a
        # da rotina automática (aqui, nenhuma).
        assert AgendadorExecucao.query.count() == 0
    assert fabrica.ler(c, f'/api/v1/preventiva/locais/{cid}')['rotina']['parada'] is True
    # De novo: não duplica nada.
    r = fabrica.enviar(c, RODAR, {'volta': volta})
    assert r['recados'][0]['texto'].startswith(
        'Rotina executada agora nos seus locais: 0 tarefas de rota geradas, ')
    # O administrador (vê todos os locais) roda a rodada INTEIRA do agendador,
    # que fica no registro — e também não duplica.
    adm = _admin(app_module)
    assert fabrica.ler(adm, f'/api/v1/preventiva/locais/{cid}')['rotina']['so_os_seus'] is False
    r = fabrica.enviar(adm, RODAR, {'volta': volta})
    assert r['recados'][0]['texto'].startswith(
        'Rotina executada agora: 0 tarefas de rota geradas, 0 ordens preventivas abertas, '
        '0 visitas abertas e ')
    with app_module.app.app_context():
        assert (PreventivaOrdem.query.count(), Visita.query.count(), TarefaDia.query.count()) == (
            1, 1, 2)
        reg = AgendadorExecucao.query.one()
        assert (reg.origem, reg.ok) == ('tela', True)
    rotina = fabrica.ler(c, f'/api/v1/preventiva/locais/{cid}')['rotina']
    assert (rotina['parada'], rotina['origem'], rotina['ok'], rotina['erro']) == (
        False, 'pelo botão "Rodar a rotina agora"', True, None)


def test_rodar_a_rotina_agora_mostra_o_erro_da_etapa_e_o_resto_vale(app_module, monkeypatch,
                                                                   cena_da_abertura):  # noqa: F811
    from facilities.preventiva import servico as preventiva
    from facilities.visitas.models import Visita
    cid = cena_da_abertura['local']
    c = fabrica.entrar(app_module, 't360.ab.coord@trino.com')
    _nova_programacao(c, cena_da_abertura, _daqui_a(0))

    def quebrada(*_a, **_k):
        raise RuntimeError('plano sem checklist publicado')
    monkeypatch.setattr(preventiva, 'gerar_ordens', quebrada)
    r = fabrica.enviar(c, RODAR, {})
    [recado] = r['recados']
    assert recado['tipo'] == 'warning'
    assert recado['texto'].startswith('A rotina rodou nos seus locais, mas uma etapa falhou')
    assert 'preventivas: RuntimeError: plano sem checklist publicado' in recado['texto']
    assert r['destino'] == '/novo/'
    # A etapa que falhou não parou as outras: a visita abriu.
    with app_module.app.app_context():
        assert Visita.query.count() == 1
    # A rodada inteira (o administrador) registra o erro, e a tela o mostra.
    r = fabrica.enviar(_admin(app_module), RODAR, {})
    [recado] = r['recados']
    assert recado['tipo'] == 'warning'
    assert recado['texto'].startswith('A rotina rodou, mas uma etapa falhou')
    rotina = fabrica.ler(c, f'/api/v1/visitas/locais/{cid}')['rotina']
    assert rotina['ok'] is False and rotina['parada'] is False
    assert rotina['erro'] == 'preventivas: RuntimeError: plano sem checklist publicado'


def test_rodar_a_rotina_agora_e_da_gestao_e_da_supervisao(app_module, cena_da_abertura):  # noqa: F811
    from facilities.rotas.models import AgendadorExecucao
    for email in ('t360.ab.enc@trino.com', 't360.ab.tec@trino.com', 't360.ab.dir@trino.com'):
        r = fabrica.entrar(app_module, email).post(RODAR, json={})
        assert r.status_code == 403, email
    assert app_module.app.test_client().post(RODAR, json={}).status_code == 401
    with app_module.app.app_context():
        assert AgendadorExecucao.query.count() == 0
    sup = fabrica.entrar(app_module, 't360.ab.sup@trino.com')
    # O endereço de volta é sempre uma tela do próprio sistema.
    for volta in ('https://exemplo.com/x', '//exemplo.com', '/novo//exemplo.com', '/chamados/'):
        assert fabrica.enviar(sup, RODAR, {'volta': volta})['destino'] == '/novo/', volta
    # Corpo que não é o esperado não derruba o servidor.
    for corpo in ([], 'texto', {'volta': 7}, {'volta': ['/novo/']}, {'volta': {'a': 1}}):
        r = sup.post(RODAR, json=corpo)
        assert r.status_code == 200 and r.get_json()['destino'] == '/novo/', corpo
    with app_module.app.app_context():
        # A supervisora roda só nos locais dela: não é uma rodada do agendador.
        assert AgendadorExecucao.query.count() == 0


# ── 2. "Abrir agora" confirma e entrega o link ────────────────────────────

def test_abrir_agora_da_preventiva_entrega_o_link_da_ordem(app_module, cena_da_abertura):  # noqa: F811
    from app import db
    from facilities.chamados.models import Chamado
    from facilities.preventiva.models import PreventivaOrdem
    c = fabrica.entrar(app_module, 't360.ab.coord@trino.com')
    p = _novo_plano(c, cena_da_abertura, _daqui_a(10))
    r = fabrica.enviar(c, f"/api/v1/preventiva/{p['id']}/abrir-agora", {})
    [recado] = r['recados']
    with app_module.app.app_context():
        [ciclo] = PreventivaOrdem.query.filter_by(plano_id=p['id']).all()
        ch = db.session.get(Chamado, ciclo.chamado_id)
        chamado, numero = ch.id, ch.numero
    assert recado['tipo'] == 'success' and numero in recado['texto']
    assert recado['link'] == {'url': f'/novo/chamados/{chamado}',
                              'rotulo': f'Abrir a ordem {numero}'}
    # O link abre a ordem para quem a abriu.
    assert c.get(f'/api/v1/chamados/{chamado}').status_code == 200
    # O segundo toque não duplica — e também diz onde está a ordem.
    r = fabrica.enviar(c, f"/api/v1/preventiva/{p['id']}/abrir-agora", {})
    [recado] = r['recados']
    assert recado['tipo'] == 'info' and recado['link']['url'] == f'/novo/chamados/{chamado}'
    # Erro claro (e sem link) quando não dá para abrir: plano que não existe.
    r = c.post('/api/v1/preventiva/999999/abrir-agora', json={})
    assert r.status_code == 404 and r.is_json


def test_abrir_agora_da_visita_entrega_o_link_da_visita(app_module, cena_da_abertura):  # noqa: F811
    from facilities.visitas.models import Visita
    c = fabrica.entrar(app_module, 't360.ab.coord@trino.com')
    p = _nova_programacao(c, cena_da_abertura, _daqui_a(5))
    r = fabrica.enviar(c, f"/api/v1/visitas/programadas/{p['id']}/abrir-agora", {})
    [recado] = r['recados']
    with app_module.app.app_context():
        visita = Visita.query.one().id
    assert recado['tipo'] == 'success'
    # A visita se faz no aplicativo de campo: o link leva à tela dela.
    assert recado['link'] == {'url': f'/novo/app/visitas/{visita}', 'rotulo': 'Abrir a visita'}
    assert c.get(recado['link']['url']).status_code == 200
    r = fabrica.enviar(c, f"/api/v1/visitas/programadas/{p['id']}/abrir-agora", {})
    [recado] = r['recados']
    assert recado['tipo'] == 'info' and recado['link']['url'] == f'/novo/app/visitas/{visita}'
    with app_module.app.app_context():
        assert Visita.query.count() == 1


# ── 3. QR público: pedir limpeza, sem login ───────────────────────────────

@pytest.fixture()
def posto_com_qr(app_module):
    """Shopping Centro com estrutura (um ponto com QR), a coordenação e a
    supervisora do local."""
    with app_module.app.app_context():
        ids = fabrica.estrutura(app_module)
        ids['coord'] = fabrica.pessoa(app_module, 't3602.qr.coord@trino.com', 'pleno',
                                      locais=['Shopping Centro'], nome='Carla Coordenadora')
        ids['sup'] = fabrica.pessoa(app_module, 't3602.qr.sup@trino.com', 'supervisor',
                                    locais=['Shopping Centro'], nome='Sueli Supervisora')
    return ids


def _publico_nas_demandas(c, cid):
    return [i for i in fabrica.ler(c, f'/api/v1/demandas/?local={cid}')['itens']
            if i['tipo'] == 'publico']


def test_qualquer_pessoa_pede_limpeza_pelo_qr_e_o_pedido_fica_aberto_ate_concluir(
        app_module, posto_com_qr):
    from facilities.relatorios import cliente as relatorio
    from facilities.relatorios.arquivos import frase_dos_pedidos_de_limpeza
    from facilities.rotas.models import OcorrenciaPublica
    cid, qr = posto_com_qr['local'], posto_com_qr['qr']
    # Sem login: a página do QR tem "Pedir limpeza" e "Fazer um elogio".
    visitante = app_module.app.test_client()
    r = visitante.get(f'/q/{qr}')
    html = r.get_data(as_text=True)
    assert r.status_code == 200
    assert 'data-pedir-limpeza' in html and 'Pedir limpeza' in html and 'Fazer um elogio' in html
    assert f'/q/{qr}/elogio' in html
    # Um toque: sem marcar problema, sem escrever, sem foto.
    r = visitante.post(f'/q/{qr}/ocorrencia', data={'pedido': 'limpeza'})
    assert r.status_code == 302 and '/acompanhar/' in r.headers['Location']
    acompanhar = r.headers['Location']
    html = visitante.get(acompanhar).get_data(as_text=True)
    assert 'Recebemos o seu pedido de limpeza' in html and 'Pedido de limpeza' in html
    assert 'Recebido pelo QR' in html and 'Recebido pelo QR do local' not in html
    assert 'fica aberto até a equipe concluir' in html
    with app_module.app.app_context():
        oc = OcorrenciaPublica.query.one()
        oid = oc.id
        assert (oc.tipo, oc.status, oc.client_id) == ('limpeza', 'aberta', cid)
        mes = (tempo.hoje().replace(day=1), tempo.hoje())
        assert relatorio._elogios(cid, *mes)['pedidos_limpeza'] == {
            'total': 1, 'concluidos': 0, 'abertos': 1, 'tempo_medio_min': None}

    # A gestão vê o pedido nas Demandas, com o andamento.
    coord = fabrica.entrar(app_module, 't3602.qr.coord@trino.com')
    [item] = _publico_nas_demandas(coord, cid)
    assert 'Pedido de limpeza' in item['titulo'] and item['estado'] == 'Recebida'
    assert len(item['historico']) == 1 and item['historico'][0].endswith(
        ' — Recebido pelo QR')
    # E na tela do dia do local.
    dia = fabrica.ler(coord, f'/api/v1/rotas/locais/{cid}/dia')
    [da_tela] = [o for o in dia['ocorrencias'] if o['id'] == oid]
    assert da_tela['historico'][0].endswith(' — Recebido pelo QR')

    # A supervisora pega: continua ABERTO, e o andamento ganha o passo.
    sup = fabrica.entrar(app_module, 't3602.qr.sup@trino.com')
    fabrica.enviar(sup, f'/api/v1/rotas/ocorrencias/{oid}/atender', {})
    [item] = _publico_nas_demandas(coord, cid)
    assert item['estado'] == 'Em atendimento' and item['responsavel'] == 'Sueli Supervisora'
    assert item['historico'][1].endswith(' — Em atendimento por Sueli Supervisora')
    # A página pública mostra o passo, sem o nome de ninguém da equipe.
    html = visitante.get(acompanhar).get_data(as_text=True)
    assert 'Em atendimento pela equipe' in html and 'Sueli' not in html
    assert 'fica aberto até a equipe concluir' in html

    # Só sai das Demandas quando a equipe conclui.
    fabrica.enviar(sup, f'/api/v1/rotas/ocorrencias/{oid}/resolver',
                   {'resolucao': 'Lavei o piso e repus o papel (anotação da equipe)'})
    assert _publico_nas_demandas(coord, cid) == []
    html = visitante.get(acompanhar).get_data(as_text=True)
    assert 'Concluído pela equipe' in html and 'Concluído.' in html
    assert 'fica aberto até a equipe concluir' not in html
    # O que foi escrito ao concluir é o recado de fechamento: quem pediu lê
    # (ciclo do cliente, 28/12/2026). O nome de quem concluiu continua fora da
    # página pública; a gestão o vê no andamento.
    assert 'Ao concluir' in html and '(anotação da equipe)' in html and 'Sueli' not in html
    with app_module.app.app_context():
        from app import db
        from facilities.rotas import ocorrencias
        passos = ocorrencias.historico(db.session.get(OcorrenciaPublica, oid))
        assert passos[-1]['texto'] == ('Concluído por Sueli Supervisora: Lavei o piso e repus '
                                       'o papel (anotação da equipe)')
    # O relatório do mês conta o pedido em "Elogios do público".
    with app_module.app.app_context():
        el = relatorio._elogios(cid, *mes)
        assert el['pedidos_limpeza']['total'] == 1 and el['pedidos_limpeza']['concluidos'] == 1
        assert el['pedidos_limpeza']['abertos'] == 0
        assert el['pedidos_limpeza']['tempo_medio_min'] is not None
        assert frase_dos_pedidos_de_limpeza(el).startswith(
            'Pedidos de limpeza pelo QR dos pontos: 1 no mês — 1 concluído pela equipe e '
            '0 em aberto.')
    mes_da_tela = tempo.hoje().strftime('%Y-%m')
    corpo = fabrica.ler(coord, f'/api/v1/relatorios/cliente/{cid}/{mes_da_tela}')['corpo']
    assert corpo['elogios']['pedidos_limpeza']['total'] == 1
    assert corpo['elogios']['pedidos_limpeza']['concluidos'] == 1
    assert corpo['elogios']['pedidos_limpeza']['abertos'] == 0


def test_elogio_e_aviso_de_problema_continuam_funcionando_sem_login(app_module, posto_com_qr):
    from facilities.rotas.models import ElogioPublico, OcorrenciaPublica
    qr = posto_com_qr['qr']
    visitante = app_module.app.test_client()
    assert visitante.get(f'/q/{qr}/elogio').status_code == 200
    r = visitante.post(f'/q/{qr}/elogio', data={'nota': '5', 'texto': 'Banheiro impecável'})
    assert r.status_code == 200
    # O aviso de problema de sempre (com o tipo marcado) não vira pedido de limpeza.
    r = visitante.post(f'/q/{qr}/ocorrencia', data={'tipo': 'sujo', 'texto': 'piso molhado'})
    assert r.status_code == 302
    html = visitante.get(r.headers['Location']).get_data(as_text=True)
    assert 'Recebemos o seu aviso' in html and 'pedido de limpeza' not in html
    with app_module.app.app_context():
        assert ElogioPublico.query.one().nota == 5
        assert OcorrenciaPublica.query.one().tipo == 'sujo'
    # Relatório liberado antes do 360-2 (sem a chave): a frase não aparece.
    from facilities.relatorios.arquivos import frase_dos_pedidos_de_limpeza
    assert frase_dos_pedidos_de_limpeza({'total': 2, 'media': 4.5, 'comentarios': []}) is None


def test_estrutura_entrega_o_link_publico_e_a_tela_da_etiqueta(app_module, auth_client,
                                                               posto_com_qr):
    cid, pid, qr = posto_com_qr['local'], posto_com_qr['ponto'], posto_com_qr['qr']
    d = fabrica.ler(auth_client, f'/api/v1/cadastros/locais/{cid}')
    [p] = [p for s in d['setores'] for a in s['ambientes'] for p in a['pontos']]
    # O que a tela mostra ao lado de "Copiar link" e "Etiqueta": o endereço
    # público (visível e para abrir) e a tela da etiqueta.
    assert p['link_publico'].endswith(f'/q/{qr}') and p['link_publico'].startswith('http')
    assert p['etiqueta_previa'] == f'/novo/cadastros/locais/{cid}/etiquetas?ponto={pid}'
    assert d['links']['etiquetas_previa'] == f'/novo/cadastros/locais/{cid}/etiquetas'
    # O endereço público abre sem login.
    caminho = '/' + p['link_publico'].split('://', 1)[1].split('/', 1)[1]
    r = app_module.app.test_client().get(caminho)
    assert r.status_code == 200 and 'data-pedir-limpeza' in r.get_data(as_text=True)
    assert 'data-previa-da-equipe' not in r.get_data(as_text=True)
    # A gestão, logada, cai na ficha do ponto — que agora leva à página do
    # visitante e mostra o endereço público.
    ficha = auth_client.get(caminho).get_data(as_text=True)
    assert 'data-pedir-limpeza' not in ficha and 'QR conferido' in ficha
    assert f'href="/q/{qr}?publico=1"' in ficha and 'data-ver-pagina-publica' in ficha
    assert p['link_publico'] in ficha
    # O "Abrir link" (``?publico=1``): quem está logado vê a MESMA página do
    # visitante, com o recado de que o envio vale — a gestão, a supervisão,
    # quem executa e até quem é de outro local (a página é pública).
    with app_module.app.app_context():
        fabrica.pessoa(app_module, 't3602.qr.asg@trino.com', 'encarregado',
                       locais=['Shopping Centro'], nome='Ana ASG')
        fabrica.pessoa(app_module, 't3602.qr.fora@trino.com', 'pleno', locais=['Hospital Norte'])
    asg = fabrica.entrar(app_module, 't3602.qr.asg@trino.com')
    for quem in (auth_client, fabrica.entrar(app_module, 't3602.qr.sup@trino.com'), asg,
                 fabrica.entrar(app_module, 't3602.qr.fora@trino.com')):
        r = quem.get(caminho + '?publico=1')
        html = r.get_data(as_text=True)
        assert r.status_code == 200, r.headers.get('Location')
        assert 'data-pedir-limpeza' in html and 'Fazer um elogio' in html
        assert 'data-previa-da-equipe' in html
    # Sem o parâmetro, quem executa continua indo direto ao turno, no ponto,
    # e quem é de outro local continua sem a ficha.
    r = asg.get(caminho)
    assert r.status_code == 302 and f'ponto={qr}' in r.headers['Location']
    assert fabrica.entrar(app_module, 't3602.qr.fora@trino.com').get(caminho).status_code == 403
    # Para quem não está logado, o parâmetro não muda nada.
    r = app_module.app.test_client().get(caminho + '?publico=1')
    assert r.status_code == 200 and 'data-previa-da-equipe' not in r.get_data(as_text=True)


# ── 4. A etiqueta: prévia na tela, abrir e baixar ─────────────────────────

def test_previa_da_etiqueta_traz_o_qr_e_os_dois_enderecos_do_pdf(app_module, auth_client,
                                                                 posto_com_qr):
    cid, pid, qr = posto_com_qr['local'], posto_com_qr['ponto'], posto_com_qr['qr']
    # A tela existe (a casca das telas novas).
    assert auth_client.get(f'/novo/cadastros/locais/{cid}/etiquetas?ponto={pid}').status_code == 200
    d = fabrica.ler(auth_client, f'/api/v1/cadastros/locais/{cid}/etiquetas?ponto={pid}')
    assert d['local']['id'] == cid and d['so_alguns'] is True
    [e] = d['etiquetas']
    assert (e['id'], e['codigo']) == (pid, qr) and e['link_publico'].endswith(f'/q/{qr}')
    assert e['nome'] == 'Porta do banheiro' and e['ambiente'] == 'Banheiro masculino 2º andar'
    # As casas do QR: um quadrado de 0 e 1 (o mesmo desenho que sai no PDF).
    casas = e['qr']
    assert len(casas) >= 21 and all(len(linha) == len(casas) for linha in casas)
    assert set(''.join(casas)) == {'0', '1'}
    from facilities.cadastros.etiquetas import matriz_do_qr
    with app_module.app.app_context():
        assert casas == matriz_do_qr(e['link_publico'])
    # "Abrir": o PDF na aba. "Baixar": o mesmo PDF como arquivo (anexo).
    assert d['links']['abrir'] == f'/cadastros/locais/{cid}/etiquetas.pdf?ponto={pid}'
    assert 'baixar=1' in d['links']['baixar'] and f'ponto={pid}' in d['links']['baixar']
    abrir = auth_client.get(d['links']['abrir'])
    baixar = auth_client.get(d['links']['baixar'])
    for r in (abrir, baixar):
        assert r.status_code == 200 and r.mimetype == 'application/pdf' and r.data[:4] == b'%PDF'
    assert abrir.headers['Content-Disposition'].startswith('inline')
    assert baixar.headers['Content-Disposition'].startswith('attachment')
    assert f'etiqueta-qr-{qr}.pdf' in baixar.headers['Content-Disposition']
    # A folha inteira do local (com mais um ponto, para ser uma folha).
    from app import db
    from facilities.cadastros import servico as cad
    with app_module.app.app_context():
        outro = cad.salvar_ponto(fabrica.local(), None, {
            'nome': 'Pia do corredor', 'ambiente_id': posto_com_qr['ambiente']}, None)
        db.session.commit()
        outro = outro.id
    d = fabrica.ler(auth_client, f'/api/v1/cadastros/locais/{cid}/etiquetas')
    assert d['so_alguns'] is False and {x['id'] for x in d['etiquetas']} == {pid, outro}
    assert d['links']['abrir'] == f'/cadastros/locais/{cid}/etiquetas.pdf'
    r = auth_client.get(d['links']['baixar'])
    assert r.status_code == 200 and r.data[:4] == b'%PDF'
    assert r.headers['Content-Disposition'].startswith('attachment')
    assert f'etiquetas-qr-local-{cid}.pdf' in r.headers['Content-Disposition']
    # Pedindo só um ponto, só a etiqueta dele.
    d = fabrica.ler(auth_client, f'/api/v1/cadastros/locais/{cid}/etiquetas?ponto={outro}')
    assert [x['id'] for x in d['etiquetas']] == [outro] and d['links']['todas'] == \
        f'/novo/cadastros/locais/{cid}/etiquetas'


def test_previa_da_etiqueta_segue_a_regra_do_pdf(app_module, posto_com_qr):
    cid, pid = posto_com_qr['local'], posto_com_qr['ponto']
    url = f'/api/v1/cadastros/locais/{cid}/etiquetas?ponto={pid}'
    assert app_module.app.test_client().get(url).status_code == 401
    with app_module.app.app_context():
        fabrica.pessoa(app_module, 't3602.et.fora@trino.com', 'pleno', locais=['Hospital Norte'])
    fora = fabrica.entrar(app_module, 't3602.et.fora@trino.com')
    # Quem não abre o PDF do local também não abre a prévia.
    assert fora.get(url).status_code == fora.get(
        f'/cadastros/locais/{cid}/etiquetas.pdf?ponto={pid}').status_code
    assert fora.get(url).status_code in (403, 404)
    # A gestão do local abre.
    coord = fabrica.entrar(app_module, 't3602.qr.coord@trino.com')
    assert len(fabrica.ler(coord, url)['etiquetas']) == 1


# ── 5. O alerta fixo do sino ──────────────────────────────────────────────

@pytest.fixture()
def local_sem_ninguem(app_module):
    """O Condomínio Sul sem gestor, supervisor nem encarregado: só um técnico,
    que abre o chamado e não é quem a regra escolhe (rota ou encarregado) —
    o chamado fica sem responsável. A gerente e o supervisor existem, mas
    cuidam de outro local."""
    with app_module.app.app_context():
        ids = {
            'enc': fabrica.pessoa(app_module, 't3602.si.enc@trino.com', 'tecnico',
                                  nome='Enzo Técnico', locais=[SUL]),
            'ger': fabrica.pessoa(app_module, 't3602.si.ger@trino.com', 'gerente',
                                  nome='Gerusa Gerente', locais=['Hospital Norte']),
            'sup': fabrica.pessoa(app_module, 't3602.si.sup@trino.com', 'supervisor',
                                  nome='Saulo Supervisor', locais=['Hospital Norte']),
            'sul': fabrica.local(SUL).id,
        }
    return ids


def _alerta_do_local(c, cid):
    d = fabrica.ler(c, AVISOS)
    return d, [a for a in d['fixos'] if a['local_id'] == cid]


def _abrir_chamado(c, cid, titulo='Portão não fecha', categoria='outro'):
    r = fabrica.enviar(c, '/api/v1/chamados/', {'client_id': cid, 'titulo': titulo,
                                                'prioridade': 'alta', 'categoria': categoria,
                                                'fila': 'manutencao'})
    return int(re.fullmatch(r'/novo/chamados/(\d+)', r['destino']).group(1))


def test_chamado_sem_ninguem_avisado_vira_alerta_fixo_ate_alguem_cuidar_do_local(
        app_module, local_sem_ninguem):
    from app import User, db
    from facilities.core.models import Notification
    sul, ger = local_sem_ninguem['sul'], local_sem_ninguem['ger']
    adm = _admin(app_module)
    # Antes: nenhum alerta deste local.
    assert _alerta_do_local(adm, sul)[1] == []
    chamado = _abrir_chamado(fabrica.entrar(app_module, 't3602.si.enc@trino.com'), sul)
    d, [alerta] = _alerta_do_local(adm, sul)
    assert alerta['local'] == SUL
    assert alerta['texto'].startswith('1 chamado em aberto sem ninguém avisado')
    assert 'não tem gestor nem supervisor ativo' in alerta['texto']
    [ch] = alerta['chamados']
    assert ch['titulo'] == 'Portão não fecha' and ch['link'] == f'/novo/chamados/{chamado}'
    assert alerta['mais_chamados'] == 0
    assert alerta['ligar'] == f'/api/v1/avisos/sem-aviso/{sul}/ligar'
    assert alerta['demandas'] == f'/novo/demandas/?local={sul}'
    # A ação oferece quem pode cuidar: gestão e supervisão ativas.
    quem = {p['id']: p for p in d['quem_pode_cuidar']}
    assert {ger, local_sem_ninguem['sup']} <= set(quem)
    assert local_sem_ninguem['enc'] not in quem
    assert quem[ger]['nome'] == 'Gerusa Gerente'

    # "Marcar todos como lidos" NÃO apaga o alerta: ele continua no número
    # do sino e no alto dos Avisos.
    fixos = len(d['fixos'])
    assert fabrica.ler(adm, EU)['avisos_nao_lidos'] >= fixos + 1     # + o aviso comum
    fabrica.enviar(adm, '/api/v1/avisos/ler-todos', {})
    assert fabrica.ler(adm, EU)['avisos_nao_lidos'] == fixos
    assert len(_alerta_do_local(adm, sul)[1]) == 1
    # A página antiga (o número no topo) conta igual.
    with app_module.app.test_request_context():
        from facilities.core.rotas import numero_do_sino
        admin = User.query.filter_by(email='admin@grupotrino.com.br').one()
        assert numero_do_sino(admin) == fixos

    # A ação: ligar a gerente ao local.
    r = fabrica.enviar(adm, alerta['ligar'], {'user_id': str(ger)})
    [recado] = r['recados']
    assert recado['tipo'] == 'success'
    assert recado['texto'].startswith('Gerusa Gerente agora cuida de Condomínio Sul')
    assert r['destino'] == '/novo/avisos'
    # O alerta some (a causa sumiu), e o número do sino volta.
    assert _alerta_do_local(adm, sul)[1] == []
    assert fabrica.ler(adm, EU)['avisos_nao_lidos'] == fixos - 1
    with app_module.app.app_context():
        pessoa = db.session.get(User, ger)
        assert {c.name for c in pessoa.clients} == {'Hospital Norte', SUL}
        # Ela foi avisada do que já estava aberto, com o caminho das Demandas.
        n = Notification.query.filter_by(user_id=ger, notification_type='local_sem_aviso').one()
        assert n.link == f'/demandas/?local={sul}' and SUL in n.title
        assert '1 demanda em aberto' in n.message
    # E agora ela enxerga o chamado e passa a receber os próximos avisos.
    gerente = fabrica.entrar(app_module, 't3602.si.ger@trino.com')
    assert gerente.get(f'/api/v1/chamados/{chamado}').status_code == 200
    _abrir_chamado(fabrica.entrar(app_module, 't3602.si.enc@trino.com'), sul, 'Lâmpada queimada')
    with app_module.app.app_context():
        assert Notification.query.filter(Notification.user_id == ger,
                                         Notification.title.like('%Lâmpada queimada%')).count() == 1
    assert _alerta_do_local(adm, sul)[1] == []
    # Ligar de novo quem já está ligado não quebra.
    r = fabrica.enviar(adm, alerta['ligar'], {'user_id': str(ger)})
    assert r['recados'][0]['texto'] == 'Gerusa Gerente já estava ligada a Condomínio Sul.'


def test_alerta_fixo_some_quando_o_chamado_ganha_responsavel_ou_e_encerrado(
        app_module, local_sem_ninguem):
    from app import User, db
    from facilities.chamados import servico as chs
    from facilities.chamados.models import Chamado
    sul = local_sem_ninguem['sul']
    adm = _admin(app_module)
    with app_module.app.app_context():
        tec = fabrica.pessoa(app_module, 't3602.si.tec@trino.com', 'tecnico', nome='Téo Técnico',
                             locais=[SUL])
    chamado = _abrir_chamado(fabrica.entrar(app_module, 't3602.si.enc@trino.com'), sul)
    assert len(_alerta_do_local(adm, sul)[1]) == 1
    # Com um responsável ativo o chamado tem dono: não é mais "sem ninguém".
    fabrica.enviar(adm, f'/api/v1/chamados/{chamado}/acao',
                   {'acao': 'atribuir', 'responsavel_id': str(tec)})
    assert _alerta_do_local(adm, sul)[1] == []
    # O responsável desativado devolve o alerta (o chamado ficou sem dono).
    with app_module.app.app_context():
        db.session.get(User, tec).is_active = False
        db.session.commit()
    assert len(_alerta_do_local(adm, sul)[1]) == 1
    # Chamado encerrado: nada aberto, nada a alertar.
    with app_module.app.app_context():
        admin = User.query.filter_by(email='admin@grupotrino.com.br').one()
        chs.executar(admin, db.session.get(Chamado, chamado), 'cancelar',
                     {'texto': 'Aberto por engano'})
        db.session.commit()
    assert _alerta_do_local(adm, sul)[1] == []


def test_pedido_do_publico_sem_ninguem_avisado_tambem_entra_no_alerta(app_module,
                                                                      local_sem_ninguem):
    sul = local_sem_ninguem['sul']
    with app_module.app.app_context():
        qr = fabrica.estrutura(app_module, nome_local=SUL)['qr']
    r = app_module.app.test_client().post(f'/q/{qr}/ocorrencia', data={'pedido': 'limpeza'})
    assert r.status_code == 302
    _abrir_chamado(fabrica.entrar(app_module, 't3602.si.enc@trino.com'), sul)
    _d, [alerta] = _alerta_do_local(_admin(app_module), sul)
    assert alerta['texto'].startswith(
        '1 chamado em aberto e 1 aviso do público (QR) sem ninguém avisado')


def test_alerta_fixo_e_a_acao_sao_do_administrador(app_module, local_sem_ninguem):
    from app import User, db
    sul, ger, enc = (local_sem_ninguem[k] for k in ('sul', 'ger', 'enc'))
    _abrir_chamado(fabrica.entrar(app_module, 't3602.si.enc@trino.com'), sul)
    ligar = f'/api/v1/avisos/sem-aviso/{sul}/ligar'
    # A gerente (de outro local) não vê o alerta nem se liga sozinha.
    gerente = fabrica.entrar(app_module, 't3602.si.ger@trino.com')
    d = fabrica.ler(gerente, AVISOS)
    assert d['fixos'] == [] and d['quem_pode_cuidar'] == []
    antes = fabrica.ler(gerente, EU)['avisos_nao_lidos']
    assert gerente.post(ligar, json={'user_id': ger}).status_code == 403
    assert app_module.app.test_client().post(ligar, json={'user_id': ger}).status_code == 401
    assert fabrica.ler(gerente, EU)['avisos_nao_lidos'] == antes
    adm = _admin(app_module)
    # Só gestor ou supervisor ativo resolve o alerta: o encarregado não.
    for uid in (enc, '', 'abc', 999999):
        r = fabrica.enviar(adm, ligar, {'user_id': str(uid)}, status=400)
        assert r['error'].startswith('Escolha um gestor (coordenador ou gerente) ou um supervisor')
    assert adm.post('/api/v1/avisos/sem-aviso/999999/ligar',
                    json={'user_id': ger}).status_code == 404
    with app_module.app.app_context():
        assert {c.name for c in db.session.get(User, ger).clients} == {'Hospital Norte'}
    assert len(_alerta_do_local(adm, sul)[1]) == 1


# ── 6. Passagem: sem modelo ou turno não salva; o rascunho volta ──────────

TURNOS = '/passagem-de-turno/api/turnos'


@pytest.fixture()
def passagem_do_posto(app_module):
    """Shopping Centro com um modelo de passagem (T1 e T2) e dois encarregados."""
    from app import User, db
    from facilities.passagem.models import DiarioConfiguracao
    with app_module.app.app_context():
        loc = fabrica.local()
        admin = User.query.filter_by(email='admin@grupotrino.com.br').one()
        cfg = DiarioConfiguracao(
            client_id=loc.id, nome='Limpeza do shopping',
            turnos_json=json.dumps([{'nome': 'T1'}, {'nome': 'T2'}]),
            campos_json=json.dumps([{'nome': 'Sacos recolhidos', 'codigo': 'sacos',
                                     'tipo': 'numero'}]),
            atividades_json=json.dumps([{'codigo': 'banheiros', 'nome': 'Banheiros limpos',
                                         'obrigatoria': True}]),
            tipos_ocorrencia_json=json.dumps([{'nome': 'Avaria'}]),
            ativo=True, created_by=admin.id)
        db.session.add(cfg)
        fabrica.pessoa(app_module, 't3602.pa.ana@trino.com', 'encarregado', nome='Ana do T1',
                       locais=['Shopping Centro'])
        fabrica.pessoa(app_module, 't3602.pa.bia@trino.com', 'encarregado', nome='Bia do T2',
                       locais=['Shopping Centro'])
        db.session.commit()
        return {'local': loc.id, 'modelo': cfg.id}


def _corpo(cena, **extra):
    corpo = {'client_id': cena['local'], 'configuracao_id': cena['modelo'],
             'data_turno': tempo.hoje().isoformat(), 'turno': 'T1'}
    corpo.update(extra)
    return corpo


def test_passagem_sem_modelo_ou_sem_turno_nao_salva_nem_encerra(app_module, passagem_do_posto):
    from facilities.passagem.models import DiarioTurno
    from facilities.passagem.rotas import MSG_SEM_MODELO, MSG_SEM_TURNO
    c = fabrica.entrar(app_module, 't3602.pa.ana@trino.com')
    for finalizar in (False, True):
        for sem_modelo in ({'configuracao_id': None}, {'configuracao_id': ''}):
            r = c.post(TURNOS, json=_corpo(passagem_do_posto, finalizar=finalizar, **sem_modelo))
            assert r.status_code == 400 and r.get_json()['error'] == MSG_SEM_MODELO
        corpo = _corpo(passagem_do_posto, finalizar=finalizar)
        del corpo['configuracao_id']
        r = c.post(TURNOS, json=corpo)
        assert r.status_code == 400 and r.get_json()['error'] == MSG_SEM_MODELO
        for sem_turno in ('', '   ', None):
            r = c.post(TURNOS, json=_corpo(passagem_do_posto, finalizar=finalizar,
                                           turno=sem_turno))
            assert r.status_code == 400 and r.get_json()['error'] == MSG_SEM_TURNO
    # As frases dizem o que falta e a quem pedir (não "falta o configuracao_id").
    assert 'modelo de passagem' in MSG_SEM_MODELO and 'gestão da operação' in MSG_SEM_MODELO
    assert 'Escolha o turno' in MSG_SEM_TURNO
    with app_module.app.app_context():
        assert DiarioTurno.query.count() == 0


def test_rascunho_salvo_volta_para_a_tela_de_quem_salvou(app_module, passagem_do_posto):
    from facilities.passagem.models import DiarioTurno
    cid, modelo = passagem_do_posto['local'], passagem_do_posto['modelo']
    ana = fabrica.entrar(app_module, 't3602.pa.ana@trino.com')
    tela = f'/api/v1/passagem/turno?client_id={cid}'
    assert fabrica.ler(ana, tela)['rascunhos'] == []
    r = ana.post(TURNOS, json=_corpo(
        passagem_do_posto, finalizar=False, observacao='Faltou pano no 2º andar',
        dados={'sacos': '12', 'atividade:banheiros': {'concluido': True, 'observacao': 'ok'}},
        pendencias=[{'titulo': 'Repor pano', 'prioridade': 'alta'}], envio_id='e' * 32))
    assert r.status_code in (200, 201), r.get_data(as_text=True)
    # A confirmação do servidor: a passagem ficou gravada, em aberto.
    assert r.get_json()['status'] == 'aberto'
    [rasc] = fabrica.ler(ana, tela)['rascunhos']
    assert (rasc['configuracao_id'], rasc['data_turno'], rasc['turno']) == (
        modelo, tempo.hoje().isoformat(), 'T1')
    # As respostas voltam como foram digitadas, sem as chaves do servidor.
    assert rasc['dados'] == {'sacos': '12',
                             'atividade:banheiros': {'concluido': True, 'observacao': 'ok'}}
    assert rasc['observacao'] == 'Faltou pano no 2º andar'
    assert (rasc['pendencias'], rasc['ocorrencias']) == (1, 0)
    assert ' às ' in rasc['salvo_em'] and rasc['id'] == r.get_json()['id']
    # O rascunho é de quem o abriu: a colega do mesmo local não o recebe.
    bia = fabrica.entrar(app_module, 't3602.pa.bia@trino.com')
    assert fabrica.ler(bia, tela)['rascunhos'] == []
    # Salvar de novo regrava o MESMO rascunho (não cria outro).
    r = ana.post(TURNOS, json=_corpo(passagem_do_posto, finalizar=False, dados={'sacos': '15'},
                                     observacao='Faltou pano no 2º andar'))
    assert r.status_code in (200, 201)
    [rasc] = fabrica.ler(ana, tela)['rascunhos']
    assert rasc['dados'] == {'sacos': '15'} and rasc['pendencias'] == 1
    with app_module.app.app_context():
        assert DiarioTurno.query.count() == 1
    # Encerrada, a passagem deixa de ser rascunho.
    r = ana.post(TURNOS, json=_corpo(
        passagem_do_posto, finalizar=True,
        dados={'sacos': '15', 'atividade:banheiros': {'concluido': True}}))
    assert r.status_code in (200, 201), r.get_data(as_text=True)
    assert r.get_json()['status'] == 'encerrado'
    assert fabrica.ler(ana, tela)['rascunhos'] == []


# ── 7a. "Ver como" de cliente: só para ver ────────────────────────────────

def _ver_como(uid):
    return f'/api/v1/admin/usuarios/{uid}/ver-como'


@pytest.fixture()
def conta_de_cliente(app_module):
    """O Grupo GL (cliente do Shopping Centro) com uma conta de cliente. O
    portal do cliente fica DESLIGADO (o padrão): o "Ver como" não depende dele."""
    with app_module.app.app_context():
        ids = fabrica.estrutura(app_module)
        ids['conta'] = fabrica.cliente(app_module, 't3602.vc.cli@gl.com', ids['cliente'])
        from app import User, db
        db.session.get(User, ids['conta']).name = 'Clara Cliente'
        db.session.commit()
    assert app_module.app.config.get('CLIENTE_EXTERNO_LIBERADO') in (False, None)
    return ids


def _conta(app_module, uid):
    from app import User, db
    with app_module.app.app_context():
        u = db.session.get(User, uid)
        return (u.password_hash, u.session_epoch, u.must_change_password, u.totp_ativo,
                u.totp_segredo, u.totp_ultimo_passo, u.failed_login_count, u.is_active, u.role)


def test_administrador_ve_o_portal_como_o_cliente_so_para_ver(app_module, auth_client,
                                                              conta_de_cliente):
    from facilities.core.models import VerComoRegistro
    from facilities.core.ver_como import MSG_SO_VER_CLIENTE
    from facilities.portal.models import Cobranca
    conta, cid = conta_de_cliente['conta'], conta_de_cliente['local']
    antes = _conta(app_module, conta)
    eu_admin = fabrica.ler(auth_client, EU)
    # A tela de Pessoas oferece o "Ver como" do cliente, só para ver.
    pessoas = {p['email']: p for p in fabrica.ler(auth_client, '/api/v1/admin/usuarios')['pessoas']}
    p = pessoas['t3602.vc.cli@gl.com']
    assert p['pode_ver_como'] is True and p['ver_como_so_ver'] is True
    # Pedir "ver e testar envios" não vale para cliente: entra só para ver.
    r = fabrica.enviar(auth_client, _ver_como(conta), {'agir': '1'})
    assert r['destino'] == '/novo/cliente/'
    eu = fabrica.ler(auth_client, EU)
    assert (eu['papel'], eu['nome'], eu['id']) == ('cliente', 'Clara Cliente', conta)
    assert (eu['ver_como']['pessoa'], eu['ver_como']['agir']) == ('Clara Cliente', False)
    # O portal abre como o cliente o vê — com o portal desligado para clientes.
    inicio = fabrica.ler(auth_client, '/api/v1/cliente/')
    assert [x['id'] for x in inicio['linhas']] == [cid]
    assert auth_client.get(f'/api/v1/cliente/locais/{cid}').status_code == 200
    assert auth_client.get('/api/v1/cliente/relatorios').status_code == 200
    assert auth_client.get('/novo/cliente/').status_code == 200
    # O resto do sistema continua fechado, como para o cliente de verdade.
    for url in ('/api/v1/chamados/', '/api/v1/admin/usuarios', f'/api/v1/cadastros/locais/{cid}'):
        assert auth_client.get(url).status_code == 403, url
    # Nenhum envio em nome do cliente — nem cobrança, nem resposta.
    r = auth_client.post('/api/v1/cliente/cobrancas',
                         json={'client_id': cid, 'assunto': 'Teste', 'texto': 'Não deve gravar'})
    assert r.status_code == 403 and r.get_json()['error'] == MSG_SO_VER_CLIENTE
    with app_module.app.app_context():
        assert Cobranca.query.count() == 0
        [reg] = VerComoRegistro.query.all()
        assert (reg.perfil, reg.pode_agir, reg.envios, reg.encerrado_em) == (
            'cliente', False, 0, None)
    # A sessão é a do administrador: ninguém foi derrubado.
    assert fabrica.ler(auth_client, EU)['papel'] == 'cliente'
    # Voltar ao Administrador funciona de dentro do modo.
    assert fabrica.enviar(auth_client, '/api/v1/ver-como/sair')['destino'] == '/novo/admin/usuarios'
    de_volta = fabrica.ler(auth_client, EU)
    assert de_volta['ver_como'] is None and de_volta['id'] == eu_admin['id']
    assert auth_client.get('/api/v1/admin/usuarios').status_code == 200
    with app_module.app.app_context():
        assert VerComoRegistro.query.one().motivo_fim == 'voltou'
    # A conta do cliente não foi tocada (senha, sessão, segunda etapa).
    assert _conta(app_module, conta) == antes


def test_ver_como_de_cliente_nao_abre_o_portal_para_o_cliente(app_module, auth_client,
                                                             conta_de_cliente):
    """A regra de quem ENTRA não mudou: com o portal desligado, a conta de
    cliente continua sem login — só o administrador a vê, pelo "Ver como"."""
    from facilities.core.auth import MSG_LOGIN_RECUSADO
    c = app_module.app.test_client()
    r = c.post('/login', data={'email': 't3602.vc.cli@gl.com', 'password': fabrica.SENHA})
    # A mesma resposta de senha errada (não confirma o par e-mail/senha).
    assert r.status_code == 401 and MSG_LOGIN_RECUSADO in r.get_data(as_text=True)
    assert c.get(EU).status_code == 401
    # E o "Ver como" pede um cliente ativo ligado à conta.
    with app_module.app.app_context():
        solta = fabrica.pessoa(app_module, 't3602.vc.solta@gl.com', 'cliente', nome='Sem Cliente')
    r = fabrica.enviar(auth_client, _ver_como(solta), status=400)
    assert 'não está ligada a um cliente ativo' in r['error']
    assert fabrica.ler(auth_client, EU)['ver_como'] is None


# ── 7b. Foto de conclusão obrigatória por tipo ou por área ────────────────

@pytest.fixture()
def cliente_com_areas(app_module):
    """O Grupo GL com o Shopping Centro, duas áreas (Banheiros e Portaria) e
    um técnico."""
    from app import db
    from facilities.passagem.models import DiarioArea
    with app_module.app.app_context():
        ids = fabrica.estrutura(app_module)
        banheiros = DiarioArea(client_id=ids['local'], nome='Banheiros', ativo=True)
        portaria = DiarioArea(client_id=ids['local'], nome='Portaria', ativo=True)
        db.session.add_all([banheiros, portaria])
        ids['tec'] = fabrica.pessoa(app_module, 't3602.fo.tec@trino.com', 'tecnico',
                                    nome='Téo Técnico', locais=['Shopping Centro'])
        db.session.commit()
        ids.update(banheiros=banheiros.id, portaria=portaria.id)
    return ids


def _cliente_na_tela(c, cid):
    d = fabrica.ler(c, '/api/v1/cadastros/clientes')
    [cli] = [x for x in d['clientes'] if x['id'] == cid]
    return d, cli


def _salvar_regra(c, ids, tipos=(), areas=()):
    return fabrica.enviar(c, f"/api/v1/cadastros/clientes/{ids['cliente']}", {
        'nome': 'Grupo GL', 'empresa_id': ids['empresa'], 'centro_custo': 'GL',
        'foto_conclusao_enviada': '1', 'foto_tipo': list(tipos),
        'foto_area': [str(a) for a in areas]})


def _chamado_em_atendimento(app_module, ids, categoria, area=None):
    from app import User, db
    from facilities.chamados import servico as chs
    with app_module.app.app_context():
        admin = User.query.filter_by(email='admin@grupotrino.com.br').one()
        # Um título por chamado: o mesmo título no mesmo local é o mesmo chamado.
        ch, novo = chs.abrir_sem_duplicar(admin, ids['local'],
                                          f'Serviço de {categoria} (área {area or "nenhuma"})',
                                          categoria=categoria, prioridade='media', area_id=area,
                                          fila='manutencao')
        assert novo
        chs.executar(admin, ch, 'atribuir', {'responsavel_id': str(ids['tec'])})
        chs.executar(db.session.get(User, ids['tec']), ch, 'iniciar', {})
        db.session.commit()
        assert ch.status == 'em_atendimento'
        return ch.id


def _resolver(c, chamado, com_foto=None):
    dados = {'acao': 'resolver', 'texto': 'Serviço feito'}
    if com_foto:
        dados['arquivo'] = (io.BytesIO(com_foto[1]), com_foto[0])
    return c.post(f'/api/v1/chamados/{chamado}/acao', data=dados,
                  content_type='multipart/form-data')


def test_cliente_configura_a_foto_de_conclusao_por_tipo_e_por_area(app_module, auth_client,
                                                                  cliente_com_areas):
    from app import db
    from facilities.cadastros import servico as cad
    from facilities.cadastros.models import Contratante
    from facilities.chamados import servico as chs
    ids = cliente_com_areas
    d, cli = _cliente_na_tela(auth_client, ids['cliente'])
    # O padrão: nenhuma regra (a foto é opcional), e a tela recebe as opções.
    assert cli['foto_conclusao'] == {'tipos': [], 'areas': []}
    assert {'id': 'limpeza', 'nome': 'Limpeza'} in d['categorias_de_chamado'] or \
        ['limpeza', 'Limpeza'] in d['categorias_de_chamado']
    assert {a['id'] for a in cli['areas']} == {ids['banheiros'], ids['portaria']}
    assert 'Shopping Centro · Banheiros' in {a['nome'] for a in cli['areas']}
    # Grava: tipo "Limpeza" e a área "Banheiros". Tipo inventado e área de
    # outro cliente são descartados.
    _salvar_regra(auth_client, ids, tipos=['limpeza', 'inventado'],
                  areas=[ids['banheiros'], 999999])
    _d, cli = _cliente_na_tela(auth_client, ids['cliente'])
    assert cli['foto_conclusao'] == {'tipos': ['limpeza'], 'areas': [ids['banheiros']]}
    with app_module.app.app_context():
        contratante = db.session.get(Contratante, ids['cliente'])
        # A régua de prazo dos chamados não se mistura com a regra da foto.
        assert 'foto_conclusao' not in cad.regua_de(contratante)
        assert set(chs.regua_do_contrato(ids['local'])) >= {'urgente', 'alta', 'media', 'baixa'}
    # Salvar o cliente por um formulário que não traz o bloco mantém a regra.
    fabrica.enviar(auth_client, f"/api/v1/cadastros/clientes/{ids['cliente']}", {
        'nome': 'Grupo GL', 'empresa_id': ids['empresa'], 'centro_custo': 'GL'})
    assert _cliente_na_tela(auth_client, ids['cliente'])[1]['foto_conclusao'] == {
        'tipos': ['limpeza'], 'areas': [ids['banheiros']]}
    # Desmarcar tudo tira a regra.
    _salvar_regra(auth_client, ids)
    assert _cliente_na_tela(auth_client, ids['cliente'])[1]['foto_conclusao'] == {
        'tipos': [], 'areas': []}


def test_chamado_do_tipo_ou_da_area_so_conclui_com_a_foto(app_module, auth_client,
                                                         cliente_com_areas):
    from app import db
    from facilities.chamados.models import Chamado, ChamadoAnexo
    ids = cliente_com_areas
    _salvar_regra(auth_client, ids, tipos=['limpeza'], areas=[ids['banheiros']])
    tec = fabrica.entrar(app_module, 't3602.fo.tec@trino.com')
    do_tipo = _chamado_em_atendimento(app_module, ids, 'limpeza')
    da_area = _chamado_em_atendimento(app_module, ids, 'eletrica', area=ids['banheiros'])
    livre = _chamado_em_atendimento(app_module, ids, 'eletrica', area=ids['portaria'])
    # A tela sabe de antemão (para marcar o campo como obrigatório).
    def regra_na_tela(chamado):
        return fabrica.ler(tec, f'/api/v1/chamados/{chamado}')['chamado']['foto_de_conclusao']
    assert regra_na_tela(do_tipo) == 'o tipo "Limpeza"'
    assert regra_na_tela(da_area) == 'a área "Banheiros"'
    assert regra_na_tela(livre) is None

    def situacao(chamado):
        with app_module.app.app_context():
            ch = db.session.get(Chamado, chamado)
            return ch.status, ChamadoAnexo.query.filter_by(chamado_id=chamado).count()

    for chamado, motivo in ((do_tipo, 'o tipo "Limpeza"'), (da_area, 'a área "Banheiros"')):
        antes = situacao(chamado)
        # Sem foto: recusa clara, nada gravado.
        r = _resolver(tec, chamado)
        assert r.status_code == 400, r.get_data(as_text=True)
        assert r.get_json()['error'].startswith(
            f'Falta a foto do serviço feito: neste cliente, {motivo} só se conclui com foto.')
        assert situacao(chamado) == antes
        # Um PDF não é foto do serviço feito.
        r = _resolver(tec, chamado, ('laudo.pdf', b'%PDF-1.4\n%laudo\n'))
        assert r.status_code == 400 and 'Falta a foto' in r.get_json()['error']
        assert situacao(chamado) == antes
        # Com a foto: conclui, e a foto fica como a de "depois".
        r = _resolver(tec, chamado, ('depois.png', _png()))
        assert r.status_code == 200, r.get_data(as_text=True)
        assert situacao(chamado) == ('resolvido', antes[1] + 1)
        with app_module.app.app_context():
            assert ChamadoAnexo.query.filter_by(chamado_id=chamado).one().momento == 'depois'
    # Fora da regra, a foto continua opcional.
    r = _resolver(tec, livre)
    assert r.status_code == 200, r.get_data(as_text=True)
    assert situacao(livre) == ('resolvido', 0)


# ── 8. O aplicativo instalado: um nome e um ícone só ──────────────────────

def test_os_dois_manifestos_tem_o_mesmo_nome_e_os_mesmos_icones(app_module):
    from facilities.core import app_instalavel as inst
    c = app_module.app.test_client()
    site = json.loads(c.get('/manifest.webmanifest').get_data(as_text=True))
    campo = json.loads(c.get('/app/manifest.webmanifest').get_data(as_text=True))
    for m in (site, campo):
        assert (m['name'], m['short_name']) == (inst.NOME_DO_APP, inst.NOME_CURTO_DO_APP)
    assert (inst.NOME_DO_APP, inst.NOME_CURTO_DO_APP) == ('Trino Facilities', 'Facilities')
    assert site['icons'] == campo['icons'] and len(site['icons']) >= 3
    assert site['theme_color'] == campo['theme_color']
    assert site['background_color'] == campo['background_color']
    # Só muda a tela em que cada um abre (são dois aplicativos instaláveis).
    assert site['id'] != campo['id'] and site['start_url'] != campo['start_url']
    # O ícone da página de instalação é um dos do manifesto, e todos existem.
    caminhos = {i['src'] for i in site['icons']}
    assert f'/static/{inst.ICONE_DO_APP}' in caminhos
    for src in caminhos | {f'/static/{inst.ICONE_DO_IPHONE}'}:
        r = c.get(src)
        assert r.status_code == 200 and r.mimetype == 'image/png', src


def test_toda_tela_leva_o_icone_e_o_nome_para_o_iphone(app_module, auth_client):
    """Android lê o manifesto; o iPhone lê as marcas do ``<head>``. Elas
    estão em toda casca: a porta de entrada, as telas novas, o aplicativo de
    campo e a página de instalação — sempre com o mesmo nome e o mesmo ícone."""
    icone = '<link rel="apple-touch-icon" sizes="180x180" href="/static/pwa/apple-touch-icon.png">'
    nome = '<meta name="apple-mobile-web-app-title" content="Facilities">'
    anonimo = app_module.app.test_client()
    paginas = [(anonimo, '/login'), (anonimo, '/app/instalar'), (auth_client, '/novo/'),
               (auth_client, '/novo/app'), (auth_client, '/app/instalar'),
               (auth_client, '/novo/chamados/')]
    for c, url in paginas:
        r = c.get(url)
        html = r.get_data(as_text=True)
        assert r.status_code == 200, url
        assert icone in html and nome in html, url
        assert html.count('rel="apple-touch-icon"') == 1, url


def test_pagina_de_instalacao_diz_o_mesmo_nome_no_android_e_no_iphone(app_module, auth_client):
    for c in (app_module.app.test_client(), auth_client):
        html = c.get('/app/instalar').get_data(as_text=True)
        # O nome e o ícone que vão aparecer no celular, no alto da página.
        assert 'data-nome-do-app>Facilities</div>' in html
        assert 'src="/static/pwa/icone-192.png"' in html
        assert 'Nome completo: Trino Facilities' in html
        # Os dois roteiros citam o MESMO nome (antes: "Facilities Campo" só no Android).
        android = html.split('Android (Chrome)')[1].split('iPhone (Safari)')[0]
        iphone = html.split('iPhone (Safari)')[1]
        assert '<strong>Facilities</strong>' in android
        assert '<strong>Facilities</strong>' in iphone
        assert 'ícone "Facilities Campo"' not in html
