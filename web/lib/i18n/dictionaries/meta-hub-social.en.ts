import type { MetaHubSocialDict } from './meta-hub-social.id';

export const metaHubSocialEn: MetaHubSocialDict = {
  title: 'Messenger & Instagram',
  connect: 'Connect Messenger & Instagram',
  connecting: 'Opening Meta Hub…',
  reconnect: 'Reconnect',
  reconnectAll: 'Add or reconnect',
  disconnect: 'Disconnect',
  disconnecting: 'Disconnecting…',
  refresh: 'Refresh status',
  status: {
    connected: 'Connected',
    reauthRequired: 'Reconnect required',
    disabled: 'Disconnected',
    pending: 'Activation pending',
    unknown: 'Status unavailable',
  },
  channels: {
    messenger: 'Messenger',
    instagram: 'Instagram DM',
  },
  handoffError: 'Could not start Meta Hub handoff.',
  disconnectConfirm: 'Channel disconnected.',
  disconnectError: 'Could not disconnect the channel.',
  loadError: 'Messenger & Instagram status could not be loaded.',
};
