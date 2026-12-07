import type { ThemeConfig } from 'antd';
import { CONSOLE_EXTRA as X, CONSOLE_PALETTE as P, SCALE } from './tokens';

/**
 * Tema antd untuk console dan auth.
 *
 * Nilainya tidak dikarang di sini: semuanya berasal dari `tokens.ts`, yang
 * mencerminkan palet `.vn-console` Operational (netral bertint teal, Desember
 * 2026) di `globals.css`. Dengan begitu antd tidak membawa sistem warna kedua
 * — ia membaca sistem yang sudah ada. Pelengkap antd boleh memakai literal
 * hex, karena `tokens.ts` sudah menjadi cermin beruji dari CSS.
 *
 * `fontFamily` sengaja memakai `var(--font-instrument)` dan bukan nama keluarga
 * literal: font dimuat oleh `next/font/local` dengan nama variabel, jadi hanya
 * variabel itu yang tahu nama berkas sebenarnya. Admin tidak memakai provider
 * ini, jadi temanya tetap Rubik.
 */
export const consoleTheme: ThemeConfig = {
  token: {
    colorPrimary: P.primary,
    colorInfo: X.info,
    colorSuccess: X.success,
    colorError: P.destructive,
    colorWarning: X.warning,
    colorTextBase: P.foreground,
    colorText: P.foreground,
    colorTextSecondary: X.textSecondary,
    colorTextTertiary: X.textMuted,
    colorTextQuaternary: '#7d8b91',
    colorBgBase: P.background,
    colorBgContainer: P.card,
    colorBgLayout: P.background,
    colorBgElevated: P.card,
    colorBorder: P.border,
    colorBorderSecondary: X.hairline,
    colorFillSecondary: P.secondary,
    colorFillTertiary: P.secondary,
    colorLink: P.primary,
    borderRadius: SCALE.radiusControl,
    borderRadiusLG: SCALE.radiusCard,
    borderRadiusSM: 6,
    controlHeight: SCALE.controlHeight,
    controlHeightSM: SCALE.controlHeightSm,
    controlHeightLG: SCALE.controlHeightLg,
    fontFamily: 'var(--font-instrument), system-ui, -apple-system, sans-serif',
    fontSize: 14,
    motionDurationMid: '0.16s',
    motionEaseOut: 'cubic-bezier(0.2, 0.8, 0.2, 1)',
  },
  components: {
    Layout: { bodyBg: P.background, headerBg: X.topbar, siderBg: X.sidebarBg },
    Menu: {
      itemBg: 'transparent',
      itemColor: X.textSecondary,
      itemHoverBg: P.secondary,
      itemHoverColor: P.foreground,
      itemSelectedBg: P.accent,
      itemSelectedColor: X.accentFg,
      itemBorderRadius: SCALE.radiusControl,
      itemMarginInline: 8,
      iconSize: 17,
      collapsedIconSize: 18,
    },
    Button: {
      primaryShadow: 'none',
      defaultShadow: 'none',
      dangerShadow: 'none',
      fontWeight: 550,
      defaultBorderColor: P.border,
      defaultColor: P.foreground,
    },
    Table: {
      headerBg: P.card,
      headerColor: X.textMuted,
      borderColor: X.hairline,
      rowHoverBg: P.secondary,
      cellPaddingBlock: 12,
      cellPaddingInline: 16,
    },
    Card: { headerBg: 'transparent' },
    Tabs: { itemSelectedColor: X.accentFg, inkBarColor: P.primary, itemColor: X.textMuted },
    Drawer: { footerPaddingBlock: 12, paddingLG: 16 },
    Input: { activeShadow: '0 0 0 2px rgba(15, 118, 110, 0.18)', hoverBorderColor: X.textMuted },
    Select: { optionSelectedBg: P.accent, optionSelectedColor: X.accentFg },
    Tooltip: { colorBgSpotlight: X.bubbleOut, borderRadius: SCALE.radiusControl },
    Progress: { defaultColor: P.primary, remainingColor: P.secondary },
    Segmented: { itemSelectedBg: P.card, itemSelectedColor: P.foreground, trackBg: P.secondary },
  },
};
