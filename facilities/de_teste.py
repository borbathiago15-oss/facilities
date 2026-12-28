"""Registros de teste e de estresse ficam FORA dos indicadores (teste de
persona, 27/12/2026).

O sistema em produção tem clientes e operações criados para treinar,
demonstrar e estressar ("[ESTRESSE-4] Nu Varejo"). Eles continuam existindo e
funcionando — dá para abrir chamado, rodar rota, tirar relatório DELES —,
mas não entram em nenhum número que a gestão, a diretoria ou o cliente leem:
painel, nota, percentual, contagem, tendência, carteira, relatório.

O que é "de teste" (uma regra só, usada por todo módulo):

* a operação marcada como de teste (``clients.de_teste``);
* toda operação de um cliente marcado como de teste
  (``contratantes.de_teste``);
* por garantia, a operação ou o cliente cujo NOME começa com uma marca de
  teste (``MARCAS``: "[ESTRESSE", "[TESTE") — é como os testes de estresse
  batizam o que criam; a migração ``c3f9a1d5e7b2`` já marca esses.

Como usar:

* numa consulta por operação: ``.filter(de_teste.so_reais(Modelo.client_id))``;
* numa lista de ids de operação: ``de_teste.reais(ids)``;
* para um objeto: ``de_teste.e_de_teste(operacao)``.

A TELA DA PRÓPRIA OPERAÇÃO (a rota dela, o chamado dela) não filtra nada: o
filtro é para o que SOMA várias operações. Só leitura.
"""
from facilities.extensions import db

# Como começa o nome do que os testes criam (sem olhar maiúsculas).
MARCAS = ('[estresse', '[teste')
ROTULO = 'Teste — fora dos indicadores'


def nome_de_teste(nome):
    """O nome tem cara de registro de teste ("[ESTRESSE-4] Nu Varejo")?"""
    return (nome or '').strip().lower().startswith(MARCAS)


def e_de_teste(operacao):
    """Esta operação (``Client``) é de teste? (ela, o cliente dela ou o nome.)"""
    if operacao is None:
        return False
    if getattr(operacao, 'de_teste', False) or nome_de_teste(getattr(operacao, 'name', '')):
        return True
    cliente = getattr(operacao, 'contratante', None)
    return cliente is not None and e_cliente_de_teste(cliente)


def e_cliente_de_teste(cliente):
    """Este cliente (``Contratante``) é de teste?"""
    return cliente is not None and bool(
        getattr(cliente, 'de_teste', False) or nome_de_teste(getattr(cliente, 'nome', '')))


def _condicao_de_teste():
    """A condição SQL de "operação de teste", sobre ``Client`` (com o cliente
    dela em junção externa)."""
    from facilities.cadastros.models import Contratante
    from facilities.core.models import Client
    marcas_da_operacao = [db.func.lower(db.func.trim(Client.name)).like(m + '%')
                          for m in MARCAS]
    marcas_do_cliente = [db.func.lower(db.func.trim(Contratante.nome)).like(m + '%')
                         for m in MARCAS]
    return db.or_(Client.de_teste.is_(True), Contratante.de_teste.is_(True),
                  *marcas_da_operacao, *marcas_do_cliente)


def ids_de_teste():
    """Os ids das operações de teste (um conjunto; uma consulta)."""
    from facilities.cadastros.models import Contratante
    from facilities.core.models import Client
    linhas = (db.session.query(Client.id)
              .outerjoin(Contratante, Contratante.id == Client.contratante_id)
              .filter(_condicao_de_teste()).all())
    return {i for (i,) in linhas}


def reais(client_ids):
    """Da lista de ids de operação, só as que NÃO são de teste (mesma ordem).
    ``None`` (o "todas" de quem vê tudo) continua ``None``: use ``so_reais``
    na consulta nesse caso."""
    if client_ids is None:
        return None
    fora = ids_de_teste()
    return [i for i in client_ids if i not in fora]


def so_reais(coluna_client_id):
    """Condição para ``.filter(...)``: a linha é de uma operação que NÃO é de
    teste. ``coluna_client_id``: a coluna com o id da operação
    (``Chamado.client_id``, ``Client.id``…)."""
    fora = ids_de_teste()
    if not fora:
        return db.true()
    return coluna_client_id.notin_(fora)


def clientes_de_teste_ids():
    """Os ids dos clientes (``Contratante``) de teste."""
    from facilities.cadastros.models import Contratante
    condicao = db.or_(Contratante.de_teste.is_(True),
                      *[db.func.lower(db.func.trim(Contratante.nome)).like(m + '%')
                        for m in MARCAS])
    return {i for (i,) in db.session.query(Contratante.id).filter(condicao).all()}
