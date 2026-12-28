/* A faixa do "Ver como" nas páginas que ficaram no servidor (a de erro, a
   ficha do ponto do QR, instalar o aplicativo) — templates/base.html. Faz o
   mesmo que a faixa das telas novas (frontend/src/VerComo.tsx):

   * mede a altura da faixa para o topo e o menu (fixos) descerem (--ver-como-h);
   * o botão "Voltar ao Administrador" envia a saída do modo (POST, com o
     token CSRF que static/js/base.js põe em todo fetch), apaga as telas
     guardadas neste aparelho (são de quem estava na tela) e abre o destino
     que o servidor respondeu.

   Arquivo à parte porque a página não aceita <script> embutido (CSP). Quem
   decide tudo é o servidor (core/ver_como.py); aqui é só a tela. */
(function () {
  'use strict';
  var faixa = document.querySelector('[data-faixa-ver-como]');
  if (!faixa) return;

  var raiz = document.documentElement;
  function medir() {
    var altura = faixa.offsetHeight || 0;
    if (altura) raiz.style.setProperty('--ver-como-h', altura + 'px');
  }
  medir();
  window.addEventListener('resize', medir);
  if (typeof ResizeObserver !== 'undefined') new ResizeObserver(medir).observe(faixa);

  var botao = faixa.querySelector('[data-sair-do-ver-como]');
  var recado = faixa.querySelector('[data-ver-como-erro]');
  if (!botao) return;

  function falhou(texto) {
    botao.disabled = false;
    if (recado) recado.textContent = ' ' + texto;
    medir();
  }

  function apagarTelasGuardadas() {
    var feito = [];
    if (typeof caches !== 'undefined' && caches.delete) {
      feito.push(caches.delete('trino-telas').catch(function () { return undefined; }));
    }
    if (navigator.serviceWorker && navigator.serviceWorker.controller) {
      navigator.serviceWorker.controller.postMessage({ tipo: 'apagar-telas' });
    }
    return Promise.all(feito);
  }

  botao.addEventListener('click', function () {
    if (botao.disabled) return;
    botao.disabled = true;
    if (recado) recado.textContent = '';
    fetch(botao.getAttribute('data-sair-do-ver-como'), {
      method: 'POST', body: '{}', credentials: 'same-origin',
      headers: { Accept: 'application/json', 'Content-Type': 'application/json' }
    }).then(function (resp) {
      return resp.json().catch(function () { return null; }).then(function (dados) {
        var destino = dados && dados.destino;
        // Só endereço do próprio sistema.
        if (!resp.ok || typeof destino !== 'string' || destino.charAt(0) !== '/' ||
            destino.slice(0, 2) === '//') {
          falhou((dados && dados.error) || 'Não foi possível trocar agora. Tente de novo.');
          return undefined;
        }
        return apagarTelasGuardadas().then(function () { window.location.assign(destino); });
      });
    }, function () {
      falhou('Sem conexão com o servidor. Confira a internet e tente de novo.');
    });
  });
})();
