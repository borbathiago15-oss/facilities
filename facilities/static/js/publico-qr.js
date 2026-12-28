// A página pública do QR (sem login), passo a passo no celular:
//   "É aqui?" → avisar um problema, pedir limpeza (um toque: envia na hora)
//   ou elogiar (o elogio é outra página) → o que está acontecendo (itens do
//   checklist) → foto → enviar.
// Sem JavaScript o formulário inteiro aparece de uma vez e funciona igual.
(function () {
  'use strict';
  var form = document.querySelector('[data-passos]');
  if (!form) return;
  var passos = [].slice.call(form.querySelectorAll('.fc-qr-passo'));
  var atual = 0;

  function mostrar(n) {
    atual = n;
    passos.forEach(function (p, i) { p.hidden = i !== n; });
    window.scrollTo(0, 0);
    var foco = passos[n].querySelector('h1, h2');
    if (foco) { foco.setAttribute('tabindex', '-1'); foco.focus(); }
  }

  function escrito() {
    var texto = form.querySelector('[name=texto]');
    return !!(texto && texto.value.trim());
  }

  function problemaOk() {
    var marcado = form.querySelector('[name=itens]:checked, [name=tipo]:checked');
    // "Outro problema" sem texto não diz o que procurar.
    if (marcado && marcado.value === 'outro') return escrito();
    return !!marcado || escrito();
  }

  // O recado de quando falta algo no passo do problema.
  function cobrar() {
    var erro = form.querySelector('[data-erro-problema]');
    var outro = form.querySelector('[name=tipo][value=outro]:checked');
    erro.textContent = outro
      ? 'Em "Outro problema", escreva em poucas palavras o que está acontecendo.'
      : 'Marque o que está acontecendo ou escreva em poucas palavras.';
    erro.hidden = false;
  }

  form.querySelectorAll('[data-proximo]').forEach(function (b) {
    b.addEventListener('click', function () {
      var passo = passos[atual].getAttribute('data-passo');
      if (passo === 'problema') {
        if (!problemaOk()) { cobrar(); return; }
        form.querySelector('[data-erro-problema]').hidden = true;
      }
      mostrar(Math.min(atual + 1, passos.length - 1));
    });
  });
  var voltar = form.querySelector('[data-voltar-pagina]');
  if (voltar) {
    voltar.addEventListener('click', function () {
      if (history.length > 1) history.back(); else location.assign('/');
    });
  }
  // O check visual do item (quadrado → quadrado marcado).
  form.querySelectorAll('.fc-qr-item input').forEach(function (c) {
    c.addEventListener('change', function () {
      var i = c.parentNode.querySelector('i');
      if (i) i.className = c.checked ? 'bi bi-check-square-fill' : 'bi bi-square';
    });
  });
  var foto = form.querySelector('[name=foto]');
  var estado = form.querySelector('[data-foto-estado]');
  if (foto && estado) {
    foto.addEventListener('change', function () {
      estado.textContent = foto.files.length ? 'Foto pronta.' : 'Nenhuma foto.';
    });
  }
  // Marcou ou escreveu algo: o aviso de "marque o que está acontecendo" some.
  form.addEventListener('change', function () { if (problemaOk()) form.querySelector('[data-erro-problema]').hidden = true; });
  form.addEventListener('input', function () { if (problemaOk()) form.querySelector('[data-erro-problema]').hidden = true; });
  // "Pedir limpeza": um toque e o pedido vai (não precisa marcar problema).
  var pedindoLimpeza = false;
  var limpeza = form.querySelector('[data-pedir-limpeza]');
  if (limpeza) limpeza.addEventListener('click', function () { pedindoLimpeza = true; });
  // O envio não fica parado em silêncio: a tela diz que está preparando a foto
  // ou enviando; se a foto não fica pronta, oferece enviar sem ela. Nenhum
  // botão é desligado.
  var envio = form.querySelector('[data-envio-estado]');
  var semFoto = form.querySelector('[data-enviar-sem-foto]');
  var espera = null;
  function dizer(frase) {
    if (envio) { envio.textContent = frase; envio.hidden = !frase; }
  }
  function sossegar() {
    clearTimeout(espera);
    espera = null;
    if (semFoto) semFoto.hidden = true;
  }
  if (semFoto) {
    semFoto.addEventListener('click', function () {
      sossegar();
      foto.value = '';
      dizer('Enviando…');
      form.submit();
    });
  }
  // Voltando pelo botão do celular, a página não fica com o "Enviando…".
  window.addEventListener('pageshow', function () { sossegar(); dizer(''); pedindoLimpeza = false; });

  form.addEventListener('submit', function (ev) {
    var limpezaAgora = pedindoLimpeza ||
      (ev.submitter && ev.submitter.hasAttribute('data-pedir-limpeza'));
    if (!limpezaAgora && !problemaOk()) {
      ev.preventDefault();
      mostrar(passos.indexOf(form.querySelector('[data-passo=problema]')));
      cobrar();
      return;
    }
    // O envio segurado aqui é o da foto ainda sendo reduzida (foto-leve.js).
    if (ev.defaultPrevented) {
      dizer('Preparando a foto…');
      if (!espera) {
        espera = setTimeout(function () {
          dizer('A foto está demorando a ficar pronta. Espere mais um pouco ou envie sem ela.');
          if (semFoto) semFoto.hidden = false;
        }, 20000);
      }
      return;
    }
    sossegar();
    dizer('Enviando…');
  });
  // Depois de um envio recusado a página abre onde a pessoa estava.
  var inicial = passos.indexOf(form.querySelector('[data-passo="' +
    form.getAttribute('data-passo-inicial') + '"]'));
  mostrar(Math.max(inicial, 0));
})();
