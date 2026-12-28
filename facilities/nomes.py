"""O nome de um lugar, escrito de um jeito só (teste 360, 27/12/2026).

O que havia: cada tela, etiqueta, aviso e relatório montava o "onde" à mão —
``f'{ponto.ambiente.nome} · {ponto.nome}'`` em mais de trinta lugares. No
cadastro simplificado o ambiente leva o MESMO nome da área e o setor é o
"Geral" escondido, então saía "Banheiro 01 · Banheiro 01" na OS, no aviso,
no relatório e na página do QR, e "Banheiro 01 · Geral" na etiqueta; a
entrada criada pela rota pronta saía "Recepção · Entrada — Recepção". E cada
lugar punha os níveis numa ordem (a página do ponto escrevia setor, ambiente
e local; a OS, local, ambiente e ponto).

A regra, uma só (``juntar``):

* a ordem é a da estrutura, do geral para o específico:
  **cliente › contrato › operação › setor › ambiente › ponto**;
* o separador é sempre `` · `` (com os espaços): nada sai colado;
* segmento vazio não entra;
* o mesmo nome não entra duas vezes — e "o mesmo" não liga para maiúscula,
  acento, espaço a mais nem pontuação ("Banheiro  01" = "banheiro 01" =
  "Banheiro-01");
* o nível de cima que já está escrito dentro do nome do nível de baixo não
  se repete ("Recepção · Entrada — Recepção" → "Entrada — Recepção"). O
  contrário não vale: o ponto "Pia" dentro do ambiente "Copa e pia" continua
  aparecendo, porque é ele que diz ONDE;
* o setor "Geral" do cadastro simplificado (``SETOR_OCULTO``) não aparece:
  ele existe só para a árvore fechar, e não diz nada a quem lê.

O texto que já foi GRAVADO com a repetição (o "Onde?" de um chamado antigo,
o título de um aviso) passa pela mesma regra na hora de mostrar: ``juntar``
separa o texto pelo `` · `` antes de comparar.

As telas em React têm a mesma regra em ``frontend/src/nomes.ts``; os casos de
``frontend/src/nomes.casos.json`` rodam nos dois lados (``tests/test_nomes.py``
e ``nomes.test.ts``), para um não se afastar do outro.

Os três níveis de cima, na tela (decisão do dono, 27/12/2026):
**Cliente › Contrato › Operação** — o cliente (``Contratante``), o contrato
que agrupa as operações (``Contrato``) e a operação, a frente de serviço
dentro do contrato (a tabela ``clients`` de sempre: "Armazém 1", "Swap").
``ROTULO_*`` são os nomes que a tela usa; ninguém escreve outro.
"""
import re
import unicodedata

SEPARADOR = ' · '
# O setor que o cadastro simplificado cria sozinho (``cadastros/centros.py``).
SETOR_OCULTO = 'Geral'

ROTULO_CLIENTE = 'Cliente'
ROTULO_CONTRATO = 'Contrato'
ROTULO_OPERACAO = 'Operação'

_NAO_ALFANUMERICO = re.compile(r'[\W_]+', re.UNICODE)
_ESPACOS = re.compile(r'\s+')
# O que sobra na ponta de um pedaço depois de separar ("— Recepção", "Copa ·").
_PONTAS = ' \t\r\n·-–—/|,;:'


def chave(texto):
    """O nome reduzido ao que importa para comparar: sem acento, em
    minúsculas, só letras e números, um espaço entre as palavras."""
    sem_acento = ''.join(c for c in unicodedata.normalize('NFD', str(texto or ''))
                         if unicodedata.category(c) != 'Mn')
    return _NAO_ALFANUMERICO.sub(' ', sem_acento.lower()).strip()


def mesmo_nome(a, b):
    """Os dois textos são o mesmo nome (sem ligar para caixa, acento, espaço
    e pontuação)? Vazio não é igual a nada."""
    ka = chave(a)
    return bool(ka) and ka == chave(b)


def _limpo(texto):
    return _ESPACOS.sub(' ', str(texto or '')).strip(_PONTAS)


def _pedacos(partes):
    """Os segmentos, um a um: cada parte é separada pelo `` · `` (o texto
    antigo já gravado com vários níveis), limpa, e a vazia sai."""
    saida = []
    for parte in partes:
        if parte is None or parte is False:
            continue
        for pedaco in str(parte).split('·'):
            limpo = _limpo(pedaco)
            if limpo and chave(limpo):
                saida.append(limpo)
    return saida


def _contido(menor, maior):
    """As palavras de ``menor`` aparecem, juntas e na ordem, dentro de
    ``maior`` (que tem mais palavras)? Só número não conta: o "2" do andar
    não é o "2" de "Banheiro 2"."""
    a, b = menor.split(), maior.split()
    if not a or len(a) >= len(b) or not any(c.isalpha() for c in menor):
        return False
    return any(b[i:i + len(a)] == a for i in range(len(b) - len(a) + 1))


def segmentos(*partes):
    """Os segmentos que ``juntar`` escreve, na ordem, já sem repetição."""
    pedacos = _pedacos(partes)
    chaves = [chave(p) for p in pedacos]
    saida, vistos = [], set()
    for i, (pedaco, k) in enumerate(zip(pedacos, chaves)):
        if k in vistos:
            continue
        # O nível de cima já escrito dentro de um nível de baixo não repete.
        if any(_contido(k, depois) for depois in chaves[i + 1:]):
            continue
        vistos.add(k)
        saida.append(pedaco)
    return saida


def juntar(*partes, separador=SEPARADOR):
    """Os níveis de um lugar numa linha só, do geral para o específico, sem
    repetir nome e com separador de verdade. Ver o cabeçalho do módulo."""
    return separador.join(segmentos(*partes))


def sem_repetir(titulo, *partes, separador=SEPARADOR):
    """O complemento de um título: ``partes`` juntas, sem o que o título já
    diz. Para a tela que escreve o nome do ponto em cima e o resto embaixo
    ("Banheiro 01" / "GL Armazém 1"), em vez de repetir o ponto na linha de
    baixo. Devolve '' quando não sobra nada."""
    do_titulo = [chave(p) for p in _pedacos([titulo])]
    resto = [p for p in segmentos(*partes)
             if chave(p) not in do_titulo
             and not any(_contido(chave(p), t) for t in do_titulo)]
    return separador.join(resto)


# ── O ponto com QR ────────────────────────────────────────────────────────

def _setor_visivel(nome):
    return None if mesmo_nome(nome, SETOR_OCULTO) else nome


def partes_do_ponto(ponto, com_setor=False, com_operacao=False, com_cliente=False):
    """Os níveis de um ponto, do geral para o específico (crus: quem escreve
    é ``juntar``). O setor "Geral" do cadastro simplificado nunca entra."""
    amb = getattr(ponto, 'ambiente', None)
    setor = getattr(amb, 'setor', None)
    operacao = getattr(setor, 'local', None)
    partes = []
    if com_cliente and operacao is not None:
        partes += partes_da_operacao(operacao)[:-1]
    if com_operacao and operacao is not None:
        partes.append(operacao.name)
    if com_setor and setor is not None:
        partes.append(_setor_visivel(setor.nome))
    partes.append(amb.nome if amb is not None else None)
    partes.append(getattr(ponto, 'nome', None))
    return partes


def onde(ponto, com_setor=False, com_operacao=False, com_cliente=False):
    """Onde fica o ponto, numa linha: "GL Armazém 1 · Banheiro 01"."""
    if ponto is None:
        return ''
    return juntar(*partes_do_ponto(ponto, com_setor, com_operacao, com_cliente))


def contexto_do_ponto(ponto, com_setor=True, com_operacao=True, com_cliente=False):
    """O que vai EMBAIXO do nome do ponto: os níveis de cima, sem repetir o
    que o nome do ponto já diz."""
    if ponto is None:
        return ''
    partes = partes_do_ponto(ponto, com_setor, com_operacao, com_cliente)[:-1]
    return sem_repetir(getattr(ponto, 'nome', ''), *partes)


def ambiente_e_setor(ambiente, setor, ponto=None):
    """A linha "ambiente · setor" da etiqueta e das listas de pontos, sem o
    setor escondido e sem repetir o nome do ponto que vai escrito acima."""
    return sem_repetir(ponto, _setor_visivel(setor), ambiente)


# ── Cliente › Contrato › Operação ─────────────────────────────────────────

def partes_da_operacao(operacao):
    """``[cliente, contrato, operação]`` de uma operação (o ``Client``).
    Operação antiga, sem cliente: só ela."""
    if operacao is None:
        return []
    cliente = getattr(operacao, 'contratante', None)
    contrato = getattr(operacao, 'contrato', None)
    return [cliente.nome if cliente is not None else None,
            contrato.nome if contrato is not None else None,
            operacao.name]


def hierarquia(operacao):
    """A operação com o cliente e o contrato na frente, numa linha:
    "Grupo GL · Armazém 1" (o contrato com o mesmo nome do cliente não se
    repete)."""
    return juntar(*partes_da_operacao(operacao))


def linhas_da_hierarquia(cliente=None, contrato=None, operacao=None):
    """As linhas "Cliente: …", "Contrato: …", "Operação: …" de uma etiqueta
    ou de um cabeçalho — cada nível com o nome dele. O contrato que tem o
    mesmo nome do cliente (o contrato único de quem só tem um) não ganha
    linha: seria o nome duas vezes."""
    linhas = []
    if _limpo(cliente):
        linhas.append((ROTULO_CLIENTE + ':', _limpo(cliente)))
    if _limpo(contrato) and not mesmo_nome(contrato, cliente):
        linhas.append((ROTULO_CONTRATO + ':', _limpo(contrato)))
    linhas.append((ROTULO_OPERACAO + ':', _limpo(operacao)))
    return linhas
