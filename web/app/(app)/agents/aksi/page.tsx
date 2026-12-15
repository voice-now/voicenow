import { redirect } from 'next/navigation';

export const metadata = { title: 'Agent tools' };

export default function AksiIntegrasiPage() {
  redirect('/agents/tools');
}
