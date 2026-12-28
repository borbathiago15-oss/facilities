"""Fase 1 — a trilha dos cadastros: toda mudança deixa evento com antes e
depois, e nenhuma rota apaga ou edita evento.

As mudanças entram pela API das telas (``/api/v1/cadastros/...``) e o
histórico é lido por ela (``/api/v1/cadastros/trilha`` e a do local)."""
import json

from tests import fabrica

API = '/api/v1/cadastros'


def test_toda_mudanca_gera_evento_com_antes_e_depois(app_module, auth_client):
    with app_module.app.app_context():
        ids = fabrica.estrutura(app_module)
        from facilities.cadastros.models import CadastroEvento
        criados = {(e.entidade, e.acao) for e in CadastroEvento.query}
    assert {('empresa', 'criado'), ('contratante', 'criado'), ('setor', 'criado'),
            ('ambiente', 'criado'), ('equipamento', 'criado'), ('ponto', 'criado')} <= criados
    j = fabrica.enviar(auth_client, f"{API}/locais/{ids['local']}/setor/{ids['setor']}",
                       {'nome': 'Administração'})
    assert fabrica.frases(j) == ['Setor atualizado.']
    j = fabrica.enviar(auth_client, f"{API}/locais/{ids['local']}/setor/{ids['setor']}/ativo",
                       {'ativo': '0'})
    assert fabrica.frases(j) == ['Setor desativado (com o que estava dentro dele).']
    with app_module.app.app_context():
        from facilities.cadastros.models import CadastroEvento
        from app import User
        renomeio = CadastroEvento.query.filter_by(entidade='setor', acao='alterado').one()
        assert json.loads(renomeio.antes_json)['nome'] == 'Administrativo'
        assert json.loads(renomeio.depois_json)['nome'] == 'Administração'
        assert renomeio.autor.email == User.query.filter_by(role='master').first().email
        # A cascata também deixa rastro: setor, ambiente, equipamento e ponto.
        desativados = {e.entidade for e in CadastroEvento.query.filter_by(acao='desativado')}
        assert desativados == {'setor', 'ambiente', 'equipamento', 'ponto'}
    # E é o que o histórico do local mostra: o renomeio com o antes e o depois.
    d = fabrica.ler(auth_client, f"{API}/locais/{ids['local']}/trilha")
    [ev] = [e for e in d['eventos'] if (e['entidade'], e['acao']) == ('Setor', 'Alterado')]
    assert ev['com_antes'] and ['Nome', 'Administrativo', 'Administração'] in ev['mudancas']
    assert ev['autor'] == 'Administrador' and ev['entidade_id'] == ids['setor']
    assert {e['entidade'] for e in d['eventos'] if e['acao'] == 'Desativado'} == {
        'Setor', 'Ambiente', 'Equipamento', 'Ponto'}


def test_edicao_do_local_entra_na_trilha(app_module, auth_client):
    with app_module.app.app_context():
        loc = fabrica.local('Condomínio Sul')
        cid, nome = loc.id, loc.name
        antes = loc.cost_center
    j = fabrica.enviar(auth_client, f'/api/v1/admin/contratos/{cid}',
                       {'name': nome, 'cost_center': 'CS-9', 'is_active': '1'})
    assert fabrica.frases(j) == [f'Operação {nome} atualizada.']
    with app_module.app.app_context():
        from facilities.cadastros.models import CadastroEvento
        ev = CadastroEvento.query.filter_by(entidade='local', entidade_id=cid).one()
        assert json.loads(ev.depois_json)['cost_center'] == 'CS-9'
    d = fabrica.ler(auth_client, f'{API}/locais/{cid}/trilha')
    assert d['local'] == {'id': cid, 'nome': nome}
    [na_tela] = d['eventos']
    assert (na_tela['entidade'], na_tela['acao'], na_tela['entidade_id']) == (
        'Operação', 'Alterado', cid)
    assert ['Centro de custo', antes or '—', 'CS-9'] in na_tela['mudancas']


def test_trilha_aparece_e_nao_tem_rota_de_apagar(app_module, auth_client):
    with app_module.app.app_context():
        fabrica.estrutura(app_module)
    d = fabrica.ler(auth_client, f'{API}/trilha')
    [ponto] = [e for e in d['eventos'] if e['entidade'] == 'Ponto']
    assert ponto['acao'] == 'Cadastrado' and not ponto['com_antes']
    assert ['Nome', '—', 'Porta do banheiro'] in ponto['mudancas']
    assert {e['entidade'] for e in d['eventos']} >= {'Empresa', 'Cliente', 'Setor', 'Ambiente',
                                                    'Equipamento', 'Ponto'}
    regras = [r for r in app_module.app.url_map.iter_rules() if 'trilha' in r.rule]
    # O endereço antigo (que só leva à tela nova), a página nova e a leitura
    # da API, do grupo e do local: todos só de leitura.
    assert {r.rule for r in regras} >= {
        '/cadastros/trilha', '/cadastros/locais/<int:cid>/trilha',
        '/novo/cadastros/trilha', '/novo/cadastros/locais/<int:cid>/trilha',
        '/api/v1/cadastros/trilha', '/api/v1/cadastros/locais/<int:cid>/trilha'}
    assert all(r.methods <= {'GET', 'HEAD', 'OPTIONS'} for r in regras)
    for metodo in ('post', 'put', 'patch', 'delete'):
        r = getattr(auth_client, metodo)(f'{API}/trilha')
        assert r.status_code in (404, 405), metodo
    with app_module.app.app_context():
        from facilities.cadastros.models import CadastroEvento
        assert CadastroEvento.query.count() == len(d['eventos'])


def test_trilha_geral_e_so_do_administrador(app_module):
    with app_module.app.app_context():
        fabrica.pessoa(app_module, 'gestor.trilha@trino.com', 'pleno', locais=['Shopping Centro'])
        ids = fabrica.estrutura(app_module)
    c = fabrica.entrar(app_module, 'gestor.trilha@trino.com')
    # A leitura recusa; a página volta ao início com o aviso, sem entregar a tela.
    j = fabrica.ler(c, f'{API}/trilha', status=403)
    assert j == {'error': 'Acesso restrito ao administrador.'}
    r = c.get('/novo/cadastros/trilha')
    assert r.status_code == 302 and r.headers['Location'] == '/novo/'
    # O histórico do local da carteira dele, sim; o de outro local, não.
    d = fabrica.ler(c, f"{API}/locais/{ids['local']}/trilha")
    assert d['local']['id'] == ids['local'] and d['eventos']
    with app_module.app.app_context():
        outro = fabrica.local('Hospital Norte').id
    fabrica.ler(c, f'{API}/locais/{outro}/trilha', status=403)
