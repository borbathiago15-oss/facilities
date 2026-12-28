"""O painel "Prejuízo e causa": quanto custou cobrir as faltas, por causa e
por operação.

O caso: o Shopping Centro tem valor de referência de R$ 180,00 por cobertura;
o Hospital Norte não tem. Há coberturas com o custo informado, coberturas só
estimadas, coberturas sem valor, falta sem cobertura, atraso e presença
normal — e o Condomínio Sul sem nenhuma presença lançada.
"""
import io
from datetime import date, time, timedelta
from decimal import Decimal

import pytest

from facilities import dinheiro, tempo
from tests import fabrica

SHOPPING, HOSPITAL, CONDOMINIO = 'Shopping Centro', 'Hospital Norte', 'Condomínio Sul'
API = '/api/v1/painel/prejuizo'
APP = '/api/v1/campo/equipe'


@pytest.fixture()
def cena(app_module):
    from app import db
    from facilities.equipes.models import Funcionario, Posto
    with app_module.app.app_context():
        ids = fabrica.estrutura(app_module)
        for chave, email, papel, locais, extra in (
                ('sup', 'sup.pj@trino.com', 'supervisor', [SHOPPING], {}),
                ('coord', 'coord.pj@trino.com', 'pleno', [SHOPPING, HOSPITAL, CONDOMINIO], {}),
                ('dir', 'dir.pj@trino.com', 'visualizador', [], {'all_clients': True}),
                ('enc', 'enc.pj@trino.com', 'encarregado', [SHOPPING], {}),
                ('tec', 'tec.pj@trino.com', 'tecnico', [SHOPPING], {})):
            ids[chave] = fabrica.pessoa(app_module, email, papel, locais, **extra)
        for n, nome in enumerate((SHOPPING, HOSPITAL, CONDOMINIO), 1):
            loc = fabrica.local(nome)
            pessoas = [Funcionario(client_id=loc.id, nome=f'{quem} {n}')
                       for quem in ('Ana', 'Bia', 'Caio')]
            posto = Posto(client_id=loc.id, nome=f'Portaria {n}', hora_inicio=time(7),
                          hora_fim=time(15))
            db.session.add_all(pessoas + [posto])
            db.session.flush()
            ids[nome] = {'id': loc.id, 'posto': posto.id,
                         'ana': pessoas[0].id, 'bia': pessoas[1].id, 'caio': pessoas[2].id}
        fabrica.local(SHOPPING).valor_cobertura = Decimal('180.00')
        db.session.commit()
    return ids


def _presenca(app_module, cena, nome, dias_atras, situacao='faltou', quem='ana', *,
              cobre=None, causa=None, custo=None, motivo='atestado entregue'):
    """Grava direto no banco (as regras do lançamento têm os testes delas)."""
    from app import db
    from facilities.equipes.models import Cobertura, Presenca
    onde = cena[nome]
    with app_module.app.app_context():
        p = Presenca(client_id=onde['id'], funcionario_id=onde[quem], posto_id=onde['posto'],
                     data=tempo.hoje() - timedelta(days=dias_atras), situacao=situacao,
                     registrada_por=cena['sup'])
        db.session.add(p)
        db.session.flush()
        if cobre:
            db.session.add(Cobertura(presenca_id=p.id, client_id=onde['id'],
                                     funcionario_id=onde[cobre], motivo=motivo, causa=causa,
                                     custo=None if custo is None else Decimal(custo),
                                     registrada_por=cena['sup']))
        db.session.commit()
        return p.id


def _mes_de_lancamentos(app_module, cena):
    p = lambda *a, **k: _presenca(app_module, cena, *a, **k)
    ids = {
        'informada': p(SHOPPING, 1, cobre='bia', causa='atestado', custo='1234.56'),
        'estimada': p(SHOPPING, 2, cobre='bia', causa='falta_sem_aviso'),
        'sem_custo_extra': p(SHOPPING, 3, cobre='bia', causa='atestado', custo='0'),
        'descoberta': p(SHOPPING, 4),
        'sem_valor': p(HOSPITAL, 1, cobre='bia'),
        'do_hospital': p(HOSPITAL, 2, cobre='bia', causa='atestado', custo='100'),
    }
    p(SHOPPING, 1, 'atrasou', 'caio')
    p(SHOPPING, 1, 'veio', 'bia')
    # O período anterior (os 30 dias antes destes 30).
    p(SHOPPING, 35, cobre='bia', causa='ferias_folga', custo='500')
    return ids


def _causas(d):
    return {c['codigo']: (c['coberturas'], c['total_texto'], c['sem_valor']) for c in d['causas']}


def _linhas(d):
    return {x['operacao']: x for g in d['grupos'] for x in g['linhas']}


# ── O dinheiro digitado ───────────────────────────────────────────────────

@pytest.mark.parametrize('texto, valor', [
    ('1.234,56', '1234.56'), ('1234,56', '1234.56'), ('150.50', '150.50'), ('R$ 180', '180.00'),
    (' 0 ', '0.00'), ('1.500', '1500.00'), ('2.000.000', None),
])
def test_o_valor_e_lido_como_se_escreve_no_brasil(texto, valor):
    if valor is None:
        with pytest.raises(dinheiro.ValorInvalido, match='grande demais'):
            dinheiro.ler_valor(texto)
    else:
        assert dinheiro.ler_valor(texto) == Decimal(valor)


@pytest.mark.parametrize('texto', ['abc', '-10', '1,500', '1.23,4', '1e9', '12,345', 'NaN', '١٢',
                                   '9' * 40, '1\x00'])
def test_o_que_nao_e_dinheiro_e_recusado(texto):
    with pytest.raises(dinheiro.ValorInvalido):
        dinheiro.ler_valor(texto)


def test_vazio_nao_e_zero():
    assert dinheiro.ler_valor('') is None and dinheiro.ler_valor(None) is None
    assert dinheiro.ler_valor('  ') is None


# ── As somas ──────────────────────────────────────────────────────────────

def test_soma_o_informado_o_estimado_e_conta_a_parte_o_sem_valor(app_module, cena):
    ids = _mes_de_lancamentos(app_module, cena)
    d = fabrica.ler(fabrica.entrar(app_module, 'coord.pj@trino.com'), API)
    total = d['destaque']
    # 1234,56 + 0 (informado zero) + 100 informados; 180 estimado; 1 sem valor.
    assert total['total_texto'] == 'R$ 1.514,56'
    assert (total['informado'], total['estimado']) == ('R$ 1.334,56', 'R$ 180,00')
    assert (total['n_informado'], total['n_estimado'], total['sem_valor']) == (3, 1, 1)
    assert (total['faltas'], total['cobertas'], total['sem_cobertura'], total['atrasos']) \
        == (6, 5, 1, 1)
    assert d['incompleto'] == ['1 cobertura sem valor', '1 operação sem presença lançada']
    assert _causas(d) == {'atestado': (3, 'R$ 1.334,56', 0),
                          'falta_sem_aviso': (1, 'R$ 180,00', 0),
                          'nao_informada': (1, 'Sem valor informado', 1)}
    assert [c['codigo'] for c in d['causas']][0] == 'atestado'
    assert d['causas'][-1]['rotulo'] == 'Causa não informada'
    linhas = _linhas(d)
    assert linhas[SHOPPING]['total_texto'] == 'R$ 1.414,56'
    assert linhas[SHOPPING]['referencia'] == 'R$ 180,00'
    assert linhas[HOSPITAL]['total_texto'] == 'R$ 100,00'
    assert linhas[HOSPITAL]['referencia'] is None and linhas[HOSPITAL]['sem_valor'] == 1
    # Sem presença lançada não é zero.
    assert linhas[CONDOMINIO]['total_texto'] == 'Sem dados'
    assert linhas[CONDOMINIO]['presencas'] == 0
    # A operação ligada a um cliente sai no grupo dele.
    assert 'Grupo GL' in [g['grupo'] for g in d['grupos']]
    chaves = {x['chave']: x['texto'] for x in d['lacunas']}
    assert CONDOMINIO in chaves['sem_presenca'] and 'não é zero' in chaves['sem_presenca']
    assert chaves['sem_valor'].startswith('1 cobertura sem valor')
    assert chaves['sem_causa'].startswith('1 cobertura sem causa informada')
    # A tendência contra o período anterior.
    assert d['comparacao']['sentido'] == 'sobe'
    assert d['comparacao']['texto'].startswith(
        'R$ 1.014,56 a mais que no período anterior, que somou R$ 500,00 (+203%).')
    assert 'incompleta' in d['comparacao']['texto']
    assert d['serie'] and d['passo'] == 'por semana'
    assert sum(x['faltas'] for x in d['serie']) == 6
    # Do número até o registro que o gerou.
    registros = {x['id']: x for x in d['registros']}
    assert set(registros) == set(ids.values())
    informada = registros[ids['informada']]
    assert informada['valor_texto'] == 'R$ 1.234,56' and informada['origem'] == 'informado'
    assert (informada['faltou'], informada['cobriu'], informada['posto']) \
        == ('Ana 1', 'Bia 1', 'Portaria 1')
    assert informada['causa_rotulo'] == 'Atestado' and informada['motivo'] == 'atestado entregue'
    assert informada['url'].startswith(f"/novo/equipes/locais/{cena[SHOPPING]['id']}/mes?m=")
    assert registros[ids['estimada']]['origem_rotulo'] == 'Estimado (referência da operação)'
    assert registros[ids['sem_valor']]['valor_texto'] is None
    assert registros[ids['descoberta']]['cobriu'] is None
    assert registros[ids['descoberta']]['origem'] == 'sem_cobertura'


def test_sem_dados_nao_e_zero_e_presenca_sem_falta_e_zero(app_module, cena):
    c = fabrica.entrar(app_module, 'coord.pj@trino.com')
    d = fabrica.ler(c, API)
    assert d['destaque']['total_texto'] == 'Sem dados' and d['destaque']['valor'] is None
    assert d['registros'] == [] and d['causas'] == []
    assert d['comparacao']['texto'].startswith('Sem dados para comparar: neste período')
    assert d['material']['total_texto'] == 'Nenhuma saída registrada'
    _presenca(app_module, cena, SHOPPING, 1, 'veio')
    d = fabrica.ler(c, API)
    assert d['destaque']['total_texto'] == 'R$ 0,00' and d['destaque']['faltas'] == 0
    assert d['comparacao']['texto'].startswith('Sem dados para comparar: no período anterior')


def test_so_cobertura_sem_valor_nao_soma_zero(app_module, cena):
    _presenca(app_module, cena, HOSPITAL, 1, cobre='bia')
    d = fabrica.ler(fabrica.entrar(app_module, 'coord.pj@trino.com'),
                    f"{API}?local={cena[HOSPITAL]['id']}")
    assert d['destaque']['total_texto'] == 'Sem valor informado'
    assert d['destaque']['valor'] is None


# ── Quem vê, o quê ────────────────────────────────────────────────────────

def test_cada_perfil_ve_a_carteira_dele(app_module, cena):
    _mes_de_lancamentos(app_module, cena)
    sup = fabrica.entrar(app_module, 'sup.pj@trino.com')
    assert sup.get('/novo/painel/prejuizo').status_code == 200
    d = fabrica.ler(sup, API)
    assert list(_linhas(d)) == [SHOPPING] and d['destaque']['total_texto'] == 'R$ 1.414,56'
    assert HOSPITAL not in str(d)
    fora = fabrica.ler(sup, f"{API}?local={cena[HOSPITAL]['id']}", 403)
    assert 'não está na sua carteira' in fora['error']
    assert sup.get(f"/painel/prejuizo/arquivo.xlsx?local={cena[HOSPITAL]['id']}").status_code == 403
    assert fabrica.ler(fabrica.entrar(app_module, 'dir.pj@trino.com'),
                       API)['destaque']['total_texto'] == 'R$ 1.514,56'
    for email in ('enc.pj@trino.com', 'tec.pj@trino.com'):
        c = fabrica.entrar(app_module, email)
        for url in (API, '/novo/painel/prejuizo', '/painel/prejuizo/arquivo.xlsx'):
            assert c.get(url).status_code == 403, (email, url)


def test_o_cliente_do_portal_nao_ve(app_module, cena):
    app_module.app.config['CLIENTE_EXTERNO_LIBERADO'] = True
    with app_module.app.app_context():
        fabrica.cliente(app_module, 'cli.pj@gl.com', cena['cliente'])
    c = fabrica.entrar_com_codigo(app_module, 'cli.pj@gl.com')
    for url in (API, '/novo/painel/prejuizo', '/painel/prejuizo/arquivo.xlsx'):
        assert c.get(url).status_code in (302, 403), url
        assert 'Portaria' not in c.get(url).get_data(as_text=True)


def test_operacao_de_teste_fica_fora_da_conta(app_module, cena):
    from app import db
    _mes_de_lancamentos(app_module, cena)
    with app_module.app.app_context():
        fabrica.local(SHOPPING).de_teste = True
        db.session.commit()
    c = fabrica.entrar(app_module, 'coord.pj@trino.com')
    d = fabrica.ler(c, API)
    assert d['de_teste_fora'] == 1 and SHOPPING not in _linhas(d)
    assert d['destaque']['total_texto'] == 'R$ 100,00'
    assert cena[SHOPPING]['id'] not in [o['id'] for o in d['opcoes']['operacoes']]
    fabrica.ler(c, f"{API}?local={cena[SHOPPING]['id']}", 403)


def test_filtros_de_periodo_e_de_contrato(app_module, cena):
    from app import db
    _mes_de_lancamentos(app_module, cena)
    c = fabrica.entrar(app_module, 'coord.pj@trino.com')
    hoje = tempo.hoje()
    um_dia = (hoje - timedelta(days=1)).isoformat()
    d = fabrica.ler(c, f'{API}?de={um_dia}&ate={um_dia}')
    assert d['destaque']['total_texto'] == 'R$ 1.234,56' and d['destaque']['faltas'] == 2
    with app_module.app.app_context():
        contrato = fabrica.local(SHOPPING).contrato_id
    d = fabrica.ler(c, f'{API}?contrato={contrato}')
    assert list(_linhas(d)) == [SHOPPING] and d['contrato'] == contrato
    assert d['destaque']['total_texto'] == 'R$ 1.414,56'
    assert f'contrato={contrato}' in d['planilha']
    for ruim in ('local=abc', 'contrato=999999999999999999999', 'local=-1', 'contrato=0'):
        fabrica.ler(c, f'{API}?{ruim}', 403)
    for ruim in ('de=ontem', 'de=2026-02-10&ate=2026-02-01', 'de=0001-01-01&ate=0001-01-02',
                 'ate=0001-01-01', 'de=9999-12-31', 'de=2024-01-01&ate=2026-01-01'):
        assert fabrica.ler(c, f'{API}?{ruim}', 400)['error'], ruim


# ── Onde se informa ───────────────────────────────────────────────────────

def test_o_supervisor_informa_causa_e_valor_e_o_que_esta_errado_nao_grava(app_module, cena):
    from app import db
    from facilities.equipes.models import Cobertura, EscalaTrabalho
    pid = _presenca(app_module, cena, SHOPPING, 0)
    with app_module.app.app_context():
        onde = cena[SHOPPING]
        db.session.add(EscalaTrabalho(client_id=onde['id'], funcionario_id=onde['ana'],
                                      posto_id=onde['posto'], dias_semana='1234567',
                                      data_inicio=tempo.hoje() - timedelta(days=1)))
        db.session.commit()
    sup = fabrica.entrar(app_module, 'sup.pj@trino.com')
    assert ['atestado', 'Atestado'] in fabrica.ler(sup, APP)['causas']
    url = f'{APP}/presencas/{pid}/cobertura'
    base = {'funcionario_id': cena[SHOPPING]['bia'], 'motivo': 'folga trocada'}
    for ruim, frase in (({'causa': 'preguica'}, 'causa da falta'),
                        ({'custo': '-1'}, 'Valor da cobertura'),
                        ({'custo': 'cem'}, 'Valor da cobertura'),
                        ({'custo': '9' * 30}, 'Valor da cobertura')):
        assert frase in fabrica.enviar(sup, url, {**base, **ruim}, 400)['error'], ruim
    with app_module.app.app_context():
        assert Cobertura.query.count() == 0
    fabrica.enviar(sup, url, {**base, 'causa': 'ferias_folga', 'custo': '1.234,50'})
    with app_module.app.app_context():
        c = Cobertura.query.one()
        assert (c.causa, c.custo) == ('ferias_folga', Decimal('1234.50'))
    cob = next(x['presenca']['cobertura'] for loc in fabrica.ler(sup, APP)['locais']
               for x in loc['linhas'] if x['presenca'] and x['presenca']['id'] == pid)
    assert cob['causa'] == 'Férias ou folga' and cob['valor'] == 'R$ 1.234,50'
    # A encarregada vê a equipe, sem o dinheiro.
    enc = fabrica.entrar(app_module, 'enc.pj@trino.com')
    assert 'R$' not in enc.get(APP).get_data(as_text=True)


def test_valor_de_referencia_na_operacao(app_module, cena):
    from facilities.cadastros.models import CadastroEvento
    lid = cena[HOSPITAL]['id']
    url = f'/api/v1/cadastros/centros/{lid}/valor-cobertura'
    _presenca(app_module, cena, HOSPITAL, 1, cobre='bia')
    c = fabrica.entrar(app_module, 'coord.pj@trino.com')

    def valor():
        with app_module.app.app_context():
            return fabrica.local(HOSPITAL).valor_cobertura
    for ruim in ({'valor_cobertura': 'abc'}, {'valor_cobertura': '0'},
                 {'valor_cobertura': '-3'}, {}):
        assert fabrica.enviar(c, url, ruim, 400)['error'], ruim
    assert valor() is None
    fabrica.enviar(c, url, {'valor_cobertura': '189,90'})
    assert valor() == Decimal('189.90')
    assert fabrica.ler(c, f'/api/v1/cadastros/centros/{lid}')['local']['valor_cobertura'] == '189,90'
    d = fabrica.ler(c, f'{API}?local={lid}')
    assert d['destaque']['total_texto'] == 'R$ 189,90' and d['destaque']['n_estimado'] == 1
    with app_module.app.app_context():
        assert CadastroEvento.query.filter_by(entidade='local', entidade_id=lid).count() >= 1
    fabrica.enviar(c, url, {'valor_cobertura': ''})
    assert valor() is None
    for email in ('sup.pj@trino.com', 'enc.pj@trino.com'):
        fabrica.enviar(fabrica.entrar(app_module, email),
                       f"/api/v1/cadastros/centros/{cena[SHOPPING]['id']}/valor-cobertura",
                       {'valor_cobertura': '1'}, 403)
    fabrica.enviar(c, f'/api/v1/cadastros/centros/{2 ** 70}/valor-cobertura',
                   {'valor_cobertura': '1'}, 404)


def test_a_edicao_da_operacao_guarda_o_valor_e_a_trilha_o_mostra(app_module, cena,
                                                                 auth_client):
    lid = cena[SHOPPING]['id']
    antes = next(x for x in fabrica.ler(auth_client, '/api/v1/admin/contratos')['locais']
                 if x['id'] == lid)
    assert antes['valor_cobertura'] == '180,00'
    dados = {'name': SHOPPING, 'is_active': '1', 'contratante_id': str(antes['cliente_id']),
             'estado_id': str(antes['estado_id']), 'valor_cobertura': '200'}
    fabrica.enviar(auth_client, f'/api/v1/admin/contratos/{lid}', dados)
    with app_module.app.app_context():
        assert fabrica.local(SHOPPING).valor_cobertura == Decimal('200.00')
    trilha = fabrica.ler(auth_client, f'/api/v1/cadastros/locais/{lid}/trilha')
    assert 'Valor de referência de uma cobertura' in str(trilha) and 'R$ 200,00' in str(trilha)
    erro = fabrica.enviar(auth_client, f'/api/v1/admin/contratos/{lid}',
                          {**dados, 'valor_cobertura': 'x'}, 400)
    assert 'Valor de referência' in erro['error']


# ── Material e planilha ───────────────────────────────────────────────────

def test_a_saida_de_material_fica_a_parte(app_module, cena):
    from app import db
    from facilities.materiais.models import Material, MovimentoEstoque
    lid = cena[SHOPPING]['id']
    _presenca(app_module, cena, SHOPPING, 1, cobre='bia', custo='50')
    with app_module.app.app_context():
        m = Material(nome='Desinfetante do prejuízo', unidade='L')
        db.session.add(m)
        db.session.flush()
        for tipo, qtd, valor in (('saida', '-2.5', '25.00'), ('saida', '-1', None),
                                 ('consumo', '-1', '10.00')):
            db.session.add(MovimentoEstoque(
                client_id=lid, material_id=m.id, tipo=tipo, quantidade=Decimal(qtd),
                valor=None if valor is None else Decimal(valor), data=tempo.hoje(),
                motivo='vazou', user_id=cena['coord']))
        db.session.commit()
    d = fabrica.ler(fabrica.entrar(app_module, 'coord.pj@trino.com'), API)
    assert d['destaque']['total_texto'] == 'R$ 50,00'
    assert d['material']['total_texto'] == 'R$ 25,00'
    assert (d['material']['saidas'], d['material']['sem_preco']) == (2, 1)
    assert sorted(x['quantidade'] for x in d['material']['linhas']) == ['1 L', '2,5 L']
    assert any(x['chave'] == 'sem_preco' for x in d['lacunas'])


def test_a_planilha_tem_os_mesmos_numeros_e_nao_vira_formula(app_module, cena):
    from openpyxl import load_workbook
    _mes_de_lancamentos(app_module, cena)
    _presenca(app_module, cena, SHOPPING, 5, cobre='bia', causa='outro', custo='1',
              motivo='=1+1\x01')
    r = fabrica.entrar(app_module, 'coord.pj@trino.com').get('/painel/prejuizo/arquivo.xlsx')
    assert r.status_code == 200 and 'attachment' in r.headers['Content-Disposition']
    wb = load_workbook(io.BytesIO(r.data))
    assert wb.sheetnames == ['Resumo', 'Por causa', 'Por operação', 'Faltas e coberturas',
                             'Saída de material']
    resumo = {linha[0]: linha[1] for linha in wb['Resumo'].iter_rows(values_only=True)}
    assert resumo['Custo da cobertura de faltas'] == pytest.approx(1515.56)
    assert 'sem valor' in resumo['Total incompleto']
    operacoes = {x[1]: x for x in wb['Por operação'].iter_rows(min_row=2, values_only=True)}
    assert operacoes[CONDOMINIO][2] == 'Sem dados' and operacoes[CONDOMINIO][6] == 'Sem dados'
    motivos = [c for c in wb['Faltas e coberturas']['G'] if c.value == '=1+1']
    assert motivos and motivos[0].data_type == 's'
    valores = [x[8] for x in wb['Faltas e coberturas'].iter_rows(min_row=2, values_only=True)]
    assert 'Sem valor' in valores and 'Falta sem cobertura' in valores
