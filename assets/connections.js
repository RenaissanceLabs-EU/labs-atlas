(() => {
  const toolbar = document.getElementById('connection-tools');
  const form = toolbar.querySelector('form');
  const fields = form.elements;
  const groups = document.querySelectorAll('.reuse-group');
  const initial = new URLSearchParams(location.search);
  for (const input of fields) {
    if (initial.has(input.name)) input.value = initial.get(input.name);
    if (input.selectedIndex === -1) input.selectedIndex = 0;
  }
  const draw = window.d3 ? reuseGraph(form, groups) : null;
  function filter() {
    const lab = fields.lab.value;
    fields.direction.disabled = !lab;
    if (!lab) fields.direction.value = '';
    const dir = fields.direction.value;
    const terms = fields.q.value.trim().toLowerCase().split(/\s+/);
    let count = 0;
    for (const group of groups) {
      let visible = 0;
      for (const row of group.querySelectorAll('li')) {
        const text = (group.firstElementChild.textContent + ' ' + row.textContent).toLowerCase();
        const match = (!lab || (dir !== 'to' && lab === group.dataset.from)
                            || (dir !== 'from' && lab === row.dataset.to))
          && (!fields.kind.value || fields.kind.value === row.dataset.kind)
          && (!fields.source.value || fields.source.value === row.dataset.source)
          && terms.every(term => text.includes(term));
        row.hidden = !match;
        if (match) visible++;
      }
      group.hidden = !visible;
      count += visible;
    }
    document.getElementById('matches').textContent = count
      ? count + ' documented connection' + (count === 1 ? '' : 's')
      : 'No documented connections match these filters.';
    const option = fields.lab.selectedOptions[0];
    if (!count && lab && option.dataset.linked === '0') {
      document.getElementById('matches').textContent =
        'No verified connections yet for ' + option.text + '. ' + option.dataset.coverage;
    }
    if (draw) draw();
    const params = new URLSearchParams();
    for (const [key, value] of new FormData(form)) if (value) params.set(key, value);
    history.replaceState(null, '', location.pathname + (params.size ? '?' + params : '') + location.hash);
  }
  toolbar.hidden = false;
  form.addEventListener('input', filter);
  form.addEventListener('submit', event => { event.preventDefault(); filter(); });
  filter();
})();
