/** EXILENS tokens: graphite surfaces, hairline borders, one accent colour; crimson is kept for risk and errors.
 *  Colours that change with the theme are CSS variables (RGB channels, so `/opacity` still works): see index.css. */
import defaultColors from 'tailwindcss/colors';

const v = (name) => `rgb(var(--c-${name}) / <alpha-value>)`;
const shades = (family, steps) => Object.fromEntries(steps.map((step) => [step, v(`${family}-${step}`)]));

export default {
  content: ['./index.html', './src/**/*.{ts,tsx}'],
  theme: {
    extend: {
      colors: {
        // In the light theme "white" is the strongest text colour (near black); `snow` is always white.
        white: v('white'),
        snow: '#ffffff',
        ink: shades('ink', [950, 900, 850, 800, 750, 700, 600]),
        card: v('card'),
        zinc: { ...defaultColors.zinc, ...shades('zinc', [100, 200, 300, 400, 500, 600, 700, 800]) },
        accent: shades('accent', [300, 400, 500, 600]),
        crimson: { DEFAULT: '#e11d48', 500: '#e11d48', 600: '#be123c', ...shades('crimson', [300, 400, 700, 800, 900]) },
        sky: { ...defaultColors.sky, ...shades('sky', [200, 300, 400]) },
        emerald: { ...defaultColors.emerald, ...shades('emerald', [300, 400]) },
        amber: { ...defaultColors.amber, DEFAULT: '#f59e0b', ...shades('amber', [300]) },
        slate: { ...defaultColors.slate, ...shades('slate', [300]) },
        violet: { ...defaultColors.violet, ...shades('violet', [300]) },
        cyan: { ...defaultColors.cyan, ...shades('cyan', [300]) },
        slatebar: '#64748b',
        ok: '#10b981',
      },
      fontFamily: {
        sans: ['"IBM Plex Sans"', 'system-ui', '-apple-system', 'Segoe UI', 'Roboto', 'sans-serif'],
        mono: ['"IBM Plex Mono"', 'ui-monospace', 'SFMono-Regular', 'Consolas', 'monospace'],
      },
      fontSize: { '2xs': ['10px', '14px'] },
    },
  },
  plugins: [],
};
