import type { HelpDict } from './help.id';

// Translation of help.id.ts; the source of each FAQ answer is noted there.
export const helpEn = {
  title: 'Help',
  subtitle: 'Answers and documentation.',
  status: {
    title: 'Service status',
    sub: 'WhatsApp and agent.',
    wa: 'WhatsApp',
    agent: 'Agent',
    waHelp: {
      logged_in: 'Your business WhatsApp number is linked to Voice Now.',
      qr_pending: 'The number is linked; Meta is still activating the channel. Check again shortly.',
      offline: 'The agent cannot answer messages until your business WhatsApp is connected.',
      unknown: 'This page checks again automatically.',
    },
    waLink: 'Open WhatsApp connection',
    agentState: {
      published: { label: 'Published', help: 'Changes in Agent Studio take effect only after you publish them.' },
      draft: { label: 'Not published yet', help: 'Publish the agent in Agent Studio so it can answer customers.' },
      suspended: { label: 'Suspended', help: 'This workspace is suspended. Check with the operator of this install.' },
      expired: { label: 'Inactive', help: 'This workspace is not active. Check with the operator of this install or review the usage limits.' },
    },
    agentLink: 'Open Agent Studio',
    readiness: 'A connected WhatsApp does not always mean the agent is ready. Full readiness, including operator-set usage limits, is shown on the Dashboard.',
    dashboardLink: 'Open Dashboard',
  },
  faq: {
    title: 'Common questions',
    sub: 'Short answers.',
    items: {
      requests: {
        q: 'Does the agent confirm reservations or orders?',
        a: 'No. The agent records what the customer asks for, such as a reservation, an order or an appointment, with the details they mention, and passes it to your team. It does not check availability or promise anything. Your team reviews and confirms each request on the Reservations page.',
        link: 'Open Reservations',
      },
      staff: {
        q: 'Can the agent transfer a chat to my staff?',
        a: 'Yes. When the agent cannot answer or the customer asks for a person, the conversation moves to the Human Inbox with a handoff reason. Your team can take over from the Inbox and hand the conversation back to the AI when ready.',
        link: 'Open Inbox',
      },
      knowledge: {
        q: 'Where does the agent get its answers?',
        a: 'From the business information you have published in Agent Studio and from the documents in the Knowledge Base. A document can be a file (PDF, DOCX, TXT, MD or HTML, up to 10 MB), a web page link or text, and the agent uses it once its status is Ready. A link is read once when you add it, so add it again if the page changes.',
        link: 'Open Knowledge Base',
      },
      test: {
        q: 'How do I try the agent?',
        a: 'Open Test agent and type a message to try the flow’s decisions and questions. The test checks flow decisions only; live voice calls are not implemented in this build.',
        link: 'Open Test agent',
      },
      disconnect: {
        q: 'How do I disconnect WhatsApp from Voice Now?',
        a: 'Open the Dashboard and use Disconnect in the WhatsApp status card (the same control is on the Integrations page at /integrations). The agent then stops answering messages on that number. To connect again, repeat Meta’s official signup from the Connect WhatsApp page.',
        link: 'Open WhatsApp connection',
      },
      whatsappModes: {
        q: 'What is the difference between the two ways to connect WhatsApp?',
        a: 'The first way uses a number reserved for the API and requires deleting the WhatsApp Business account on your phone first; the number cannot be opened in the app. The second way keeps the WhatsApp app on your phone, but AI cannot make calls on it.',
        link: 'Read the WhatsApp connection guide',
      },
      whatsappHistory: {
        q: 'If I choose coexistence, will my old chats be lost?',
        a: 'No. The last 6 months of chats can come along if you agree in the Meta window.',
        link: 'Read the WhatsApp connection guide',
      },
      whatsappCalling: {
        q: 'Why can AI not make calls in coexistence?',
        a: 'AI calls need a dedicated API path. If the WhatsApp app keeps using the same number, that path is not available.',
        link: 'Read the WhatsApp connection guide',
      },
      whatsappSwitch: {
        q: 'Can I switch modes later?',
        a: 'Yes. Disconnect first from the WhatsApp app (Settings → Account → Business Platform → Disconnect), then connect again.',
        link: 'Open Channels',
      },
      whatsappLimits: {
        q: 'What does not work in coexistence?',
        a: 'Groups, view-once messages, live location, broadcasts, catalog/status, and quick replies in the app.',
        link: 'Read the WhatsApp connection guide',
      },
      notifications: {
        q: 'Which email notifications will I receive?',
        a: 'We email the owner account when a customer asks for a staff callback, when your business WhatsApp disconnects, and when the usage limit is nearly reached or already reached. All three are on from the start, and you can turn each one off in Settings under Email notifications.',
        link: 'Open Settings',
      },




      recording: {
        q: 'Are conversations recorded?',
        a: 'No audio is recorded or stored. Inbound voice notes are transcribed for the agent turn, and the transcript is not stored in the Inbox in this release. Live voice calls are not implemented in this build. Customer chat messages are stored in the Inbox so your team can read and answer them.',
        link: 'Open Inbox',
      },
      deletion: {
        q: 'How do I delete my account and data?',
        a: 'This build has no automatic deletion job. Settings → Privacy & security → Delete account records an audit entry only; an operator must remove the Postgres and file data manually using the privacy and data guide. Consent records and audit entries stay until an operator removes them.',
        link: 'Read the privacy and data guide',
      },
    },
  },
  contact: {
    title: 'Documentation',
    sub: 'Setup guides and API reference.',
    support: 'Open documentation',
    privacy: 'Privacy Policy',
    tip: '',
  },
  docs: {
    title: 'Legal',
    terms: 'Terms & Conditions',
    privacy: 'Privacy Policy',
  },
  version: 'Web version',
} satisfies HelpDict;
