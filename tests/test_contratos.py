"""Cliente › Contrato › Operação (decisão do dono, 27/12/2026) — as regras,
direto no serviço de cadastros.

* todo cliente nasce com o "contrato único" (de mesmo nome) e esse contrato
  acompanha a troca de nome do cliente;
* a operação com cliente está sempre num contrato DESSE cliente: sem escolha,
  o contrato único; contrato de outro cliente é recusado; trocou de cliente,
  vai para o contrato único do novo;
* operação sem cliente não tem contrato;
* contrato com operação ativa não desativa; nome não se repete no cliente;
* a tela escreve Cliente · Contrato · Operação sem repetir o nome igual.
"""
import pytest

from tests import fabrica


@pytest.fixture()
def ctx(app_module):
    with app_module.app.app_context():
        yield app_module


def _s():
    from facilities.cadastros import servico
    return servico


def _contratos(cliente_id):
    from facilities.cadastros.models import Contrato
    return Contrato.query.filter_by(contratante_id=cliente_id).order_by(Contrato.id).all()


def test_cliente_nasce_com_o_contrato_unico_e_a_operacao_entra_nele(ctx):
    ids = fabrica.estrutura(ctx)
    from app import Client, db
    [unico] = _contratos(ids['cliente'])
    assert unico.nome == 'Grupo GL' and unico.is_active
    loc = db.session.get(Client, ids['local'])
    assert loc.contrato_id == unico.id and loc.contrato.nome == 'Grupo GL'
    assert unico.operacoes == [loc]
    # A trilha registrou o contrato.
    from facilities.cadastros.models import CadastroEvento
    assert CadastroEvento.query.filter_by(entidade='contrato', entidade_id=unico.id,
                                          acao='criado').count() == 1


def test_o_contrato_unico_acompanha_o_nome_do_cliente(ctx):
    ids = fabrica.estrutura(ctx)
    s = _s()
    from app import db
    from facilities.cadastros.models import Contratante
    cli = db.session.get(Contratante, ids['cliente'])
    outro = s.salvar_contrato(None, {'nome': 'Frio 2026'}, None, contratante=cli)
    s.salvar_contratante(cli, {'nome': 'Grupo GL Logística', 'empresa_id': ids['empresa'],
                               'centro_custo': 'GL'}, None)
    db.session.commit()
    nomes = sorted(k.nome for k in _contratos(cli.id))
    assert nomes == ['Frio 2026', 'Grupo GL Logística']
    assert outro.nome == 'Frio 2026'


def test_operacao_escolhe_contrato_do_proprio_cliente(ctx):
    ids = fabrica.estrutura(ctx)
    s = _s()
    from app import Client, db
    from facilities.cadastros.models import Contratante
    cli = db.session.get(Contratante, ids['cliente'])
    frio = s.salvar_contrato(None, {'nome': 'Frio 2026'}, None, contratante=cli)
    db.session.flush()
    loc = db.session.get(Client, ids['local'])
    s.vincular_local(loc, {'contratante_id': cli.id, 'estado_id': ids['estado'],
                           'contrato_id': frio.id}, None)
    assert loc.contrato_id == frio.id
    # Salvar de novo sem dizer o contrato não tira a operação de onde está.
    s.vincular_local(loc, {'contratante_id': cli.id, 'estado_id': ids['estado']}, None)
    assert loc.contrato_id == frio.id
    # "Novo contrato…" no formulário da operação cria e já liga.
    s.vincular_local(loc, {'contratante_id': cli.id, 'estado_id': ids['estado'],
                           'contrato_novo': 'Swap 2027'}, None)
    assert loc.contrato.nome == 'Swap 2027' and loc.contrato.contratante_id == cli.id
    # O mesmo nome de novo (com outra caixa) reaproveita: não cria repetido.
    s.vincular_local(loc, {'contratante_id': cli.id, 'estado_id': ids['estado'],
                           'contrato_novo': 'swap 2027'}, None)
    assert [k.nome for k in _contratos(cli.id)].count('Swap 2027') == 1


def test_contrato_de_outro_cliente_e_recusado_e_trocar_de_cliente_troca_o_contrato(ctx):
    ids = fabrica.estrutura(ctx)
    s = _s()
    from app import Client, db
    outro = s.salvar_contratante(None, {'nome': 'Rede Norte', 'empresa_id': ids['empresa'],
                                        'centro_custo': 'RN'}, None)
    db.session.commit()
    [do_outro] = _contratos(outro.id)
    loc = db.session.get(Client, ids['local'])
    with pytest.raises(s.CadastroInvalido, match='contrato deste cliente'):
        s.vincular_local(loc, {'contratante_id': ids['cliente'], 'estado_id': ids['estado'],
                               'contrato_id': do_outro.id}, None)
    db.session.rollback()
    loc = db.session.get(Client, ids['local'])
    # Mudou de cliente sem dizer o contrato: vai para o contrato único do novo.
    s.vincular_local(loc, {'contratante_id': outro.id, 'estado_id': ids['estado']}, None)
    assert loc.contrato_id == do_outro.id
    # Ficou sem cliente: fica sem contrato.
    s.vincular_local(loc, {'contratante_id': '', 'estado_id': ''}, None)
    assert loc.contratante_id is None and loc.contrato_id is None


def test_contrato_com_operacao_ativa_nao_desativa_e_nome_nao_repete(ctx):
    ids = fabrica.estrutura(ctx)
    s = _s()
    from app import Client, db
    from facilities.cadastros.models import Contratante
    cli = db.session.get(Contratante, ids['cliente'])
    [unico] = _contratos(cli.id)
    with pytest.raises(s.CadastroInvalido, match='operação ativa'):
        s.definir_ativo_simples('contrato', unico, False, None)
    with pytest.raises(s.CadastroInvalido, match='Já existe'):
        s.salvar_contrato(None, {'nome': 'grupo gl'}, None, contratante=cli)
    with pytest.raises(s.CadastroInvalido, match='nome do contrato'):
        s.salvar_contrato(None, {'nome': '   '}, None, contratante=cli)
    frio = s.salvar_contrato(None, {'nome': 'Frio 2026'}, None, contratante=cli)
    db.session.flush()
    # Vazio, desativa; e contrato desativado não recebe operação nova.
    s.definir_ativo_simples('contrato', frio, False, None)
    assert not frio.is_active
    loc = db.session.get(Client, ids['local'])
    with pytest.raises(s.CadastroInvalido, match='desativado'):
        s.mover_operacao(loc, frio, None)
    s.definir_ativo_simples('contrato', frio, True, None)
    s.mover_operacao(loc, frio, None)
    assert loc.contrato_id == frio.id
    from facilities.cadastros.models import CadastroEvento
    assert CadastroEvento.query.filter_by(entidade='local', entidade_id=loc.id,
                                          acao='movido').count() == 1
    # Agora o único ficou vazio e pode sair de cena.
    s.definir_ativo_simples('contrato', unico, False, None)
    assert not unico.is_active


def test_a_tela_escreve_cliente_contrato_operacao_sem_repetir(ctx):
    ids = fabrica.estrutura(ctx)
    s = _s()
    from app import Client, db
    from facilities import nomes
    from facilities.cadastros.models import Contratante
    loc = db.session.get(Client, ids['local'])
    # Contrato único (mesmo nome do cliente): o nome não sai duas vezes.
    assert nomes.hierarquia(loc) == f'Grupo GL · {loc.name}'
    assert nomes.linhas_da_hierarquia(loc.contratante.nome, loc.contrato.nome, loc.name) == [
        ('Cliente:', 'Grupo GL'), ('Operação:', loc.name)]
    cli = db.session.get(Contratante, ids['cliente'])
    frio = s.salvar_contrato(None, {'nome': 'Frio 2026'}, None, contratante=cli)
    db.session.flush()
    s.mover_operacao(loc, frio, None)
    assert nomes.hierarquia(loc) == f'Grupo GL · Frio 2026 · {loc.name}'
    assert nomes.linhas_da_hierarquia(loc.contratante.nome, loc.contrato.nome, loc.name) == [
        ('Cliente:', 'Grupo GL'), ('Contrato:', 'Frio 2026'), ('Operação:', loc.name)]
    # Operação antiga, sem cliente: só o nome dela.
    solta = Client(name='Depósito avulso', is_active=True)
    db.session.add(solta)
    db.session.flush()
    assert nomes.hierarquia(solta) == 'Depósito avulso'


def test_assistente_cria_a_operacao_dentro_do_contrato(ctx):
    ids = fabrica.estrutura(ctx)
    from app import db
    from facilities.cadastros import montagem
    from facilities.cadastros.models import Contratante
    cli = db.session.get(Contratante, ids['cliente'])
    from app import User
    admin = db.session.get(User, fabrica.pessoa(ctx, 'admin-contratos@teste', 'master'))
    loc = montagem.criar_local(cli, {'name': 'Armazém 7 dos contratos',
                                     'estado_id': ids['estado']}, admin)
    [unico] = [k for k in _contratos(cli.id) if k.nome == 'Grupo GL']
    assert loc.contrato_id == unico.id
    outra = montagem.criar_local(cli, {'name': 'Swap dos contratos', 'estado_id': ids['estado'],
                                       'contrato_novo': 'Swap'}, admin)
    assert outra.contrato.nome == 'Swap' and outra.contrato.contratante_id == cli.id


def test_pela_api_cria_renomeia_move_e_marca_de_teste(ctx):
    ids = fabrica.estrutura(ctx)
    from app import Client, db
    from facilities.cadastros.models import Contrato
    fabrica.pessoa(ctx, 'admin-contratos-api@teste', 'master')
    c = fabrica.entrar(ctx, 'admin-contratos-api@teste')
    fabrica.enviar(c, f"/api/v1/cadastros/clientes/{ids['cliente']}/contratos", {'nome': 'Frio'})
    frio = Contrato.query.filter_by(contratante_id=ids['cliente'], nome='Frio').one().id
    fabrica.enviar(c, f'/api/v1/cadastros/contratos/{frio}', {'nome': 'Frio 2027'})
    fabrica.enviar(c, f"/api/v1/cadastros/operacoes/{ids['local']}/contrato",
                   {'contrato_id': str(frio)})
    db.session.expire_all()
    assert db.session.get(Client, ids['local']).contrato.nome == 'Frio 2027'
    lista = fabrica.ler(c, '/api/v1/cadastros/clientes')['clientes']
    [cliente] = [k for k in lista if k['id'] == ids['cliente']]
    [no_frio] = [k for k in cliente['contratos'] if k['id'] == frio]
    assert [o['id'] for o in no_frio['operacoes']] == [ids['local']]
    # A marca de teste liga e desliga pelo formulário da operação.
    base = {'name': db.session.get(Client, ids['local']).name, 'is_active': '1',
            'contratante_id': str(ids['cliente']), 'estado_id': str(ids['estado'])}
    for enviado, esperado in (('1', True), ('0', False)):
        fabrica.enviar(c, f"/api/v1/admin/contratos/{ids['local']}", {**base, 'de_teste': enviado})
        db.session.expire_all()
        loc = db.session.get(Client, ids['local'])
        assert bool(loc.de_teste) is esperado and loc.contrato_id == frio
