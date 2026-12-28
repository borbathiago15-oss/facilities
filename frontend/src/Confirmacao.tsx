// Perguntas NA PRÓPRIA TELA, no lugar das caixas do navegador (confirm,
// prompt, alert). No aplicativo instalado, no navegador embutido e com "não
// mostrar mais diálogos" marcado, a caixa não aparece, a resposta é "não" e o
// botão parecia não fazer nada (teste 360-2). Nenhum botão fica sem efeito.
import { type ReactNode, useId, useState } from 'react';

/** A pergunta antes de um envio que não se desfaz, com os dois botões. */
export function Confirmacao({ pergunta, sim, ocupado, aoConfirmar, aoCancelar }: {
  pergunta: ReactNode; sim: string; ocupado?: boolean; aoConfirmar: () => void; aoCancelar: () => void;
}) {
  return (
    <div className="alert alert-primary small mt-2 mb-1 w-100" role="alertdialog" aria-label="Confirmação"
      data-testid="confirmacao">
      <p className="mb-2">{pergunta}</p>
      <div className="d-flex flex-wrap gap-2">
        <button className="btn btn-primary btn-sm fw-bold" type="button" disabled={ocupado} autoFocus
          onClick={aoConfirmar}>{ocupado ? 'Enviando…' : sim}</button>
        <button className="btn btn-outline-secondary btn-sm" type="button" disabled={ocupado}
          onClick={aoCancelar}>Cancelar</button>
      </div>
    </div>
  );
}

/** Uma resposta de uma linha, com Enviar e Cancelar. Não é um ``<form>``:
 *  pode ficar dentro do formulário da tela (Enter envia, Esc cancela). O que
 *  foi digitado fica no campo se o envio for recusado. */
export function PerguntaComTexto({ pergunta, falta, inicial = '', sim = 'Enviar', ocupado, erro, aoEnviar, aoCancelar }: {
  pergunta: string;
  /** O recado de quando a pessoa manda o campo em branco. */
  falta: string;
  inicial?: string; sim?: string; ocupado?: boolean;
  /** A recusa do servidor (ou a falta de sinal). */
  erro?: string | null;
  /** Recebe o texto já sem os espaços das pontas, nunca vazio. */
  aoEnviar: (texto: string) => void;
  aoCancelar: () => void;
}) {
  const id = useId();
  const [texto, setTexto] = useState(inicial);
  const [vazio, setVazio] = useState(false);
  const enviar = () => {
    if (ocupado) return;
    const limpo = texto.trim();
    setVazio(!limpo);
    if (limpo) aoEnviar(limpo);
  };
  const recado = vazio ? falta : erro;
  return (
    <div className="border rounded p-2 small mt-2 mb-1 w-100" data-testid="pergunta">
      <label className="form-label fw-semibold mb-1" htmlFor={id}>{pergunta}</label>
      <input className="form-control form-control-sm mb-2" id={id} type="text" value={texto} autoFocus
        readOnly={ocupado} onChange={(ev) => setTexto(ev.target.value)}
        onKeyDown={(ev) => {
          if (ev.key === 'Enter') { ev.preventDefault(); enviar(); }
          if (ev.key === 'Escape' && !ocupado) aoCancelar();
        }} />
      {recado && <div className="alert alert-danger py-1 px-2 mb-2" role="alert">{recado}</div>}
      <div className="d-flex flex-wrap gap-2">
        <button className="btn btn-primary btn-sm fw-bold" type="button" disabled={ocupado} onClick={enviar}>
          {ocupado ? 'Enviando…' : sim}</button>
        <button className="btn btn-outline-secondary btn-sm" type="button" disabled={ocupado}
          onClick={aoCancelar}>Cancelar</button>
      </div>
    </div>
  );
}
