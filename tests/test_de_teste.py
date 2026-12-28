"""Registros de teste e de estresse ficam fora dos indicadores (teste de
persona, 27/12/2026): a regra única de ``facilities/de_teste.py``."""
from facilities import de_teste
from tests import fabrica


def test_nome_com_marca_de_teste():
    assert de_teste.nome_de_teste('[ESTRESSE-4] Nu Varejo')
    assert de_teste.nome_de_teste('  [teste] Operação piloto')
    assert not de_teste.nome_de_teste('Grupo GL')
    assert not de_teste.nome_de_teste('Laboratório de testes Fleury')
    assert not de_teste.nome_de_teste(None)


def test_operacao_marcada_cliente_marcado_e_nome(app_module):
    from app import Client, db
    from facilities.cadastros import servico
    from facilities.cadastros.models import Contratante
    with app_module.app.app_context():
        ids = fabrica.estrutura(app_module)
        real = db.session.get(Client, ids['local'])
        outra = fabrica.local('Hospital Norte')
        terceira = fabrica.local('Condomínio Sul')
        assert not de_teste.e_de_teste(real) and not de_teste.e_de_teste(outra)
        assert de_teste.ids_de_teste() & {real.id, outra.id, terceira.id} == set()

        # 1. A operação marcada.
        outra.de_teste = True
        db.session.commit()
        assert de_teste.e_de_teste(outra)
        assert outra.id in de_teste.ids_de_teste() and real.id not in de_teste.ids_de_teste()
        assert de_teste.reais([real.id, outra.id, terceira.id]) == [real.id, terceira.id]
        assert de_teste.reais(None) is None

        # 2. Toda operação de um cliente de teste — pela marca e pelo nome.
        emp = db.session.get(Contratante, ids['cliente']).empresa_id
        treino = servico.salvar_contratante(None, {'nome': 'Cliente de treinamento',
                                                   'empresa_id': emp, 'de_teste': '1'}, None)
        servico.vincular_local(terceira, {'contratante_id': treino.id,
                                          'estado_id': real.estado_id}, None)
        db.session.commit()
        assert treino.de_teste and de_teste.e_cliente_de_teste(treino)
        assert de_teste.e_de_teste(terceira) and terceira.id in de_teste.ids_de_teste()
        assert treino.id in de_teste.clientes_de_teste_ids()
        assert ids['cliente'] not in de_teste.clientes_de_teste_ids()

        estresse = servico.salvar_contratante(None, {'nome': '[ESTRESSE-9] Pi Logística',
                                                     'empresa_id': emp}, None)
        db.session.commit()
        assert not estresse.de_teste and de_teste.e_cliente_de_teste(estresse)
        assert estresse.id in de_teste.clientes_de_teste_ids()

        # 3. A condição de consulta tira só as de teste.
        nomes = {c.name for c in Client.query.filter(
            Client.name.in_(['Shopping Centro', 'Hospital Norte', 'Condomínio Sul']),
            de_teste.so_reais(Client.id))}
        assert nomes == {'Shopping Centro'}

        # Salvar o cliente por uma tela que não manda o campo não desmarca.
        servico.salvar_contratante(treino, {'nome': 'Cliente de treinamento',
                                            'empresa_id': emp}, None)
        db.session.commit()
        assert treino.de_teste
        servico.salvar_contratante(treino, {'nome': 'Cliente de treinamento',
                                            'empresa_id': emp, 'de_teste': ''}, None)
        db.session.commit()
        assert not treino.de_teste and not de_teste.e_de_teste(terceira)


def test_sem_nada_de_teste_a_condicao_nao_filtra(app_module):
    from app import Client
    with app_module.app.app_context():
        assert de_teste.ids_de_teste() == set()
        todas = Client.query.count()
        assert Client.query.filter(de_teste.so_reais(Client.id)).count() == todas
