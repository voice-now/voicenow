import type { Config } from 'tailwindcss';

export default {
  darkMode: 'class',
  content: ['./app/**/*.{ts,tsx}', './components/**/*.{ts,tsx}'],
  theme: {
	extend: {
		fontFamily: {
			// UI-P01: Rubik lokal (weight 300–900, --font-rubik) default aktif
			// kedua konteks v3 (.vn-onboard/.vn-console). Marketing tetap
			// Jakarta/Bricolage via .marketing-scope — jangan ubah mapping itu.
			sans: ['var(--font-rubik)', 'system-ui', 'sans-serif'],
			display: ['var(--font-display)', 'Georgia', 'serif'],
			brand: ['var(--font-bricolage)', 'var(--font-jakarta)', 'system-ui', 'sans-serif'],
			mono: ['var(--font-mono)', 'ui-monospace', 'monospace'],
		},
		colors: {
			border: 'hsl(var(--border))',
			accent: {
				DEFAULT: 'hsl(var(--accent))',
				foreground: 'hsl(var(--accent-foreground))'
			},
			background: 'hsl(var(--background))',
			foreground: 'hsl(var(--foreground))',
			card: {
				DEFAULT: 'hsl(var(--card))',
				foreground: 'hsl(var(--card-foreground))'
			},
			popover: {
				DEFAULT: 'hsl(var(--popover))',
				foreground: 'hsl(var(--popover-foreground))'
			},
			primary: {
				DEFAULT: 'hsl(var(--primary))',
				foreground: 'hsl(var(--primary-foreground))'
			},
			secondary: {
				DEFAULT: 'hsl(var(--secondary))',
				foreground: 'hsl(var(--secondary-foreground))'
			},
			muted: {
				DEFAULT: 'hsl(var(--muted))',
				foreground: 'hsl(var(--muted-foreground))'
			},
			destructive: 'hsl(var(--destructive))',
			success: {
				DEFAULT: 'hsl(var(--success))',
				soft: 'hsl(var(--success-soft))'
			},
			warning: {
				DEFAULT: 'hsl(var(--warning))',
				solid: 'hsl(var(--warning-solid))',
				soft: 'hsl(var(--warning-soft))'
			},
			info: {
				DEFAULT: 'hsl(var(--info))',
				soft: 'hsl(var(--info-soft))'
			},
			brand: {
				DEFAULT: 'hsl(var(--brand))',
				strong: 'hsl(var(--brand-strong))'
			},
			input: 'hsl(var(--input))',
			ring: 'hsl(var(--ring))',
			chart: {
				'1': 'hsl(var(--chart-1))',
				'2': 'hsl(var(--chart-2))',
				'3': 'hsl(var(--chart-3))',
				'4': 'hsl(var(--chart-4))',
				'5': 'hsl(var(--chart-5))'
			},
			sidebar: {
				DEFAULT: 'hsl(var(--sidebar))',
				foreground: 'hsl(var(--sidebar-foreground))',
				primary: 'hsl(var(--sidebar-primary))',
				'primary-foreground': 'hsl(var(--sidebar-primary-foreground))',
				accent: 'hsl(var(--sidebar-accent))',
				'accent-foreground': 'hsl(var(--sidebar-accent-foreground))',
				border: 'hsl(var(--sidebar-border))',
				ring: 'hsl(var(--sidebar-ring))'
			}
		},
		borderRadius: {
			// docs/16 v2: kartu/panel 12px, kontrol (button/input) 8px, kecil 6px
			lg: '0.75rem',
			md: '0.5rem',
			sm: '0.375rem'
		},
		keyframes: {
			'accordion-down': {
				from: {
					height: '0'
				},
				to: {
					height: 'var(--radix-accordion-content-height)'
				}
			},
			'accordion-up': {
				from: {
					height: 'var(--radix-accordion-content-height)'
				},
				to: {
					height: '0'
				}
			},
			// ONB-L1: bar indeterminate — segmen menyapu bolak-balik (progress.tsx).
			'progress-indeterminate': {
				'0%': { transform: 'translateX(-110%)' },
				'100%': { transform: 'translateX(280%)' }
			}
		},
		animation: {
			'accordion-down': 'accordion-down 0.2s ease-out',
			'accordion-up': 'accordion-up 0.2s ease-out',
			'progress-indeterminate': 'progress-indeterminate 1.6s ease-in-out infinite'
		}
	}
  },
  plugins: [require("tailwindcss-animate")],
} satisfies Config;
