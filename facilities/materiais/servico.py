"""As regras de materiais (Fase 7). O commit é de quem chama.

* Catálogo: nome único, unidade obrigatória, preço OPCIONAL (F7-1). Quem
  cuida do catálogo é a gestão.
* Estoque por operação: entrada e ajuste são da gestão; consumo é de quem
  executa (aplicativo, site ou na OS). O saldo nunca fica negativo, salvo
  com autorização da GESTÃO DA OPERAÇÃO e justificativa (F7-2).
* Pedido de insumo: um aviso do posto à gestão da operação, com prazo de
  48 h (ou o do cliente); a compra é em outro sistema — aqui a gestão só
  marca que viu (F7-3). Sem ninguém para receber, o pedido fica registrado,
  quem pediu fica sabendo e os administradores são alertados (teste 360).
  A gestão também pede a reposição pelo site, do próprio alerta de estoque
  (28/12/2026): é o MESMO pedido, na mesma lista.
* Reposição (28/12/2026): saldo zerado (ou negativo) sempre pede reposição;
  saldo igual ou abaixo do mínimo (``EstoqueMinimo``, por operação e
  material) também. Quando uma saída leva o material a esse ponto, a gestão
  da operação é avisada UMA vez: enquanto ele continuar lá, os próximos
  consumos não repetem o aviso; reposto e gasto de novo, avisa de novo.
* Custo operacional = soma do valor dos CONSUMOS no período, por operação,
  cliente e estado. Supervisor, gestão e diretoria veem; cliente, encarregado
  e técnico, não (F7-4). Nunca alimenta o DRE (D37). Consumo de material sem
  preço NÃO entra na soma: o total diz que é parcial e quantos ficaram fora.
  Operação de teste fica fora das somas (``facilities/de_teste.py``).
"""
from collections import OrderedDict
from datetime import datetime, timedelta
from decimal import ROUND_HALF_UP, Decimal, InvalidOperation

from facilities import de_teste, nomes, tempo, textos
from facilities.extensions import db
from facilities.core.acesso import ID_MAXIMO
from facilities.core.models import Client
from facilities.materiais.models import (AJUSTE, CONSUMO, ENTRADA, PEDIDO_ABERTO, PEDIDO_VISTO,
                                         SAIDA, Consumo, EstoqueMinimo, Material,
                                         MovimentoEstoque, PedidoInsumo, fmt_qtd)

PERFIS_QUE_VEEM_CUSTO = ('master', 'gerente', 'pleno', 'supervisor', 'visualizador')
PERFIS_QUE_CONSOMEM = ('encarregado', 'asg', 'tecnico', 'supervisor', 'pleno', 'gerente',
                       'master')
PRAZO_PEDIDO_PADRAO_H = 48
JANELA_DE_REENVIO = timedelta(minutes=2)   # o mesmo pedido de novo é o mesmo pedido
CENTAVO = Decimal('0.01')
MILESIMO = Decimal('0.001')
MAX_QTD = Decimal('999999999.999')


class RegraDoMaterial(ValueError):
    def __init__(self, mensagem, codigo=400):
        super().__init__(mensagem)
        self.mensagem = mensagem
        self.codigo = codigo


def ve_custo(user):
    return user._effective_role() in PERFIS_QUE_VEEM_CUSTO


def _id(dados, campo):
    """O id que veio da tela; 0 quando não é um id (texto, vazio ou um
    número que não cabe na coluna — registro que não existe)."""
    bruto = str(dados.get(campo) or '').strip()
    if not bruto.isdecimal() or len(bruto) > 10 or int(bruto) > ID_MAXIMO:
        return 0
    return int(bruto)


def _texto(dados, campo, limite=300):
    """O texto digitado, aparado e cortado no tamanho da coluna, sem o byte
    nulo (o Postgres recusa e a tela mostraria erro 500)."""
    return str(dados.get(campo) or '').replace('\x00', '').strip()[:limite] or None


def _material_ativo(dados, frase='Escolha um material do catálogo.'):
    mat = db.session.get(Material, _id(dados, 'material_id'))
    if mat is None or not mat.is_active:
        raise RegraDoMaterial(frase)
    return mat


def decimal_de(bruto, rotulo, casas=MILESIMO, positivo=True, obrigatorio=True):
    """ "1,5" ou "1.5" → Decimal('1.500'). Aceita a vírgula de quem digita."""
    texto = str(bruto if bruto is not None else '').strip().replace(' ', '')
    if not texto:
        if obrigatorio:
            raise RegraDoMaterial(f'Informe {rotulo}.')
        return None
    if ',' in texto:
        texto = texto.replace('.', '').replace(',', '.')
    try:
        valor = Decimal(texto).quantize(casas, rounding=ROUND_HALF_UP)
    except InvalidOperation:
        raise RegraDoMaterial(f'{rotulo[0].upper()}{rotulo[1:]}: use só números (ex.: 1,5).')
    if not valor.is_finite() or abs(valor) > MAX_QTD:
        raise RegraDoMaterial(f'{rotulo[0].upper()}{rotulo[1:]}: número grande demais.')
    if positivo and valor <= 0:
        raise RegraDoMaterial(f'{rotulo[0].upper()}{rotulo[1:]}: precisa ser maior que zero.')
    return valor


def reais(v):
    """Decimal → "R$ 1.234,56"."""
    if v is None:
        return '—'
    q = Decimal(v).quantize(CENTAVO, rounding=ROUND_HALF_UP)
    inteiro, _, cent = f'{abs(q):,.2f}'.partition('.')
    return ('-' if q < 0 else '') + 'R$ ' + inteiro.replace(',', '.') + ',' + cent


# ── Catálogo ──────────────────────────────────────────────────────────────

def salvar_material(mat, dados):
    nome = (dados.get('nome') or '').strip()[:120]
    unidade = (dados.get('unidade') or '').strip()[:20]
    if not nome or not unidade:
        raise RegraDoMaterial('Informe o nome do material e a unidade (ex.: L, kg, un, cx).')
    outro = Material.query.filter(db.func.lower(Material.nome) == nome.lower()).first()
    if outro is not None and (mat is None or outro.id != mat.id):
        raise RegraDoMaterial('Já existe um material com este nome.')
    preco = decimal_de(dados.get('preco_unitario'), 'o preço', CENTAVO, obrigatorio=False)
    mat = mat or Material()
    mat.nome, mat.unidade, mat.preco_unitario = nome, unidade, preco
    if mat.id is None:
        db.session.add(mat)
    db.session.flush()
    return mat


# ── Estoque ───────────────────────────────────────────────────────────────

def saldo(client_id, material_id):
    total = (db.session.query(db.func.coalesce(db.func.sum(MovimentoEstoque.quantidade), 0))
             .filter(MovimentoEstoque.client_id == client_id,
                     MovimentoEstoque.material_id == material_id).scalar())
    return Decimal(total).quantize(MILESIMO)


def saldos(client_id):
    """{material_id: saldo} do local (só os que já tiveram movimento)."""
    linhas = (db.session.query(MovimentoEstoque.material_id,
                               db.func.sum(MovimentoEstoque.quantidade))
              .filter(MovimentoEstoque.client_id == client_id)
              .group_by(MovimentoEstoque.material_id).all())
    return {m: Decimal(q).quantize(MILESIMO) for m, q in linhas}


def e_gestor_do_contrato(user, client_id):
    from facilities.chamados.servico import gestores_do_contrato
    return user._effective_role() == 'master' or user.id in gestores_do_contrato(client_id)


def _travar(client_id):
    """Dois consumos ao mesmo tempo no mesmo local esperam um ao outro (o
    saldo conferido é o de agora). No SQLite (testes) a cláusula é ignorada."""
    db.session.execute(db.select(Client.id).where(Client.id == client_id)
                       .with_for_update(key_share=True))


def _carteira(user, client_id):
    from facilities.core.acesso import allowed_client_ids_or_none
    permitidos = allowed_client_ids_or_none(user)
    if permitidos is not None and client_id not in permitidos:
        raise RegraDoMaterial('Este local não está entre os seus.', 403)


def movimentar(user, local, dados, tipo, agora_utc=None, chamado=None, rota=None):
    """Lança entrada, consumo, saída ou ajuste. → o movimento."""
    agora_utc = agora_utc or datetime.utcnow()
    _carteira(user, local.id)
    if tipo in (ENTRADA, AJUSTE, SAIDA) and not user.e_gestao():
        raise RegraDoMaterial('Entrada, saída e ajuste de estoque são da gestão.', 403)
    if tipo == CONSUMO and user._effective_role() not in PERFIS_QUE_CONSOMEM:
        raise RegraDoMaterial('Seu perfil não lança consumo.', 403)
    mat = _material_ativo(dados)
    if tipo == AJUSTE:
        qtd = decimal_de(dados.get('quantidade'), 'a quantidade', positivo=False)
        if qtd == 0:
            raise RegraDoMaterial('Ajuste de zero não muda nada.')
    else:
        qtd = decimal_de(dados.get('quantidade'), 'a quantidade')
    delta = qtd if tipo in (ENTRADA, AJUSTE) else -qtd
    motivo = _texto(dados, 'motivo')
    if tipo in (SAIDA, AJUSTE) and not motivo:
        raise RegraDoMaterial('Diga o motivo (ex.: produto vencido, contagem do inventário).')
    _travar(local.id)
    autorizado = None
    if delta < 0:
        atual = saldo(local.id, mat.id)
        if atual + delta < 0:
            if not dados.get('autorizar_negativo'):
                raise RegraDoMaterial(
                    f'Saldo insuficiente: há {fmt_qtd(atual)} {mat.unidade} de {mat.nome} nesta '
                    'operação. Peça reposição — ou a gestão da operação autoriza o saldo '
                    'negativo.', 409)
            if not e_gestor_do_contrato(user, local.id):
                raise RegraDoMaterial('Só a gestão da operação autoriza saldo negativo.', 403)
            if not motivo:
                raise RegraDoMaterial('Para deixar o saldo negativo, escreva a justificativa.')
            autorizado = user.id
    preco = mat.preco_unitario
    valor = (abs(delta) * preco).quantize(CENTAVO, rounding=ROUND_HALF_UP) \
        if preco is not None else None
    mov = MovimentoEstoque(client_id=local.id, material_id=mat.id, tipo=tipo, quantidade=delta,
                           preco_unitario=preco, valor=valor,
                           data=tempo.local(agora_utc).date(), motivo=motivo,
                           autorizado_por=autorizado, user_id=user.id, criado_em=agora_utc)
    db.session.add(mov)
    db.session.flush()
    if tipo == CONSUMO:
        db.session.add(Consumo(movimento_id=mov.id, client_id=local.id,
                               chamado_id=chamado.id if chamado else None,
                               rota_id=rota.id if rota else None))
        db.session.flush()
    if delta < 0:
        avisar_reposicao(user, local, mat, antes=atual, depois=atual + delta)
    return mov


def _operando(user, local, dados):
    """Celular compartilhado: quem estava com o aparelho no envio (ou None:
    a conta). A recusa sai como as outras recusas do material."""
    from facilities.rotas import celular
    from facilities.rotas.servico import RegraDaRota
    try:
        return celular.resolver(user, local.id, dados)
    except RegraDaRota as erro:
        raise RegraDoMaterial(erro.mensagem, erro.codigo)


def consumir(user, local, dados, agora_utc=None):
    """O consumo do aplicativo / site: ligado a uma OS ou a uma rota do local
    (opcional)."""
    from facilities.chamados.models import STATUS_ENCERRADOS, Chamado
    from facilities.rotas.models import Rota
    chamado = rota = None
    if _id(dados, 'chamado_id'):
        chamado = db.session.get(Chamado, _id(dados, 'chamado_id'))
        if chamado is None or chamado.client_id != local.id:
            raise RegraDoMaterial('Escolha uma ordem de serviço desta operação.')
        if chamado.status in STATUS_ENCERRADOS:
            raise RegraDoMaterial(f'A ordem {chamado.numero} já está encerrada.', 409)
    if _id(dados, 'rota_id'):
        rota = db.session.get(Rota, _id(dados, 'rota_id'))
        if rota is None or rota.client_id != local.id:
            raise RegraDoMaterial('Escolha uma rota desta operação.')
    assumido = _operando(user, local, dados)
    mov = movimentar(user, local, dados, CONSUMO, agora_utc, chamado=chamado, rota=rota)
    mov.assumido = assumido
    return mov


def consumos_do_chamado(chamado_id):
    return (Consumo.query.filter_by(chamado_id=chamado_id)
            .join(MovimentoEstoque, MovimentoEstoque.id == Consumo.movimento_id)
            .order_by(MovimentoEstoque.criado_em).all())


# ── Reposição: o mínimo, o alerta e o aviso ───────────────────────────────

ZERADO = 'Zerado'
# O aviso no sino de que um material chegou ao ponto de repor.
TIPO_ESTOQUE_BAIXO = 'estoque_baixo'


def minimos(client_id):
    """{material_id: mínimo} da operação (só os que têm mínimo definido)."""
    return {x.material_id: Decimal(x.minimo).quantize(MILESIMO)
            for x in EstoqueMinimo.query.filter_by(client_id=client_id)}


def minimo_de(client_id, material_id):
    linha = EstoqueMinimo.query.filter_by(client_id=client_id, material_id=material_id).first()
    return Decimal(linha.minimo).quantize(MILESIMO) if linha is not None else None


def alerta_do_saldo(saldo_atual, minimo=None):
    """O que a tela escreve ao lado do saldo que pede reposição, ou ``None``.
    Zero (ou negativo) alerta sempre; o mínimo, só onde foi definido."""
    if saldo_atual <= 0:
        return ZERADO
    if minimo is not None and saldo_atual <= minimo:
        return f'Abaixo do mínimo (mínimo {fmt_qtd(minimo)})'
    return None


def sugestao_de_reposicao(saldo_atual, minimo):
    """Quanto falta para o saldo voltar ao mínimo (``None``: sem mínimo, ou
    já no mínimo — quem pede escreve a quantidade, se quiser)."""
    if minimo is None or minimo <= saldo_atual:
        return None
    return minimo - saldo_atual


def definir_minimo(user, local, dados, agora_utc=None):
    """Grava (ou tira, com o campo vazio ou zero) o mínimo de um material na
    operação. A mesma porta de quem movimenta o estoque: a gestão, na
    carteira dela. → ``(material, mínimo ou None)``."""
    _carteira(user, local.id)
    if not user.e_gestao():
        raise RegraDoMaterial('O estoque mínimo é definido pela gestão.', 403)
    mat = _material_ativo(dados)
    minimo = decimal_de(dados.get('minimo'), 'o mínimo', positivo=False, obrigatorio=False)
    if minimo is not None and minimo < 0:
        raise RegraDoMaterial('O mínimo: não pode ser menor que zero. Deixe em branco para '
                              'tirar o mínimo.')
    _travar(local.id)
    linha = EstoqueMinimo.query.filter_by(client_id=local.id, material_id=mat.id).first()
    if not minimo:
        if linha is not None:
            db.session.delete(linha)
            db.session.flush()
        return mat, None
    if linha is None:
        linha = EstoqueMinimo(client_id=local.id, material_id=mat.id)
        db.session.add(linha)
    linha.minimo, linha.atualizado_por = minimo, user.id
    linha.atualizado_em = agora_utc or datetime.utcnow()
    db.session.flush()
    return mat, minimo


def avisar_reposicao(autor, local, mat, antes, depois):
    """Avisa a gestão da operação quando ESTA saída leva o material ao ponto
    de repor. Só na passagem de um lado para o outro: enquanto o saldo
    continuar zerado ou abaixo do mínimo, os próximos consumos não repetem o
    aviso (o saldo anterior já pedia reposição); reposto e gasto de novo,
    avisa de novo. Sem gestão ativa, os administradores são alertados.
    → os ids avisados."""
    from facilities.chamados.servico import gestores_do_contrato
    from facilities.core import push
    from facilities.core.rotas import avisar
    minimo = minimo_de(local.id, mat.id)
    if alerta_do_saldo(antes, minimo) or not alerta_do_saldo(depois, minimo):
        return set()
    titulo = nomes.juntar('Estoque para repor', local.name)
    texto = (f'{mat.nome}: {alerta_do_saldo(depois, minimo).lower()}. Saldo agora: '
             f'{fmt_qtd(depois)} {mat.unidade}.')
    link = f'/materiais/locais/{local.id}'
    quem = avisar(gestores_do_contrato(local.id), titulo,
                  f'{texto} Peça a reposição na tela de estoque.', link,
                  tipo=TIPO_ESTOQUE_BAIXO, client_id=local.id)
    if not quem:
        return _avisar_administradores(
            autor, TIPO_ESTOQUE_BAIXO, 'Estoque para repor sem ninguém avisado',
            f'{nomes.hierarquia(local)}: {texto} Não há gestão ativa ligada a esta operação. '
            'Veja o estoque em Materiais e ligue um gestor à operação em Pessoas e acessos.',
            link)
    push.avisar_ao_gravar(quem, titulo, texto, link, marca=f'estoque-{local.id}-{mat.id}')
    return quem


# ── Pedido de insumo ──────────────────────────────────────────────────────

def _prazo_do_cliente_h(client_id):
    """O prazo que o CLIENTE da operação definiu para o pedido de insumo, em
    horas — ou ``None`` quando ele não definiu."""
    c = db.session.get(Client, client_id)
    contratante = getattr(c, 'contratante', None)
    horas = getattr(contratante, 'prazo_pedido_insumo_horas', None)
    return horas if horas and horas > 0 else None


def prazo_do_pedido_h(client_id):
    return _prazo_do_cliente_h(client_id) or PRAZO_PEDIDO_PADRAO_H


def rotulo_do_prazo_padrao():
    """Como a tela escreve o prazo que NÃO foi definido pelo cliente: é o
    padrão do sistema, herdado — "Herdado: 48 h — padrão do sistema"."""
    return f'Herdado: {PRAZO_PEDIDO_PADRAO_H} h — padrão do sistema'


def origem_do_prazo(pedido):
    """De onde veio o prazo DESTE pedido (teste 360, 27/12/2026: o prazo de
    48 h aparecia sem dizer que era o padrão do sistema, herdado porque o
    cliente não definiu o dele). → ``{'horas', 'herdado', 'texto'}``, ou
    ``None`` para o pedido sem prazo.

    * ``herdado=True`` — o cliente não definiu prazo: valeu o do sistema;
    * ``herdado=False`` — o prazo é o que o cliente definiu (ou o que ele
      tinha definido quando o pedido foi feito)."""
    if pedido.prazo is None or pedido.criado_em is None:
        return None
    horas = int(round((pedido.prazo - pedido.criado_em).total_seconds() / 3600))
    do_cliente = _prazo_do_cliente_h(pedido.client_id)
    if do_cliente == horas:
        return {'horas': horas, 'herdado': False, 'texto': f'{horas} h — definido pelo cliente'}
    if horas == PRAZO_PEDIDO_PADRAO_H:
        return {'horas': horas, 'herdado': True, 'texto': rotulo_do_prazo_padrao()}
    return {'horas': horas, 'herdado': False,
            'texto': f'{horas} h — o prazo do cliente quando o pedido foi feito'}


# O alerta ao administrador de que um pedido de insumo não chegou a ninguém.
TIPO_PEDIDO_SEM_AVISO = 'pedido_sem_aviso'
MSG_PEDIDO_SEM_GESTAO = (
    'Pedido registrado, mas esta operação não tem gestão ativa para recebê-lo: ninguém foi '
    'avisado. Os administradores foram alertados; avise também o seu supervisor por outro '
    'meio.')
MSG_PEDIDO_SEM_NINGUEM = (
    'Pedido registrado, mas esta operação não tem gestão ativa para recebê-lo e não há '
    'administrador ativo para alertar: ninguém foi avisado. Avise o seu supervisor por '
    'outro meio.')


def _avisar_administradores(autor, tipo, titulo, mensagem, link):
    """O aviso que não tinha gestão para receber vai, no sino, aos
    administradores ativos (menos quem fez a ação: a tela já disse a ele).
    → os ids avisados."""
    from facilities.core.models import Notification, User
    avisados = set()
    admins = User.query.filter(User.role == 'master', User.is_active.is_(True),
                               User.is_deleted.is_(False)).all()
    for a in admins:
        if a.id == autor.id:
            continue
        db.session.add(Notification(
            user_id=a.id, notification_type=tipo, title=titulo[:150], message=mensagem,
            link=link, status='unread'))
        avisados.add(a.id)
    return avisados


def alertar_administradores(pedido, local, autor):
    """Pedido de insumo que NINGUÉM recebeu (teste 360, 27/12/2026): os
    administradores ativos ficam sabendo, no sino — é quem pode ligar um
    gestor à operação. O mesmo padrão do chamado aberto sem ninguém avisado
    (``chamados.servico.alertar_administradores``). Devolve os ids avisados
    (quem pediu não recebe: a tela já disse a ele)."""
    return _avisar_administradores(
        autor, TIPO_PEDIDO_SEM_AVISO, 'Pedido de insumo sem ninguém avisado',
        f'{nomes.hierarquia(local)}: o pedido "{pedido.resumo}", de '
        f'{pedido.assumido.nome if pedido.assumido is not None else autor.name}, '
        'foi registrado e ninguém recebeu o aviso, porque não há gestão ativa '
        'ligada a esta operação. Veja o pedido em Materiais › Pedidos e ligue um '
        'gestor à operação em Pessoas e acessos.', '/materiais/pedidos')


def pedir(user, local, dados, foto=None, agora_utc=None, assumido=None):
    """``assumido``: quem operava o celular compartilhado, quando quem chama
    já sabe (o pedido que nasce do checklist); senão vem do próprio envio."""
    from facilities.chamados.servico import gestores_do_contrato
    from facilities.core import push
    from facilities.core.rotas import avisar
    agora_utc = agora_utc or datetime.utcnow()
    _carteira(user, local.id)
    if user._effective_role() not in PERFIS_QUE_CONSOMEM:
        raise RegraDoMaterial('Seu perfil não faz pedido de insumo.', 403)
    mat = None
    if _id(dados, 'material_id'):
        mat = _material_ativo(dados, 'Escolha um material do catálogo (ou descreva no texto).')
    qtd = decimal_de(dados.get('quantidade'), 'a quantidade', obrigatorio=False)
    texto = _texto(dados, 'texto')
    if mat is None and not texto:
        raise RegraDoMaterial('Diga o que está faltando: escolha o material ou escreva.')
    if assumido is None:
        assumido = _operando(user, local, dados)
    # O "quem" do pedido repetido é a pessoa, não a conta do aparelho: dois
    # turnos pedindo o mesmo são dois pedidos.
    do_mesmo = (PedidoInsumo.assumido_id.is_(None) if assumido is None
                else PedidoInsumo.assumido_id == assumido.id)
    # A foto sobe ANTES da trava do local (auditoria, Fase 4): o R2 lento não
    # segura o consumo de material do local inteiro.
    foto_subida = _subir_foto(*_ler_foto(foto)) if foto is not None else None
    # O mesmo toque em "Pedir" chegando duas vezes (sinal fraco, dois cliques)
    # não abre dois pedidos nem avisa o gestor em dobro: com a linha do local
    # travada, o pedido igual da mesma pessoa nos últimos minutos é devolvido.
    _travar(local.id)
    repetido = (PedidoInsumo.query
                .filter(PedidoInsumo.client_id == local.id, PedidoInsumo.user_id == user.id,
                        PedidoInsumo.status == PEDIDO_ABERTO, do_mesmo,
                        PedidoInsumo.material_id == (mat.id if mat else None),
                        PedidoInsumo.texto == texto,
                        PedidoInsumo.criado_em >= agora_utc - JANELA_DE_REENVIO)
                .order_by(PedidoInsumo.id.desc()).first())
    if repetido is not None:
        if foto_subida and foto_subida[0]:
            from facilities.core.anexos import descartar
            descartar(foto_subida[0])
        return repetido
    p = PedidoInsumo(client_id=local.id, material_id=mat.id if mat else None, quantidade=qtd,
                     texto=texto, user_id=user.id, criado_em=agora_utc, status=PEDIDO_ABERTO,
                     prazo=agora_utc + timedelta(hours=prazo_do_pedido_h(local.id)))
    p.assumido = assumido
    db.session.add(p)
    db.session.flush()
    if foto_subida is not None:
        p.foto_key, p.foto_mime = foto_subida
        p.foto_nao_guardada = p.foto_key is None
    quem = gestores_do_contrato(local.id)
    titulo = nomes.juntar('Pedido de insumo', local.name)
    quem = avisar(quem, titulo, f'{p.resumo} — pedido por {p.pessoa_nome if assumido else user.name}.',
                  '/materiais/pedidos',
                  tipo='insumo', client_id=local.id)
    push.avisar_ao_gravar(quem, titulo, p.resumo, '/materiais/pedidos', marca=f'pedido-{p.id}')
    # Para a tela dizer a verdade: quem recebeu o aviso. Sem ninguém (a
    # operação não tem gestão ativa), o pedido não some em silêncio — os
    # administradores são alertados e quem pediu é avisado disso.
    p.avisados = set(quem)
    p.administradores_alertados = set()
    if not p.avisados:
        p.administradores_alertados = alertar_administradores(p, local, user)
    return p


def pedir_reposicao(user, local, dados, agora_utc=None):
    """O pedido feito pela gestão na tela de estoque, a partir do alerta: o
    mesmo ``pedir`` do aplicativo (mesma lista, mesmo prazo, mesmo aviso),
    com o material obrigatório."""
    if not user.e_gestao():
        raise RegraDoMaterial('O pedido de reposição pela tela de estoque é da gestão.', 403)
    if not _id(dados, 'material_id'):
        raise RegraDoMaterial('Escolha o material a repor.')
    return pedir(user, local, {k: dados.get(k) for k in ('material_id', 'quantidade', 'texto')},
                 agora_utc=agora_utc)


def pedidos_abertos_por_material(client_id):
    """{material_id: o pedido em aberto mais recente} da operação — para a
    tela dizer que a reposição já foi pedida, e por quem."""
    por_material = {}
    for p in (PedidoInsumo.query
              .filter(PedidoInsumo.client_id == client_id, PedidoInsumo.status == PEDIDO_ABERTO,
                      PedidoInsumo.material_id.isnot(None))
              .order_by(PedidoInsumo.criado_em, PedidoInsumo.id)):
        por_material[p.material_id] = p
    return por_material


def gestao_da_operacao(client_id):
    """Os nomes de quem recebe e responde o pedido de insumo desta operação
    (a gestão ativa dela), em ordem alfabética. Vazio: ninguém."""
    from facilities.chamados.servico import gestores_do_contrato
    from facilities.core.models import User
    ids = list(gestores_do_contrato(client_id)) or [-1]
    return sorted(u.name for u in User.query.filter(User.id.in_(ids)))


SEM_GESTAO = 'Sem gestão ativa'


def acompanhamento_do_pedido(pedido, agora_utc=None, gestao=None):
    """Responsável + previsão + próximo passo de um pedido de insumo EM
    ABERTO, no formato de ``facilities.responsavel.acompanhamento`` (a tela
    desenha com o mesmo componente). Quem responde o pedido é a gestão da
    operação (F7-3: ela marca que viu; a compra é em outro sistema); sem
    gestão ativa, o alerta com o motivo e a ação — nunca em branco.
    ``gestao``: os nomes já consultados (``gestao_da_operacao``), para a
    lista não repetir a consulta por pedido."""
    from facilities import responsavel
    nomes_ = gestao if gestao is not None else gestao_da_operacao(pedido.client_id)
    if nomes_:
        quem = {'id': None, 'nome': ', '.join(nomes_), 'papel': 'gestao',
                'regra': 'gestão da operação', 'rotulo': ', '.join(nomes_), 'atribuido': True,
                'motivo': None, 'acao': None, 'acompanha': None}
        passo = ('A gestão marca o pedido como visto e faz a compra no sistema de compras.')
    else:
        quem = {'id': None, 'nome': None, 'papel': None, 'regra': None, 'rotulo': SEM_GESTAO,
                'atribuido': False,
                'motivo': 'esta operação não tem gestão ativa para receber o pedido',
                'acao': 'Ligue um gestor à operação em Pessoas e acessos.', 'acompanha': None}
        passo = 'Ligar um gestor à operação (Pessoas e acessos) para o pedido ter quem responda.'
    return {'responsavel': quem,
            'previsao': responsavel.previsao(
                pedido.prazo, agora_utc,
                motivo='este pedido foi registrado sem prazo de resposta',
                acao='Responda o quanto antes: marque como visto quando a compra for pedida.'),
            'proximo_passo': passo}


def recado_do_pedido(pedido):
    """O recado de quem acabou de pedir → ``(texto, categoria)``: só diz
    "enviado à gestão" quando alguém recebeu."""
    if getattr(pedido, 'avisados', None) is None or pedido.avisados:
        horas = int(round((pedido.prazo - pedido.criado_em).total_seconds() / 3600)) \
            if pedido.prazo and pedido.criado_em else PRAZO_PEDIDO_PADRAO_H
        return (f'Pedido enviado à gestão da operação. Prazo para a resposta: {horas} h.',
                'success')
    if getattr(pedido, 'administradores_alertados', None):
        return MSG_PEDIDO_SEM_GESTAO, 'warning'
    return MSG_PEDIDO_SEM_NINGUEM, 'warning'


def _ler_foto(arquivo):
    """Confere e reduz a foto, sem banco nem armazenamento. → (dados, ext)."""
    from werkzeug.utils import secure_filename
    from facilities.core.anexos import (ANEXO_ASSINATURA, ANEXO_MAX, foto_leve,
                                        imagem_aceitavel)
    nome = secure_filename(arquivo.filename or '') or 'foto'
    ext = nome.rsplit('.', 1)[-1].lower() if '.' in nome else ''
    dados = arquivo.read(ANEXO_MAX + 1)
    if (ext not in ('png', 'jpg', 'jpeg', 'webp') or not dados or len(dados) > ANEXO_MAX
            or not any(dados.startswith(a) for a in ANEXO_ASSINATURA[ext])
            or not imagem_aceitavel(dados, ext)):
        raise RegraDoMaterial('A foto não é imagem (ou é grande demais). Tire de novo.')
    return foto_leve(dados, ext), ext


def _subir_foto(dados, ext):
    """Sobe com a conexão devolvida ao pool. → (chave, mime); (None, None) se
    o armazenamento não guardou — o pedido entra sem a foto."""
    import uuid
    from facilities.core import pos_commit
    from facilities.core.anexos import ANEXO_TIPOS, FalhaNoArmazenamento, subir
    chave = f'pedidos_insumo/novos/{uuid.uuid4().hex}.{ext}'
    pos_commit.soltar_conexao()
    try:
        subir(chave, dados, ANEXO_TIPOS[ext])
    except FalhaNoArmazenamento:
        return None, None
    return chave, ANEXO_TIPOS[ext]


def marcar_visto(user, pedido, agora_utc=None):
    if not e_gestor_do_contrato(user, pedido.client_id):
        raise RegraDoMaterial('Quem marca o pedido como visto é a gestão da operação.', 403)
    if pedido.status == PEDIDO_VISTO:
        return pedido
    pedido.status = PEDIDO_VISTO
    pedido.visto_por, pedido.visto_em = user.id, agora_utc or datetime.utcnow()
    return pedido


def pedidos_abertos(client_ids):
    return (PedidoInsumo.query.filter(PedidoInsumo.client_id.in_(list(client_ids) or [-1]),
                                      PedidoInsumo.status == PEDIDO_ABERTO)
            .order_by(PedidoInsumo.criado_em).all())


# ── Custo operacional ─────────────────────────────────────────────────────

def custo(client_ids, de, ate):
    """O custo dos consumos no período, por operação, cliente e estado.

    Todas as somas saem das MESMAS linhas (por operação), então o total por
    cliente e por estado é a soma exata das operações.

    * Consumo de material SEM PREÇO não tem valor: fica fora da soma e é
      contado em ``sem_preco`` (no total, por operação, por cliente e por
      estado), para a tela dizer que o valor é PARCIAL. A operação em que
      nenhum consumo tem preço vem com ``valor=None`` ("sem preço"), nunca
      com "R$ 0,00" — zero só quando o zero foi somado.
    * Operação DE TESTE fica fora (``de_teste.so_reais``): a tela soma várias
      operações. ``de_teste`` diz quantas ficaram fora.
    """
    filtros = [MovimentoEstoque.tipo == CONSUMO, MovimentoEstoque.data >= de,
               MovimentoEstoque.data <= ate]
    if client_ids is not None:
        filtros.append(MovimentoEstoque.client_id.in_(list(client_ids) or [-1]))
    colunas = (MovimentoEstoque.client_id,
               db.func.coalesce(db.func.sum(MovimentoEstoque.valor), 0),
               db.func.sum(db.case((MovimentoEstoque.valor.is_(None), 1), else_=0)),
               db.func.count(MovimentoEstoque.id))
    todas = db.session.query(*colunas).filter(*filtros).group_by(MovimentoEstoque.client_id).all()
    fora = de_teste.ids_de_teste()
    por_local = {cid: (Decimal(v).quantize(CENTAVO), int(sem or 0), int(n))
                 for cid, v, sem, n in todas if cid not in fora}
    locais = {c.id: c for c in Client.query.filter(Client.id.in_(list(por_local) or [-1]))}
    linhas_local, por_cliente, por_estado = [], OrderedDict(), OrderedDict()
    sem_por_cliente, sem_por_estado = {}, {}
    total = Decimal('0.00')
    sem_preco = consumos = 0
    for cid, (valor, sem, n) in sorted(por_local.items(), key=lambda x: locais[x[0]].name):
        loc = locais[cid]
        cliente = loc.contratante.nome if getattr(loc, 'contratante', None) else SEM_CLIENTE
        estado = loc.estado.sigla if getattr(loc, 'estado', None) else SEM_ESTADO
        linhas_local.append({'local': loc, 'cliente': cliente, 'estado': estado,
                             # Nenhum consumo com preço: não há valor para mostrar.
                             'valor': valor if sem < n else None,
                             'consumos': n, 'sem_preco': sem})
        por_cliente[cliente] = por_cliente.get(cliente, Decimal('0.00')) + valor
        por_estado[estado] = por_estado.get(estado, Decimal('0.00')) + valor
        sem_por_cliente[cliente] = sem_por_cliente.get(cliente, 0) + sem
        sem_por_estado[estado] = sem_por_estado.get(estado, 0) + sem
        total += valor
        sem_preco += sem
        consumos += n
    return {'locais': linhas_local, 'clientes': por_cliente, 'estados': por_estado,
            'sem_preco_por_cliente': sem_por_cliente, 'sem_preco_por_estado': sem_por_estado,
            'total': total, 'sem_preco': sem_preco, 'consumos': consumos,
            'de_teste': sum(1 for cid, *_ in todas if cid in fora)}


SEM_CLIENTE = 'Sem cliente ligado'
SEM_ESTADO = 'Sem estado'


def total_com_ressalva(valor, sem_preco, consumos=None):
    """O total como a tela escreve (teste 360, 27/12/2026: o total de um
    período com consumo sem preço parecia o custo inteiro):

    * tudo com preço → ``"R$ 1.234,50"``;
    * parte sem preço → ``"R$ 1.234,50 — 2 itens sem preço cadastrado"``
      (o valor é parcial, e diz quanto ficou fora);
    * nada com preço → ``"Sem preço cadastrado (2 itens)"`` — não "R$ 0,00";
    * nenhum consumo → ``"Sem dados"`` (``consumos=0``).
    """
    if consumos == 0:
        return textos.SEM_DADOS
    itens = textos.plural(sem_preco, 'item sem preço cadastrado', 'itens sem preço cadastrado')
    if sem_preco and (valor is None or (consumos is not None and sem_preco >= consumos)):
        return f'Sem preço cadastrado ({textos.plural(sem_preco, "item", "itens")})'
    if sem_preco:
        return f'{reais(valor)} — {itens}'
    return reais(valor)


def consumo_do_mes(client_id, de, ate):
    """A conferência do mês de uma operação: cada material com quantidade e
    valor. ``sem_preco``: quantos lançamentos do material ficaram sem valor
    (lançados quando o material não tinha preço) — o valor da linha é a soma
    só dos que têm, e a tela diz que é parcial."""
    linhas = (db.session.query(MovimentoEstoque.material_id,
                               db.func.sum(MovimentoEstoque.quantidade),
                               db.func.sum(MovimentoEstoque.valor),
                               db.func.count(MovimentoEstoque.id),
                               db.func.sum(db.case((MovimentoEstoque.valor.is_(None), 1),
                                                   else_=0)))
              .filter(MovimentoEstoque.client_id == client_id,
                      MovimentoEstoque.tipo == CONSUMO,
                      MovimentoEstoque.data >= de, MovimentoEstoque.data <= ate)
              .group_by(MovimentoEstoque.material_id).all())
    mats = {m.id: m for m in Material.query.filter(Material.id.in_([x[0] for x in linhas] or [-1]))}
    saida = [{'material': mats[m], 'quantidade': -Decimal(q).quantize(MILESIMO),
              'valor': Decimal(v).quantize(CENTAVO) if v is not None else None, 'vezes': n,
              'sem_preco': int(sem or 0)}
             for m, q, v, n, sem in linhas]
    return sorted(saida, key=lambda x: x['material'].nome)
