"""Etiquetas de QR em PDF (A4, 2 colunas × 4 linhas): o padrão Trino Facilities.

Cada etiqueta (decisão do dono, 22/10/2026):

* no alto, a logo do Trino Facilities e a logo do cliente (ou o nome dele,
  enquanto não houver logo);
* o QR com o endereço ``/q/<código>`` e, ao lado, o NÚMERO do ponto no local
  (QR 001, 002… na ordem de cadastro: é a ordem de colar no posto), o nome do
  ponto, o ambiente e o setor (sem o setor "Geral" e sem repetir o nome do
  ponto: ``nomes.ambiente_e_setor``) e — por extenso — "Cliente: …",
  "Contrato: …" (só quando o contrato não tem o nome do cliente) e
  "Operação: …" (``nomes.linhas_da_hierarquia``): antes o cliente só aparecia
  no cabeçalho (e sumia quando havia logo) e a operação ia sem dizer o que era;
* embaixo, o que fazer com o QR ("aponte a câmera…") e o código em texto,
  para conferir a etiqueta sem ler o QR;
* o QR da ENTRADA do local sai com uma faixa escura (``FAIXA_DA_ENTRADA``).

As LINHAS e os textos fixos são um só para o PDF e para a prévia da tela
(``linha_onde``, ``linhas_de_cliente_e_local``, ``FAIXA_DA_ENTRADA``,
``RODAPE``, ``textos_da_previa``): a tela não escreve nada por conta própria,
só desenha o que vem daqui — o que a pessoa confere é o que sai no papel.

Feita com o reportlab, que o sistema já usa no relatório da Passagem.
"""
import io
import os

from reportlab.graphics import renderPDF
from reportlab.graphics.barcode.qr import QrCodeWidget
from reportlab.graphics.shapes import Drawing
from reportlab.lib.pagesizes import A4
from reportlab.lib.units import mm
from reportlab.lib.utils import ImageReader, simpleSplit
from reportlab.pdfgen import canvas

from facilities import nomes

# Os textos fixos da etiqueta: o PDF e a prévia da tela escrevem os mesmos.
# "Local" aqui é o lugar físico aonde a pessoa chega (a entrada do prédio).
FAIXA_DA_ENTRADA = 'ENTRADA DO LOCAL — leia ao chegar'
RODAPE = 'Viu um problema aqui? Aponte a câmera do celular para o QR.'

COLUNAS, LINHAS = 2, 4
MARGEM = 12 * mm
LADO_QR = 36 * mm
ALTURA_LOGO = 8 * mm

# A marca vem do arquivo oficial (static/marca); a cor da faixa de entrada é
# a moldura preta do Trino.
MARCA = os.path.join(os.path.dirname(os.path.dirname(__file__)), 'static', 'marca',
                     'trino-facilities.png')
COR_FAIXA = (0.043, 0.051, 0.059)      # #0b0d0f
COR_DESTAQUE = (0.616, 0.125, 0.173)   # #9d202c


def _caber(texto, fonte, tamanho, largura):
    """Corta com reticências até o texto caber na largura (em pontos)."""
    from reportlab.pdfbase.pdfmetrics import stringWidth
    texto = texto or ''
    if stringWidth(texto, fonte, tamanho) <= largura:
        return texto
    while texto and stringWidth(texto + '…', fonte, tamanho) > largura:
        texto = texto[:-1]
    return texto.rstrip() + '…'


def _qr(c, url, x, y, lado):
    widget = QrCodeWidget(url, barLevel='M')
    x0, y0, x1, y1 = widget.getBounds()
    d = Drawing(lado, lado, transform=[lado / (x1 - x0), 0, 0, lado / (y1 - y0), 0, 0])
    d.add(widget)
    renderPDF.draw(d, c, x, y)


def matriz_do_qr(url):
    """As casas do QR, linha a linha (``'1'`` = casa escura): as MESMAS que
    saem no PDF (mesmo conteúdo, mesmo nível de correção). É o que a prévia
    da etiqueta desenha na tela (teste 360-2) — a tela não embute o PDF (a
    política de conteúdo do site não deixa) nem depende do leitor de PDF do
    aparelho para a pessoa conferir o que vai imprimir."""
    widget = QrCodeWidget(url, barLevel='M')
    widget.qr.make()
    return [''.join('1' if casa else '0' for casa in linha) for linha in widget.qr.modules]


def _imagem(dados):
    if not dados:
        return None
    try:
        return ImageReader(io.BytesIO(dados))
    except Exception:
        return None


def _desenhar_logo(c, img, x, y, largura_max, alinhar_direita=False):
    """Desenha a logo com ALTURA_LOGO de altura, sem passar de ``largura_max``."""
    lw, lh = img.getSize()
    altura = ALTURA_LOGO
    largura = altura * lw / lh
    if largura > largura_max:
        largura, altura = largura_max, largura_max * lh / lw
    if alinhar_direita:
        x = x - largura
    c.drawImage(img, x, y + (ALTURA_LOGO - altura) / 2, largura, altura,
                mask='auto', preserveAspectRatio=True)


def linhas_de_cliente_e_local(cliente, nome_local, contrato=None):
    """As linhas "Cliente: …", "Contrato: …" e "Operação: …" da etiqueta (o
    PDF e a prévia da tela escrevem as mesmas). O contrato com o mesmo nome
    do cliente não ganha linha; operação sem cliente ligado: só ela."""
    return nomes.linhas_da_hierarquia(cliente, contrato, nome_local)


def linha_onde(item):
    """A linha "ambiente · setor" de uma etiqueta, pronta: sem o setor
    "Geral" e sem repetir o nome do ponto, que vai escrito logo acima
    ("Banheiro 01" no ambiente "Banheiro 01" não sai duas vezes). Vazia
    quando não sobra nada a dizer."""
    if item.get('onde') is not None:
        return item['onde']
    return nomes.ambiente_e_setor(item.get('ambiente'), item.get('setor'), item.get('nome'))


def textos_da_previa(nome_local, cliente=None, contrato=None):
    """O que a prévia da tela precisa para escrever a etiqueta IGUAL ao PDF:
    as linhas de cliente, contrato e operação e os dois textos fixos."""
    return {'linhas': [{'rotulo': r, 'valor': v}
                       for r, v in linhas_de_cliente_e_local(cliente, nome_local, contrato)],
            'faixa_da_entrada': FAIXA_DA_ENTRADA, 'rodape': RODAPE}


def gerar(nome_local, itens, cliente=None, logo_cliente=None, contrato=None):
    """``itens``: dicionários com nome, setor, ambiente, codigo, url e, se
    houver, numero, entrada e ``onde`` (a linha do ambiente já pronta)."""
    marca = _imagem(open(MARCA, 'rb').read()) if os.path.exists(MARCA) else None
    logo = _imagem(logo_cliente)
    buf = io.BytesIO()
    c = canvas.Canvas(buf, pagesize=A4)
    c.setTitle(f'Etiquetas de QR — {nome_local}')
    largura, altura = A4
    w = (largura - 2 * MARGEM) / COLUNAS
    h = (altura - 2 * MARGEM) / LINHAS
    por_pagina = COLUNAS * LINHAS
    for i, item in enumerate(itens):
        if i and i % por_pagina == 0:
            c.showPage()
        pos = i % por_pagina
        col, lin = pos % COLUNAS, pos // COLUNAS
        x = MARGEM + col * w
        y = altura - MARGEM - (lin + 1) * h
        _etiqueta(c, x, y, w, h, item, nome_local, cliente, marca, logo, contrato)
    c.save()
    buf.seek(0)
    return buf


def _etiqueta(c, x, y, w, h, item, nome_local, cliente, marca, logo, contrato=None):
    # Linha de corte.
    c.setDash(2, 3)
    c.setStrokeGray(0.6)
    c.rect(x + 2 * mm, y + 2 * mm, w - 4 * mm, h - 4 * mm)
    c.setDash()
    esq, dir_ = x + 6 * mm, x + w - 6 * mm
    topo = y + h - 6 * mm

    # Cabeçalho: as duas logos.
    y_logo = topo - ALTURA_LOGO
    if marca is not None:
        _desenhar_logo(c, marca, esq, y_logo, (w - 12 * mm) / 2 - 2 * mm)
    else:
        c.setFont('Helvetica-Bold', 10)
        c.drawString(esq, y_logo + 2 * mm, 'Trino Facilities')
    if logo is not None:
        _desenhar_logo(c, logo, dir_, y_logo, (w - 12 * mm) / 2 - 2 * mm, alinhar_direita=True)
    elif cliente:
        c.setFillGray(0)
        c.setFont('Helvetica-Bold', 10)
        c.drawRightString(dir_, y_logo + 2.5 * mm,
                          _caber(cliente, 'Helvetica-Bold', 10, (w - 12 * mm) / 2 - 2 * mm))

    # Faixa da entrada.
    y_corpo = y_logo - 3 * mm
    if item.get('entrada'):
        c.setFillColorRGB(*COR_FAIXA)
        c.rect(esq, y_corpo - 6 * mm, dir_ - esq, 6 * mm, stroke=0, fill=1)
        c.setFillGray(1)
        c.setFont('Helvetica-Bold', 9.5)
        c.drawCentredString((esq + dir_) / 2, y_corpo - 4.2 * mm, FAIXA_DA_ENTRADA)
        y_corpo -= 8 * mm

    # QR à esquerda; número e textos à direita.
    lado = min(LADO_QR, y_corpo - (y + 14 * mm))
    _qr(c, item['url'], esq - 2 * mm, y_corpo - lado, lado)
    tx = esq + lado + 1 * mm
    largura_texto = dir_ - tx
    c.setFillColorRGB(*COR_DESTAQUE)
    c.setFont('Helvetica-Bold', 20)
    numero = item.get('numero')
    c.drawString(tx, y_corpo - 8 * mm, f'QR {numero:03d}' if numero else 'QR')
    c.setFillGray(0)
    # O nome do ponto é o que a pessoa procura: até duas linhas (uma só na
    # etiqueta da entrada, que perde altura para a faixa).
    max_linhas = 1 if item.get('entrada') else 2
    linhas = simpleSplit(item['nome'] or '', 'Helvetica-Bold', 10.5, largura_texto)
    if len(linhas) > max_linhas:
        linhas = linhas[:max_linhas - 1] + [_caber(' '.join(linhas[max_linhas - 1:]),
                                                   'Helvetica-Bold', 10.5, largura_texto)]
    c.setFont('Helvetica-Bold', 10.5)
    for n, linha in enumerate(linhas or ['']):
        c.drawString(tx, y_corpo - (14 + 4.5 * n) * mm, linha)
    base = y_corpo - (14 + 4.5 * max(len(linhas), 1)) * mm
    c.setFont('Helvetica', 8.5)
    onde = linha_onde(item)
    if onde:
        c.drawString(tx, base - 0.5 * mm, _caber(onde, 'Helvetica', 8.5, largura_texto))
    # De quem é e onde fica, por extenso (teste de estresse): a etiqueta solta
    # numa pilha tem de dizer o cliente, o contrato e a operação sem depender
    # da logo. Sem a linha do ambiente, estas sobem para o lugar dela.
    hierarquia = linhas_de_cliente_e_local(cliente, nome_local, contrato)
    # Três linhas na etiqueta da entrada (que perde altura para a faixa):
    # o passo encolhe para a última não encostar no rodapé.
    passo = (3.5 if item.get('entrada') and len(hierarquia) > 2 else 4) * mm
    y_linha = base - (4.5 if onde else 0.5) * mm
    for rotulo, valor in hierarquia:
        c.setFont('Helvetica-Bold', 8.5)
        c.drawString(tx, y_linha, rotulo)
        from reportlab.pdfbase.pdfmetrics import stringWidth
        recuo = stringWidth(rotulo + ' ', 'Helvetica-Bold', 8.5)
        # Nome comprido encolhe a letra antes de ser cortado: quem cola a
        # etiqueta precisa ler de que operação ela é.
        sobra, tamanho = largura_texto - recuo, 8.5
        while tamanho > 6.5 and stringWidth(valor, 'Helvetica', tamanho) > sobra:
            tamanho -= 0.5
        c.setFont('Helvetica', tamanho)
        c.drawString(tx + recuo, y_linha, _caber(valor, 'Helvetica', tamanho, sobra))
        y_linha -= passo

    # Rodapé: o que fazer e o código.
    c.setFillGray(0)
    c.setFont('Helvetica-Bold', 8)
    c.drawCentredString(x + w / 2, y + 10 * mm, RODAPE)
    c.setFont('Courier', 6.5)
    c.setFillGray(0.35)
    c.drawCentredString(x + w / 2, y + 6 * mm, item['codigo'])
