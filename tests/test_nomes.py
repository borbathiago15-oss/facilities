"""O nome canônico de um lugar (teste 360, 27/12/2026).

Os casos de ``frontend/src/nomes.casos.json`` rodam aqui e no Vitest
(``frontend/src/nomes.test.ts``): a regra do servidor e a da tela são a mesma.
"""
import json
from pathlib import Path
from types import SimpleNamespace as N

import pytest

from facilities import nomes, textos

CASOS = json.loads((Path(__file__).resolve().parent.parent / 'frontend' / 'src'
                    / 'nomes.casos.json').read_text(encoding='utf-8'))


@pytest.mark.parametrize('caso', CASOS['juntar'], ids=lambda c: c['caso'])
def test_juntar(caso):
    assert nomes.juntar(*caso['partes']) == caso['esperado']


@pytest.mark.parametrize('caso', CASOS['sem_repetir'], ids=lambda c: c['caso'])
def test_sem_repetir(caso):
    assert nomes.sem_repetir(caso['titulo'], *caso['partes']) == caso['esperado']


@pytest.mark.parametrize('caso', CASOS['mesmo_nome'], ids=lambda c: f"{c['a']}={c['b']}")
def test_mesmo_nome(caso):
    assert nomes.mesmo_nome(caso['a'], caso['b']) is caso['esperado']


def _ponto(ponto, ambiente, setor='Geral', operacao='GL Armazém 1', cliente=None,
           contrato=None):
    op = N(name=operacao,
           contratante=N(nome=cliente) if cliente else None,
           contrato=N(nome=contrato) if contrato else None)
    return N(nome=ponto, ambiente=N(nome=ambiente, setor=N(nome=setor, local=op)))


def test_ponto_do_cadastro_simplificado_nao_repete_o_nome_nem_mostra_o_setor_geral():
    p = _ponto('Banheiro 01', 'Banheiro 01')
    assert nomes.onde(p) == 'Banheiro 01'
    assert nomes.onde(p, com_setor=True, com_operacao=True) == 'GL Armazém 1 · Banheiro 01'
    assert nomes.contexto_do_ponto(p) == 'GL Armazém 1'
    assert nomes.ambiente_e_setor('Banheiro 01', 'Geral', 'Banheiro 01') == ''


def test_ponto_do_cadastro_completo_mostra_cada_nivel_uma_vez_na_ordem():
    p = _ponto('Pia', 'Copa', setor='Administrativo')
    assert nomes.onde(p) == 'Copa · Pia'
    assert nomes.onde(p, com_setor=True, com_operacao=True) == (
        'GL Armazém 1 · Administrativo · Copa · Pia')
    assert nomes.contexto_do_ponto(p) == 'GL Armazém 1 · Administrativo · Copa'
    assert nomes.ambiente_e_setor('Copa', 'Administrativo', 'Pia') == 'Administrativo · Copa'


def test_entrada_da_rota_pronta_nao_repete_o_ambiente():
    p = _ponto('Entrada — Recepção', 'Recepção')
    assert nomes.onde(p) == 'Entrada — Recepção'
    assert nomes.contexto_do_ponto(p, com_operacao=False) == ''


def test_onde_com_o_cliente_e_o_contrato_na_frente():
    p = _ponto('Banheiro 01', 'Banheiro 01', operacao='Armazém 1',
               cliente='Grupo GL', contrato='Grupo GL')
    assert nomes.onde(p, com_operacao=True, com_cliente=True) == (
        'Grupo GL · Armazém 1 · Banheiro 01')
    assert nomes.onde(None) == ''
    assert nomes.contexto_do_ponto(None) == ''


def test_hierarquia_da_operacao():
    op = N(name='Armazém 1', contratante=N(nome='Grupo GL'), contrato=N(nome='Grupo GL'))
    assert nomes.hierarquia(op) == 'Grupo GL · Armazém 1'
    op = N(name='Swap', contratante=N(nome='Grupo GL'), contrato=N(nome='Frio 2026'))
    assert nomes.hierarquia(op) == 'Grupo GL · Frio 2026 · Swap'
    # A operação antiga, sem cliente nem contrato.
    assert nomes.hierarquia(N(name='Loja Centro', contratante=None)) == 'Loja Centro'
    assert nomes.hierarquia(None) == ''


def test_linhas_da_hierarquia_dao_nome_a_cada_nivel():
    assert nomes.linhas_da_hierarquia('Grupo GL', 'Frio 2026', 'Swap') == [
        ('Cliente:', 'Grupo GL'), ('Contrato:', 'Frio 2026'), ('Operação:', 'Swap')]
    # O contrato único, de mesmo nome do cliente, não ganha linha.
    assert nomes.linhas_da_hierarquia('Grupo GL', 'grupo  gl', 'Armazém 1') == [
        ('Cliente:', 'Grupo GL'), ('Operação:', 'Armazém 1')]
    assert nomes.linhas_da_hierarquia(None, None, 'Loja Centro') == [
        ('Operação:', 'Loja Centro')]


def test_o_separador_nunca_sai_colado():
    for partes in (['Copa', 'Pia'], ['Copa·Pia'], ['Copa ·Pia', 'Mesa']):
        texto = nomes.juntar(*partes)
        assert '·' in texto
        assert all(p == p.strip() and p for p in texto.split(' · '))
        assert ' ·  ' not in texto and '· ·' not in texto


def test_plural_e_sem_dados():
    assert textos.plural(1, 'aviso', 'avisos') == '1 aviso'
    assert textos.plural(3, 'aviso', 'avisos') == '3 avisos'
    assert textos.plural(0, 'aviso', 'avisos') == '0 avisos'
    assert textos.plural(0, 'aviso', 'avisos', 'nenhum aviso') == 'nenhum aviso'
    assert textos.palavra(1, 'operação', 'operações') == 'operação'
    assert textos.palavra(2, 'operação', 'operações') == 'operações'
    assert textos.ou_sem_dados(None) == 'Sem dados'
    assert textos.ou_sem_dados('—') == 'Sem dados'
    assert textos.ou_sem_dados('') == 'Sem dados'
    # Zero medido é dado: aparece.
    assert textos.ou_sem_dados(0) == '0'
    assert textos.ou_sem_dados('0,0', ' h') == '0,0 h'


# ── As datas relativas (facilities/tempo.py::dia_relativo) ────────────────

def test_dia_relativo_so_diz_hoje_para_hoje():
    from datetime import date, datetime
    from facilities import tempo
    hoje = date(2026, 12, 27)
    assert tempo.dia_relativo(date(2026, 12, 27), hoje) == 'hoje'
    assert tempo.dia_relativo(date(2026, 12, 26), hoje) == 'ontem'
    assert tempo.dia_relativo(date(2026, 12, 28), hoje) == 'amanhã'
    assert tempo.dia_relativo(date(2026, 12, 20), hoje) == '20/12/2026'
    assert tempo.dia_relativo(None, hoje) == ''
    # 01:30 UTC do dia 28 ainda é dia 27 em Brasília: é "hoje", não "amanhã".
    assert tempo.dia_relativo(datetime(2026, 12, 28, 1, 30), hoje) == 'hoje'
    assert tempo.dia_relativo(datetime(2026, 12, 28, 3, 30), hoje) == 'amanhã'
    assert tempo.e_hoje(datetime(2026, 12, 28, 1, 30), hoje)
    assert not tempo.e_hoje(date(2026, 12, 28), hoje)
    assert not tempo.e_hoje(None, hoje)


# ── Data inválida nunca vira "hoje" em silêncio (testes novos, 27/12/2026) ──

def test_ler_dia_recusa_data_invalida_com_motivo_e_acao():
    import pytest
    from datetime import date
    from facilities import tempo
    assert tempo.ler_dia('2026-12-27') == date(2026, 12, 27)
    # Ausência não é erro: vale o padrão da tela.
    assert tempo.ler_dia('', vazio=date(2026, 1, 1)) == date(2026, 1, 1)
    assert tempo.ler_dia(None) is None
    for errada in ('2026-02-31', '31/02/2026', 'ontem', '2026-13-01', '0000-00-00'):
        with pytest.raises(tempo.DataInvalida) as e:
            tempo.ler_dia(errada, rotulo='O dia')
        texto = str(e.value)
        assert errada in texto and 'não é uma data válida' in texto
        assert 'tente de novo' in texto and texto.startswith('O dia ')


def test_ler_mes_e_ler_ano_recusam_o_que_nao_existe():
    import pytest
    from datetime import date
    from facilities import tempo
    assert tempo.ler_mes('2026-12') == date(2026, 12, 1)
    assert tempo.ler_mes('', vazio=date(2026, 5, 1)) == date(2026, 5, 1)
    for errado in ('2026-13', 'dezembro', '12/2026'):
        with pytest.raises(tempo.DataInvalida, match='não é um mês válido'):
            tempo.ler_mes(errado)
    assert tempo.ler_ano('2026') == 2026 and tempo.ler_ano('', vazio=2025) == 2025
    for errado in ('dois mil', '1890', '99999'):
        with pytest.raises(tempo.DataInvalida, match='Escolha um ano entre 2000 e 2100'):
            tempo.ler_ano(errado)


def test_periodo_invertido_e_recusado_nao_invertido_em_silencio():
    import pytest
    from datetime import date
    from facilities import tempo
    assert tempo.exigir_periodo(date(2026, 12, 1), date(2026, 12, 27))
    with pytest.raises(tempo.DataInvalida, match='é depois da data final'):
        tempo.exigir_periodo(date(2026, 12, 27), date(2026, 12, 1))


def test_data_invalida_responde_400_com_a_mensagem(app_module):
    """A recusa chega à tela como 400 com o motivo — JSON para a tela nova."""
    from facilities import tempo
    app = app_module.app

    # O Flask não deixa registrar rota depois da primeira resposta: o teste
    # chama direto o tratador registrado para ``DataInvalida``.
    with app.test_request_context('/api/v1/qualquer?dia=2026-02-31'):
        tratador = app.error_handler_spec[None][None][tempo.DataInvalida]
        try:
            tempo.ler_dia('2026-02-31')
        except tempo.DataInvalida as erro:
            corpo, codigo = tratador(erro)
        assert codigo == 400
        assert 'não é uma data válida' in corpo.get_json()['error']


def test_data_invalida_na_navegacao_tem_titulo_proprio(app_module):
    """Na navegação a recusa é a página de erro, com o título "Data inválida"
    — o 400 de sempre ("Formulário vencido") diria outra coisa."""
    from facilities import tempo
    app = app_module.app
    with app.test_request_context('/qualquer?dia=2026-02-31', headers={'Accept': 'text/html'}):
        tratador = app.error_handler_spec[None][None][tempo.DataInvalida]
        try:
            tempo.ler_dia('2026-02-31')
        except tempo.DataInvalida as erro:
            html, codigo = tratador(erro)
        assert codigo == 400
        assert 'Data inválida' in html and 'Formulário vencido' not in html
        assert 'não é uma data válida' in html
