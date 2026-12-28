// "Ver como" (teste 360 de 26/12/2026): o administrador vê o sistema como
// outra pessoa da equipe, sem senha temporária. Quem decide tudo é o servidor
// (core/ver_como.py): aqui ficam a faixa do modo, que aparece em TODA tela
// enquanto ele dura, e a troca de pessoa (entrar e sair), que recarrega a
// página para o menu, as telas e a cópia do aparelho serem de quem é.
import { useEffect, useRef, useState } from 'react';
import { enviarBruto, type Eu } from './api';

export type ModoVerComo = NonNullable<Eu['ver_como']>;

/** As telas guardadas neste aparelho para abrir sem sinal são de quem estava
 * na tela: ao trocar de pessoa, saem (o mesmo que o "Sair" faz). */
function apagarTelasGuardadas(): Promise<unknown> {
  const feito: Promise<unknown>[] = [];
  if (typeof caches !== 'undefined' && caches.delete) {
    feito.push(caches.delete('trino-telas').catch(() => undefined));
  }
  if (typeof navigator !== 'undefined' && navigator.serviceWorker?.controller) {
    navigator.serviceWorker.controller.postMessage({ tipo: 'apagar-telas' });
  }
  return Promise.all(feito);
}

/** Entra no modo (ou sai dele): envia, apaga as cópias do aparelho e abre o
 * destino recarregando a página. Devolve o recado do erro, se não trocou. */
export async function trocarDePessoa(url: string, corpo: Record<string, unknown> = {}): Promise<string | null> {
  let resp: Response;
  try {
    resp = await enviarBruto(url, {
      method: 'POST', body: JSON.stringify(corpo),
      headers: { Accept: 'application/json', 'Content-Type': 'application/json' },
    });
  } catch {
    return 'Sem conexão com o servidor. Confira a internet e tente de novo.';
  }
  const dados = (await resp.json().catch(() => null)) as { destino?: string; error?: string } | null;
  if (!resp.ok || !dados?.destino) {
    return dados?.error || 'Não foi possível trocar agora. Tente de novo.';
  }
  await apagarTelasGuardadas();
  window.location.assign(dados.destino);
  return null;
}

/** A faixa do modo, no alto de toda tela: quem está vendo, como quem, se os
 * envios valem, e a saída.
 *
 * `semAcesso`: a tela aberta foi recusada por falta de acesso (403). A faixa
 * NÃO some nem fica muda: diz que é a PESSOA VISTA que não tem acesso e o que
 * fazer — voltar ao início (`inicio`) ou sair do modo. A página de erro do
 * servidor desenha a mesma faixa (templates/base.html). */
export function FaixaVerComo({ modo, semAcesso, inicio }: { modo: ModoVerComo; semAcesso?: boolean; inicio?: string }) {
  const [saindo, setSaindo] = useState(false);
  const [erro, setErro] = useState<string | null>(null);
  const faixa = useRef<HTMLDivElement>(null);

  // O resto da tela desce a altura da faixa (o topo e o menu são fixos).
  useEffect(() => {
    const raiz = document.documentElement;
    const medir = () => {
      const altura = faixa.current?.offsetHeight || 0;
      if (altura) raiz.style.setProperty('--ver-como-h', `${altura}px`);
    };
    document.body.classList.add('fc-em-ver-como');
    medir();
    const vigia = typeof ResizeObserver !== 'undefined' ? new ResizeObserver(medir) : null;
    if (vigia && faixa.current) vigia.observe(faixa.current);
    return () => {
      vigia?.disconnect();
      document.body.classList.remove('fc-em-ver-como');
      raiz.style.removeProperty('--ver-como-h');
    };
  }, []);

  const sair = () => {
    if (saindo) return;
    setSaindo(true);
    setErro(null);
    trocarDePessoa(modo.sair).then((falha) => {
      if (falha) { setErro(falha); setSaindo(false); }
    });
  };

  return (
    <div className="fc-ver-como" ref={faixa} role="region" aria-label="Modo Ver como" data-testid="faixa-ver-como">
      <p className="fc-ver-como-texto">
        <i className="bi bi-eye-fill" aria-hidden="true"></i>{' '}
        <strong>Modo Ver como</strong> · você ({modo.admin}) está vendo o sistema como{' '}
        <strong>{modo.pessoa}</strong> ({modo.perfil})<span className="fc-ver-como-desde">, desde {modo.desde}</span>.{' '}
        {modo.agir
          ? `Os envios valem: o que você enviar fica gravado em nome de ${modo.pessoa}.`
          : 'Só para ver: os envios ficam bloqueados.'}
        {semAcesso && (
          <span className="fc-ver-como-sem-acesso" role="status" data-testid="ver-como-sem-acesso">
            <strong>{modo.pessoa} não tem acesso a esta tela.</strong>{' '}
            Volte ao início ou saia do Ver como (botão “Voltar ao Administrador”).
          </span>
        )}
        {erro && <span role="alert"> {erro}</span>}
      </p>
      <span className="fc-ver-como-acoes">
        {semAcesso && inicio && (
          <a className="btn btn-outline-light btn-sm fw-bold" href={inicio}>
            <i className="bi bi-house" aria-hidden="true"></i> Voltar ao início
          </a>
        )}
        <button className="btn btn-light btn-sm fw-bold" type="button" disabled={saindo} onClick={sair}>
          <i className="bi bi-box-arrow-left" aria-hidden="true"></i> Voltar ao Administrador
        </button>
      </span>
    </div>
  );
}
