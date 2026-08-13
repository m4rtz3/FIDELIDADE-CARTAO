/**
 * Tokens do "Carimbo" — a linguagem visual vem do cartao de papel do balcao:
 * tinta indigo saturada, papel quente, contagem em mono tabular.
 */
export default {
  content: [
    './index.html',
    './src/**/*.{ts,tsx}',
    '../../packages/card-renderer/src/**/*.{ts,tsx}',
  ],
  theme: {
    extend: {
      colors: {
        tinta: {
          DEFAULT: '#2C2A6B', // indigo de almofada de carimbo
          forte: '#1B1A45',
          fraca: '#5A57A8',
        },
        papel: {
          DEFAULT: '#FBF8F3',
          sombra: '#EFE9DF',
          borda: '#DDD4C6',
        },
        carimbo: '#E0533D', // tinta vermelha do "PAGO"
        completo: '#1F7A55',
        grafite: '#2A2724',
      },
      fontFamily: {
        display: ['"Archivo"', 'system-ui', 'sans-serif'],
        sans: ['"Inter"', 'system-ui', 'sans-serif'],
        mono: ['"JetBrains Mono"', 'ui-monospace', 'monospace'],
      },
      boxShadow: {
        balcao: '0 1px 0 0 #DDD4C6, 0 8px 24px -12px rgba(27,26,69,0.28)',
      },
      keyframes: {
        carimbar: {
          '0%': { transform: 'scale(1.6) rotate(-8deg)', opacity: '0' },
          '60%': { transform: 'scale(0.94) rotate(2deg)', opacity: '1' },
          '100%': { transform: 'scale(1) rotate(0deg)', opacity: '1' },
        },
      },
      animation: { carimbar: 'carimbar 280ms cubic-bezier(.2,.9,.3,1.2)' },
    },
  },
  plugins: [],
};
