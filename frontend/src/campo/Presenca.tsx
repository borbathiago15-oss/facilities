// O pedido de presença (D48): pergunta ao servidor a cada minuto com a tela à
// vista. O aviso no celular também chega; quem está com o app aberto vê aqui.
//
// A regra da confirmação (teste de persona, 27/12/2026 — a mesma da chegada,
// `gps.ts`): ABRIR o aplicativo ou o link do aviso não confirma nada; só o
// toque em "Confirmar presença" confirma, e só com a localização VÁLIDA do
// celular naquele instante. Sem localização, a tela diz o motivo e o que
// fazer — e nada é enviado como confirmado. Quem diz "Presença confirmada" é
// o servidor: a recusa dele (longe da operação, posição imprecisa) aparece
// com o motivo e o que fazer, e o pedido continua na tela.
import { useCallback, useEffect, useState } from 'react';
import { chamar, ErroDaApi } from '../api';
import { gpsValido, obterGps, semLocalizacao } from './gps';
import { envioDoOperador, lerOperador } from './operador';

type Pedido = { id: number; rota: string; ate: string; local_id?: number };
/** Por que a presença NÃO foi confirmada: ``titulo`` e o motivo com o que
 *  fazer. ``marca``: para o teste achar cada caso. */
type Recusa = { marca: string; titulo: string; texto: string };

export function Presenca({ conta }: { conta?: number }) {
  const [pedido, setPedido] = useState<Pedido | null>(null);
  const [recado, setRecado] = useState('');
  const [recusa, setRecusa] = useState<Recusa | null>(null);
  const [enviando, setEnviando] = useState(false);

  const perguntar = useCallback(() => {
    if (document.hidden || navigator.onLine === false) return;
    chamar<{ pedido: Pedido | null }>('/app/api/presenca')
      .then((x) => setPedido(x.pedido))
      .catch(() => {});
  }, []);

  useEffect(() => {
    perguntar();
    const relogio = setInterval(perguntar, 60_000);
    document.addEventListener('visibilitychange', perguntar);
    return () => {
      clearInterval(relogio);
      document.removeEventListener('visibilitychange', perguntar);
    };
  }, [perguntar]);

  // A recusa é do pedido que estava na tela: o pedido seguinte começa limpo.
  const pedidoId = pedido?.id;
  useEffect(() => { setRecusa(null); }, [pedidoId]);

  if (!pedido && !recado) return null;

  async function confirmar(p: Pedido) {
    setEnviando(true);
    setRecado('');
    try {
      // A posição é lida AGORA, no toque: sem ela, nada é enviado.
      const gps = await obterGps();
      const falta = semLocalizacao(gps);
      if (falta || !gpsValido(gps)) {
        setRecusa({ marca: 'presenca-sem-localizacao', titulo: 'Presença NÃO confirmada: sem localização.',
                    texto: falta ? `${falta.motivo} ${falta.acao}` : 'Ligue a localização (GPS) do celular e tente de novo.' });
        return;
      }
      setRecusa(null);
      const x = await chamar<{ mensagem: string }>(`/app/api/presenca/${p.id}`, {
        method: 'POST',
        body: JSON.stringify({ gps, ...envioDoOperador(conta ? lerOperador(conta) : null, p.local_id) }),
      });
      // Só a resposta positiva do servidor vira "Presença confirmada".
      setPedido(null);
      setRecado(x.mensagem);
      setTimeout(() => { setRecado(''); perguntar(); }, 4000);
    } catch (e) {
      const erro = e as ErroDaApi;
      setRecusa(erro.status === 0
        ? { marca: 'presenca-sem-sinal', titulo: 'Presença NÃO confirmada: sem sinal.',
            texto: 'A confirmação precisa de internet. Vá para onde o sinal pega e toque em “Tentar de novo”.' }
        : { marca: 'presenca-recusada', titulo: 'Presença NÃO confirmada.',
            texto: erro.message || 'Não foi possível confirmar. Tente de novo.' });
    } finally {
      setEnviando(false);
    }
  }

  return (
    <div className="fc-presenca" role="alert">
      {recado && <div className="fw-semibold mb-2">{recado}</div>}
      {pedido && (
        <>
          {!recado && !recusa && (
            <div className="fw-semibold mb-2">
              Confirme que você está no posto (até {pedido.ate}). O aplicativo confere a localização do celular neste momento.
            </div>
          )}
          {recusa && (
            <div className="mb-2 text-break" data-testid={recusa.marca}>
              <div className="fw-semibold">{recusa.titulo}</div>
              <div className="small">{recusa.texto}</div>
              <div className="small">
                Se não der até {pedido.ate}, avise o supervisor: ele lança a sua presença na Equipe de hoje.
              </div>
            </div>
          )}
          <button type="button" className="btn btn-light btn-lg w-100 fw-bold" disabled={enviando}
            onClick={() => confirmar(pedido)}>
            {enviando ? 'Conferindo a localização…' : recusa ? 'Tentar de novo' : 'Confirmar presença'}
          </button>
        </>
      )}
    </div>
  );
}
