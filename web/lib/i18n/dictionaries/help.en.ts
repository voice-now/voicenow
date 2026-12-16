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
      qr_pending: 'The number is linked; Meta is still activating the channel. Check again shortly or contact support.',
      offline: 'The agent cannot answer messages until your business WhatsApp is connected.',
      unknown: 'This page checks again automatically.',
    },
    waLink: 'Open WhatsApp connection',
    agentState: {
      published: { label: 'Published', help: 'Changes in My Agent take effect only after you publish them.' },
      draft: { label: 'Not published yet', help: 'Publish the agent in My Agent so it can answer customers.' },
      suspended: { label: 'Service suspended', help: 'Email our team, listed under Contact us, for the next step.' },
      expired: { label: 'Service ended', help: 'Choose a plan on the Billing page to turn the agent back on.' },
    },
    agentLink: 'Open My Agent',
    readiness: 'A connected WhatsApp does not always mean the agent is ready. Full readiness, including remaining minutes, is shown on the Dashboard.',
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
        a: 'No. The agent does not transfer a conversation in progress. When a customer wants to speak with staff, the agent records a call-back request, and it appears on the Reservations page. Your team then follows up with the customer.',
        link: 'Open Reservations',
      },
      knowledge: {
        q: 'Where does the agent get its answers?',
        a: 'From the business information you have published in My Agent and from the documents in the Knowledge Base. A document can be a file (PDF, DOCX, TXT, MD or HTML, up to 10 MB), a web page link or text, and the agent uses it once its status is Ready. A link is read once when you add it, so add it again if the page changes.',
        link: 'Open Knowledge Base',
      },
      test: {
        q: 'How do I try the agent?',
        a: 'Open Test agent and type a message to try the flow’s decisions and questions. The test is text-only; live voice calls are not implemented in this build yet.',
        link: 'Open Test agent',
      },
      disconnect: {
        q: 'How do I disconnect WhatsApp from Voice Now?',
        a: 'Open the Integrations page in the dashboard and disconnect, or ask the team for help. The agent then stops answering messages on that number. To connect again, repeat Meta’s official signup on the Connect WhatsApp page.',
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
        link: 'Open Integrations',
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
        a: 'No audio is recorded. Live voice calls are not implemented in this build yet. Customer chat messages are stored in the Inbox so your team can read and answer them.',
        link: 'Open Inbox',
      },
      deletion: {
        q: 'How do I delete my account and data?',
        a: 'Request it in Settings → Account → Request account deletion (or use the contact details on the Privacy Policy page). Deletion is completed within 30 days of receiving the request. Billing records and consent proofs are kept as the law requires.',
        link: 'Read the Privacy Policy',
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
