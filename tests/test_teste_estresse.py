"""As correções do teste de estresse (27/12/2026) — um bloco por item.

6. Centro de custo repetido: o código de um local (e o de um cliente) não
   entra em outro; a recusa diz de quem ele já é. Vale no "Novo contrato", em
   "Áreas e rotas dos clientes", em Cadastros › Clientes e em Administração ›
   Locais. Editar o resto de um cadastro antigo, sem mexer no código, passa.
"""
import re
import uuid

import pytest

from tests import fabrica
from tests.fabrica import enviar, frases, ler
from tests.test_novo_contrato import (  # noqa: F401  (fixture e auxiliares)
    _cliente_e_local, base)

CADASTROS = '/api/v1/cadastros'


def _novo_cliente(c, base, nome=None, centro_custo=''):  # noqa: F811
    nome = nome or f'Cliente Estresse {uuid.uuid4().hex[:6]}'
    j = enviar(c, f'{CADASTROS}/novo-contrato/cliente',
               {'nome': nome, 'centro_custo': centro_custo, 'empresa_id': str(base['empresa'])},
               content_type='multipart/form-data')
    return int(re.fullmatch(r'/novo/novo-contrato/cliente/(\d+)/local', j['destino']).group(1))


def _novo_local(c, base, ctid, codigo, status=200, nome=None):  # noqa: F811
    return enviar(c, f'{CADASTROS}/novo-contrato/cliente/{ctid}/local', {
        'name': nome or f'Local Estresse {uuid.uuid4().hex[:6]}', 'estado_id': str(base['ba']),
        'cost_center': codigo}, status=status)


# ── 6. Centro de custo repetido ───────────────────────────────────────────

def test_centro_de_custo_do_local_nao_se_repete(app_module, base):  # noqa: F811
    """O defeito: dois locais ficavam com o mesmo centro de custo, sem aviso.
    Agora o segundo é recusado, com o nome de quem já usa o código — sem
    olhar maiúsculas nem espaços, no mesmo cliente ou em outro."""
    from app import Client
    c = fabrica.entrar(app_module, 'gerente.nc@trino.com')
    ctid = _novo_cliente(c, base, nome='Cliente Um do Estresse')
    codigo = f'EST-{uuid.uuid4().hex[:6].upper()}'
    j = _novo_local(c, base, ctid, codigo, nome=f'Armazém {codigo}')
    assert 'cadastrado' in frases(j)[0]
    esperado = (f'O centro de custo "{codigo}" já é do local "Armazém {codigo}" (cliente '
                'Cliente Um do Estresse). Cada local tem o seu código: use outro ou deixe o '
                'campo em branco.')
    # No mesmo cliente, com outra caixa e espaços nas pontas.
    j = _novo_local(c, base, ctid, f'  {codigo.lower()} ', status=400)
    assert j['error'] == esperado
    # Em outro cliente também: o código é da casa, não do cliente.
    outro = _novo_cliente(c, base)
    assert _novo_local(c, base, outro, codigo, status=400)['error'] == esperado
    # Pelo cadastro simplificado ("Novo centro de custo") é a mesma regra.
    j = enviar(c, f'{CADASTROS}/centros/clientes/{outro}/centros', {
        'name': f'CD {uuid.uuid4().hex[:6]}', 'cost_center': codigo,
        'estado_id': str(base['ba'])}, status=400)
    assert j['error'] == esperado
    with app_module.app.app_context():
        assert Client.query.filter_by(cost_center=codigo).count() == 1
    # Sem código, ou com outro código, entra.
    assert 'cadastrado' in frases(_novo_local(c, base, outro, ''))[0]
    assert 'cadastrado' in frases(_novo_local(c, base, outro, codigo + '-B'))[0]


def test_centro_de_custo_na_administracao_de_locais(app_module, auth_client):
    """Administração › Locais: criar ou trocar para um código que já é de
    outro local é recusado; salvar o local sem mexer no código passa, mesmo
    que o cadastro antigo já estivesse repetido."""
    from app import Client, db
    api = '/api/v1/admin/contratos'
    codigo = f'ADM-{uuid.uuid4().hex[:6].upper()}'
    nome_a, nome_b = f'Local A {codigo}', f'Local B {codigo}'
    enviar(auth_client, api, {'name': nome_a, 'cost_center': codigo})
    j = enviar(auth_client, api, {'name': nome_b, 'cost_center': codigo.lower()}, status=400)
    assert j['error'] == (f'O centro de custo "{codigo}" já é do local "{nome_a}". Cada local '
                          'tem o seu código: use outro ou deixe o campo em branco.')
    enviar(auth_client, api, {'name': nome_b, 'cost_center': codigo + '-2'})
    with app_module.app.app_context():
        a = Client.query.filter_by(name=nome_a).one().id
        b = Client.query.filter_by(name=nome_b).one().id
    # Trocar o código de B para o de A: recusado, e B fica como estava.
    j = enviar(auth_client, f'{api}/{b}', {'name': nome_b, 'cost_center': codigo,
                                           'is_active': '1'}, status=400)
    assert f'já é do local "{nome_a}"' in j['error']
    with app_module.app.app_context():
        assert db.session.get(Client, b).cost_center == codigo + '-2'
        # Um repetido ANTIGO (gravado antes da regra) não trava a edição do resto.
        db.session.get(Client, b).cost_center = codigo
        db.session.commit()
    j = enviar(auth_client, f'{api}/{b}', {'name': nome_b, 'cost_center': codigo,
                                           'endereco': 'Rua do Estresse, 1', 'is_active': '1'})
    assert frases(j) == [f'Local {nome_b} atualizado.']
    # O local desativado continua dono do código (o histórico dele sai com ele).
    enviar(auth_client, f'{api}/{a}', {'name': nome_a, 'cost_center': codigo})
    with app_module.app.app_context():
        assert not db.session.get(Client, a).is_active
        db.session.get(Client, b).cost_center = None
        db.session.commit()
    j = enviar(auth_client, api, {'name': f'Local C {codigo}', 'cost_center': codigo}, status=400)
    assert j['error'].startswith(f'O centro de custo "{codigo}" já é do local "{nome_a}", que '
                                 'está desativado.')


def test_centro_de_custo_do_cliente_nao_se_repete(app_module, base):  # noqa: F811
    """O centro de custo "pai" (o do cliente) também é de um cliente só."""
    from facilities.cadastros.models import Contratante
    c = fabrica.entrar(app_module, 'gerente.nc@trino.com')
    codigo = f'CLI{uuid.uuid4().hex[:4].upper()}'
    _novo_cliente(c, base, nome='Cliente Dono do Código', centro_custo=codigo)
    j = enviar(c, f'{CADASTROS}/novo-contrato/cliente',
               {'nome': 'Cliente Repetido', 'centro_custo': f' {codigo.lower()}',
                'empresa_id': str(base['empresa'])},
               status=400, content_type='multipart/form-data')
    assert j['error'] == (f'O centro de custo "{codigo}" já é do cliente "Cliente Dono do '
                          'Código". Cada cliente tem o seu código: use outro ou deixe o campo '
                          'em branco.')
    with app_module.app.app_context():
        assert Contratante.query.filter_by(nome='Cliente Repetido').count() == 0
        assert Contratante.query.filter_by(nome='Cliente Dono do Código').count() == 1


def test_centro_de_custo_em_cadastros_clientes(app_module, auth_client, base):  # noqa: F811
    """Cadastros › Clientes (o administrador): o mesmo código em dois clientes
    é recusado ao criar e ao trocar; salvar sem mexer no código passa."""
    from app import db
    from facilities.cadastros.models import Contratante
    api = f'{CADASTROS}/clientes'
    codigo = f'CAD{uuid.uuid4().hex[:4].upper()}'
    form = {'empresa_id': str(base['empresa'])}
    enviar(auth_client, api, {**form, 'nome': 'Cliente Alfa', 'centro_custo': codigo})
    j = enviar(auth_client, api, {**form, 'nome': 'Cliente Beta', 'centro_custo': codigo},
               status=400)
    assert j['error'].startswith(f'O centro de custo "{codigo}" já é do cliente "Cliente Alfa".')
    enviar(auth_client, api, {**form, 'nome': 'Cliente Beta', 'centro_custo': codigo + 'B'})
    with app_module.app.app_context():
        alfa = Contratante.query.filter_by(nome='Cliente Alfa').one().id
        beta = Contratante.query.filter_by(nome='Cliente Beta').one().id
    j = enviar(auth_client, f'{api}/{beta}', {**form, 'nome': 'Cliente Beta',
                                              'centro_custo': codigo}, status=400)
    assert 'já é do cliente "Cliente Alfa"' in j['error']
    # O dono salva o próprio cadastro sem trocar o código: passa.
    enviar(auth_client, f'{api}/{alfa}', {**form, 'nome': 'Cliente Alfa Renomeado',
                                          'centro_custo': codigo})
    with app_module.app.app_context():
        assert db.session.get(Contratante, alfa).nome == 'Cliente Alfa Renomeado'
        assert db.session.get(Contratante, beta).centro_custo == codigo + 'B'
