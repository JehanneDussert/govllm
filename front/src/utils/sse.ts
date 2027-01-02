// SPDX-FileCopyrightText: 2025-2026 Jehanne Dussert <https://www.linkedin.com/in/jehanne-dussert>
// SPDX-License-Identifier: EUPL-1.2

export interface SseParser {
  push(chunk: string): string[]
  flush(): string[]
}

export function createSseParser(): SseParser {
  let lineBuffer = ''
  let dataLines: string[] = []

  function flushData(events: string[]) {
    if (dataLines.length === 0) return
    const payload = dataLines.join('\n')
    dataLines = []
    if (payload !== '') {
      events.push(payload)
    }
  }

  function processLine(rawLine: string, events: string[]) {
    const line = rawLine.endsWith('\r') ? rawLine.slice(0, -1) : rawLine
    if (line === '') {
      flushData(events)
      return
    }
    if (line.startsWith('data:')) {
      const value = line.slice(5)
      dataLines.push(value.startsWith(' ') ? value.slice(1) : value)
    }
  }

  return {
    push(chunk: string): string[] {
      const events: string[] = []
      lineBuffer += chunk

      let start = 0
      let newlineIndex = lineBuffer.indexOf('\n', start)
      while (newlineIndex !== -1) {
        const rawLine = lineBuffer.slice(start, newlineIndex)
        start = newlineIndex + 1
        processLine(rawLine, events)
        newlineIndex = lineBuffer.indexOf('\n', start)
      }
      if (start > 0) {
        lineBuffer = lineBuffer.slice(start)
      }

      return events
    },

    flush(): string[] {
      const events: string[] = []
      if (lineBuffer.length > 0) {
        processLine(lineBuffer, events)
        lineBuffer = ''
      }
      flushData(events)
      return events
    },
  }
}
