"""O SLA dos avisos do público pelo QR (teste de estresse, 27/12/2026).

O que havia: um prazo por tipo de aviso, configurável por cliente — e, sem
valor configurado, o aviso ficava SEM prazo, sem responsável quando ninguém
estava escalado no ponto, sem alerta quando vencia e sem relatório. Na
prática o cliente novo não tinha SLA nenhum.

O que há agora, por cliente e por categoria (o tipo do aviso):

* **Prazo.** O do cliente (Cadastros › Clientes); sem valor, o PADRÃO da
  categoria (``PRAZO_PADRAO_MIN``); ``0`` no cadastro = o cliente decidiu que
  aquela categoria não tem prazo. O prazo é gravado no aviso quando ele
  abre: mudar o SLA depois não mexe no que já está aberto.
* **Responsável automático.** A regra única do sistema (regra do dono do
  produto, 27/12/2026 — ``facilities.responsavel``): quem está na rota (no
  ponto do aviso; depois na operação) ou o encarregado da operação. Sem
  nenhum dos dois o aviso fica SEM responsável e a tela diz "Não atribuído",
  com o motivo e o que fazer. O supervisor, o coordenador e o gerente
  (``quem_assume``) são AVISADOS para atribuir — não viram donos do aviso.
* **Alerta de estouro.** Passou do prazo e continua em aberto: o sino e o
  celular de quem responde por ele e de quem acompanha o local — uma vez por
  aviso (a rotina de 15 em 15 minutos).
* **Relatório de cumprimento.** Por cliente e categoria, no período: quantos
  chegaram, quantos foram resolvidos dentro e fora do prazo, quantos estão
  estourados em aberto, o percentual de cumprimento e o tempo médio. A conta
  fecha (teste de estresse 3): os recebidos são sempre a soma das seis
  parcelas de ``PARCELAS`` — as três que o cumprimento mede, o que ainda está
  no prazo, o que não tem prazo e o LEGADO (o aviso antigo que o saneamento
  tirou da fila, que nunca conta como estourado).

Nada disto pede coluna nova: o prazo e o responsável já são do aviso
(``OcorrenciaPublica``), e o "já avisei" do estouro é o próprio aviso do
sino (``Notification`` do tipo ``sla_qr`` com o endereço do aviso).
"""
import json
from datetime import datetime, timedelta

from facilities import nomes, tempo
from facilities.extensions import db
from facilities.textos import palavra
from facilities.rotas.models import (OCORRENCIA_LEGADO, OCORRENCIA_NAO_REALIZADA,
                                     OCORRENCIA_RESOLVIDA,
                                     OCORRENCIAS_EM_ABERTO, TIPOS_OCORRENCIA_PUBLICA,
                                     OcorrenciaPublica)

# O SLA padrão de cada categoria, em minutos, para o cliente que não definiu
# o dele. Reposição e limpeza: meia hora; vazamento: uma hora; conserto:
# quatro horas (depende de manutenção); o resto: duas horas.
PRAZO_PADRAO_MIN = {
    'itens': 30, 'limpeza': 30, 'falta_papel': 30, 'falta_sabonete': 30, 'sujo': 30,
    'lixo': 30, 'vazamento': 60, 'quebrado': 240, 'outro': 120,
}
SEM_PRAZO = 0          # no cadastro do cliente: esta categoria não tem prazo

ORIGEM_CLIENTE, ORIGEM_PADRAO, ORIGEM_SEM_PRAZO = 'cliente', 'padrao', 'sem_prazo'
# De onde vem o prazo, para escrever ao lado dele: "30 min (padrão do
# sistema)", "sem prazo (decisão do cliente)". O rótulo não repete o "sem
# prazo" que ``em_palavras`` já escreve — a tela dizia "sem prazo (sem prazo
# (decisão do cliente))".
ROTULO_DA_ORIGEM = {ORIGEM_CLIENTE: 'definido para este cliente',
                    ORIGEM_PADRAO: 'padrão do sistema',
                    ORIGEM_SEM_PRAZO: 'decisão do cliente'}

# Quem é AVISADO para atribuir quando ninguém resolve (``quem_assume``),
# nesta ordem. Não é o responsável do aviso: esse sai de
# ``facilities.responsavel.quem_resolve``.
PERFIS_QUE_ASSUMEM = ('supervisor', 'pleno', 'gerente')
# Quem atende pelo celular, no turno (o alerta leva ao ponto, não à tela da gestão).
PERFIS_DE_CAMPO = ('encarregado', 'asg', 'tecnico')

# O aviso do estouro: o tipo no sino e até quando ainda vale avisar (um aviso
# vencido há mais de um dia já não é "acabou de estourar").
TIPO_DO_ALERTA = 'sla_qr'
JANELA_DO_ALERTA = timedelta(hours=24)


# ── O prazo ───────────────────────────────────────────────────────────────

def _do_cliente(contratante):
    if contratante is None or not contratante.prazos_ocorrencia_json:
        return {}
    try:
        cfg = json.loads(contratante.prazos_ocorrencia_json)
    except (ValueError, TypeError):
        return {}
    return cfg if isinstance(cfg, dict) else {}


def sla_da_categoria(contratante, tipo):
    """``(minutos ou None, origem)`` do SLA de uma categoria para o cliente."""
    cfg = _do_cliente(contratante)
    if tipo in cfg:
        try:
            minutos = int(cfg[tipo])
        except (ValueError, TypeError):
            minutos = None
        if minutos == SEM_PRAZO:
            return None, ORIGEM_SEM_PRAZO
        if minutos:
            return minutos, ORIGEM_CLIENTE
    padrao = PRAZO_PADRAO_MIN.get(tipo)
    return padrao, ORIGEM_PADRAO


def prazo_minutos(ponto, tipo):
    """O SLA (minutos) do aviso que abre neste ponto, ou None (sem prazo)."""
    cli = ponto.ambiente.setor.local.contratante if ponto.ambiente else None
    return sla_da_categoria(cli, tipo)[0]


def tabela_do_cliente(contratante):
    """O SLA de cada categoria para o cliente: [{'tipo', 'rotulo', 'minutos',
    'origem'}], na ordem das categorias."""
    saida = []
    for tipo, rotulo in TIPOS_OCORRENCIA_PUBLICA.items():
        minutos, origem = sla_da_categoria(contratante, tipo)
        saida.append({'tipo': tipo, 'rotulo': rotulo, 'minutos': minutos, 'origem': origem})
    return saida


def em_palavras(minutos):
    """``90`` → "1 h 30 min"; ``30`` → "30 min"; ``None`` → "sem prazo"."""
    if not minutos:
        return 'sem prazo'
    horas, resto = divmod(int(minutos), 60)
    if not horas:
        return f'{resto} min'
    return f'{horas} h' + (f' {resto} min' if resto else '')


# ── O responsável ─────────────────────────────────────────────────────────

def quem_assume(client_id):
    """Quem é AVISADO para atribuir o aviso de uma operação que não tem quem
    resolva: o supervisor; sem supervisor, o coordenador; sem coordenador, o
    gerente (o do cliente primeiro). NÃO é o responsável do aviso (regra do
    dono, 27/12/2026): serve só para avisar. Só gente ativa e com o
    local na carteira (``quem_ve_o_local``, a régua dos avisos). Mais de um no
    mesmo perfil: o mais antigo no cadastro — sempre o mesmo, para o aviso não
    trocar de mão a cada vez. None se o local não tem ninguém."""
    from facilities.core.hierarquia import quem_ve_o_local
    from facilities.core.models import Client, User
    ids = quem_ve_o_local(client_id)
    if not ids:
        return None
    local = db.session.get(Client, client_id)
    do_cliente = local.contratante.gerente_id if local is not None and local.contratante else None
    pessoas = User.query.filter(User.id.in_(ids), User.role.in_(PERFIS_QUE_ASSUMEM),
                                User.is_active.is_(True), User.is_deleted.is_(False)).all()
    for papel in PERFIS_QUE_ASSUMEM:
        do_papel = sorted((u.id for u in pessoas if u.role == papel),
                          key=lambda uid: (uid != do_cliente, uid))
        if do_papel:
            return do_papel[0]
    return None


def responsavel_automatico(ponto, agora_utc):
    """``(quem está escalado no ponto ou None, quem responde pelo aviso ou
    None)``. O primeiro decide para onde vai o aviso da hora (a régua de
    sempre, só para avisar). O segundo é o DONO do aviso, pela regra única do
    sistema (``facilities.responsavel.quem_resolve``): quem está na rota — no
    ponto, depois na operação — ou o encarregado da operação. Sem nenhum dos
    dois, None: o aviso nasce sem responsável, a tela diz "Não atribuído" com
    o motivo e o que fazer, e a gestão é avisada para atribuir."""
    from facilities import responsavel
    from facilities.rotas.ocorrencias import escalado_no_ponto
    escalado = escalado_no_ponto(ponto, agora_utc)
    return escalado, responsavel.quem_resolve(ponto.client_id, agora_utc, ponto=ponto).user_id


def sem_prazo_por_que(oc):
    """Por que o aviso está sem prazo e o que fazer → ``(motivo, ação)``,
    para a tela não mostrar um aviso mudo. Dois casos: o cliente decidiu que
    a categoria não tem prazo, ou o aviso é de antes de os avisos terem prazo
    (ou voltou do legado)."""
    ponto = oc.ponto
    cliente = ponto.ambiente.setor.local.contratante if ponto is not None and ponto.ambiente \
        else None
    if sla_da_categoria(cliente, oc.tipo)[1] == ORIGEM_SEM_PRAZO:
        return ('o cliente definiu que esta categoria de aviso não tem prazo',
                'Para dar prazo, mude o prazo da categoria em Cadastros › Clientes › Prazos.')
    return ('o aviso é de antes de os avisos terem prazo, ou voltou do legado',
            'Dê prazo e responsável em Demandas › Avisos do público.')


# ── O alerta de estouro ───────────────────────────────────────────────────

def _links_do_alerta(oc):
    """Os dois endereços do alerta de um aviso (campo e gestão). Levam o
    número do aviso: é por eles que a rotina sabe que já avisou."""
    return (f'/app/turno?ponto={oc.ponto.codigo_qr}&aviso={oc.id}',
            f'/rotas/locais/{oc.client_id}/dia?aviso={oc.id}')


def avisar_estouros(agora_utc=None):
    """A parte do agendador: aviso do QR que passou do prazo e continua em
    aberto → sino e celular de quem responde por ele (quem atende; senão o
    responsável) e de quem acompanha o local (supervisor e coordenador; sem
    nenhum deles, a gestão do local). Uma vez por aviso. Devolve quantos
    avisos estouraram nesta rodada."""
    from facilities import responsavel
    from facilities.core import push
    from facilities.core.models import Notification, User
    from facilities.core.rotas import avisar as avisar_no_sino
    from facilities.rotas.ocorrencias import _destinatarios
    agora_utc = agora_utc or datetime.utcnow()
    estourados = (OcorrenciaPublica.query.filter(
        OcorrenciaPublica.status.in_(OCORRENCIAS_EM_ABERTO),
        OcorrenciaPublica.prazo.isnot(None),
        OcorrenciaPublica.prazo < agora_utc,
        OcorrenciaPublica.prazo >= agora_utc - JANELA_DO_ALERTA)
        .order_by(OcorrenciaPublica.prazo).all())
    if not estourados:
        return 0
    links = {oc.id: _links_do_alerta(oc) for oc in estourados}
    ja_avisados = {link for (link,) in db.session.query(Notification.link).filter(
        Notification.notification_type == TIPO_DO_ALERTA,
        Notification.link.in_([x for par in links.values() for x in par]))}
    n = 0
    for oc in estourados:
        link_campo, link_gestao = links[oc.id]
        if link_campo in ja_avisados or link_gestao in ja_avisados:
            continue
        ponto = oc.ponto
        dono = oc.atendida_por or oc.responsavel_id
        com_dono = {dono} if dono else set()
        acompanham = _destinatarios(ponto, None)
        if not acompanham:
            from facilities.chamados.servico import avisados_de_chamado_novo
            acompanham = set(avisados_de_chamado_novo(oc.client_id))
        titulo = f'Prazo estourado: {oc.titulo}'[:150]
        onde = nomes.onde(ponto, com_operacao=True)
        mensagem = (f'{onde} — o aviso pelo QR venceu às '
                    f'{tempo.fmt(oc.prazo, "%d/%m %H:%M")} e continua em aberto.')
        if not dono:
            quem = responsavel.quem_resolve(oc.client_id, agora_utc, ponto=ponto)
            if quem.sem_acesso is not None:
                # ASG na rota: resolve, mas não recebe aviso no celular.
                acompanham |= {u.id for u in
                               responsavel.encarregados_da_operacao(oc.client_id)}
                mensagem += (f' Está com {quem.nome}, que não recebe aviso no celular: '
                             'avise na operação.')
            else:
                mensagem += ' Está sem responsável: atribua a alguém da operação.'
        # Quem está no campo abre o aviso pelo turno; a gestão, pela tela do dia.
        no_campo = set()
        if dono:
            pessoa = db.session.get(User, dono)
            if pessoa is not None and pessoa.role in PERFIS_DE_CAMPO:
                no_campo = {dono}
        avisados = set()
        for quem, link in ((no_campo, link_campo),
                           ((com_dono | acompanham) - no_campo, link_gestao)):
            recebeu = avisar_no_sino(quem, titulo, mensagem, link, tipo=TIPO_DO_ALERTA,
                                     client_id=oc.client_id)
            push.avisar_ao_gravar(recebeu, titulo, mensagem, link, marca=f'sla-qr-{oc.id}')
            avisados |= recebeu
        n += bool(avisados)
    return n


# ── O relatório de cumprimento ────────────────────────────────────────────

# As parcelas dos avisos recebidos (teste de estresse 3): cada aviso cai em UMA
# só, então a soma delas é sempre o que chegou. As três primeiras são o que o
# cumprimento mede; as outras ficam fora dele — menos o "não será realizado"
# com o prazo já vencido, que conta como não cumprido (``_somar``).
PARCELAS = (('no_prazo', 'resolvidos no prazo'),
            ('fora_do_prazo', 'resolvidos fora do prazo'),
            ('estourados', 'estourados em aberto'),
            ('em_aberto_no_prazo', 'em aberto no prazo'),
            ('nao_realizados', 'não serão realizados'),
            ('sem_prazo', 'sem prazo'),
            ('legado', 'legados'))
# Como cada parcela se escreve com o número na frente (um / vários): a conta
# por extenso de ``fechamento`` não usa "(s)".
PARCELAS_POR_EXTENSO = {
    'no_prazo': ('resolvido no prazo', 'resolvidos no prazo'),
    'fora_do_prazo': ('resolvido fora do prazo', 'resolvidos fora do prazo'),
    'estourados': ('estourado em aberto', 'estourados em aberto'),
    'em_aberto_no_prazo': ('em aberto no prazo', 'em aberto no prazo'),
    'nao_realizados': ('não será realizado', 'não serão realizados'),
    'sem_prazo': ('sem prazo', 'sem prazo'),
    'legado': ('legado', 'legados'),
}


def _conta_vazia():
    return {'recebidos': 0, 'no_prazo': 0, 'fora_do_prazo': 0, 'estourados': 0,
            'em_aberto_no_prazo': 0, 'nao_realizados': 0, 'sem_prazo': 0,
            'sem_prazo_em_aberto': 0, 'legado': 0,
            '_segundos': 0, '_resolvidos': 0, '_nao_cumpridos': 0}


def _somar(conta, status, prazo, criada_em, resolvida_em, agora):
    conta['recebidos'] += 1
    if status == OCORRENCIA_LEGADO:
        # O aviso antigo que o saneamento tirou da fila (``rotas.saneamento``):
        # não foi atendido nem espera ninguém — não é resolvido, não é
        # estourado e não é "em aberto". Tem a parcela dele (teste de
        # estresse 3: caía em "sem prazo", que a tela nem mostrava, e os
        # recebidos não batiam com a soma das colunas).
        conta['legado'] += 1
        return
    if status == OCORRENCIA_NAO_REALIZADA:
        # Respondido e não feito: não está "em aberto" nem é resolvido. No
        # cumprimento vale a regra única do aviso (a do painel e do relatório
        # do cliente): com o prazo já vencido, conta como não cumprido.
        from facilities.paineis.servico import aviso_na_conta
        conta['nao_realizados'] += 1
        if aviso_na_conta(status, prazo, resolvida_em, agora) is False:
            conta['_nao_cumpridos'] += 1
        return
    resolvido = status == OCORRENCIA_RESOLVIDA and resolvida_em is not None
    if resolvido:
        conta['_resolvidos'] += 1
        conta['_segundos'] += max(0, (resolvida_em - criada_em).total_seconds())
    if prazo is None:
        conta['sem_prazo'] += 1
        if status in OCORRENCIAS_EM_ABERTO:
            # O que ainda espera alguém dar prazo e responsável (Demandas).
            conta['sem_prazo_em_aberto'] += 1
    elif resolvido:
        conta['no_prazo' if resolvida_em <= prazo else 'fora_do_prazo'] += 1
    elif agora > prazo:
        conta['estourados'] += 1
    else:
        conta['em_aberto_no_prazo'] += 1


def _fechar(conta):
    """A conta pronta: o cumprimento é o que foi resolvido no prazo sobre o
    que já tem resultado (resolvido, estourado em aberto, ou respondido como
    "não será realizado" com o prazo vencido) — a mesma régua do indicador
    "Ocorrências no prazo" da nota. O que ainda está dentro do prazo, o que
    não tem prazo e o legado ficam fora da conta."""
    nao_cumpridos = conta.pop('_nao_cumpridos')
    medidos = conta['no_prazo'] + conta['fora_do_prazo'] + conta['estourados'] + nao_cumpridos
    # Dos "não serão realizados", os que ficam fora do cumprimento (os com
    # prazo vencido já contam como não cumpridos).
    conta['nao_realizados_fora'] = conta['nao_realizados'] - nao_cumpridos
    resolvidos, segundos = conta.pop('_resolvidos'), conta.pop('_segundos')
    conta['medidos'] = medidos
    conta['resolvidos'] = resolvidos
    conta['fora_do_cumprimento'] = conta['recebidos'] - medidos
    conta['pct'] = round(100.0 * conta['no_prazo'] / medidos, 1) if medidos else None
    conta['tempo_medio_min'] = round(segundos / resolvidos / 60) if resolvidos else None
    return conta


def fechamento(conta):
    """A conta dos recebidos por extenso — "10 recebidos = 2 resolvidos no
    prazo + 1 … + 2 legados" —, para a tela mostrar de onde sai cada número.
    As parcelas somam sempre os recebidos (cada aviso cai em uma só)."""
    return (f"{conta['recebidos']} {palavra(conta['recebidos'], 'recebido', 'recebidos')} = "
            + ' + '.join(f'{conta[chave]} {palavra(conta[chave], *PARCELAS_POR_EXTENSO[chave])}'
                         for chave, _rotulo in PARCELAS))


def cumprimento(locais, de, ate, agora=None):
    """O cumprimento do SLA dos avisos pelo QR, por CLIENTE e CATEGORIA, dos
    avisos recebidos de ``de`` a ``ate`` nos ``locais`` (a carteira de quem
    olha). Devolve::

        {'total': conta, 'clientes': [{'cliente_id', 'cliente', 'total': conta,
            'categorias': [{'tipo', 'rotulo', 'sla_min', 'origem', **conta}],
            'sla': tabela_do_cliente}]}

    Só entram as categorias com aviso no período; ``sla`` traz o SLA de
    todas. Local sem cliente ligado vai no grupo "Sem cliente ligado"."""
    agora = agora or datetime.utcnow()
    por_local = {loc.id: loc for loc in locais}
    grupos = {}
    for loc in locais:
        cli = loc.contratante
        chave = cli.id if cli is not None else None
        grupos.setdefault(chave, {'cliente_id': chave, 'contratante': cli,
                                  'cliente': cli.nome if cli is not None else 'Sem cliente ligado',
                                  'contas': {}})
    ini, fim = tempo.para_utc(de, datetime.min.time()), tempo.para_utc(
        ate + timedelta(days=1), datetime.min.time())
    O = OcorrenciaPublica
    for cid, tipo, status, prazo, criada_em, resolvida_em in db.session.query(
            O.client_id, O.tipo, O.status, O.prazo, O.criada_em, O.resolvida_em).filter(
            O.client_id.in_(list(por_local) or [-1]), O.criada_em >= ini, O.criada_em < fim):
        cli = por_local[cid].contratante
        contas = grupos[cli.id if cli is not None else None]['contas']
        _somar(contas.setdefault(tipo, _conta_vazia()), status, prazo, criada_em, resolvida_em,
               agora)
    geral, clientes = _conta_vazia(), []
    for g in sorted(grupos.values(), key=lambda g: (g['cliente_id'] is None, g['cliente'].lower())):
        total, categorias = _conta_vazia(), []
        for tipo, rotulo in TIPOS_OCORRENCIA_PUBLICA.items():
            conta = g['contas'].get(tipo)
            if conta is None:
                continue
            for k, v in conta.items():
                total[k] += v
                geral[k] += v
            minutos, origem = sla_da_categoria(g['contratante'], tipo)
            categorias.append({'tipo': tipo, 'rotulo': rotulo, 'sla_min': minutos,
                               'origem': origem, **_fechar(dict(conta))})
        clientes.append({'cliente_id': g['cliente_id'], 'cliente': g['cliente'],
                         'total': _fechar(total), 'categorias': categorias,
                         'sla': tabela_do_cliente(g['contratante'])})
    return {'total': _fechar(geral), 'clientes': clientes}
