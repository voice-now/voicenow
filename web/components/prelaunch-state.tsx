'use client';

import { createContext, useCallback, useContext } from 'react';

/**
 * The open-source build has no paid admission or prelaunch gate. The provider
 * and hooks remain so existing screens keep a stable API, but they always
 * report "open" and never poll the commercial status endpoint.
 */
const Context = createContext({ enabled: false, refresh: async () => {} });

export function PrelaunchStateProvider({ children }: { children: React.ReactNode }) {
  const refresh = useCallback(async () => {}, []);
  return <Context.Provider value={{ enabled: false, refresh }}>{children}</Context.Provider>;
}

export function usePrelaunch() {
  return useContext(Context).enabled;
}

export function useRefreshPrelaunch() {
  return useContext(Context).refresh;
}
