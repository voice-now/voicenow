'use client';

import { useContext } from 'react';
import { LocaleContext } from './locale-context';
import { dict as idDict } from './dictionaries/id';
import { enDict } from './dictionaries/en';
import { commonId } from './dictionaries/common.id';
import { commonEn } from './dictionaries/common.en';
import { authId } from './dictionaries/auth.id';
import { authEn } from './dictionaries/auth.en';
import { onboardingId } from './dictionaries/onboarding.id';
import { onboardingEn } from './dictionaries/onboarding.en';
import { dashboardId } from './dictionaries/dashboard.id';
import { dashboardEn } from './dictionaries/dashboard.en';
import { agentConfigId } from './dictionaries/agent-config.id';
import { agentConfigEn } from './dictionaries/agent-config.en';
import { toolsId } from './dictionaries/tools.id';
import { toolsEn } from './dictionaries/tools.en';
import { knowledgeId } from './dictionaries/knowledge.id';
import { knowledgeEn } from './dictionaries/knowledge.en';
import { opsId } from './dictionaries/ops.id';
import { operationsId } from './dictionaries/operations.id';
import { opsEn } from './dictionaries/ops.en';
import { operationsEn } from './dictionaries/operations.en';
import { accountId } from './dictionaries/account.id';
import { accountEn } from './dictionaries/account.en';
import { chatsId } from './dictionaries/chats.id';
import { chatsEn } from './dictionaries/chats.en';
import { activityId } from './dictionaries/activity.id';
import { activityEn } from './dictionaries/activity.en';
import { helpId } from './dictionaries/help.id';
import { helpEn } from './dictionaries/help.en';
import { graphEditorId } from './dictionaries/graph-editor.id';
import { graphEditorEn } from './dictionaries/graph-editor.en';
import { d24Id, d24En } from './dictionaries/d24';
import { messengerId } from './dictionaries/messenger.id';
import { messengerEn } from './dictionaries/messenger.en';
import { instagramId } from './dictionaries/instagram.id';
import { instagramEn } from './dictionaries/instagram.en';
import { metaHubSocialId } from './dictionaries/meta-hub-social.id';
import { metaHubSocialEn } from './dictionaries/meta-hub-social.en';

// Namespace, bukan flat merge — tiap kamus tetap terpisah.
// Digabung sekali di module scope, bukan tiap render.
const ID = {
  ...idDict,
  common: commonId,
  auth: authId,
  onboarding: onboardingId,
  dashboard: dashboardId,
  agentConfig: agentConfigId,
  tools: toolsId,
  knowledge: knowledgeId,
  ops: opsId,
  operations: operationsId,
  account: accountId,
  chats: chatsId,
  activity: activityId,
  help: helpId,
  graphEditor: graphEditorId,
  d24: d24Id,
  messenger: messengerId,
  instagram: instagramId,
  metaHubSocial: metaHubSocialId,
};

const EN = {
  ...enDict,
  common: commonEn,
  auth: authEn,
  onboarding: onboardingEn,
  dashboard: dashboardEn,
  agentConfig: agentConfigEn,
  tools: toolsEn,
  knowledge: knowledgeEn,
  ops: opsEn,
  operations: operationsEn,
  account: accountEn,
  chats: chatsEn,
  activity: activityEn,
  help: helpEn,
  graphEditor: graphEditorEn,
  d24: d24En,
  messenger: messengerEn,
  instagram: instagramEn,
  metaHubSocial: metaHubSocialEn,
};

export function useT() {
  const ctx = useContext(LocaleContext);
  if (!ctx) throw new Error('useT must be used within LocaleProvider');
  const t = ctx.locale === 'en' ? EN : ID;
  return { t, locale: ctx.locale, launchLocale: ctx.launchLocale, setLocale: ctx.setLocale };
}
