"""Relatório mensal do cliente (decisões do dono, 18/10/2026): tela + PDF +
Excel; fotos em amostra automática que a gestão pode trocar; o cliente só vê
o relatório liberado; nada de custo nem nome da equipe."""
import io
import json
from datetime import date, datetime, time, timedelta

import pytest

from facilities import tempo
from tests import fabrica
from tests.test_rotas_servico import Arquivo, _png

SETEMBRO = date(2026, 9, 1)


def _utc(dia, hhmm):
    h, m = map(int, hhmm.split(':'))
    return tempo.para_utc(dia, time(h, m))


@pytest.fixture()
def cena(app_module):
    from app import User, db
    from facilities.chamados import servico as chs
    from facilities.chamados.models import ChamadoAnexo
    from facilities.core.anexos import storage
    from facilities.rotas import servico as s
    with app_module.app.app_context():
        ids = fabrica.estrutura(app_module)
        loc = fabrica.local()
        asg = fabrica.pessoa(app_module, 'asg.rel@trino.com', 'encarregado',
                             locais=['Shopping Centro'], nome='Ana Limpeza')
        coord = fabrica.pessoa(app_module, 'coord.rel@trino.com', 'pleno',
                               locais=['Shopping Centro'], nome='Carla Coordenadora')
        fabrica.pessoa(app_module, 'sup.rel@trino.com', 'supervisor', locais=['Shopping Centro'])
        fabrica.pessoa(app_module, 'fora.rel@trino.com', 'pleno', locais=['Hospital Norte'])
        m = s.criar_modelo(loc.id, {'nome': 'Banheiro'}, None)
        s.publicar(m, s.normalizar_itens([{'texto': 'Piso limpo?', 'tipo': 'sim_nao',
                                           'problema_se': 'nao'}]), {'exige_foto_depois': '1'},
                   None)
        rota = s.salvar_rota(loc, None, {'nome': 'Limpeza', 'turno': 'T1', 'hora_inicio': '07:00',
                                         'hora_fim': '15:00', 'tolerancia_min': '30',
                                         'dias_semana': '1234567'})
        s.salvar_item(rota, None, {'ponto_id': ids['ponto'], 'modelo_id': m.id,
                                   'horarios': '09:00'})
        db.session.commit()
        for dia in (date(2026, 9, 14), date(2026, 9, 15)):
            s.gerar(dia, agora_utc=_utc(dia, '00:00'))
        db.session.commit()
        from facilities.rotas.models import TarefaDia
        t14 = TarefaDia.query.filter_by(data=date(2026, 9, 14)).one()
        u = db.session.get(User, asg)
        s.registrar_execucao(u, {'envio_id': 'rel-0000001', 'ponto': t14.ponto.codigo_qr,
                                 'tarefa_id': t14.id, 'respostas': {'piso_limpo': 'nao'},
                                 'sem_sinal': True, 'lido_em': _utc(t14.data, '09:05').isoformat()},
                             {'depois': [Arquivo()]}, agora_utc=_utc(t14.data, '09:06'))
        s.fechar_perdidas(_utc(date(2026, 9, 16), '00:00'))
        ch = chs.abrir(db.session.get(User, coord), loc.id, 'Lâmpada queimada')
        db.session.flush()
        ch.aberto_em = _utc(date(2026, 9, 10), '08:00')
        ch.prazo = _utc(date(2026, 9, 13), '08:00')
        ch.status, ch.solucao = 'fechado', 'Trocada'
        ch.resolvido_em = _utc(date(2026, 9, 11), '08:00')
        storage().save('teste/rel-depois.png', _png(), 'image/png')
        db.session.add(ChamadoAnexo(chamado_id=ch.id, nome='d.png', mime='image/png',
                                    storage_key='teste/rel-depois.png', momento='depois'))
        db.session.commit()
        ids.update(asg=asg, coord=coord, chamado=ch.id)
    return ids


def _dados(app_module, cena):
    from app import Client, db
    from facilities.relatorios import cliente as rel
    return rel.dados(db.session.get(Client, cena['local']), SETEMBRO,
                     agora=_utc(date(2026, 10, 18), '12:00'))


def test_numeros_do_mes(app_module, cena):
    with app_module.app.app_context():
        d = _dados(app_module, cena)
        assert d['nome_do_mes'] == 'setembro de 2026'
        rot = d['rotinas'][0]
        # As NCs do checklist de 14/09 abriram chamado (bloco A) — conta como aberto.
        assert (rot['previstas'], rot['no_prazo'], rot['nao_feitas']) == (2, 1, 1)
        assert rot['pct'] == 50.0
        c = d['chamados']
        assert c['resolvidos'] == 1 and c['pct_no_prazo'] == 100.0
        assert c['tempo_medio_h'] == 24.0
        assert d['ncs']['total'] == 1 and d['ncs']['itens'] == [('Piso limpo?', 1)]


def test_fotos_amostra_e_escolha(app_module, cena):
    from app import User, db
    from facilities.relatorios import cliente as rel
    with app_module.app.app_context():
        todas = rel.candidatas(cena['local'], SETEMBRO)
        assert {f['tipo'] for f in todas} == {'execucao', 'chamado'}
        assert all('Ana' not in f['legenda'] for f in todas)
        fotos, automatica = rel.fotos_do_relatorio(None, todas)
        assert automatica and len(fotos) == 2
        coord = db.session.get(User, cena['coord'])
        r = rel.escolher_fotos(cena['local'], SETEMBRO, [todas[0]['ref'], 'execucao:99999'], coord)
        db.session.commit()
        fotos, automatica = rel.fotos_do_relatorio(r, todas)
        assert not automatica and [f['ref'] for f in fotos] == [todas[0]['ref']]
        with pytest.raises(rel.RegraDoRelatorio):
            rel.escolher_fotos(cena['local'], SETEMBRO, [], db.session.get(User, cena['asg']))


def test_liberar_so_mes_fechado_e_so_a_gestao(app_module, cena):
    from app import User, db
    from facilities.relatorios import cliente as rel
    with app_module.app.app_context():
        coord = db.session.get(User, cena['coord'])
        with pytest.raises(rel.RegraDoRelatorio, match='ainda não acabou'):
            rel.liberar(cena['local'], tempo.hoje().replace(day=1), coord)
    # O supervisor abre o relatório, mas não libera.
    sup = fabrica.entrar(app_module, 'sup.rel@trino.com')
    url = f"/relatorios/cliente/{cena['local']}/2026-09"
    assert sup.get('/novo' + url).status_code == 200
    d = fabrica.ler(sup, '/api/v1' + url)
    assert d['mes_fechado'] is True and d['pode_gerir'] is False and d['escolha'] is None
    j = fabrica.enviar(sup, '/api/v1' + url + '/liberar', status=400)
    assert j['error'] == 'Quem libera o relatório para o cliente é a gestão.'
    with app_module.app.app_context():
        assert rel.relatorio_do_mes(cena['local'], SETEMBRO) is None
    # Coordenador de outro local: nem a tela, nem os dados, nem o arquivo.
    fora = fabrica.entrar(app_module, 'fora.rel@trino.com')
    assert fora.get('/novo' + url).status_code == 403
    r = fora.get('/api/v1' + url)
    assert r.status_code == 403 and r.is_json and 'queimada' not in r.get_data(as_text=True)
    assert fora.get(url + '/arquivo.pdf').status_code == 403
    assert fora.post('/api/v1' + url + '/liberar').status_code == 403
    with app_module.app.app_context():
        assert rel.relatorio_do_mes(cena['local'], SETEMBRO) is None


def test_ciclo_gestao_e_cliente(app_module, cena):
    from facilities.relatorios import cliente as rel
    coord = fabrica.entrar(app_module, 'coord.rel@trino.com')
    url = f"/relatorios/cliente/{cena['local']}/2026-09"
    api = '/api/v1' + url
    # Mês fechado: nenhuma tarefa em aberto (vencida ou a vencer).
    # (``previstas_no_mes`` só existe no mês em andamento — estresse 3.)
    rotinas = [{'ambiente': 'Banheiro masculino 2º andar', 'previstas': 2, 'no_prazo': 1,
                'com_atraso': 0, 'nao_feitas': 1, 'vencidas': 0, 'a_vencer': 0,
                'pct': '50,0%', 'previstas_no_mes': None}]
    d = fabrica.ler(coord, api)
    # As rotinas por ambiente e os chamados do mês; a gestão pode liberar.
    assert d['corpo']['rotinas'] == rotinas
    assert [(ch['titulo'], ch['situacao']) for ch in d['corpo']['chamados']['lista']] == [
        ('Lâmpada queimada', 'Fechado · no prazo')]
    assert d['pode_gerir'] is True and d['mes_fechado'] is True and d['liberado_em'] is None
    assert len(d['escolha']['todas']) == 2          # as fotos que a gestão pode trocar
    assert fabrica.frases(fabrica.enviar(coord, api + '/recado',
                                         {'recado': 'Reforçamos o 2º andar.'})) == ['Recado salvo.']
    # Antes de liberar, o cliente não vê.
    app_module.app.config['CLIENTE_EXTERNO_LIBERADO'] = True
    with app_module.app.app_context():
        fabrica.cliente(app_module, 'cli.rel@gl.com', cena['cliente'])
    cli = fabrica.entrar_com_codigo(app_module, 'cli.rel@gl.com')
    url_cli = f"/cliente/relatorios/{cena['local']}/2026-09"
    api_cli = '/api/v1' + url_cli
    r = cli.get(api_cli)
    assert r.status_code == 404 and r.is_json
    assert cli.get('/novo' + url_cli).status_code == 404
    assert cli.get(url_cli + '/arquivo.pdf').status_code == 404
    assert fabrica.ler(cli, '/api/v1/cliente/relatorios') == {'relatorios': []}
    frases = fabrica.frases(fabrica.enviar(coord, api + '/liberar'))
    with app_module.app.app_context():
        liberado_em = rel.relatorio_do_mes(cena['local'], SETEMBRO).liberado_em
        assert liberado_em is not None
    # A confirmação diz o mês, para quem, quando e por quem.
    confirmacao = ('Relatório de setembro de 2026 liberado para Grupo GL em '
                   f'{tempo.fmt(liberado_em, "%d/%m/%Y às %H:%M")} por Carla Coordenadora.')
    assert frases == [confirmacao]
    d = fabrica.ler(coord, api)
    assert d['liberado_em'] is not None
    assert d['liberacao'] == {'texto': confirmacao, 'impedimentos': []}
    [item] = fabrica.ler(cli, '/api/v1/cliente/relatorios')['relatorios']
    assert {k: item[k] for k in ('mes', 'local', 'url', 'pdf')} == {
        'mes': 'Setembro de 2026', 'local': 'Shopping Centro', 'url': '/novo' + url_cli,
        'pdf': url_cli + '/arquivo.pdf'}
    assert cli.get('/novo' + url_cli).status_code == 200
    r = cli.get(api_cli)
    d = r.get_json()
    assert d['recado'] == 'Reforçamos o 2º andar.' and d['nome_do_mes'] == 'Setembro de 2026'
    assert d['corpo']['rotinas'] == rotinas
    # As fotos do relatório saem pelos endereços do portal, não pelos da equipe.
    fotos = [f['url'] for f in d['corpo']['fotos']]
    assert len(fotos) == 2 and all(u.startswith('/cliente/fotos/') for u in fotos)
    assert all(cli.get(u).mimetype == 'image/png' for u in fotos)
    # Nada da gestão (liberar, escolher as fotos), de custo nem nome da equipe.
    assert set(d) == {'local', 'mes', 'nome_do_mes', 'recado', 'corpo', 'links'}
    pag = json.dumps(d, ensure_ascii=False)
    for proibido in ('Ana Limpeza', 'Carla Coordenadora', 'R$', 'liberar', 'pode_gerir'):
        assert proibido not in pag, proibido
    # PDF e Excel.
    from pypdf import PdfReader
    r = cli.get(url_cli + '/arquivo.pdf')
    assert r.mimetype == 'application/pdf'
    texto = ''.join(p.extract_text() for p in PdfReader(io.BytesIO(r.data)).pages)
    assert 'Relatório mensal' in texto and 'setembro de 2026' in texto
    assert 'Ana Limpeza' not in texto and 'Carla' not in texto
    from openpyxl import load_workbook
    r = cli.get(url_cli + '/arquivo.xlsx')
    wb = load_workbook(io.BytesIO(r.data))
    # Os chamados e os elogios têm o resumo numa aba e a lista na outra: os
    # MESMOS números da tela (a lista sozinha não dizia quantos eram).
    assert wb.sheetnames == ['Resumo', 'Rotinas por ambiente', 'Resumo dos chamados', 'Chamados',
                             'Não conformidades', 'Avisos, visitas, cobranças',
                             'Resumo dos elogios', 'Elogios']
    resumo = {a: b for a, b in wb['Resumo dos chamados'].iter_rows(min_row=2, max_col=2,
                                                                  values_only=True)}
    ch = d['corpo']['chamados']
    assert (resumo['Abertos no mês'], resumo['Resolvidos no mês']) == (
        ch['abertos'], ch['resolvidos']) == (1, 1)
    assert resumo['No prazo (%)'] == 100 and resumo['Em resumo'] == ch['resumo']
    # Setembro fechou: "no fim do mês", não "até agora".
    assert resumo['Em aberto no fim do mês'] == 0 and 'Em aberto até agora' not in resumo
    geral = {a: (b, c) for a, b, c in wb['Resumo'].iter_rows(min_row=2, max_col=3,
                                                             values_only=True)}
    assert geral['Mês'] == ('setembro de 2026', 'Mês fechado')
    assert geral['Cliente'][0] == 'Grupo GL' and geral['Operação'][0] == 'Shopping Centro'
    # Sem aviso pelo QR no mês: "Sem dados" na célula — não vazia, não zero.
    assert geral['Avisos pelo QR no prazo'] == ('Sem dados', 'nada a medir')
    elogios = {a: b for a, b in wb['Resumo dos elogios'].iter_rows(min_row=2, max_col=2,
                                                                  values_only=True)}
    assert elogios['Avaliações pelo QR no mês'] == 0
    assert elogios['Média de estrelas (de 5)'] == 'Sem dados'
    # Recolher tira do portal.
    assert fabrica.frases(fabrica.enviar(coord, api + '/recolher')) == [
        'Relatório retirado do cliente: ele deixa de ver até você liberar de novo.']
    assert fabrica.ler(coord, api)['liberacao'] is None
    assert cli.get(api_cli).status_code == 404
    assert cli.get('/novo' + url_cli).status_code == 404
    assert cli.get(url_cli + '/arquivo.pdf').status_code == 404
    assert fabrica.ler(cli, '/api/v1/cliente/relatorios') == {'relatorios': []}


def _outro_contratante(app_module, email='cli.hn@hn.com'):
    """O Hospital Norte passa a ser de outro cliente, com a conta de portal dele."""
    from app import db
    from facilities.cadastros import servico as cad
    with app_module.app.app_context():
        emp = cad.salvar_empresa(None, {'nome': 'Outra empresa'}, None)
        hn = cad.salvar_contratante(None, {'nome': 'Grupo HN', 'empresa_id': emp.id}, None)
        db.session.flush()
        fabrica.local('Hospital Norte').contratante_id = hn.id
        db.session.commit()
        fabrica.cliente(app_module, email, hn.id)
    return fabrica.entrar_com_codigo(app_module, email)


def test_de_ponta_a_ponta_so_o_cliente_daquele_contratante_le(app_module, cena):
    app_module.app.config['CLIENTE_EXTERNO_LIBERADO'] = True
    with app_module.app.app_context():
        fabrica.cliente(app_module, 'cli.gl@gl.com', cena['cliente'])
    dono = fabrica.entrar_com_codigo(app_module, 'cli.gl@gl.com')
    outro = _outro_contratante(app_module)
    coord = fabrica.entrar(app_module, 'coord.rel@trino.com')
    url = f"/cliente/relatorios/{cena['local']}/2026-09"
    fabrica.enviar(coord, f"/api/v1/relatorios/cliente/{cena['local']}/2026-09/liberar")
    # O cliente daquele contratante lê: a lista, o relatório, o PDF e a foto.
    [item] = fabrica.ler(dono, '/api/v1/cliente/relatorios')['relatorios']
    d = fabrica.ler(dono, '/api/v1' + url)
    assert item['local'] == d['local']['nome'] == 'Shopping Centro'
    assert dono.get(url + '/arquivo.pdf').mimetype == 'application/pdf'
    fotos = [f['url'] for f in d['corpo']['fotos']]
    assert fotos and all(dono.get(u).status_code == 200 for u in fotos)
    # O de outro contratante continua sem ver: nem a lista, nem o relatório,
    # nem os arquivos, nem as fotos.
    assert fabrica.ler(outro, '/api/v1/cliente/relatorios') == {'relatorios': []}
    for caminho in ('/api/v1' + url, url + '/arquivo.pdf', url + '/arquivo.xlsx', *fotos):
        assert outro.get(caminho).status_code == 404, caminho


def test_liberar_diz_quando_o_cliente_ainda_nao_consegue_ver(app_module, cena):
    """Liberar não basta: portal desligado ou cliente sem acesso. A tela diz
    o motivo e o que fazer, em vez de prometer que o cliente já vê."""
    from facilities.relatorios import cliente as rel
    coord = fabrica.entrar(app_module, 'coord.rel@trino.com')
    api = f"/api/v1/relatorios/cliente/{cena['local']}/2026-09"
    app_module.app.config['CLIENTE_EXTERNO_LIBERADO'] = False
    recados = fabrica.enviar(coord, api + '/liberar')['recados']
    assert [r['tipo'] for r in recados] == ['success', 'warning', 'warning']
    assert recados[0]['texto'].startswith('Relatório de setembro de 2026 liberado para Grupo GL ')
    desligado = ('O portal do cliente está desligado neste sistema: o cliente ainda NÃO '
                 'consegue abrir o relatório. A liberação fica registrada e ele passa a ver '
                 'quando o portal for ligado. Para entregar agora, baixe o PDF.')
    sem_conta = ('Grupo GL ainda não tem acesso ao portal: ninguém de lá consegue abrir o '
                 'relatório. Crie o acesso em Pessoas e acessos, com o perfil Cliente.')
    assert [r['texto'] for r in recados[1:]] == [desligado, sem_conta]
    assert fabrica.ler(coord, api)['liberacao']['impedimentos'] == [desligado, sem_conta]
    # A operação sem cliente ligado: ninguém vê, e a frase diz onde ligar.
    with app_module.app.app_context():
        from app import db
        loc = fabrica.local()
        loc.contratante_id = None
        assert rel.por_que_o_cliente_nao_ve(loc)[-1] == (
            'Esta operação não está ligada a um cliente, então ninguém vai ver no portal. '
            'Ligue a operação ao cliente em Cadastros › Operações.')
        db.session.rollback()


def test_mes_invalido_e_recusado_e_sem_mes_abre_o_mes_atual():
    """Sem mês os relatórios abrem no mês ATUAL — era o mês passado (teste
    360-3). O mês errado é recusado com o motivo e o que fazer: não vira o
    mês de hoje em silêncio (teste de persona, 27/12/2026)."""
    from facilities.relatorios.cliente import mes_de
    for errado in ('abc', '2026-13', '2026-9-01', '09/2026'):
        with pytest.raises(tempo.DataInvalida) as recusa:
            mes_de(errado, hoje=date(2026, 10, 18))
        assert str(recusa.value) == (f'O mês do relatório “{errado}” não é um mês válido. '
                                     'Escolha o mês e o ano na lista e tente de novo.')
    assert mes_de('', hoje=date(2026, 10, 18)) == date(2026, 10, 1)
    assert mes_de(None, hoje=date(2027, 1, 1)) == date(2027, 1, 1)
    assert mes_de('2026-07', hoje=date(2026, 10, 18)) == date(2026, 7, 1)
