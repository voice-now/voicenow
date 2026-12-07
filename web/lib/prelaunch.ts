// Conservative metadata for the prelaunch release. Admission itself is read
// from the API at runtime (prelaunch-server and PrelaunchStateProvider).
// This constant never authorizes or rejects server-side operations.
export const prelaunch = true;
