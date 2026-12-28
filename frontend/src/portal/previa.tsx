// A prévia do portal para o administrador: o modo "Ver como" de uma conta de
// cliente. Quem garante que é só leitura é o servidor (core/ver_como.py):
// nenhum envio passa. Aqui ficam o aviso na tela, o desligar dos botões de
// envio e o atalho para entrar na prévia.
import { createContext, useContext, useState } from 'react';
import { CampoBusca, SemResultado, useBusca } from '../Busca';
import { juntar } from '../nomes';
import { trocarDePessoa } from '../VerComo';
import type { ContaDaPrevia } from './tipos';

export const AVISO_DA_PREVIA = 'Prévia do portal — o cliente não foi avisado e nada foi cobrado';

/** ``true`` quando a tela do portal é a prévia do administrador. */
export const Previa = createContext(false);
export const usePrevia = () => useContext(Previa);

export function FaixaDaPrevia() {
  return (
    <div className="alert alert-warning" role="status" data-testid="previa-do-portal">
      <strong className="d-block"><i className="bi bi-eye" aria-hidden="true"></i> {AVISO_DA_PREVIA}</strong>
      <span className="small">É o que o cliente vê, só para conferir: os botões de enviar ficam desligados. Para voltar, use a faixa no alto da tela.</span>
    </div>
  );
}

/** Embaixo de um botão de envio desligado, o porquê. */
export function NadaEEnviado() {
  return usePrevia() ? <p className="small text-muted mt-1 mb-0">Na prévia nada é enviado.</p> : null;
}

/** O atalho do administrador: abre o portal como uma conta de cliente. */
export function VerPortalComoCliente({ contas }: { contas: ContaDaPrevia[] }) {
  const [abrindo, setAbrindo] = useState<number | null>(null);
  const [erro, setErro] = useState<string | null>(null);
  const { busca, setBusca, achados, buscando } = useBusca(contas, (c) => [c.nome, c.cliente]);
  const abrir = (conta: ContaDaPrevia) => {
    setAbrindo(conta.id);
    setErro(null);
    trocarDePessoa(conta.url).then((falha) => {
      if (falha) { setErro(falha); setAbrindo(null); }
    });
  };
  return (
    <details className="fc-cartao mb-3" data-testid="ver-portal-como-cliente">
      <summary className="fw-bold"><i className="bi bi-eye" aria-hidden="true"></i> Ver o portal como o cliente vê (prévia)</summary>
      <p className="small text-muted mt-2">Abre as telas do cliente só para ver, mesmo antes de o portal ser ligado: nada é enviado, nada é cobrado e o cliente não é avisado.</p>
      {erro && <p className="alert alert-danger small" role="alert">{erro}</p>}
      {contas.length ? (
        <>
          <CampoBusca id="busca-previa" rotulo="Buscar conta de cliente" dica="Nome da pessoa ou do cliente" busca={busca} aoMudar={setBusca}
            achados={achados.length} total={contas.length} um="conta" varios="contas" />
          <div className="d-flex flex-wrap gap-2">
            {achados.map((c) => (
              <button type="button" className="btn btn-sm btn-outline-dark" key={c.id} disabled={abrindo !== null} onClick={() => abrir(c)}>
                {abrindo === c.id ? 'Abrindo…' : juntar(c.cliente, c.nome)}
              </button>
            ))}
          </div>
          {buscando && !achados.length && <SemResultado busca={busca} dica="o nome da pessoa ou do cliente" limpar={() => setBusca('')} />}
        </>
      ) : <p className="small mb-0">Ainda não há conta de cliente para abrir. Crie o acesso em Pessoas e acessos, com o perfil Cliente, ligado a um cliente ativo.</p>}
    </details>
  );
}
