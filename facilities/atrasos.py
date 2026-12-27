"""O que está atrasado AGORA em cada local — a régua única (teste de
estresse 3, 27/12/2026).

O defeito: cada tela contava o atraso do seu jeito, e o mesmo local mostrava
números diferentes na mesma hora. O Painel contava só as demandas (chamados,
avisos, visitas, pedidos e cobranças); o "Rotas ao vivo", só as paradas da
rota; a "Equipe de hoje", as paradas do dia do calendário (sem o noturno em
curso) e os avisos; o portal do cliente não contava nada.

Aqui fica a conta, uma só, que as quatro telas leem (``por_local``):

* **parada atrasada** — a parada da rota em aberto que passou do horário mais
  a tolerância, no dia operacional de agora (``rotas.dia_operacional``);
* **demanda atrasada** — o que tem prazo, espera alguém e passou do prazo: o
  chamado aberto ou em atendimento (o que aguarda terceiro tem o prazo
  parado), o aviso do público pelo QR em aberto, a visita de supervisão não
  feita depois do dia do vencimento, o pedido de insumo aberto e a cobrança
  do cliente esperando a coordenação. É a mesma regra da fila de Demandas
  (situação "Atrasada"): um teste confere que as duas contas batem.

Cada tela mostra as partes que cabem a quem olha, com o mesmo nome e o mesmo
número: o cliente, no portal, vê os chamados e as cobranças dele (o que ele já
via marcado como atrasado, um a um) — não a operação ao vivo nem o prazo
interno do aviso pelo QR (decisão do dono de 27/10/2026: o aviso "não tem
prazo do cliente").

Só leitura; nenhuma coluna nova; quem pode ver cada tela não muda.
"""
from datetime import datetime

from facilities.extensions import db

# As partes da conta, na ordem em que as telas escrevem.
PARTES = ('paradas', 'chamados', 'avisos', 'visitas', 'pedidos', 'cobrancas')
ROTULOS = {
    'paradas': ('parada da rota', 'paradas da rota'),
    'chamados': ('chamado', 'chamados'),
    'avisos': ('aviso pelo QR', 'avisos pelo QR'),
    'visitas': ('visita de supervisão', 'visitas de supervisão'),
    'pedidos': ('pedido de insumo', 'pedidos de insumo'),
    'cobrancas': ('cobrança do cliente', 'cobranças do cliente'),
}
# O que é "demanda" (a fila de Demandas): tudo, menos a parada da rota.
DEMANDAS = PARTES[1:]
# O que o cliente vê no portal dele: o que ele já via marcado como atrasado.
DO_CLIENTE = ('chamados', 'cobrancas')


def vazio():
    return dict({p: 0 for p in PARTES}, demandas=0, total=0)


def _contar(saida, parte, consulta):
    for cid, n in consulta:
        saida.setdefault(cid, vazio())[parte] += n


def por_local(client_ids, agora=None, partes=PARTES):
    """``{local: {'paradas', 'chamados', 'avisos', 'visitas', 'pedidos',
    'cobrancas', 'demandas', 'total'}}`` — o que está atrasado agora em cada
    local de ``client_ids`` (só entram os locais com algo atrasado).

    ``partes``: o que entra na conta (o cliente não vê as paradas; quem não
    faz visita não vê as visitas). ``demandas`` é a soma das partes que não
    são paradas; ``total``, a de todas as pedidas."""
    from facilities.chamados.models import STATUS_CONTA_PRAZO, Chamado
    from facilities.materiais.models import PEDIDO_ABERTO, PedidoInsumo
    from facilities.portal.models import ABERTA, Cobranca
    from facilities.rotas import dia_operacional
    from facilities.rotas.models import OCORRENCIAS_EM_ABERTO, OcorrenciaPublica
    from facilities.visitas import servico as visitas
    from facilities.visitas.models import PREVISTA, Visita
    agora = agora or datetime.utcnow()
    ids = list(client_ids)
    saida = {}
    if not ids:
        return saida
    if 'paradas' in partes:
        for cid, n in dia_operacional.paradas_atrasadas(ids, agora).items():
            saida.setdefault(cid, vazio())['paradas'] = n
    if 'chamados' in partes:
        _contar(saida, 'chamados', db.session.query(Chamado.client_id, db.func.count(Chamado.id))
                .filter(Chamado.client_id.in_(ids), Chamado.status.in_(STATUS_CONTA_PRAZO),
                        Chamado.prazo.isnot(None), Chamado.prazo < agora)
                .group_by(Chamado.client_id))
    if 'avisos' in partes:
        O = OcorrenciaPublica
        _contar(saida, 'avisos', db.session.query(O.client_id, db.func.count(O.id))
                .filter(O.client_id.in_(ids), O.status.in_(OCORRENCIAS_EM_ABERTO),
                        O.prazo.isnot(None), O.prazo < agora).group_by(O.client_id))
    if 'visitas' in partes:
        # O prazo da visita é o fim do dia do vencimento (``visitas.prazo``).
        for v in Visita.query.filter(Visita.client_id.in_(ids), Visita.status == PREVISTA):
            if agora > visitas.prazo(v):
                saida.setdefault(v.client_id, vazio())['visitas'] += 1
    if 'pedidos' in partes:
        P = PedidoInsumo
        _contar(saida, 'pedidos', db.session.query(P.client_id, db.func.count(P.id))
                .filter(P.client_id.in_(ids), P.status == PEDIDO_ABERTO,
                        P.prazo.isnot(None), P.prazo < agora).group_by(P.client_id))
    if 'cobrancas' in partes:
        _contar(saida, 'cobrancas', db.session.query(Cobranca.client_id,
                                                     db.func.count(Cobranca.id))
                .filter(Cobranca.client_id.in_(ids), Cobranca.status == ABERTA,
                        Cobranca.prazo < agora).group_by(Cobranca.client_id))
    for conta in saida.values():
        conta['demandas'] = sum(conta[p] for p in DEMANDAS)
        conta['total'] = conta['paradas'] + conta['demandas']
    return {cid: conta for cid, conta in saida.items() if conta['total']}


def partes_de(user):
    """O que entra na conta para ``user`` — o mesmo recorte da fila de
    Demandas dele (``demandas.contexto_painel``): a visita só para quem
    visita (e o visualizador); o pedido de insumo só para quem vê custo. A
    parada entra para todo perfil interno: as telas que mostram o atraso já
    são de quem acompanha as rotas ou está no posto. O cliente (portal) só
    tem ``DO_CLIENTE``."""
    from facilities.materiais.servico import ve_custo
    from facilities.visitas.servico import PERFIS_QUE_VISITAM
    papel = user._effective_role()
    if papel == 'cliente':
        return DO_CLIENTE
    fora = set()
    if papel not in PERFIS_QUE_VISITAM + ('visualizador',):
        fora.add('visitas')
    if not ve_custo(user):
        fora.add('pedidos')
    return tuple(p for p in PARTES if p not in fora)


def para(user, client_ids, agora=None, partes=None):
    """A conta de ``por_local`` no recorte de ``user`` (``partes_de``), já com
    a frase (``texto``) — o que as telas mostram. É por aqui que o Painel, o
    Rotas ao vivo, a Equipe de hoje e o portal do cliente leem o atraso:
    quem olha os mesmos locais vê o mesmo número e a mesma frase em todas.

    ``partes``: o recorte fixo de uma tela. O portal do cliente passa
    ``DO_CLIENTE`` — lá o recorte é da TELA, não do perfil de quem entrou."""
    partes = partes_de(user) if partes is None else partes
    return {cid: dict(conta, texto=em_palavras(conta, partes))
            for cid, conta in por_local(client_ids, agora, partes).items()}


def resumo(conta):
    """O que vai para a tela de um local: ``{'paradas', 'demandas', 'total',
    'texto'}`` — ou None quando não há nada atrasado."""
    if not conta:
        return None
    return {'paradas': conta['paradas'], 'demandas': conta['demandas'],
            'total': conta['total'], 'texto': conta['texto']}


def em_palavras(conta, partes=PARTES):
    """``{'paradas': 2, 'chamados': 1}`` → "2 paradas da rota e 1 chamado".
    Vazio → ''. A mesma frase em todas as telas."""
    pedacos = []
    for parte in partes:
        n = (conta or {}).get(parte) or 0
        if n:
            um, varios = ROTULOS[parte]
            pedacos.append(f'{n} {um if n == 1 else varios}')
    if len(pedacos) > 1:
        return ', '.join(pedacos[:-1]) + ' e ' + pedacos[-1]
    return pedacos[0] if pedacos else ''


def avisos_em_palavras(abertos, atrasados, no_atrasado_agora=True):
    """A linha dos avisos pelo QR em aberto num local, sem parecer conta em
    dobro (teste de estresse 4).

    O defeito era de apresentação, não de conta: a "Equipe de hoje" escrevia
    "Atrasado agora: 1 aviso pelo QR" e, logo abaixo, "1 aviso do público em
    aberto · 1 fora do prazo" — o MESMO aviso, com três nomes, parecia dois
    ou três. Os números continuam os mesmos (``abertos`` = todos os avisos em
    aberto; ``atrasados`` = os que passaram do prazo, que são os de "Atrasado
    agora"); a frase passa a dizer que um está dentro do outro:

    * o nome é um só, o da conta única: "aviso pelo QR";
    * os em aberto se dividem em "fora do prazo" e "no prazo ou sem prazo"
      (as duas partes somam o total);
    * os fora do prazo são os mesmos de "Atrasado agora", e a frase diz.

    ``no_atrasado_agora``: a tela mostra esses avisos em "Atrasado agora"?
    (Sem isso, a frase não cita a linha de cima.) Nenhum em aberto → ''."""
    abertos, atrasados = int(abertos or 0), int(atrasados or 0)
    if abertos <= 0:
        return ''
    atrasados = max(0, min(atrasados, abertos))
    um, varios = ROTULOS['avisos']
    total = f'{abertos} {um if abertos == 1 else varios} em aberto'
    if not atrasados:
        return total + (', que não está fora do prazo.' if abertos == 1
                        else ', nenhum fora do prazo.')
    if atrasados == abertos:
        frase = total + (', fora do prazo.' if abertos == 1 else ', todos fora do prazo.')
        if no_atrasado_agora:
            frase += (' É o mesmo aviso de "Atrasado agora", acima: não é outro.'
                      if abertos == 1 else
                      ' São os mesmos avisos de "Atrasado agora", acima: não são outros.')
        return frase
    frase = (f'{total}: {atrasados} fora do prazo e {abertos - atrasados} '
             'no prazo ou sem prazo.')
    if no_atrasado_agora:
        frase += (' O que está fora do prazo é o mesmo aviso de "Atrasado agora", acima: não é outro.'
                  if atrasados == 1 else
                  f' Os {atrasados} fora do prazo são os mesmos avisos de "Atrasado agora", '
                  'acima: não são outros.')
    return frase
