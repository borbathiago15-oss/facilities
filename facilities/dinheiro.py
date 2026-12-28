"""Dinheiro digitado na tela, lido de um jeito só (formato brasileiro).

"1.234,56", "1234,56", "R$ 150" e "150.50" valem. O que dá para ler de dois
jeitos ou não é dinheiro é RECUSADO com o motivo: "1,500" não vira 1,50 nem
1500 em silêncio. Vazio é ``None`` (não informado), nunca zero.
"""
import re
from decimal import Decimal

CENTAVO = Decimal('0.01')
MAXIMO = Decimal('1000000.00')
_COM_MILHAR = re.compile(r'[1-9]\d{0,2}(\.\d{3})+(,\d{1,2})?', re.ASCII)
_SIMPLES = re.compile(r'\d+([,.]\d{1,2})?', re.ASCII)


class ValorInvalido(ValueError):
    pass


def ler_valor(bruto, rotulo='O valor'):
    """O texto do campo → ``Decimal`` com centavos, ou ``None`` se vazio."""
    texto = str(bruto if bruto is not None else '')
    texto = texto.replace('R$', '').replace('\xa0', '').replace(' ', '').strip()
    if not texto:
        return None
    if len(texto) <= 20 and _COM_MILHAR.fullmatch(texto):
        texto = texto.replace('.', '').replace(',', '.')
    elif len(texto) <= 20 and _SIMPLES.fullmatch(texto):
        texto = texto.replace(',', '.')
    else:
        raise ValorInvalido(f'{rotulo}: escreva só o valor, como 1.234,56 (sem sinal de menos).')
    valor = Decimal(texto).quantize(CENTAVO)
    if valor > MAXIMO:
        raise ValorInvalido(f'{rotulo}: número grande demais. Confira o valor digitado.')
    return valor


def para_o_campo(valor):
    """``Decimal`` → "1234,56", como vem preenchido no formulário ('' sem valor)."""
    return '' if valor is None else f'{Decimal(valor):.2f}'.replace('.', ',')
