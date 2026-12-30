const paths = {
  clock:'M22 12a10 10 0 1 1-20 0 10 10 0 0 1 20 0M12 6v6l4 2',
  key:'M14.4 14.5A6.5 6.5 0 1 0 9.5 9.6L2 17v5h5v-3h3v-3h2.8z M17 7h.1',
  right:'M3 12h17m-6-6 6 6-6 6',
  unavailable:'M22 12a10 10 0 1 1-20 0 10 10 0 0 1 20 0M9 9l6 6M15 9l-6 6',
  delay:'M6 17a8.6 8.6 0 1 1 12 0H6zm6-4 4-5',
  balancers: 'M12 3v6m-8 5v-4h16v4M12 9v5M1 15h6v6H1z M9 15h6v6H9z M17 15h6v6h-6z',
  overview: 'M3 3h7v10H3z M14 3h7v6h-7z M3 17h7v4H3z M14 13h7v8h-7z',
  servers: 'M3 4h18v6H3z M3 14h18v6H3z M7 7h.2 M7 17h.2',
  links: 'M7 6h10m-3-3 3 3-3 3M17 18H7l3-3m-3 3 3 3M3 4v4m18 8v4',
  incidents: 'M12 8v5m0 3.5v.1M2 19 11 3a1.2 1.2 0 0 1 2 0l9 16q.8 2-1.6 2H3.6Q1.2 21 2 19Z',
  settings: 'M5.5 10a6.5 6.5 0 1 1 13 0q0 4 2.5 7H3q2.5-3 2.5-7M10 21q2 2 4 0M12 2v1',
  sun: 'M7 12a5 5 0 1 0 10 0 5 5 0 1 0-10 0M12 1v2m0 18v2M1 12h2m18 0h2M4 4l1.5 1.5m13 13L20 20M4 20l1.5-1.5m13-13L20 4',
  moon: 'M21 13A9 9 0 1 1 11 3a8 8 0 0 0 10 10Z',
  next: 'm9 6 6 6-6 6', back: 'm14 5-7 7 7 7', close: 'm6 6 12 12M6 18 18 6',
  pulse: 'M2 12h5l3-9 4 18 3-9h5', check:'m4 12 5 5 11-11',
  users:'M6 8a4 4 0 1 0 8 0 4 4 0 1 0-8 0M2 20q0-5 8-5t8 5m-1-16q5 4 0 8m2 3q3 1 3 4',
  rx:'M12 3v17m-7-7 7 7 7-7', tx:'M12 21V4m-7 7 7-7 7 7',
  search:'M3 10a7 7 0 1 0 14 0 7 7 0 1 0-14 0m12 5 6 6',
  entry:'M13 4h7v16h-7M2 12h13m-5-5 5 5-5 5',
  exit:'M11 4H4v16h7m-2-8h13m-5-5 5 5-5 5',
  master:'M12 2 2 7l10 5 10-5zM2 12l10 5 10-5M2 17l10 5 10-5',
  network:'M9 3h6v6H9zM3 16h6v5H3zM15 16h6v5h-6zM12 9v3m-6 4v-4h12v4',
  reload:'M20 6v5h-5m5 0a8 8 0 1 0-2 7',
}
export function icon(name, size = 21) {
  return `<svg class="icon icon-${name}" width="${size}" height="${size}" viewBox="0 0 24 24" fill="none"
    stroke="currentColor" stroke-width="1.85" stroke-linecap="round" stroke-linejoin="round"
    aria-hidden="true"><path d="${paths[name]}"/></svg>`
}
