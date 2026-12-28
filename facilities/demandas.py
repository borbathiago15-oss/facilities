"""Painel único de demandas (D55, Fase 5): tudo que espera alguém, numa fila
só — chamados (inclusive os preventivos) e os avisos do público pelo QR.
Desde a Fase 6, também as visitas de supervisão em aberto; desde a Fase 7,
os pedidos de insumo; desde a Fase 9B, as cobranças do cliente que esperam a
coordenação (o prazo é a data que o cliente escolheu).

A fila segue a carteira de quem olha e põe primeiro o que está atrasado.

Cada demanda diz quem resolve, para quando e o que acontece agora
(``acompanhamento``: responsável, previsão e próximo passo — N6, teste de
persona, 27/12/2026): o responsável sai da regra única de
``facilities.responsavel`` e nenhum dos três fica em branco. As demandas de
operações de teste aparecem na fila com o selo, mas ficam fora dos cartões
de contagem quando a fila soma várias operações (``facilities.de_teste``).
"""
from datetime import datetime, timedelta

from flask import Blueprint
from flask_login import current_user
from werkzeug.exceptions import Forbidden

from facilities import de_teste, nomes, tempo
from facilities.core.acesso import allowed_client_ids_or_none, clientes_visiveis
from facilities.textos import plural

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


# Por que a demanda está sem prazo, e o que fazer — por tipo (a tela nunca
# mostra "Sem prazo" mudo).
SEM_PRAZO = {
    'chamado': None,          # o do chamado (``chamados.servico.MOTIVO_SEM_PRAZO``)
    'publico': ('este tipo de aviso está sem prazo de atendimento para o cliente',
                'Defina o prazo em Cadastros › Clientes › Prazos, ou use "Dar responsável e '
                'prazo" nos avisos sem prazo, aqui em Demandas.'),
    'visita': ('a visita programada não tem data-limite',
               'Defina a periodicidade da visita em Visitas da operação.'),
    'insumo': ('o pedido de insumo foi aberto sem prazo',
               'A gestão vê o pedido em Materiais › Pedidos e combina a data da entrega.'),
}


def _acompanhamento(memo, pessoa, client_id, prazo, passo, agora, tipo):
    """Responsável + previsão + próximo passo de uma demanda, no formato de
    ``facilities.responsavel.acompanhamento``. A regra do responsável é
    consultada uma vez por (pessoa, operação): a fila tem centenas de linhas."""
    from facilities import responsavel
    chave = ((pessoa.id or pessoa.name) if pessoa is not None else None, client_id)
    if chave not in memo:
        memo[chave] = responsavel.acompanhamento(pessoa, client_id, None, '',
                                                 agora_utc=agora)['responsavel']
    quem = memo[chave]
    motivo, acao = SEM_PRAZO.get(tipo) or (None, None)
    return {'responsavel': quem,
            'previsao': responsavel.previsao(prazo, agora, motivo, acao),
            'proximo_passo': (passo if quem['atribuido']
                              else 'Atribuir um responsável: ' + quem['acao'])}


def _gestao_que_ve(memo, client_id):
    """Quem da gestão vê o pedido de insumo desta operação — o "responsável"
    do pedido (quem PEDIU é outra coisa: vai em ``pedido_por``). Sem gestor
    ativo ligado à operação, o alerta de não atribuído."""
    from facilities import responsavel
    from facilities.chamados.servico import _quem_recebe, gestores_do_contrato
    chave = ('gestao', client_id)
    if chave not in memo:
        pessoas = sorted(_quem_recebe(gestores_do_contrato(client_id), client_id),
                         key=lambda u: (u.name or '').lower())
        if pessoas:
            nome = ', '.join(u.name for u in pessoas[:3]) + ('…' if len(pessoas) > 3 else '')
            memo[chave] = {'id': pessoas[0].id, 'nome': nome, 'papel': 'atribuido',
                           'regra': 'gestão da operação', 'rotulo': nome, 'atribuido': True,
                           'motivo': None, 'acao': None, 'acompanha': None}
        else:
            memo[chave] = {'id': None, 'nome': None, 'papel': None, 'regra': None,
                           'rotulo': responsavel.NAO_ATRIBUIDO, 'atribuido': False,
                           'motivo': 'não há gestor ativo ligado a esta operação para ver o pedido',
                           'acao': 'Ligue um gestor (coordenador ou gerente) à operação em '
                                   'Pessoas e acessos.',
                           'acompanha': None}
    return memo[chave]


def demandas(client_ids, agora=None, com_visitas=True, com_pedidos=True, acompanha_rotas=True):
    from facilities import responsavel
    from facilities.chamados import servico as chamados
    from facilities.chamados.models import (AGUARDANDO, ORIGEM_PREVENTIVA, STATUS_EM_ABERTO,
                                            Chamado)
    from facilities.preventiva.servico import vencida_ha
    from facilities.rotas.models import SITUACOES_OCORRENCIA
    from facilities.rotas.ocorrencias import abertas, historico
    agora = agora or datetime.utcnow()
    q = Chamado.query.filter(Chamado.status.in_(STATUS_EM_ABERTO))
    if client_ids is not None:
        q = q.filter(Chamado.client_id.in_(client_ids or [-1]))
    itens = []
    memo, memo_do_chamado = {}, {}

    def base(operacao):
        """O que toda demanda diz da operação dela."""
        return {'local': operacao.name, 'operacao': nomes.hierarquia(operacao),
                'client_id': operacao.id,
                'de_teste': de_teste.ROTULO if de_teste.e_de_teste(operacao) else None}

    for ch in q.all():
        sem_dono = chamados.sem_responsavel(ch)
        itens.append({
            **base(ch.contrato),
            'tipo': 'preventiva' if ch.origem == ORIGEM_PREVENTIVA else 'chamado',
            'titulo': ch.titulo, 'numero': ch.numero,
            'responsavel': ch.responsavel.name if ch.responsavel and not sem_dono else '',
            # O chamado em aberto sem ninguém que possa atender, e a fila em
            # que ele espera — a fila mostra o selo, não um campo em branco.
            'sem_responsavel': sem_dono, 'fila_rotulo': chamados.fila_de(ch)[1],
            'urgente': ch.prioridade == chamados.URGENTE, 'vencida': vencida_ha(ch, agora),
            'acompanhamento': chamados.acompanhamento_do_chamado(ch, agora, memo_do_chamado),
            'prazo': ch.prazo, 'estado': ch.status_rotulo,
            'situacao': _situacao(ch.prazo, agora, ch.status == AGUARDANDO),
            'link': f'/chamados/{ch.id}'})
    ids = client_ids if client_ids is not None else [c.id for c in clientes_visiveis()]
    for oc in abertas(ids):
        dono = oc.quem_pegou or oc.responsavel
        itens.append({
            **base(oc.ponto.ambiente.setor.local), 'client_id': oc.client_id,
            # O aviso e onde ele é, sem repetir nome (o ambiente com o mesmo
            # nome da área saía "Banheiro 01 · Banheiro 01").
            'tipo': 'publico', 'titulo': nomes.juntar(oc.titulo, nomes.onde(oc.ponto)),
            'numero': '',
            'responsavel': dono.name if dono else '',
            'acompanhamento': _acompanhamento(
                memo, dono, oc.client_id, oc.prazo,
                'Atender no ponto e marcar o aviso como resolvido.', agora, 'publico'),
            'prazo': oc.prazo, 'estado': SITUACOES_OCORRENCIA[oc.status],
            'situacao': _situacao(oc.prazo, agora),
            # Teste 360-2: o andamento do aviso (recebido → em atendimento),
            # para a fila mostrar há quanto tempo espera e quem pegou.
            'historico': historico(oc),
            # Quem não acompanha as rotas (encarregado, técnico) atende o
            # aviso no aplicativo; a tela "Hoje" da operação é da gestão.
            'link': f'/rotas/locais/{oc.client_id}/dia' if acompanha_rotas else '/app/'})
    # Fase 6: as visitas de supervisão ainda não feitas.
    from facilities.visitas import servico as visitas
    for v in (visitas.abertas(ids) if com_visitas else []):
        p = visitas.prazo(v)
        itens.append({
            **base(v.local), 'client_id': v.client_id,
            'tipo': 'visita', 'titulo': v.programada.nome, 'numero': '',
            'responsavel': v.supervisor.name if v.supervisor else '',
            'acompanhamento': _acompanhamento(
                memo, v.supervisor, v.client_id, p,
                'O supervisor faz a visita e registra o checklist no aplicativo.', agora,
                'visita'),
            'prazo': p, 'estado': v.situacao_rotulo, 'situacao': _situacao(p, agora),
            'link': f'/app/visitas/{v.id}'})
    # Fase 7: os pedidos de insumo que o gestor ainda não viu.
    from facilities.materiais import servico as materiais
    for p in (materiais.pedidos_abertos(ids) if com_pedidos else []):
        motivo, acao = SEM_PRAZO['insumo']
        quem = _gestao_que_ve(memo, p.client_id)
        itens.append({
            **base(p.local), 'client_id': p.client_id,
            'tipo': 'insumo', 'titulo': p.resumo, 'numero': '',
            # Quem PEDIU não é o responsável pelo pedido (quem responde por
            # ele é a gestão, que vê e providencia): vai em ``pedido_por``. A
            # chave antiga ``responsavel`` continua com o nome de quem pediu.
            'responsavel': p.pessoa.name, 'pedido_por': p.pessoa.name,
            'acompanhamento': {
                'responsavel': quem,
                'previsao': responsavel.previsao(p.prazo, agora, motivo, acao),
                'proximo_passo': ('A gestão vê o pedido e providencia o material.'
                                  if quem['atribuido']
                                  else 'Atribuir um responsável: ' + quem['acao'])},
            'prazo': p.prazo,
            'estado': p.situacao_rotulo, 'situacao': _situacao(p.prazo, agora),
            'link': '/materiais/pedidos'})
    # Fase 9B: as cobranças do cliente esperando a coordenação.
    from facilities.portal import servico as portal
    for cob in portal.em_aberto(ids):
        itens.append({
            **base(cob.local), 'client_id': cob.client_id,
            'tipo': 'cobranca', 'titulo': cob.titulo, 'numero': cob.numero,
            'responsavel': '',
            'acompanhamento': _acompanhamento(
                memo, None, cob.client_id, cob.prazo,
                'A coordenação ou a supervisão responde ao cliente até o prazo que ele '
                'escolheu.', agora, 'cobranca'),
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
    # Os cartões contam com a mesma operação e o mesmo tipo da lista; só a
    # situação fica de fora (cada cartão é uma situação). N5: quando a fila
    # SOMA várias operações, as de teste não entram nos cartões (continuam
    # na lista, com o selo); com o filtro de uma operação, nada sai.
    uma_operacao = bool(cid and cid in {c.id for c in locais})
    contam = itens if uma_operacao else [i for i in itens if not i.get('de_teste')]
    contagem = {s: sum(1 for i in contam if i['situacao'] == s) for s in SITUACOES}
    fora_por_teste = len(itens) - len(contam)
    if situacao in SITUACOES:
        itens = [i for i in itens if i['situacao'] == situacao]
    return dict(itens=itens, locais=locais, cid=cid, tipo=tipo, situacao=situacao,
                tipos=TIPOS, situacoes=SITUACOES, contagem=contagem,
                fora_por_teste=fora_por_teste,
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
            flash('Esta operação não está entre as suas operações.', 'danger')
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
                    plural(r['tratados'], 'aviso do QR agora tem responsável',
                           'avisos do QR agora têm responsável')
                    + (f" e prazo até {tempo.fmt(r['prazo'], '%d/%m às %H:%M')}" if com_prazo
                       else '')
                    + ' (' + plural(r['responsaveis'], 'pessoa avisada', 'pessoas avisadas')
                    + ' no sino).')
            if r['sem_prazo_por_decisao']:
                partes.append(
                    plural(r['sem_prazo_por_decisao'], 'ficou só com responsável',
                           'ficaram só com responsável')
                    + ': o cliente definiu que essa categoria não tem prazo.')
            if r['sem_quem_assuma']:
                sem_equipe = r['locais_sem_equipe']
                partes.append(
                    plural(r['sem_quem_assuma'], 'ficou como estava', 'ficaram como estavam')
                    + f": {', '.join(sem_equipe)} "
                    + ('não tem' if len(sem_equipe) == 1 else 'não têm')
                    + ' supervisor, coordenador nem gerente para assumir. Ligue alguém à '
                    'operação em Pessoas e acessos e repita.')
            flash(' '.join(partes), 'success' if r['tratados'] else 'warning')
        elif acao == 'legado':
            n = saneamento.marcar_legado(current_user, ids)
            db.session.commit()
            flash((plural(n, 'aviso do QR', 'avisos do QR')
                   + f' com mais de {saneamento.DIAS_PARA_LEGADO} dias, sem prazo e sem '
                   + ('responsável, marcado como legado: saiu da fila, continua gravado e pode '
                      'ser reaberto aqui.' if n == 1 else
                      'responsável, marcados como legado: saíram da fila, continuam gravados e '
                      'podem ser reabertos aqui.')) if n else
                  f'Nenhum aviso do QR sem prazo e sem responsável com mais de '
                  f'{saneamento.DIAS_PARA_LEGADO} dias por aqui.', 'success' if n else 'info')
        elif acao == 'reabrir':
            n = saneamento.reabrir_legados(current_user, ids)
            db.session.commit()
            flash((plural(n, 'aviso legado voltou', 'avisos legados voltaram')
                   + ' à fila, sem prazo e sem responsável.')
                  if n else 'Nenhum aviso legado por aqui.', 'success' if n else 'info')
        else:
            flash('Escolha o que fazer com os avisos: dar prazo e responsável, marcar como '
                  'legado ou reabrir os legados.', 'danger')
    except saneamento.RegraDoSaneamento as erro:
        db.session.rollback()
        flash(erro.mensagem, 'danger')
    return destino
