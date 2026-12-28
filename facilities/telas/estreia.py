"""Os endereços antigos (Fase 6b.2): as telas do servidor saíram, e o
endereço de cada uma leva à tela nova (React, ``/novo``).

Até a Fase 6b.1 as telas antigas (os templates do servidor) continuavam no
código, atrás de uma chave (``TELAS_NOVAS_PADRAO``). Na 6b.2 elas foram
apagadas, e a chave com elas. O que ficou de cada uma é isto aqui:

* o ENDEREÇO antigo, que só redireciona (``302``, com os mesmos parâmetros e
  a mesma busca — ``?local=``, ``?mes=``, ``?aba=``…): o favorito, o link de
  um e-mail ou de um aviso antigo e o atalho do aplicativo instalado
  continuam abrindo;
* o NOME dela (o endpoint, ``chamados.index``), com que o resto do sistema
  fala de uma tela: o menu (``core/menu.py``), o "para onde ir" das ações
  (``url_for`` dentro de cada ``acao_*``) e o mapa que acende o item do menu
  na casca nova.

Não há tela atrás destes endereços, nem caminho de volta por configuração:
desfazer a Fase 6b.2 é reverter o PR dela. Sem as telas novas compiladas
(``npm run build``), ``/novo`` responde 503 dizendo isso.

Este módulo não fecha nem abre porta: quem pode ver o quê continua decidido
pela rota de cada tela nova, pelas APIs dela e pelas travas da sessão
(``facilities/__init__.py``). O redirecionamento não pergunta quem é.
"""
import re

from flask import current_app, redirect, request, url_for

# ``(endpoint, endereço antigo)`` de cada tela que saiu do servidor e tem tela
# nova no MESMO endereço abaixo de ``/novo``, com os mesmos parâmetros e a
# mesma busca. Os endpoints são os nomes que as telas antigas tinham nos
# módulos delas — não mudam, mesmo sem a tela.
ANTIGAS = (
    # A conta, os avisos e o Início (6a).
    ('core.inicio', '/'),
    ('core.avisos', '/avisos'),
    ('auth.seguranca', '/conta/seguranca'),
    ('auth.trocar_senha', '/trocar-senha'),
    # O administrador (6a) e a integração (4c).
    ('admin.usuarios', '/admin/usuarios'),
    ('admin.contratos', '/admin/contratos'),
    ('integracao.chaves', '/admin/integracao/'),
    # O aplicativo de campo (1c e 1d).
    ('campo.inicio', '/app/'),
    ('campo.ler_qr', '/app/ler-qr'),
    ('rotas.turno', '/app/turno'),
    ('equipes.app_equipe', '/app/equipe'),
    ('materiais.app', '/app/materiais'),
    ('visitas.app_lista', '/app/visitas'),
    ('visitas.ver', '/app/visitas/<int:vid>'),
    # Os cadastros, as áreas e rotas dos clientes, o novo contrato (3a).
    ('cadastros.inicio', '/cadastros/'),
    ('cadastros.clientes', '/cadastros/clientes'),
    ('cadastros.empresas', '/cadastros/empresas'),
    ('cadastros.estados', '/cadastros/estados'),
    ('cadastros.trilha', '/cadastros/trilha'),
    ('cadastros.local', '/cadastros/locais/<int:cid>'),
    ('cadastros.trilha_local', '/cadastros/locais/<int:cid>/trilha'),
    ('centros.clientes', '/clientes'),
    ('centros.cliente', '/clientes/<int:ctid>'),
    ('centros.centro', '/centros/<int:cid>'),
    ('centros.rota', '/centros/<int:cid>/rotas/<int:rid>'),
    ('montagem.inicio', '/novo-contrato'),
    ('montagem.novo_local', '/novo-contrato/cliente/<int:ctid>/local'),
    ('montagem.estrutura', '/novo-contrato/<int:cid>/estrutura'),
    ('montagem.equipe', '/novo-contrato/<int:cid>/equipe'),
    ('montagem.convites', '/convites'),
    # A rotina dos locais (3b).
    ('rotas.inicio', '/rotas/'),
    # Rotas ao vivo (27/12/2026) nasceu nas telas novas; entra aqui para ter
    # nome (o item "Rotina das operações" acende nela) e o endereço curto.
    ('rotas.ao_vivo', '/rotas/ao-vivo'),
    ('rotas.local', '/rotas/locais/<int:cid>'),
    ('rotas.dia', '/rotas/locais/<int:cid>/dia'),
    ('rotas.feriados', '/rotas/locais/<int:cid>/feriados'),
    ('rotas.importar_plano', '/rotas/locais/<int:cid>/importar-plano'),
    ('rotas.aplicar_rota_pronta', '/rotas/locais/<int:cid>/rota-pronta'),
    ('rotas.biblioteca', '/rotas/biblioteca'),
    ('rotas.rota_pronta', '/rotas/biblioteca/rotas/nova'),
    ('rotas.rota_pronta', '/rotas/biblioteca/rotas/<int:rmid>'),
    ('rotas.modelo', '/rotas/modelos/<int:mid>'),
    ('rotas.rota', '/rotas/<int:rid>'),
    ('rotas.execucao', '/rotas/execucoes/<int:eid>'),
    # Os chamados, as demandas e a preventiva (4a).
    ('chamados.index', '/chamados/'),
    ('chamados.novo', '/chamados/novo'),
    ('chamados.ver', '/chamados/<int:chamado_id>'),
    ('demandas.painel', '/demandas/'),
    ('preventiva.local', '/preventiva/locais/<int:cid>'),
    # A equipe, os materiais e as visitas do local (4b).
    ('equipes.local', '/equipes/locais/<int:cid>'),
    ('equipes.mes', '/equipes/locais/<int:cid>/mes'),
    ('visitas.local', '/visitas/locais/<int:cid>'),
    ('materiais.catalogo', '/materiais/'),
    ('materiais.custo', '/materiais/custo'),
    ('materiais.pedidos', '/materiais/pedidos'),
    ('materiais.local', '/materiais/locais/<int:cid>'),
    ('materiais.mes', '/materiais/locais/<int:cid>/mes'),
    # O painel e os relatórios do cliente (4c).
    ('paineis.painel', '/painel'),
    # "Prejuízo e causa" nasceu nas telas novas; entra aqui para ter nome (o
    # item "Painel" acende nela) e o endereço curto.
    ('paineis.prejuizo', '/painel/prejuizo'),
    ('relatorios.inicio', '/relatorios/'),
    ('relatorios.cliente', '/relatorios/cliente/<int:cid>/<mes>'),
    # A passagem de turno (2a e 2b). O fechamento do mês
    # (``diario_operacional.relatorio_mensal``) fica na rota dele: o mesmo
    # endereço entrega o PDF (``?format=pdf``).
    ('diario_operacional.index', '/passagem-de-turno/'),
    ('diario_operacional.configuracao', '/passagem-de-turno/configuracao'),
    ('diario_operacional.turno', '/passagem-de-turno/turno'),
    ('diario_operacional.ver_turno', '/passagem-de-turno/turno/<int:turno_id>'),
    # O portal do cliente e as cobranças vistas pela equipe (5).
    ('portal.inicio', '/cliente/'),
    ('portal.local', '/cliente/locais/<int:cid>'),
    ('portal.chamado', '/cliente/chamados/<int:chamado_id>'),
    ('portal.relatorios', '/cliente/relatorios'),
    ('portal.relatorio', '/cliente/relatorios/<int:cid>/<mes>'),
    ('portal.cobrancas', '/cliente/cobrancas'),
    ('portal.cobranca', '/cliente/cobrancas/<int:cobid>'),
    ('cobrancas.lista', '/cobrancas/'),
    ('cobrancas.ver', '/cobrancas/<int:cobid>'),
)

# As telas antigas com tela nova: as da tabela e o fechamento do mês.
COM_TELA_NOVA = frozenset(e for e, _ in ANTIGAS) | {'diario_operacional.relatorio_mensal'}

# As páginas (GET) que NÃO têm tela nova e continuam no servidor, com o
# motivo. ``tests/test_estreia.py`` confere que toda rota de leitura está
# numa das duas listas: tela que nascer entra aqui ou acima, de caso pensado.
SEM_TELA_NOVA = {
    'auth.login': 'o login é do servidor (antes dele não há sessão para a casca)',
    'auth.codigo': 'a segunda etapa do login é do servidor, como o login',
    'montagem.aceitar': 'o aceite do convite é público, antes do login',
    'campo.instalar': 'a página de instalar o aplicativo é do servidor (sem tela nova)',
    'cadastros.qr': 'o QR do ponto: formulário público para quem não entrou; quem é do '
                    'campo já sai dela para o turno; a ficha do ponto (gestão) não tem '
                    'tela nova',
    'publico.acompanhar': 'página pública do pedido aberto pelo QR',
    'publico.elogio': 'página pública do elogio aberto pelo QR',
}

# No aparelho, a cópia do início do aplicativo de campo é guardada sem a
# barra final (``/novo/app``: ver ``static/pwa/sw.js``).
_DESTINO_PROPRIO = {'campo.inicio': '/novo/app'}


def para_nova(endpoint, url):
    """O endereço da tela nova para o endereço antigo de uma tela: o mesmo,
    abaixo de ``/novo``. Endereço que não é de tela (um arquivo, uma API,
    uma página que continua no servidor) volta como veio."""
    if endpoint not in COM_TELA_NOVA:
        return url
    caminho, _, busca = url.partition('?')
    nova = _DESTINO_PROPRIO.get(endpoint) or '/novo' + caminho
    return nova + ('?' + busca if busca else '')


def _eh_o_pdf(url):
    """O PDF do fechamento do mês sai do endereço antigo (``?format=pdf``):
    é arquivo, não tela — o "Baixar PDF" da tela nova aponta para ele."""
    return 'format=pdf' in url.lower()


def nova_do_endereco(url):
    """O mesmo, para quem só tem o endereço (o link de um aviso gravado, o
    endereço de volta de uma ação): descobre a tela pelo mapa de rotas.
    Endereço que não é de tela antiga volta como veio."""
    if not url or not url.startswith('/') or url.startswith(('//', '/novo/')):
        return url
    from werkzeug.exceptions import HTTPException
    caminho = url.split('#')[0].split('?')[0]
    try:
        endpoint, _ = current_app.url_map.bind('').match(caminho, method='GET')
    except HTTPException:
        return url
    if endpoint == 'diario_operacional.relatorio_mensal' and _eh_o_pdf(url):
        return url
    resto = url[len(caminho):]
    return para_nova(endpoint, caminho) + resto


_TRECHO = {'int': r'\d+', 'path': r'.+'}


def mapa_das_telas():
    """``[[expressão, endpoint], …]``: de que tela é cada endereço das telas
    novas (o caminho dentro de ``/novo``). É com ele que a casca acende o
    item do menu e abre o grupo — a regra é a do ``core/menu.py``
    (``acende_em``), que fala em endpoints."""
    mapa = current_app.extensions.get('mapa_das_telas')
    if mapa is None:
        mapa = []
        for regra in current_app.url_map.iter_rules():
            if regra.endpoint not in COM_TELA_NOVA or 'GET' not in regra.methods:
                continue
            partes = []
            for pedaco in re.split(r'(<[^>]+>)', regra.rule.rstrip('/')):
                variavel = re.fullmatch(r'<(?:(\w+)(?:\([^)]*\))?:)?\w+>', pedaco)
                partes.append(_TRECHO.get(variavel.group(1), r'[^/]+') if variavel
                              else re.escape(pedaco))
            mapa.append(['^' + ''.join(partes) + '/?$', regra.endpoint])
        # As mais específicas primeiro (``/chamados/novo`` antes de ``/chamados/<id>``).
        mapa.sort(key=lambda par: (-par[0].count('/'), par[0].count('+'), par[0]))
        current_app.extensions['mapa_das_telas'] = mapa
    return mapa


def url_nova(endpoint, **valores):
    """``url_for`` que já dá a tela nova (o menu, o sino, o depois do login,
    as travas, os links das páginas que ficaram no servidor)."""
    return para_nova(endpoint, url_for(endpoint, **valores))


def leva_a_nova(**_valores):
    """A rota de um endereço antigo: só redireciona para a tela nova, com a
    busca como veio (sem reescrever). ``302`` e sem guardar: o destino é
    decidido a cada pedido, e o navegador não prende um endereço no outro."""
    busca = request.query_string.decode('latin-1')
    resp = redirect(para_nova(request.endpoint, request.path + ('?' + busca if busca else '')))
    resp.headers['Cache-Control'] = 'no-store'
    return resp


def registrar(app):
    """Registra os endereços antigos, cada um com o nome (endpoint) que a
    tela antiga tinha. Só ``GET``: os envios dos formulários antigos saíram
    com as telas (quem envia é a tela nova, pela ``/api/v1``)."""
    for endpoint, regra in ANTIGAS:
        app.add_url_rule(regra, endpoint=endpoint, view_func=leva_a_nova, methods=['GET'])
