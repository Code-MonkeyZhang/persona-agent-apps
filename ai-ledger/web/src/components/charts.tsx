/**
 * The charts of the analytics tab, drawn by Recharts in the look of the
 * reference app. A chart draws itself in when it mounts and when its data
 * changes, and it answers the pointer with the number under it. Recharts and
 * Motion both follow the system preference for reduced motion.
 */

import { useState, type ReactNode } from "react"
import { motion, useReducedMotion } from "motion/react"
import { Cell, Line, LineChart, Pie, PieChart, ReferenceLine, ResponsiveContainer, Tooltip, XAxis, YAxis } from "recharts"
import { currency, dayHeaderLabel } from "@/lib/format"
import type { Period } from "@/lib/types"

export interface TrendBucket {
  date: Date
  amountMinor: number
}

export interface DonutSlice {
  name: string
  colorHex: string
  amountMinor: number
  /** The share of the whole this slice stands for, from 0 to 1. */
  share: number
}

type TrendPoint = { date: Date; amount: number; label: string }

const TREND_HEIGHT = 190
const PLOT_PADDING = 14
const DONUT_SIZE = 150
/** How long a chart takes to draw itself in, in milliseconds for Recharts and as a transition for Motion. */
const DRAW_MS = 600
const DRAW = { duration: DRAW_MS / 1000, ease: "easeOut" as const }

const axisLabel = (date: Date, period: Period) => (period === "year" ? `${date.getMonth() + 1}月` : `${date.getDate()}日`)

/** A filled dot on a day with spending, a faint small one on a day without. */
function TrendDot({ cx, cy, payload }: { cx?: number; cy?: number; payload?: TrendPoint }) {
  if (cx === undefined || cy === undefined || payload === undefined) return null
  return payload.amount > 0 ? (
    <circle cx={cx} cy={cy} r={3.2} fill="var(--brand)" />
  ) : (
    <circle cx={cx} cy={cy} r={2.2} fill="var(--label)" fillOpacity={0.45} />
  )
}

/** The hover card of the trend chart: the date and the amount of the point under the pointer. */
function TrendTip({ active, payload, period }: { active?: boolean; payload?: ReadonlyArray<{ payload?: TrendPoint }>; period: Period }) {
  const point = active ? payload?.[0]?.payload : undefined
  if (!point) return null
  const date = period === "year" ? `${point.date.getFullYear()}年${point.date.getMonth() + 1}月` : dayHeaderLabel(point.date)
  return (
    <div className="rounded-[12px] border border-line bg-card px-3 py-1.5 shadow-md">
      <div className="text-[12px] text-label-secondary">{date}</div>
      <div className="text-[15px] font-semibold text-label tabular">{currency(point.amount)}</div>
    </div>
  )
}

/** One amount per bucket over time, a line through the points and a dashed rule at the average. */
export function TrendChart({ buckets, average, period, label }: { buckets: TrendBucket[]; average: number; period: Period; label: string }) {
  const labelStep = Math.max(1, Math.ceil(buckets.length / 6))
  const points: TrendPoint[] = buckets.map((bucket) => ({ date: bucket.date, amount: bucket.amountMinor, label: axisLabel(bucket.date, period) }))
  // About six date labels, with the first and the last always among them.
  const shownLabels = points.filter((_, index) => index % labelStep === 0 || index === points.length - 1).map((point) => point.label)
  return (
    <div className="w-full">
      <span className="sr-only">{label}</span>
      <div aria-hidden>
        <ResponsiveContainer width="100%" height={TREND_HEIGHT}>
          <LineChart data={points} margin={{ top: 10, right: 0, bottom: 0, left: 0 }}>
            <XAxis
              dataKey="label"
              ticks={shownLabels}
              height={20}
              padding={{ left: PLOT_PADDING, right: PLOT_PADDING }}
              axisLine={false}
              tickLine={false}
              tick={{ fontSize: 12, fill: "var(--label-secondary)" }}
            />
            <YAxis width={0} domain={[0, (dataMax: number) => Math.max(1, dataMax) * 1.08]} />
            <Tooltip content={<TrendTip period={period} />} cursor={{ stroke: "var(--label)", strokeOpacity: 0.2 }} />
            <ReferenceLine y={average} stroke="var(--label)" strokeOpacity={0.5} strokeDasharray="5 5" />
            <Line
              type="monotone"
              dataKey="amount"
              stroke="var(--brand)"
              strokeWidth={2.5}
              strokeLinecap="round"
              strokeLinejoin="round"
              dot={TrendDot}
              activeDot={{ r: 5.5, strokeWidth: 0, fill: "var(--brand)" }}
              animationDuration={DRAW_MS}
              animationEasing="ease-out"
            />
          </LineChart>
        </ResponsiveContainer>
      </div>
    </div>
  )
}

/**
 * Sectors from twelve o'clock clockwise with a small gap, and the given
 * content in the middle. The pointer on a sector dims the other sectors and
 * hands that sector to the content, which may show it in place of the whole.
 */
export function Donut({ slices, children }: { slices: DonutSlice[]; children: (active: DonutSlice | null) => ReactNode }) {
  const [active, setActive] = useState<number | null>(null)
  const data = slices.filter((slice) => slice.amountMinor > 0)
  return (
    <div className="relative shrink-0" style={{ width: DONUT_SIZE, height: DONUT_SIZE }}>
      <PieChart width={DONUT_SIZE} height={DONUT_SIZE}>
        <Pie
          data={data}
          dataKey="amountMinor"
          startAngle={90}
          endAngle={-270}
          innerRadius="62%"
          outerRadius="100%"
          paddingAngle={2}
          stroke="none"
          animationDuration={DRAW_MS}
          animationEasing="ease-out"
          onMouseEnter={(_, index) => setActive(index)}
          onMouseLeave={() => setActive(null)}
        >
          {data.map((slice, index) => (
            <Cell key={slice.name} fill={slice.colorHex} fillOpacity={active === null || active === index ? 1 : 0.35} className="transition-[fill-opacity] duration-200" />
          ))}
        </Pie>
      </PieChart>
      <div className="pointer-events-none absolute inset-0 flex flex-col items-center justify-center gap-0.5">{children(active === null ? null : (data[active] ?? null))}</div>
    </div>
  )
}

/** A capsule track whose fill grows into its share of the maximum. */
export function Bar({ value, maximum, color, height = 8 }: { value: number; maximum: number; color: string; height?: number }) {
  const reduceMotion = useReducedMotion()
  const ratio = maximum <= 0 ? 0 : Math.min(1, value / maximum)
  return (
    <div className="w-full overflow-hidden rounded-full bg-label/7" style={{ height }}>
      <motion.div
        className="h-full rounded-full"
        style={{ background: color }}
        initial={{ width: "0%" }}
        animate={{ width: `${ratio * 100}%` }}
        transition={reduceMotion ? { duration: 0 } : DRAW}
      />
    </div>
  )
}
