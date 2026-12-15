import { redirect } from 'next/navigation';

export const metadata = { title: 'Aksi & integrasi agen' };

export default function AksiIntegrasiPage() {
  redirect('/agents/tools');
}
