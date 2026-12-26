"""O link que acompanha um recado (teste 360-2).

A ação termina com ``flash('Ordem OS-12 aberta agora…')`` e o endereço de
volta. Quando o recado fala de UMA coisa que a pessoa vai querer abrir (a
ordem que acabou de nascer, a visita aberta), a ação diz qual é com
``ligar`` — e a tela mostra o recado com o botão para abri-la. Antes a
pessoa lia "Ordem aberta" e tinha de procurar a ordem na lista.
"""
from flask import g

CHAVE = 'link_do_recado'


def ligar(url, rotulo):
    """O próximo recado (que não seja de erro) leva este link."""
    setattr(g, CHAVE, {'url': url, 'rotulo': rotulo})


def retirar():
    """O link pedido neste pedido, uma vez só (ou ``None``)."""
    return g.pop(CHAVE, None)
