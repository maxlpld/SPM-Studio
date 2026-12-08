// Themes (0.10), Settings › Personalisation. Mona and Mona Night, and the themes of SPM Studio (customization/themes,
// colours completed the same way as SPM Studio does). The choice is kept in the settings, so it is the same on every
// device and after a restart; "" follows the system (Mona by day, Mona Night by night).
export const THEMES = [
 {
  "id": "mona",
  "name": "Mona",
  "note": "White, black and quiet: the Mona look.",
  "dark": false,
  "vars": {
   "--window": "#FFFFFF",
   "--surface": "#FFFFFF",
   "--surface-alt": "#F5F4F2",
   "--border": "#E9E7E3",
   "--text": "#141414",
   "--muted": "#5F5E5A",
   "--subtle": "#9A9893",
   "--accent": "#141414",
   "--accent-fg": "#FFFFFF",
   "--selection": "#EFEEEB",
   "--warning": "#8A6A1F",
   "--error": "#B3261E",
   "--success": "#2E6B4A",
   "--user-bubble": "#F5F4F2",
   "--code-bg": "#F7F6F4",
   "--composer": "#FFFFFF",
   "--sidebar": "#FAFAF9"
  }
 },
 {
  "id": "mona-night",
  "name": "Mona Night",
  "note": "Black, white and quiet: the Mona look at night.",
  "dark": true,
  "vars": {
   "--window": "#0E0E0E",
   "--surface": "#141414",
   "--surface-alt": "#1E1E1D",
   "--border": "#2A2A28",
   "--text": "#F5F4F2",
   "--muted": "#A3A19C",
   "--subtle": "#74726E",
   "--accent": "#F5F4F2",
   "--accent-fg": "#141414",
   "--selection": "#2A2A28",
   "--warning": "#E3BE6B",
   "--error": "#F08A80",
   "--success": "#7CC7A0",
   "--user-bubble": "#1E1E1D",
   "--code-bg": "#0A0A0A",
   "--composer": "#181817",
   "--sidebar": "#0B0B0B"
  }
 },
 {
  "id": "clean-slate",
  "name": "Clean Slate",
  "note": "White, neutral and quiet (formerly the Clean Light beta theme).",
  "dark": false,
  "vars": {
   "--window": "#FFFFFF",
   "--surface": "#FAFAFA",
   "--surface-alt": "#F4F4F5",
   "--border": "#E4E4E7",
   "--text": "#09090B",
   "--muted": "#52525B",
   "--subtle": "#6B6B74",
   "--accent": "#18181B",
   "--accent-fg": "#FAFAFA",
   "--selection": "#E4E4E7",
   "--warning": "#A16207",
   "--error": "#DC2626",
   "--success": "#15803D",
   "--user-bubble": "#F4F4F5",
   "--code-bg": "#FAFAFA",
   "--composer": "#FFFFFF",
   "--sidebar": "#FAFAFA"
  }
 },
 {
  "id": "monolith",
  "name": "Monolith",
  "note": "Near-black, neutral and quiet (formerly the Clean Dark beta theme).",
  "dark": true,
  "vars": {
   "--window": "#0A0A0B",
   "--surface": "#121214",
   "--surface-alt": "#1F1F23",
   "--border": "#27272A",
   "--text": "#FAFAFA",
   "--muted": "#A1A1AA",
   "--subtle": "#8E8E97",
   "--accent": "#FAFAFA",
   "--accent-fg": "#18181B",
   "--selection": "#303036",
   "--warning": "#FACC15",
   "--error": "#F87171",
   "--success": "#4ADE80",
   "--user-bubble": "#18181B",
   "--code-bg": "#121214",
   "--composer": "#18181B",
   "--sidebar": "#0E0E10"
  }
 },
 {
  "id": "porcelain",
  "name": "Porcelain",
  "note": "Light, paper-like neutral with a teal accent.",
  "dark": false,
  "vars": {
   "--window": "#F2F3F5",
   "--surface": "#FFFFFF",
   "--surface-alt": "#F3F3F4",
   "--border": "#E1E1E2",
   "--text": "#16181D",
   "--muted": "#5E6672",
   "--subtle": "#636B77",
   "--accent": "#0F7C6F",
   "--accent-fg": "#FFFFFF",
   "--selection": "#E0EEEC",
   "--warning": "#8A5A0B",
   "--error": "#C23A33",
   "--success": "#1A7347",
   "--user-bubble": "#F3F3F4",
   "--code-bg": "#F8F8FA",
   "--composer": "#FFFFFF",
   "--sidebar": "#F8F8FA"
  }
 },
 {
  "id": "the-grid",
  "name": "The Grid",
  "note": "Dark graphite with a calm teal accent (formerly Graphite).",
  "dark": true,
  "vars": {
   "--window": "#121417",
   "--surface": "#1A1D22",
   "--surface-alt": "#272A2F",
   "--border": "#303338",
   "--text": "#E6E8EC",
   "--muted": "#99A1AE",
   "--subtle": "#8A919D",
   "--accent": "#3FB8A6",
   "--accent-fg": "#0B0D10",
   "--selection": "#213C3C",
   "--warning": "#E8B54D",
   "--error": "#F07070",
   "--success": "#4CC38A",
   "--user-bubble": "#23262B",
   "--code-bg": "#16181C",
   "--composer": "#23262B",
   "--sidebar": "#16181C"
  }
 },
 {
  "id": "apricot",
  "name": "Apricot",
  "note": "Warm off-white with an apricot accent (formerly Studio Light).",
  "dark": false,
  "vars": {
   "--window": "#FAFAF8",
   "--surface": "#F0F0EE",
   "--surface-alt": "#E8E7E1",
   "--border": "#E4E3DD",
   "--text": "#111111",
   "--muted": "#55544F",
   "--subtle": "#64635C",
   "--accent": "#C2410C",
   "--accent-fg": "#FFFFFF",
   "--selection": "#FFE3D4",
   "--warning": "#8F6212",
   "--error": "#C8361F",
   "--success": "#2F7D5B",
   "--user-bubble": "#E8E7E1",
   "--code-bg": "#F5F5F2",
   "--composer": "#FFFFFF",
   "--sidebar": "#F5F5F2"
  }
 },
 {
  "id": "ember",
  "name": "Ember",
  "note": "Warm near-black with an ember-orange accent (formerly Studio Dark).",
  "dark": true,
  "vars": {
   "--window": "#161615",
   "--surface": "#222220",
   "--surface-alt": "#30302D",
   "--border": "#363531",
   "--text": "#F3F1EA",
   "--muted": "#B9B6AB",
   "--subtle": "#A3A096",
   "--accent": "#FF7A3D",
   "--accent-fg": "#141414",
   "--selection": "#4A2C1E",
   "--warning": "#E6BC63",
   "--error": "#FF7F6B",
   "--success": "#7CCBA4",
   "--user-bubble": "#2B2B29",
   "--code-bg": "#1A1A19",
   "--composer": "#2B2B29",
   "--sidebar": "#1B1B1A"
  }
 },
 {
  "id": "imperial",
  "name": "Imperial",
  "note": "Near-black and cold greys, white text, one crimson accent, square corners and thin borders.",
  "dark": true,
  "vars": {
   "--window": "#0B0C0E",
   "--surface": "#121417",
   "--surface-alt": "#1D2025",
   "--border": "#2A2E34",
   "--text": "#F2F3F5",
   "--muted": "#A7ADB5",
   "--subtle": "#8C929B",
   "--accent": "#E0243D",
   "--accent-fg": "#FFFFFF",
   "--selection": "#3B1219",
   "--warning": "#E6B34D",
   "--error": "#FF6B6B",
   "--success": "#59C08D",
   "--user-bubble": "#181B1F",
   "--code-bg": "#0F1114",
   "--composer": "#181B1F",
   "--sidebar": "#0E1012"
  }
 },
 {
  "id": "rebel",
  "name": "Rebel",
  "note": "Warm sand, rust orange and olive with worn off-white text and slightly rounded corners.",
  "dark": true,
  "vars": {
   "--window": "#26241C",
   "--surface": "#2F2C22",
   "--surface-alt": "#413C2F",
   "--border": "#4A4536",
   "--text": "#EFE6D2",
   "--muted": "#CDBF9C",
   "--subtle": "#B6AA8C",
   "--accent": "#E0743A",
   "--accent-fg": "#1C140C",
   "--selection": "#4E4B2A",
   "--warning": "#E5B652",
   "--error": "#EF7A62",
   "--success": "#A9BC66",
   "--user-bubble": "#38342A",
   "--code-bg": "#2B291F",
   "--composer": "#38342A",
   "--sidebar": "#2A2820"
  }
 },
 {
  "id": "unibasel-light",
  "name": "Unibasel Light",
  "note": "University of Basel online colours: white and Mint light surfaces, Anthracite text, Unibas Red for links, the primary action and selection marks.",
  "dark": false,
  "vars": {
   "--window": "#FFFFFF",
   "--surface": "#EAEBEC",
   "--surface-alt": "#EAEBEC",
   "--border": "#C9C9C9",
   "--text": "#2D373C",
   "--muted": "#46505A",
   "--subtle": "#666666",
   "--accent": "#D20537",
   "--accent-fg": "#FFFFFF",
   "--selection": "#A5D7D2",
   "--warning": "#7A5300",
   "--error": "#B0042E",
   "--success": "#2E6B3A",
   "--user-bubble": "#EAEBEC",
   "--code-bg": "#D2EBE9",
   "--composer": "#FFFFFF",
   "--sidebar": "#D2EBE9"
  }
 },
 {
  "id": "unibasel-dark",
  "name": "Unibasel Dark",
  "note": "University of Basel online colours: Anthracite surfaces, white text, Mint accents; links in a lighter Unibas Red tint for contrast.",
  "dark": true,
  "vars": {
   "--window": "#2D373C",
   "--surface": "#353F45",
   "--surface-alt": "#3E484E",
   "--border": "#46505A",
   "--text": "#FFFFFF",
   "--muted": "#D9D9D9",
   "--subtle": "#C9C9C9",
   "--accent": "#A5D7D2",
   "--accent-fg": "#2D373C",
   "--selection": "#46505A",
   "--warning": "#F0C36A",
   "--error": "#FF8A9E",
   "--success": "#8FD3A0",
   "--user-bubble": "#3A444A",
   "--code-bg": "#273136",
   "--composer": "#3A444A",
   "--sidebar": "#273136"
  }
 }
];

export function findTheme(id) { return THEMES.find((t) => t.id === id) || null; }

const CACHE = 'mona-theme';
const VAR_NAMES = Object.keys(THEMES[0].vars);
let current = null;
let media = null;

function cached() { try { return localStorage.getItem(CACHE); } catch { return null; } }

// The theme to show for a choice: "" follows the system (or the light / dark choice of this device), "classic" is
// the look before Mona (the built-in colours), anything else a theme by id.
export function resolveTheme(choice) {
  if (choice === 'classic') return null;
  if (choice && findTheme(choice)) return findTheme(choice);
  let forced = '';
  try { forced = localStorage.getItem('agent-hub-theme') || ''; } catch {}
  const dark = forced ? forced === 'dark' : !!(window.matchMedia && window.matchMedia('(prefers-color-scheme: dark)').matches);
  return findTheme(dark ? 'mona-night' : 'mona');
}

// Apply a theme choice. inHost: a host app (SPM Studio) gives its own colours when the user chose nothing.
export function applyTheme(choice, inHost = false) {
  choice = choice || '';
  current = choice;
  try { localStorage.setItem(CACHE, choice); } catch {}
  const root = document.documentElement;
  if (inHost && !choice) { root.dataset.monaTheme = 'host'; return; }
  const t = resolveTheme(choice);
  for (const v of VAR_NAMES) root.style.removeProperty(v);
  if (t) {
    for (const [k, v] of Object.entries(t.vars)) root.style.setProperty(k, v);
    root.style.colorScheme = t.dark ? 'dark' : 'light';
    root.dataset.tone = t.dark ? 'dark' : 'light';
    root.dataset.monaTheme = t.id;
  } else {
    root.style.removeProperty('color-scheme');
    root.dataset.monaTheme = 'classic';
    const dark = root.dataset.theme === 'dark' || (root.dataset.theme !== 'light' && window.matchMedia && window.matchMedia('(prefers-color-scheme: dark)').matches);
    root.dataset.tone = dark ? 'dark' : 'light';
  }
  const meta = document.querySelector('meta[name="theme-color"]:not([media])') || null;
  if (meta && t) meta.content = t.vars['--window'];
  if (!media && window.matchMedia) {
    media = window.matchMedia('(prefers-color-scheme: dark)');
    const again = () => { if (!current || current === 'classic') applyTheme(current, inHost); };
    if (media.addEventListener) media.addEventListener('change', again);
  }
}

// At start, before the settings arrive: the last choice made on this device (no flash of other colours).
export function applyCachedTheme(inHost = false) {
  const c = cached();
  applyTheme(c === null ? '' : c, inHost);
}
