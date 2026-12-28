/* As ações das telas sem JavaScript embutido no HTML (Fase 9A: CSP sem
   'unsafe-inline'). Em vez de atributo de evento no HTML, a tela marca o elemento:

     data-auto-enviar            <select> que envia o formulário ao mudar
     data-ir-para="/x?id="       <select> que leva a /x?id=<valor> ao mudar
     data-voltar                 botão "voltar à tela anterior"
     data-recarregar             botão que recarrega a página
     data-remover="seletor"      botão que remove o ancestral mais próximo
     data-confirmar="texto"      <form> que pergunta NA PRÓPRIA PÁGINA antes de
                                 enviar ({nome} vira o data-nome do formulário)
     data-sem-envio              <form> que nunca envia (a tela usa fetch)
     data-acao="nome"            chama a função REGISTRADA em FC_ACOES.nome
     data-args='[1, "x"]'        os argumentos (JSON)
     data-com-elemento           passa também o próprio elemento, por último
     data-com-valor              passa o valor do campo como primeiro argumento
     data-ao-mudar="nome"        como data-acao, mas no "change"

   Só função registrada em window.FC_ACOES é chamada: texto injetado num
   atributo não consegue chamar qualquer função da página. */
(function () {
  'use strict';
  window.FC_ACOES = window.FC_ACOES || {};

  function chamar(nome, el, ev) {
    var fn = window.FC_ACOES[nome];
    if (typeof fn !== 'function') return;
    var args = [];
    if (el.hasAttribute('data-com-valor')) args.push(el.value);
    if (el.dataset.args) {
      try { args = args.concat(JSON.parse(el.dataset.args)); } catch (e) { return; }
    }
    if (el.hasAttribute('data-com-elemento')) args.push(el);
    if (ev) ev.preventDefault();
    fn.apply(null, args);
  }

  document.addEventListener('click', function (ev) {
    var el = ev.target.closest('[data-acao], [data-voltar], [data-recarregar], [data-remover]');
    if (!el) return;
    if (el.hasAttribute('data-voltar')) { ev.preventDefault(); history.back(); return; }
    if (el.hasAttribute('data-recarregar')) { ev.preventDefault(); location.reload(); return; }
    if (el.hasAttribute('data-remover')) {
      ev.preventDefault();
      var alvo = el.closest(el.getAttribute('data-remover'));
      if (alvo) alvo.remove();
      return;
    }
    chamar(el.getAttribute('data-acao'), el, ev);
  });

  document.addEventListener('change', function (ev) {
    var el = ev.target;
    if (!el || !el.matches) return;
    if (el.matches('[data-auto-enviar]') && el.form) { el.form.submit(); return; }
    if (el.matches('[data-ir-para]')) {
      location.href = el.getAttribute('data-ir-para') + encodeURIComponent(el.value);
      return;
    }
    if (el.matches('[data-ao-mudar]')) chamar(el.getAttribute('data-ao-mudar'), el, null);
  });

  // A pergunta é um quadro dentro do formulário: a caixa do navegador não
  // aparece no aplicativo instalado, em navegador embutido nem com "não
  // mostrar mais diálogos" — respondia "não" sozinha e o botão parecia morto.
  function elemento(tag, classe, texto) {
    var el = document.createElement(tag);
    el.className = classe;
    if (texto) el.textContent = texto;
    return el;
  }

  function tirarQuadro(f) {
    var antigo = f.querySelector('[data-quadro-confirmar]');
    if (antigo) antigo.remove();
  }

  function perguntar(f, texto, enviar) {
    tirarQuadro(f);
    var quadro = elemento('div', 'alert alert-primary small mt-2 mb-1 w-100');
    quadro.setAttribute('data-quadro-confirmar', '');
    quadro.setAttribute('role', 'alertdialog');
    quadro.setAttribute('aria-label', 'Confirmação');
    var sim = elemento('button', 'btn btn-primary btn-sm fw-bold me-2', 'Confirmar');
    var nao = elemento('button', 'btn btn-outline-secondary btn-sm', 'Cancelar');
    sim.type = 'button';
    nao.type = 'button';
    sim.addEventListener('click', function () { quadro.remove(); enviar(); });
    nao.addEventListener('click', function () { quadro.remove(); });
    quadro.appendChild(elemento('p', 'mb-2', texto));
    quadro.appendChild(sim);
    quadro.appendChild(nao);
    f.appendChild(quadro);
    sim.focus();
  }

  function enviarConfirmado(f, botao) {
    // Um campo mudou e ficou inválido depois da pergunta: diz o que houve.
    if (!botao || !botao.formNoValidate) {
      if (!f.noValidate && !f.checkValidity()) {
        var aviso = elemento('div', 'alert alert-danger small mt-2 mb-1 w-100',
          'Não foi enviado: confira os campos obrigatórios e envie de novo.');
        aviso.setAttribute('data-quadro-confirmar', '');
        aviso.setAttribute('role', 'alert');
        f.appendChild(aviso);
        f.reportValidity();
        return;
      }
    }
    // Propriedade, e não atributo: HTML injetado não a escreve.
    f.fcConfirmado = true;
    try {
      if (botao) f.requestSubmit(botao); else f.requestSubmit();
    } finally {
      f.fcConfirmado = false;
    }
  }

  document.addEventListener('submit', function (ev) {
    var f = ev.target;
    if (!f || !f.matches) return;
    if (f.matches('[data-sem-envio]')) { ev.preventDefault(); return; }
    if (f.matches('[data-confirmar]') && !f.fcConfirmado) {
      ev.preventDefault();
      var botao = ev.submitter || null;
      perguntar(f, f.getAttribute('data-confirmar').replace('{nome}', f.dataset.nome || ''),
                function () { enviarConfirmado(f, botao); });
    }
  });
})();
