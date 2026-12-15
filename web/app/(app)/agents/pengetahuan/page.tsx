'use client';

import { KnowledgeWorkspace } from '@/components/knowledge/knowledge-workspace';

/**
 * Tab Pengetahuan Agent Studio — memakai komponen Basis Pengetahuan OSS yang
 * sama dengan `/knowledge` (`/api/knowledge/*`), di dalam kepala agen dan strip
 * tab yang sudah disediakan `/agents/layout.tsx`.
 */
export default function PengetahuanAgenPage() {
  return <KnowledgeWorkspace />;
}
