"""API das telas novas dos Cadastros (Fase 3a da migração para React).

As telas, nos mesmos endereços das antigas, abaixo de ``/novo``:

* ``/novo/cadastros/`` (início), ``/empresas``, ``/clientes``, ``/estados``,
  ``/trilha``, ``/locais/<id>`` (a estrutura do local) e
  ``/locais/<id>/trilha``;
* ``/novo/clientes``, ``/novo/clientes/<id>``, ``/novo/centros/<id>`` e
  ``/novo/centros/<id>/rotas/<id>`` (o cadastro simplificado: cliente,
  centro de custo, áreas e rotas);
* ``/novo/novo-contrato``, ``/novo-contrato/cliente/<id>/local``,
  ``/novo-contrato/<id>/estrutura``, ``/novo-contrato/<id>/equipe`` e
  ``/novo/convites`` (o assistente e os convites).

Cada página tem a mesma porta da antiga (``login_required``,
``admin_required`` e as checagens de carteira e de perfil de cada módulo) e
entrega a casca React. Os dados vêm da MESMA função que monta a tela antiga
(``cadastros.rotas.contexto_*``, ``centros_telas.contexto_*`` e
``novo_contrato.contexto_*``) e aqui só viram JSON, em
``/api/v1/cadastros/...``.

As telas antigas enviam formulários HTML (que redirecionam). As novas enviam
para ``POST /api/v1/cadastros/...``: o MESMO caminho das antigas, chamando a
MESMA ação (``acao_*``: a regra, o commit e o recado). A resposta é o recado
(o ``flash`` da antiga) e o endereço de volta, já na tela nova; recusa da
regra é 400 com a mesma frase. O CSRF vai no cabeçalho, como em toda a
``/api/v1``. As etiquetas de QR (o PDF), o ``/q/<código>``, a logo e o link
público do convite continuam no servidor. Sem cópia no aparelho (gestão).
"""
import json
from datetime import datetime
from decimal import Decimal

from flask import current_app, get_flashed_messages, jsonify, request, url_for
from flask_login import current_user, login_required
from werkzeug.datastructures import MultiDict

from facilities import de_teste, dinheiro, nomes, tempo
from facilities.cadastros import centros_telas as centros
from facilities.cadastros import novo_contrato as nc
from facilities.cadastros import rotas as cad
from facilities.cadastros import servico as cad_servico
from facilities.cadastros.servico import CadastroInvalido
from facilities.core.acesso import admin_required, id_do_caminho
from facilities.core.hierarquia import superiores_por_perfil_para_a_tela
from facilities.extensions import db, limiter
from facilities.materiais.servico import reais
from facilities.rotas.models import TOLERANCIA_PADRAO_MIN
from facilities.rotas.sla import PRAZO_PADRAO_MIN
from facilities.telas import _casca, api, bp
from facilities.telas.estreia import url_nova

# Os endereços já migrados: dentro das telas novas, levam às novas (a
# rotina dos locais entrou na Fase 3b; os chamados, as demandas e a
# preventiva, na 4a; a equipe, os materiais e as visitas do local, na 4b; os
# relatórios do cliente, o painel e as chaves da integração, na 4c; o portal
# do cliente e as cobranças vistas pela equipe, na 5; a conta, os avisos, as
# pessoas e os locais do administrador, na 6a).
MIGRADOS = ('/cadastros/', '/clientes', '/centros/', '/novo-contrato', '/convites', '/rotas/',
            '/chamados/', '/demandas/', '/preventiva/locais/', '/equipes/locais/',
            '/materiais/', '/visitas/locais/', '/relatorios/', '/admin/integracao/',
            '/cliente/', '/cobrancas/', '/admin/usuarios', '/admin/contratos', '/avisos',
            '/conta/seguranca', '/trocar-senha', '/app/equipe', '/app/materiais',
            '/app/visitas')
# O painel e o Início (6a): só o endereço exato (com ou sem a busca), nada
# que comece igual.
MIGRADOS_EXATOS = ('/painel', '/')
# Os arquivos continuam no servidor: as etiquetas, a logo, a foto do pedido
# de insumo (``/materiais/pedidos/<id>/foto``) e o PDF e o Excel do
# relatório do cliente (``/relatorios/cliente/<id>/<mês>/arquivo.pdf``).
FORA = ('/etiquetas.pdf', '/etiqueta.pdf', '/logo.png', '/foto', '/arquivo.pdf', '/arquivo.xlsx')
# Da rotina dos locais, os arquivos (POP/FIT, fotos, referências) continuam
# no servidor; dos chamados, as fotos e os PDFs; do
# portal do cliente, as fotos e os POP/FIT (o PDF e o Excel do relatório já
# saem pelo ``FORA``).
FORA_DAS_ROTAS = ('/rotas/documentos/', '/rotas/fotos/', '/rotas/referencias/',
                  '/rotas/ocorrencias/', '/chamados/anexos/',
                  '/cliente/fotos/', '/cliente/documentos/', '/app/visitas/fotos/')


def nova(url):
    """O endereço da tela nova para o endereço antigo de uma tela; os outros
    (as etiquetas, os arquivos) ficam como estão.

    Vale para toda tela que tinha endereço antigo (``estreia.py``), também a
    passagem de turno e o início, o turno e o leitor do aplicativo de campo,
    que esta lista não cobre: o link de um aviso gravado ou o endereço de
    volta de uma ação (``url_for`` do nome antigo) já chega na tela nova, sem
    passar pelo redirecionamento."""
    if url and url.startswith(MIGRADOS) and not url.split('?')[0].endswith(FORA) \
            and not url.startswith(FORA_DAS_ROTAS):
        return '/novo' + url
    if url and url.split('?')[0] in MIGRADOS_EXATOS:
        return '/novo' + url
    from facilities.telas.estreia import nova_do_endereco
    return nova_do_endereco(url)


def _hora(dt, fmt='%d/%m/%Y %H:%M'):
    """A mesma hora que a tela antiga escreve (o filtro ``hora_local``)."""
    return current_app.jinja_env.filters['hora_local'](dt, fmt) if dt else None


def _sem_cache(dados):
    resp = jsonify(dados)
    resp.headers['Cache-Control'] = 'no-store'
    return resp


def _dados():
    """O corpo do envio como o formulário antigo: JSON vira um ``MultiDict``
    (lista = o mesmo campo várias vezes, como as caixas de marcar); o
    formulário (``FormData``, com arquivo) vai como está."""
    if not request.is_json:
        return request.form
    corpo = request.get_json(silent=True)
    pares = []
    for k, v in (corpo.items() if isinstance(corpo, dict) else ()):
        for x in (v if isinstance(v, list) else [v]):
            if x is not None and not isinstance(x, (dict, list)):
                pares.append((k, x if isinstance(x, str) else str(x)))
    return MultiDict(pares)


def _recados():
    """Os recados que a ação deixou (o ``flash``). O link que a ação ligou
    (``facilities.recados.ligar``: "abrir a ordem OS-12") vai no último
    recado que não é de erro, já com o endereço da tela nova."""
    from facilities import recados as ligados
    recados = [{'tipo': 'danger' if t == 'error' else t, 'texto': x}
               for t, x in get_flashed_messages(with_categories=True)]
    link = ligados.retirar()
    alvo = next((r for r in reversed(recados) if r['tipo'] != 'danger'), None)
    if link and alvo is not None:
        alvo['link'] = {'url': nova(link['url']), 'rotulo': link['rotulo']}
    return recados


def _feito(destino):
    """O que a ação deixou (o recado e o endereço) em JSON: 400 quando a
    regra recusou, com a mesma frase."""
    recados = _recados()
    erro = next((r['texto'] for r in recados if r['tipo'] == 'danger'), None)
    corpo = {'recados': recados, 'destino': nova(destino)}
    if erro:
        return jsonify({**corpo, 'error': erro}), 400
    return jsonify(corpo)


# ── As páginas (a casca), com a porta das antigas ─────────────────────────

@bp.get('/novo/cadastros/')
@login_required
def cadastros_inicio():
    cad.exigir_consulta()
    return _casca()


@bp.get('/novo/cadastros/empresas')
@bp.get('/novo/cadastros/clientes')
@bp.get('/novo/cadastros/estados')
@bp.get('/novo/cadastros/trilha')
@login_required
@admin_required
def cadastros_do_administrador():
    return _casca()


@bp.get('/novo/cadastros/locais/<int:cid>')
@bp.get('/novo/cadastros/locais/<int:cid>/trilha')
@login_required
def cadastros_local(cid):
    cad._local_para_ler(cid)
    return _casca()


@bp.get('/novo/cadastros/locais/<int:cid>/etiquetas')
@login_required
def cadastros_etiquetas(cid):
    cad._local_para_ler(id_do_caminho(cid))
    return _casca()


@bp.get('/novo/clientes')
@login_required
def centros_clientes():
    centros._exigir()
    return _casca()


@bp.get('/novo/clientes/<int:ctid>')
@login_required
def centros_cliente(ctid):
    centros._cliente(ctid)
    return _casca()


@bp.get('/novo/centros/<int:cid>')
@login_required
def centros_centro(cid):
    centros._centro(cid)
    return _casca()


@bp.get('/novo/centros/<int:cid>/rotas/<int:rid>')
@login_required
def centros_rota(cid, rid):
    centros._rota(centros._centro(cid), rid)
    return _casca()


@bp.get('/novo/novo-contrato')
@bp.get('/novo/convites')
@login_required
def montagem_inicio():
    nc._exigir_montagem()
    return _casca()


@bp.get('/novo/novo-contrato/cliente/<int:ctid>/local')
@login_required
def montagem_novo_local(ctid):
    nc._cliente(ctid)
    return _casca()


@bp.get('/novo/novo-contrato/<int:cid>/estrutura')
@bp.get('/novo/novo-contrato/<int:cid>/equipe')
@login_required
def montagem_local(cid):
    nc._local(cid)
    return _casca()


# ── Cadastros: os dados ───────────────────────────────────────────────────

def _contrato_de(operacao):
    """``contrato`` (o nome, ou ``None``) e ``contrato_id`` de uma operação:
    as duas chaves que todo payload de operação leva (Cliente › Contrato ›
    Operação). Operação sem cliente não tem contrato."""
    k = operacao.contrato
    return {'contrato': k.nome if k is not None else None,
            'contrato_id': operacao.contrato_id}


def _selo_de_teste(operacao):
    """``de_teste`` (a operação, o cliente dela ou o nome marcam) e o selo
    que a lista escreve (``facilities/de_teste.py``)."""
    marcada = de_teste.e_de_teste(operacao)
    return {'de_teste': marcada, 'de_teste_marcada': bool(operacao.de_teste),
            'selo_de_teste': de_teste.ROTULO if marcada else None}


def _pessoas_das_operacoes(ids):
    """``{operação: pessoas na equipe}`` pela FONTE ÚNICA da contagem
    (``equipes.servico.contar_pessoas``): o número que Cadastros escreve é o
    mesmo da tela de Equipes — ninguém conta por fora."""
    from facilities.equipes.servico import contar_pessoas
    return contar_pessoas(list(ids))


def dados_do_inicio(c):
    papel = current_user._effective_role()
    return {
        'locais': [{'id': x.id, 'nome': x.name,
                    'cliente': x.contratante.nome if x.contratante else None,
                    'estado': x.estado.sigla if x.estado else None,
                    **_contrato_de(x), **_selo_de_teste(x)} for x in c['locais']],
        'e_admin': c['e_admin'],
        # A pergunta que a tela antiga faz ao ``current_user``.
        'pode_novo_contrato': papel in ('master', 'gerente', 'pleno'),
        'n_empresas': c['n_empresas'], 'n_clientes': c['n_clientes'],
        'n_estados': c['n_estados'],
        # O que a tela escreve: só os ATIVOS (e, nos clientes, sem os de teste).
        'n_empresas_ativas': c['n_empresas_ativas'],
        'n_clientes_ativos': c['n_clientes_ativos'],
        'links': {'locais_admin': url_nova('admin.contratos')},
    }


@api.get('/cadastros/inicio')
@login_required
def api_cadastros_inicio():
    return _sem_cache(dados_do_inicio(cad.contexto_inicio()))


@api.get('/cadastros/empresas')
@login_required
@admin_required
def api_cadastros_empresas():
    c = cad.contexto_empresas()
    return _sem_cache({'empresas': [{'id': e.id, 'nome': e.nome, 'cnpj': e.cnpj or '',
                                     'ativo': bool(e.is_active)} for e in c['empresas']]})


def _operacoes_do_cliente(x):
    """As operações do cliente que EXISTEM (a excluída não entra em lista
    nem em contagem), em ordem de nome."""
    return sorted((o for o in x.locais if not o.is_deleted), key=lambda o: (o.name or '').lower())


def _operacao_do_cliente(o, pessoas):
    return {'id': o.id, 'nome': o.name, 'estado': o.estado.sigla if o.estado else None,
            'ativo': bool(o.is_active), **_contrato_de(o), **_selo_de_teste(o),
            # Pela fonte única da contagem (a mesma da tela de Equipes).
            'pessoas': pessoas.get(o.id, 0),
            'links': {'equipe': url_nova('equipes.local', cid=o.id),
                      'estrutura': nova(url_for('cadastros.local', cid=o.id))}}


def _contratos_do_cliente(x, operacoes, pessoas):
    """Os contratos do cliente e, em cada um, as operações dele (Cliente ›
    Contrato › Operação). ``unico``: é o contrato único (o de mesmo nome do
    cliente) — a tela não escreve o nome duas vezes."""
    todos = cad_servico.contratos_do_cliente(x)
    return [{'id': k.id, 'nome': k.nome, 'ativo': bool(k.is_active),
             'unico': nomes.mesmo_nome(k.nome, x.nome),
             'operacoes': [_operacao_do_cliente(o, pessoas)
                           for o in operacoes if o.contrato_id == k.id]}
            for k in todos]


def _cliente(x, c, pessoas):
    operacoes = _operacoes_do_cliente(x)
    return {
        'id': x.id, 'nome': x.nome, 'centro_custo': x.centro_custo or '',
        'empresa_id': x.empresa_id, 'gerente_id': x.gerente_id,
        'gerente': x.gerente.name if x.gerente else None, 'ativo': bool(x.is_active),
        'prazo_pedido_insumo_horas': x.prazo_pedido_insumo_horas,
        'mostrar_nome_executor': bool(x.mostrar_nome_executor),
        'regua': c['regua_de'](x), 'prazos': c['prazos_de'](x),
        # O prazo que VALE em cada campo (o gravado, o efetivo e de onde vem):
        # o campo vazio mostra o herdado em vez de ficar mudo.
        'sla': cad_servico.sla_do_cliente(x),
        # Cliente de teste: fora dos indicadores (``facilities/de_teste.py``).
        # ``de_teste_marcada`` é a caixa do cadastro; ``de_teste`` e o selo
        # valem também pelo nome ("[TESTE] …").
        'de_teste_marcada': bool(x.de_teste),
        'de_teste': de_teste.e_cliente_de_teste(x),
        'selo_de_teste': de_teste.ROTULO if de_teste.e_cliente_de_teste(x) else None,
        # Teste 360-2: onde a foto de conclusão do chamado é obrigatória
        # (por tipo e por área) e as áreas das operações deste cliente.
        'foto_conclusao': c['foto_de'](x),
        'areas': [{'id': a.id, 'nome': nomes.juntar(loc.name, a.nome)}
                  for a, loc in c['areas_de'](x)],
        'locais': [_operacao_do_cliente(o, pessoas) for o in operacoes],
        'contratos': _contratos_do_cliente(x, operacoes, pessoas),
    }


def dados_dos_clientes(c):
    pessoas = _pessoas_das_operacoes(
        o.id for x in c['clientes'] for o in x.locais if not o.is_deleted)
    return {
        'clientes': [_cliente(x, c, pessoas) for x in c['clientes']],
        # O formulário de cliente NOVO: o que vale enquanto nada é definido.
        'sla_padrao': cad_servico.sla_do_cliente(None),
        'empresas': [{'id': e.id, 'nome': e.nome, 'ativo': bool(e.is_active)}
                     for e in c['empresas']],
        'gerentes': [{'id': g.id, 'nome': g.name} for g in c['gerentes']],
        'tipos_ocorrencia': [[k, v] for k, v in c['tipos_ocorrencia'].items()],
        # O SLA padrão de cada categoria de aviso do QR (minutos): vale para o
        # cliente que deixa o campo vazio (teste de estresse).
        'prazos_padrao': dict(PRAZO_PADRAO_MIN),
        'prioridades': [[k, v] for k, v in c['prioridades'].items()],
        'categorias_de_chamado': [[k, v] for k, v in c['categorias'].items()],
        'regua_padrao': c['regua_padrao'],
        'pode_mostrar_nome': current_user._effective_role() == 'master',
    }


@api.get('/cadastros/clientes')
@login_required
@admin_required
def api_cadastros_clientes():
    return _sem_cache(dados_dos_clientes(cad.contexto_clientes()))


@api.get('/cadastros/estados')
@login_required
@admin_required
def api_cadastros_estados():
    c = cad.contexto_estados()
    return _sem_cache({'estados': [{'id': e.id, 'nome': e.nome, 'sigla': e.sigla,
                                    'ativo': bool(e.is_active)} for e in c['estados']]})


def _do_qr(p):
    """O que as telas de estrutura mostram do QR de um ponto (teste 360,
    26/12/2026): o código (o que sai impresso embaixo do QR e a pessoa digita
    quando a câmera não abre), o endereço público do QR, para copiar, e o da
    etiqueta — um só para local antigo e novo
    (``/cadastros/locais/<local>/etiquetas.pdf?ponto=<ponto>``)."""
    return {'codigo': p.codigo_qr,
            'link_publico': url_for('cadastros.qr', codigo=p.codigo_qr, _external=True),
            'etiqueta': url_for('cadastros.etiquetas', cid=p.client_id, ponto=p.id),
            # Teste 360-2: a tela da etiqueta (a prévia, "Abrir" e "Baixar").
            'etiqueta_previa': previa_das_etiquetas(p.client_id, p.id)}


def previa_das_etiquetas(cid, ponto=None):
    """O endereço da TELA das etiquetas do local (a prévia e os botões do
    PDF); com ``ponto``, a de uma etiqueta só."""
    url = f'/novo/cadastros/locais/{cid}/etiquetas'
    return url + (f'?ponto={ponto}' if ponto else '')


def _setor(s):
    return {
        'id': s.id, 'nome': s.nome, 'ativo': bool(s.is_active),
        'ambientes': [{
            'id': a.id, 'nome': a.nome, 'descricao': a.descricao or '', 'ativo': bool(a.is_active),
            'pontos': [{'id': p.id, 'nome': p.nome, 'descricao': p.descricao or '',
                        'ativo': bool(p.is_active), 'equipamento_id': p.equipamento_id,
                        'equipamento': p.equipamento.nome if p.equipamento else None,
                        **_do_qr(p)}
                       for p in a.pontos],
            'equipamentos': [{'id': e.id, 'nome': e.nome, 'patrimonio': e.patrimonio or '',
                              'fabricante': e.fabricante or '', 'modelo': e.modelo or '',
                              'ativo': bool(e.is_active)} for e in a.equipamentos],
        } for a in s.ambientes],
    }


def dados_do_local(c):
    loc = c['local']
    return {
        'local': {'id': loc.id, 'nome': loc.name,
                  'cliente': loc.contratante.nome if loc.contratante else None,
                  'estado': loc.estado.nome if loc.estado else None,
                  'subcentro': loc.cost_center or '',
                  **_contrato_de(loc), **_selo_de_teste(loc)},
        'setores': [_setor(s) for s in c['setores']],
        # Os destinos de "mudar de setor/ambiente": só os ativos.
        'todos_setores': [{'id': s.id, 'nome': s.nome,
                           'ambientes': [{'id': a.id, 'nome': a.nome}
                                         for a in s.ambientes if a.is_active]}
                          for s in c['todos_setores']],
        'com_inativos': c['com_inativos'],
        'pode_alterar': c['pode_alterar'],
        'links': {'etiquetas': url_for('cadastros.etiquetas', cid=loc.id),
                  'etiquetas_previa': previa_das_etiquetas(loc.id)},
    }


@api.get('/cadastros/locais/<int:cid>/etiquetas')
@login_required
def api_cadastros_etiquetas(cid):
    """A prévia das etiquetas de QR na tela (teste 360-2): o que sai em cada
    etiqueta e as casas do QR (as mesmas do PDF), mais os dois endereços do
    arquivo — o que ABRE numa aba e o que BAIXA (anexo). A porta é a do PDF
    (quem lê a estrutura do local)."""
    from facilities.cadastros.etiquetas import matriz_do_qr, textos_da_previa
    loc = cad._local_para_ler(id_do_caminho(cid))
    ids = sorted(cad.pontos_pedidos(request.args))
    itens = cad.itens_das_etiquetas(loc, ids)
    cliente = loc.contratante
    contrato = loc.contrato.nome if loc.contrato is not None else None
    pdf = url_for('cadastros.etiquetas', cid=loc.id, ponto=ids or None)
    baixar = url_for('cadastros.etiquetas', cid=loc.id, ponto=ids or None, baixar=1)
    return _sem_cache({
        'local': {'id': loc.id, 'nome': loc.name},
        'cliente': cliente.nome if cliente else None,
        'contrato': contrato,
        'so_alguns': bool(ids),
        # As linhas "Cliente:/Contrato:/Operação:" e os textos fixos, os MESMOS
        # do PDF (``cadastros/etiquetas.py``): a prévia só desenha.
        'textos': textos_da_previa(loc.name, cliente.nome if cliente else None, contrato),
        'etiquetas': [{'id': i['id'], 'nome': i['nome'], 'ambiente': i['ambiente'],
                       'setor': i['setor'], 'onde': i['onde'],
                       'codigo': i['codigo'], 'numero': i['numero'],
                       'entrada': i['entrada'], 'link_publico': i['url'],
                       'qr': matriz_do_qr(i['url'])} for i in itens],
        'links': {'abrir': pdf, 'baixar': baixar,
                  'todas': previa_das_etiquetas(loc.id),
                  'local': nova(url_for('cadastros.local', cid=loc.id))},
    })


@api.get('/cadastros/locais/<int:cid>')
@login_required
def api_cadastros_local(cid):
    return _sem_cache(dados_do_local(cad.contexto_local(cid, request.args.get('inativos') == '1')))


def _texto_jinja(v):
    """O valor como o ``{{ v }}`` da tela antiga escreve (``None`` → —)."""
    return '—' if v is None else str(v)


# ── O histórico em palavras (teste de estresse, 27/12/2026) ───────────────
# O histórico mostrava o nome da COLUNA do banco (``cost_center``,
# ``is_active``, ``estado_id``) e o valor cru (``True``, o número do estado,
# o JSON dos prazos). Quem lê é o gestor, não quem programa: o campo vai pelo
# nome que a tela de cadastro usa, e o valor em palavras.
ROTULOS_DA_TRILHA = {
    'nome': 'Nome', 'name': 'Nome', 'sigla': 'Sigla', 'cnpj': 'CNPJ',
    'is_active': 'Ativo', 'is_deleted': 'Excluído',
    'centro_custo': 'Centro de custo', 'cost_center': 'Centro de custo',
    'endereco': 'Endereço', 'descricao': 'Descrição',
    'empresa_id': 'Empresa do grupo', 'contratante_id': 'Cliente', 'estado_id': 'Estado',
    'gerente_id': 'Gerente responsável', 'responsible_user_id': 'Responsável',
    'client_id': 'Operação', 'contrato_id': 'Contrato', 'de_teste': 'De teste (fora dos indicadores)',
    'valor_cobertura': 'Valor de referência de uma cobertura',
    'setor_id': 'Setor', 'ambiente_id': 'Ambiente',
    'equipamento_id': 'Equipamento', 'checklist_id': 'Checklist',
    'latitude': 'Latitude', 'longitude': 'Longitude',
    'raio_gps_m': 'Raio da posição (metros)',
    'posicao_marcada_em': 'Posição marcada em', 'posicao_marcada_por': 'Posição marcada por',
    'patrimonio': 'Patrimônio', 'fabricante': 'Fabricante', 'modelo': 'Modelo',
    'codigo_qr': 'Código do QR', 'entrada_do_local': 'É a entrada do local',
    'prazos_ocorrencia_json': 'Prazo dos avisos do QR (SLA)',
    'prazos_chamado_json': 'Regras dos chamados',
    'prazo_pedido_insumo_horas': 'Prazo do pedido de insumo (horas)',
    'mostrar_nome_executor': 'Cliente vê o nome de quem executou', 'logo_key': 'Logo',
}


def _campo_da_trilha(campo):
    """O nome do campo como a tela de cadastro o chama; o que não está na
    lista vai sem o sublinhado e sem o ``_id`` — nunca o nome cru da coluna."""
    if campo in ROTULOS_DA_TRILHA:
        return ROTULOS_DA_TRILHA[campo]
    limpo = campo[:-3] if campo.endswith('_id') else campo
    limpo = limpo[:-5] if limpo.endswith('_json') else limpo
    return limpo.replace('_', ' ').strip().capitalize() or campo


def _nomeador_da_trilha():
    """→ ``nome(campo, id)``: o nome do registro que o campo aponta (o estado,
    o cliente, a pessoa…), com memória para não repetir a consulta."""
    from facilities.cadastros.models import (Ambiente, Contratante, Contrato, Empresa,
                                             Equipamento, Estado, Setor)
    from facilities.core.models import Client, User
    from facilities.rotas.models import ChecklistModelo
    modelos = {
        'estado_id': (Estado, 'nome'), 'contratante_id': (Contratante, 'nome'),
        # O contrato vai pelo nome, não pelo número (Cliente › Contrato › Operação).
        'contrato_id': (Contrato, 'nome'),
        'empresa_id': (Empresa, 'nome'), 'client_id': (Client, 'name'),
        'setor_id': (Setor, 'nome'), 'ambiente_id': (Ambiente, 'nome'),
        'equipamento_id': (Equipamento, 'nome'), 'checklist_id': (ChecklistModelo, 'nome'),
        'gerente_id': (User, 'name'), 'responsible_user_id': (User, 'name'),
        'posicao_marcada_por': (User, 'name'),
    }
    memoria = {}

    def nome(campo, valor):
        if campo not in modelos or isinstance(valor, bool) or not isinstance(valor, int):
            return None
        chave = (campo, valor)
        if chave not in memoria:
            modelo, atributo = modelos[campo]
            obj = db.session.get(modelo, valor)
            memoria[chave] = getattr(obj, atributo, None) if obj is not None else None
        return memoria[chave]
    return nome


def _prazos_em_palavras(bruto):
    """O JSON dos prazos do aviso do QR → "Local sujo: 45 min; …"."""
    from facilities.rotas import sla
    from facilities.rotas.models import TIPOS_OCORRENCIA_PUBLICA
    try:
        prazos = json.loads(bruto)
    except (TypeError, ValueError):
        return None
    if not isinstance(prazos, dict) or not prazos:
        return None
    return '; '.join(f'{TIPOS_OCORRENCIA_PUBLICA.get(k, k)}: {sla.em_palavras(v)}'
                     for k, v in prazos.items() if isinstance(v, int))


def _valor_da_trilha(campo, valor, nome):
    if valor is None or valor == '':
        return '—'
    if valor is True:
        return 'sim'
    if valor is False:
        return 'não'
    do_registro = nome(campo, valor)
    if do_registro:
        return do_registro
    if campo == 'valor_cobertura':
        return reais(Decimal(str(valor)))
    if campo == 'prazos_ocorrencia_json':
        return _prazos_em_palavras(valor) or '—'
    if campo == 'prazos_chamado_json':
        return 'definidas'                 # o detalhe está em Cadastros › Clientes
    if campo == 'logo_key':
        return 'enviada'
    if campo.endswith('_em') and isinstance(valor, str):
        try:
            return tempo.fmt(datetime.fromisoformat(valor))
        except ValueError:
            return valor
    return str(valor)


# As ações da trilha que ainda não estão em ``cadastros.models.ACOES``: a
# implantação concluída pelo assistente (``montagem.ACAO_IMPLANTADA``).
ACOES_A_MAIS = {'implantada': 'Implantação concluída'}


def dados_da_trilha(c):
    loc = c['local']
    nome = _nomeador_da_trilha()
    return {
        'local': {'id': loc.id, 'nome': loc.name} if loc else None,
        'entidade': c['entidade'],
        'entidades': [[k, v] for k, v in c['entidades'].items()],
        'eventos': [{
            'id': ev.id,
            'entidade': c['entidades'].get(ev.entidade, ev.entidade),
            'acao': c['acoes'].get(ev.acao, ACOES_A_MAIS.get(ev.acao, ev.acao)),
            'entidade_id': ev.entidade_id,
            'quando': _hora(ev.criado_em), 'autor': ev.autor.name if ev.autor else 'sistema',
            'com_antes': bool(ev.antes_json),
            'mudancas': [[_campo_da_trilha(campo), _valor_da_trilha(campo, antes, nome),
                          _valor_da_trilha(campo, depois, nome)]
                         for campo, antes, depois in c['diferencas'](ev)],
        } for ev in c['eventos']],
    }


@api.get('/cadastros/trilha')
@login_required
@admin_required
def api_cadastros_trilha():
    return _sem_cache(dados_da_trilha(cad.contexto_trilha(request.args.get('entidade') or None)))


@api.get('/cadastros/locais/<int:cid>/trilha')
@login_required
def api_cadastros_trilha_local(cid):
    return _sem_cache(dados_da_trilha(cad.contexto_trilha(cid=cid)))


# ── Cadastros: os envios (a mesma ação das telas antigas) ─────────────────

@api.post('/cadastros/empresas')
@login_required
@admin_required
def api_criar_empresa():
    return _feito(cad.acao_criar_empresa(_dados()))


@api.post('/cadastros/empresas/<int:eid>')
@login_required
@admin_required
def api_editar_empresa(eid):
    return _feito(cad.acao_editar_empresa(eid, _dados()))


@api.post('/cadastros/empresas/<int:eid>/ativo')
@login_required
@admin_required
def api_ativo_empresa(eid):
    return _feito(cad.acao_ativo_empresa(eid, _dados()))


@api.post('/cadastros/clientes')
@login_required
@admin_required
def api_criar_cliente():
    return _feito(cad.acao_criar_cliente(_dados()))


@api.post('/cadastros/clientes/<int:cid>')
@login_required
@admin_required
def api_editar_cliente(cid):
    return _feito(cad.acao_editar_cliente(cid, _dados()))


@api.post('/cadastros/clientes/<int:cid>/ativo')
@login_required
@admin_required
def api_ativo_cliente(cid):
    return _feito(cad.acao_ativo_cliente(cid, _dados()))


# ── Contratos do cliente (Cliente › Contrato › Operação) ──────────────────
# A MESMA porta das rotas do cliente, logo acima (``login_required`` e
# ``admin_required``): quem cadastra o cliente é quem organiza os contratos
# dele. A recusa da regra (``CadastroInvalido``) é 400 com a frase.

@api.post('/cadastros/clientes/<int:cid>/contratos')
@login_required
@admin_required
def api_criar_contrato(cid):
    """Contrato novo no cliente: ``{nome}``."""
    return _feito(cad.acao_criar_contrato(cid, _dados()))


@api.post('/cadastros/contratos/<int:kid>')
@login_required
@admin_required
def api_editar_contrato(kid):
    """Renomeia o contrato: ``{nome}``."""
    return _feito(cad.acao_editar_contrato(kid, _dados()))


@api.post('/cadastros/contratos/<int:kid>/ativo')
@login_required
@admin_required
def api_ativo_contrato(kid):
    """Ativa ou desativa o contrato: ``{ativo}`` ("1" ou "0")."""
    return _feito(cad.acao_ativo_contrato(kid, _dados()))


@api.post('/cadastros/operacoes/<int:oid>/contrato')
@login_required
@admin_required
def api_mover_operacao(oid):
    """Passa a operação para outro contrato do MESMO cliente:
    ``{contrato_id}``."""
    return _feito(cad.acao_mover_operacao(oid, _dados()))


@api.post('/cadastros/estados/<int:eid>/ativo')
@login_required
@admin_required
def api_ativo_estado(eid):
    return _feito(cad.acao_ativo_estado(eid, _dados()))


@api.post('/cadastros/locais/<int:cid>/<entidade>')
@login_required
def api_criar_item(cid, entidade):
    return _feito(cad.acao_criar_item(cid, entidade, _dados()))


@api.post('/cadastros/locais/<int:cid>/<entidade>/<int:oid>')
@login_required
def api_editar_item(cid, entidade, oid):
    return _feito(cad.acao_editar_item(cid, entidade, oid, _dados()))


@api.post('/cadastros/locais/<int:cid>/<entidade>/<int:oid>/ativo')
@login_required
def api_ativo_item(cid, entidade, oid):
    return _feito(cad.acao_ativo_item(cid, entidade, oid, _dados()))


# ── Cliente, centro de custo, áreas e rotas: os dados ─────────────────────

def _hm(t):
    return t.strftime('%H:%M') if t else ''


@api.get('/cadastros/centros/clientes')
@login_required
def api_centros_clientes():
    c = centros.contexto_clientes()
    return _sem_cache({
        'clientes': [{'id': x.id, 'nome': x.nome,
                      'selo_de_teste': (de_teste.ROTULO if de_teste.e_cliente_de_teste(x)
                                        else None),
                      'centros': [{'id': loc.id, 'nome': loc.name,
                                   'centro_custo': loc.cost_center or '',
                                   **_contrato_de(loc), **_selo_de_teste(loc)}
                                  for loc in c['centros'][x.id]]} for x in c['clientes']],
        'pode_criar': c['pode_criar'],
    })


def _contratos_para_escolher(cliente):
    """Os contratos ATIVOS do cliente, para o campo "Contrato" dos
    formulários de operação, e qual vem escolhido: o contrato único."""
    ativos = cad_servico.contratos_do_cliente(cliente, com_inativos=False)
    unico = next((k for k in ativos if nomes.mesmo_nome(k.nome, cliente.nome)), None)
    padrao = unico or (ativos[0] if len(ativos) == 1 else None)
    return {'contratos': [{'id': k.id, 'nome': k.nome,
                           'unico': nomes.mesmo_nome(k.nome, cliente.nome)} for k in ativos],
            'contrato_padrao_id': padrao.id if padrao is not None else None}


@api.get('/cadastros/centros/clientes/<int:ctid>')
@login_required
def api_centros_cliente(ctid):
    c = centros.contexto_cliente(ctid)
    return _sem_cache({
        'cliente': {'id': c['cliente'].id, 'nome': c['cliente'].nome,
                    'selo_de_teste': (de_teste.ROTULO
                                      if de_teste.e_cliente_de_teste(c['cliente']) else None)},
        'centros': [{'id': loc.id, 'nome': loc.name, 'centro_custo': loc.cost_center or '',
                     **_contrato_de(loc), **_selo_de_teste(loc),
                     **c['resumo'][loc.id]} for loc in c['centros']],
        'estados': [{'id': e.id, 'nome': e.nome} for e in c['estados']],
        # O campo "Contrato" da operação nova: os contratos ativos do cliente.
        **_contratos_para_escolher(c['cliente']),
    })


def _checklist_da_area(p, c):
    """O que a tela de áreas diz do checklist da área (teste de estresse 2): o
    nome dele, o modelo que a área pede (pelo nome, pelo ambiente ou pelo
    setor), o alerta quando os dois não combinam e o que mandar no "Usar o
    sugerido" — a cópia do centro, se já existe; senão, o modelo da biblioteca
    (a troca copia)."""
    from facilities.cadastros.centros import ROTULO_DA_ORIGEM
    sit = c['situacoes'][p.id]
    nomes = {m.id: m.nome for m in c['checklists']}
    sugerido, trocar_para = sit['sugerido'], None
    if sit['alerta'] and sit['alerta']['tipo'] in ('incompativel', 'sem_checklist') and sugerido:
        copia = next((m for m in c['checklists']
                      if m.origem_id and _nome_da_origem(m) == sugerido), None)
        da_biblioteca = next((m for m in c['biblioteca'] if m.nome == sugerido), None)
        trocar_para = copia.id if copia else da_biblioteca.id if da_biblioteca else None
    return {'checklist': nomes.get(p.checklist_id),
            'sugerido': sugerido,
            'sugerido_por': ROTULO_DA_ORIGEM.get(sit['origem']),
            'alerta': sit['alerta'], 'trocar_para': trocar_para}


def _nome_da_origem(modelo):
    from facilities.rotas.models import ChecklistModelo
    origem = db.session.get(ChecklistModelo, modelo.origem_id)
    return origem.nome if origem is not None else None


def dados_do_centro(c):
    loc = c['local']
    return {
        'local': {'id': loc.id, 'nome': loc.name, 'centro_custo': loc.cost_center or '',
                  'cliente': ({'id': loc.contratante_id, 'nome': loc.contratante.nome}
                              if loc.contratante else None),
                  **_contrato_de(loc), **_selo_de_teste(loc),
                  # Como vem preenchido no campo ("189,90"; '' sem referência).
                  'valor_cobertura': dinheiro.para_o_campo(loc.valor_cobertura),
                  'marcada': loc.latitude is not None,
                  'marcada_em': (_hora(loc.posicao_marcada_em) or '—')
                  if loc.latitude is not None else None},
        'aba': c['aba'],
        'areas': [{'id': p.id, 'nome': p.nome, 'numero': c['numeros'].get(p.id, 0),
                   'entrada': bool(p.entrada_do_local), 'checklist_id': p.checklist_id,
                   **_checklist_da_area(p, c),
                   **_do_qr(p)}
                  for p in c['areas']],
        'checklists': [{'id': m.id, 'nome': m.nome} for m in c['checklists']],
        # Teste de estresse 2: os modelos da biblioteca da Trino que o centro
        # ainda não copiou — escolher um na área copia para o centro.
        'biblioteca': [{'id': m.id, 'nome': m.nome} for m in c['biblioteca']],
        'raio': c['raio'],
        'rotas': [{'id': r.id, 'nome': r.nome, 'turno': r.turno, 'inicio': _hm(r.hora_inicio),
                   'fim': _hm(r.hora_fim), 'ativa': bool(r.is_active),
                   'tolerancia_min': r.tolerancia_min,
                   # ÁREAS da rota, cada uma uma vez (a mesma área com dois
                   # horários ou dois checklists não vira duas), e só as que
                   # valem: o item retirado e a área desativada não contam.
                   'areas': len({i.ponto_id for i in r.itens
                                 if i.is_active and i.ponto is not None and i.ponto.is_active})}
                  for r in c['rotas']],
        # A criação simples da rota: a tolerância que vem preenchida e o prazo
        # (SLA) dos avisos do público pelo QR do cliente, por categoria.
        'tolerancia_padrao': TOLERANCIA_PADRAO_MIN,
        'sla': c['sla'],
        'sla_onde': (nova('/cadastros/clientes')
                     if current_user._effective_role() == 'master' else None),
        'links': {'etiquetas': url_for('cadastros.etiquetas', cid=loc.id),
                  'etiquetas_previa': previa_das_etiquetas(loc.id)},
    }


@api.get('/cadastros/centros/<int:cid>')
@login_required
def api_centros_centro(cid):
    return _sem_cache(dados_do_centro(
        centros.contexto_centro(cid, request.args.get('aba') or 'areas')))


def dados_da_rota(c):
    from facilities.rotas import roteiros
    loc, r = c['local'], c['rota']
    irmaos = roteiros.outros_turnos(r)
    return {
        'local': {'id': loc.id, 'nome': loc.name},
        'rota': {'id': r.id, 'nome': r.nome, 'turno': r.turno, 'inicio': _hm(r.hora_inicio),
                 'fim': _hm(r.hora_fim), 'dias': [c['dias'][d] for d in (r.dias_semana or '')
                                                  if d in c['dias']],
                 'tolerancia_min': r.tolerancia_min},
        # ``dia_seguinte`` (teste de estresse 3): no turno noturno, o horário
        # da madrugada é do dia seguinte ao começo do turno — a tela diz.
        'linhas': [{'hora': x['hora'], 'item_id': x['item'].id, 'area': x['ponto'].nome,
                    'checklist': x['checklist'].nome if x['checklist'] else '',
                    'dia_seguinte': bool(x.get('dia_seguinte')),
                    # Tirar o último horário tira a área da rota: de todos os turnos.
                    'sai_de_todos': bool(irmaos) and len(
                        [h for h in (x['item'].horarios or '').split(',') if h.strip()]) < 2}
                   for x in c['linhas']],
        'areas': [{'id': p.id, 'nome': p.nome} for p in c['areas']],
        'outros_turnos': [t.turno for t in irmaos],
        'pessoas': [{'id': p.id, 'nome': p.name} for p in c['pessoas']],
        # Só quem vale: a escala encerrada e a pessoa desativada ou excluída
        # não aparecem como "quem faz".
        'escalados': [{'nome': e.nome, 'desde': e.data_inicio.strftime('%d/%m/%Y')}
                      for e in r.escalas
                      if e.is_active and e.quem is not None
                      and (e.pessoa is None or not e.pessoa.is_deleted)],
        'hoje': c['hoje'],
        'vazias': len(c['vazias']),
        'links': {'avancado': nova(url_for('rotas.rota', rid=r.id))},
    }


@api.get('/cadastros/centros/<int:cid>/rotas/<int:rid>')
@login_required
def api_centros_rota(cid, rid):
    return _sem_cache(dados_da_rota(centros.contexto_rota(cid, rid)))


# ── Cliente, centro de custo, áreas e rotas: os envios ────────────────────

@api.post('/cadastros/centros/clientes/<int:ctid>/centros')
@login_required
def api_centros_criar_centro(ctid):
    return _feito(centros.acao_criar_centro(ctid, _dados()))


@api.post('/cadastros/centros/<int:cid>/areas')
@login_required
def api_centros_criar_areas(cid):
    return _feito(centros.acao_criar_areas(cid, _dados()))


@api.post('/cadastros/centros/<int:cid>/areas/<int:pid>/checklist')
@login_required
def api_centros_trocar_checklist(cid, pid):
    return _feito(centros.acao_trocar_checklist(cid, pid, _dados()))


@api.post('/cadastros/centros/<int:cid>/posicao')
@login_required
def api_centros_marcar_posicao(cid):
    return _feito(centros.acao_marcar_posicao(cid, _dados()))


@api.post('/cadastros/centros/<int:cid>/valor-cobertura')
@login_required
def api_centros_valor_cobertura(cid):
    return _feito(centros.acao_valor_cobertura(id_do_caminho(cid), _dados()))


@api.post('/cadastros/centros/<int:cid>/rotas')
@login_required
def api_centros_criar_rota(cid):
    return _feito(centros.acao_criar_rota(cid, _dados()))


@api.post('/cadastros/centros/<int:cid>/rotas/<int:rid>/linhas')
@login_required
def api_centros_adicionar_linhas(cid, rid):
    return _feito(centros.acao_adicionar_linhas(cid, rid, _dados()))


@api.post('/cadastros/centros/<int:cid>/rotas/<int:rid>/linhas/<int:iid>/remover')
@login_required
def api_centros_remover_linha(cid, rid, iid):
    return _feito(centros.acao_remover_linha(cid, rid, iid, _dados()))


@api.post('/cadastros/centros/<int:cid>/rotas/<int:rid>/escala')
@login_required
def api_centros_escalar(cid, rid):
    return _feito(centros.acao_escalar(cid, rid, _dados()))


# ── Novo contrato e convites: os dados ────────────────────────────────────

def _logo(cli):
    return url_for('montagem.logo', ctid=cli.id) if cli and cli.logo_key else None


def _passos(p):
    loc, cli = p['local'], p['cliente']
    return {'atual': p['atual'],
            'local': {'id': loc.id, 'nome': loc.name} if loc else None,
            'cliente': {'id': cli.id, 'nome': cli.nome} if cli else None}


@api.get('/cadastros/novo-contrato')
@login_required
def api_montagem_inicio():
    c = nc.contexto_inicio()
    return _sem_cache({
        'clientes': [{
            'id': x.id, 'nome': x.nome, 'centro_custo': x.centro_custo or '', 'logo': _logo(x),
            'selo_de_teste': de_teste.ROTULO if de_teste.e_cliente_de_teste(x) else None,
            'locais': [{'id': loc.id, 'nome': loc.name, **_contrato_de(loc),
                        **_selo_de_teste(loc), 'andamento': c['andamento'](loc)}
                       for loc in c['por_cliente'].get(x.id, [])],
        } for x in c['clientes']],
        'pode_criar': c['pode_criar'],
        'empresas': [{'id': e.id, 'nome': e.nome} for e in c['empresas']],
        'passos': _passos(c['passos']),
    })


@api.get('/cadastros/novo-contrato/cliente/<int:ctid>/local')
@login_required
def api_montagem_novo_local(ctid):
    c = nc.contexto_novo_local(ctid)
    cli = c['cliente']
    return _sem_cache({
        'cliente': {'id': cli.id, 'nome': cli.nome, 'logo': _logo(cli)},
        'estados': [{'id': e.id, 'nome': e.nome} for e in c['estados']],
        'pode_logo': c['pode_logo'],
        # O campo "Contrato" da operação nova: os contratos ativos do cliente.
        **_contratos_para_escolher(cli),
        'passos': _passos(c['passos']),
    })


@api.get('/cadastros/novo-contrato/<int:cid>/estrutura')
@login_required
def api_montagem_estrutura(cid):
    c = nc.contexto_estrutura(cid)
    loc = c['local']
    return _sem_cache({
        'local': {'id': loc.id, 'nome': loc.name, **_contrato_de(loc), **_selo_de_teste(loc)},
        'setores': [{'id': s.id, 'nome': s.nome, 'ambientes': [{
            'nome': a.nome,
            'pontos': [{'numero': c['numeros'].get(p.id, 0), 'nome': p.nome,
                        'entrada': bool(p.entrada_do_local), **_do_qr(p)}
                       for p in sorted(a.pontos, key=lambda p: p.id) if p.is_active],
        } for a in s.ambientes if a.is_active]} for s in c['setores']],
        'andamento': c['andamento'],
        'passos': _passos(c['passos']),
        'links': {'importar': nova(url_for('rotas.importar_plano', cid=loc.id)),
                  'etiquetas': url_for('cadastros.etiquetas', cid=loc.id),
                  'etiquetas_previa': previa_das_etiquetas(loc.id),
                  'rotas': nova(url_for('rotas.local', cid=loc.id))},
    })


def _encarregado_do_local(loc, superiores, eu):
    """O id do único encarregado ligado ao local que quem convida pode
    escolher em "Responde a" — ou None (nenhum, ou mais de um)."""
    do_local = [s.id for s in superiores
                if s.role == 'encarregado' and s.id != eu.id
                and any(x.id == loc.id for x in s.clients)]
    return do_local[0] if len(do_local) == 1 else None


def dados_da_equipe(c):
    loc = c['local']
    eu = current_user
    return {
        'local': {'id': loc.id, 'nome': loc.name, 'cliente_id': loc.contratante_id,
                  'cliente': loc.contratante.nome if loc.contratante else None,
                  **_contrato_de(loc), **_selo_de_teste(loc)},
        'perfis': [[v, r] for v, r in c['perfis']],
        # A primeira opção de "Responde a" e a lista sem a própria pessoa,
        # como a tela antiga escreve.
        'eu': {'nome': eu.name, 'e_admin': eu._effective_role() == 'master',
               'papel': eu._effective_role()},
        # ``pendente``: convidada que ainda não aceitou — já pode ser o
        # "Responde a" de outro convite (teste 360-3).
        'superiores': [{'id': s.id, 'nome': s.name, 'perfil': s.perfil_rotulo,
                        'papel': s.role, 'pendente': bool(s.convite_pendente)}
                       for s in c['superiores'] if s.id != eu.id],
        # Teste de estresse 3: o ENCARREGADO deste local — com o convite
        # aceito ou ainda pendente — já vem escolhido em "Responde a" quando
        # a função é ASG (o auxiliar responde a quem lidera o local). Com
        # mais de um encarregado no local, ninguém vem escolhido.
        'encarregado_do_local': _encarregado_do_local(loc, c['superiores'], eu),
        # Teste de estresse 4: a quem cada função pode responder (a tabela que
        # o servidor confere) e o perfil de quem convida — a opção "Você" só
        # vale quando o perfil dele pode ser o superior daquela função.
        'superiores_por_perfil': superiores_por_perfil_para_a_tela(),
        # Os locais do cliente deste local; os dos outros clientes vão à
        # parte, por cliente (teste de estresse: a lista vinha misturada).
        'locais': [{'id': x.id, 'nome': x.name} for x in c['locais']],
        'outros_locais': [{'cliente': nome, 'locais': [{'id': x.id, 'nome': x.name}
                                                     for x in locais]}
                          for nome, locais in c['outros_locais']],
        'clientes': [{'id': x.id, 'nome': x.nome} for x in c['clientes']],
        'convites': [{'id': x.id, 'nome': x.nome,
                      'perfil': c['perfis_nome'].get(x.role, x.role), 'situacao': x.situacao()}
                     for x in c['convites']],
        # Quem já trabalha aqui, com os locais de cada pessoa: a gestão vê em
        # quais ela está e muda os da carteira dela (teste 360, 26/12/2026).
        'equipe': [{'id': u.id, 'nome': u.name, 'perfil': u.perfil_rotulo,
                    'locais': [x.id for x in u.clients],
                    'locais_nomes': sorted(x.name for x in u.clients),
                    'todos_os_locais': bool(u.all_clients),
                    'pendente': bool(u.convite_pendente),
                    'pode_alterar': nc.montagem.pode_alterar_locais(eu, u)}
                   for u in c['equipe']]
        # O gestor do portal do cliente, como CONTATO DO CLIENTE (teste de
        # estresse 2): entra pelo portal, vê os locais do cliente e é o
        # contato dos locais marcados para ele — sem local marcado, de todos.
        + [{'id': u.id, 'nome': u.name, 'perfil': nc.montagem.ROTULO_DO_CONTATO,
            'locais': [x.id for x in nc.montagem.locais_do_contato(u)],
            'locais_nomes': [x.name for x in nc.montagem.locais_do_contato(u)],
            'todos_os_locais': False,
            'pendente': bool(u.convite_pendente), 'pode_alterar': False,
            'portal': loc.contratante.nome}
           for u in c.get('do_portal', ()) if u.id not in {x.id for x in c['equipe']}],
        # A conta de pessoas do local: a equipe e os contatos do cliente.
        'andamento': c['andamento'],
        # O que falta para concluir a implantação, com o caminho de cada item
        # (a mesma lista com que o servidor recusa concluir).
        'pendencias': nc.pendencias_para_a_tela(loc),
        'passos': _passos(c['passos']),
        'links': {'concluir': nova(url_for('rotas.local', cid=loc.id))},
    }


@api.get('/cadastros/novo-contrato/<int:cid>/equipe')
@login_required
def api_montagem_equipe(cid):
    return _sem_cache(dados_da_equipe(nc.contexto_equipe(nc._local(cid))))


def _onde_do_convite(convite, locais):
    """Onde o convite vale. O do gestor do portal diz o cliente e, se houver,
    os locais de que ele é o contato (teste de estresse 2)."""
    onde = ', '.join(loc.name for loc in locais)
    if convite.role == 'cliente' and convite.cliente is not None:
        return f'{convite.cliente.nome} (contato de {onde})' if onde else convite.cliente.nome
    if onde or convite.cliente is not None:
        return onde or convite.cliente.nome
    # Sem operação marcada: diz POR QUÊ, em vez de deixar o lugar em branco (a
    # tela escrevia " · convidado por…", com o separador solto).
    return SEM_OPERACAO_NO_CONVITE.get(convite.role, '')


# O convite que não leva operação marcada: a diretoria consulta todas; o
# gerente vê as operações pelos clientes dele.
SEM_OPERACAO_NO_CONVITE = {'visualizador': 'todas as operações (consulta)',
                           'gerente': 'as operações dos clientes dele'}


@api.get('/cadastros/convites')
@login_required
def api_montagem_convites():
    c = nc.contexto_convites()
    return _sem_cache({'convites': [{
        'id': x.id, 'nome': x.nome, 'email': x.email,
        'perfil': c['perfis_nome'].get(x.role, x.role), 'situacao': x.situacao(),
        'onde': _onde_do_convite(x, c['locais_do'](x)),
        'criado_por': x.criado_por.name, 'criado_em': _hora(x.criado_em),
    } for x in c['convites']], 'encarregados': [{
        'id': u.id, 'nome': u.name, 'locais': ', '.join(sorted(x.name for x in u.clients)),
        'autorizado': c['permissao_passagem'] in u.permissions,
    } for u in c['encarregados']]})


def dados_do_convite_criado(c):
    """A página "Convite pronto" (a resposta do envio, como na antiga: o link
    não passa por endereço nem pelo histórico)."""
    conv, loc = c['convite'], c['local']
    return {
        'convite': {'nome': conv.nome, 'email': conv.email},
        'perfil': c['perfil'], 'locais': [x.name for x in c['locais']],
        'enviado': c['enviado'], 'link': c['link'], 'whatsapp': c['whatsapp'],
        'email': c['email'],
        'local': {'id': loc.id, 'nome': loc.name} if loc else None,
        'passos': _passos(c['passos']) if c['passos'] else None,
    }


# ── Novo contrato e convites: os envios ───────────────────────────────────

@api.post('/cadastros/novo-contrato/cliente')
@login_required
def api_montagem_criar_cliente():
    return _feito(nc.acao_criar_cliente(_dados(), request.files))


@api.post('/cadastros/novo-contrato/cliente/<int:ctid>/logo')
@login_required
def api_montagem_trocar_logo(ctid):
    return _feito(nc.acao_trocar_logo(ctid, request.files))


@api.post('/cadastros/novo-contrato/cliente/<int:ctid>/local')
@login_required
def api_montagem_criar_local(ctid):
    return _feito(nc.acao_criar_local(ctid, _dados()))


@api.post('/cadastros/novo-contrato/<int:cid>/estrutura')
@login_required
def api_montagem_criar_estrutura(cid):
    return _feito(nc.acao_criar_estrutura(cid, _dados()))


@api.post('/cadastros/novo-contrato/<int:cid>/equipe')
@login_required
@limiter.shared_limit(nc.LIMITE_DE_CONVITES, scope=nc.ESCOPO_DO_LIMITE_DE_CONVITES)
def api_montagem_convidar(cid):
    loc = nc._local(cid)
    try:
        convite, token, enviado = nc.gravar_convite(_dados())
    except CadastroInvalido as erro:
        return jsonify({'error': str(erro)}), 400
    return _sem_cache(dados_do_convite_criado(
        nc.contexto_convite_criado(convite, token, local=loc, enviado=enviado)))


@api.post('/cadastros/novo-contrato/<int:cid>/concluir')
@login_required
def api_montagem_concluir(cid):
    """Conclui a implantação da operação — só completa. A porta é a dos
    outros passos do assistente (``nc._local``); com pendência, 400 com a
    lista do que falta."""
    return _feito(nc.acao_concluir(cid))


@api.post('/cadastros/novo-contrato/<int:cid>/equipe/<int:uid>/locais')
@login_required
def api_montagem_alterar_locais(cid, uid):
    return _feito(nc.acao_alterar_locais(cid, uid, _dados()))


@api.post('/cadastros/novo-contrato/<int:cid>/equipe/incluir')
@login_required
def api_montagem_incluir_no_local(cid):
    return _feito(nc.acao_incluir_no_local(cid, _dados()))


@api.post('/cadastros/convites/<int:conv_id>/cancelar')
@login_required
def api_montagem_cancelar_convite(conv_id):
    return _feito(nc.acao_cancelar_convite(conv_id))


@api.post('/cadastros/convites/pessoas/<int:uid>/autorizar-passagem')
@login_required
def api_montagem_autorizar_passagem(uid):
    return _feito(nc.acao_autorizar_passagem(uid, True))


@api.post('/cadastros/convites/pessoas/<int:uid>/retirar-passagem')
@login_required
def api_montagem_retirar_passagem(uid):
    return _feito(nc.acao_autorizar_passagem(uid, False))


@api.post('/cadastros/convites/<int:conv_id>/novo-link')
@login_required
def api_montagem_novo_link(conv_id):
    c = nc._convite(conv_id)
    try:
        token, enviado = nc.gravar_novo_link(c)
    except CadastroInvalido as erro:
        return jsonify({'error': str(erro), 'destino': nova(url_for('montagem.convites'))}), 400
    return _sem_cache(dados_do_convite_criado(
        nc.contexto_convite_criado(c, token, enviado=enviado)))
