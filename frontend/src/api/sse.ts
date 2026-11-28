export type SseFrame = { event: string; data: string }

export function createSseParser() {
  let buffer = ''
  return (chunk: string): SseFrame[] => {
    buffer += chunk.replace(/\r\n/g, '\n')
    const frames: SseFrame[] = []
    let boundary = buffer.indexOf('\n\n')
    while (boundary !== -1) {
      const block = buffer.slice(0, boundary)
      buffer = buffer.slice(boundary + 2)
      let event = 'message'
      const data: string[] = []
      for (const line of block.split('\n')) {
        if (line.startsWith(':')) continue
        if (line.startsWith('event:')) event = line.slice(6).trim()
        else if (line.startsWith('data:')) data.push(line.slice(5).replace(/^ /, ''))
      }
      if (data.length) frames.push({ event, data: data.join('\n') })
      boundary = buffer.indexOf('\n\n')
    }
    return frames
  }
}
