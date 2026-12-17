/**
 * Minimal shared dictionary. Page copy lives in the namespaced dictionaries
 * (`common`, `onboarding`, `account`, `activity`, `help`, ...); only the shared
 * call/transcript labels still rendered by active app screens live here.
 */
export const enDict = {
  meta: { lang: 'en' },
  widget: {
    connected: 'Connected',
    connecting: 'Connecting…',
    ended: 'Call ended',
    mute: 'Mute',
    unmute: 'Unmute',
    hangup: 'Hang up',
    tapToTalk: 'Tap to try a test call',
    tapToTalkAgain: 'Tap to talk again',
  },
};

export type Dictionary = typeof enDict;

export default enDict;
