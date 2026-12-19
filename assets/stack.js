(() => {
  const form = document.getElementById('stack-tools');
  const {q, category, direct} = form.elements;
  const technologies = [...document.querySelectorAll('.tech')];
  const status = document.querySelector('.stack-meta [role=status]');
  function filter() {
    const query = q.value.trim().toLowerCase();
    const labs = new Set();
    let count = 0;
    for (const tech of technologies) {
      const match = tech.querySelector('summary b').textContent.toLowerCase().includes(query)
        || tech.id.includes(query) || tech.dataset.category.toLowerCase().includes(query);
      const inCategory = !category.value || category.value === tech.dataset.category;
      let total = 0;
      const marks = tech.querySelector('.stack-marks');
      marks.replaceChildren();
      for (const lab of tech.querySelectorAll('article')) {
        const name = lab.querySelector('.stack-lab');
        const found = match || lab.dataset.lab.includes(query) || name.textContent.toLowerCase().includes(query);
        for (const proof of lab.querySelectorAll('[data-kind]')) {
          proof.hidden = direct.checked && ['Dependency','Usage example'].includes(proof.dataset.kind);
        }
        lab.hidden = !inCategory || !found || !lab.querySelector('[data-kind]:not([hidden])');
        if (!lab.hidden) {
          labs.add(lab.dataset.lab);
          if (++total <= 4) marks.append(name.firstElementChild.cloneNode(true));
        }
      }
      tech.hidden = !total;
      if (total) count++;
      tech.querySelector('.stack-count').textContent = total + (total === 1 ? ' lab' : ' labs');
    }
    for (const section of document.querySelectorAll('.stack-category')) {
      section.hidden = !section.querySelector('.tech:not([hidden])');
    }
    status.textContent = count ? count + (count === 1 ? ' technology' : ' technologies') +
      ' · ' + labs.size + (labs.size === 1 ? ' lab' : ' labs') : 'No matches. Try another name or reset the filters.';
  }
  form.hidden = false;
  form.addEventListener('input', filter);
  form.addEventListener('reset', () => requestAnimationFrame(filter));
  form.addEventListener('submit', event => event.preventDefault());
  function reveal() {
    const tech = document.getElementById(location.hash.slice(1));
    if (tech?.matches('.tech')) {
      if (tech.hidden) { form.reset(); filter(); }
      tech.open = true;
      tech.scrollIntoView();
    }
  }
  filter();
  reveal();
  window.addEventListener('hashchange', reveal);
})();
