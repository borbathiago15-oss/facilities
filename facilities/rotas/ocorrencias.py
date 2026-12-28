"""Ocorrência do QR público (D47; Q1 a Q3).

* Qualquer pessoa no local lê o QR do banheiro e abre uma reclamação ou
  ocorrência, SEM login: tipo da lista, texto curto e foto opcional. Não se
  pede nem se guarda dado de quem abriu.
* Vira pendência para quem está na rota daquele ponto no turno (escalado
  numa tarefa de hoje ainda em aberto) e alerta o supervisor; sem ninguém
  escalado, alerta o supervisor e o coordenador do local (Q1).
* Prazo por tipo, configurável por cliente; sem valor configurado, vale o
  SLA padrão da categoria (teste de estresse, 27/12/2026 — ``rotas/sla.py``:
  antes ficava sem prazo). ``0`` no cadastro do cliente = sem prazo.
* O responsável do aviso sai da regra única do sistema (regra do dono do
  produto, 27/12/2026 — ``facilities.responsavel.quem_resolve``): quem está
  na rota (no ponto; depois na operação) ou o encarregado da operação. Sem
  nenhum dos dois, o aviso fica "Não atribuído", com o motivo e o que fazer
  na tela, e a gestão (supervisor, coordenador, gerente) é AVISADA para
  atribuir — ela não vira dona do aviso.
* Quem abriu acompanha pelo link com o código de acompanhamento (Q3).
* Bloco do técnico (22/10/2026): o formulário mostra os ITENS do checklist
  ativo do ponto como problemas marcáveis ("Falta papel", "Lixeira cheia";
  ``itens_reportaveis``). Com item marcado, o texto é opcional (menos no
  tipo "outro"). Quem está logado (o cliente do portal, a equipe) fica
  registrado como autor; sem login continua anônimo.
* Reclamação e elogio (27/10/2026): o aviso vai como tarefa "Checar aviso"
  para quem está ESCALADO no ponto no dia (mesmo que a passada dele já
  tenha sido feita); sem ninguém escalado, para o supervisor do local. O
  elogio (1 a 5 estrelas) avisa quem cuida do ponto e a gestão da operação, e
  entra no painel e no relatório do cliente; não é demanda.
* Ciclo do cliente (28/12/2026): quem resolve DECIDE o pedido (``decidir``:
  voltar para limpar, ou não será realizado neste momento), e a página de
  acompanhamento mostra a decisão, a hora e o recado; ao concluir, o recado
  de fechamento também aparece (``para_o_cliente``).
"""
import json
import secrets
import uuid
from datetime import datetime, timedelta

from facilities import nomes, tempo
from facilities.extensions import db
from facilities.rotas.models import (DECISAO_NAO_AGORA, DECISAO_VOLTAR, DECISOES_OCORRENCIA,
                                     MENSAGEM_DA_DECISAO, OCORRENCIA_ABERTA,
                                     OCORRENCIA_EM_ATENDIMENTO, OCORRENCIA_LEGADO,
                                     OCORRENCIA_NAO_REALIZADA, OCORRENCIA_RESOLVIDA,
                                     OCORRENCIAS_EM_ABERTO, PREVISTA, TIPOS_OCORRENCIA_PUBLICA,
                                     TIPO_ITENS_DO_CHECKLIST, TIPO_PEDIDO_DE_LIMPEZA,
                                     ElogioPublico, OcorrenciaPublica, Rota, RotaItem, TarefaDia)

TEXTO_MAX = 300
ITENS_MAX = 30
# Só estes tipos de pergunta viram "problema" que o público marca: texto,
# número, data e escolha não têm um "deu errado" claro.
TIPOS_REPORTAVEIS = ('sim_nao', 'conforme')
# Anônimo: a página já reduz a foto no celular (foto-leve.js); o teto do
# servidor cobre o navegador que não reduziu — uma foto de câmera inteira (até
# 15 MB). O que fica guardado é sempre a versão reduzida (1600 px).
FOTO_MAX = 15 * 1024 * 1024
# O que quem está no local lê quando a foto é recusada: o motivo e o que fazer.
# Nada é gravado; o que já foi marcado e escrito volta na página.
FOTO_VAZIA = ('A foto chegou vazia (0 KB) e o aviso ainda não foi enviado. Tire a foto de novo, '
              'ou toque em Enviar sem escolher foto.')
FOTO_GRANDE = (f'A foto é grande demais (passou de {FOTO_MAX // (1024 * 1024)} MB) e o aviso '
               'ainda não foi enviado. Tire outra foto, ou toque em Enviar sem escolher foto.')
FOTO_ILEGIVEL = ('Não deu para ler a foto (precisa ser uma imagem JPG, PNG ou WEBP, sem defeito) '
                 'e o aviso ainda não foi enviado. Tire outra foto, ou toque em Enviar sem '
                 'escolher foto.')


def _texto(valor):
    """O texto de quem preenche: aparado, no tamanho da coluna e sem o byte
    nulo (o Postgres recusa e sairia erro 500). O que não é texto não vale."""
    if not isinstance(valor, str):
        return None
    return valor.replace('\x00', '').strip()[:TEXTO_MAX] or None


def prazo_minutos(ponto, tipo):
    """O SLA do aviso: o do cliente para a categoria; sem valor, o padrão da
    categoria (``rotas/sla.py``, teste de estresse)."""
    from facilities.rotas import sla
    return sla.prazo_minutos(ponto, tipo)


def itens_reportaveis(ponto):
    """Os itens do checklist ATIVO ligado ao ponto pela rota, como problemas
    que o público marca: [{'codigo', 'rotulo_problema'}]. O rótulo vem do
    campo ``problema`` do item ("Falta papel") ou, sem ele, da pergunta com
    "Problema: " na frente. Dois checklists no mesmo ponto: união, sem
    repetir o código."""
    from facilities.rotas.servico import itens_da_versao
    itens, vistos = [], set()
    q = (RotaItem.query.join(Rota, Rota.id == RotaItem.rota_id)
         .filter(RotaItem.ponto_id == ponto.id, RotaItem.is_active.is_(True),
                 Rota.is_active.is_(True)).order_by(RotaItem.rota_id, RotaItem.ordem))
    for ri in q:
        m = ri.modelo
        if m is None or not m.is_active or m.versao_atual is None:
            continue
        for it in itens_da_versao(m.versao_atual):
            if it.get('tipo') not in TIPOS_REPORTAVEIS or it['codigo'] in vistos:
                continue
            vistos.add(it['codigo'])
            itens.append({'codigo': it['codigo'],
                          'rotulo_problema': it.get('problema') or f'Problema: {it["texto"]}'})
    return itens[:ITENS_MAX]


def _itens_marcados(ponto, brutos):
    """Os códigos marcados que existem no checklist do ponto (os outros são
    ignorados: o formulário é público)."""
    if not brutos:
        return []
    validos = {it['codigo'] for it in itens_reportaveis(ponto)}
    saida = []
    for b in list(brutos)[:ITENS_MAX * 2]:
        cod = str(b or '').strip()[:60]
        if cod in validos and cod not in saida:
            saida.append(cod)
    return saida


def escalado_no_ponto(ponto, agora_utc):
    """Quem cuida do ponto agora (decisão do dono, 27/10/2026): primeiro quem
    ainda tem tarefa aberta ali dentro do turno (a mais próxima); senão, quem
    foi escalado no ponto hoje, mesmo com a passada já feita (a última do
    dia). Sem ninguém escalado, None — e a supervisão recebe."""
    hoje = tempo.local(agora_utc).date()
    aberta = (TarefaDia.query.filter(
        TarefaDia.ponto_id == ponto.id, TarefaDia.status == PREVISTA,
        TarefaDia.data.in_([hoje, hoje - timedelta(days=1)]),
        TarefaDia.fim_do_turno >= agora_utc, TarefaDia.user_id.isnot(None))
        .order_by(TarefaDia.previsto_para).first())
    if aberta is not None:
        return aberta.user_id
    do_dia = (TarefaDia.query.filter(TarefaDia.ponto_id == ponto.id, TarefaDia.data == hoje,
                                     TarefaDia.user_id.isnot(None))
              .order_by(TarefaDia.previsto_para.desc()).first())
    return do_dia.user_id if do_dia is not None else None


def _destinatarios(ponto, responsavel_id):
    """Quem acompanha o local: o supervisor; sem ninguém escalado no ponto,
    também o coordenador (Q1)."""
    from facilities.core.hierarquia import carteira
    from facilities.core.models import User
    papeis = ('supervisor',) if responsavel_id else ('supervisor', 'pleno')
    acompanham = set()
    for u in User.query.filter(User.role.in_(papeis), User.is_active.is_(True),
                               User.is_deleted.is_(False)):
        cart = carteira(u)
        if cart is not None and ponto.client_id in cart:
            acompanham.add(u.id)
    return acompanham


def abrir(ponto, tipo, texto, foto=None, agora_utc=None, itens=None, autor=None):
    """``itens``: códigos do checklist marcados (``itens_reportaveis``);
    ``autor``: quem está logado, ou None (anônimo)."""
    from facilities.core import push
    from facilities.core.rotas import avisar as avisar_no_sino
    from facilities.rotas.servico import RegraDaRota
    agora_utc = agora_utc or datetime.utcnow()
    if not ponto.is_active:
        raise RegraDaRota('Este ponto não recebe mais ocorrências.', 409)
    texto = _texto(texto)
    marcados = _itens_marcados(ponto, itens)
    # Sem tipo escolhido (a página do QR com checklist não pergunta): os itens
    # marcados dão o tipo; só texto é "outro"; nada marcado nem escrito, erro.
    if not tipo:
        tipo = TIPO_ITENS_DO_CHECKLIST if marcados else ('outro' if texto else None)
    if tipo not in TIPOS_OCORRENCIA_PUBLICA:
        raise RegraDaRota('Marque o que está acontecendo ou escreva em poucas palavras.')
    if tipo == 'outro' and not texto:
        raise RegraDaRota('Conte em poucas palavras o que está acontecendo.')
    autor_id = getattr(autor, 'id', None) if getattr(autor, 'is_authenticated', False) else None
    oc = OcorrenciaPublica(ponto_id=ponto.id, client_id=ponto.client_id, tipo=tipo, texto=texto,
                           token=secrets.token_urlsafe(16), criada_em=agora_utc,
                           status=OCORRENCIA_ABERTA,
                           itens_json=json.dumps(marcados) if marcados else None,
                           autor_id=autor_id)
    minutos = prazo_minutos(ponto, tipo)
    if minutos:
        oc.prazo = agora_utc + timedelta(minutes=minutos)
    if foto is not None and getattr(foto, 'filename', ''):
        _guardar_foto(oc, foto)
    if marcados:
        oc.resumo = ', '.join(rotulos_dos_itens(oc, ponto))[:300]
        if tipo == TIPO_PEDIDO_DE_LIMPEZA:
            # O pedido de limpeza continua com o nome dele na fila, mesmo
            # quando a pessoa também marcou itens do checklist.
            oc.resumo = f'{TIPOS_OCORRENCIA_PUBLICA[tipo]}: {oc.resumo}'[:300]
    # O dono do aviso é quem RESOLVE (``facilities.responsavel``): quem está
    # na rota ou o encarregado da operação. Sem nenhum dos dois, o aviso nasce
    # sem responsável — a tela diz "Não atribuído" — e a gestão é avisada
    # para atribuir. O aviso da hora vai ao campo para quem está escalado no
    # ponto e para o dono (o encarregado que assumiu sem estar na rota).
    from facilities import responsavel
    from facilities.rotas import sla
    escalado, oc.responsavel_id = sla.responsavel_automatico(ponto, agora_utc)
    db.session.add(oc)
    db.session.flush()
    na_rota = {uid for uid in (escalado, oc.responsavel_id) if uid}
    acompanham = _destinatarios(ponto, escalado)
    titulo = f'Checar aviso: {oc.titulo}'[:200]
    onde = nomes.onde(ponto, com_operacao=True)
    # Quem está na rota é um ASG sem acesso próprio: ele resolve, mas não
    # recebe aviso no celular — o encarregado é avisado para passar o recado.
    sem_acesso = (None if oc.responsavel_id else
                  responsavel.quem_resolve(ponto.client_id, agora_utc, ponto=ponto).sem_acesso)
    if sem_acesso is not None:
        acompanham |= {u.id for u in responsavel.encarregados_da_operacao(ponto.client_id)}
        onde = (f'{onde} — com {sem_acesso.nome}, que não recebe aviso no celular: '
                'avise na operação')[:300]
    elif not oc.responsavel_id:
        onde = f'{onde} — sem responsável: atribua a alguém da operação'[:300]
    link_campo = f'/app/turno?ponto={ponto.codigo_qr}'
    link_gestao = f'/rotas/locais/{ponto.client_id}/dia'
    avisados = set()
    if na_rota:
        quem = avisar_no_sino(na_rota, titulo, onde, link_campo, tipo='ocorrencia',
                              client_id=ponto.client_id)
        push.avisar_ao_gravar(quem, titulo, onde, link_campo, marca=f'ocorrencia-{oc.id}')
        avisados |= quem
    so_gestao = acompanham - na_rota
    quem = avisar_no_sino(so_gestao, titulo, onde, link_gestao, tipo='ocorrencia',
                          client_id=ponto.client_id)
    push.avisar_ao_gravar(quem, titulo, onde, link_gestao, marca=f'ocorrencia-{oc.id}')
    avisados |= quem
    if not avisados:
        # Ninguém da rota nem da supervisão recebeu (o local só tem o gerente,
        # ou a equipe ainda não aceitou o convite): o pedido de limpeza pelo
        # QR ficava sem aviso no sino de NINGUÉM (teste 360-3) — e o alerta
        # fixo do administrador também não aparecia, porque para ele o local
        # "tem quem avisar" (o gerente). Agora o aviso sobe para a gestão do
        # local, a mesma lista do "Novo chamado". Sem ninguém nela, vale o
        # alerta fixo do administrador (``chamados/sem_aviso.py``).
        from facilities.chamados.servico import avisados_de_chamado_novo
        gestao = set(avisados_de_chamado_novo(ponto.client_id)) - na_rota - so_gestao
        quem = avisar_no_sino(gestao, titulo, onde, link_gestao, tipo='ocorrencia',
                              client_id=ponto.client_id)
        push.avisar_ao_gravar(quem, titulo, onde, link_gestao, marca=f'ocorrencia-{oc.id}')
    return oc


def _foto_conferida(foto):
    """``(dados, extensão)`` da foto pronta para guardar (conferida e
    reduzida), ou a recusa com o motivo (``FOTO_*``). Arquivo estragado que
    passa pelo cabeçalho também é recusado aqui, e não vira erro 500."""
    from flask import current_app
    from facilities.core.anexos import (ANEXO_ASSINATURA, ArquivoVazio, exigir_conteudo,
                                        imagem_aceitavel, reduzir_imagem)
    from facilities.rotas.servico import RegraDaRota
    nome = (foto.filename or '').lower()
    ext = nome.rsplit('.', 1)[-1] if '.' in nome else 'jpg'
    ext = 'jpg' if ext == 'jpeg' else ext
    dados = foto.read(FOTO_MAX + 1)
    try:
        exigir_conteudo(dados)
    except ArquivoVazio:
        raise RegraDaRota(FOTO_VAZIA)
    if len(dados) > FOTO_MAX:
        raise RegraDaRota(FOTO_GRANDE)
    if ext not in ('jpg', 'png', 'webp') or \
            not any(dados.startswith(a) for a in ANEXO_ASSINATURA[ext]) or \
            not imagem_aceitavel(dados, ext):
        raise RegraDaRota(FOTO_ILEGIVEL)
    try:
        return reduzir_imagem(dados, ext)
    except Exception as erro:            # noqa: BLE001 — foto cortada ou estragada
        current_app.logger.warning('foto do QR público não abriu: %s: %s',
                                   type(erro).__name__, erro)
        raise RegraDaRota(FOTO_ILEGIVEL)


def _guardar_foto(oc, foto):
    from facilities.core import pos_commit
    from facilities.core.anexos import ANEXO_TIPOS, FalhaNoArmazenamento, subir
    dados, ext = _foto_conferida(foto)
    # A foto sobe antes da linha, com a conexão devolvida ao pool; se a
    # gravação for desfeita, ela é apagada. Armazenamento fora do ar: o aviso
    # entra SEM a foto (o recado de quem passou não se perde) — auditoria,
    # Fase 4.
    chave = f'ocorrencias/{uuid.uuid4().hex}.{ext}'
    pos_commit.soltar_conexao()
    try:
        subir(chave, dados, ANEXO_TIPOS[ext])
    except FalhaNoArmazenamento:
        oc.foto_nao_guardada = True
        return
    oc.foto_key, oc.foto_mime = chave, ANEXO_TIPOS[ext]


def rotulos_dos_itens(oc, ponto=None):
    """Os rótulos ("Falta papel") dos itens marcados numa ocorrência, sem o
    "Problema: " da frente (na tela do gestor e do técnico ele sobra)."""
    marcados = oc.itens
    if not marcados:
        return []
    por_codigo = {it['codigo']: it['rotulo_problema']
                  for it in itens_reportaveis(ponto or oc.ponto)}
    return [_sem_prefixo(por_codigo.get(c, c)) for c in marcados]


def _sem_prefixo(rotulo):
    return rotulo[len('Problema: '):] if rotulo.startswith('Problema: ') else rotulo


def _recusar_legado(oc):
    """O aviso tirado da fila como legado (``rotas/saneamento``) não é
    atendido nem resolvido por engano: primeiro volta à fila."""
    from facilities.rotas.servico import RegraDaRota
    if oc.status == OCORRENCIA_LEGADO:
        raise RegraDaRota('Este aviso foi encerrado como legado no saneamento. Para atender, '
                          'reabra os legados na tela de Demandas.', 409)


def _recusar_encerrado(oc):
    """O aviso que já teve desfecho (concluído, respondido como "não será
    realizado" ou legado) não é atendido, decidido nem concluído de novo."""
    from facilities.rotas.servico import RegraDaRota
    if oc.status == OCORRENCIA_RESOLVIDA:
        raise RegraDaRota('Esta ocorrência já foi resolvida.', 409)
    if oc.status == OCORRENCIA_NAO_REALIZADA:
        raise RegraDaRota('Este aviso já foi respondido como "não será realizado neste momento". '
                          'Se for preciso fazer, registre um novo aviso pelo QR do local.', 409)
    _recusar_legado(oc)


def decidir(oc, user, decisao, recado=None, agora_utc=None, assumido=None):
    """A decisão de quem resolve sobre o pedido (28/12/2026): voltar para
    limpar (segue em atendimento) ou não será realizado neste momento (pede o
    motivo e encerra, sem dizer que foi limpo). Quem pediu lê a decisão, a
    hora e o recado na página de acompanhamento."""
    from facilities.rotas.servico import RegraDaRota
    decisao = decisao if isinstance(decisao, str) else ''
    if decisao not in DECISOES_OCORRENCIA:
        raise RegraDaRota('Escolha "Voltar para limpar" ou "Não será realizado neste momento".')
    _recusar_encerrado(oc)
    recado = _texto(recado)
    if decisao == DECISAO_NAO_AGORA and not recado:
        raise RegraDaRota('Escreva em poucas palavras o motivo: quem fez o pedido vai ler.')
    agora_utc = agora_utc or datetime.utcnow()
    if decisao == DECISAO_VOLTAR:
        if oc.status == OCORRENCIA_ABERTA:
            oc.atendida_por, oc.atendida_em = user.id, agora_utc
            oc.atendida_assumido = assumido
        oc.status = OCORRENCIA_EM_ATENDIMENTO
    else:
        oc.status = OCORRENCIA_NAO_REALIZADA
    oc.decisao, oc.decisao_em, oc.decisao_por = decisao, agora_utc, user.id
    oc.decisao_assumido = assumido
    oc.mensagem_cliente = recado or MENSAGEM_DA_DECISAO[decisao]
    return oc


def atender(oc, user, agora_utc=None, assumido=None):
    """``assumido``: quem está operando o celular compartilhado."""
    _recusar_encerrado(oc)
    if oc.status == OCORRENCIA_ABERTA:
        oc.status = OCORRENCIA_EM_ATENDIMENTO
        oc.atendida_por = user.id
        oc.atendida_em = agora_utc or datetime.utcnow()
        oc.atendida_assumido = assumido
    return oc


def resolver(oc, user, resolucao='', agora_utc=None, assumido=None):
    """Conclui o aviso. O que for escrito em ``resolucao`` é o recado de
    fechamento: fica no histórico e quem fez o pedido lê no acompanhamento."""
    _recusar_encerrado(oc)
    agora_utc = agora_utc or datetime.utcnow()
    if oc.status == OCORRENCIA_ABERTA:
        oc.atendida_por, oc.atendida_em = user.id, agora_utc
        oc.atendida_assumido = assumido
    oc.status = OCORRENCIA_RESOLVIDA
    oc.resolvida_por, oc.resolvida_em = user.id, agora_utc
    oc.resolvida_assumido = assumido
    oc.resolucao = _texto(resolucao)
    # Sem decisão, o campo do recado marca que este fechamento é para quem pediu
    # (``para_o_cliente``). Com decisão, o recado dela fica guardado como está.
    if oc.resolucao and not oc.decisao:
        oc.mensagem_cliente = oc.resolucao
    return oc


def abertas(client_ids):
    """As ocorrências em aberto dos locais, com ponto → ambiente → setor →
    local já carregados: a tela escreve o nome do local em cada linha, e sem
    isso seriam quatro consultas por ocorrência."""
    from sqlalchemy.orm import joinedload
    from facilities.cadastros.models import Ambiente, PontoInspecao, Setor
    return (OcorrenciaPublica.query
            .options(joinedload(OcorrenciaPublica.ponto)
                     .joinedload(PontoInspecao.ambiente)
                     .joinedload(Ambiente.setor)
                     .joinedload(Setor.local),
                     joinedload(OcorrenciaPublica.responsavel),
                     joinedload(OcorrenciaPublica.quem_atendeu))
            .filter(OcorrenciaPublica.client_id.in_(list(client_ids) or [-1]),
                    OcorrenciaPublica.status.in_(OCORRENCIAS_EM_ABERTO))
            .order_by(OcorrenciaPublica.criada_em).all())


def para_o_cliente(oc):
    """O que quem fez o pedido lê sobre ele: a decisão (qual, quando e o
    recado) e, concluído, o recado de fechamento.

    A anotação dos avisos concluídos antes desta regra (``resolucao`` sem
    decisão nem ``mensagem_cliente``) era interna e não aparece."""
    concluido = oc.status == OCORRENCIA_RESOLVIDA and oc.resolvida_em is not None
    fechamento = (oc.resolucao if concluido and oc.resolucao
                  and (oc.decisao or oc.mensagem_cliente == oc.resolucao) else None)
    decisao = None
    if oc.decisao and oc.decisao_em:
        decisao = {'rotulo': DECISOES_OCORRENCIA.get(oc.decisao, oc.decisao),
                   'quando': oc.decisao_em,
                   'recado': oc.mensagem_cliente or MENSAGEM_DA_DECISAO.get(oc.decisao)}
    return {'decisao': decisao, 'recado_fechamento': fechamento,
            'concluido_em': oc.resolvida_em if concluido else None}


def historico(oc, com_nomes=True):
    """O que aconteceu com o aviso, em ordem (teste 360-2): recebido, em
    atendimento, a decisão de quem resolve e o desfecho — com a hora de cada
    passo. O pedido fica ABERTO até a equipe concluir ou responder que não
    será realizado; é isto que a página de acompanhamento, as Demandas e a
    tela do dia mostram.

    ``com_nomes=False`` é a página pública: quem pediu vê os passos e as
    horas, sem o nome de ninguém da equipe (o recado para ele aparece à
    parte, por ``para_o_cliente``)."""
    def por(nome):
        return f'por {nome}' if (com_nomes and nome) else 'pela equipe'

    passos = [{'quando': oc.criada_em, 'passo': 'recebido',
               'texto': 'Recebido pelo QR'}]
    # "Voltar para limpar" num aviso ainda não pego já é o começo do
    # atendimento: um passo só, o da decisão.
    if oc.atendida_em and oc.atendida_em != oc.decisao_em:
        passos.append({'quando': oc.atendida_em, 'passo': 'em_atendimento',
                       'texto': f'Em atendimento {por(oc.atendeu_nome)}'})
    if oc.decisao and oc.decisao_em:
        recado = para_o_cliente(oc)['decisao']['recado']
        passos.append({'quando': oc.decisao_em, 'passo': 'decisao',
                       'texto': f'{DECISOES_OCORRENCIA.get(oc.decisao, oc.decisao)} — decidido '
                                f'{por(oc.decidiu_nome)}' + (f': {recado}' if com_nomes else '')})
    if oc.status == OCORRENCIA_RESOLVIDA and oc.resolvida_em:
        anotacao = f': {oc.resolucao}' if (com_nomes and oc.resolucao) else ''
        passos.append({'quando': oc.resolvida_em, 'passo': 'resolvida',
                       'texto': f'Concluído {por(oc.resolveu_nome)}{anotacao}'})
    if oc.status == OCORRENCIA_LEGADO and oc.resolvida_em:
        # O aviso antigo tirado da fila no saneamento (teste de estresse 2):
        # o passo fica no histórico, dito como é — não foi atendido.
        passos.append({'quando': oc.resolvida_em, 'passo': 'legado',
                       'texto': 'Encerrado como legado, sem atendimento (aviso antigo, sem '
                                f'prazo e sem responsável) {por(oc.resolveu_nome)}'})
    return passos


def atrasada(oc, agora_utc=None):
    return bool(oc.prazo and oc.status in OCORRENCIAS_EM_ABERTO
                and (agora_utc or datetime.utcnow()) > oc.prazo)


# ── Elogio ────────────────────────────────────────────────────────────────

def elogiar(ponto, nota, texto, agora_utc=None, autor=None):
    """Registra o elogio (1 a 5 estrelas) e avisa quem cuida do ponto no dia
    — reconhecimento direto para a equipe — e a gestão da operação
    (28/12/2026: ela também precisa saber). O elogio aparece ainda no painel
    e no relatório do mês."""
    from facilities.chamados.servico import avisados_de_chamado_novo
    from facilities.core import push
    from facilities.core.rotas import avisar as avisar_no_sino
    from facilities.rotas.servico import RegraDaRota
    agora_utc = agora_utc or datetime.utcnow()
    if not ponto.is_active:
        raise RegraDaRota('Este ponto não recebe mais avaliações.', 409)
    try:
        nota = int(nota)
    except (TypeError, ValueError):
        nota = 0
    if nota not in (1, 2, 3, 4, 5):
        raise RegraDaRota('Toque em uma estrela para dar a nota, de 1 a 5 estrelas, e envie de novo.')
    autor_id = getattr(autor, 'id', None) if getattr(autor, 'is_authenticated', False) else None
    el = ElogioPublico(ponto_id=ponto.id, client_id=ponto.client_id, nota=nota,
                       texto=_texto(texto), criado_em=agora_utc,
                       responsavel_id=escalado_no_ponto(ponto, agora_utc), autor_id=autor_id)
    db.session.add(el)
    db.session.flush()
    titulo = f'Elogio: {nota} de 5 estrelas'
    onde = nomes.onde(ponto, com_operacao=True)
    if el.texto:
        onde = f'{onde} — "{el.texto}"'[:300]
    da_rota = {el.responsavel_id} if el.responsavel_id else set()
    # A gestão da operação é a mesma lista do "Novo chamado": quem cuida dela
    # pela hierarquia (nunca quem só tem "todos os contratos").
    gestao = set(avisados_de_chamado_novo(ponto.client_id)) - da_rota
    for quem_avisar, link in ((da_rota, '/app/'),
                              (gestao, f'/rotas/locais/{ponto.client_id}/dia')):
        quem = avisar_no_sino(quem_avisar, titulo, onde, link, tipo='elogio',
                              client_id=ponto.client_id)
        push.avisar_ao_gravar(quem, titulo, onde, link, marca=f'elogio-{el.id}')
    return el


def media_dos_elogios(client_ids, de_utc=None, ate_utc=None):
    """{local: (média, quantos)} dos elogios do período, numa consulta só."""
    q = db.session.query(ElogioPublico.client_id, db.func.avg(ElogioPublico.nota),
                         db.func.count(ElogioPublico.id)).filter(
        ElogioPublico.client_id.in_(list(client_ids) or [-1]))
    if de_utc is not None:
        q = q.filter(ElogioPublico.criado_em >= de_utc)
    if ate_utc is not None:
        q = q.filter(ElogioPublico.criado_em < ate_utc)
    return {cid: (round(float(m), 1), n)
            for cid, m, n in q.group_by(ElogioPublico.client_id)}


def do_periodo(client_ids, situacao=None, limite=300):
    """Os avisos dos locais para a aba "Avisos pelo QR" das cobranças: os em
    aberto primeiro, depois os resolvidos, mais novos antes."""
    from sqlalchemy.orm import joinedload
    from facilities.cadastros.models import Ambiente, PontoInspecao, Setor
    q = (OcorrenciaPublica.query
         .options(joinedload(OcorrenciaPublica.ponto)
                  .joinedload(PontoInspecao.ambiente)
                  .joinedload(Ambiente.setor)
                  .joinedload(Setor.local),
                  joinedload(OcorrenciaPublica.responsavel))
         .filter(OcorrenciaPublica.client_id.in_(list(client_ids) or [-1])))
    if situacao:
        q = q.filter(OcorrenciaPublica.status == situacao)
    return (q.order_by(OcorrenciaPublica.status.notin_(OCORRENCIAS_EM_ABERTO),
                       OcorrenciaPublica.criada_em.desc()).limit(limite).all())
