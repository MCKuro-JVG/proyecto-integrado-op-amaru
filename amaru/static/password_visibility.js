/* Agrega un control independiente al lado de cada campo de contraseña. */
(() => {
 'use strict';
 function install() {
  for (const field of document.querySelectorAll('input[type="password"]:not([data-password-ready])')) {
   field.dataset.passwordReady = 'true';
   const wrapper = document.createElement('span');
   wrapper.className = 'password-field';
   field.before(wrapper);
   wrapper.append(field);
   const toggle = document.createElement('button');
   toggle.type = 'button';
   toggle.className = 'password-toggle';
   toggle.setAttribute('aria-label', 'Mostrar contraseña');
   toggle.setAttribute('aria-pressed', 'false');
   if (field.id) toggle.setAttribute('aria-controls', field.id);
   toggle.innerHTML = '<span class="password-eye" aria-hidden="true"></span>';
   toggle.addEventListener('click', () => {
    const showing = field.type === 'password';
    field.type = showing ? 'text' : 'password';
    toggle.setAttribute('aria-pressed', String(showing));
    toggle.setAttribute('aria-label', showing ? 'Ocultar contraseña' : 'Mostrar contraseña');
   });
   wrapper.append(toggle);
  }
 }
 install();
 document.addEventListener('amaru-rendered', install);
 const screen = document.querySelector('#screen');
 if (screen) new MutationObserver(install).observe(screen, {childList:true, subtree:true});
})();
