import type { HelpDict } from './help.id';

// Translation of help.id.ts; the source of each FAQ answer is noted there.
export const helpEn = {
  title: 'Help',
  subtitle: 'Quick answers and how to reach our team.',
  status: {
    title: 'Service status',
    sub: 'A summary of your WhatsApp connection and agent right now.',
    wa: 'WhatsApp',
    agent: 'Agent',
    waHelp: {
      logged_in: 'Your business WhatsApp number is linked to Voice Now.',
      qr_pending: 'The number is linked; Meta is still activating the channel. Check again shortly or contact support.',
      offline: 'The agent cannot answer calls until your business WhatsApp is connected.',
      unknown: 'This page checks again automatically.',
    },
    waLink: 'Open WhatsApp connection',
    agentState: {
      published: { label: 'Published', help: 'Changes in My Agent take effect only after you publish them.' },
      draft: { label: 'Not published yet', help: 'Publish the agent in My Agent so it can answer calls.' },
      suspended: { label: 'Service suspended', help: 'Email our team, listed under Contact us, for the next step.' },
      expired: { label: 'Service ended', help: 'Choose a plan on the Billing page to turn the agent back on.' },
    },
    agentLink: 'Open My Agent',
    billingLink: 'Open Billing',
    readiness: 'A connected WhatsApp does not always mean the agent is ready. Full readiness, including remaining minutes, is shown on the Dashboard.',
    dashboardLink: 'Open Dashboard',
  },
  faq: {
    title: 'Common questions',
    sub: 'Short answers about how Voice Now works today.',
    items: {
      requests: {
        q: 'Does the agent confirm reservations or orders?',
        a: 'No. The agent records what the caller asks for, such as a reservation, an order or an appointment, with the details they mention, and passes it to your team. It does not check availability or promise anything. Your team reviews and confirms each request on the Reservations page.',
        link: 'Open Reservations',
      },
      staff: {
        q: 'Can the agent transfer a caller to my staff?',
        a: 'No. The agent does not transfer a call in progress. When a caller wants to speak with staff, the agent records a request for a call back, and it appears on the Reservations page. Your team then calls the caller back.',
        link: 'Open Reservations',
      },
      knowledge: {
        q: 'Where does the agent get its answers?',
        a: 'From the business information you have published in My Agent and from the documents in the Knowledge Base. A document can be a file (PDF, DOCX, TXT, MD or HTML, up to 10 MB), a web page link or text, and the agent uses it once its status is Ready. A link is read once when you add it, so add it again if the page changes.',
        link: 'Open Knowledge Base',
      },
      test: {
        q: 'How do I try the agent?',
        a: 'Open Test agent, tap the circle to start talking straight from your browser, then allow microphone access. Requests the agent records during the test can be opened on the Reservations page.',
        link: 'Open Test agent',
      },
      disconnect: {
        q: 'How do I disconnect WhatsApp from Voice Now?',
        a: 'Open the Integrations page in the dashboard and disconnect, or ask the team for help. The agent then stops answering calls on that number. To connect again, repeat Meta’s official signup on the Connect WhatsApp page.',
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
        a: 'We email the owner account when a caller asks to be called back by staff, when your business WhatsApp disconnects, and when 20% of your minutes are left or they run out. All three are on from the start, and you can turn each one off in Settings under Email notifications.',
        link: 'Open Settings',
      },
      trial: {
        q: 'When does the trial start, and what happens after it?',
        a: 'The 7-day trial starts when your business WhatsApp number connects, with 300 credits (up to 15 call minutes or 300 AI chat replies) plus AI Voice + AI Inbox, no credit card needed. After 7 days there is a 3-day grace period in which the agent keeps answering within the remaining trial minutes. There is no automatic invoice: you choose a plan yourself on the Billing page. If no plan is paid by the end of the grace period, the agent is stopped and your data is kept for 30 days so it can be restored if you subscribe within that time.',
        link: 'Open Billing',
      },
      plans: {
        q: 'Which plans are available?',
        a: 'Starter, Pro and Business, paid monthly or yearly, plus Enterprise with a custom offer. Minutes are counted per 30-day cycle, and unused minutes do not carry over to the next cycle. The price and minutes of each plan are shown on the Billing page before you pay through DOKU.',
        link: 'See plans in Billing',
      },
      quota: {
        q: 'What if I run out of minutes before the cycle ends?',
        a: 'Add minutes by buying a top-up or choosing a plan on the Billing page. Top-up credit is valid for 90 days from purchase and does not expire when the monthly quota resets. Once the quota and its 10% allowance are used up, the agent only greets the caller and ends the call until minutes are added, a new plan starts, or the next cycle begins.',
        link: 'Open Billing',
      },
      cancel: {
        q: 'How do I stop my subscription or ask for a refund?',
        a: 'Nothing is debited or renewed automatically: a plan continues only when you pay for the next period, and access stays active until the end of the period you paid for. To stop earlier, contact support@voicenow.id. Refund requests go to the same address within 30 days of the transaction, with the transaction ID from the Billing page. Duplicate charges are refunded; refunds for the rest of a period are reviewed case by case.',
        link: 'Read the Refund Policy',
      },
      recording: {
        q: 'Are calls recorded?',
        a: "No. For customer calls on WhatsApp, Voice Now does not record audio or keep full transcripts. What is kept: the caller's number or name, the time, the duration, the call result and the request details the caller mentioned. You can export call history as a CSV file from the Calls page.",
        link: 'Open Calls',
      },
      deletion: {
        q: 'How do I delete my account and data?',
        a: 'Request it in Settings → Account → Request account deletion (or email privacy@voicenow.id). Deletion is completed within 30 days of receiving the request. Billing records and consent proofs are kept as the law requires.',
        link: 'Read the Privacy Policy',
      },
    },
  },
  contact: {
    title: 'Contact us',
    sub: 'Email the address that fits your question.',
    support: 'Service, billing and refunds',
    privacy: 'Privacy, data copies and account deletion',
    tip: 'Include your account email and business name in your message.',
  },
  docs: {
    title: 'Terms & policies',
    terms: 'Terms & Conditions',
    privacy: 'Privacy Policy',
    refund: 'Refund Policy',
  },
  version: 'Web version',
} satisfies HelpDict;
