/** Pure send-outcome copy for the webchat console (BUG-2 retry honesty). */
export type WebchatSendOutcome = {
  ai_replied: boolean;
  handoff: boolean;
  retryable?: boolean;
};

export type WebchatSendFeedback = {
  keepDraft: boolean;
  notice: string;
};

export function webchatSendFeedback(
  data: WebchatSendOutcome,
  threadMode: 'ai' | 'human' | null | undefined,
): WebchatSendFeedback {
  if (data.retryable) {
    return {
      keepDraft: true,
      notice:
        'The assistant model did not answer in time. The thread was handed to your team. Click “Return to AI”, then send the message again.',
    };
  }
  if (!data.ai_replied && data.handoff) {
    return {
      keepDraft: true,
      notice:
        'The conversation was handed to your team, so the assistant did not reply. Click “Return to AI” to let the assistant answer again.',
    };
  }
  if (!data.ai_replied && !data.handoff && threadMode === 'human') {
    return {
      keepDraft: true,
      notice:
        'This thread is in human mode, so the assistant did not reply. Click “Return to AI”, then send the message again.',
    };
  }
  if (!data.ai_replied && !data.handoff) {
    return {
      keepDraft: true,
      notice:
        'The assistant did not reply. Send the message again, or take over in Human Inbox.',
    };
  }
  return { keepDraft: false, notice: '' };
}
