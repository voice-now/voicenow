import { CONSOLE_PALETTE } from '@/lib/design/tokens';

export function Sparkline({
  values,
  width = 120,
  height = 32,
  color = CONSOLE_PALETTE.primary,
}: {
  values: number[];
  width?: number;
  height?: number;
  color?: string;
}) {
  if (values.length === 0) {
    return <svg width={width} height={height} aria-label="no data" />;
  }
  const max = Math.max(...values, 1);
  const min = Math.min(...values, 0);
  const range = max - min || 1;
  const step = values.length > 1 ? width / (values.length - 1) : width;
  const points = values
    .map((v, i) => `${i * step},${height - ((v - min) / range) * height}`)
    .join(' ');
  return (
    <svg width={width} height={height} aria-label="trend">
      <polyline fill="none" stroke={color} strokeWidth="2" points={points} />
    </svg>
  );
}