/* Pill Nav active-dot + scrollspy, plain JS adaptation of the
   React Bits Pill Nav (reactbits.dev/components/pill-nav). */
(function () {
  var nav = document.querySelector('.pill-nav');
  if (!nav) return;
  var items = Array.prototype.slice.call(nav.querySelectorAll('.pill-nav__item'));
  var dot = nav.querySelector('.pill-nav__dot');
  if (!items.length || !dot) return;

  var active = 0;

  function moveDot() {
    var item = items[active];
    if (!item) return;
    var center = item.offsetLeft + item.offsetWidth / 2;
    dot.style.transform = 'translate3d(' + center + 'px,0,0)';
    dot.style.opacity = '1';
    var lit = item.matches(':hover') || item.matches(':focus-visible');
    nav.toggleAttribute('data-dot-lit', lit);
  }

  function setActive(index) {
    if (index < 0 || index >= items.length) return;
    active = index;
    items.forEach(function (item, i) {
      if (i === index) item.setAttribute('aria-current', 'true');
      else item.removeAttribute('aria-current');
    });
    moveDot();
  }

  items.forEach(function (item, i) {
    item.addEventListener('click', function () { setActive(i); });
    item.addEventListener('mouseenter', moveDot);
    item.addEventListener('mouseleave', moveDot);
    item.addEventListener('focus', moveDot);
    item.addEventListener('blur', moveDot);
  });

  /* Highlight the section currently in view while scrolling. */
  var sections = items
    .map(function (item) {
      var id = (item.getAttribute('href') || '').slice(1);
      return id ? document.getElementById(id) : null;
    })
    .filter(Boolean);
  if ('IntersectionObserver' in window && sections.length) {
    var observer = new IntersectionObserver(function (entries) {
      entries.forEach(function (entry) {
        if (!entry.isIntersecting) return;
        var index = sections.indexOf(entry.target);
        if (index >= 0) setActive(index);
      });
    }, { rootMargin: '-35% 0px -55% 0px' });
    sections.forEach(function (section) { observer.observe(section); });
  }

  /* Start from the URL hash when present. */
  var hashIndex = items.findIndex(function (item) {
    return item.getAttribute('href') === window.location.hash;
  });
  setActive(hashIndex >= 0 ? hashIndex : 0);

  window.addEventListener('resize', moveDot);
  if (document.fonts && document.fonts.ready) document.fonts.ready.then(moveDot);
})();
