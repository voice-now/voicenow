'use client';

// antd: komponen statis seperti Skeleton.Input tidak ada di referensi klien RSC;
// tanpa 'use client' elemen ini undefined dan error boundary menampilkan "Terjadi kesalahan".
import { Card, Skeleton } from 'antd';

export default function Loading() {
  return (
    <div className="space-y-6">
      <div className="space-y-2">
        <Skeleton.Input active size="small" style={{ width: 160 }} />
        <Skeleton.Input active size="small" style={{ width: 320, height: 16 }} />
      </div>
      <div className="grid grid-cols-2 gap-4 lg:grid-cols-4">
        {Array.from({ length: 4 }).map((_, i) => (
          <Card key={i} className="shadow-none" styles={{ body: { padding: 20 } }}>
            <Skeleton active paragraph={{ rows: 2 }} title={false} />
          </Card>
        ))}
      </div>
      <Card className="shadow-none" styles={{ body: { padding: 24 } }}>
        <Skeleton active paragraph={{ rows: 6 }} title={false} />
      </Card>
    </div>
  );
}
