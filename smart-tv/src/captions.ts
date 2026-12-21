export interface Cue {
  start: number
  end: number
  text: string
}

function stamp(value: string) {
  const parts = value.replace(',', '.').split(':').map(Number)
  if (parts.length < 2 || parts.length > 3) return NaN
  return parts.reduce((n, part) => n * 60 + part, 0)
}

// Treat captions as plain text, including user-provided markup.
export function captions(data: string) {
  const cues: Cue[] = []
  for (const block of data.replace(/\r/g, '').split(/\n\s*\n/)) {
    const lines = block.split('\n')
    const i = lines.findIndex((line) => line.includes('-->'))
    if (i < 0) continue
    const [a, arrow, b] = lines[i].trim().split(/\s+/)
    if (arrow !== '-->' || !b) continue
    const start = stamp(a),
      end = stamp(b)
    const text = lines
      .slice(i + 1)
      .join('\n')
      .replace(/<[^>]*>/g, '')
      .replace(/&lt;/g, '<')
      .replace(/&gt;/g, '>')
      .replace(/&amp;/g, '&')
    if (text && start >= 0 && Number.isFinite(end) && end > start) cues.push({ start, end, text })
  }
  return cues.sort((a, b) => a.start - b.start)
}
export function activeCue(cues: Cue[], time: number) {
  let a = 0,
    b = cues.length
  while (a < b) {
    const i = (a + b) >> 1
    if (cues[i].start <= time) a = i + 1
    else b = i
  }
  return a > 0 && time < cues[a - 1].end ? cues[a - 1].text : ''
}
