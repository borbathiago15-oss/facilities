"""Telas da Fase 9B: o portal do cliente (``/cliente``) e a cobrança vista
pela equipe (``/cobrancas``).

O portal só abre para a conta de cliente (a porta em ``facilities/__init__``
segura o cliente aqui dentro e barra o resto). Cada rota confere o local
contra os locais do cliente: id de outro cliente dá 404, sem dizer se existe.

As telas (React, Fase 5: ``/novo/cliente/...``, ``/novo/cobrancas/...`` e
``/api/v1/...``) saem destas funções:
``contexto_*`` monta os dados da página; ``acao_*`` faz o envio (a regra, o
commit e o recado) e devolve o endereço de volta. As checagens de acesso
moram nelas. As fotos, os POP/FIT e o PDF/Excel continuam só aqui.
"""
import io
from datetime import datetime

from flask import Blueprint, abort, flash, request, send_file, url_for
from flask_login import current_user, login_required
from werkzeug.exceptions import Forbidden

from facilities.extensions import db
from facilities.core.acesso import allowed_client_ids_or_none, id_do_caminho, require_client
from facilities.portal import servico
from facilities.portal.models import ABERTA, FECHADA, RESPONDIDA, STATUS, Cobranca
from facilities.portal.servico import RegraDaCobranca

bp = Blueprint('portal', __name__, url_prefix='/cliente')

# Abrir cobrança: 30 por hora, contadas JUNTAS em todas as rotas que abrem
# (``shared_limit`` com o mesmo escopo).
LIMITE_DE_COBRANCAS = '30 per hour'
ESCOPO_DO_LIMITE_DE_COBRANCAS = 'portal-abrir-cobranca'
bp_interno = Blueprint('cobrancas', __name__, url_prefix='/cobrancas')


def _so_cliente():
    # O portal abre para a conta de cliente com o portal ligado — e para o
    # administrador que está vendo COMO o cliente (teste 360-2, só para ver:
    # ``core/ver_como.py``), mesmo com o portal ainda desligado para o login.
    from facilities.core import ver_como
    if not servico.e_cliente(current_user) or not (servico.liberado() or ver_como.estado()):
        raise Forbidden('O portal é do cliente.')


def _local(cid):
    loc = servico.local_do_cliente(current_user, cid)
    if loc is None:
        abort(404)
    return loc


def _recusa(erro, destino):
    db.session.rollback()
    flash(erro.mensagem, 'danger')
    return destino


def _periodo():
    from facilities.paineis.servico import ler_periodo
    return ler_periodo(request.args, maximo_dias=366)


# ── Portal do cliente ─────────────────────────────────────────────────────


def contexto_inicio():
    from facilities.chamados.models import STATUS_EM_ABERTO, Chamado
    from facilities.paineis.servico import FAIXAS, notas
    _so_cliente()
    locais = servico.locais_do_cliente(current_user)
    de, ate = _periodo()
    ids = [c.id for c in locais] or [-1]
    abertos = dict(db.session.query(Chamado.client_id, db.func.count(Chamado.id))
                   .filter(Chamado.client_id.in_(ids), Chamado.status.in_(STATUS_EM_ABERTO))
                   .group_by(Chamado.client_id).all())
    # Teste de estresse 2: o aviso do público pelo QR em aberto também é
    # coisa esperando a equipe — a linha do local dizia só "chamado(s)".
    from facilities.rotas.models import OCORRENCIAS_EM_ABERTO, OcorrenciaPublica
    avisos = dict(db.session.query(OcorrenciaPublica.client_id,
                                   db.func.count(OcorrenciaPublica.id))
                  .filter(OcorrenciaPublica.client_id.in_(ids),
                          OcorrenciaPublica.status.in_(OCORRENCIAS_EM_ABERTO))
                  .group_by(OcorrenciaPublica.client_id).all())
    cobrancas = [c for c in servico.cobrancas_do_cliente(current_user) if c.status != FECHADA]
    # Teste de estresse 3: quantos desses estão ATRASADOS agora, pela conta
    # única (``facilities.atrasos``) — a mesma regra do Painel da gestão, só
    # com o que o cliente já vê marcado como atrasado: os chamados e as
    # cobranças dele. O prazo interno do aviso pelo QR e a operação ao vivo
    # (as paradas da rota) continuam fora do portal.
    from facilities import atrasos
    agora = datetime.utcnow()
    atraso = atrasos.para(current_user, [c.id for c in locais], agora, atrasos.DO_CLIENTE)
    return dict(linhas=notas(locais, de, ate), de=de, ate=ate, faixas=FAIXAS, abertos=abertos,
                avisos=avisos, cobrancas=cobrancas, atraso=atraso, agora=agora)


def contexto_local(cid):
    from facilities.paineis.servico import FAIXAS, INDICADORES, nota_do_local
    _so_cliente()
    loc = _local(cid)
    de, ate = _periodo()
    chamados = servico.chamados_do_local(loc.id)
    return dict(local=loc, de=de, ate=ate, nota=nota_do_local(loc, de, ate), faixas=FAIXAS,
                indicadores=INDICADORES, chamados=chamados,
                fotos={ch.id: servico.fotos_do_chamado(ch) for ch in chamados},
                execucoes=servico.execucoes_do_local(loc.id),
                visitas=servico.visitas_do_local(loc.id),
                documentos=_documentos_do_local(loc.id),
                quem_fez=servico.quem_fez, agora=datetime.utcnow())


def _documentos_do_local(cid):
    """Os POP/FIT que a gestão marcou para o cliente ver (e só esses)."""
    from facilities.rotas.models import ChecklistDocumento, ChecklistModelo
    return (ChecklistDocumento.query.join(ChecklistModelo)
            .filter(ChecklistModelo.client_id == cid, ChecklistModelo.is_active.is_(True),
                    ChecklistDocumento.is_active.is_(True),
                    ChecklistDocumento.visivel_cliente.is_(True))
            .order_by(ChecklistModelo.nome, ChecklistDocumento.id).all())


@bp.get('/documentos/<int:did>')
@login_required
def documento(did):
    from facilities.rotas.models import ChecklistDocumento
    from facilities.rotas.telas import enviar_documento
    _so_cliente()
    doc = db.session.get(ChecklistDocumento, did)
    if doc is None or doc.modelo.client_id is None or doc not in _documentos_do_local(
            _local(doc.modelo.client_id).id):
        abort(404)
    return enviar_documento(doc)


def contexto_chamado(chamado_id):
    from facilities.chamados.models import Chamado
    _so_cliente()
    ch = db.session.get(Chamado, chamado_id)
    if ch is None:
        abort(404)
    loc = _local(ch.client_id)
    return dict(ch=ch, local=loc, fotos=servico.fotos_do_chamado(ch), agora=datetime.utcnow())


def _imagem(storage_key, mime):
    from facilities.core.anexos import storage
    if not (mime or '').startswith('image/'):
        abort(404)
    try:
        dados = storage().load(storage_key)
    except Exception:
        abort(404)
    return send_file(io.BytesIO(dados), mimetype=mime)


@bp.get('/fotos/aviso/<int:oid>')
@login_required
def foto_aviso(oid):
    """A foto que veio com o aviso pelo QR, para o cliente daquela operação —
    a mesma porta da foto do chamado. A equipe continua na rota dela
    (``publico.foto_da_ocorrencia``)."""
    from facilities.rotas.models import OcorrenciaPublica
    _so_cliente()
    o = db.session.get(OcorrenciaPublica, id_do_caminho(oid))
    if o is None:
        abort(404)
    _local(o.client_id)
    if not o.foto_key:
        abort(404)
    return _imagem(o.foto_key, o.foto_mime or 'image/jpeg')


@bp.get('/fotos/chamado/<int:anexo_id>')
@login_required
def foto_chamado(anexo_id):
    from facilities.chamados.models import ChamadoAnexo
    _so_cliente()
    a = db.session.get(ChamadoAnexo, anexo_id)
    if a is None:
        abort(404)
    _local(a.chamado.client_id)
    return _imagem(a.storage_key, a.mime)


@bp.get('/fotos/checklist/<int:fid>')
@login_required
def foto_checklist(fid):
    from facilities.rotas.models import ExecucaoFoto
    _so_cliente()
    f = db.session.get(ExecucaoFoto, fid)
    if f is None:
        abort(404)
    _local(f.execucao.client_id)
    return _imagem(f.storage_key, f.mime or 'image/jpeg')


@bp.get('/fotos/visita/<int:vfid>')
@login_required
def foto_visita(vfid):
    from facilities.visitas.models import FEITA, VisitaFoto
    _so_cliente()
    f = db.session.get(VisitaFoto, vfid)
    if f is None or f.visita.status != FEITA:
        abort(404)
    _local(f.visita.client_id)
    return _imagem(f.storage_key, f.mime or 'image/jpeg')


def contexto_relatorios():
    from facilities.relatorios.cliente import liberados, nome_do_mes
    _so_cliente()
    locais = servico.locais_do_cliente(current_user)
    return dict(relatorios=liberados([c.id for c in locais]), nome_do_mes=nome_do_mes)


def _relatorio_liberado(cid, mes):
    from facilities.relatorios.cliente import mes_de, relatorio_do_mes
    loc = _local(cid)
    primeiro = mes_de(mes)
    registro = relatorio_do_mes(loc.id, primeiro)
    if registro is None or registro.liberado_em is None:
        abort(404)
    return loc, primeiro


def contexto_relatorio(cid, mes):
    from facilities.relatorios.telas import montar, recado_do, url_da_foto
    _so_cliente()
    loc, primeiro = _relatorio_liberado(cid, mes)
    d, registro, _todas, fotos, _auto = montar(loc, primeiro, liberado=True)
    return dict(d=d, registro=registro, fotos=fotos, recado=recado_do(registro, liberado=True),
                url_da_foto=url_da_foto, portal=True, mes=primeiro.strftime('%Y-%m'))


@bp.get('/relatorios/<int:cid>/<mes>/arquivo.<formato>')
@login_required
def relatorio_arquivo(cid, mes, formato):
    from facilities.relatorios.telas import arquivo
    _so_cliente()
    loc, primeiro = _relatorio_liberado(cid, mes)
    return arquivo(loc, primeiro, formato, so_liberado=True)


def _avisos_do_qr(client_ids, args):
    """A aba "Avisos pelo QR" (decisão do dono, 27/10/2026): o que o público
    reclamou pelo QR, com a situação. Não é cobrança: não tem prazo do
    cliente e quem encerra é a equipe."""
    from facilities.rotas import ocorrencias
    from facilities.rotas.models import SITUACOES_OCORRENCIA
    situacao = args.get('situacao') or ''
    if situacao not in SITUACOES_OCORRENCIA:
        situacao = ''
    return {'avisos': ocorrencias.do_periodo(client_ids, situacao or None),
            'situacao': situacao, 'situacoes': SITUACOES_OCORRENCIA,
            'atrasada': ocorrencias.atrasada}


def contexto_cobrancas(args):
    """As duas abas: ``aba=qr`` (os avisos pelo QR) ou a das cobranças."""
    _so_cliente()
    locais = servico.locais_do_cliente(current_user)
    if args.get('aba') == 'qr':
        return dict(aba='qr', locais=locais, **_avisos_do_qr([c.id for c in locais], args))
    return dict(aba='cobrancas', cobrancas=servico.cobrancas_do_cliente(current_user),
                locais=servico.locais_do_cliente(current_user),
                minimo=servico.prazo_minimo(), status=STATUS,
                local_escolhido=args.get('local', type=int), agora=datetime.utcnow())


def acao_abrir_cobranca(dados):
    _so_cliente()
    try:
        cob = servico.abrir(current_user, dados)
        db.session.commit()
    except RegraDaCobranca as erro:
        return _recusa(erro, url_for('portal.cobrancas'))
    if getattr(cob, 'sem_destinatario', False):
        # Ninguém da equipe está ligado à operação para receber: a tela não
        # diz "enviada à coordenação" (não foi). Os administradores foram
        # alertados (``servico.alertar_administradores``).
        flash(f'Cobrança {cob.numero} registrada. Ainda não há uma pessoa da equipe ligada a '
              'esta operação para responder: a administração da Trino foi avisada e vai '
              'acionar a equipe responsável.', 'warning')
    else:
        flash(f'Cobrança {cob.numero} enviada à coordenação da operação.', 'success')
    return url_for('portal.cobranca', cobid=cob.id)


def _cobranca_do_cliente(cobid):
    cob = db.session.get(Cobranca, cobid)
    if cob is None:
        abort(404)
    _local(cob.client_id)
    return cob


def contexto_cobranca(cobid):
    _so_cliente()
    cob = _cobranca_do_cliente(cobid)
    return dict(cob=cob, autor=servico.autor_para_o_cliente, minimo=servico.prazo_minimo(),
                respondida=cob.status == RESPONDIDA, agora=datetime.utcnow())


def acao_na_cobranca(cobid, acao, dados):
    """Confirmar ou reabrir (o nome ``acao_cobranca`` vem da rota antiga)."""
    _so_cliente()
    cob = _cobranca_do_cliente(cobid)
    destino = url_for('portal.cobranca', cobid=cob.id)
    passos = {'confirmar': (servico.confirmar, 'Obrigado! Cobrança encerrada.'),
              'reabrir': (servico.reabrir, 'Cobrança reaberta. A coordenação da operação foi '
                                           'avisada.')}
    if acao not in passos:
        abort(404)
    fazer, ok = passos[acao]
    try:
        cob = fazer(current_user, cob, dados)
        db.session.commit()
    except RegraDaCobranca as erro:
        return _recusa(erro, destino)
    if acao == 'reabrir' and getattr(cob, 'sem_destinatario', False):
        flash('Cobrança reaberta e registrada. Ainda não há uma pessoa da equipe ligada a '
              'esta operação para responder: a administração da Trino foi avisada e vai '
              'acionar a equipe responsável.', 'warning')
    else:
        flash(ok, 'success')
    return destino


# ── A cobrança vista pela equipe ──────────────────────────────────────────

def _ve_cobrancas():
    if not current_user.can_view('chamados'):
        raise Forbidden('Sem acesso às cobranças.')


def contexto_lista(args):
    _ve_cobrancas()
    ids = allowed_client_ids_or_none()
    if args.get('aba') == 'qr':
        from facilities.core.acesso import clientes_visiveis
        locais = ids if ids is not None else [c.id for c in clientes_visiveis()]
        return dict(aba='qr', **_avisos_do_qr(locais, args))
    q = Cobranca.query
    if ids is not None:
        q = q.filter(Cobranca.client_id.in_(ids or [-1]))
    status = args.get('status') or ''
    if status in STATUS:
        q = q.filter(Cobranca.status == status)
    itens = q.order_by(Cobranca.status != ABERTA, Cobranca.prazo).limit(300).all()
    return dict(aba='cobrancas', itens=itens, status=status if status in STATUS else '',
                rotulos=STATUS, agora=datetime.utcnow(),
                # A lista vazia diz por quê (filtro, carteira, portal desligado…).
                vazio=(None if itens else servico.lista_vazia_da_equipe(
                    status if status in STATUS else '', STATUS, ids)))


def _cobranca_interna(cobid):
    cob = db.get_or_404(Cobranca, cobid)
    require_client(cob.client_id)
    return cob


def contexto_ver(cobid):
    _ve_cobrancas()
    cob = _cobranca_interna(cobid)
    return dict(cob=cob, pode_responder=servico.pode_responder(current_user, cob)
                and cob.status == ABERTA, agora=datetime.utcnow())


def acao_responder(cobid, dados):
    _ve_cobrancas()
    cob = _cobranca_interna(cobid)
    destino = url_for('cobrancas.ver', cobid=cob.id)
    try:
        servico.responder(current_user, cob, dados)
        db.session.commit()
    except RegraDaCobranca as erro:
        return _recusa(erro, destino)
    flash('Resposta enviada. O cliente confirma ou reabre pelo portal.', 'success')
    return destino
