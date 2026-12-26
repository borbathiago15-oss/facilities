"""Os achados do teste 360 de 26/12/2026 — um bloco por item.

P1
1. A etiqueta de um ponto pelo endereço ``/cadastros/qr/ponto/<id>/etiqueta.pdf``
   respondia 404: agora leva ao endereço de sempre
   (``/cadastros/locais/<local>/etiquetas.pdf?ponto=<id>``), para ponto de
   local antigo e de local novo.
2. As telas de estrutura mostram o código da etiqueta e o endereço público do
   QR (para copiar).

Os outros itens (pessoas e locais, quem é avisado, abrir agora, prévia do
relatório, ver como, nova demanda, aviso ao administrador) têm os testes nos
blocos abaixo, cada um com o seu título.
"""
import pytest

from tests import fabrica
from tests.test_centros import montado  # noqa: F401  (fixture: o local novo)
from tests.test_novo_contrato import base  # noqa: F401  (fixture do ``montado``)

CAD = '/api/v1/cadastros'


# ── 1. A etiqueta de um ponto: um endereço só, antigo e novo ──────────────

def _pontos_do_local(c, cid):
    """Os pontos que a tela "Estrutura e QR" do local desenha."""
    d = fabrica.ler(c, f'{CAD}/locais/{cid}')
    return [p for s in d['setores'] for a in s['ambientes'] for p in a['pontos']]


@pytest.fixture()
def local_antigo(app_module):
    """Um local semeado (os de antes do "Novo contrato"), com a estrutura
    cadastrada na tela completa: setor → ambiente → ponto."""
    with app_module.app.app_context():
        return fabrica.estrutura(app_module)


def test_etiqueta_pelo_endereco_do_ponto_abre_o_pdf_no_local_antigo(app_module, auth_client,
                                                                    local_antigo):
    cid, pid = local_antigo['local'], local_antigo['ponto']
    # O endereço que respondia 404: leva ao de sempre, com o ponto escolhido.
    r = auth_client.get(f'/cadastros/qr/ponto/{pid}/etiqueta.pdf')
    assert r.status_code == 302
    assert r.headers['Location'] == f'/cadastros/locais/{cid}/etiquetas.pdf?ponto={pid}'
    r = auth_client.get(r.headers['Location'])
    assert r.status_code == 200 and r.mimetype == 'application/pdf' and r.data[:4] == b'%PDF'
    # E o endereço de sempre continua abrindo direto (um ponto e a folha toda).
    for url in (f'/cadastros/locais/{cid}/etiquetas.pdf?ponto={pid}',
                f'/cadastros/locais/{cid}/etiquetas.pdf'):
        r = auth_client.get(url)
        assert r.status_code == 200 and r.data[:4] == b'%PDF', url


def test_etiqueta_pelo_endereco_do_ponto_abre_o_pdf_no_local_novo(app_module, montado):  # noqa: F811
    """O local criado pelo cadastro novo (cliente › centro de custo › áreas)."""
    c, cid = montado['c'], montado['cid']
    fabrica.enviar(c, f'{CAD}/centros/{cid}/areas', {'areas': 'Banheiro 01\nRecepção'})
    areas = fabrica.ler(c, f'{CAD}/centros/{cid}')['areas']
    assert len(areas) == 2
    for area in areas:
        pid = area['id']
        de_sempre = f'/cadastros/locais/{cid}/etiquetas.pdf?ponto={pid}'
        # A tela entrega o endereço de sempre…
        assert area['etiqueta'] == de_sempre
        r = c.get(de_sempre)
        assert r.status_code == 200 and r.data[:4] == b'%PDF'
        # …e o endereço pelo ponto leva a ele.
        r = c.get(f'/cadastros/qr/ponto/{pid}/etiqueta.pdf')
        assert r.status_code == 302 and r.headers['Location'] == de_sempre
        assert c.get(r.headers['Location']).data[:4] == b'%PDF'


def test_as_telas_entregam_um_endereco_so_para_a_etiqueta(app_module, auth_client, local_antigo):
    """Local antigo: o link "Etiqueta" de cada ponto tem o formato de sempre
    (``etiquetas.pdf?ponto=``) nas três telas de estrutura."""
    antigo = local_antigo['local']
    [ponto] = _pontos_do_local(auth_client, antigo)
    assert ponto['etiqueta'] == f"/cadastros/locais/{antigo}/etiquetas.pdf?ponto={ponto['id']}"
    # A mesma estrutura pela tela de áreas e pelo passo "Estrutura e QR".
    [area] = fabrica.ler(auth_client, f'{CAD}/centros/{antigo}')['areas']
    assert area['etiqueta'] == ponto['etiqueta']
    passo = fabrica.ler(auth_client, f'{CAD}/novo-contrato/{antigo}/estrutura')
    [do_passo] = [p for s in passo['setores'] for a in s['ambientes'] for p in a['pontos']]
    assert do_passo['etiqueta'] == ponto['etiqueta']


def test_local_novo_tem_o_mesmo_endereco_na_tela_completa(app_module, montado):  # noqa: F811
    """O local novo, aberto pela tela completa da estrutura: o mesmo formato
    do local antigo."""
    c, novo = montado['c'], montado['cid']
    fabrica.enviar(c, f'{CAD}/centros/{novo}/areas', {'areas': 'Copa'})
    [p] = _pontos_do_local(c, novo)
    assert p['etiqueta'] == f"/cadastros/locais/{novo}/etiquetas.pdf?ponto={p['id']}"
    assert c.get(p['etiqueta']).data[:4] == b'%PDF'


def test_etiqueta_pelo_endereco_do_ponto_segue_a_regra_de_sempre(app_module, auth_client,
                                                                 local_antigo):
    """Ponto que não existe: 404. Sem login: a tela de entrar. Quem não lê a
    estrutura do local não ganha a etiqueta por este endereço."""
    pid = local_antigo['ponto']
    assert auth_client.get('/cadastros/qr/ponto/999999/etiqueta.pdf').status_code == 404
    anonimo = app_module.app.test_client()
    r = anonimo.get(f'/cadastros/qr/ponto/{pid}/etiqueta.pdf')
    assert r.status_code == 302 and '/login' in r.headers['Location']
    with app_module.app.app_context():
        fabrica.pessoa(app_module, 'enc.etq@trino.com', 'encarregado', locais=['Shopping Centro'])
        fabrica.pessoa(app_module, 'ger.etq@trino.com', 'gerente', locais=['Hospital Norte'])
        fabrica.pessoa(app_module, 'ger.dentro.etq@trino.com', 'gerente',
                       locais=['Shopping Centro'])
    # As mesmas respostas do endereço de sempre, para as mesmas pessoas.
    de_sempre = f"/cadastros/locais/{local_antigo['local']}/etiquetas.pdf?ponto={pid}"
    for email in ('enc.etq@trino.com', 'ger.etq@trino.com'):
        c = fabrica.entrar(app_module, email)
        recusa = c.get(de_sempre).status_code
        assert recusa in (403, 404)
        assert c.get(f'/cadastros/qr/ponto/{pid}/etiqueta.pdf').status_code == recusa
    c = fabrica.entrar(app_module, 'ger.dentro.etq@trino.com')
    r = c.get(f'/cadastros/qr/ponto/{pid}/etiqueta.pdf')
    assert r.status_code == 302 and r.headers['Location'] == de_sempre


def test_endereco_da_etiqueta_nao_vira_tela(app_module):
    """A etiqueta é arquivo: o endereço dela nunca é levado a ``/novo``."""
    from facilities.telas.cadastros import nova
    with app_module.app.test_request_context('/'):
        for url in ('/cadastros/qr/ponto/2/etiqueta.pdf',
                    '/cadastros/locais/1/etiquetas.pdf?ponto=2'):
            assert nova(url) == url


# ── 2. O código da etiqueta e o link público do QR ────────────────────────

def test_estrutura_mostra_o_codigo_da_etiqueta_e_o_link_publico(app_module, auth_client,
                                                                local_antigo):
    cid, codigo = local_antigo['local'], local_antigo['qr']
    [ponto] = _pontos_do_local(auth_client, cid)
    # O código é o do QR (o que sai impresso embaixo dele na etiqueta e que a
    # pessoa digita no aplicativo quando a câmera não abre).
    assert ponto['codigo'] == codigo
    # O link público é o endereço completo que o QR carrega…
    assert ponto['link_publico'].startswith('http')
    assert ponto['link_publico'].endswith(f'/q/{codigo}')
    # …e abre sem login o formulário do público.
    anonimo = app_module.app.test_client()
    caminho = '/' + ponto['link_publico'].split('/', 3)[3]
    r = anonimo.get(caminho)
    assert r.status_code == 200 and 'É aqui?' in r.get_data(as_text=True)
    # As outras duas telas de estrutura entregam os mesmos dois dados.
    [area] = fabrica.ler(auth_client, f'{CAD}/centros/{cid}')['areas']
    assert (area['codigo'], area['link_publico']) == (codigo, ponto['link_publico'])
    passo = fabrica.ler(auth_client, f'{CAD}/novo-contrato/{cid}/estrutura')
    [do_passo] = [p for s in passo['setores'] for a in s['ambientes'] for p in a['pontos']]
    assert (do_passo['codigo'], do_passo['link_publico']) == (codigo, ponto['link_publico'])
