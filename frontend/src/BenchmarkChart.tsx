import { Bar, BarChart, CartesianGrid, ResponsiveContainer, Tooltip, XAxis, YAxis } from 'recharts'
import { rate } from './presentation'

export type ChartRow = { name: string; baseline: number | null; candidate: number | null }

export default function BenchmarkChart({ data }: { data: ChartRow[] }) {
  return <div className="chart-body" role="group" aria-label="Baseline and candidate benchmark rates">
    <ResponsiveContainer width="100%" height={244}>
      <BarChart data={data} margin={{ top: 12, right: 12, bottom: 4, left: -8 }} barGap={5} accessibilityLayer>
        <CartesianGrid vertical={false} stroke="#293448" strokeDasharray="4 4" />
        <XAxis dataKey="name" tickLine={false} axisLine={false} tick={{ fill: '#9DAAC1', fontSize: 12 }} />
        <YAxis domain={[0, 1]} ticks={[0, 0.25, 0.5, 0.75, 1]} tickFormatter={rate}
          tickLine={false} axisLine={false} tick={{ fill: '#9DAAC1', fontSize: 11 }} />
        <Tooltip cursor={{ fill: '#24314B', opacity: 0.4 }}
          contentStyle={{ background: '#192537', border: '1px solid #34415A', borderRadius: 8 }}
          labelStyle={{ color: '#F1F5F9' }}
          formatter={(value) => rate(typeof value === 'number' ? value : null)} />
        <Bar dataKey="baseline" name="Baseline" fill="#818CF8" radius={[4, 4, 0, 0]} maxBarSize={31} isAnimationActive={false} />
        <Bar dataKey="candidate" name="Candidate" fill="#2DD4BF" radius={[4, 4, 0, 0]} maxBarSize={31} isAnimationActive={false} />
      </BarChart>
    </ResponsiveContainer>
  </div>
}
