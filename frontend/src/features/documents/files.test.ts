import { describe, expect, it } from 'vitest'
import { downloadName, MAX_UPLOAD_BYTES, titleFromFile, uploadProblem } from './files'

describe('uploadProblem', () => {
  it('accepts the types the server can read, in any letter case', () => {
    for (const name of ['bill.pdf', 'WARRANTY.PDF', 'notes.txt', 'report.md', 'a.markdown'])
      expect(uploadProblem({ name, size: 10 })).toBeNull()
  })

  it('rejects other types even when dropped (drag-and-drop ignores the picker filter)', () => {
    for (const name of ['photo.jpg', 'bill.docx', 'pdf', 'archive.pdf.zip'])
      expect(uploadProblem({ name, size: 10 })).toMatch(/PDF, TXT or Markdown/)
  })

  it('rejects empty and oversized files', () => {
    expect(uploadProblem({ name: 'a.pdf', size: 0 })).toMatch(/empty/)
    expect(uploadProblem({ name: 'a.pdf', size: MAX_UPLOAD_BYTES })).toBeNull()
    expect(uploadProblem({ name: 'a.pdf', size: MAX_UPLOAD_BYTES + 1 })).toMatch(/15 MB/)
  })
})

describe('titleFromFile', () => {
  it('drops only the last extension', () => {
    expect(titleFromFile('March bill.v2.pdf')).toBe('March bill.v2')
    expect(titleFromFile('बिजली बिल.pdf')).toBe('बिजली बिल')
    expect(titleFromFile('.pdf')).toBe('.pdf')
  })
})

describe('downloadName', () => {
  it('uses the uploaded file name so the extension is kept', () => {
    expect(downloadName({ title: 'March bill', filename: 'मार्च "बिल".pdf' }, 'application/pdf')).toBe(
      'मार्च "बिल".pdf',
    )
  })

  it('falls back to the title plus the extension of the downloaded type', () => {
    expect(downloadName({ title: 'March bill', filename: null }, 'application/pdf')).toBe('March bill.pdf')
    expect(downloadName({ title: 'Notes', filename: 'noext' }, 'text/plain; charset=utf-8')).toBe('Notes.txt')
    expect(downloadName({ title: 'Already.md', filename: null }, 'text/markdown')).toBe('Already.md')
    expect(downloadName({ title: 'Odd', filename: null }, 'application/octet-stream')).toBe('Odd')
  })
})
