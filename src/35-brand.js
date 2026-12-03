  /* ---------------- brand: the animated Cairn mark and the ambient background ---------------- */
  // Three stones that stack in on arrival, breathe slightly, and catch a passing light.
  // Pure SVG + CSS (see styles.css "v9"); all motion stops under prefers-reduced-motion.
  let markSeq = 0;
  function cairnMark(size) {
    const n = ++markSeq, id = (k) => `cm${n}${k}`;
    return `<svg class="cairn-mark" viewBox="0 0 64 64" width="${size}" height="${size}" aria-hidden="true">
      <defs>
        <linearGradient id="${id('a')}" x1="0" y1="0" x2="1" y2="1"><stop offset="0" stop-color="#0b5f5b"/><stop offset=".55" stop-color="#1e9a92"/><stop offset="1" stop-color="#4f63c9"/></linearGradient>
        <linearGradient id="${id('b')}" x1="0" y1="0" x2="1" y2="1"><stop offset="0" stop-color="#17867f"/><stop offset=".6" stop-color="#36b9b0"/><stop offset="1" stop-color="#6b7fe3"/></linearGradient>
        <linearGradient id="${id('c')}" x1="0" y1="0" x2="1" y2="1"><stop offset="0" stop-color="#5cc9c1"/><stop offset=".6" stop-color="#a6e6e0"/><stop offset="1" stop-color="#b9c2ff"/></linearGradient>
        <linearGradient id="${id('s')}" x1="0" x2="1"><stop offset="0" stop-color="#fff" stop-opacity="0"/><stop offset=".5" stop-color="#fff" stop-opacity=".7"/><stop offset="1" stop-color="#fff" stop-opacity="0"/></linearGradient>
        <clipPath id="${id('k')}"><ellipse cx="32" cy="51" rx="24" ry="8"/><ellipse cx="32" cy="34.5" rx="16.5" ry="7"/><ellipse cx="32" cy="20" rx="10" ry="6"/></clipPath>
      </defs>
      <ellipse class="mark-shadow" cx="32" cy="58" rx="20" ry="3"/>
      <g class="stone s1"><ellipse cx="32" cy="51" rx="24" ry="8" fill="url(#${id('a')})"/></g>
      <g class="stone s2"><ellipse cx="32" cy="34.5" rx="16.5" ry="7" fill="url(#${id('b')})"/></g>
      <g class="stone s3"><ellipse cx="32" cy="20" rx="10" ry="6" fill="url(#${id('c')})"/></g>
      <g clip-path="url(#${id('k')})"><rect class="mark-sheen" x="-34" y="0" width="22" height="64" fill="url(#${id('s')})"/></g>
    </svg>`;
  }
  const aurora = () => '<div class="aurora" aria-hidden="true"><span></span><span></span><span></span></div>';
