"""Cadastro simplificado: Cliente › Centro de custo › Áreas › Rotas
(decisões do dono, 27/10/2026).

* O CENTRO DE CUSTO é o local de sempre (``Client``) — o nome muda só na tela.
* A ÁREA é um ponto com QR (``PontoInspecao``): "Banheiro 01", "Recepção". O
  setor fica escondido ("Geral") e o ambiente leva o mesmo nome da área. Quem
  precisa de vários QRs numa área usa a tela completa ("modo avançado").
* Cada área tem o SEU checklist (o escopo do que fazer ali): a área nova já
  nasce com o modelo da biblioteca que combina com o nome ("Banheiro" → o de
  banheiro; sem combinação, o de recepção e escritório), copiado para o
  centro de custo. A gestão troca quando quiser.
* A ROTA é digitada em linhas — "06:00 · Banheiro 01", "06:30 · Banheiro 02" —
  e o checklist de cada linha vem da área.

O commit é de quem chama.
"""
import re
from datetime import datetime

from facilities.extensions import db
from facilities.cadastros import servico as cadastros
from facilities.cadastros.models import Ambiente, PontoInspecao, Setor
from facilities.cadastros.servico import CadastroInvalido

SETOR_PADRAO = 'Geral'
AREAS_POR_VEZ = 50
LINHAS_POR_VEZ = 30

# O TIPO da área sai do nome dela: a palavra do nome → o modelo da biblioteca
# que combina. Vale a palavra que aparece PRIMEIRO no nome — em português o
# tipo vem na frente ("Escritório do armazém" é escritório; "Banheiro do
# galpão" é banheiro). Sem nenhuma, o de recepção e escritório.
#
# Teste de estresse (27/12/2026): a conta antiga procurava o pedaço da palavra
# em qualquer lugar do nome, numa ordem fixa de tipos — "Escritório do
# armazém" e "Sala de expediente" ganhavam o checklist de armazém,
# "Vestíbulo" o de vestiário, e depósito, almoxarifado, garagem, portaria,
# cantina e toalete caíam no de escritório. Agora a palavra é comparada pelo
# COMEÇO (ou inteira, quando termina em espaço) e o vocabulário é o do posto.
# (As chaves vão sem acento e até onde o plural não muda: "galp" pega galpão
# e galpões; "armaz", armazém e armazéns; "expedic", expedição e expedições.)
SUGESTOES = (
    (('banheiro', 'sanitario', 'lavabo', 'wc ', 'toalete', 'toilet', 'mictorio', 'fraldario'),
     'Limpeza de banheiro — padrão Trino'),
    (('vestiario', 'chuveiro', 'ducha'), 'Limpeza de vestiário — padrão Trino'),
    (('copa ', 'copas ', 'cozinha', 'refeitorio', 'cantina', 'lanchonete', 'restaurante',
      'cafe ', 'cafeteria', 'despensa'),
     'Limpeza de copa e cozinha — padrão Trino'),
    (('externa', 'externo', 'calcada', 'estacionamento', 'garage', 'jardi', 'patio',
      'portaria', 'guarita', 'fachada', 'quinta'),
     'Área externa e calçada — padrão Trino'),
    (('armaz', 'doca', 'galp', 'expedic', 'operac', 'estoque', 'deposito', 'almoxarifado',
      'produc', 'fabrica', 'oficina', 'recebimento', 'picking', 'carga', 'descarga',
      'cd ', 'cds '),
     'Piso operacional, docas e armazém — padrão Trino'),
    (('recepc', 'escritorio', 'sala', 'administra', 'diretoria', 'reuni', 'atendimento',
      'hall', 'lobby', 'corredor', 'elevador', 'escada', 'auditorio'),
     'Limpeza de recepção e escritório — padrão Trino'),
)
SUGESTAO_PADRAO = 'Limpeza de recepção e escritório — padrão Trino'


def _sem_acento(texto):
    import unicodedata
    return ''.join(c for c in unicodedata.normalize('NFD', texto.lower())
                   if unicodedata.category(c) != 'Mn')


def _modelo_do_texto(texto):
    """O modelo da biblioteca que a primeira palavra-chave do texto pede, ou
    ``None`` quando o texto não tem nenhuma (ver ``SUGESTOES``)."""
    def combina(palavra, chave):
        # "copa " (com o espaço) = a palavra inteira; sem espaço, o começo dela.
        if chave.endswith(' '):
            return palavra == chave[:-1]
        return palavra.startswith(chave)
    for palavra in re.findall(r'[a-z0-9]+', _sem_acento(texto or '')):
        for chaves, modelo in SUGESTOES:
            if any(combina(palavra, chave) for chave in chaves):
                return modelo
    return None


# De onde saiu o tipo da área, na ordem em que se procura: o nome da área
# diz mais do que o ambiente, e o ambiente mais do que o setor.
ORIGEM_NOME, ORIGEM_AMBIENTE, ORIGEM_SETOR = 'nome', 'ambiente', 'setor'
ROTULO_DA_ORIGEM = {ORIGEM_NOME: 'pelo nome da área', ORIGEM_AMBIENTE: 'pelo ambiente',
                    ORIGEM_SETOR: 'pelo setor'}


def inferir_modelo(nome_area, ambiente=None, setor=None):
    """``(modelo da biblioteca, origem)`` para uma área: a palavra-chave do
    NOME; sem ela, a do AMBIENTE; sem ela, a do SETOR. ``(None, None)`` quando
    nenhum dos três diz o tipo.

    Teste de estresse 2 (27/12/2026): só o nome era lido. "Porta lateral" no
    ambiente "Doca 3" do setor "Operação" caía no checklist de recepção, sem
    aviso e sem ter como trocar."""
    for texto, origem in ((nome_area, ORIGEM_NOME), (ambiente, ORIGEM_AMBIENTE),
                          (setor, ORIGEM_SETOR)):
        modelo = _modelo_do_texto(texto)
        if modelo is not None:
            return modelo, origem
    return None, None


def nome_sugerido(nome_area, ambiente=None, setor=None):
    """O modelo da biblioteca para uma área com este nome (ver ``SUGESTOES``),
    olhando também o ambiente e o setor; sem palavra-chave em nenhum, o de
    recepção e escritório (``SUGESTAO_PADRAO``)."""
    return inferir_modelo(nome_area, ambiente, setor)[0] or SUGESTAO_PADRAO


def _onde_da_area(ponto):
    """``(nome do ambiente, nome do setor)`` da área, para a inferência."""
    amb = ponto.ambiente
    return (amb.nome if amb else None, amb.setor.nome if amb and amb.setor else None)


# ── Centros de custo do cliente ───────────────────────────────────────────

def centros_do_cliente(contratante):
    """Os centros de custo (locais) do cliente que a pessoa vê."""
    from facilities.core.acesso import clientes_visiveis
    return sorted((c for c in clientes_visiveis() if c.contratante_id == contratante.id),
                  key=lambda c: c.name.lower())


def resumo_do_centro(local):
    from facilities.rotas.models import Rota
    return {'areas': PontoInspecao.query.filter_by(client_id=local.id, is_active=True).count(),
            'rotas': Rota.query.filter_by(client_id=local.id, is_active=True).count()}


# ── Áreas ─────────────────────────────────────────────────────────────────

def areas(local):
    """As áreas ativas (pontos com QR), na ordem em que foram cadastradas —
    a mesma do número da etiqueta."""
    return (PontoInspecao.query.filter_by(client_id=local.id, is_active=True)
            .order_by(PontoInspecao.id).all())


def _setor_padrao(local, autor):
    setor = Setor.query.filter(Setor.client_id == local.id, Setor.is_active.is_(True),
                               Setor.nome == SETOR_PADRAO).first()
    return setor or cadastros.salvar_setor(local, None, {'nome': SETOR_PADRAO}, autor)


def _modelo_da_biblioteca(nome, autor):
    from facilities.rotas.biblioteca_pronta import semear
    from facilities.rotas.models import ChecklistModelo

    def achar():
        return ChecklistModelo.query.filter(ChecklistModelo.client_id.is_(None),
                                            ChecklistModelo.nome == nome,
                                            ChecklistModelo.is_active.is_(True)).first()
    modelo = achar()
    if modelo is None:
        semear(autor)              # a biblioteca da Trino ainda não foi instalada
        modelo = achar()
    return modelo


def checklist_sugerido(local, nome_area, autor, ambiente=None, setor=None):
    """O checklist do centro de custo para uma área com este nome (e, sem
    palavra-chave no nome, com este ambiente e setor): a cópia que o centro
    já tem do modelo da biblioteca, ou uma cópia nova."""
    from facilities.rotas import servico as rotas
    from facilities.rotas.models import ChecklistModelo
    origem = _modelo_da_biblioteca(nome_sugerido(nome_area, ambiente, setor), autor)
    if origem is None or origem.versao_atual is None:
        return None
    copia = ChecklistModelo.query.filter_by(client_id=local.id, origem_id=origem.id).first()
    if copia is None:
        return rotas.copiar_da_biblioteca(origem, local.id, autor)
    # A cópia desativada pela gestão não volta sozinha: a área fica sem
    # checklist e a gestão escolhe um na lista.
    return copia if copia.is_active and copia.versao_atual is not None else None


# O que separa um nome do outro numa lista digitada: a quebra de linha — e
# também a vírgula, o ponto e vírgula, a barra e a tabulação (a lista colada
# de uma planilha ou escrita numa linha só). Só a quebra de linha separava, e
# "Banheiro 01, Banheiro 02, Copa" virava UMA área com os nomes colados
# (teste 360-3).
_SEPARA_NOMES = re.compile(r'[\r\n;,|\t]+')
_MARCADOR_DE_LISTA = re.compile(r'^[-–—*•]+\s+')


def separar_nomes(texto, tamanho=120):
    """Os nomes de uma lista digitada, na ordem, sem repetição (sem contar
    maiúsculas). Aceita um por linha ou separados por vírgula, ponto e
    vírgula, barra ou tabulação; o marcador de lista ("- Copa") sai."""
    nomes, vistos = [], set()
    for parte in _SEPARA_NOMES.split(texto or ''):
        nome = _MARCADOR_DE_LISTA.sub('', ' '.join(parte.split()))[:tamanho].strip()
        if nome and nome.lower() not in vistos:
            vistos.add(nome.lower())
            nomes.append(nome)
    return nomes


def criar_areas(local, texto, autor):
    """Uma área por linha (ou separadas por vírgula ou ponto e vírgula): cada
    uma vira um ponto com QR, com o checklist sugerido pelo nome. Tudo ou
    nada: um nome repetido recusa o lote."""
    nomes = separar_nomes(texto)
    if not nomes:
        raise CadastroInvalido('Escreva as áreas, uma por linha (ex.: Banheiro 01).')
    if len(nomes) > AREAS_POR_VEZ:
        raise CadastroInvalido(f'No máximo {AREAS_POR_VEZ} áreas por vez.')
    existentes = {p.nome.lower() for p in areas(local)}
    repetidas = [n for n in nomes if n.lower() in existentes]
    if repetidas:
        raise CadastroInvalido('Já existe nesta operação: ' + ', '.join(repetidas) +
                               '. Use outro nome (ex.: Banheiro 01 — 2º andar).')
    setor = _setor_padrao(local, autor)
    db.session.flush()
    criadas = []
    for nome in nomes:
        amb = Ambiente.query.filter(Ambiente.setor_id == setor.id,
                                    db.func.lower(Ambiente.nome) == nome.lower()).first()
        if amb is None or not amb.is_active:
            amb = cadastros.salvar_ambiente(local, None, {'nome': nome, 'setor_id': setor.id},
                                            autor)
            db.session.flush()
        ponto = cadastros.salvar_ponto(local, None, {'nome': nome, 'ambiente_id': amb.id},
                                       autor)
        modelo = checklist_sugerido(local, nome, autor, amb.nome, setor.nome)
        ponto.checklist_id = modelo.id if modelo else None
        criadas.append(ponto)
    db.session.flush()
    return criadas


def checklists_do_centro(local):
    from facilities.rotas.models import ChecklistModelo
    return [m for m in ChecklistModelo.query.filter_by(client_id=local.id, is_active=True)
            .order_by(ChecklistModelo.nome) if m.versao_atual is not None]


def _publicados_da_biblioteca():
    from facilities.rotas.biblioteca_pronta import MODELOS
    from facilities.rotas.models import ChecklistModelo
    nomes = [m['nome'] for m in MODELOS]
    achados = [m for m in ChecklistModelo.query.filter(
        ChecklistModelo.client_id.is_(None), ChecklistModelo.is_active.is_(True),
        ChecklistModelo.nome.in_(nomes)) if m.versao_atual is not None]
    return nomes, sorted(achados, key=lambda m: nomes.index(m.nome))


def instalar_biblioteca(autor=None):
    """Garante os modelos prontos da biblioteca da Trino. Devolve ``True`` se
    precisou instalar — quem chama grava (a tela de áreas, antes de oferecer
    os modelos: o escolhido precisa existir quando a troca chegar)."""
    from facilities.rotas.biblioteca_pronta import semear
    nomes, achados = _publicados_da_biblioteca()
    if len(achados) >= len(nomes):
        return False
    semear(autor)
    db.session.flush()
    return True


def modelos_da_biblioteca(local):
    """Os modelos prontos da biblioteca da Trino que a área pode usar e o
    centro de custo AINDA NÃO copiou (os copiados já estão em
    ``checklists_do_centro``). Escolher um deles na área copia o modelo para
    o centro (``trocar_checklist``).

    Teste de estresse 2: a lista da área só tinha as cópias que o centro já
    possuía — com uma só (a de recepção, a que toda área sem palavra-chave
    recebia), não havia para o que trocar."""
    from facilities.rotas.models import ChecklistModelo
    _nomes, achados = _publicados_da_biblioteca()
    copiados = {m.origem_id for m in ChecklistModelo.query.filter(
        ChecklistModelo.client_id == local.id, ChecklistModelo.origem_id.isnot(None),
        ChecklistModelo.is_active.is_(True)) if m.versao_atual is not None}
    return [m for m in achados if m.id not in copiados]


def trocar_checklist(local, ponto, modelo_id, autor=None):
    """Troca o checklist da área. ``modelo_id`` é um checklist publicado do
    centro de custo OU um modelo da biblioteca da Trino — este é copiado para
    o centro (ou reaproveita a cópia que o centro já tem).

    As linhas de rota que usavam o checklist ANTERIOR da área passam para o
    novo, e as tarefas que ainda não começaram são refeitas (teste de estresse
    2: a troca só valia para as linhas incluídas depois, e a rota já montada
    continuava com o checklist errado). O que já foi feito não muda.
    Devolve ``(checklist, quantas linhas de rota mudaram)``."""
    from facilities.rotas import roteiros
    from facilities.rotas import servico as rotas
    from facilities.rotas.models import ChecklistModelo, RotaItem
    if ponto.client_id != local.id:
        raise CadastroInvalido('Esta área não é desta operação.')
    # (Id que não cabe na coluna não vai ao banco: é "não existe".)
    bruto = str(modelo_id or '').strip()
    m = (db.session.get(ChecklistModelo, int(bruto))
         if bruto.isdigit() and len(bruto) <= 9 else None)
    if m is not None and m.client_id is None:
        # Da biblioteca: a cópia do centro (a ativa; senão, uma nova).
        if not m.is_active or m.versao_atual is None:
            raise CadastroInvalido('Este modelo da biblioteca não está publicado.')
        copia = next((x for x in ChecklistModelo.query.filter_by(
            client_id=local.id, origem_id=m.id).order_by(ChecklistModelo.id)
            if x.is_active and x.versao_atual is not None), None)
        if copia is None:
            if ChecklistModelo.query.filter_by(client_id=local.id, origem_id=m.id).first():
                raise CadastroInvalido(
                    f'A cópia de "{m.nome}" desta operação foi desativada. Reative-a '
                    'em Rotas › Checklists, ou escolha outro modelo.')
            copia = rotas.copiar_da_biblioteca(m, local.id, autor)
        m = copia
    if m is None or m.client_id != local.id or not m.is_active or m.versao_atual is None:
        raise CadastroInvalido('Escolha um checklist publicado desta operação ou um '
                               'modelo da biblioteca.')
    anterior = ponto.checklist_id
    ponto.checklist_id = m.id
    mudadas = 0
    if anterior and anterior != m.id:
        afetadas = {}
        for item in RotaItem.query.filter_by(ponto_id=ponto.id, modelo_id=anterior,
                                             is_active=True):
            # A rota que já tem esta área com o checklist novo fica como está
            # (seriam duas linhas iguais); a gestão acerta na própria rota.
            if RotaItem.query.filter_by(rota_id=item.rota_id, ponto_id=ponto.id,
                                        modelo_id=m.id, is_active=True).first():
                continue
            item.modelo_id = m.id
            afetadas[item.rota_id] = item.rota
            mudadas += 1
        db.session.flush()
        roteiros.acompanhar_checklist(ponto, anterior, m.id)
        for rota in afetadas.values():
            rotas.replanejar(rota)
    return m, mudadas


def situacao_do_checklist(ponto):
    """O que a tela de áreas diz sobre o checklist da área (teste de estresse
    2): o modelo que o nome, o ambiente ou o setor pedem e, se o checklist
    atual não combina, o alerta.

    Devolve ``{'sugerido': nome do modelo ou None, 'origem': de onde saiu,
    'alerta': None ou {'tipo', 'texto'}}``. Tipos do alerta:

    * ``sem_checklist`` — a área não tem checklist (ou ele foi desativado);
    * ``incompativel`` — o checklist veio de um modelo da biblioteca que não é
      o que a área pede ("Doca 3" com o de recepção e escritório);
    * ``sem_palavra`` — nada no nome, no ambiente ou no setor diz o tipo, e a
      área ficou com o de recepção e escritório por falta de pista.

    Checklist montado pela gestão (sem modelo de origem) não alerta: foi
    escolha de quem conhece o local."""
    sugerido, origem = _pedido_da_area(ponto)
    m = ponto.checklist
    saida = {'sugerido': sugerido, 'origem': origem, 'alerta': None}
    if m is None or not m.is_active or m.versao_atual is None:
        saida['alerta'] = {'tipo': 'sem_checklist',
                           'texto': 'Esta área está sem checklist. Escolha um na lista.'}
        return saida
    de_origem = modelo_de_origem(m)
    if de_origem is None:
        return saida
    if incompatibilidade(ponto, m) is not None:
        saida['alerta'] = {
            'tipo': 'incompativel',
            'texto': (f'O checklist atual é o de "{_curto(de_origem)}", mas '
                      f'{ROTULO_DA_ORIGEM[origem]} esta área pede o de "{_curto(sugerido)}". '
                      'Confira e troque se for o caso.')}
    elif sugerido is None and de_origem == SUGESTAO_PADRAO:
        saida['alerta'] = {
            'tipo': 'sem_palavra',
            'texto': ('O nome, o ambiente e o setor não dizem o tipo desta área; ela ficou '
                      f'com o checklist de "{_curto(SUGESTAO_PADRAO)}". Se a área é de outro '
                      'tipo, escolha o modelo certo na lista.')}
    return saida


def _pedido_da_area(ponto):
    """``(modelo da biblioteca que a área pede, de onde saiu)`` — pelo nome,
    pelo ambiente ou pelo setor dela; ``(None, None)`` sem pista."""
    return inferir_modelo(ponto.nome, *_onde_da_area(ponto))


def modelo_de_origem(modelo):
    """O nome do modelo da biblioteca de que este checklist é cópia, ou None
    (checklist montado pela gestão, sem modelo de origem)."""
    from facilities.rotas.models import ChecklistModelo
    if modelo is None or not modelo.origem_id:
        return None
    origem = db.session.get(ChecklistModelo, modelo.origem_id)
    return origem.nome if origem is not None else None


def incompatibilidade(ponto, modelo):
    """O checklist ``modelo`` combina com a área? ``None`` se combina; senão,
    ``{'pede', 'origem', 'tem'}`` — o modelo que a área pede (pelo nome, pelo
    ambiente ou pelo setor), de onde saiu, e o modelo de que o checklist é
    cópia. É a regra do alerta da tela de áreas e do que se inclui na rota
    (teste de estresse 3).

    Só o checklist copiado de um modelo da biblioteca é comparado: o montado
    pela gestão foi escolha de quem conhece o local."""
    sugerido, origem = _pedido_da_area(ponto)
    de_origem = modelo_de_origem(modelo)
    if sugerido is None or de_origem is None or de_origem == sugerido:
        return None
    return {'pede': sugerido, 'origem': origem, 'tem': de_origem}


def para_a_rota(ponto):
    """O que a tela da rota diz de cada ponto na hora de incluir (teste de
    estresse 3): o checklist que o ponto já tem e o modelo que ele pede.

    → ``{'checklist': modelo ou None, 'pede': nome curto ou None, 'origem':
    'pelo ambiente' ou None}``."""
    m = ponto.checklist
    if m is None or not m.is_active or m.versao_atual is None:
        m = None
    sugerido, origem = _pedido_da_area(ponto)
    return {'checklist': m, 'pede': _curto(sugerido) if sugerido else None,
            'origem': ROTULO_DA_ORIGEM[origem] if origem else None}


def alerta_da_inclusao(itens):
    """A frase de alerta para os itens de rota recém-incluídos cujo checklist
    não combina com o ponto (ou ``None``): a inclusão vale — o alerta é para
    conferir."""
    frases = []
    for item in itens:
        x = incompatibilidade(item.ponto, item.modelo)
        if x is not None:
            frases.append(f'"{item.ponto.nome}" ({ROTULO_DA_ORIGEM[x["origem"]]}, pede o de '
                          f'"{_curto(x["pede"])}") entrou com o de "{_curto(x["tem"])}"')
    if not frases:
        return None
    resto = len(frases) - 5
    return ('Confira o checklist: ' + '; '.join(frases[:5])
            + (f'; e mais {resto}' if resto > 0 else '')
            + '. Para trocar, abra a atividade em "Alterar" e escolha outro checklist.')


def _curto(nome_do_modelo):
    """"Limpeza de banheiro — padrão Trino" → "Limpeza de banheiro"."""
    return nome_do_modelo.split(' — ')[0]


# ── Teste de estresse 4: a linha de rota com checklist LEGADO divergente ──
# A linha de rota guarda o checklist DELA (``RotaItem.modelo_id``). A que foi
# montada antes de o sistema ler o AMBIENTE e o SETOR (teste de estresse 2) —
# ou antes de a troca na área acertar as rotas já montadas — continuou com o
# checklist antigo: "Porta lateral" da "Doca 3" com o de recepção e
# escritório. O alerta só aparecia na hora de incluir; a linha antiga ficava
# calada, e a tarefa saía todo dia com o checklist errado.
#
# Não há migração que acerte isso SOZINHA com segurança: a linha não guarda
# quando nasceu nem quem escolheu o checklist, então o banco não distingue a
# sobra antiga da escolha feita à mão de propósito ("a inclusão vale — o
# alerta é para conferir"), e o tipo da área sai de uma palavra do nome.
# Trocar por migração reescreveria escolha de gente. Por isso:
#
# 1. a linha divergente é MARCADA — na rota, na lista de rotas do local e nos
#    dados da API (``divergencia``) —, com o que ela tem e o que o ambiente
#    pede;
# 2. a gestão acerta em um toque, a linha ou todas as da rota
#    (``acertar_linha``, ``acertar_rota``). Nada se apaga: a linha continua a
#    mesma, só aponta para o checklist que o ponto pede; as tarefas que ainda
#    não começaram são refeitas; o que já foi feito guarda a versão do
#    checklist com que foi feito.

def divergencia_da_linha(item):
    """O que a tela diz da linha de rota cujo checklist não combina com o
    ponto dela, ou ``None`` (combina, ou o checklist foi montado pela gestão).
    → ``{'tem', 'pede', 'origem', 'texto'}``, os nomes já curtos."""
    x = incompatibilidade(item.ponto, item.modelo)
    if x is None:
        return None
    tem, pede, origem = _curto(x['tem']), _curto(x['pede']), ROTULO_DA_ORIGEM[x['origem']]
    return {'tem': tem, 'pede': pede, 'origem': origem,
            'texto': (f'Esta linha está com o checklist de "{tem}", mas {origem} este ponto '
                      f'pede o de "{pede}". É escolha antiga (de antes de o sistema ler o '
                      'ambiente) ou feita à mão: nada foi trocado sozinho.')}


def divergentes_da_rota(rota):
    """As linhas ATIVAS da rota com checklist divergente do ponto."""
    return [it for it in rota.itens
            if it.is_active and incompatibilidade(it.ponto, it.modelo) is not None]


def acertar_linha(item, autor):
    """Passa a linha de rota para o checklist que o ponto dela pede (a cópia
    do local; se o local ainda não tem, copia da biblioteca).

    Quando a ÁREA está com o mesmo checklist antigo, ela é acertada junto
    (``trocar_checklist``): é a origem da divergência — sem isso a próxima
    inclusão "automática" traria o checklist antigo de volta —, e as outras
    linhas de rota que a usavam seguem a área, como na troca feita em Áreas.

    → ``(checklist novo, quantas linhas de OUTRAS rotas mudaram junto)``. O
    commit e o ``replanejar`` desta rota são de quem chama."""
    from facilities.rotas import roteiros
    from facilities.rotas.models import RotaItem
    x = incompatibilidade(item.ponto, item.modelo)
    if x is None:
        raise CadastroInvalido('O checklist desta linha já é o que o ponto pede.')
    ponto, rota = item.ponto, item.rota
    local = rota.local
    destino = checklist_sugerido(local, ponto.nome, autor, *_onde_da_area(ponto))
    if destino is None:
        raise CadastroInvalido(
            f'"{ponto.nome}": a cópia do checklist de "{_curto(x["pede"])}" desta operação está '
            'desativada (ou o modelo não está publicado na biblioteca). Reative-a em Rotas › '
            'Checklists, ou escolha outro checklist em "Alterar".')
    if RotaItem.query.filter(RotaItem.rota_id == rota.id, RotaItem.ponto_id == ponto.id,
                             RotaItem.modelo_id == destino.id, RotaItem.is_active.is_(True),
                             RotaItem.id != item.id).first() is not None:
        raise CadastroInvalido(
            f'A rota já tem "{ponto.nome}" com o checklist "{destino.nome}". Tire uma das '
            'duas linhas da rota (em "Alterar") em vez de deixar as duas iguais.')
    anterior, outras = item.modelo_id, 0
    if ponto.checklist_id == anterior:
        _m, mudadas = trocar_checklist(local, ponto, destino.id, autor)
        outras = mudadas - (1 if item.modelo_id == destino.id else 0)
    if item.modelo_id != destino.id:
        item.modelo_id = destino.id
    db.session.flush()
    item.turnos_mexidos = roteiros.refletir_item(
        rota, item, {**{c: getattr(item, c) for c in roteiros.CAMPOS_DO_MODELO},
                     'modelo_id': anterior})
    return destino, max(outras, 0)


def acertar_rota(rota, autor):
    """Acerta TODAS as linhas divergentes da rota. A que não dá para acertar
    (cópia desativada, linha repetida) fica como está, e a frase diz por quê.
    → ``(quantas acertou, quantas de outras rotas mudaram junto, [recusas])``."""
    acertadas, outras, recusas = 0, 0, []
    for item in divergentes_da_rota(rota):
        if incompatibilidade(item.ponto, item.modelo) is None:
            continue                       # a área acertada antes já levou esta linha
        try:
            with db.session.begin_nested():
                _destino, n = acertar_linha(item, autor)
        except CadastroInvalido as erro:
            recusas.append(str(erro))
            continue
        acertadas += 1
        outras += n
    return acertadas, outras, recusas


def checklist_da_area(ponto, autor):
    """O checklist da área; a área antiga (sem checklist) ganha o sugerido."""
    m = ponto.checklist
    if m is not None and m.is_active and m.versao_atual is not None:
        return m
    local = ponto.ambiente.setor.local if ponto.ambiente else None
    m = (checklist_sugerido(local, ponto.nome, autor, *_onde_da_area(ponto))
         if local is not None else None)
    if m is None:
        raise CadastroInvalido(f'A área "{ponto.nome}" está sem checklist. Escolha um na aba '
                               'Áreas.')
    ponto.checklist_id = m.id
    return m


# ── Rotas em linhas ───────────────────────────────────────────────────────

def _hora(bruto):
    try:
        return datetime.strptime((bruto or '').strip(), '%H:%M').time()
    except ValueError:
        return None


def adicionar_linhas(rota, linhas, autor):
    """``linhas``: [(hora 'HH:MM', ponto_id)]. Cada linha vira um horário da
    área na rota, com o checklist da área. A mesma área com o mesmo checklist
    fica num item só, com os horários juntos ("06:00, 10:00")."""
    from facilities.rotas import servico as rotas
    from facilities.rotas.models import RotaItem
    validas = []
    for n, (bruto_hora, bruto_ponto) in enumerate(linhas, start=1):
        if not (bruto_hora or '').strip() and not str(bruto_ponto or '').strip():
            continue
        h = _hora(bruto_hora)
        if h is None:
            raise CadastroInvalido(f'Linha {n}: escreva o horário (ex.: 06:00).')
        ponto = (db.session.get(PontoInspecao, int(bruto_ponto))
                 if str(bruto_ponto or '').isdigit() else None)
        if ponto is None or ponto.client_id != rota.client_id or not ponto.is_active:
            raise CadastroInvalido(f'Linha {n}: escolha a área.')
        validas.append((h, ponto))
    if not validas:
        raise CadastroInvalido('Preencha ao menos uma linha: horário e área.')
    if len(validas) > LINHAS_POR_VEZ:
        raise CadastroInvalido(f'No máximo {LINHAS_POR_VEZ} linhas por vez.')
    # Teste de estresse 3: a contagem do recado é a do que ENTROU. O horário
    # que a área já tinha na rota não é repetido — e não conta como incluído.
    incluidos = repetidos = 0
    mexidos = {}                        # os outros turnos que ganharam a área
    for h, ponto in validas:
        modelo = checklist_da_area(ponto, autor)
        item = RotaItem.query.filter_by(rota_id=rota.id, ponto_id=ponto.id, modelo_id=modelo.id,
                                        is_active=True, frequencia_min=None,
                                        horarios_por_dia=None).first()
        if item is None:
            novo = rotas.salvar_item(rota, None, {'ponto_id': ponto.id, 'modelo_id': modelo.id,
                                                  'horarios': h.strftime('%H:%M')})
            mexidos.update((t.id, t) for t in novo.turnos_mexidos)
            incluidos += 1
            continue
        atuais = [x.strip() for x in (item.horarios or '').split(',') if x.strip()]
        if h.strftime('%H:%M') in atuais:
            repetidos += 1
            continue
        # (O tempo previsto, a ordem e os dias da linha ficam como estão.)
        rotas.salvar_item(rota, item, {
            'ponto_id': ponto.id, 'modelo_id': modelo.id,
            'horarios': ', '.join(atuais + [h.strftime('%H:%M')]),
            'tempo_previsto_min': item.tempo_previsto_min or '', 'ordem': item.ordem,
            'dias_semana': item.dias_semana or ''})
        incluidos += 1
    db.session.flush()
    conta = {'incluidos': incluidos, 'repetidos': repetidos}
    if mexidos:
        conta['turnos'] = list(mexidos.values())
    return conta


def recado_das_linhas(conta):
    """"3 horários incluídos na rota. 1 já estava na rota e não foi repetido."
    — com a contagem do que entrou de fato."""
    n, m = conta['incluidos'], conta['repetidos']
    partes = []
    if n:
        partes.append(f'{n} horário{"s" if n > 1 else ""} incluído{"s" if n > 1 else ""} na rota.')
    else:
        partes.append('Nenhum horário novo: a rota já tinha todos os que você escreveu.')
    if m and n:
        partes.append(f'{m} já estava{"m" if m > 1 else ""} na rota e não '
                      f'{"foram repetidos" if m > 1 else "foi repetido"}.')
    return ' '.join(partes)


def linhas_da_rota(rota):
    """[{'hora', 'item', 'ponto', 'checklist', 'dia_seguinte'}] em ordem de
    horário (as de frequência, "a cada N min", no fim). ``dia_seguinte``: o
    horário cai depois da meia-noite num turno que começou no dia anterior."""
    virada = rota.hora_fim <= rota.hora_inicio
    linhas = []
    for item in rota.itens:
        if not item.is_active:
            continue
        horas = [x.strip() for x in (item.horarios or '').split(',') if x.strip()]
        for h in horas:
            linhas.append({'hora': h, 'item': item, 'ponto': item.ponto,
                           'checklist': item.modelo,
                           'dia_seguinte': virada and h < rota.hora_inicio.strftime('%H:%M')})
        if item.frequencia_min:
            linhas.append({'hora': f'a cada {item.frequencia_min} min', 'item': item,
                           'ponto': item.ponto, 'checklist': item.modelo})
        if item.horarios_por_dia and not horas and not item.frequencia_min:
            linhas.append({'hora': 'horários por dia', 'item': item, 'ponto': item.ponto,
                           'checklist': item.modelo})
    # Na ordem do TURNO (teste de estresse 3): no noturno, a madrugada é do
    # dia seguinte ao começo do turno — 01:00 vem depois de 23:00. A ordem
    # do relógio punha a madrugada no começo da rota.
    from facilities.rotas.servico import minutos_no_turno

    def ordem(x):
        fixa = x['hora'][:1].isdigit()
        return (not fixa, minutos_no_turno(rota, x['hora']) if fixa else 0, x['hora'])
    return sorted(linhas, key=ordem)


def remover_horario(rota, item, hora):
    """Tira um horário da área na rota (só deste turno); sem horário nenhum, a
    área sai da rota — de todos os turnos (o histórico fica). → os outros
    turnos que mudaram."""
    from facilities.rotas import roteiros
    if item.rota_id != rota.id:
        raise CadastroInvalido('Esta linha não é desta rota.')
    atuais = [x.strip() for x in (item.horarios or '').split(',') if x.strip()]
    if hora in atuais and len(atuais) > 1:
        item.horarios = ', '.join(x for x in atuais if x != hora)
        db.session.flush()
        return []
    return roteiros.ativar_area(rota, item, False)
