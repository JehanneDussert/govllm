// SPDX-FileCopyrightText: 2025-2026 Jehanne Dussert <https://www.linkedin.com/in/jehanne-dussert>
// SPDX-License-Identifier: EUPL-1.2

import { defineStore } from 'pinia'
import { ref } from 'vue'
import type { Message } from '@/api/client'
import { createSseParser } from '@/utils/sse'

const GATEWAY_URL = import.meta.env.VITE_GATEWAY_URL ?? 'http://localhost:8001'

export interface ChatMessage extends Message {
  traceId?: string
  question?: string // original input to the judge
  model?: string // model used for this response
  generationTemperature?: number | null
  generationSeed?: number | null
}

function parseSamplingHeader(raw: string | null, integer = false): number | null | undefined {
  if (raw === null) return undefined
  const trimmed = raw.trim()
  if (trimmed === '') return undefined
  if (trimmed === 'default') return null
  const parsed = Number(trimmed)
  if (!Number.isFinite(parsed)) return undefined
  if (integer && !Number.isInteger(parsed)) return undefined
  return parsed
}

export const useChatStore = defineStore('chat', () => {
  const messages = ref<ChatMessage[]>([])
  const isStreaming = ref(false)
  const currentModel = ref('ollama/phi4-mini')
  const lastLatency = ref<number | null>(null)
  const tokensPerSecond = ref<number | null>(null)

  async function sendMessage(content: string) {
    messages.value.push({ role: 'user', content })
    const assistantMsg: ChatMessage = {
      role: 'assistant',
      content: '',
      question: content,
      model: currentModel.value,
    }
    messages.value.push(assistantMsg)
    isStreaming.value = true
    lastLatency.value = null
    tokensPerSecond.value = null

    const startTime = Date.now()
    let tokenCount = 0
    const assistantIndex = messages.value.length - 1

    try {
      const response = await fetch(`${GATEWAY_URL}/chat`, {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({
          messages: messages.value.slice(0, -1).map((m) => ({ role: m.role, content: m.content })),
          model: currentModel.value,
          stream: true,
        }),
      })

      // Retrieves the trace_id and sampling headers, if available
      const traceId = response.headers.get('x-trace-id') ?? crypto.randomUUID()
      const targetMsg = messages.value[assistantIndex]!
      targetMsg.traceId = traceId
      const generationTemperature = parseSamplingHeader(
        response.headers.get('x-generation-temperature'),
      )
      if (generationTemperature !== undefined) {
        targetMsg.generationTemperature = generationTemperature
      }
      const generationSeed = parseSamplingHeader(response.headers.get('x-generation-seed'), true)
      if (generationSeed !== undefined) {
        targetMsg.generationSeed = generationSeed
      }

      const reader = response.body!.getReader()
      const decoder = new TextDecoder()
      const parser = createSseParser()

      const handleEvent = (data: string) => {
        if (data === '[DONE]') return
        try {
          const parsed = JSON.parse(data)
          const delta = parsed.choices?.[0]?.delta?.content ?? ''
          if (delta) {
            messages.value[assistantIndex]!.content += delta
            tokenCount++
            const elapsed = (Date.now() - startTime) / 1000
            tokensPerSecond.value = Math.round(tokenCount / elapsed)
          }
        } catch (err) {
          const errorName = err instanceof Error ? err.name : 'ParseError'
          console.error('Failed to parse SSE chat event:', errorName, `(${data.length} chars)`)
        }
      }

      while (true) {
        const { done, value } = await reader.read()
        if (done) {
          const trailing = decoder.decode()
          if (trailing) {
            for (const event of parser.push(trailing)) {
              handleEvent(event)
            }
          }
          for (const event of parser.flush()) {
            handleEvent(event)
          }
          break
        }

        const chunk = decoder.decode(value, { stream: true })
        for (const event of parser.push(chunk)) {
          handleEvent(event)
        }
      }
    } finally {
      isStreaming.value = false
      lastLatency.value = Date.now() - startTime
    }
  }

  function clearMessages() {
    messages.value = []
  }

  return {
    messages,
    isStreaming,
    currentModel,
    lastLatency,
    tokensPerSecond,
    sendMessage,
    clearMessages,
  }
})
