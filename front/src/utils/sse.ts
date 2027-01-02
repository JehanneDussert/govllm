// SPDX-FileCopyrightText: 2025-2026 Jehanne Dussert <https://www.linkedin.com/in/jehanne-dussert>
// SPDX-License-Identifier: EUPL-1.2

export const DEFAULT_MAX_SSE_BUFFER_CHARS = 1_048_576

export interface SseParserOptions {
  maxBufferChars?: number
}

export interface SseParser {
  push(chunk: string): string[]
  flush(): string[]
}

export function createSseParser(options: SseParserOptions = {}): SseParser {
  const maxBufferChars = options.maxBufferChars ?? DEFAULT_MAX_SSE_BUFFER_CHARS
  let lineBuffer = ''
  let dataLines: string[] = []
  let dataChars = 0
  let pendingCr = false

  function reset() {
    lineBuffer = ''
    dataLines = []
    dataChars = 0
    pendingCr = false
  }

  function throwOverflow(): never {
    reset()
    throw new Error(`SSE buffer limit exceeded (${maxBufferChars} chars)`)
  }

  function flushData(events: string[]) {
    if (dataLines.length === 0) return
    const payload = dataLines.join('\n')
    dataLines = []
    dataChars = 0
    if (payload !== '') {
      events.push(payload)
    }
  }

  function processLine(line: string, events: string[]) {
    if (line.length > maxBufferChars) {
      throwOverflow()
    }
    if (line === '') {
      flushData(events)
      return
    }
    if (line.startsWith('data:')) {
      const value = line.slice(5)
      const data = value.startsWith(' ') ? value.slice(1) : value
      dataLines.push(data)
      dataChars += data.length + 1
      if (dataChars > maxBufferChars) {
        throwOverflow()
      }
    }
  }

  return {
    push(chunk: string): string[] {
      if (chunk.length === 0) return []
      const events: string[] = []

      let offset = 0
      if (pendingCr) {
        pendingCr = false
        if (chunk.charCodeAt(0) === 10) {
          offset = 1
          if (offset === chunk.length) return events
        }
      }

      lineBuffer += offset === 0 ? chunk : chunk.slice(offset)

      let start = 0
      const len = lineBuffer.length
      for (let i = 0; i < len; i++) {
        const code = lineBuffer.charCodeAt(i)
        if (code === 10 || code === 13) {
          const line = lineBuffer.slice(start, i)
          if (code === 13) {
            if (i + 1 < len && lineBuffer.charCodeAt(i + 1) === 10) {
              i++
            } else if (i + 1 === len) {
              pendingCr = true
            }
          }
          start = i + 1
          processLine(line, events)
        }
      }

      if (start > 0) {
        lineBuffer = lineBuffer.slice(start)
      }
      if (lineBuffer.length + dataChars > maxBufferChars) {
        throwOverflow()
      }

      return events
    },

    flush(): string[] {
      const events: string[] = []
      pendingCr = false
      if (lineBuffer.length > 0) {
        const trailing = lineBuffer
        lineBuffer = ''
        processLine(trailing, events)
      }
      flushData(events)
      return events
    },
  }
}
