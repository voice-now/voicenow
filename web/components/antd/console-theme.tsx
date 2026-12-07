'use client';

import { App as AntApp, ConfigProvider } from 'antd';
import { consoleTheme } from '@/lib/design/antd-theme';

/**
 * Cakupan antd untuk console dan auth.
 *
 * Sengaja tidak dipasang di root layout: marketing dan admin masih memakai
 * `components/ui/*`, dan memasang ConfigProvider global akan mengubah token
 * mereka juga. Cakupan ini hanya membungkus dua grup rute yang dirombak.
 *
 * `<AntApp component={false}>` dipakai supaya antd tidak menambah elemen
 * pembungkus — tata letak yang ada tidak boleh bergeser hanya karena provider
 * dipasang.
 */
export function ConsoleTheme({ children }: { children: React.ReactNode }) {
  return (
    <ConfigProvider theme={consoleTheme}>
      <AntApp component={false}>{children}</AntApp>
    </ConfigProvider>
  );
}
