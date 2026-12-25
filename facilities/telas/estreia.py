"""A estreia das telas novas (Fase 6b.1): as telas em React (``/novo``) como
padrão, de um jeito que se desfaz.

Com a estreia ligada:

* cada tela antiga que já tem tela nova leva à nova (``302``, com os mesmos
  parâmetros e a mesma busca — ``?local=``, ``?mes=``, ``?aba=``…);
* o menu, o sino, o "depois do login" e as travas da sessão (trocar a senha,
  ativar a segunda etapa, a porta do cliente) apontam para ``/novo``.

O código das telas antigas continua inteiro (a saída delas é a Fase 6b.2).
Para voltar atrás, sem deploy: ``TELAS_NOVAS_PADRAO=0`` no ambiente. E a
estreia só vale onde as telas novas estão compiladas: um servidor sem o
``npm run build`` continua nas antigas, em vez de responder 503 em tudo.

Esta troca não fecha nem abre porta: quem pode ver o quê continua decidido
pela rota de cada tela (a nova tem a mesma porta da antiga) e pelas travas
da sessão.
"""
import re

from flask import current_app, g, has_app_context, request

# As telas antigas (o endpoint) que têm tela nova no MESMO endereço abaixo de
# ``/novo``, com os mesmos parâmetros e a mesma busca.
COM_TELA_NOVA = frozenset({
    # A conta, os avisos e o Início (6a).
    'core.inicio', 'core.avisos', 'auth.seguranca', 'auth.trocar_senha',
    # O administrador (6a) e a integração (4c).
    'admin.usuarios', 'admin.contratos', 'integracao.chaves',
    # O aplicativo de campo (1c e 1d).
    'campo.inicio', 'campo.ler_qr', 'rotas.turno',
    'equipes.app_equipe', 'materiais.app', 'visitas.app_lista', 'visitas.ver',
    # Os cadastros, as áreas e rotas dos clientes, o novo contrato (3a).
    'cadastros.inicio', 'cadastros.clientes', 'cadastros.empresas', 'cadastros.estados',
    'cadastros.trilha', 'cadastros.local', 'cadastros.trilha_local',
    'centros.clientes', 'centros.cliente', 'centros.centro', 'centros.rota',
    'montagem.inicio', 'montagem.novo_local', 'montagem.estrutura', 'montagem.equipe',
    'montagem.convites',
    # A rotina dos locais (3b).
    'rotas.inicio', 'rotas.local', 'rotas.dia', 'rotas.feriados', 'rotas.importar_plano',
    'rotas.aplicar_rota_pronta', 'rotas.biblioteca', 'rotas.rota_pronta', 'rotas.modelo',
    'rotas.rota', 'rotas.execucao',
    # Os chamados, as demandas e a preventiva (4a).
    'chamados.index', 'chamados.novo', 'chamados.ver', 'demandas.painel', 'preventiva.local',
    # A equipe, os materiais e as visitas do local (4b).
    'equipes.local', 'equipes.mes', 'visitas.local',
    'materiais.catalogo', 'materiais.custo', 'materiais.pedidos', 'materiais.local',
    'materiais.mes',
    # O painel e os relatórios do cliente (4c).
    'paineis.painel', 'relatorios.inicio', 'relatorios.cliente',
    # A passagem de turno (2a e 2b).
    'diario_operacional.index', 'diario_operacional.relatorio_mensal',
    'diario_operacional.configuracao', 'diario_operacional.turno',
    'diario_operacional.ver_turno',
    # O portal do cliente e as cobranças vistas pela equipe (5).
    'portal.inicio', 'portal.local', 'portal.chamado', 'portal.relatorios', 'portal.relatorio',
    'portal.cobrancas', 'portal.cobranca', 'cobrancas.lista', 'cobrancas.ver',
})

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


def ativa():
    """A estreia vale neste pedido? A chave ligada E as telas novas
    compiladas (sem elas, ``/novo`` responde 503). Fora de um pedido (um
    comando, uma função chamada solta), não vale."""
    if not has_app_context() or not current_app.config.get('TELAS_NOVAS_PADRAO'):
        return False
    if 'estreia_ativa' not in g:
        from facilities import telas
        g.estreia_ativa = telas._manifesto() is not None
    return g.estreia_ativa


def para_nova(endpoint, url):
    """O endereço da tela nova para o endereço de uma tela antiga: o mesmo,
    abaixo de ``/novo``. Sem tela nova (ou sem a estreia), o que veio."""
    if endpoint not in COM_TELA_NOVA or not ativa():
        return url
    caminho, _, busca = url.partition('?')
    nova = _DESTINO_PROPRIO.get(endpoint) or '/novo' + caminho
    return nova + ('?' + busca if busca else '')


def nova_do_endereco(url):
    """O mesmo, para quem só tem o endereço (o link de um aviso, o endereço
    de volta de uma ação): descobre a tela pelo mapa de rotas. Endereço que
    não é de tela antiga com tela nova volta como veio."""
    if not url or not url.startswith('/') or url.startswith(('//', '/novo/')) or not ativa():
        return url
    from werkzeug.exceptions import HTTPException
    caminho = url.split('#')[0].split('?')[0]
    try:
        endpoint, _ = current_app.url_map.bind('').match(caminho, method='GET')
    except HTTPException:
        return url
    if endpoint == 'diario_operacional.relatorio_mensal' and 'format=pdf' in url.lower():
        return url      # o PDF do fechamento do mês é arquivo, não tela
    resto = url[len(caminho):]
    return para_nova(endpoint, caminho) + resto


_TRECHO = {'int': r'\d+', 'path': r'.+'}


def mapa_das_telas():
    """``[[expressão, endpoint], …]``: de que tela antiga é cada endereço
    das telas novas (o caminho dentro de ``/novo``). É com ele que a casca
    nova acende o item do menu e abre o grupo como a antiga — a regra é a
    mesma do ``core/menu.py`` (``acende_em``), que fala em endpoints."""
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
    """``url_for`` que, na estreia, já dá a tela nova (o menu, o sino, o
    depois do login, as travas)."""
    from flask import url_for
    return para_nova(endpoint, url_for(endpoint, **valores))


def destino_do_pedido():
    """Para onde vai quem pediu uma tela antiga que tem tela nova — ou
    ``None``: a estreia desligada, um envio, um arquivo, uma tela sem nova."""
    if request.method != 'GET' or request.endpoint not in COM_TELA_NOVA or not ativa():
        return None
    # O PDF do fechamento do mês sai da rota antiga (``?format=pdf``): é
    # arquivo, não tela — o "Baixar PDF" da tela nova aponta para ele.
    if (request.endpoint == 'diario_operacional.relatorio_mensal'
            and (request.args.get('format') or '').lower() == 'pdf'):
        return None
    busca = request.query_string.decode('latin-1')    # a busca como veio, sem reescrever
    return para_nova(request.endpoint, request.path + ('?' + busca if busca else ''))
