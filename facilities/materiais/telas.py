"""Telas de materiais: catálogo, estoque, custo e pedidos no site; consumo e
pedido de insumo no aplicativo (``/app/materiais``)."""
import io
from datetime import date, datetime, timedelta

from flask import (Blueprint, abort, flash, send_file, url_for)
from flask_login import current_user, login_required
from werkzeug.exceptions import Forbidden

from facilities import tempo
from facilities.extensions import db
from facilities.core.acesso import (allowed_client_ids_or_none, clientes_visiveis, id_do_caminho,
                                    require_client)
from facilities.core.models import Client
from facilities.materiais import servico
from facilities.materiais.models import (CONSUMO, TIPOS_MOVIMENTO, Material, MovimentoEstoque,
                                         PedidoInsumo, fmt_qtd)
from facilities.materiais.servico import RegraDoMaterial

bp = Blueprint('materiais', __name__)


def _so_quem_ve_custo():
    if not servico.ve_custo(current_user):
        raise Forbidden('Estoque e custo ficam com a supervisão, a gestão e a diretoria.')


def _so_gestao():
    if not current_user.e_gestao():
        raise Forbidden('O catálogo e o estoque são cuidados pela gestão.')


def _local(cid):
    loc = db.get_or_404(Client, id_do_caminho(cid))
    if loc.is_deleted:
        abort(404)
    require_client(loc.id)
    return loc


def _recusa(erro, destino):
    """A recusa da regra numa ação do site: desfaz, deixa o recado e devolve
    o endereço de volta (a tela o recebe pela API)."""
    db.session.rollback()
    flash(erro.mensagem, 'danger')
    return destino


def _periodo(args):
    """O período do custo. Sem nada, o mês corrente até hoje. Data que não é
    data, ou começo depois do fim, é RECUSADA com o motivo
    (``tempo.DataInvalida`` → 400) — não vira "hoje" nem é invertida em
    silêncio (testes novos, 27/12/2026: quem pedia 31/02 recebia o mês de
    hoje sem aviso)."""
    hoje = tempo.hoje()
    de = tempo.ler_dia(args.get('de'), 'A data inicial do custo', vazio=hoje.replace(day=1))
    ate = tempo.ler_dia(args.get('ate'), 'A data final do custo', vazio=hoje)
    return tempo.exigir_periodo(de, ate, 'A data inicial do custo', 'a data final')


# As telas (React, Fase 4b: ``/novo/materiais/...`` e
# ``/api/v1/materiais/...``) saem destas funções: ``contexto_*`` monta os
# dados da página; ``acao_*`` faz o envio (a regra, o commit e o recado) e
# devolve o endereço de volta. As checagens de acesso moram nelas.

# ── Catálogo ──────────────────────────────────────────────────────────────


def contexto_catalogo():
    _so_quem_ve_custo()
    return dict(materiais=Material.query.order_by(Material.is_active.desc(),
                                                  Material.nome).all(),
                locais=clientes_visiveis(), pode_montar=current_user.e_gestao())


def acao_criar_material(dados):
    _so_gestao()
    try:
        m = servico.salvar_material(None, dados)
        db.session.commit()
    except RegraDoMaterial as erro:
        return _recusa(erro, url_for('materiais.catalogo'))
    flash(f'Material "{m.nome}" cadastrado.', 'success')
    return url_for('materiais.catalogo')


def acao_editar_material(mid, dados):
    _so_gestao()
    m = db.get_or_404(Material, mid)
    if dados.get('ativo') in ('0', '1'):
        m.is_active = dados.get('ativo') == '1'
        db.session.commit()
        flash('Material reativado.' if m.is_active else
              'Material desativado: some das listas (o histórico fica).', 'success')
        return url_for('materiais.catalogo')
    try:
        servico.salvar_material(m, dados)
        db.session.commit()
    except RegraDoMaterial as erro:
        return _recusa(erro, url_for('materiais.catalogo'))
    flash('Material atualizado. O preço novo vale para os próximos lançamentos.', 'success')
    return url_for('materiais.catalogo')


# ── Estoque do local ──────────────────────────────────────────────────────


def contexto_local(cid):
    from facilities.rotas.models import Rota
    _so_quem_ve_custo()
    loc = _local(cid)
    saldos = servico.saldos(loc.id)
    minimos = servico.minimos(loc.id)
    materiais = Material.query.filter_by(is_active=True).order_by(Material.nome).all()
    # O saldo lista o que já teve movimento e o que tem mínimo definido (nunca
    # lançado = saldo zero: pede reposição).
    com_saldo = [m for m in Material.query.order_by(Material.nome)
                 if m.id in saldos or (m.is_active and m.id in minimos)]
    for m in com_saldo:
        saldos.setdefault(m.id, servico.Decimal('0.000'))
    # O alerta é só do material ativo: o desativado saiu das listas.
    niveis = {}
    for m in com_saldo:
        if not m.is_active:
            continue
        minimo = minimos.get(m.id)
        alerta = servico.alerta_do_saldo(saldos[m.id], minimo)
        niveis[m.id] = {
            'minimo': minimo, 'alerta': alerta,
            'sugerida': servico.sugestao_de_reposicao(saldos[m.id], minimo) if alerta else None}
    return dict(
        local=loc, materiais=materiais, saldos=saldos, com_saldo=com_saldo, niveis=niveis,
        pedidos_abertos=servico.pedidos_abertos_por_material(loc.id),
        movimentos=MovimentoEstoque.query.filter_by(client_id=loc.id)
        .order_by(MovimentoEstoque.criado_em.desc()).limit(50).all(),
        rotas=Rota.query.filter_by(client_id=loc.id, is_active=True).order_by(Rota.nome).all(),
        tipos=TIPOS_MOVIMENTO, pode_montar=current_user.e_gestao(),
        gestor_do_contrato=servico.e_gestor_do_contrato(current_user, loc.id))


def acao_movimento(cid, dados):
    loc = _local(cid)
    destino = url_for('materiais.local', cid=loc.id)
    tipo = dados.get('tipo')
    if tipo not in TIPOS_MOVIMENTO or tipo == CONSUMO:
        flash('Escolha entrada, saída ou ajuste.', 'danger')
        return destino
    try:
        mov = servico.movimentar(current_user, loc, dados, tipo)
        db.session.commit()
    except RegraDoMaterial as erro:
        return _recusa(erro, destino)
    flash(f'{mov.tipo_rotulo}: {fmt_qtd(abs(mov.quantidade))} {mov.material.unidade} de '
          f'{mov.material.nome}. Saldo agora: '
          f'{fmt_qtd(servico.saldo(loc.id, mov.material_id))} {mov.material.unidade}.',
          'success')
    return destino


def acao_minimo(cid, dados):
    """A gestão define (ou tira) o mínimo de um material na operação."""
    loc = _local(cid)
    _so_gestao()
    destino = url_for('materiais.local', cid=loc.id)
    try:
        mat, minimo = servico.definir_minimo(current_user, loc, dados)
        db.session.commit()
    except RegraDoMaterial as erro:
        return _recusa(erro, destino)
    if minimo is None:
        flash(f'{mat.nome}: sem mínimo nesta operação. O aviso sai quando o saldo zerar.',
              'success')
    else:
        flash(f'{mat.nome}: mínimo de {fmt_qtd(minimo)} {mat.unidade} nesta operação.',
              'success')
    return destino


def acao_reposicao(cid, dados):
    """O pedido de reposição feito na tela de estoque, do alerta."""
    loc = _local(cid)
    _so_gestao()
    destino = url_for('materiais.local', cid=loc.id)
    try:
        p = servico.pedir_reposicao(current_user, loc, dados)
        db.session.commit()
    except RegraDoMaterial as erro:
        return _recusa(erro, destino)
    flash(*servico.recado_do_pedido(p))
    return destino


def acao_consumo(cid, dados):
    """O consumo lançado no site (o "Material usado" do chamado). A tela do
    chamado (React, Fase 4a) chama esta função por
    ``/api/v1/materiais/...``."""
    loc = _local(cid)
    ch_id = servico._id(dados, 'chamado_id')
    destino = (url_for('chamados.ver', chamado_id=ch_id) if dados.get('voltar') == 'chamado'
               and ch_id else url_for('materiais.local', cid=loc.id)
               if servico.ve_custo(current_user) else url_for('materiais.app'))
    try:
        mov = servico.consumir(current_user, loc, dados)
        db.session.commit()
    except RegraDoMaterial as erro:
        return _recusa(erro, destino)
    flash(f'Consumo registrado: {fmt_qtd(abs(mov.quantidade))} {mov.material.unidade} de '
          f'{mov.material.nome}.', 'success')
    return destino


def contexto_mes(cid, args):
    _so_quem_ve_custo()
    loc = _local(cid)
    hoje = tempo.hoje()
    # Mês que não é mês é recusado com o motivo (não vira o mês de hoje).
    primeiro = tempo.ler_mes(args.get('m'), 'O mês do consumo', vazio=hoje.replace(day=1))
    ultimo = (primeiro + timedelta(days=32)).replace(day=1) - timedelta(days=1)
    linhas = servico.consumo_do_mes(loc.id, primeiro, ultimo)
    return dict(local=loc, primeiro=primeiro, hoje=hoje, linhas=linhas,
                total=sum((x['valor'] for x in linhas if x['valor'] is not None),
                          servico.Decimal('0.00')),
                # Os materiais com lançamento sem valor (nenhum, ou parte).
                sem_preco=[x for x in linhas if x['valor'] is None or x.get('sem_preco')],
                lancamentos=sum(x['vezes'] for x in linhas),
                lancamentos_sem_preco=sum(x.get('sem_preco') or 0 for x in linhas),
                anterior=(primeiro - timedelta(days=1)).strftime('%Y-%m'),
                seguinte=(ultimo + timedelta(days=1)).strftime('%Y-%m'))


def contexto_custo(args):
    _so_quem_ve_custo()
    de, ate = _periodo(args)
    return dict(de=de, ate=ate, r=servico.custo(allowed_client_ids_or_none(), de, ate))


# ── Pedidos de insumo ─────────────────────────────────────────────────────


def contexto_pedidos():
    _so_quem_ve_custo()
    ids = allowed_client_ids_or_none()
    q = PedidoInsumo.query
    if ids is not None:
        q = q.filter(PedidoInsumo.client_id.in_(ids or [-1]))
    lista = q.order_by(PedidoInsumo.status, PedidoInsumo.criado_em.desc()).limit(200).all()
    return dict(pedidos=lista, agora=datetime.utcnow(),
                gestor_de={p.client_id: servico.e_gestor_do_contrato(current_user, p.client_id)
                           for p in lista},
                # Quem responde o pedido de cada operação (os nomes da gestão).
                gestao_de={cid: servico.gestao_da_operacao(cid)
                           for cid in {p.client_id for p in lista}})


def acao_visto(pid):
    p = db.get_or_404(PedidoInsumo, pid)
    require_client(p.client_id)
    try:
        servico.marcar_visto(current_user, p)
        db.session.commit()
    except RegraDoMaterial as erro:
        return _recusa(erro, url_for('materiais.pedidos'))
    flash('Pedido marcado como visto. A compra segue no sistema de compras.', 'success')
    return url_for('materiais.pedidos')


@bp.get('/materiais/pedidos/<int:pid>/foto')
@login_required
def foto(pid):
    from facilities.core.anexos import storage
    p = db.get_or_404(PedidoInsumo, pid)
    require_client(p.client_id)
    if not (servico.ve_custo(current_user) or p.user_id == current_user.id) or not p.foto_key:
        abort(404)
    try:
        dados = storage().load(p.foto_key)
    except Exception:
        abort(404)
    return send_file(io.BytesIO(dados), mimetype=p.foto_mime or 'image/jpeg')


# ── Aplicativo ────────────────────────────────────────────────────────────

def _pode_usar_app():
    if current_user._effective_role() not in servico.PERFIS_QUE_CONSOMEM:
        raise Forbidden('Seu perfil não lança material.')


# As telas (React, Fase 1d: ``/novo/app/materiais`` e
# ``/api/v1/campo/materiais...``) saem destas funções: ``contexto_app``
# monta a página; ``acao_app_*`` faz o envio (o mesmo recado do aplicativo,
# com o nome do local) e devolve o endereço de volta.


def contexto_app():
    from facilities.chamados.models import STATUS_EM_ABERTO, Chamado
    from facilities.rotas.models import Rota
    _pode_usar_app()
    locais = clientes_visiveis()
    ids = [c.id for c in locais] or [-1]
    return dict(
        locais=locais,
        materiais=Material.query.filter_by(is_active=True).order_by(Material.nome).all(),
        chamados=Chamado.query.filter(Chamado.client_id.in_(ids),
                                      Chamado.status.in_(STATUS_EM_ABERTO))
        .order_by(Chamado.aberto_em.desc()).limit(100).all(),
        rotas=Rota.query.filter(Rota.client_id.in_(ids), Rota.is_active.is_(True))
        .order_by(Rota.nome).all(),
        meus=PedidoInsumo.query.filter_by(user_id=current_user.id)
        .order_by(PedidoInsumo.criado_em.desc()).limit(10).all())


def acao_app_consumo(dados):
    _pode_usar_app()
    loc = _local(servico._id(dados, 'client_id') or -1)
    try:
        mov = servico.consumir(current_user, loc, dados)
        db.session.commit()
    except RegraDoMaterial as erro:
        return _recusa(erro, url_for('materiais.app'))
    flash(f'Consumo registrado: {fmt_qtd(abs(mov.quantidade))} {mov.material.unidade} de '
          f'{mov.material.nome} ({loc.name}).', 'success')
    return url_for('materiais.app')


def acao_app_pedido(dados, arquivos):
    _pode_usar_app()
    loc = _local(servico._id(dados, 'client_id') or -1)
    arq = arquivos.get('foto')
    try:
        p = servico.pedir(current_user, loc, dados, arq if arq and arq.filename else None)
        db.session.commit()
    except RegraDoMaterial as erro:
        return _recusa(erro, url_for('materiais.app'))
    # O recado diz a verdade sobre quem recebeu: "enviado à gestão" só quando
    # alguém foi avisado; sem gestão ativa, diz isso e o que fazer.
    texto, categoria = servico.recado_do_pedido(p)
    if getattr(p, 'foto_nao_guardada', False):
        texto += (' A foto não foi guardada (o armazenamento de arquivos não respondeu): '
                  'se ela for importante, peça de novo com a foto.')
        categoria = 'warning'
    flash(texto, categoria)
    return url_for('materiais.app')
