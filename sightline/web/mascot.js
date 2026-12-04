// A small supporting character. It never interprets an inspection result.
(() => {
  const reduce = matchMedia('(prefers-reduced-motion: reduce)').matches;
  const eyes = document.getElementById('mc-eyes');
  const pupils = document.querySelector('.mascot-pupils');
  const hero = document.querySelector('.hero-mc');
  if (!eyes || !pupils || !hero || reduce) return;
  let frame = 0;
  addEventListener('pointermove', event => {
    if (frame) cancelAnimationFrame(frame);
    frame = requestAnimationFrame(() => {
      const rect = hero.getBoundingClientRect();
      const x = Math.max(-4, Math.min(4, (event.clientX - rect.x - rect.width / 2) / 100));
      const y = Math.max(-3, Math.min(3, (event.clientY - rect.y - rect.height / 2) / 100));
      pupils.setAttribute('transform', `translate(${x} ${y})`);
      frame = 0;
    });
  }, {passive: true});
  let timer;
  const blink = () => {
    if (!document.hidden) eyes.animate([
      {transform: 'scaleY(1)'}, {transform: 'scaleY(.08)'}, {transform: 'scaleY(1)'}
    ], {duration: 180, easing: 'ease-in-out'});
    timer = setTimeout(blink, 3500 + Math.random() * 3000);
  };
  timer = setTimeout(blink, 2200);
  addEventListener('pagehide', () => { clearTimeout(timer); cancelAnimationFrame(frame); }, {once: true});
})();
