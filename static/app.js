(() => {
  const topbar = document.getElementById('topbar');
  const toggle = document.getElementById('menu-toggle');
  const nav = document.getElementById('site-nav');

  if (topbar && toggle && nav) {
    const closeMenu = (restoreFocus) => {
      if (!topbar.classList.contains('is-open')) return;
      topbar.classList.remove('is-open');
      document.body.classList.remove('no-scroll');
      toggle.setAttribute('aria-expanded', 'false');
      if (restoreFocus) toggle.focus();
    };

    toggle.addEventListener('click', () => {
      const open = topbar.classList.toggle('is-open');
      document.body.classList.toggle('no-scroll', open);
      toggle.setAttribute('aria-expanded', String(open));
    });

    nav.addEventListener('click', (e) => {
      if (e.target.closest('a')) closeMenu(false);
    });

    document.addEventListener('keydown', (e) => {
      if (e.key === 'Escape') closeMenu(true);
    });

    document.addEventListener('click', (e) => {
      if (!topbar.contains(e.target)) closeMenu(false);
    });

    const mq = window.matchMedia('(min-width: 1024px)');
    mq.addEventListener('change', (e) => {
      if (e.matches) closeMenu(false);
    });
  }

  document.addEventListener('click', (e) => {
    const btn = e.target.closest('.flash__close');
    if (!btn) return;
    const item = btn.closest('.flash');
    const stack = btn.closest('.flash-stack');
    if (item) item.remove();
    if (stack && !stack.querySelector('.flash')) stack.remove();
  });
})();
