"""Painel único de demandas (D55, Fase 5): tudo que espera alguém, numa fila
só — chamados (inclusive os preventivos) e os avisos do público pelo QR.
Desde a Fase 6, também as visitas de supervisão em aberto; desde a Fase 7,
os pedidos de insumo; desde a Fase 9B, as cobranças do cliente que esperam a
coordenação (o prazo é a data que o cliente escolheu).

A fila segue a carteira de quem olha e põe primeiro o que está atrasado.
"""
from datetime import datetime, timedelta

from flask import Blueprint
from flask_login import current_user
from werkzeug.exceptions import Forbidden

from facilities import tempo
from facilities.core.acesso import allowed_client_ids_or_none, clientes_visiveis

bp = Blueprint('demandas', __name__, url_prefix='/demandas')

TIPOS = {'chamado': 'Chamado', 'preventiva': 'Preventiva', 'publico': 'Aviso do público',
         'visita': 'Visita de supervisão', 'insumo': 'Pedido de insumo',
         'cobranca': 'Cobrança do cliente'}
SITUACOES = {'atrasada': 'Atrasada', 'hoje': 'Vence hoje', 'no_prazo': 'No prazo',
             'parada': 'Aguardando (prazo parado)', 'sem_prazo': 'Sem prazo'}
ORDEM = {'atrasada': 0, 'hoje': 1, 'no_prazo': 2, 'parada': 3, 'sem_prazo': 4}


def _situacao(prazo, agora, parada=False):
    if parada:
        return 'parada'
    if prazo is None:
        return 'sem_prazo'
    if agora > prazo:
        return 'atrasada'
    if tempo.local(prazo).date() == tempo.local(agora).date():
        return 'hoje'
    return 'no_prazo'


def demandas(client_ids, agora=None, com_visitas=True, com_pedidos=True, acompanha_rotas=True):
    from facilities.chamados.models import (AGUARDANDO, ORIGEM_PREVENTIVA, STATUS_EM_ABERTO,
                                            Chamado)
    from facilities.rotas.models import SITUACOES_OCORRENCIA
    from facilities.rotas.ocorrencias import abertas, historico
    agora = agora or datetime.utcnow()
    q = Chamado.query.filter(Chamado.status.in_(STATUS_EM_ABERTO))
    if client_ids is not None:
        q = q.filter(Chamado.client_id.in_(client_ids or [-1]))
    itens = []
    for ch in q.all():
        itens.append({
            'tipo': 'preventiva' if ch.origem == ORIGEM_PREVENTIVA else 'chamado',
            'titulo': ch.titulo, 'numero': ch.numero, 'local': ch.contrato.name,
            'client_id': ch.client_id,
            'responsavel': ch.responsavel.name if ch.responsavel else '',
            'prazo': ch.prazo, 'estado': ch.status_rotulo,
            'situacao': _situacao(ch.prazo, agora, ch.status == AGUARDANDO),
            'link': f'/chamados/{ch.id}'})
    ids = client_ids if client_ids is not None else [c.id for c in clientes_visiveis()]
    for oc in abertas(ids):
        itens.append({
            'tipo': 'publico', 'titulo': f'{oc.titulo} · '
                                         f'{oc.ponto.ambiente.nome} · {oc.ponto.nome}',
            'numero': '', 'local': oc.ponto.ambiente.setor.local.name,
            'client_id': oc.client_id,
            'responsavel': (oc.quem_atendeu.name if oc.quem_atendeu else
                            oc.responsavel.name if oc.responsavel else ''),
            'prazo': oc.prazo, 'estado': SITUACOES_OCORRENCIA[oc.status],
            'situacao': _situacao(oc.prazo, agora),
            # Teste 360-2: o andamento do aviso (recebido → em atendimento),
            # para a fila mostrar há quanto tempo espera e quem pegou.
            'historico': historico(oc),
            # Quem não acompanha as rotas (encarregado, técnico) atende o
            # aviso no aplicativo; a tela "Hoje" do local é da gestão.
            'link': f'/rotas/locais/{oc.client_id}/dia' if acompanha_rotas else '/app/'})
    # Fase 6: as visitas de supervisão ainda não feitas.
    from facilities.visitas import servico as visitas
    for v in (visitas.abertas(ids) if com_visitas else []):
        p = visitas.prazo(v)
        itens.append({
            'tipo': 'visita', 'titulo': v.programada.nome, 'numero': '',
            'local': v.local.name, 'client_id': v.client_id,
            'responsavel': v.supervisor.name if v.supervisor else '',
            'prazo': p, 'estado': v.situacao_rotulo, 'situacao': _situacao(p, agora),
            'link': f'/app/visitas/{v.id}'})
    # Fase 7: os pedidos de insumo que o gestor ainda não viu.
    from facilities.materiais import servico as materiais
    for p in (materiais.pedidos_abertos(ids) if com_pedidos else []):
        itens.append({
            'tipo': 'insumo', 'titulo': p.resumo, 'numero': '', 'local': p.local.name,
            'client_id': p.client_id, 'responsavel': p.pessoa.name, 'prazo': p.prazo,
            'estado': p.situacao_rotulo, 'situacao': _situacao(p.prazo, agora),
            'link': '/materiais/pedidos'})
    # Fase 9B: as cobranças do cliente esperando a coordenação.
    from facilities.portal import servico as portal
    for cob in portal.em_aberto(ids):
        itens.append({
            'tipo': 'cobranca', 'titulo': cob.titulo, 'numero': cob.numero,
            'local': cob.local.name, 'client_id': cob.client_id, 'responsavel': '',
            'prazo': cob.prazo, 'estado': cob.status_rotulo,
            'situacao': _situacao(cob.prazo, agora), 'link': f'/cobrancas/{cob.id}'})
    longe = agora + timedelta(days=3650)
    itens.sort(key=lambda i: (ORDEM[i['situacao']], i['prazo'] or longe))
    return itens


def exigir_acesso():
    if not current_user.can_view('chamados'):
        raise Forbidden('Sem acesso às demandas.')


def contexto_painel(args):
    """Os dados do painel — a tela (React, Fase 4a: ``/novo/demandas/`` e
    ``/api/v1/demandas/``) sai daqui."""
    exigir_acesso()
    locais = clientes_visiveis()
    ids = allowed_client_ids_or_none()
    cid = args.get('local', type=int)
    if cid and cid in {c.id for c in locais}:
        ids = [cid]
    from facilities.visitas.servico import PERFIS_QUE_VISITAM
    from facilities.materiais.servico import ve_custo
    from facilities.rotas.telas import _pode_acompanhar
    papel = current_user._effective_role()
    itens = demandas(ids, com_visitas=papel in PERFIS_QUE_VISITAM + ('visualizador',),
                     com_pedidos=ve_custo(current_user), acompanha_rotas=_pode_acompanhar())
    tipo = args.get('tipo') or ''
    situacao = args.get('situacao') or ''
    if tipo in TIPOS:
        itens = [i for i in itens if i['tipo'] == tipo]
    # Os cartões contam com o mesmo local e o mesmo tipo da lista; só a
    # situação fica de fora (cada cartão é uma situação).
    contagem = {s: sum(1 for i in itens if i['situacao'] == s) for s in SITUACOES}
    if situacao in SITUACOES:
        itens = [i for i in itens if i['situacao'] == situacao]
    return dict(itens=itens, locais=locais, cid=cid, tipo=tipo, situacao=situacao,
                tipos=TIPOS, situacoes=SITUACOES, contagem=contagem,
                saneamento=_saneamento(_locais_do_saneamento(locais, cid)))


# ── Saneamento dos avisos antigos do QR (teste de estresse 2) ─────────────

def _locais_do_saneamento(locais, cid):
    """Onde a ação em massa age: o local do filtro; sem filtro, todos os da
    carteira de quem olha."""
    return [cid] if cid and cid in {c.id for c in locais} else [c.id for c in locais]


def _saneamento(ids):
    """O bloco de saneamento da tela: quantos avisos do QR estão sem prazo e
    sem responsável (e quantos legados há para reabrir). ``None`` para quem
    não faz o saneamento."""
    from facilities.rotas import saneamento
    if not saneamento.pode_sanear(current_user):
        return None
    return saneamento.resumo(ids)


def acao_sanear(dados):
    """A ação em massa das Demandas sobre os avisos do QR sem prazo e sem
    responsável, no local do filtro (ou em todos os da carteira):

    * ``acao=prazo`` — dá responsável e o prazo do saneamento (``dias``);
    * ``acao=legado`` — marca como legado os de mais de 7 dias;
    * ``acao=reabrir`` — devolve os legados à fila.

    Nada é apagado. Devolve o endereço de volta (o recado vai pelo flash)."""
    from flask import flash
    from facilities.extensions import db
    from facilities.rotas import saneamento
    exigir_acesso()
    if not saneamento.pode_sanear(current_user):
        raise Forbidden('O saneamento dos avisos é feito pelo supervisor ou pela gestão.')
    locais = clientes_visiveis()
    bruto = str(dados.get('local') or '').strip()
    cid = None
    if bruto:
        # O local do filtro tem de ser da carteira: pedir um de fora não vira
        # "todos os meus" em silêncio.
        cid = int(bruto) if bruto.isdigit() and len(bruto) <= 9 else None
        if cid is None or cid not in {c.id for c in locais}:
            flash('Este local não está entre os seus.', 'danger')
            return '/demandas/?tipo=publico'
    ids = _locais_do_saneamento(locais, cid)
    destino = '/demandas/?tipo=publico' + (f'&local={cid}' if cid else '')
    acao = dados.get('acao') or ''
    try:
        if acao == 'prazo':
            r = saneamento.dar_prazo_e_dono(current_user, ids, dados.get('dias'))
            db.session.commit()
            if not r['tratados'] and not r['sem_quem_assuma']:
                flash('Nenhum aviso do QR sem prazo e sem responsável por aqui.', 'info')
                return destino
            partes = []
            if r['tratados']:
                com_prazo = r['tratados'] - r['sem_prazo_por_decisao']
                partes.append(
                    f"{r['tratados']} aviso(s) do QR agora têm responsável"
                    + (f" e prazo até {tempo.fmt(r['prazo'], '%d/%m às %H:%M')}" if com_prazo
                       else '')
                    + f" ({r['responsaveis']} pessoa(s) avisada(s) no sino).")
            if r['sem_prazo_por_decisao']:
                partes.append(f"{r['sem_prazo_por_decisao']} ficaram só com responsável: o "
                              'cliente definiu que essa categoria não tem prazo.')
            if r['sem_quem_assuma']:
                partes.append(
                    f"{r['sem_quem_assuma']} ficaram como estavam: "
                    f"{', '.join(r['locais_sem_equipe'])} não tem supervisor, coordenador nem "
                    'gerente para assumir. Ligue alguém ao local e repita.')
            flash(' '.join(partes), 'success' if r['tratados'] else 'warning')
        elif acao == 'legado':
            n = saneamento.marcar_legado(current_user, ids)
            db.session.commit()
            flash(f'{n} aviso(s) do QR com mais de {saneamento.DIAS_PARA_LEGADO} dias, sem prazo '
                  'e sem responsável, marcados como legado: saíram da fila, continuam '
                  'gravados e podem ser reabertos aqui.' if n else
                  f'Nenhum aviso do QR sem prazo e sem responsável com mais de '
                  f'{saneamento.DIAS_PARA_LEGADO} dias por aqui.', 'success' if n else 'info')
        elif acao == 'reabrir':
            n = saneamento.reabrir_legados(current_user, ids)
            db.session.commit()
            flash(f'{n} aviso(s) legado(s) voltaram à fila, sem prazo e sem responsável.'
                  if n else 'Nenhum aviso legado por aqui.', 'success' if n else 'info')
        else:
            flash('Escolha o que fazer com os avisos: dar prazo e responsável, marcar como '
                  'legado ou reabrir os legados.', 'danger')
    except saneamento.RegraDoSaneamento as erro:
        db.session.rollback()
        flash(erro.mensagem, 'danger')
    return destino
