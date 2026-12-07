export type PricingTier = {
  code: 'starter' | 'pro' | 'business' | 'enterprise';
  tier: string;
  badge: string;
  price: number | null;
  annualPrice: number | null;
  credits: number | null;
  minutes: number | null;
  usage: string;
  features: string[];
  soon: string[];
  note: string | null;
  cta: string;
  highlight: boolean;
  trialBadge: string | null;
  trialNote: string | null;
  founding: { monthly: number; annual: number } | null;
};

export type PricingSection = {
  title: string;
  subtitle: string;
  display: {
    launchUpdates: string;
    trial: string;
    choose: string;
    minutes: string;
    orReplies: string;
    first: { monthly: string; annual: string };
    renewal: { monthly: string; annual: string };
    periodPrice: { monthly: string; annual: string };
    trialAtLaunch: string;
    privacy: string;
    highlights: Record<'starter' | 'pro' | 'business' | 'enterprise', string[]>;
  };
  tiers: PricingTier[];
  soonLabel: string;
  customPrice: string;
  salesUrl: string;
  topup: string;
  topups: { code: 's' | 'm' | 'l'; price: number; credits: number; minutes: number }[];
  perMonth: string;
  perMonthSuffix: string;
  cycle: {
    label: string;
    monthly: string;
    annual: string;
    annualBadge: string;
    perYearBilled: string;
    billedMonthly: string;
    save: string;
    perYearSuffix: string;
    annualNote: string;
  };
  anchor: string;
  promo: {
    name: string;
    title: string;
    titleOpen: string;
    slots: string;
    example: string;
    line: string;
    cta: string;
    note: string;
  };
  agreeNotePrefix: string;
  agreeNoteTerms: string;
  agreeNoteJoiner: string;
  agreeNoteRefund: string;
};

/** Neutral, English-first OSS pricing copy. No currency or commercial credit references. */
const pricing: PricingSection = {
  title: 'Open source, self-hosted, bring your own keys',
  subtitle:
    'Voice Now is Apache-2.0. Run it on your own infrastructure and connect the AI, speech, and Meta services you already trust.',
  display: {
    launchUpdates: 'Release notes',
    trial: 'Apache-2.0 · self-hosted · no vendor lock-in',
    choose: 'Get started with {plan}',
    minutes: 'Bring your own speech provider',
    orReplies: 'or run a local model',
    first: { monthly: 'Monthly', annual: 'Yearly' },
    renewal: { monthly: 'Monthly renewal', annual: 'Yearly renewal' },
    periodPrice: { monthly: 'Monthly price', annual: 'Yearly price' },
    trialAtLaunch: 'Apache-2.0 · self-hosted · no credit card',
    privacy: 'Privacy Policy',
    highlights: {
      starter: ['Self-hosted deployment', 'Bring your own LLM keys', 'WhatsApp Cloud API with your own Meta app'],
      pro: ['Everything in Community', 'Guided Meta onboarding wizard', 'Provider status dashboard'],
      business: ['Everything in Team', 'Multi-tenant control plane', 'Workflow and booking modules'],
      enterprise: ['Everything in Business', 'Custom deployment support', 'Commercial support options'],
    },
  },
  tiers: [
    {
      code: 'starter',
      tier: 'Community',
      badge: 'Open source',
      price: null,
      annualPrice: null,
      credits: null,
      minutes: null,
      usage: 'Self-hosted, Apache-2.0, bring your own keys',
      features: [
        'AI voice receptionist and inbox',
        'WhatsApp Cloud API with your own Meta app',
        'Knowledge base, tickets, and staff hand-off',
        'Community support',
      ],
      soon: [],
      note: null,
      cta: 'Get started',
      highlight: false,
      trialBadge: null,
      trialNote: null,
      founding: null,
    },
    {
      code: 'pro',
      tier: 'Team',
      badge: 'Recommended',
      price: null,
      annualPrice: null,
      credits: null,
      minutes: null,
      usage: 'For small teams running their own deployment',
      features: [
        'Everything in Community',
        'Guided Meta Business onboarding wizard',
        'Model and speech provider status dashboard',
        'Booking and workflow modules',
      ],
      soon: [],
      note: null,
      cta: 'Get started',
      highlight: true,
      trialBadge: null,
      trialNote: null,
      founding: null,
    },
    {
      code: 'business',
      tier: 'Business',
      badge: 'Multi-team',
      price: null,
      annualPrice: null,
      credits: null,
      minutes: null,
      usage: 'Multi-tenant deployments and advanced operations',
      features: [
        'Everything in Team',
        'Multi-tenant control plane',
        'Audit log and usage exports',
        'Custom knowledge and automation workflows',
      ],
      soon: [],
      note: null,
      cta: 'Get started',
      highlight: false,
      trialBadge: null,
      trialNote: null,
      founding: null,
    },
    {
      code: 'enterprise',
      tier: 'Enterprise',
      badge: 'Tailored',
      price: null,
      annualPrice: null,
      credits: null,
      minutes: null,
      usage: 'Custom deployment, support, and compliance review',
      features: [
        'Everything in Business',
        'Deployment and architecture review',
        'Priority support options',
        'Custom service-level agreement',
      ],
      soon: [],
      note: null,
      cta: 'Contact the maintainers',
      highlight: false,
      trialBadge: null,
      trialNote: null,
      founding: null,
    },
  ],
  soonLabel: 'Coming soon',
  customPrice: 'Contact the maintainers',
  salesUrl: 'https://github.com',
  topup: 'There are no credit top-ups: you pay your own infrastructure and AI providers directly.',
  topups: [],
  perMonth: '/mo',
  perMonthSuffix: ' per month',
  cycle: {
    label: 'Billing cycle',
    monthly: 'Monthly',
    annual: 'Yearly',
    annualBadge: 'Self-hosted',
    perYearBilled: 'billed {price}/year',
    billedMonthly: 'billed monthly',
    save: 'Save {amount} a year',
    perYearSuffix: '/year',
    annualNote: 'Voice Now itself has no license fee.',
  },
  anchor:
    'Voice Now has no per-seat license. You own the deployment and pay only for the infrastructure and providers you choose.',
  promo: {
    name: 'Community',
    title: 'Open source for everyone',
    titleOpen: 'Open source for everyone',
    slots: '',
    example: '',
    line: '',
    cta: 'Get started',
    note: '',
  },
  agreeNotePrefix: 'By deploying, you agree to the',
  agreeNoteTerms: 'Apache-2.0 License',
  agreeNoteJoiner: 'and the',
  agreeNoteRefund: 'documentation',
};

export const enDict = {
  meta: { lang: 'en' },
  navbar: {
    beranda: 'Home',
    booking: 'Booking Engine',
    caraKerja: 'How it works',
    industri: 'Industries',
    keamanan: 'Security',
    harga: 'Pricing',
    faq: 'FAQ',
    login: 'Sign in',
    dashboard: 'Dashboard',
    cta: 'Get started',
    ctaMobile: 'Get started',
    menuTitle: 'Menu',
    footnote: 'Open source · self-hosted · bring your own keys',
  },
  hero: {
    title: 'Your AI receptionist, hosted on your own infrastructure.',
    highlight: 'your own infrastructure',
    desc: 'Answer calls and WhatsApp chats with an assistant you run yourself. Bring your own model, speech, and Meta Business credentials.',
    ctaPrimary: 'Get started',
    subNote: 'Apache-2.0 · self-hosted',
    ctaDemo: 'Talk to the demo',
    ctaTrial: 'Deploy Voice Now',
    ctaTrialNote: 'self-hosted',
    demoOffline: 'The live demo is currently unavailable. You can still deploy your own assistant.',
    note: 'Voice Now runs on your own server. Customer conversations, provider keys, and Meta credentials stay under your control.',
    noteLabel: 'Self-hosted by design',
    calculationLabel: 'How it works',
  },
  calc: {
    title: 'What missed conversations cost your team',
    missed: 'Missed conversations per week',
    value: 'Value of one conversation',
    lost: 'Estimated missed revenue',
    perMonth: 'per month',
    save: 'With Voice Now, you keep up to',
    saveNote: 'After your own hosting and provider costs.',
    notWorth: 'This is a rough estimate; your hosting costs may vary.',
  },
  ticket: {
    title: 'Summary for your team',
    titleFor: 'Summary for the {name} team',
    sample: 'Sample',
    name: 'Name',
    when: 'When',
    party: 'Guests',
    partyUnit: 'people',
    notes: 'Notes',
    status: 'Waiting for your team to confirm',
  },
  postCall: {
    ticketNote: "A summary like this lands in your team's dashboard.",
    noTicket: 'Want to hear the agent as your own receptionist? Talk again and ask for a roleplay.',
    again: 'Talk again',
  },
  pillars: {
    title: 'One receptionist, three jobs',
    call: {
      title: 'Picks up calls',
      label: 'Built in',
      points: ['Answers opening hours, prices, location', 'Notes bookings for your team', 'Connects to your team when needed'],
    },
    chat: {
      title: 'Replies to chats',
      label: 'WhatsApp Cloud API',
      points: ['Replies to chats any time', 'Asks for booking details one by one', 'Hands over to your team when needed'],
      customer: 'Hi, can I book a table for 4 on Saturday night?',
      reply: "I can note that down for you. What time would you like?",
      handoff: 'Your team confirms it',
    },
    booking: {
      title: 'Create bookings',
      label: 'Optional booking module',
      points: ['Separates info questions, staff handoffs, and bookings', 'Checks live seat or unit capacity', 'Auto-confirms by your venue rules'],
      sampleTitle: 'Your venue rules',
      sampleDetail: 'Tables for 1 to 4 auto-confirmed by AI; groups of 5+ routed to staff.',
      autoLabel: 'AI auto-confirm',
      staffLabel: 'Staff approval',
      sampleStatus: 'Saved to booking board + WA reminder',
    },
  },
  how: {
    title: 'How to get started',
    steps: [
      { n: '01', title: 'Connect WhatsApp', desc: 'Choose your WhatsApp Business number and approve access in Meta.' },
      { n: '02', title: 'Tell it about your business', desc: 'Hours, prices, menu. Just once.' },
      { n: '03', title: 'Activate your agent', desc: 'Start answering calls and chats with the features you enabled.' },
    ] as const,
  },
  mockup: {
    agentName: 'Voice Now Agent',
    callLabel: 'WhatsApp call · 00:47',
    quote: 'Done — a table for 4 on Saturday at 7 pm is booked. Anything else I can help with?',
    connected: 'Number connected',
    scanHint: 'Continue in Meta',
    incoming: 'Incoming call',
  },
  security: {
    title: 'Safe for you and your customers',
    items: [
      'Customer calls are never recorded',
      'Your business info only answers your customers',
      'Never sends bulk messages',
    ] as const,
    cardDesc: 'Business owners manage Voice Now’s access to their number through Meta’s WhatsApp Business Platform.',
  },
  showcase: {
    playLabel: 'Listen to sample',
    pauseLabel: 'Pause sample',
    testCall: 'Test call',
    language: { en: 'English', id: 'Indonesian' },
    loading: 'Loading call samples…',
    fetchError: 'Call samples could not load.',
    audioError: 'This recording could not play.',
    retry: 'Try again',
    missing: { en: 'No English recording yet.', id: 'No Indonesian recording yet.' },
    position: 'Playback progress',
  },
  conversations: {
    sampleBadge: 'Example, not a customer recording',
    caller: 'Customer',
    agent: 'Agent',
    localeNote: 'This transcript is in another language.',
  },
  industries: {
    title: 'Made for businesses that get a lot of calls',
    pick: 'Pick your business, then hear an example.',
    items: [
      { slug: 'hospitality', title: 'Hotels, Villas & Homestays', desc: 'Rates, facilities & stay info, booking requests forwarded to staff, foreign guests calling outside office hours.' },
      { slug: 'restoran', title: 'Restaurants & Cafés', desc: 'Table reservations, opening hours, and reservation requests logged for your team.' },
      { slug: 'klinik', title: 'Clinics & Spas', desc: 'Practice hours, visit policies, appointment confirmations and reschedules.' },
      { slug: 'retail', title: 'Retail & Shops', desc: 'Order questions & shop info, requests logged for your team, and return policy.' },
      { slug: 'properti', title: 'Property & Agents', desc: 'Viewing appointments, rental price ranges, and location questions.' },
      { slug: 'logistik', title: 'Logistics & Couriers', desc: 'Delivery status and the common questions that repeat every day.' },
    ],
    ctaAll: 'See all business examples',
  },
  pricing,
  faq: {
    title: 'Frequently asked questions',
    items: [
      {
        q: 'What is Voice Now?',
        a: 'An AI receptionist for your business WhatsApp. It picks up calls and replies to chats using the business info you give it, notes the bookings, and your team confirms them.',
      },
      {
        q: 'Can it reply to chats too?',
        a: 'Yes. AI Inbox is part of the core. Group chats, statuses and broadcasts are never opened, and you can take over any conversation at any time.',
      },
      {
        q: 'How do I connect it to my WhatsApp?',
        a: 'Use the guided setup wizard to connect your own Meta Business portfolio: App ID, WABA ID, Phone Number ID, and a System User token. The wizard verifies the number and the webhook before you go live.',
      },
      {
        q: 'Are calls recorded?',
        a: 'Audio is not recorded and full call transcripts are not stored. Only a summary is kept: number, time, duration, and any order or complaint the caller mentions.',
      },
      {
        q: 'Is my number at risk of being blocked by WhatsApp?',
        a: 'Meta can still review or restrict numbers on the WhatsApp Business Platform. Voice Now handles incoming conversations without sending bulk messages. Our team can help you check your account status and choose a recovery step.',
      },
      {
        q: 'How much does it cost to run?',
        a: 'Voice Now is Apache-2.0 and free to self-host. You pay only for your own infrastructure and the AI, speech, and Meta services you choose. Bring your own API keys; there is no vendor lock-in and no per-seat license.',
      },
      {
        q: 'Can it create bookings directly?',
        a: 'Yes. The optional Booking module lets the AI check live seat or unit capacity, confirm eligible bookings automatically, and route larger groups to your staff.',
      },
    ] as const,
  },
  cta: {
    title: 'Run your own AI receptionist',
    landingTitle: 'Run your own AI receptionist',
    desc: 'Self-host Voice Now with your own model and Meta Business credentials.',
    primary: 'Get started',
    secondary: 'See the setup guide',
  },
  footer: {
    brandDesc: 'Open-source AI receptionist for calls and chats through the WhatsApp Business Platform.',
    cols: [
      {
        h: 'Product',
        ls: [
          ['Get started', '/signup'],
          ['Voice Now Booking', '/booking'],
          ['Dashboard', '/dashboard'],
          ['Languages', '/language'],
        ] as const,
      },
      {
        h: 'Use cases',
        ls: [
          ['Hotels, Villas & Homestays', '/use-case/hospitality'],
          ['Restaurants & Cafés', '/use-case/restoran'],
          ['Clinics & Spas', '/use-case/klinik'],
          ['All use cases', '/use-case'],
        ] as const,
      },
      {
        h: 'Help',
        ls: [
          ['FAQ', '/#faq'],
          ['Security & privacy', '/#keamanan'],
          ['Business knowledge', '/knowledge'],
          ['Support', '/support'],
          ['Terms & Conditions', '/terms'],
          ['Privacy Policy', '/privacy'],
        ] as const,
      },
    ] as const,
    copyright: 'Voice Now',
    tagline: 'Self-hosted AI for businesses that talk to customers on WhatsApp',
  },
  useCase: {
    eyebrow: 'Use cases',
    indexTitle: 'Six kinds of business, one shared problem',
    indexSubtitle:
      'The questions that come in by phone almost always repeat. Only the vocabulary changes. Pick whichever is closest to your business.',
    backToAll: 'All use cases',
    handlesLabel: 'What the agent handles',
    notHandlesLabel: 'What the agent does not handle',
    demoNote: 'The agent plays your receptionist; you play the customer.',
    proofTitle: 'From a call to a summary for your team',
    readMore: 'See details',
    voiceSampleBadge: 'Voice sample',
    pages: {
      hospitality: {
        title: 'Hotels, Villas & Homestays',
        tagline:
          'Guests ring while the front desk is walking someone to their room, or at two in the morning, from a different time zone.',
        problemTitle: 'The questions never change. What is missing is someone free to pick up.',
        problemDesc: 'Guests ask about rooms, rates and check-in while your staff are busy or the property is closed.',
        handles: [
          'Quotes rates, facilities, policies',
          'Logs bookings for staff',
          'Follows mixed English and Indonesian',
          'Hands off to staff when needed',
        ],
        notHandles: [
          'Payments and card details',
          'Discounts or rate negotiation',
          'PMS calendar (not connected yet)',
          'Calling new prospects',
        ],
        nextTitle: 'Try it against your own property information',
        nextDesc: 'Enter your rates and policies, then call the number yourself.',
        ticket: { request: 'Room booking', customer_name: 'David', when: 'Saturday to Sunday, 2 nights', party_size: 2, notes: 'Asked for a private pool villa' },
      },
      restoran: {
        title: 'Restaurants & Cafés',
        tagline: 'The phone rings hardest during the dinner rush, exactly when nobody has a free hand.',
        problemTitle: 'Reservations are not lost because you are full. They are lost because nobody picked up.',
        problemDesc: 'A caller who gets no answer at dinner time calls the next place.',
        handles: [
          'Logs table reservations for staff',
          'Answers hours, location, parking',
          '29 languages; Indonesian and English fully tested',
          'Hands off to the team when needed',
        ],
        notHandles: [
          'Paid takeaway or delivery orders',
          'Merging tables or floor changes',
          'Menu items not in your info',
          'Cancelling without staff approval',
        ],
        nextTitle: 'Enter your hours, then test it yourself',
        nextDesc: 'Call the number during a rush and see the bookings land.',
        ticket: { request: 'Table booking', customer_name: 'Andi', when: 'Saturday, 7 pm', party_size: 4 },
      },
      klinik: {
        title: 'Clinics & Spas',
        tagline: 'Patients call about things with fixed answers: schedules, treatment prices, visit requirements.',
        problemTitle: 'The front desk spends the day answering the same six questions.',
        problemDesc: 'Every schedule or price question pulls your receptionist away from the patient in front of them.',
        handles: [
          'Answers schedules, prices, visit rules',
          'Logs appointment requests',
          'Explains your cancellation policy',
        ],
        notHandles: [
          'Medical advice or diagnosis',
          'Test results and patient records',
          'Emergency triage (goes to staff)',
        ],
        nextTitle: 'Start from your practice schedule',
        nextDesc: 'Enter your schedule and treatments, then hear the answers yourself.',
        ticket: { request: 'Scaling appointment', customer_name: 'Dewi', when: 'Friday afternoon', notes: 'New patient' },
      },
      retail: {
        title: 'Retail & Shops',
        tagline: 'Stock and order-status questions arrive all day, and every answer is short.',
        problemTitle: 'Short questions, arriving without pause.',
        problemDesc: 'Each stock or order question takes thirty seconds, and they come all day.',
        handles: [
          'Answers shop info you entered',
          'Explains returns, exchanges, warranty',
          'Logs requests for your staff',
        ],
        notHandles: [
          'Payments, refunds, cancellations',
          'Changing orders in progress',
          'Delivery dates beyond your info',
        ],
        nextTitle: 'Start from your shop policies',
        nextDesc: 'Enter your return policy, then test it with your top questions.',
        ticket: { request: 'Order status question', customer_name: 'Rina', when: 'Ordered on Monday', notes: 'Wants the tracking number' },
      },
      properti: {
        title: 'Property & Agents',
        tagline: 'Prospective tenants call outside office hours, and usually only once.',
        problemTitle: 'A prospective tenant rarely calls twice.',
        problemDesc: 'If nobody picks up, the caller rings the next listing and you never know.',
        handles: [
          'Answers price range and location',
          'Logs viewing requests',
          'Answers facility and area questions',
        ],
        notHandles: [
          'Negotiation or tenancy commitments',
          'Contracts',
          'Property valuations',
        ],
        nextTitle: 'Start from your unit list',
        nextDesc: 'Enter your units and price ranges; the agent covers after-hours calls.',
        ticket: { request: 'Unit viewing', customer_name: 'Budi', when: 'Thursday, 10 am', notes: '2-bedroom unit, yearly lease' },
      },
      logistik: {
        title: 'Logistics & Couriers',
        tagline: 'One question, thousands of times over: where is my parcel.',
        problemTitle: 'One question that fills almost the whole phone line.',
        problemDesc: 'Status calls fill the line, so complaints and damaged parcels wait behind them.',
        handles: [
          'Answers status from your info',
          'Explains areas, estimates, rates',
          'Logs complaints with the tracking number',
        ],
        notHandles: [
          'Address changes or cancellations',
          'Compensation or insurance claims',
          'Arrival promises beyond estimates',
        ],
        nextTitle: 'Start from the question you get most',
        nextDesc: 'Enter your coverage and tracking steps, then test it yourself.',
        ticket: { request: 'Track a shipment', customer_name: 'Sari', when: 'Sent on Tuesday', notes: 'Parcel to Denpasar not delivered yet' },
      },
    },
  },
  pricingPage: {
    title: 'Deployment options',
    subtitle: 'Everything you need to run Voice Now yourself.',
    demoLabel: 'Ask the demo agent',
    compareTitle: 'What is included',
    featureLabel: 'Capabilities',
    calcTitle: 'Run the numbers for your stack',
    calcDesc: 'Voice Now has no license fee; you pay your infrastructure and AI providers directly.',
    calcLabel: 'Conversations per month',
    calcUnit: 'conversations',
    calcPlanLabel: 'Deployment',
    calcMonthlyLabel: 'Estimated cost',
    calcTopupLabel: 'Providers',
    calcTopupNone: 'Bring your own',
    faqTitle: 'Deployment questions',
    faq: [
      {
        q: 'Do I need a commercial license?',
        a: 'No. Voice Now is Apache-2.0. You can run, modify, and self-host it for your business.',
      },
      {
        q: 'Which AI providers can I use?',
        a: 'Any OpenAI-compatible LLM endpoint, local models through Ollama, Anthropic, Gemini, and local speech pipelines such as Faster-Whisper, Kokoro, or Piper.',
      },
      {
        q: 'Do I need Meta Tech Provider approval?',
        a: 'No. The self-hosted wizard uses your own Meta app, WABA, phone number, and System User token. Tech Provider approval is only required for a managed multi-tenant cloud offering.',
      },
      {
        q: 'How do I get support?',
        a: 'Open an issue in the repository or use the community channels listed in the README. Commercial support is available from the maintainers.',
      },
    ],
  },
  comparePage: {
    eyebrow: 'Comparison',
    title: 'When a Voice Agent Makes Sense, and When It Does Not',
    subtitle:
      'Four ways to handle inbound calls, compared plainly.',
    colFeature: '',
    colUs: 'Voice Now',
    colManual: 'Answering it yourself',
    colCallCenter: 'Outsourced call centre',
    colChatbot: 'Text chatbot',
    rows: [
      { label: 'Answers outside working hours', us: 'Yes, at no extra cost', manual: 'Needs overtime or a night shift', callCenter: 'Yes, at night rates', chatbot: 'Yes, but not by phone' },
      { label: 'Answers voice calls', us: 'Yes', manual: 'Yes', callCenter: 'Yes', chatbot: 'No' },
      { label: 'Time to start replying', us: 'Within seconds', manual: 'As fast as someone picks up', callCenter: 'Queued, usually tens of seconds', chatbot: 'Instant, but in text' },
      { label: 'Knows your business detail', us: 'From the information you enter', manual: 'Completely', callCenter: 'Needs script training', chatbot: 'From the information you enter' },
      { label: 'Cost when calls are quiet', us: 'Unused quota', manual: 'Salary runs regardless', callCenter: 'Monthly minimum', chatbot: 'Low' },
      { label: 'Handling a sudden spike', us: 'Several calls at once', manual: 'Queued or missed', callCenter: 'Yes, if you bought the capacity', chatbot: 'Yes' },
      { label: 'Nuance and empathy', us: 'Limited', manual: 'Best', callCenter: 'Varies', chatbot: 'Lowest' },
      { label: 'Setup', us: 'Authorize your business number with Meta', manual: 'Hiring and training', callCenter: 'Contract and scripting', chatbot: 'Hours to days' },
    ],
    honestTitle: 'When Voice Now is the wrong choice',
    honestDesc: 'We would rather you knew this now than after you subscribed.',
    honest: [
      'Your calls are rare but very high value. Answer them yourself.',
      'Conversations need empathy, such as serious complaints or delicate negotiations.',
      'You need binding medical, legal or financial advice.',
      'Your customers would rather type. A text chatbot fits better.',
      'You need a contractual uptime guarantee. We do not offer an SLA yet.',
    ],
  },
  widget: {
    label: 'Try Live Call',
    connect: 'Connect',
    connected: 'Connected',
    connecting: 'Connecting…',
    ended: 'Call ended',
    idle: 'Ready',
    close: 'Close demo panel',
    expand: 'Open demo panel',
    mute: 'Mute',
    unmute: 'Unmute',
    hangup: 'Hang up',
    start: 'Start call',
    demo_note: 'Browser demo. Use a headset for best results.',
    error_mic: 'Microphone access denied. Allow microphone in browser settings.',
    error_mic_missing: 'No microphone detected. Connect one and reload the page.',
    error_https: 'Live calls need a secure connection (HTTPS).',
    error_generic: 'The call could not connect. Try again in a moment.',
    drag: 'Drag to move',
    speakerAgent: 'Agent',
    speakerYou: 'You',
    tapToTalk: 'Tap to try talking to Voice Now',
    tapToTalkAgain: 'Tap to talk again',
    ctaTrial: 'Start 7-Day Trial',
    ctaCallAgain: 'Call the Demo Again',
    ctaTrialNote: 'Free for 7 days · no credit card',
    ctaTrialHint: 'Opens signup, this call will end',
  },
  languagePage: {
    title: 'Voice AI for every language',
    subtitle:
      '29 languages. Indonesian and English are fully tested by us.',
    availableTitle: 'Available languages',
    availableSubtitle: 'Select a region to filter the language list.',
    countLabel: '{n} languages',
    tryHint: 'Pick a language, then greet the agent in it.',
    tryLabel: 'Try talking in {lang}',
    tryShort: 'Try',
    regionNames: {
      all: 'All',
      latinAmerica: 'Latin America',
      northAmerica: 'North America',
      westernEurope: 'Western Europe',
      easternEurope: 'Eastern Europe',
      asiaPacific: 'Asia Pacific',
      india: 'India',
      brazil: 'Brazil',
      korea: 'Korea',
      japan: 'Japan',
      china: 'China',
      middleEast: 'Middle East',
    },
    cta: {
      contactSales: 'Contact sales',
      tryItOut: 'Try it out',
    },
    navLabel: 'Languages',
  },
  bookingAddon: {
    badge: 'Pro, Business, and eligible trials',
    title: 'Voice Now Booking',
    subtitle: 'Live schedule, AI capacity rules, and WhatsApp reminders in one board.',
    stripBenefit: 'Live schedule and capacity',
    priceTag: 'Free during Beta',
    points: [
      'Live capacity check',
      'AI auto vs staff check',
      'WhatsApp reminders',
    ],
    ctaDetail: 'View Booking',
    ctaAction: 'Start 7-Day Trial',
  },
  bookingPage: {
    metaTitle: 'Voice Now Booking: Answer Calls, Fill Your Schedule',
    metaDesc: 'Booking engine add-on for Voice Now. Check capacity automatically, book from WhatsApp, and send guest reminders.',
    heroTitle: 'Incoming calls, turned into bookings.',
    heroDesc: 'AI answers questions, checks seats, and fills your schedule.',
    ctaTrial: 'Start 7-Day Trial',
    ctaDemo: 'Talk to the demo',
    ctaOpenApp: 'Open Voice Now Booking',
    addonNote: 'Free during Beta for Voice Now users.',
    flowTitle: 'See how AI handles every guest',
    flowSubtitle: 'Pick a scenario to view the guest message and board update.',
    steps: [
      { n: '01', title: 'Info question', desc: 'A guest asks for hours or location. AI replies directly from your business info.' },
      { n: '02', title: 'Auto booking', desc: 'A guest books for 2. Capacity is open, so AI logs the confirmed slot.' },
      { n: '03', title: 'Group to staff', desc: 'A guest asks for 8 people. The system holds the request for staff approval.' },
    ],
    featuresTitle: 'Your venue rules stay in charge',
    featuresSubtitle: 'Set stay durations, AI guest limits, and WhatsApp reminders in minutes.',
    features: [
      { title: 'Fixed or estimated duration', desc: 'Pick fixed session blocks or estimated dining times for cafés and restaurants.' },
      { title: 'AI auto-confirm vs staff check', desc: 'Set the party size AI confirms instantly and when staff step in.' },
      { title: 'Per unit or total seats', desc: 'Manage inventory by tables, rooms, or shared seating capacity.' },
      { title: 'Automated WhatsApp reminders', desc: 'Send instant confirmations and day-before reminders automatically.' },
    ],
    boardPreview: {
      placeName: 'Senja Café & Bistro',
      capacity: '48 seats available',
      autoRule: '1 to 4 guests',
      staffRule: '5+ guests',
      autoBadge: 'AI auto',
      staffBadge: 'Staff check',
      slots: [
        { time: '18:00', guest: 'Rina Kusuma', party: '2 guests, Standard table', status: 'auto' },
        { time: '19:00', guest: 'Dimas Pratama', party: '4 guests, Indoor', status: 'auto' },
        { time: '19:30', guest: 'Nadia & Team', party: '8 guests, Event', status: 'staff' },
      ],
    },
    faqTitle: 'Common questions',
    faq: [
      {
        q: 'Is this an add-on for Voice Now?',
        a: 'Yes. Voice Now Booking runs as an add-on inside your Voice Now account and is free during Beta.',
      },
      {
        q: 'Do staff keep approval control?',
        a: 'Yes. You set the guest limit for AI; larger groups or special requests always wait for staff.',
      },
      {
        q: 'Where does my team view the schedule?',
        a: 'Every reservation and guest status appears on your operational board on the booking page.',
      },
    ],
    closingTitle: 'Ready to turn incoming calls into filled tables?',
    closingDesc: 'Start your 7-day free Voice Now trial and enable the Booking Engine.',
  },
};

export type Dictionary = typeof enDict;

export default enDict;
