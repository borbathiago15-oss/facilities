"""Telas dos cadastros.

Quem faz o quê:

* Empresas, clientes e estados: só o administrador.
* Contratos do cliente (criar, renomear, ativar/desativar, passar a
  operação de um contrato para outro do mesmo cliente): só o administrador,
  como o próprio cliente.
* Estrutura da operação (setor, ambiente, equipamento, ponto): o
  administrador e o gestor, nas operações da carteira dele. A diretoria
  consulta.
* ``/q/<código>``: o endereço que vai no QR. Nesta fase exige login e mostra
  o ponto a quem tem a operação na carteira; na Fase 4 abre o checklist.
"""
from flask import (Blueprint, abort, flash, redirect, render_template, request, send_file,
                   url_for)
from flask_login import current_user, login_required
from werkzeug.exceptions import Forbidden

from facilities.extensions import db
from facilities import nomes
from facilities.core.acesso import ID_MAXIMO, clientes_visiveis, id_do_caminho, require_client
from facilities.core.models import PERFIS_DE_GESTAO, Client
from facilities.cadastros import servico
from facilities.cadastros.models import (ACOES, ENTIDADES, Contratante, Contrato, Empresa,
                                         Estado)
from facilities.cadastros.servico import CadastroInvalido

bp = Blueprint('cadastros', __name__)

PERFIS_QUE_ESTRUTURAM = PERFIS_DE_GESTAO
PERFIS_QUE_CONSULTAM = PERFIS_DE_GESTAO + ('visualizador',)


def _perfil():
    return current_user._effective_role()


def _local_para_ler(cid):
    if _perfil() not in PERFIS_QUE_CONSULTAM:
        raise Forbidden('A estrutura das operações é cadastrada pela gestão.')
    local = db.get_or_404(Client, cid)
    if local.is_deleted:
        abort(404)
    require_client(local.id)
    return local


def _local_para_alterar(cid):
    local = _local_para_ler(cid)
    if _perfil() not in PERFIS_QUE_ESTRUTURAM:
        raise Forbidden('Seu perfil pode consultar, mas não alterar a estrutura.')
    return local


def _gravar(funcao, *args, sucesso=None, destino):
    """Roda a regra e deixa o recado (``flash``); erro de cadastro vira o
    recado em vermelho. Devolve o endereço de volta: a API das telas
    (``telas/cadastros.py``) devolve o recado e o endereço em JSON."""
    try:
        obj = funcao(*args)
        db.session.commit()
    except CadastroInvalido as erro:
        db.session.rollback()
        flash(str(erro), 'danger')
        return destino
    if sucesso:
        flash(sucesso(obj) if callable(sucesso) else sucesso, 'success')
    return destino


# ── Início dos cadastros ──────────────────────────────────────────────────

def exigir_consulta():
    if _perfil() not in PERFIS_QUE_CONSULTAM:
        raise Forbidden('Os cadastros são feitos pela gestão.')


def contexto_inicio():
    """O que a tela "Cadastros" mostra (React, ``/api/v1/cadastros/inicio``)."""
    exigir_consulta()
    from facilities import de_teste
    # "Ativos" não conta o desativado nem o cliente de teste (que fica fora
    # de toda contagem: ``facilities/de_teste.py``); o total cadastrado
    # continua nas chaves de sempre.
    fora = de_teste.clientes_de_teste_ids()
    ativos = Contratante.query.filter(Contratante.is_active.is_(True))
    if fora:
        ativos = ativos.filter(Contratante.id.notin_(fora))
    return dict(locais=clientes_visiveis(), e_admin=_perfil() == 'master',
                n_empresas=Empresa.query.count(), n_clientes=Contratante.query.count(),
                n_empresas_ativas=Empresa.query.filter_by(is_active=True).count(),
                n_clientes_ativos=ativos.count(),
                n_estados=Estado.query.filter_by(is_active=True).count())


# ── Empresas ──────────────────────────────────────────────────────────────


def contexto_empresas():
    return dict(empresas=Empresa.query.order_by(Empresa.is_active.desc(), Empresa.nome).all())


def acao_criar_empresa(dados):
    return _gravar(servico.salvar_empresa, None, dados, current_user,
                   sucesso=lambda e: f'Empresa {e.nome} cadastrada.',
                   destino=url_for('cadastros.empresas'))


def acao_editar_empresa(eid, dados):
    e = db.get_or_404(Empresa, eid)
    return _gravar(servico.salvar_empresa, e, dados, current_user,
                   sucesso='Empresa atualizada.', destino=url_for('cadastros.empresas'))


def acao_ativo_empresa(eid, dados):
    e = db.get_or_404(Empresa, eid)
    ativo = dados.get('ativo') == '1'
    return _gravar(servico.definir_ativo_simples, 'empresa', e, ativo, current_user,
                   sucesso='Empresa reativada.' if ativo else 'Empresa desativada.',
                   destino=url_for('cadastros.empresas'))


# ── Clientes (contratantes) ───────────────────────────────────────────────


def contexto_clientes():
    lista = (Contratante.query.order_by(Contratante.is_active.desc(), Contratante.nome).all())
    from facilities.rotas.models import TIPOS_OCORRENCIA_PUBLICA
    from facilities.chamados.models import CATEGORIAS, PRAZO_POR_PRIORIDADE, PRIORIDADES
    return dict(clientes=lista, categorias=CATEGORIAS,
                foto_de=servico.foto_de_conclusao_de, areas_de=servico.areas_do_cliente,
                empresas=Empresa.query.order_by(Empresa.nome).all(),
                gerentes=servico.gerentes_possiveis(),
                tipos_ocorrencia=TIPOS_OCORRENCIA_PUBLICA, prazos_de=servico.prazos_de,
                regua_de=servico.regua_de, prioridades=PRIORIDADES,
                regua_padrao={k: int(v.total_seconds() // 3600)
                              for k, v in PRAZO_POR_PRIORIDADE.items()})


def acao_criar_cliente(dados):
    return _gravar(servico.salvar_contratante, None, dados, current_user,
                   sucesso=lambda c: (f'Cliente {c.nome} cadastrado. Agora ligue as operações '
                                      'dele em Operações.'),
                   destino=url_for('cadastros.clientes'))


def acao_editar_cliente(cid, dados):
    c = db.get_or_404(Contratante, cid)
    return _gravar(servico.salvar_contratante, c, dados, current_user,
                   sucesso='Cliente atualizado.', destino=url_for('cadastros.clientes'))


def acao_ativo_cliente(cid, dados):
    c = db.get_or_404(Contratante, cid)
    ativo = dados.get('ativo') == '1'
    return _gravar(servico.definir_ativo_simples, 'contratante', c, ativo, current_user,
                   sucesso='Cliente reativado.' if ativo else 'Cliente desativado.',
                   destino=url_for('cadastros.clientes'))


# ── Contratos do cliente (Cliente › Contrato › Operação) ──────────────────
# Quem chama já passou pela porta do cliente (as rotas irmãs, só o
# administrador): aqui é só a regra e o recado.

def _contrato_ou_404(kid):
    return db.get_or_404(Contrato, id_do_caminho(kid))


def acao_criar_contrato(cid, dados):
    """Contrato novo dentro do cliente ``cid`` (``{nome}``)."""
    c = db.get_or_404(Contratante, id_do_caminho(cid))
    return _gravar(servico.salvar_contrato, None, dados, current_user, c,
                   sucesso=lambda k: f'Contrato "{k.nome}" criado em {c.nome}.',
                   destino=url_for('cadastros.clientes'))


def acao_editar_contrato(kid, dados):
    """Renomeia o contrato (``{nome}``)."""
    k = _contrato_ou_404(kid)
    return _gravar(servico.salvar_contrato, k, dados, current_user,
                   sucesso=lambda x: f'Contrato renomeado para "{x.nome}".',
                   destino=url_for('cadastros.clientes'))


def acao_ativo_contrato(kid, dados):
    """Ativa ou desativa o contrato (``{ativo}``). Com operação ativa, não
    desativa (a recusa diz quantas)."""
    k = _contrato_ou_404(kid)
    ativo = dados.get('ativo') == '1'
    return _gravar(servico.definir_ativo_simples, 'contrato', k, ativo, current_user,
                   sucesso='Contrato reativado.' if ativo else 'Contrato desativado.',
                   destino=url_for('cadastros.clientes'))


def _mover_para_o_contrato(operacao, bruto):
    """A operação passa para outro contrato DO MESMO cliente. O contrato que
    veio do formulário é texto de fora: só vale número que cabe na coluna."""
    if operacao.contratante_id is None:
        raise CadastroInvalido('Esta operação não tem cliente ligado: ligue o cliente em '
                               'Operações antes de escolher o contrato.')
    bruto = str(bruto if bruto is not None else '').strip()
    if not bruto.isdigit() or not 0 < int(bruto) <= ID_MAXIMO:
        raise CadastroInvalido('Escolha um contrato deste cliente.')
    destino = db.session.get(Contrato, int(bruto))
    if destino is None:
        raise CadastroInvalido('Escolha um contrato deste cliente.')
    return servico.mover_operacao(operacao, destino, current_user)


def acao_mover_operacao(oid, dados):
    """Passa a operação ``oid`` para outro contrato do cliente dela
    (``{contrato_id}``)."""
    operacao = db.get_or_404(Client, id_do_caminho(oid))
    if operacao.is_deleted:
        abort(404)
    return _gravar(_mover_para_o_contrato, operacao, dados.get('contrato_id'),
                   sucesso=lambda o: (f'{o.name} agora está no contrato '
                                      f'"{o.contrato.nome}".'),
                   destino=url_for('cadastros.clientes'))


# ── Estados ───────────────────────────────────────────────────────────────


def contexto_estados():
    return dict(estados=Estado.query.order_by(Estado.is_active.desc(), Estado.nome).all())


def acao_ativo_estado(eid, dados):
    e = db.get_or_404(Estado, eid)
    ativo = dados.get('ativo') == '1'
    return _gravar(servico.definir_estado_ativo, e, ativo, current_user,
                   sucesso=lambda x: f'{x.nome} {"ativado" if ativo else "desativado"}.',
                   destino=url_for('cadastros.estados'))


# ── Estrutura da operação ─────────────────────────────────────────────────


def contexto_local(cid, com_inativos):
    loc = _local_para_ler(cid)
    return dict(local=loc,
                setores=servico.arvore(loc, com_inativos=com_inativos),
                todos_setores=servico.arvore(loc, com_inativos=False),
                com_inativos=com_inativos,
                pode_alterar=_perfil() in PERFIS_QUE_ESTRUTURAM)


_SALVAR = {
    'setor': servico.salvar_setor,
    'ambiente': servico.salvar_ambiente,
    'equipamento': servico.salvar_equipamento,
    'ponto': servico.salvar_ponto,
}


def _destino_local(loc, dados):
    sufixo = '?inativos=1' if dados.get('inativos') == '1' else ''
    return url_for('cadastros.local', cid=loc.id) + sufixo


def acao_criar_item(cid, entidade, dados):
    loc = _local_para_alterar(cid)
    if entidade not in _SALVAR:
        abort(404)
    return _gravar(_SALVAR[entidade], loc, None, dados, current_user,
                   sucesso=lambda o: f'{ENTIDADES[entidade]} "{o.nome}" cadastrado.',
                   destino=_destino_local(loc, dados))


def acao_editar_item(cid, entidade, oid, dados):
    loc = _local_para_alterar(cid)
    if entidade not in _SALVAR:
        abort(404)
    try:
        obj = servico.item_do_local(entidade, oid, loc)
    except CadastroInvalido:
        abort(404)
    return _gravar(_SALVAR[entidade], loc, obj, dados, current_user,
                   sucesso=f'{ENTIDADES[entidade]} atualizado.',
                   destino=_destino_local(loc, dados))


def acao_ativo_item(cid, entidade, oid, dados):
    loc = _local_para_alterar(cid)
    if entidade not in _SALVAR:
        abort(404)
    try:
        obj = servico.item_do_local(entidade, oid, loc)
    except CadastroInvalido:
        abort(404)
    ativo = dados.get('ativo') == '1'
    msg = (f'{ENTIDADES[entidade]} reativado.' if ativo else
           f'{ENTIDADES[entidade]} desativado (com o que estava dentro dele).')
    return _gravar(servico.definir_ativo, entidade, obj, ativo, current_user,
                   sucesso=msg, destino=_destino_local(loc, dados))


def pontos_pedidos(args):
    """Os ``?ponto=<id>`` do endereço das etiquetas (vazio = todos)."""
    return {int(x) for x in args.getlist('ponto') if x.isdigit()}


def itens_das_etiquetas(loc, ids=()):
    """O que vai em cada etiqueta da operação (ou só dos pontos pedidos), na
    ordem de colar: a entrada primeiro, depois pelo número. É a MESMA lista
    para o PDF e para a prévia na tela (teste 360-2). ``onde`` é a linha
    "ambiente · setor" já pronta (sem o setor "Geral" e sem repetir o nome
    do ponto): os dois escrevem a mesma, nenhum monta a sua."""
    from facilities.cadastros.montagem import numeros_dos_pontos
    ids = set(ids or ())
    pontos = [p for s in servico.arvore(loc) for a in s.ambientes if a.is_active
              for p in a.pontos if p.is_active and (not ids or p.id in ids)]
    numeros = numeros_dos_pontos(loc.id)
    pontos.sort(key=lambda p: (not p.entrada_do_local, numeros.get(p.id, 0)))
    return [{'id': p.id, 'nome': p.nome, 'ambiente': p.ambiente.nome,
             'setor': p.ambiente.setor.nome,
             'onde': nomes.ambiente_e_setor(p.ambiente.nome, p.ambiente.setor.nome, p.nome),
             'codigo': p.codigo_qr, 'numero': numeros.get(p.id),
             'entrada': bool(p.entrada_do_local),
             'url': url_for('cadastros.qr', codigo=p.codigo_qr, _external=True)}
            for p in pontos]


@bp.get('/cadastros/locais/<int:cid>/etiquetas.pdf')
@login_required
def etiquetas(cid):
    """O PDF das etiquetas. ``?ponto=<id>`` = só esses pontos; ``?baixar=1``
    = o navegador SALVA o arquivo (anexo) em vez de tentar abrir — é o
    caminho que funciona em todo aparelho, também no aplicativo instalado e
    no celular sem leitor de PDF no navegador (teste 360-2)."""
    from facilities.cadastros.etiquetas import gerar
    loc = _local_para_ler(cid)
    itens = itens_das_etiquetas(loc, pontos_pedidos(request.args))
    if not itens:
        from facilities.telas.estreia import url_nova
        flash('Não há ponto ativo para imprimir. Cadastre os pontos nos ambientes.', 'warning')
        return redirect(url_nova('cadastros.local', cid=loc.id))
    from facilities.cadastros.montagem import logo_de
    cliente = loc.contratante
    pdf = gerar(loc.name, itens, cliente=cliente.nome if cliente else None,
                logo_cliente=logo_de(cliente),
                contrato=loc.contrato.nome if loc.contrato is not None else None)
    nome = (f'etiqueta-qr-{itens[0]["codigo"]}.pdf' if len(itens) == 1
            else f'etiquetas-qr-local-{loc.id}.pdf')
    return send_file(pdf, mimetype='application/pdf',
                     as_attachment=request.args.get('baixar') == '1', download_name=nome)


@bp.get('/cadastros/qr/ponto/<int:pid>/etiqueta.pdf')
@login_required
def etiqueta_do_ponto(pid):
    """A etiqueta de UM ponto, pelo número dele (achado do teste 360,
    26/12/2026: este endereço respondia 404 nos locais antigos).

    O endereço das etiquetas é um só — ``/cadastros/locais/<local>/
    etiquetas.pdf?ponto=<ponto>`` — e este leva a ele: o local sai do próprio
    ponto, então serve para ponto de local antigo e de local novo. Quem pode
    abrir é quem abre o endereço de sempre (a mesma regra de leitura do
    local); ponto que não existe responde 404."""
    from facilities.cadastros.models import PontoInspecao
    ponto = db.session.get(PontoInspecao, id_do_caminho(pid))
    if ponto is None:
        abort(404)
    loc = _local_para_ler(ponto.client_id)
    return redirect(url_for('cadastros.etiquetas', cid=loc.id, ponto=ponto.id))


# ── Trilha ────────────────────────────────────────────────────────────────


def contexto_trilha(entidade=None, cid=None):
    """O histórico do grupo (só o administrador, com o filtro por tipo) ou o
    de um local (``cid``: quem lê o local)."""
    loc = _local_para_ler(cid) if cid is not None else None
    if entidade not in ENTIDADES or loc is not None:
        entidade = None
    lista = servico.eventos(client_id=loc.id) if loc else servico.eventos(entidade=entidade)
    return dict(eventos=lista, local=loc, entidade=entidade, entidades=ENTIDADES, acoes=ACOES,
                diferencas=servico.diferencas)


# ── O endereço do QR ──────────────────────────────────────────────────────

@bp.get('/q/<codigo>')
def qr(codigo):
    """O endereço do QR.

    * Sem login (o público, Fase 4B): o formulário de ocorrência.
    * Quem executa (posto e supervisor): direto ao turno, já no ponto.
    * A gestão: o ponto e o que foi feito ali hoje (D57).
    * ``?publico=1`` (teste 360-2): a página pública, como o visitante vê,
      também para quem está logado — é o "Abrir link" dos cadastros. A
      página é a mesma que qualquer pessoa abre sem senha: nada novo aparece.
    """
    from flask_login import current_user as atual
    from facilities.campo.rotas import PERFIS_DO_CAMPO
    ponto = servico.ponto_pelo_codigo(codigo)
    if ponto is None:
        abort(404)
    if not atual.is_authenticated or _perfil() == 'cliente':
        # Sem login, e o cliente do portal também: o formulário público (o
        # cliente logado fica registrado como autor da ocorrência).
        from facilities.rotas.publico import pagina_publica
        return pagina_publica(ponto)
    if request.args.get('publico') == '1':
        from facilities.rotas.publico import pagina_publica
        return pagina_publica(ponto, da_equipe=True)
    require_client(ponto.client_id)
    if _perfil() in PERFIS_DO_CAMPO and ponto.is_active:
        from facilities.telas.estreia import url_nova
        return redirect(url_nova('rotas.turno', ponto=ponto.codigo_qr))
    # Embaixo do nome do ponto: cliente, contrato, operação, setor e ambiente,
    # do geral para o específico, sem repetir o que o nome do ponto já diz.
    return render_template('cadastros/ponto.html', ponto=ponto,
                           contexto=nomes.contexto_do_ponto(ponto, com_cliente=True),
                           **hoje_no_ponto(ponto))


# Como a ficha do ponto escreve a situação de cada parada (a régua única de
# ``rotas/dia_operacional.estado``), em vez do status interno cru.
SITUACAO_NA_FICHA = {'feita': 'Feita', 'nao_feita': 'Não feita', 'atrasada': 'Atrasada',
                     'pendente': 'Pendente'}


def hoje_no_ponto(ponto, agora=None):
    """O bloco "Hoje neste ponto" da ficha (D57), pela régua da casa.

    * As tarefas são as do DIA OPERACIONAL (``rotas/dia_operacional.filtro``):
      as dos turnos que começam hoje e as do turno que começou ontem e
      atravessou a meia-noite — à 00h30, o noturno em curso aparece.
    * "Hoje" é só o dia de hoje em Brasília: a parada cujo horário cai em
      outro dia (a das 02h do turno que começa hoje às 22h; a das 23h do
      turno de ontem) sai com o dia escrito (``tempo.dia_relativo``).
    * A situação é a de ``dia_operacional.estado`` (feita, não feita,
      atrasada, pendente), não o status interno.
    * As execuções de hoje saem do intervalo do dia na própria consulta: o
      corte antigo (as 20 mais recentes do ponto, filtradas depois) perdia
      as extras de um dia cheio."""
    from datetime import datetime, time, timedelta
    from facilities import tempo
    from facilities.rotas import dia_operacional
    from facilities.rotas.models import Execucao, TarefaDia
    agora = agora or datetime.utcnow()
    hoje = tempo.local(agora).date()
    tarefas = (TarefaDia.query.filter(TarefaDia.ponto_id == ponto.id,
                                      dia_operacional.filtro(agora))
               .order_by(TarefaDia.previsto_para).all())
    linhas = []
    for t in tarefas:
        dia = tempo.local(t.previsto_para).date()
        linhas.append({'tarefa': t,
                       'dia': '' if dia == hoje else tempo.dia_relativo(dia, hoje),
                       'situacao': SITUACAO_NA_FICHA[dia_operacional.estado(t, agora)]})
    inicio = tempo.para_utc(hoje, time(0, 0))
    feitas = (Execucao.query.filter(Execucao.ponto_id == ponto.id,
                                    Execucao.concluida_em >= inicio,
                                    Execucao.concluida_em < inicio + timedelta(days=1))
              .order_by(Execucao.concluida_em.desc()).all())
    return dict(tarefas=tarefas, linhas=linhas, feitas=feitas)
