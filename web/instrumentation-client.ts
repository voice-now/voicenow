// POSTHOG-01: init analitik sebelum hidrasi. Token per environment dari Vercel
// (Preview = proyek Staging, Production = proyek Production); tanpa token → mati.
import posthog from 'posthog-js';
import { bindAnalytics, installCtaTracking, sanitizeEvent } from '@/lib/analytics';

const token = process.env.NEXT_PUBLIC_POSTHOG_KEY || process.env.NEXT_PUBLIC_POSTHOG_PROJECT_TOKEN;

if (token && typeof window !== 'undefined') {
  try {
    posthog.init(token, {
      api_host: process.env.NEXT_PUBLIC_POSTHOG_HOST || 'https://us.i.posthog.com',
      defaults: '2026-08-30',
      persistence: 'sessionStorage',
      person_profiles: 'identified_only',
      autocapture: false,
      capture_pageview: 'history_change',
      capture_pageleave: true,
      capture_dead_clicks: false,
      capture_heatmaps: false,
      capture_exceptions: false,
      capture_performance: false,
      disable_session_recording: true,
      disable_surveys: true,
      advanced_disable_flags: true,
      disable_external_dependency_loading: true,
      before_send: sanitizeEvent,
    });
    bindAnalytics(posthog);
    installCtaTracking();
  } catch {}
}
